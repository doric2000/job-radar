from __future__ import annotations

import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from ..models import Job
from ..textutil import html_to_text


class Adam:
    """WordPress career pages fed by the Adam ATS plugin (Yael Group, yaelgroup.com/jobs/): one page holds every
    open job as div.job_item, with the title (h3.job_title), the text (.job_description), a "more info" box
    (מיקום / אזור / תאריך פרסום dd/mm/yyyy / מספר משרה) and the job's own URL only in the share button's
    data-copy (the job pages are /jobs/order/N/ and /jobs/korn_order/N/). The date has day precision.
    Config: list_url."""

    name = "adam"

    def __init__(self, http):
        self.http = http

    def list_jobs(self, c: dict) -> list[Job]:
        soup = BeautifulSoup(self.http.get_text(c["list_url"]), "html.parser")
        out: dict[str, Job] = {}
        for card in soup.select("div.job_item"):
            info = {}
            for s in card.select(".more_info span"):
                k, _, v = s.get_text(" ", strip=True).partition(":")
                info[k.strip()] = v.strip()
            copy = card.select_one("[data-copy]")
            url = copy["data-copy"] if copy else ""
            m = re.search(r"/jobs/([a-z_]+)/(\d+)", url)
            if not m:
                continue
            # the two job kinds have their own number ranges, so the kind is part of the id
            jid = m.group(2) if m.group(1) == "order" else f"{m.group(1)}-{m.group(2)}"
            title = card.select_one(".job_title")
            try:
                when = datetime.strptime(info.get("תאריך פרסום", ""), "%d/%m/%Y").replace(tzinfo=timezone.utc)
            except ValueError:
                when = None
            desc = card.select_one(".job_description")
            out[jid] = Job(
                company_id=c["id"], company=c["name"], job_id=jid,
                title=(title.get_text(" ", strip=True) if title else card.get("data-title", "")).strip(), url=url,
                location=", ".join(x for x in (info.get("מיקום"), info.get("אזור"), "Israel") if x),
                description=html_to_text(str(desc)) if desc else "", posted_at=when,
                date_kind="relative" if when else "unknown", date_source="adam.תאריך פרסום" if when else "",
                employment=info.get("סוג משרה", ""), source=self.name,
            )
        return list(out.values())

    def enrich(self, job: Job, c: dict) -> Job:
        return job
