"""Offline tests: collectors are fed recorded-shape API payloads, filters get edge cases."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobalert.collectors import ats, gmail_alerts  # noqa: E402
from jobalert.filters import evaluate, min_years_required  # noqa: E402
from jobalert.models import Job  # noqa: E402
from jobalert.store import Store  # noqa: E402

CFG = yaml.safe_load(open(Path(__file__).resolve().parent.parent / "config.yaml"))
NOW = datetime.now(timezone.utc)


def J(title, loc="Pune, India", desc="", age=0.5, **kw):
    return Job(source="t", company="Acme", title=title, location=loc, url="https://x/" + title,
               description=desc, posted=NOW - timedelta(days=age), **kw)


# ---------- filter behaviour ----------
def test_pune_ml_intern_is_instant():
    j = evaluate(J("Machine Learning Intern"), CFG)
    assert j.score >= CFG["alerts"]["instant_min_score"], j.score
    assert "pune" in j.tags and "fresher/intern" in j.tags


def test_senior_rejected():
    assert evaluate(J("Senior Data Scientist"), CFG).score == 0
    assert evaluate(J("Lead Data Engineer", desc="0-1 years"), CFG).score == 0


def test_needs_experience_rejected_but_fresher_title_kept():
    assert evaluate(J("Data Analyst", desc="Requires 3+ years of experience in SQL"), CFG).score == 0
    assert evaluate(J("Data Analyst", desc="Fresher welcome. 0-1 years experience"), CFG).score > 0
    # explicit fresher title wins even if the text mentions years for other things
    assert evaluate(J("Data Science Intern", desc="Mentors with 5+ years experience will guide you"), CFG).score > 0


def test_wrong_location_rejected_remote_goes_to_digest_only():
    assert evaluate(J("Data Science Intern", loc="Bengaluru, India"), CFG).score == 0
    r = evaluate(J("Data Science Intern", loc="Remote - India"), CFG)
    assert 0 < r.score < CFG["alerts"]["instant_min_score"]
    assert "remote/unspecified" in r.tags


def test_other_maharashtra_city_is_kept():
    r = evaluate(J("AI Engineer Trainee", loc="Nagpur, Maharashtra"), CFG)
    assert r.score >= CFG["alerts"]["digest_min_score"] and "maharashtra" in r.tags


def test_unrelated_roles_and_old_postings_rejected():
    assert evaluate(J("Sales Executive Intern"), CFG).score == 0
    assert evaluate(J("Data Analyst Intern", age=40), CFG).score == 0


def test_short_keyword_boundaries():
    # 'ml' must not match inside 'html'; 'sr' must not match 'Srinivas'
    assert evaluate(J("HTML Developer Intern"), CFG).score == 0
    assert evaluate(J("Data Analyst Intern - Srinivas Team"), CFG).score > 0


def test_min_years_parser():
    assert min_years_required("3-5 years of experience") == 3
    assert min_years_required("0-1 years experience") == 0
    assert min_years_required("we are a 10 year old company") is None
    assert min_years_required("Experience: 2+ yrs") == 2


def test_location_verified_source():
    r = evaluate(J("Data Engineer Intern", loc="Greater Metropolitan Area"), CFG)  # unknown text
    assert r.score == 0
    r = evaluate(J("Data Engineer Intern", loc="Greater Metropolitan Area", location_verified=True), CFG)
    assert r.score > 0


# ---------- collectors with recorded-shape payloads ----------
def _patch(monkeypatch_payload):
    ats._get = lambda url, **kw: monkeypatch_payload


def test_greenhouse():
    _patch({"jobs": [{"id": 1, "title": "Data Science Intern", "absolute_url": "https://g/1",
                      "location": {"name": "Pune"}, "updated_at": "2026-12-16T10:00:00-05:00",
                      "content": "&lt;p&gt;0-1 years experience&lt;/p&gt;"}]})
    (j,) = list(ats.greenhouse({"name": "Druva", "slug": "druva"}))
    assert (j.title, j.location, j.company) == ("Data Science Intern", "Pune", "Druva")
    assert "0-1 years" in j.description and "<" not in j.description and j.posted.tzinfo


def test_lever_epoch_ms():
    _patch([{"text": "ML Intern", "hostedUrl": "https://l/1", "categories": {"location": "Mumbai"},
             "createdAt": int(NOW.timestamp() * 1000), "descriptionPlain": "fresher"}])
    (j,) = list(ats.lever({"name": "CRED", "slug": "cred"}))
    assert j.age_days < 0.01 and j.location == "Mumbai"


def test_ashby_skips_unlisted():
    _patch({"jobs": [{"title": "A", "location": "Pune", "jobUrl": "u", "isListed": False},
                     {"title": "Data Analyst Intern", "location": "Pune", "jobUrl": "u2",
                      "publishedAt": "2026-12-16T00:00:00.000+00:00", "descriptionPlain": "x"}]})
    assert [j.title for j in ats.ashby({"name": "S", "slug": "s"})] == ["Data Analyst Intern"]


def test_smartrecruiters_paginates_once():
    _patch({"totalFound": 1, "content": [{"id": "7", "name": "Data Engineer Trainee",
            "location": {"city": "Pune", "region": "MH", "country": "in"},
            "releasedDate": "2026-12-15T00:00:00.000Z"}]})
    (j,) = list(ats.smartrecruiters({"name": "Bosch", "slug": "BoschGroup"}))
    assert j.location == "Pune, MH, IN" and j.url.endswith("/BoschGroup/7")


LINKEDIN_EMAIL = """
<html><body>
<a href="https://www.linkedin.com/comm/jobs/view/3912345678/?trackingId=abc&refId=x">Data Science Intern</a>
<p>Acme Analytics</p><p>Pune, Maharashtra, India</p>
<a href="https://www.linkedin.com/comm/jobs/view/3999999999/?trackingId=zzz">Machine Learning Engineer (Fresher)</a>
<p>Beta Labs · Pune, India</p>
<a href="https://www.linkedin.com/jobs/search">See all jobs</a>
</body></html>"""


def test_gmail_alert_parsing():
    jobs = gmail_alerts.parse_email_html(LINKEDIN_EMAIL, "linkedin")
    assert len(jobs) == 2
    assert jobs[0].url == "https://www.linkedin.com/jobs/view/3912345678"
    assert (jobs[0].company, jobs[0].location) == ("Acme Analytics", "Pune, Maharashtra, India")
    assert (jobs[1].company, jobs[1].location) == ("Beta Labs", "Pune, India")
    assert all(evaluate(j, CFG).score > 0 for j in jobs)


# ---------- dedupe store ----------
def test_cross_source_dedupe_key(tmp_path):
    a = Job("greenhouse:x", "Acme Corp", "Data Analyst Intern", "Pune, India", "u1")
    b = Job("adzuna", "ACME corp.", "Data Analyst - Intern", "Pune", "u2")
    c = Job("adzuna", "Acme Corp", "Data Analyst Intern", "Mumbai", "u3")
    assert a.key != c.key
    s = Store(str(tmp_path / "t.db"))
    assert s.is_new
    s.add(a, "notified"); s.commit()
    assert s.seen(a.key) and not s.seen(c.key)
    # NOTE: a vs b differ by title punctuation ('-'); that normalises to the same key:
    assert a.key == b.key
