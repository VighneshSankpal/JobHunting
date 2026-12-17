from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import llm, notify
from .collectors import ALL_SOURCES, collect_all
from .filters import evaluate
from .models import Job, parse_dt
from .store import Store

ROOT = Path(__file__).resolve().parent.parent


def load_yaml(name: str):
    with open(ROOT / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def jobs_from_json(path: str) -> list[Job]:
    out = []
    for d in json.load(open(path, encoding="utf-8")):
        d = dict(d)
        d["posted"] = parse_dt(d.get("posted"))
        out.append(Job(**d))
    return out


def process(jobs, cfg, store, bootstrap: bool):
    """Evaluate new jobs. Returns (instant_jobs, kept_for_digest_count, stats)."""
    a = cfg["alerts"]
    instant, seen_run = [], set()
    stats = dict(total=len(jobs), new=0, rejected=0, digest=0, instant=0)
    for job in jobs:
        if job.key in seen_run or store.seen(job.key):
            continue
        seen_run.add(job.key)
        stats["new"] += 1
        if job.kind == "page":                      # careers-page change notice: no scoring, own message
            store.add(job, "pending_pages")
            stats["pages"] = stats.get("pages", 0) + 1
            continue
        evaluate(job, cfg)

        lo, hi = cfg["scoring"]["llm_only_if_score_between"]
        if job.score and lo <= job.score <= hi:
            res = llm.rescore(job, cfg)
            if res:
                job.score = round(0.5 * job.score + 0.5 * res[0])
                job.reasons.insert(0, res[1])

        if job.score < a["digest_min_score"]:
            store.add(job, "rejected")
            stats["rejected"] += 1
        elif job.score >= a["instant_min_score"] and not bootstrap:
            store.add(job, "pending_digest")      # flipped to 'notified' once actually sent
            instant.append(job)
            stats["instant"] += 1
        else:
            store.add(job, "pending_digest")
            stats["digest"] += 1
    store.commit()
    return instant, stats


def send_instants(instant, cfg, store):
    cap = cfg["alerts"]["max_instant_per_run"]
    for job in sorted(instant, key=lambda j: -j.score)[:cap]:
        if notify.send_instant(job):
            store.set_status(job.key, "notified")
    # anything beyond the cap (or failed to send) simply stays 'pending_digest'
    store.commit()


def flush_digest(store, title, limit=25, footer=""):
    rows = store.pending_digest(limit)
    if not rows:
        print("[digest] nothing pending")
        return 0
    if notify.send_digest(rows, title=title, footer=footer):
        for r in rows:
            store.set_status(r[0], "digested")
        store.commit()
    return len(rows)


def flush_pages(store, limit=40):
    rows = store.pending_pages(limit)
    if rows and notify.send_pages(rows):
        for r in rows:
            store.set_status(r[0], "digested")
        store.commit()
    return len(rows)


def load_companies():
    """companies.yaml (hand-picked, Pune-targeted) + companies_extra.yaml (your cleaned lists)
    + companies_discovered.yaml (from jobalert.discover). Earlier files win on duplicates."""
    from .companies import load, merge
    parts = [load(ROOT / n) for n in ("companies.yaml", "companies_extra.yaml", "companies_discovered.yaml")
             if (ROOT / n).exists()]
    return merge(*parts)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="jobalert")
    ap.add_argument("--sources", default=",".join(ALL_SOURCES),
                    help=f"comma list of: {','.join(ALL_SOURCES)}")
    ap.add_argument("--db", default=str(ROOT / "state" / "jobs.db"))
    ap.add_argument("--digest", action="store_true", help="only send the pending digest, then exit")
    ap.add_argument("--dry-run", action="store_true", help="use a throw-away database")
    ap.add_argument("--from-json", help="read jobs from a JSON file instead of collecting (demo/tests)")
    args = ap.parse_args(argv)

    cfg, companies = load_yaml("config.yaml"), load_companies()
    db = args.db
    if args.dry_run:
        db = str(Path(tempfile.mkdtemp()) / "dry.db")
    store = Store(db)

    if args.digest:
        flush_digest(store, "Daily job digest")
        flush_pages(store)
        store.close()
        return 0

    bootstrap = store.is_new
    if args.from_json:
        jobs, errors = jobs_from_json(args.from_json), []
    else:
        jobs, errors = collect_all(cfg, companies, store, [s.strip() for s in args.sources.split(",")])
    instant, stats = process(jobs, cfg, store, bootstrap)
    print(f"[run] {datetime.now(timezone.utc):%Y-%m-%d %H:%M}Z  {stats}  errors={len(errors)}")

    if bootstrap and stats["digest"]:
        n = flush_digest(store, "Starter list: matching openings right now", limit=25,
                         footer="First run - these are already open, so apply to the top ones today. "
                                "From now on you will only get NEW postings.")
        print(f"[bootstrap] sent starter digest with {n} jobs")
    send_instants(instant, cfg, store)

    # Silence is the thing to fear: tell the user if collection broke.
    if not jobs and errors:
        notify.send_text("Job alert bot: every source failed this run. First error: " + errors[0][:300])
    store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
