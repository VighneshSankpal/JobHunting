"""Rule-based filter + score. Returns a score 0-100 (0 = rejected) with tags/reasons."""
from __future__ import annotations

import re
from typing import Optional

from .models import Job

STRONG_ROLE = ["machine learning", "ml ", "ml engineer", "ai engineer", "ai/ml", "aiml",
               "artificial intelligence", "data scien", "nlp", "generative ai", "genai",
               "llm", "deep learning", "computer vision", "mlops"]


def kw_match(text: str, kw: str) -> bool:
    """Keyword match with a start-of-word boundary; short keywords need a full-word match."""
    kw = kw.strip().lower()
    if not kw:
        return False
    pat = r"(?<![a-z0-9])" + re.escape(kw)
    if len(kw) <= 3:
        pat += r"(?![a-z0-9])"
    return re.search(pat, text.lower()) is not None


def any_kw(text: str, kws) -> Optional[str]:
    for k in kws:
        if kw_match(text, k):
            return k
    return None


_YEARS = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|–|to)?\s*(\d{1,2})?\s*\+?\s*(?:years?|yrs?)\b", re.I)


def min_years_required(text: str) -> Optional[int]:
    """Largest 'minimum years of experience' mentioned near the word 'experience'."""
    found = []
    t = text.lower()
    for m in _YEARS.finditer(t):
        ctx = t[max(0, m.start() - 60): m.end() + 60]
        if "experience" not in ctx and "exp" not in ctx:
            continue
        found.append(int(m.group(1)))
    return max(found) if found else None


def evaluate(job: Job, cfg: dict) -> Job:
    """Fill job.score / tags / reasons. score == 0 means rejected."""
    roles, locs, lvl, alerts = cfg["roles"], cfg["locations"], cfg["level"], cfg["alerts"]
    title = job.title or ""
    desc = job.description or ""
    blob = f"{title}\n{desc}"
    job.score, job.tags, job.reasons = 0, [], []

    # Careers-page watch notices are not jobs; always go to the digest.
    if job.kind == "page":
        job.score, job.tags = alerts["digest_min_score"] + 5, ["page-changed"]
        return job

    # 1. role
    if not any_kw(title, roles["include_title"]):
        job.reasons.append("title not in target roles")
        return job
    bad = any_kw(title, roles["exclude_title"])
    if bad:
        job.reasons.append(f"excluded title keyword: {bad.strip()}")
        return job

    # 2. freshness
    age = job.age_days
    if age is not None and age > alerts["max_age_days"]:
        job.reasons.append(f"posted {age:.0f} days ago")
        return job

    # 3. location
    loc = (job.location or "").lower()
    score = 0
    in_mh = any_kw(loc, locs["include"])
    if in_mh:
        score += 25 if "pune" in loc or "pimpri" in loc or "hinjewadi" in loc else 15
        job.tags.append("pune" if score == 25 else "maharashtra")
    elif job.location_verified:
        score += 15                       # source already filtered by Pune/Maharashtra
        job.tags.append("maharashtra*")
    elif (any_kw(loc, locs["remote_keywords"]) or not loc.strip()
          or loc.strip(" ,.") in ("india", "in", "ind")):    # country-only = unspecified city
        score += 5
        job.tags.append("remote/unspecified")
    else:
        job.reasons.append("outside target locations")
        return job

    # 4. level
    fresher_in_title = any_kw(title, lvl["fresher_signals"])
    fresher_in_text = any_kw(desc, lvl["fresher_signals"])
    yrs = min_years_required(desc)
    if fresher_in_title:
        score += 30
        job.tags.append("fresher/intern")
    else:
        if yrs is not None and yrs > lvl["max_min_years"]:
            job.reasons.append(f"needs {yrs}+ years experience")
            job.score = 0
            return job
        if fresher_in_text:
            score += 18
            job.tags.append("fresher-in-text")
        elif yrs is not None and yrs <= lvl["max_min_years"]:
            score += 12
        elif lvl.get("keep_unspecified_level", True):
            job.tags.append("level-unspecified")
        else:
            job.reasons.append("no fresher signal")
            return job

    # 5. role strength
    score += 35 if any_kw(title, STRONG_ROLE) else 25 if any_kw(title, ["data analy", "data engineer"]) else 12

    # 6. recency bonus
    if age is not None and age <= 2:
        score += 5
        job.tags.append("new")

    # remote / unspecified location can never be an instant alert
    if "remote/unspecified" in job.tags:
        score = min(score, alerts["instant_min_score"] - 5)

    job.score = max(0, min(100, score))
    return job
