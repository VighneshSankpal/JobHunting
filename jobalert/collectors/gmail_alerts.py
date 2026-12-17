"""Read LinkedIn / Naukri / Glassdoor job-alert emails from Gmail (IMAP, read-only).

Setup (free, zero ban risk): on each site create saved searches (Pune/Maharashtra, entry level /
0-1 yrs, your role keywords) with INSTANT or daily email alerts. Then give this script a Gmail
App Password (Google Account > Security > 2-Step Verification > App passwords).
Env: GMAIL_ADDRESS, GMAIL_APP_PASSWORD
"""
from __future__ import annotations

import email
import imaplib
import os
import re
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from html.parser import HTMLParser
from typing import Iterable
from urllib.parse import urlparse

from ..models import Job

SENDERS = {"linkedin.com": "linkedin", "naukri.com": "naukri", "glassdoor.": "glassdoor",
           "indeed.com": "indeed", "internshala.com": "internshala", "foundit.in": "foundit",
           "wellfound.com": "wellfound", "cutshort.io": "cutshort", "instahyre.com": "instahyre"}

JOB_LINK = re.compile(
    r"linkedin\.com/(?:comm/)?jobs/view|naukri\.com/job-listings|glassdoor\.[a-z.]+/(?:job-listing|partner/jobListing)"
    r"|indeed\.com/(?:rc/clk|viewjob)|internshala\.com/(?:internship|job)/detail|foundit\.in/job|"
    r"wellfound\.com/jobs|cutshort\.io/job|instahyre\.com/job", re.I)


class _Links(HTMLParser):
    """Collect (href, anchor_text) and the plain text pieces that follow each job link."""

    def __init__(self):
        super().__init__()
        self.items, self._href, self._buf, self._after = [], None, [], []
        self._cur = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._buf = []

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            text = " ".join(" ".join(self._buf).split())
            if text and JOB_LINK.search(self._href):
                self._cur = {"href": self._href, "title": text, "after": []}
                self.items.append(self._cur)
            elif text and self._cur is not None:
                self._cur["after"].append(text)
            self._href = None

    def handle_data(self, data):
        d = " ".join(data.split())
        if not d:
            return
        if self._href is not None:
            self._buf.append(d)
        elif self._cur is not None and len(self._cur["after"]) < 3:
            self._cur["after"].append(d)


def _clean_url(u: str) -> str:
    p = urlparse(u)
    if "linkedin.com" in p.netloc:
        m = re.search(r"/jobs/view/(?:[^/?]*-)?(\d+)", p.path)
        if m:
            return f"https://www.linkedin.com/jobs/view/{m.group(1)}"
    if "naukri.com" in p.netloc:
        return f"{p.scheme}://{p.netloc}{p.path}"
    return u


def parse_email_html(html: str, site: str) -> list[Job]:
    parser = _Links()
    parser.feed(html)
    jobs, seen = [], set()
    for it in parser.items:
        url = _clean_url(it["href"])
        if url in seen or len(it["title"]) < 4:
            continue
        seen.add(url)
        after = [a for a in it["after"] if a and a.lower() not in ("apply", "view job", "easy apply", "apply now")]
        company = after[0] if after else "Unknown"
        location = after[1] if len(after) > 1 else ""
        if "·" in company:                       # "Company · Location" in a single line
            company, _, location = (x.strip() for x in company.partition("·"))
        jobs.append(Job(source=f"email:{site}", company=company, title=it["title"],
                        location=location, url=url, location_verified=True))
    return jobs


def _body_html(msg) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    return ""


def collect(cfg: dict) -> Iterable[Job]:
    addr, pw = os.getenv("GMAIL_ADDRESS"), os.getenv("GMAIL_APP_PASSWORD")
    if not (addr and pw):
        print("[gmail] GMAIL_ADDRESS / GMAIL_APP_PASSWORD not set - skipping alert emails")
        return
    since = (datetime.now(timezone.utc) - timedelta(days=cfg.get("gmail", {}).get("lookback_days", 2))
             ).strftime("%d-%b-%Y")
    M = imaplib.IMAP4_SSL("imap.gmail.com")
    try:
        M.login(addr, pw)
        M.select("INBOX", readonly=True)            # readonly: never marks mail as read
        _, data = M.search(None, f'(SINCE "{since}")')
        for num in data[0].split()[-300:]:
            _, msg_data = M.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(msg_data[0][1])
            sender = str(make_header(decode_header(msg.get("From", ""))))
            site = next((v for k, v in SENDERS.items() if k in sender.lower()), None)
            if not site:
                continue
            for job in parse_email_html(_body_html(msg), site):
                yield job
    finally:
        try:
            M.logout()
        except Exception:
            pass
