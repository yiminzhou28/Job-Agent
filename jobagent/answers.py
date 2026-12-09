"""Answer bank for recurring application-form questions."""
from __future__ import annotations

import re

from .config import CONFIG

import yaml


def load_answers() -> list[dict]:
    for name in ("answers.yaml", "answers.example.yaml"):
        p = CONFIG / name
        if p.exists():
            with open(p, encoding="utf-8") as f:
                return yaml.safe_load(f) or []
    return []


def answer_for(question: str, bank: list[dict]) -> str | None:
    q = question.lower()
    for item in bank:
        if item.get("answer") and any(re.search(p, q) for p in item.get("patterns", [])):
            return str(item["answer"])
    return None
