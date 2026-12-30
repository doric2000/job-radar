import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from radar import feedback
from radar.config import load_config
from radar.models import Job, Verdict
from radar.run import Radar, save_files
from radar.state import State
from tests.test_fetchers_and_run import COMPANY, GH_DETAIL, GH_LIST, NOW, FakeHttp


class TestJobsExport(unittest.TestCase):
    def test_export_has_location_and_text_without_contact_details(self):
        desc = ("We build tools for developers.\nRequirements:\n- 1+ years of experience in Python\n"
                "- 2 years experience, CV to dana.levi@example.com")
        j = Job(company_id="x", company="X", job_id="1", title="Junior Dev", url="https://x.co/1",
                location="Haifa, Israel", description=desc, source="linkedin")
        # an alert recorded before the export existed: no location, no text
        meta = {"sent": {"old": {"ts": "2026-01-01T00:00:00Z", "t": "Old", "co": "Y", "url": "u", "src": "s",
                                 "cid": "y", "tier": "C", "why": "", "years": None, "mid": 1}}}
        feedback.record_sent(meta, "new", j, Verdict(True, tier="A", req_years=1), 2, NOW)
        with tempfile.TemporaryDirectory() as d:
            save_files(State({"version": 1, "companies": {}, "meta": meta}), f"{d}/state.json")
            raw = (Path(d) / "jobs.json").read_text(encoding="utf-8")
        new, old = json.loads(raw)["jobs"]
        self.assertEqual((new["title"], new["location"], new["years_required"]), ("Junior Dev", "Haifa, Israel", 1))
        self.assertTrue(any("Python" in x for x in new["requirements"]))
        self.assertNotIn("dana.levi", raw)
        self.assertEqual((old["title"], old["location"], old["requirements"]), ("Old", None, None))

    def test_contact_details_removed(self):
        for x in ("CV to dana.levi@example.co.il", "call 054-123-4567", "call +972 54 123 4567", "טלפון 03-1234567"):
            out = feedback._public([x])[0]
            self.assertIn("[...]", out, x)
            self.assertNotRegex(out, r"\d{3}|@")
        for x in ("2025-2026 projects", "salary 10000-20000", "24/7 support, 0-2 years", "R&amp;D, TCP/IP, 100000 users"):
            self.assertNotIn("[...]", feedback._public([x])[0], x)


class FakeTg:
    chat_id = "42"

    def __init__(self, updates=None):
        self.updates, self.sent, self.answered, self.edited = updates or [], [], [], []

    def send(self, text, silent=False, markup=None):
        self.sent.append((text, markup))
        return 100 + len(self.sent)

    def get_updates(self, offset):
        return [u for u in self.updates if u["update_id"] >= offset]

    def answer_callback(self, cid, text):
        self.answered.append(cid)

    def edit_buttons(self, mid, markup):
        self.edited.append((mid, markup))


def job(jid="1"):
    return Job(company_id="acme", company="Acme", job_id=jid, title="Junior Backend Engineer", url="https://x/1", source="greenhouse")


