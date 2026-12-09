"""Fit scoring: a transparent rule-based score, optionally refined by Claude.

Rules follow the job-search stance: never drop a role just because it asks for
a Master's, a graduation year or more experience — only obvious mismatches
(senior/lead, Ausbildung, thesis offers) are excluded.
"""
from __future__ import annotations

import json
import os
import re

from .models import Job

LANG_WORDS = ("chinesisch", "chinese", "mandarin", "japanisch", "japanese")
SPECIALIST_WORDS = ("data", "machine learning", "software", "consult", "engineer",
                    "ki", "ai", "analyst", "informatik", "it ")


_WAGE = re.compile(r"(\d{2}(?:[.,]\d{1,2})?)\s*(?:€|eur|euro)\s*(?:brutto\s*)?(?:pro|/|je|per)\s*(?:stunde|std\.?|h\b|hour)", re.I)


def hourly_wage(text: str) -> float | None:
    """First hourly wage mentioned in a posting, e.g. '20,50 € pro Stunde'."""
    m = _WAGE.search(text or "")
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    return v if 10 <= v <= 80 else None


def _contains(text: str, word: str) -> bool:
    w = word.strip().lower()
    if len(w) <= 3:  # short words like "ki"/"ai": word-boundary match
        return re.search(rf"(?<![a-zäöüß]){re.escape(w)}(?![a-zäöüß])", text) is not None
    return w in text


def rule_score(job: Job, cfg: dict) -> Job:
    sc = cfg.get("scoring", {})
    title = f" {job.title.lower()} "
    body = f" {job.title} {job.description} {job.employment_type} ".lower()
    reasons: list[str] = []
    score = 0.0

    for w in sc.get("exclude_words", []):
        if _contains(title, w):
            job.score, job.score_reasons = -100, [f"excluded: '{w}' in title"]
            return job

    role_hit = 0
    for w, pts in sc.get("role_words", {}).items():
        if _contains(title, w) or (pts > 0 and _contains(job.employment_type.lower(), w)):
            if pts < 0:
                score += pts
                reasons.append(f"{w} {pts}")
            else:
                role_hit = max(role_hit, pts)
    if role_hit:
        score += role_hit
        reasons.append(f"student role +{role_hit}")

    field = 0
    for w, pts in sc.get("field_words", {}).items():
        if _contains(body, w):
            mult = 1.5 if _contains(title, w) else 1.0
            field += pts * mult
            reasons.append(f"{w.strip()}")
    field = min(field, 45)
    score += field

    comp = job.company.lower()
    if any(b.lower() in comp for b in cfg.get("big_companies", [])):
        score += sc.get("big_company_bonus", 0)
        reasons.append("big company")
    elif sc.get("small_company_penalty"):
        score -= sc["small_company_penalty"]
        reasons.append("not on big-company list")

    if any(_contains(body, l) for l in LANG_WORDS) and any(_contains(body, s) for s in SPECIALIST_WORDS):
        score += sc.get("language_cross_bonus", 0)
        reasons.append("specialist × language")

    # work-life balance: good signs up, "you will live here" signs down
    good = [w for w in sc.get("balance_words", []) if _contains(body, w)]
    if good:
        score += min(len(good) * 3, 12)
        reasons.append("balance: " + ", ".join(good[:3]))
    bad = [w for w in sc.get("grind_words", []) if _contains(body, w)]
    if bad:
        score -= min(len(bad) * 8, 24)
        reasons.append("grind: " + ", ".join(bad[:3]))
    act = [w for w in sc.get("active_words", []) if _contains(body, w)]
    if act:
        score += min(len(act) * 3, 9)
        reasons.append("active: " + ", ".join(act[:3]))
    grow = [w for w in sc.get("growth_words", []) if _contains(body, w)]
    if grow:
        score += min(len(grow) * 3, 12)
        reasons.append("growth: " + ", ".join(grow[:3]))

    # stated hourly pay
    wage = hourly_wage(body)
    if wage:
        target = sc.get("good_hourly_wage", 18)
        if wage >= target:
            score += 8
            reasons.append(f"pay {wage:.0f} €/h")
        elif wage < target - 4:
            score -= 5
            reasons.append(f"low pay {wage:.0f} €/h")

    job.score = round(score, 1)
    job.score_reasons = reasons
    return job


LLM_PROMPT = """You rate how well a job posting fits a candidate. Be realistic, not flattering.
Candidate (facts only, do not assume more):
{profile}

Rules from the candidate:
- Do NOT penalise Master's-only, graduation-year or experience requirements; she applies anyway.
- Prefer big Munich-area employers, student roles (Werkstudent/Praktikum/HiWi) starting around March 2027.
- Roles combining a specialist field with Chinese/Japanese are a plus.

Job:
Title: {title}
Company: {company}
Location: {location}
Description (truncated):
{description}

Answer ONLY JSON: {{"fit": 0-100, "why": "<one sentence in Chinese>", "gaps": ["<honest gap>", ...], "language": "de|en"}}"""


def llm_score(job: Job, profile: dict, model: str = "claude-sonnet-5-5") -> Job:
    """Refine with Claude if ANTHROPIC_API_KEY is set. Final score = 40% rules + 60% LLM."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return job
    import anthropic  # lazy import
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=model, max_tokens=400,
        messages=[{"role": "user", "content": LLM_PROMPT.format(
            profile=json.dumps(profile, ensure_ascii=False)[:4000],
            title=job.title, company=job.company, location=job.location,
            description=job.description[:5000])}],
    )
    text = msg.content[0].text
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        return job
    try:
        r = json.loads(m.group(0))
    except json.JSONDecodeError:
        return job
    fit = float(r.get("fit", 0))
    job.extra["llm"] = r
    job.score = round(0.4 * max(job.score, 0) + 0.6 * fit, 1)
    job.score_reasons.append(f"Claude: {r.get('why', '')}")
    return job
