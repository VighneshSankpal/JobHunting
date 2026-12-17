import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jobalert import companies as C  # noqa: E402
from jobalert import main as M  # noqa: E402
from jobalert import notify  # noqa: E402
from jobalert.collectors import pages  # noqa: E402
from jobalert.store import Store  # noqa: E402

CFG = yaml.safe_load(open(ROOT / "config.yaml"))


def test_suspect_urls_are_flagged():
    bad = [("NVIDIA", "https://consumer.ftc.gov/articles/job-scams"),
           ("Blinkit", "https://jobs.blinkit.com/config.js"),
           ("Adobe", "https://careers.semrush.com/"),
           ("Amazon", "https://www.amazon.jobs/en/location/reno-area-nevada"),
           ("Autodesk", "https://www.autodesk.com/careers/faq"),
           ("Cargill", "https://jobs.cargill.ru/"),
           ("Harbinger Group", "https://www.harbingergroup.com/case-studies/integration-of-a-recruitment-portal"),
           ("Henkel", "https://jobs.atp-ag.com/")]
    for name, url in bad:
        assert C.suspect_reason(name, url), (name, url)


def test_good_urls_survive():
    good = [("Deutsche Bank", "https://careers.db.com/"), ("Electronic Arts", "https://www.ea.com/careers"),
            ("Persistent Systems", "https://careers.persistent.com/"),
            ("L&T Technology Services", "https://jobs.ltts.com/"),
            ("ADM", "https://www.adm.com/en-us/culture-and-careers/"),
            ("Mastercard", "https://careers.mastercard.com/us/en"),
            ("B&R Industrial Automation", "https://careers.abb:443/global/en/home")]
    for name, url in good:
        assert C.suspect_reason(name, url) is None, (name, url, C.suspect_reason(name, url))


def test_port_443_is_stripped_not_dropped():
    kept, dropped = C.clean([{"name": "Dell Technologies", "ats": "page",
                              "url": "https://enterpriseplatform.dell.com:443/x/careers"}])
    assert not dropped and kept[0]["url"] == "https://enterpriseplatform.dell.com/x/careers"


def test_merge_priority_and_dedupe():
    mine = [{"name": "Barclays", "ats": "page", "url": "https://search.jobs.barclays/search-jobs/Pune"},
            {"name": "Druva", "ats": "greenhouse", "slug": "druva"}]
    theirs = [{"name": "Barclays", "ats": "page", "url": "https://search.jobs.barclays/"},
              {"name": "Druva", "ats": "greenhouse", "slug": "Druva"},
              {"name": "Paytm", "ats": "lever", "slug": "paytm"}]
    m = C.merge(mine, theirs)
    assert [c["name"] for c in m] == ["Barclays", "Druva", "Paytm"]
    assert m[0]["url"].endswith("/Pune")            # earlier (location-targeted) entry wins


def test_project_company_files_load_clean():
    """The real shipped files: merged, no bad URL left, Pune-targeted Amazon page kept."""
    comps = M.load_companies()
    pages_ = [c for c in comps if c["ats"] == "page"]
    assert len(comps) > 600 and len(pages_) > 500
    assert not [c for c in pages_ if C.suspect_reason(c["name"], c["url"]) and c["name"] != "Tredence"], \
        "bad page URLs leaked into the watchlist"
    amazon = [c for c in pages_ if c["name"].lower().startswith("amazon")]
    assert amazon and all("reno-area" not in c["url"] for c in amazon)
    names = [c["name"].lower() for c in pages_]
    assert len(names) == len(set(names)), "duplicate page watchers for one company"


# ---------- page watcher ----------
def test_page_change_notifies_once_then_stays_quiet_until_stable(tmp_path):
    store = Store(str(tmp_path / "p.db"))
    co = [{"name": "Acme", "ats": "page", "url": "https://acme.example/careers"}]
    seq = iter(["A", "A", "B", "C", "C", "D", None, "D"])    # digest each run; None = unreachable
    pages._fetch = lambda c: (c, next(seq))
    out = []
    for _ in range(8):
        out.append(len(list(pages.collect(co, store))))
    # run1 baseline A | run2 same | run3 A->B notify | run4 B->C (streak 2) silent | run5 same -> reset
    # run6 C->D notify | run7 unreachable | run8 same
    assert out == [0, 0, 1, 0, 0, 1, 0, 0], out


def test_page_notices_go_in_their_own_message(tmp_path):
    store = Store(str(tmp_path / "p.db"))
    sent = []
    notify._send = lambda text: sent.append(text) or True
    j = pages.Job(source="page", company="Acme & Co", title="Careers page changed", location="",
                  url="https://acme.example/careers", description="abc123", kind="page")
    instant, stats = M.process([j], CFG, store, bootstrap=False)
    assert instant == [] and stats.get("pages") == 1
    assert store.pending_digest() == []                       # NOT mixed into the job digest
    assert M.flush_pages(store) == 1
    assert "Careers pages that changed" in sent[0] and "Acme &amp; Co" in sent[0]
    assert M.flush_pages(store) == 0                          # sent once only
