"""Change-detection for careers pages that have no API (hundreds of them, so it must be fast and quiet).

* Pages are fetched concurrently with a short timeout.
* A page only triggers a notice the FIRST time it changes after being stable. A page that changes on
  every visit (rotating banners, timestamps, A/B tests) is treated as noise and stays silent until it
  has been stable again.
* Limitation: many big-company careers sites render jobs with JavaScript. We only see the empty shell,
  so a change in the job list is invisible. For those companies rely on LinkedIn/Naukri/Adzuna/email alerts.
"""
from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable

import requests

from ..models import Job

UA = {"User-Agent": "Mozilla/5.0 (job-alert-bot; personal use)"}
TIMEOUT = 15
WORKERS = 16


def _visible_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?s)<!--.*?-->", " ", html)
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\d{1,2}[:/.-]\d{1,2}[:/.-]\d{2,4}|\b\d{9,}\b|\b20\d\d\b", " ", text)  # dates/ids = noise
    return re.sub(r"\s+", " ", text).strip().lower()


def _fetch(company: dict):
    try:
        r = requests.get(company["url"], headers=UA, timeout=TIMEOUT)
        r.raise_for_status()
        return company, hashlib.sha1(_visible_text(r.text).encode()).hexdigest()
    except Exception:
        return company, None


def collect(companies: list, store) -> Iterable[Job]:
    pages = [c for c in companies if c.get("ats") == "page" and c.get("url")]
    if not pages:
        return
    with ThreadPoolExecutor(WORKERS) as ex:           # network only; SQLite is touched afterwards, single thread
        results = list(ex.map(_fetch, pages))
    failed = 0
    for company, digest in results:
        if digest is None:
            failed += 1
            continue
        old, streak = store.get_page(company["url"])
        if old is None:                                # first sighting: remember it, say nothing
            store.set_page(company["url"], digest, 0)
        elif old != digest:
            store.set_page(company["url"], digest, streak + 1)
            if streak == 0:                            # first change after a stable period
                yield Job(source="page", company=company["name"], title="Careers page changed",
                          location="", url=company["url"], description=digest[:12], kind="page")
        elif streak:
            store.set_page(company["url"], digest, 0)  # stable again -> can notify on the next change
    print(f"[pages] checked {len(pages)} pages, {failed} unreachable")
