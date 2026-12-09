"""Bundesagentur für Arbeit Jobsuche — Germany's largest job database.

Uses the public REST endpoint that the official arbeitsagentur.de frontend uses,
with its public client key. See https://github.com/bundesAPI/jobsuche-api
"""
from __future__ import annotations

import base64

from ..http import get_json
from ..models import Job, strip_html

BASE = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
HEADERS = {"X-API-Key": "jobboerse-jobsuche"}

# angebotsart: 1 = Arbeit, 4 = Ausbildung/Duales Studium, 34 = Praktikum/Trainee, 2 = Selbstständigkeit
ANGEBOTSART = {"arbeit": 1, "praktikum": 34, "selbststaendig": 2}


def parse_search(data: dict) -> list[Job]:
    jobs = []
    for s in data.get("stellenangebote", []) or []:
        ort = s.get("arbeitsort", {}) or {}
        refnr = s.get("refnr", "")
        jobs.append(Job(
            source="arbeitsagentur",
            title=s.get("titel") or s.get("beruf", ""),
            company=s.get("arbeitgeber", ""),
            location=", ".join(x for x in (ort.get("ort"), ort.get("region")) if x),
            url=f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}" if refnr else "",
            apply_url=s.get("externeUrl", "") or "",
            posted=s.get("aktuelleVeroeffentlichungsdatum", "") or s.get("eintrittsdatum", ""),
            employment_type=s.get("beruf", ""),
            ats="arbeitsagentur",
            extra={"refnr": refnr, "entfernung": ort.get("entfernung")},
        ))
    return jobs


def search_arbeitsagentur(was: str, wo: str = "München", umkreis: int = 30,
                          angebotsart: str = "arbeit", veroeffentlichtseit: int = 14,
                          max_pages: int = 3, size: int = 50) -> list[Job]:
    out: list[Job] = []
    for page in range(1, max_pages + 1):
        params = {
            "was": was, "wo": wo, "umkreis": umkreis, "page": page, "size": size,
            "angebotsart": ANGEBOTSART.get(angebotsart, 1),
            "veroeffentlichtseit": veroeffentlichtseit, "pav": "false",
        }
        data = get_json(f"{BASE}/pc/v4/jobs", params=params, headers=HEADERS)
        batch = parse_search(data)
        out.extend(batch)
        total = int(data.get("maxErgebnisse", 0) or 0)
        if len(batch) < size or page * size >= total:
            break
    return out


def fetch_details(job: Job) -> Job:
    """Fill in the full description (one extra request per job)."""
    refnr = job.extra.get("refnr")
    if not refnr:
        return job
    enc = base64.b64encode(refnr.encode()).decode()
    d = get_json(f"{BASE}/pc/v4/jobdetails/{enc}", headers=HEADERS)
    job.description = strip_html(d.get("stellenbeschreibung", ""))
    job.apply_url = job.apply_url or d.get("allianzpartnerUrl", "") or ""
    return job
