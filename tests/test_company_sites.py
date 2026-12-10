import unittest
from urllib.parse import urlencode

from radar.config import load_config
from radar.fetchers.adam import Adam
from radar.fetchers.amazon import Amazon
from radar.fetchers.checkpoint import CheckPoint
from radar.fetchers.eightfold import Eightfold
from radar.fetchers.elbit import Elbit
from radar.fetchers.htmllinks import HtmlLinks
from radar.fetchers.manatal import Manatal
from radar.fetchers.radancy import Radancy
from radar.fetchers.rss import Rss
from radar.fetchers.topmatch import TopMatch
from radar.fetchers.wordpress import WordPress
from radar.run import Radar
from radar.state import State
from tests.test_fetchers_and_run import NOW, FakeHttp


class ParamHttp(FakeHttp):
    """FakeHttp that routes on the query string too, so paging can be tested."""

    def get_json(self, url, method="GET", params=None, **kw):
        return self._find(f"{url}?{urlencode(params or {})}")

    def get_text(self, url, params=None, **kw):
        return self._find(f"{url}?{urlencode(params or {})}")


AMAZON = {"hits": 1, "jobs": [{
    "id_icims": "10582850", "title": "Software Development Engineer", "company_name": "Annapurna Labs Ltd.",
    "city": "Haifa", "country_code": "ISR", "posted_date": "October 19, 2026", "job_path": "/en/jobs/10582850/sde",
    "description": "Build things.", "basic_qualifications": "- Bachelor's degree in CS", "preferred_qualifications": "- 3+ years of experience",
    "job_schedule_type": "full-time"}]}

EF_PAGE = {"data": {"count": 11, "positions": [
    {"id": i, "name": f"Software Engineer {i}", "locations": ["Israel, Tel Aviv, Herzliya"], "postedTs": 1792478398,
     "workLocationOption": "onsite"} for i in range(10)]}}
EF_PAGE2 = {"data": {"count": 11, "positions": [{"id": 10, "name": "Security Research Intern", "locations": ["Israel, Herzliya"],
                                                  "postedTs": 1792478398}]}}
EF_DETAIL = {"data": {"jobDescription": "<p>Students welcome</p>", "efcustomTextEmploymentType": ["Internship"],
                      "publicUrl": "https://jobs.example/10"}}

CP_POS = '''<div class="position"><div class="icons-position-container"><div class="shareMenu share-menu hidden">
  <a href="https://wa.me/?text=index.php?m=cpcareers&a=show&joborderid={jid}">WhatsApp</a></div></div>
  <a href="https://careers.checkpoint.com/index.php?m=cpcareers&a=show&joborderid={jid}">{title}</a>
  <div class="posInfo"><p>Israel: Tel Aviv-Yafo</p><p>R&amp;D <span>|</span> Full-time <span>|</span> Job ID: REF1</p></div></div>'''


def cp_page(start):
    if start == 0:
        return CP_POS.format(jid="0001", title="Junior Backend Developer") + CP_POS.format(jid="0002", title="Senior Pipeline Engineer")
    return ""


