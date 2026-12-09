"""Arbeitnow — free public job-board API focused on Germany (many English-language roles)."""
from __future__ import annotations

from ..http import get_json
from ..models import Job, strip_html

API = "https://www.arbeitnow.com/api/job-board-api"


def parse(data: dict) -> list[Job]:
    out = []
    for j in data.get("data", []) or []:
        out.append(Job(
            source="arbeitnow",
            title=j.get("title", ""),
            company=j.get("company_name", ""),
            location=j.get("location", ""),
            url=j.get("url", ""),
            apply_url=j.get("url", ""),
            description=strip_html(j.get("description", "")),
            posted=str(j.get("created_at", "")),
            employment_type=", ".join(j.get("job_types", []) or []),
            ats="arbeitnow",
            extra={"remote": j.get("remote"), "tags": j.get("tags", [])},
        ))
    return out


def search_arbeitnow(max_pages: int = 5, city_filter: str = "münchen") -> list[Job]:
    out: list[Job] = []
    for page in range(1, max_pages + 1):
        data = get_json(API, params={"page": page})
        batch = parse(data)
        if not batch:
            break
        out.extend(batch)
    if city_filter:
        keys = {city_filter.lower(), "munich", "muenchen", "münchen", "luxembourg", "luxemburg"}
        out = [j for j in out if any(k in j.location.lower() for k in keys) or j.extra.get("remote")]
    return out
