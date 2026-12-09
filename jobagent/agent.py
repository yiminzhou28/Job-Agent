"""The agent: Claude in a tool-use loop.

You give a goal in plain language ("find AI internships starting in March and
prepare applications for the best three"). Claude decides which tool to call,
looks at the result, decides the next step, and repeats until the goal is
done. Tools that change something outside the database (opening an application
form) always ask you in the terminal first.

    python -m jobagent agent "Finde KI-Praktika ab März und bereite die besten 3 vor"
"""
from __future__ import annotations

import json
import os
from typing import Callable

from . import config
from .db import Tracker, STATUSES

MODEL = os.environ.get("JOBAGENT_MODEL", "claude-sonnet-5-5")
MAX_STEPS = 25

SYSTEM = """You are a job-search agent working for one student. Act through the tools; do not invent data.

Her profile (the only facts you may use about her):
{profile}

Rules:
- Prefer Werkstudent / Praktikum / HiWi roles in the Munich area, ideally starting around 01.03.2027, at large employers.
- Do not drop roles only because they ask for a Master's, a graduation year or more experience.
- Be honest about gaps (no ROS, cannot write C++, PyTorch beginner); never overstate.
- Before opening an application form, say which job and why. The user confirms each one.
- Finish with a short summary in Chinese: what you found, what you prepared, what the user must do next.
"""

