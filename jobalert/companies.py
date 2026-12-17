"""Load, clean and merge company watchlists.

    python -m jobalert.companies --import path/a.yaml path/b.yaml --out companies_extra.yaml

Cleaning removes `ats: page` entries whose URL clearly is not that company's careers page
(a scam-warning page, a .js file, a blog post, another company's domain ...). Wrong pages only
generate noise, so they are dropped and listed in a report for you to review.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parent.parent

BAD_HOST_PARTS = ["ftc.gov", "va.gov", "usnews.com", "github.com", "ceros.com", "discuss.", "innocentdrinks"]
BAD_PATH_PARTS = ["case-studies", "/faq", "job-scams", "/awards", "benefits", "patient-recruitment",
                  "ai-recruitment-platform", "tag/recruitment", "reno-area-nevada",
                  "sign_in", "make-your-own-job-profile", "greatest-of-ai", "/blog", "indore-job"]
BAD_TLDS = (".cn", ".ru", ".nl", ".be")
BAD_PATH_ENDINGS = (".js", ".json", ".css", ".pdf")
# Legitimate careers pages that live on the parent / sister company's domain.
KNOWN_PARENT_DOMAINS = {
    "eviden": "atos", "cigniti": "coforge", "splunk": "cisco", "national instruments": "emerson",
    "bobcat": "doosan", "swisslog": "kuka", "etas": "bosch", "gabriel india": "anandgroupindia",
    "b&r industrial automation": "abb", "moengage": "kula", "mphasis": "mphasis", "doosan": "doosan",
    "rexroth": "boschrexroth", "tata autocomp": "tataautocomp", "wipro pari": "wipropari",
    "tech9": "rippling", "zycus": "talismatic", "josh software": "param", "srv media": "zohorecruit",
    "loginext": "trakstar", "cloud software group": "cloud",
    "volkswagen group technology solutions india": "volkswagen", "skoda auto volkswagen india": "skoda",
    "l&t technology services": "ltts", "mercedes-benz research and development india": "mercedes",
    "uno minda": "unominda", "minda corporation": "minda", "kion group": "kion",
    # abbreviated / differently spelled but genuinely the company's own careers domain
    "_vois": "vodafone", "black & veatch": "bv", "course5 intelligence": "c5i",
    "dassault systemes": "3ds", "deutsche bank": "db", "electromech": "emech",
    "electronic arts": "ea", "g-cube": "gc-solutions", "general motors": "gm",
    "gkn automotive": "dauch", "manhattan associates": "manh", "paypal": "pypl",
    "precision camshafts": "pclindia", "reliance industries": "ril", "schneider electric": "se",
    "standard chartered": "sc", "technip energies": "ten", "vodafone idea": "myvi",
}
NOISE = {"pvt", "private", "ltd", "limited", "inc", "llp", "llc", "corp", "corporation", "technologies",
         "technology", "tech", "software", "solutions", "systems", "services", "india", "global",
         "group", "labs", "the", "and", "of", "company", "co", "analytics", "intelligence", "digital"}


def _compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def normalize_url(url: str) -> str:
    """Drop the redundant default https port (':443')."""
    return re.sub(r"^(https://[^/:]+):443(?=/|$)", r"\1", url.strip())


def suspect_reason(name: str, url: str) -> str | None:
    """Why a page URL looks wrong for this company, or None if it looks fine."""
    url = normalize_url(url)
    u = urlparse(url)
    host, path = u.netloc.lower(), (u.path or "").lower()
    low = url.lower()
    if u.port:
        return f"odd port :{u.port}"
    if re.search(r"/culture/?$", path):
        return "not a job listing page"
    if path.endswith(BAD_PATH_ENDINGS):
        return "points to a file, not a page"
    if any(p in host for p in BAD_HOST_PARTS):
        return "unrelated website"
    if host.endswith(BAD_TLDS):
        return "country-specific job board outside India"
    if "/japan" in path or "/de/de" in path:
        return "country-specific page outside India"
    if any(p in low for p in BAD_PATH_PARTS):
        return "not a job listing page"
    hostc = _compact(host)
    full = _compact(name)
    toks = [t for t in re.sub(r"[^a-z0-9 ]+", " ", name.lower()).split() if t not in NOISE]
    parent = KNOWN_PARENT_DOMAINS.get(name.lower())
    if parent and parent in hostc:
        return None
    if full and full in hostc:
        return None
    for t in toks:
        if len(t) >= 2 and t in hostc:
            return None
    if "".join(toks) and "".join(toks) in hostc:
        return None
    return "domain does not match company name"


def load(path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get("companies", [])


def _key(c: dict):
    # API boards are unique per (ats, slug); page watchers are unique per company name.
    if c.get("ats") == "page":
        return ("page", _compact(c["name"]))
    return (c["ats"], str(c.get("slug", "")).lower())


def merge(*lists: list[dict]) -> list[dict]:
    """Merge lists in priority order (earlier wins). Exact duplicates are dropped."""
    seen, out = set(), []
    for lst in lists:
        for c in lst:
            k = _key(c)
            if k in seen:
                continue
            seen.add(k)
            out.append(c)
    return out


def clean(companies: list[dict]):
    """Return (kept, dropped[(company, reason)])."""
    kept, dropped = [], []
    for c in companies:
        if c.get("ats") == "page":
            c = {**c, "url": normalize_url(c.get("url", ""))}
            r = suspect_reason(c["name"], c["url"])
            if r:
                dropped.append((c, r))
                continue
        kept.append(c)
    return kept, dropped


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--import", dest="files", nargs="+", required=True)
    ap.add_argument("--out", default="companies_extra.yaml")
    ap.add_argument("--report", default="data/dropped_entries.txt")
    args = ap.parse_args(argv)

    merged = merge(*[load(f) for f in args.files])
    kept, dropped = clean(merged)
    kept.sort(key=lambda c: (c["ats"] == "page", c["name"].lower()))
    out = ROOT / args.out
    with open(out, "w", encoding="utf-8") as f:
        f.write("# Cleaned & merged by `python -m jobalert.companies`. API boards first, careers pages after.\n")
        yaml.safe_dump({"companies": kept}, f, sort_keys=False, allow_unicode=True)
    rep = ROOT / args.report
    rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text("\n".join(f"{c['name']}\t{r}\t{c.get('url', '')}" for c, r in sorted(
        dropped, key=lambda x: x[0]["name"].lower())) + "\n", encoding="utf-8")
    api = sum(1 for c in kept if c["ats"] != "page")
    print(f"merged {len(merged)} -> kept {len(kept)} ({api} API boards, {len(kept) - api} pages); "
          f"dropped {len(dropped)} suspicious pages -> {rep}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