class TestFeedback(unittest.TestCase):
    def test_alerts_have_no_buttons_and_are_logged(self):
        tg = FakeTg()
        r = Radar(load_config(None), [dict(COMPANY)], State(), FakeHttp({"/jobs/": lambda u: GH_DETAIL[u.rsplit("/", 1)[1]],
                                                                        "/jobs": GH_LIST}), notifier=tg, now=NOW)
        r.run(0)
        self.assertTrue(tg.sent)
        text, markup = tg.sent[0]
        self.assertIsNone(markup)
        self.assertEqual([s["mid"] for s in r.state.d["meta"]["sent"].values()][0], 101)

    def test_collect_ignores_buttons_keeps_replies(self):
        meta = {}
        sid = feedback.sent_id(job())
        feedback.record_sent(meta, sid, job(), Verdict(True, tier="A"), 101, NOW)
        chat = {"id": 42}
        tg = FakeTg([
            {"update_id": 5, "callback_query": {"id": "c1", "data": f"fb|{sid}|0", "message": {"message_id": 101, "chat": chat}}},
            {"update_id": 6, "message": {"chat": chat, "text": "too much C#", "reply_to_message": {"message_id": 101}}},
            {"update_id": 7, "message": {"chat": chat, "text": "more cyber please"}},
            {"update_id": 8, "message": {"chat": {"id": 999}, "text": "stranger"}},
        ])
        self.assertEqual(feedback.collect(meta, tg, NOW), 1)
        self.assertEqual(meta["feedback"][sid], {"note": "too much C#", "ts": meta["feedback"][sid]["ts"]})  # no vote from a button
        self.assertNotIn("notes", meta)  # other chat messages are never stored (public repo)
        self.assertEqual((meta["tg_offset"], tg.answered), (8, ["c1"]))

    def test_old_buttons_removed_once(self):
        meta = {}
        feedback.record_sent(meta, "a", job(), Verdict(True), 101, NOW)
        feedback.record_sent(meta, "b", job("2"), Verdict(True), None, NOW)
        tg = FakeTg()
        self.assertEqual(feedback.remove_old_buttons(meta, tg), 1)
        self.assertEqual(tg.edited, [(101, {"inline_keyboard": []})])
        self.assertEqual(feedback.remove_old_buttons(meta, tg), 0)

    def test_reactions_count_as_feedback(self):
        meta = {}
        sid = feedback.sent_id(job())
        feedback.record_sent(meta, sid, job(), Verdict(True), 101, NOW)
        chat = {"id": 42}
        react = lambda uid, emo: {"update_id": uid, "message_reaction": {"chat": chat, "message_id": 101,
                                  "new_reaction": [{"type": "emoji", "emoji": emo}] if emo else []}}
        tg = FakeTg([react(1, "👎")])
        self.assertEqual(feedback.collect(meta, tg, NOW), 1)
        self.assertEqual(meta["feedback"][sid]["v"], 0)
        feedback.collect(meta, FakeTg([react(2, "🔥")]), NOW)
        self.assertEqual(meta["feedback"][sid]["v"], 1)
        self.assertEqual(feedback.collect(meta, FakeTg([react(3, None)]), NOW), 0)  # removing a reaction keeps the last vote

    def test_prune_drops_old_entries(self):
        meta = {}
        feedback.record_sent(meta, "old", job(), Verdict(True), 1, NOW - timedelta(days=40))
        feedback.record_sent(meta, "new", job("2"), Verdict(True), 2, NOW)
        meta["feedback"] = {"old": {"v": 1}, "new": {"v": 0}}
        meta["notes"] = [{"text": "chat message from an older version"}]
        feedback.prune(meta, NOW)
        self.assertNotIn("notes", meta)
        self.assertEqual((list(meta["sent"]), list(meta["feedback"])), (["new"], ["new"]))


class TestBacklog(unittest.TestCase):
    def test_baseline_job_that_now_fits_is_listed_once(self):
        routes = {"/jobs/": lambda u: GH_DETAIL[u.rsplit("/", 1)[1]], "/jobs": GH_LIST}
        r = Radar(load_config(None), [dict(COMPANY)], State(), FakeHttp(routes), now=NOW, dry_run=True)
        r.run(0)  # baseline
        jobs = r.state.company("acme")["jobs"]
        for k in jobs.values():  # pretend everything was rejected by older rules
            k.update({"a": 0, "r": "no experience signal"})
        r.state.d["meta"]["alerted"] = {}
        items = r.backlog()
        self.assertTrue(items)
        self.assertTrue(all(jobs[j.job_id]["r"] == "backlog" for j, _, _ in items))
        self.assertEqual(r.backlog(), [])

    def test_junior_backlog_jobs_get_a_full_alert(self):
        tg = FakeTg()
        r = Radar(load_config(None), [dict(COMPANY)], State(), FakeHttp({}), notifier=tg, now=NOW)
        other = Job(company_id="acme", company="Acme", job_id="2", title="Backend Engineer", url="https://x/2", source="greenhouse")
        r.send_backlog([(job(), Verdict(True, tier="A"), COMPANY), (other, Verdict(True, tier="C"), COMPANY)])
        self.assertEqual(len(tg.sent), 2)
        self.assertIn("<b>Junior Backend Engineer</b>", tg.sent[0][0])  # full alert, logged for feedback
        self.assertEqual(len(r.state.d["meta"]["sent"]), 1)
        self.assertIn("📚", tg.sent[1][0])
        self.assertIn("Backend Engineer", tg.sent[1][0])
        self.assertNotIn("Junior", tg.sent[1][0])

    def test_alert_jobs_sends_chosen_titles_once(self):
        tg = FakeTg()
        r = Radar(load_config(None), [dict(COMPANY)], State(), FakeHttp({"/jobs/": lambda u: GH_DETAIL[u.rsplit("/", 1)[1]],
                                                                        "/jobs": GH_LIST}), notifier=tg, now=NOW)
        title = GH_LIST["jobs"][0]["title"]
        self.assertEqual(r.alert_jobs([f"{COMPANY['id']}:{title.lower()}"]), 1)
        self.assertIn(f"<b>{title}</b>", tg.sent[0][0])
        self.assertEqual(r.alert_jobs([f"{COMPANY['id']}:{title}"]), 0)  # already sent


if __name__ == "__main__":
    unittest.main()
