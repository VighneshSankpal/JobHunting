"""LinkedIn / Naukri / Glassdoor via ready-made Apify actors.

Why Apify: these portals block direct scraping and can ban your own account. The actors run on
Apify's infrastructure with proxies, so your logins are never involved.

Actors (valig/*, ~$0.40 per 1,000 jobs + $0.001 per start). Their input schemas were read from the
Apify store; output fields are not declared by the actors, so mapping below is tolerant and
unmapped items are logged. Check the first run's log and adjust FIELD_CANDIDATES if needed.
"""
from __future__ import annotations

import os
from typing import Iterable

import requests

from ..models import Job, parse_dt

API = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"

FIELD_CANDIDATES = {
    "title": ["title", "jobTitle", "job_title", "position", "name"],
    "company": ["company", "companyName", "company_name", "employer", "organization", "companyname"],
    "location": ["location", "jobLocation", "job_location", "place", "locations", "city"],
    "url": ["url", "jobUrl", "job_url", "link", "jobLink", "applyUrl", "apply_url", "jdURL"],
    "description": ["description", "descriptionText", "jobDescription", "job_description", "snippet",
                    "shortDescription", "summary"],
    "posted": ["postedAt", "postedDate", "posted", "datePosted", "publishedAt", "createdAt",
               "listedAt", "postedTime", "date", "footerPlaceholderLabel", "createdDate"],
    "experience": ["experience", "experienceText", "exp", "experienceRequired", "experienceLevel"],
}


def _pick(item: dict, field: str):
    for k in FIELD_CANDIDATES[field]:
        v = item.get(k)
        if v not in (None, "", [], {}):
            if isinstance(v, list):
                v = ", ".join(str(x) for x in v)
            elif isinstance(v, dict):
                v = v.get("name") or v.get("label") or v.get("text") or str(v)
            return v
    return ""


def _build_input(site: str, keyword: str, location: str, limit: int, hours: int) -> dict:
    days = max(1, round(hours / 24))
    if site == "linkedin":
        date = "r86400" if days <= 1 else "r604800" if days <= 7 else "r2592000"
        return {"keywords": keyword, "location": location, "datePosted": date, "limit": limit}
    if site == "naukri":
        age = "1" if days <= 1 else "3" if days <= 3 else "7" if days <= 7 else "15"
        return {"keywords": keyword, "location": location, "jobAge": age, "sort": "f",
                "experience": 0, "limit": limit}
    if site == "glassdoor":
        return {"keywords": keyword, "location": location, "daysOld": days,
                "sortBy": "date_desc", "limit": limit}
    raise ValueError(site)


ACTORS = {
    "linkedin": "valig~linkedin-jobs-scraper",
    "naukri": "valig~naukri-jobs-scraper",
    "glassdoor": "valig~glassdoor-jobs-scraper",
}


def collect(cfg: dict) -> Iterable[Job]:
    token = os.getenv("APIFY_TOKEN")
    acfg = cfg.get("apify", {})
    if not token:
        print("[apify] APIFY_TOKEN not set - skipping LinkedIn/Naukri/Glassdoor actors")
        return
    unmapped = 0
    for site in acfg.get("sites", ["linkedin", "naukri"]):
        for loc in acfg.get("locations", ["Pune"]):
            for kw in acfg.get("keywords", ["data scientist"]):
                body = _build_input(site, kw, loc, acfg.get("limit", 30), acfg.get("max_age_hours", 24))
                try:
                    r = requests.post(API.format(actor=ACTORS[site]), params={"token": token},
                                      json=body, timeout=280)
                    r.raise_for_status()
                    items = r.json()
                except Exception as e:  # one bad run should not kill the others
                    print(f"[apify] {site} '{kw}' in {loc} failed: {e}")
                    continue
                for it in items:
                    title, url = _pick(it, "title"), _pick(it, "url")
                    if not title or not url:
                        unmapped += 1
                        if unmapped <= 3:
                            print(f"[apify] could not map item keys={list(it)[:15]}")
                        continue
                    desc = str(_pick(it, "description"))
                    exp = str(_pick(it, "experience"))
                    if exp:
                        if exp.replace("-", "").replace(" ", "").isdigit():
                            exp += " years"
                        desc = f"Experience: {exp}. {desc}"
                    yield Job(source=f"apify:{site}", company=str(_pick(it, "company")) or "Unknown",
                              title=str(title), location=str(_pick(it, "location")) or loc,
                              url=str(url), description=desc,
                              posted=parse_dt(_pick(it, "posted")), location_verified=True)
