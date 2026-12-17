from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    key         TEXT PRIMARY KEY,
    first_seen  REAL NOT NULL,
    source      TEXT, company TEXT, title TEXT, location TEXT, url TEXT,
    score       INTEGER DEFAULT 0,
    tags        TEXT DEFAULT '',
    status      TEXT NOT NULL      -- rejected | pending_digest | notified | digested
);
CREATE TABLE IF NOT EXISTS pages (url TEXT PRIMARY KEY, digest TEXT, checked REAL, streak INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS applications (
    key TEXT PRIMARY KEY, applied_on REAL, status TEXT, follow_up REAL, note TEXT
);
"""


class Store:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.is_new = not Path(path).exists()
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)
        cols = [r[1] for r in self.db.execute("PRAGMA table_info(pages)")]
        if "streak" not in cols:                     # database created by an older version
            self.db.execute("ALTER TABLE pages ADD COLUMN streak INTEGER DEFAULT 0")
        if not self.is_new:
            self.is_new = self.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0

    def seen(self, key: str) -> bool:
        return self.db.execute("SELECT 1 FROM jobs WHERE key=?", (key,)).fetchone() is not None

    def add(self, job: Job, status: str):
        self.db.execute(
            "INSERT OR IGNORE INTO jobs(key,first_seen,source,company,title,location,url,score,tags,status)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (job.key, time.time(), job.source, job.company, job.title, job.location,
             job.url, job.score, ",".join(job.tags), status),
        )

    def set_status(self, key: str, status: str):
        self.db.execute("UPDATE jobs SET status=? WHERE key=?", (status, key))

    def pending_digest(self, limit: int = 25):
        rows = self.db.execute(
            "SELECT key,source,company,title,location,url,score,tags FROM jobs "
            "WHERE status='pending_digest' ORDER BY score DESC, first_seen DESC LIMIT ?", (limit,)
        ).fetchall()
        return rows

    def get_page(self, url: str):
        """(last digest or None, consecutive-change streak)"""
        r = self.db.execute("SELECT digest, streak FROM pages WHERE url=?", (url,)).fetchone()
        return (r[0], r[1] or 0) if r else (None, 0)

    def set_page(self, url: str, digest: str, streak: int):
        self.db.execute("INSERT OR REPLACE INTO pages(url,digest,checked,streak) VALUES (?,?,?,?)",
                        (url, digest, time.time(), streak))

    def pending_pages(self, limit: int = 40):
        return self.db.execute(
            "SELECT key, company, url FROM jobs WHERE status='pending_pages' "
            "ORDER BY first_seen DESC LIMIT ?", (limit,)).fetchall()

    def commit(self):
        self.db.commit()

    def close(self):
        self.db.commit()
        self.db.close()
