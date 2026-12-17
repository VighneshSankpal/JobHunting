from __future__ import annotations

from . import aggregators, apify_jobs, gmail_alerts, pages
from .ats import COLLECTORS as ATS_COLLECTORS

ALL_SOURCES = ["ats", "gmail", "adzuna", "apify", "pages"]


def collect_all(cfg: dict, companies: list, store, sources: list[str]):
    """Run the selected source groups. Returns (jobs, errors). One failing source never stops the rest."""
    jobs, errors = [], []

    def run(label, gen_factory):
        n = 0
        try:
            for j in gen_factory():
                jobs.append(j)
                n += 1
            print(f"[{label}] {n} postings")
        except Exception as e:
            errors.append(f"{label}: {e}")
            print(f"[{label}] ERROR {e}")

    if "ats" in sources:
        for c in companies:
            fn = ATS_COLLECTORS.get(c.get("ats"))
            if fn:
                run(f"{c['ats']}:{c['name']}", lambda c=c, fn=fn: fn(c))
    if "gmail" in sources:
        run("gmail", lambda: gmail_alerts.collect(cfg))
    if "adzuna" in sources:
        run("adzuna", lambda: aggregators.adzuna(cfg))
    if "apify" in sources:
        run("apify", lambda: apify_jobs.collect(cfg))
    if "pages" in sources:
        run("pages", lambda: pages.collect(companies, store))
    return jobs, errors
