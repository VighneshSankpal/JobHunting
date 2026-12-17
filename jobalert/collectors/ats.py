"""Collectors for public ATS job-board APIs (no auth, no scraping fight)."""
from __future__ import annotations

import html as _html
import re
from typing import Iterable

import requests

from ..models import Job, parse_dt

UA = {"User-Agent": "Mozilla/5.0 (job-alert-bot; personal use)"}


def _get(url, **kw):
    r = requests.get(url, headers=UA, timeout=25, **kw)
    r.raise_for_status()
    return r.json()


def _text(s: str) -> str:
    s = _html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def greenhouse(company: dict) -> Iterable[Job]:
    slug = company["slug"]
    data = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
    for j in data.get("jobs", []):
        yield Job(
            source=f"greenhouse:{slug}", company=company["name"], title=j.get("title", ""),
            location=(j.get("location") or {}).get("name", ""), url=j.get("absolute_url", ""),
            description=_text(j.get("content", "")), posted=parse_dt(j.get("updated_at")))


def lever(company: dict) -> Iterable[Job]:
    slug = company["slug"]
    data = _get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    for j in data:
        cats = j.get("categories") or {}
        loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        yield Job(
            source=f"lever:{slug}", company=company["name"], title=j.get("text", ""),
            location=loc or "", url=j.get("hostedUrl", ""),
            description=j.get("descriptionPlain") or _text(j.get("description", "")),
            posted=parse_dt(j.get("createdAt")))


def ashby(company: dict) -> Iterable[Job]:
    slug = company["slug"]
    data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        yield Job(
            source=f"ashby:{slug}", company=company["name"], title=j.get("title", ""),
            location=j.get("location", "") or "", url=j.get("jobUrl", ""),
            description=j.get("descriptionPlain") or _text(j.get("descriptionHtml", "")),
            posted=parse_dt(j.get("publishedAt")))


def smartrecruiters(company: dict) -> Iterable[Job]:
    slug = company["slug"]
    offset = 0
    while True:
        data = _get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                    params={"country": "in", "limit": 100, "offset": offset})
        items = data.get("content", [])
        for j in items:
            loc = j.get("location") or {}
            loc_s = ", ".join(x for x in [loc.get("city"), loc.get("region"), loc.get("country", "").upper()] if x)
            yield Job(
                source=f"smartrecruiters:{slug}", company=company["name"], title=j.get("name", ""),
                location=loc_s, url=f"https://jobs.smartrecruiters.com/{slug}/{j.get('id', '')}",
                description=(j.get("function") or {}).get("label", "") + " " +
                            (j.get("experienceLevel") or {}).get("label", ""),
                posted=parse_dt(j.get("releasedDate")))
        offset += 100
        if offset >= data.get("totalFound", 0) or not items:
            break


def workable(company: dict) -> Iterable[Job]:
    slug = company["slug"]
    data = _get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", params={"details": "true"})
    for j in data.get("jobs", []):
        loc = ", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x)
        yield Job(
            source=f"workable:{slug}", company=company["name"], title=j.get("title", ""),
            location=loc, url=j.get("url") or j.get("shortlink", ""),
            description=_text(j.get("description", "")), posted=parse_dt(j.get("published_on")))


COLLECTORS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby,
              "smartrecruiters": smartrecruiters, "workable": workable}
