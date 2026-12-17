"""Adzuna India job-search API (free tier). Needs ADZUNA_APP_ID and ADZUNA_APP_KEY."""
from __future__ import annotations

import os
from typing import Iterable

import requests

from ..models import Job, parse_dt


def adzuna(cfg: dict) -> Iterable[Job]:
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        print("[adzuna] ADZUNA_APP_ID / ADZUNA_APP_KEY not set - skipping")
        return
    a = cfg.get("adzuna", {})
    for where in a.get("locations", ["Pune", "Mumbai"]):
        for what in a.get("queries", ["data scientist", "machine learning", "data analyst", "data engineer"]):
            for page in range(1, a.get("pages", 1) + 1):
                try:
                    r = requests.get(
                        f"https://api.adzuna.com/v1/api/jobs/in/search/{page}", timeout=25,
                        params={"app_id": app_id, "app_key": app_key, "what": what, "where": where,
                                "max_days_old": a.get("max_days_old", 3), "sort_by": "date",
                                "results_per_page": 50, "content-type": "application/json"})
                    r.raise_for_status()
                except Exception as e:
                    print(f"[adzuna] '{what}' in {where} page {page} failed: {e}")
                    break
                results = r.json().get("results", [])
                for j in results:
                    yield Job(
                        source="adzuna", company=(j.get("company") or {}).get("display_name", "Unknown"),
                        title=j.get("title", ""), location=(j.get("location") or {}).get("display_name", where),
                        url=j.get("redirect_url", ""), description=j.get("description", ""),
                        posted=parse_dt(j.get("created")), location_verified=True)
                if len(results) < 50:
                    break
