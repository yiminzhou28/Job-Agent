"""Core data model shared by all sources."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from typing import Optional


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


@dataclass
class Job:
    source: str                 # e.g. "arbeitsagentur", "greenhouse:celonis"
    title: str
    company: str
    location: str = ""
    url: str = ""               # posting page
    apply_url: str = ""         # direct application link if known
    description: str = ""
    posted: str = ""            # ISO date string if known
    employment_type: str = ""   # Werkstudent / Praktikum / Vollzeit ...
    ats: str = ""               # greenhouse / lever / workday / ...
    extra: dict = field(default_factory=dict)

    # filled later
    score: float = 0.0
    score_reasons: list = field(default_factory=list)

    @property
    def uid(self) -> str:
        """Stable id for dedup across sources: company + title + city."""
        city = _norm(self.location).split(",")[0]
        key = f"{_norm(self.company)}|{_norm(self.title)}|{city}"
        return hashlib.sha1(key.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["uid"] = self.uid
        return d


def strip_html(html: Optional[str]) -> str:
    if not html:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                 ("&quot;", '"'), ("&#39;", "'"), ("&auml;", "ä"), ("&ouml;", "ö"),
                 ("&uuml;", "ü"), ("&szlig;", "ß")):
        text = text.replace(a, b)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()
