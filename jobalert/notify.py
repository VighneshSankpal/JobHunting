from __future__ import annotations

import html
import os

import requests

API = "https://api.telegram.org/bot{token}/sendMessage"


def _send(text: str) -> bool:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("[notify] TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set - printing instead:\n" + text + "\n")
        return False
    r = requests.post(API.format(token=token), timeout=20, json={
        "chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
        "disable_web_page_preview": True})
    if not r.ok:
        print(f"[notify] Telegram error {r.status_code}: {r.text[:200]}")
    return r.ok


def _age(job) -> str:
    a = getattr(job, "age_days", None)
    if a is None:
        return "age unknown"
    return "just now" if a < 0.04 else f"{a * 24:.0f}h ago" if a < 1 else f"{a:.0f}d ago"


def send_instant(job) -> bool:
    e = html.escape
    tags = " · ".join(job.tags)
    text = (
        f"🔥 <b>{e(job.title)}</b>\n"
        f"🏢 {e(job.company)}  📍 {e(job.location or 'n/a')}\n"
        f"⭐ match {job.score}/100 · {e(tags)} · {e(_age(job))}\n"
        f"🔗 <a href=\"{html.escape(job.url, quote=True)}\">Apply now</a>\n"
        f"<i>via {e(job.source)}</i>"
    )
    return _send(text)


def send_digest(rows, title="Daily job digest", footer: str = "") -> bool:
    """rows: (key, source, company, title, location, url, score, tags)"""
    if not rows:
        return False
    e = html.escape
    lines = [f"📋 <b>{e(title)}</b> ({len(rows)})"]
    for _k, _src, company, jtitle, loc, url, score, tags in rows:
        lines.append(f"• <a href=\"{html.escape(url, quote=True)}\">{e(jtitle)}</a> — {e(company)}, "
                     f"{e(loc or 'n/a')} [{score}] <i>{e(tags)}</i>")
    if footer:
        lines.append(f"\n<i>{e(footer)}</i>")
    return _send("\n".join(lines))


def send_text(text: str) -> bool:
    return _send(html.escape(text))


def send_pages(rows) -> bool:
    """rows: (key, company, url) - careers pages whose content changed."""
    if not rows:
        return False
    e = html.escape
    lines = [f"🔔 <b>Careers pages that changed</b> ({len(rows)}) - open and check for new roles"]
    lines += [f"• <a href=\"{html.escape(url, quote=True)}\">{e(company)}</a>" for _k, company, url in rows]
    return _send("\n".join(lines))
