"""User feedback on alerts, for the twice-daily review.

Every alert is logged in state meta["sent"] under a short id. Each scan reads the bot's pending updates:
an emoji reaction on the alert (👍 ❤ 🔥 ... = relevant, 👎 ... = not relevant) is stored in
meta["feedback"][sid]; a text reply to an alert is stored there as a note. Any other message in the
chat is ignored: the chat may be a group, and the state lives in a public repo, so only replies that
point at a specific alert are kept - never other messages or metadata such as names or usernames."""
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from .filters import extract_requirements, extract_summary
from .models import Job, Verdict
from .state import iso

KEEP_DAYS = 30
# Telegram reactions on an alert count like the buttons (the set of allowed reaction emoji is fixed by Telegram)
POSITIVE = {"👍", "❤", "❤️", "🔥", "👏", "🥰", "😍", "🤩", "💯", "⚡", "🏆", "❤‍🔥", "💘", "🙏", "👌", "🎉", "😎", "🤝", "✍"}
NEGATIVE = {"👎", "💩", "🤮", "😡", "🤬", "😢", "🥱", "🤡", "🙈", "😴", "😐", "🤨", "💔", "🗿"}


def sent_id(job: Job) -> str:
    return hashlib.sha1(f"{job.company_id}:{job.job_id}".encode()).hexdigest()[:10]


# recruiters' contact details inside a job text: the exported file is public
_CONTACT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?<![\d/])(?:\+?972[\s-]?|0)(?:\d[\s-]?){7,9}\d(?!\d)")


def _public(lines: list) -> list:
    return [_CONTACT.sub("[...]", html.unescape(x)) for x in lines]


def record_sent(meta: dict, sid: str, job: Job, v: Verdict, message_id, now: datetime) -> None:
    meta.setdefault("sent", {})[sid] = {
        "ts": iso(now), "t": job.title[:90], "co": job.company[:40], "url": job.url, "src": job.source,
        "cid": job.company_id, "tier": v.tier, "why": "; ".join(v.reasons + v.warnings)[:160],
        "years": v.req_years, "mid": message_id, "loc": job.location[:100],
        "sum": _public(extract_summary(job.description)), "req": _public(extract_requirements(job.description)),
    }


def export_jobs(meta: dict, path: str | Path) -> None:
    """jobs.json: the alerts of the last KEEP_DAYS, newest first, under readable names, for other programs
    (the state itself is megabytes of internal data). Alerts sent before Dec 30, 2026 have no location or text."""
    jobs = [{
        "id": sid, "title": s["t"], "company": s["co"], "location": s.get("loc"), "url": s["url"],
        "sent_at": s["ts"], "tier": s["tier"], "years_required": s["years"], "match_reason": s["why"],
        "source": s["src"], "summary": s.get("sum"), "requirements": s.get("req"),
    } for sid, s in sorted(meta.get("sent", {}).items(), key=lambda x: (x[1]["ts"], x[0]), reverse=True)]
    p = Path(path)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def collect(meta: dict, tg, now: datetime) -> int:
    """Read pending bot updates once. Returns how many feedback items were stored."""
    updates = tg.get_updates(offset=meta.get("tg_offset", 0) + 1)
    if updates is None:
        return 0
    by_mid = {str(s.get("mid")): sid for sid, s in meta.get("sent", {}).items() if s.get("mid")}
    fb, n = meta.setdefault("feedback", {}), 0
    for u in updates:
        meta["tg_offset"] = max(meta.get("tg_offset", 0), int(u.get("update_id", 0)))
        cq = u.get("callback_query")
        if cq:
            # buttons were removed (feedback is emoji reactions only); just stop the client's spinner
            tg.answer_callback(cq.get("id"), "סמנו 👍 או 👎 כריאקשן על ההודעה")
            continue
        mr = u.get("message_reaction")
        if mr and str(mr.get("chat", {}).get("id")) == str(tg.chat_id):
            sid = by_mid.get(str(mr.get("message_id")))
            emojis = {r.get("emoji") for r in mr.get("new_reaction") or [] if r.get("type") == "emoji"}
            v = 1 if emojis & POSITIVE else 0 if emojis & NEGATIVE else None
            if sid and v is not None:
                fb.setdefault(sid, {}).update({"v": v, "ts": iso(now), "via": "reaction"})
                n += 1
            continue
        msg = u.get("message")
        if not msg or str(msg.get("chat", {}).get("id")) != str(tg.chat_id) or not msg.get("text"):
            continue
        text = msg["text"][:500]
        if text.startswith("/"):
            continue
        sid = by_mid.get(str((msg.get("reply_to_message") or {}).get("message_id")))
        if sid:
            fb.setdefault(sid, {}).update({"note": text, "ts": iso(now)})
            n += 1
    return n


def remove_old_buttons(meta: dict, tg) -> int:
    """Once: strip the relevant / not-relevant buttons from alerts sent before feedback moved to reactions."""
    if meta.get("buttons_removed"):
        return 0
    n = 0
    for s in meta.get("sent", {}).values():
        if s.get("mid"):
            tg.edit_buttons(s["mid"], {"inline_keyboard": []})
            n += 1
    meta["buttons_removed"] = True
    return n


def prune(meta: dict, now: datetime) -> None:
    meta.pop("notes", None)  # free-text chat messages were stored by an earlier version; never keep them
    cut = iso(now - timedelta(days=KEEP_DAYS))
    meta["sent"] = {k: v for k, v in meta.get("sent", {}).items() if v.get("ts", "") >= cut}
    meta["feedback"] = {k: v for k, v in meta.get("feedback", {}).items() if k in meta["sent"]}