TOOLS = [
    {"name": "search_jobs",
     "description": "Search all configured sources (Arbeitsagentur, ATS boards, watched pages), score and store results. Slow; call once per goal.",
     "input_schema": {"type": "object", "properties": {
         "days": {"type": "integer", "description": "only postings from the last N days", "default": 14}}}},
    {"name": "list_jobs",
     "description": "List stored jobs, best score first.",
     "input_schema": {"type": "object", "properties": {
         "status": {"type": "string", "enum": STATUSES},
         "min_score": {"type": "number"},
         "limit": {"type": "integer", "default": 20}}}},
    {"name": "show_job",
     "description": "Full details of one job, incl. description. id = first 8 chars of uid.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "write_cover_letter",
     "description": "Write and save a tailored Anschreiben for one job.",
     "input_schema": {"type": "object", "properties": {
         "id": {"type": "string"}, "lang": {"type": "string", "enum": ["de", "en"]}}, "required": ["id"]}},
    {"name": "set_status",
     "description": "Change a job's status in the tracker (e.g. skipped for a bad fit).",
     "input_schema": {"type": "object", "properties": {
         "id": {"type": "string"}, "status": {"type": "string", "enum": STATUSES},
         "note": {"type": "string"}}, "required": ["id", "status"]}},
    {"name": "open_application",
     "description": "Open the job's application page in a visible browser and pre-fill it. The user checks and submits. Asks the user first.",
     "input_schema": {"type": "object", "properties": {
         "id": {"type": "string"}, "reason": {"type": "string"}}, "required": ["id", "reason"]}},
    {"name": "sync_gmail",
     "description": "Read recent recruiting emails and update statuses (rejections, interviews, confirmations).",
     "input_schema": {"type": "object", "properties": {"days": {"type": "integer", "default": 7}}}},
    {"name": "followups",
     "description": "Applications with no answer for 14+ days.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "interview_prep",
     "description": "Generate an interview preparation pack for one job.",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
]


def _row(r) -> dict:
    return {"id": r["uid"][:8], "score": r["score"], "status": r["status"], "title": r["title"],
            "company": r["company"], "location": r["location"], "url": r["apply_url"] or r["url"]}


class Toolbox:
    """Maps tool names to the existing job-agent functions."""

    def __init__(self, tracker: Tracker, confirm: Callable[[str], bool] = None):
        self.t = tracker
        self.confirm = confirm or (lambda q: input(f"\n{q} [j/N] ").strip().lower() in ("j", "y", "ja", "yes"))

    def run(self, name: str, args: dict):
        fn = getattr(self, f"tool_{name}", None)
        if fn is None:
            return {"error": f"unknown tool {name}"}
        try:
            return fn(**args)
        except Exception as e:
            return {"error": f"{e.__class__.__name__}: {e}"}

    def _get(self, id):
        r = self.t.get(id)
        if not r:
            raise KeyError(f"no job {id}")
        return r

    def tool_search_jobs(self, days=14):
        from .pipeline import run_pipeline
        return run_pipeline(config.search(), config.profile(), self.t, days=days)

    def tool_list_jobs(self, status=None, min_score=None, limit=20):
        return [_row(r) for r in self.t.list(status=status, min_score=min_score, limit=limit)]

    def tool_show_job(self, id):
        r = self._get(id)
        d = _row(r)
        d["reasons"] = json.loads(r["score_reasons"] or "[]")
        d["description"] = (r["description"] or "")[:4000]
        return d

    def tool_write_cover_letter(self, id, lang=None):
        from .cli import _row_to_job
        from .letters import generate_letter, save_letter
        r = self._get(id)
        job, prof = _row_to_job(r), config.profile()
        text = generate_letter(job, prof, lang=lang)
        path = save_letter(job, text, config.OUTPUT / "letters", prof)
        self.t.set_status(r["uid"], "letter_ready")
        return {"saved": str(path), "letter": text}

    def tool_set_status(self, id, status, note=""):
        self.t.set_status(self._get(id)["uid"], status, note)
        return {"ok": True}

    def tool_open_application(self, id, reason):
        r = self._get(id)
        if not self.confirm(f"Bewerbungsformular öffnen: {r['title']} – {r['company']}\n  Grund: {reason}"):
            return {"skipped": "user declined"}
        from .apply import assist
        prof = config.profile()
        docs = prof.get("documents", {})
        files = {"cv": config.ROOT / docs.get("cv_de", "")}
        letters = sorted((config.OUTPUT / "letters").glob(f"Anschreiben {r['company'][:20]}*.pdf"))
        if letters:
            files["cover_letter"] = letters[-1]
        log = assist(r["apply_url"] or r["url"], prof, files)
        submitted = "SUBMITTED_BY_USER" in log
        self.t.set_status(r["uid"], "applied" if submitted else "filled")
        return {"submitted_by_user": submitted, "log": log[-15:]}

    def tool_sync_gmail(self, days=7):
        from .mail_sync import fetch_events, apply_events
        if not os.environ.get("GMAIL_APP_PASSWORD"):
            return {"error": "GMAIL_APP_PASSWORD not set"}
        return {"changes": apply_events(self.t, fetch_events(days=days))}

    def tool_followups(self):
        from .followup import due_followups
        return due_followups(self.t)

    def tool_interview_prep(self, id):
        from .cli import _row_to_job
        from .prep import interview_pack
        return {"pack": interview_pack(_row_to_job(self._get(id)), config.profile())}


def run_agent(goal: str, tracker: Tracker, client=None, confirm=None, verbose=True) -> str:
    """The loop: Claude thinks → calls tools → sees results → … → final answer."""
    if client is None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise SystemExit("Der Agent braucht ANTHROPIC_API_KEY (console.anthropic.com).")
        import anthropic
        client = anthropic.Anthropic()
    box = Toolbox(tracker, confirm)
    system = SYSTEM.format(profile=json.dumps(config.profile(), ensure_ascii=False)[:6000])
    messages = [{"role": "user", "content": goal}]

    for step in range(MAX_STEPS):
        resp = client.messages.create(model=MODEL, max_tokens=4000, system=system,
                                      tools=TOOLS, messages=messages)
        messages.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if getattr(b, "type", "") == "tool_use"]
        for b in resp.content:
            if getattr(b, "type", "") == "text" and b.text.strip() and verbose and calls:
                print(f"\n💭 {b.text.strip()}")
        if resp.stop_reason != "tool_use" or not calls:
            return "\n".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        results = []
        for c in calls:
            if verbose:
                print(f"🔧 {c.name}({json.dumps(c.input, ensure_ascii=False)})")
            out = box.run(c.name, c.input)
            results.append({"type": "tool_result", "tool_use_id": c.id,
                            "content": json.dumps(out, ensure_ascii=False, default=str)[:15000]})
        messages.append({"role": "user", "content": results})
    return "(Schrittlimit erreicht)"