class TestCompanySites(unittest.TestCase):
    def test_amazon(self):
        c = {"id": "amazon-israel", "name": "Amazon Israel"}
        [j] = Amazon(FakeHttp({"amazon.jobs/en/search.json": AMAZON})).list_jobs(c)
        self.assertEqual((j.job_id, j.company, j.location, j.date_kind), ("10582850", "Annapurna Labs Ltd.", "Haifa, Israel", "relative"))
        self.assertEqual(j.url, "https://www.amazon.jobs/en/jobs/10582850/sde")
        self.assertIn("Preferred qualifications", j.description)

    def test_eightfold_pages_and_detail(self):
        http = ParamHttp({"start=10": EF_PAGE2, "pcsx/search": EF_PAGE, "position_details": EF_DETAIL})
        c = {"id": "microsoft-israel", "name": "Microsoft Israel", "host": "apply.careers.microsoft.com", "domain": "microsoft.com"}
        ef = Eightfold(http)
        jobs = ef.list_jobs(c)
        self.assertEqual(len(jobs), 11)
        j = ef.enrich(jobs[-1], c)
        self.assertEqual((j.employment, j.url, j.date_kind), ("Internship", "https://jobs.example/10", "published"))

    def test_checkpoint_skips_share_links(self):
        http = ParamHttp({"start=0": cp_page(0), "start=10": cp_page(10)})
        jobs = CheckPoint(http).list_jobs({"id": "check-point", "name": "Check Point"})
        self.assertEqual([(j.job_id, j.title) for j in jobs], [("0001", "Junior Backend Developer"), ("0002", "Senior Pipeline Engineer")])
        self.assertEqual((jobs[0].location, jobs[0].employment), ("Tel Aviv-Yafo, Israel", "Full-time"))

    def test_wordpress_pages_until_short_page(self):
        post = {"id": 7, "title": {"rendered": "Full-Stack Developer &#8211; Junior"}, "link": "https://x.co.il/careers/7/",
                "content": {"rendered": "<p>No experience required</p>"}, "date_gmt": "2026-10-19T15:50:09"}
        http = ParamHttp({"page=1&": [post] * 100, "page=2&": [dict(post, id=8)]})
        jobs = WordPress(http).list_jobs({"id": "comblack", "name": "Comblack", "host": "x.co.il", "rest_base": "careers"})
        self.assertEqual(sorted(j.job_id for j in jobs), ["7", "8"])
        self.assertEqual((jobs[0].title, jobs[0].location, jobs[0].date_kind), ("Full-Stack Developer – Junior", "Israel", "published"))
        self.assertEqual(jobs[0].posted_at.isoformat(), "2026-10-19T15:50:09+00:00")
        # UCL re-dates every post at once: its dates are ignored
        jobs = WordPress(http).list_jobs({"id": "ucl", "name": "UCL", "host": "x.co.il", "rest_base": "jobs", "dates": False})
        self.assertEqual((jobs[0].posted_at, jobs[0].date_kind), (None, "unknown"))

    def test_rss_feed_and_job_page(self):
        item = ("<item><title>דרוש/ה מפתח/ת C# ג&#8217;וניור</title><link>https://b.x.com/job/junior-csharp/</link>"
                "<guid isPermaLink=\"false\">https://b.x.com/?post_type=job&#038;p=20632</guid>"
                "<pubDate>Sun, 25 Oct 2026 14:13:28 +0000</pubDate></item>")
        page = '<div class="jobs-slider">other jobs</div><div class="job"><ul><li>עד שנתיים ניסיון ב-C#</li></ul></div>'
        http = FakeHttp({"paged=2": "<rss></rss>", "feed/": f"<rss>{item}</rss>", "/job/junior-csharp/": page})
        c = {"id": "log-on", "name": "Log-On", "feed_url": "https://b.x.com/feed/?post_type=job", "desc_selector": "div.job"}
        [j] = Rss(http).list_jobs(c)
        self.assertEqual((j.job_id, j.title, j.date_kind), ("20632", "דרוש/ה מפתח/ת C# ג’וניור", "published"))
        self.assertEqual(j.posted_at.isoformat(), "2026-10-25T14:13:28+00:00")
        self.assertEqual(Rss(http).enrich(j, c).description, "• עד שנתיים ניסיון ב-C#")
        # WordPress's "The post ... appeared first on ..." stub is not job text: the job page is still read
        stub = '<p>The post <a href="https://b.x.com/job/junior-csharp/">x</a> appeared first on <a href="https://b.x.com">y</a>.</p>\n'
        item2 = item.replace("</item>", f"<description><![CDATA[{stub}]]></description>"
                             f"<content:encoded><![CDATA[{stub}]]></content:encoded></item>")
        [j] = Rss(FakeHttp({"paged=2": "<rss></rss>", "feed/": f"<rss>{item2}</rss>", "/job/junior-csharp/": page})).list_jobs(c)
        self.assertEqual(j.description, "")
        self.assertEqual(Rss(http).enrich(j, c).description, "• עד שנתיים ניסיון ב-C#")
        # Matrix re-imports every job daily, so its pubDate is ignored
        [j] = Rss(http).list_jobs({**c, "dates": False})
        self.assertEqual((j.posted_at, j.date_kind), (None, "unknown"))
        # Matrix's feed carries the job text; its job pages are not read
        item = ("<item><title>מפתח/ת Java</title><link>https://m.co.il/jobs/x/</link><guid>/jobs/x/</guid>"
                "<description><![CDATA[לחברה פיננסית]]></description>"
                "<content:encoded><![CDATA[<p>שנה ניסיון ב-Java<br />\nאנגלית</p>]]></content:encoded></item>")
        [j] = Rss(FakeHttp({"feed/": f"<rss>{item}</rss>"})).list_jobs({**c, "dates": False})
        self.assertEqual(j.job_id, "x")
        self.assertIn("לחברה פיננסית", j.description)
        self.assertIn("שנה ניסיון ב-Java", j.description)
        self.assertIs(Rss(FakeHttp({})).enrich(j, c), j)

    def test_manatal(self):
        data = {"next": None, "results": [{"id": 1, "hash": "QWR35XXW", "position_name": "Full Stack Engineer",
                                           "location_display": "Tel Aviv, Israel", "description": "<p>React</p>"}]}
        [j] = Manatal(FakeHttp({"career-page/cydome/jobs": data})).list_jobs({"id": "cydome", "name": "Cydome", "token": "cydome"})
        self.assertEqual((j.url, j.location, j.description), ("https://www.careers-page.com/cydome/job/QWR35XXW", "Tel Aviv, Israel", "React"))

    def test_htmllinks_takes_first_non_empty_link_text(self):
        page = '<a href="/job-offer/full-stack/"><img></a><a href="/job-offer/full-stack/">Full-Stack Engineer</a><a href="/about/">x</a>'
        c = {"id": "m", "name": "M", "list_url": "https://m.ai/careers/", "link_pattern": "/job-offer/([^/]+)/?$"}
        [j] = HtmlLinks(FakeHttp({"m.ai/careers": page})).list_jobs(c)
        self.assertEqual((j.job_id, j.title, j.url), ("full-stack", "Full-Stack Engineer", "https://m.ai/job-offer/full-stack/"))
        # Logica: category and area sit inside the link in <span class="metas">
        page = '<a href="https://l.com/jobs/21184/">Junior Full Stack Developer <span class="metas"><span>פיתוח</span> גוש דן</span></a>'
        c = {"id": "l", "name": "L", "list_url": "https://l.com/jobs/", "link_pattern": r"/jobs/(\d+)/?$", "title_drop": "span.metas"}
        [j] = HtmlLinks(FakeHttp({"l.com/jobs/": page})).list_jobs(c)
        self.assertEqual((j.job_id, j.title), ("21184", "Junior Full Stack Developer"))

    def test_htmllinks_card_title_and_inline_requirements(self):
        # Moveo: the link is a "View Details" button; the title sits in the card
        page = ('<div class="w-dropdown"><div class="job-titel">Data Developer</div><nav><p>Ramat Gan</p>'
                '<a href="/jobs/data-dev">View Details</a></nav></div>')
        c = {"id": "mv", "name": "Moveo", "list_url": "https://mv.com/", "link_pattern": r"^/jobs/([^/?#]+)$",
             "card": "div.w-dropdown", "card_title": ".job-titel"}
        http = FakeHttp({"mv.com/jobs/data-dev": '<main><ul><li><strong>3+ years</strong> of experience with SQL</li></ul></main>',
                         "mv.com/": page})
        [j] = HtmlLinks(http).list_jobs(c)
        self.assertEqual((j.job_id, j.title, j.url), ("data-dev", "Data Developer", "https://mv.com/jobs/data-dev"))
        self.assertEqual(HtmlLinks(http).enrich(j, c).description, "3+ years of experience with SQL")

    def test_adam_job_items(self):
        # Yael Group: every job on one page; the job's URL is only in the share button's data-copy
        card = ('<div class="job_item" data-title="{t}"><div class="job_header"><h3 class="job_title">{t}</h3>'
                '<button class="share_link" data-copy="https://y.com/jobs/{k}/{n}/"></button></div>'
                '<div class="col-md-8 job_description"><p>דרישות התפקיד</p><ul><li>השכלה רלוונטית</li></ul></div>'
                '<div class="more_info"><strong>מידע נוסף</strong><span>אזור : ירושלים יו"ש</span><span>מיקום : ירושלים</span>'
                '<span>תאריך פרסום : 29/11/2026</span><span>סוג משרה : משרה מלאה</span></div></div>')
        page = card.format(t="מפתח/ת תוכנה גוניור", k="order", n=26154) + card.format(t="מפתח/ת Backend", k="korn_order", n=16934)
        c = {"id": "y", "name": "Yael Group", "list_url": "https://y.com/jobs/"}
        a, b = Adam(FakeHttp({"y.com/jobs/": page})).list_jobs(c)
        self.assertEqual((a.job_id, a.title, a.url), ("26154", "מפתח/ת תוכנה גוניור", "https://y.com/jobs/order/26154/"))
        self.assertEqual((a.location, a.posted_at.date().isoformat(), a.employment), ('ירושלים, ירושלים יו"ש, Israel', "2026-11-29", "משרה מלאה"))
        self.assertIn("השכלה רלוונטית", a.description)
        self.assertEqual(b.job_id, "korn_order-16934")

    def test_htmllinks_more_pages_and_title_strip(self):
        # Quality AI (SuccessFactors search, 25 per page): later pages are read too; a missing one ends the list
        p1 = '<a href="/job/Petach-_-Tikva-24344-Junior-Software-Integrator/61739144/">24344 - Junior Software Integrator</a>'
        p2 = '<a href="/job/Petach-_-Tikva-24502-Full-Stack-Developer/61802544/">24502 - Full Stack Developer</a>'
        c = {"id": "q", "name": "Quality AI", "list_url": "https://q.com/p1", "more_urls": ["https://q.com/p2", "https://q.com/p3"],
             "link_pattern": r"^/job/[^/]+/(\d+)/$", "title_strip": r"^\d+\s*-\s*"}
        jobs = HtmlLinks(FakeHttp({"q.com/p1": p1, "q.com/p2": p2})).list_jobs(c)
        self.assertEqual([(j.job_id, j.title) for j in jobs],
                         [("61739144", "Junior Software Integrator"), ("61802544", "Full Stack Developer")])
        self.assertEqual(jobs[1].url, "https://q.com/job/Petach-_-Tikva-24502-Full-Stack-Developer/61802544/")

    def test_topmatch(self):
        data = {"positions": [{"compPositionID": 199462, "jobTitleText": "מפתח.ת AI ג׳וניור ", "activationDate": "2026-10-21T09:29:15.23",
                               "description": "<p>Python, SQL</p>", "displayLocation": "איכילוב"}], "responseStatus": 1}
        c = {"id": "ichilov", "name": "Ichilov", "token": "GUID", "site": "ichilovEmployeeReferral"}
        [j] = TopMatch(FakeHttp({"position/Search/GUID": data})).list_jobs(c)
        self.assertEqual((j.title, j.location, j.description, j.date_kind), ("מפתח.ת AI ג׳וניור", "איכילוב, Israel", "Python, SQL", "published"))
        self.assertEqual(j.posted_at.isoformat(), "2026-10-21T09:29:15+03:00")
        self.assertIn("compPositionID=199462&affiliateGUID=GUID", j.url)
        bad = {"positions": [], "responseStatus": 2, "errorDescription": "Execution error"}
        with self.assertRaises(ValueError):
            TopMatch(FakeHttp({"position/Search/GUID": bad})).list_jobs(c)

    def test_radancy_keeps_israel_cards_including_multiple_locations(self):
        card = '<a class="sr-item" href="/job/{city}/{slug}/27595/{id}"><h2>{t}</h2><span class="job-location">{loc}</span></a>'
        html = "".join([card.format(city="petah-tikva", slug="be", id=1, t="Back End Engineer 1", loc="Multiple Locations"),
                        card.format(city="petah-tikva", slug="pm", id=2, t="Product Manager", loc="Petach Tikva, Israel"),
                        card.format(city="mountain-view", slug="x", id=3, t="Engineer", loc="Mountain View, California")])
        jobs = Radancy(FakeHttp({"search-jobs/results": {"results": html}})).list_jobs({"id": "intuit", "name": "Intuit", "host": "jobs.intuit.com"})
        self.assertEqual([(j.job_id, j.location) for j in jobs],
                         [("1", "Petah Tikva, Israel (Multiple Locations)"), ("2", "Petach Tikva, Israel")])
        self.assertEqual(jobs[0].url, "https://jobs.intuit.com/job/petah-tikva/be/27595/1")

    def test_elbit_feed(self):
        feed = [{"jobId": 19831, "jobTitle": "Junior QA Engineer", "openDate": "2026-10-20T08:46:00", "status": 1,
                 "description": "&lt;p&gt;Test our C2 software&lt;/p&gt;", "requirements": "&lt;p&gt;BSc in CS&lt;/p&gt;",
                 "employerName": "יבשה", "area": "Sharon", "extendedProperties": [{"PropertyName": "Cities", "Value": "966"}]},
                {"jobId": 2, "jobTitle": "Closed", "status": 0}]
        [j] = Elbit(FakeHttp({"cron/jobs.json": feed})).list_jobs({"id": "elbit", "name": "Elbit Systems"})
        self.assertEqual((j.title, j.company, j.location), ("Junior QA Engineer", "Elbit Systems · יבשה", "Sharon, Israel"))
        self.assertEqual(j.url, "https://elbitsystemscareer.com/job/?jid=19831")
        self.assertIn("BSc in CS", j.description)
        self.assertEqual(j.posted_at.isoformat(), "2026-10-20T08:46:00+03:00")

    def test_bad_job_does_not_stop_the_run(self):
        http = ParamHttp({"start=10": EF_PAGE2, "pcsx/search": EF_PAGE, "position_details": EF_DETAIL})
        c = {"id": "ms", "name": "MS", "ats": "eightfold", "host": "h", "domain": "d", "tier": 1}
        r = Radar(load_config(None), [c], State(), http, now=NOW, dry_run=True)
        r.clf.classify = lambda j: (_ for _ in ()).throw(TypeError("boom"))
        out = r.run(0)
        self.assertEqual(out["errors"], [])


if __name__ == "__main__":
    unittest.main()
