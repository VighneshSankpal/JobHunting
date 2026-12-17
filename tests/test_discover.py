import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobalert import discover  # noqa: E402
from jobalert.collectors import ats  # noqa: E402

CFG = yaml.safe_load(open(Path(__file__).resolve().parent.parent / "config.yaml"))
MH = CFG["locations"]["include"]


def test_slug_variants():
    v = discover.slug_variants("Persistent Systems Pvt. Ltd.")
    assert v[0] == "persistentsystemspvtltd" and "persistent" in v and "persistent-systems-pvt-ltd" in v
    assert discover.slug_variants("Pine Labs")[:3] == ["pinelabs", "pine-labs", "pine"]
    assert "mercedes-benz" in discover.slug_variants("Mercedes-Benz")


def fake_get(url, **kw):
    """persistent: Greenhouse board with a Pune job. druva: Lever board, US-only. acme: Ashby with India-only job."""
    if "greenhouse" in url and url.endswith("/persistent/jobs"):
        return {"jobs": [{"title": "Data Intern", "absolute_url": "https://g/1", "location": {"name": "Pune, India"},
                          "content": ""}, {"title": "SRE", "absolute_url": "https://g/2",
                                           "location": {"name": "Remote - US"}, "content": ""}]}
    if "lever.co" in url and url.endswith("/druva"):
        return [{"text": "Engineer", "hostedUrl": "https://l/1", "categories": {"location": "Austin, TX"}}]
    if "ashbyhq" in url and url.endswith("/acme"):
        return {"jobs": [{"title": "ML Eng", "location": "Bengaluru, India", "jobUrl": "https://a/1"}]}
    raise RuntimeError("404")


def test_discover_one(monkeypatch=None):
    ats._get = fake_get
    r = discover.discover_one("Persistent Systems", MH)
    assert r and (r["ats"], r["slug"], r["maharashtra"], r["india"], r["total"]) == ("greenhouse", "persistent", 1, 1, 2)
    assert r["example"] == "https://g/1"
    assert discover.discover_one("Druva", MH) is None            # board exists but nothing in India -> dropped
    r = discover.discover_one("Acme", MH)
    assert r and r["ats"] == "ashby" and r["maharashtra"] == 0 and r["india"] == 1   # India-only kept
    assert discover.discover_one("Nonexistent Corp", MH) is None


def test_cli_writes_yaml(tmp_path):
    ats._get = fake_get
    names = tmp_path / "names.txt"
    names.write_text("# comment\nPersistent Systems\nAcme\nGhost Co\nPersistent Systems\n")
    root = Path(__file__).resolve().parent.parent
    out = tmp_path / "out.yaml"
    discover.main(["--names", str(names), "--out", str(out)])   # absolute paths override root join
    data = yaml.safe_load(out.read_text())
    assert [c["slug"] for c in data["companies"]] == ["persistent", "acme"]   # MH-first ordering, deduped, Ghost dropped
