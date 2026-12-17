"""Optional LLM re-scoring of borderline jobs (title keywords miss things like 'Associate Analyst')."""
from __future__ import annotations

import json
import os
import re

from .models import Job


def rescore(job: Job, cfg: dict):
    """Return (llm_score 0-100, one-line reason) or None if unavailable."""
    if not (cfg["scoring"].get("use_llm") and os.getenv("ANTHROPIC_API_KEY")):
        return None
    try:
        import anthropic
    except ImportError:
        return None
    prompt = (
        "You screen job postings for a final-semester B.Tech student in India.\n"
        f"Candidate: {cfg['profile']['summary']}\n"
        "Wants internships or fresher (0-1 yr) roles in AI/ML, data science, data analysis or data engineering, "
        "located in Pune or elsewhere in Maharashtra.\n\n"
        f"Job title: {job.title}\nCompany: {job.company}\nLocation: {job.location}\n"
        f"Description (truncated): {job.description[:2500]}\n\n"
        'Reply with JSON only: {"score": 0-100, "reason": "<=15 words"}. '
        "Score high only if a fresher could realistically get it and it is in the target domain."
    )
    try:
        client = anthropic.Anthropic()
        msg = client.messages.create(model=cfg["scoring"]["model"], max_tokens=120,
                                     messages=[{"role": "user", "content": prompt}])
        text = msg.content[0].text
        data = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        return max(0, min(100, int(data["score"]))), str(data.get("reason", ""))[:140]
    except Exception as e:
        print(f"[llm] skipped: {e}")
        return None
