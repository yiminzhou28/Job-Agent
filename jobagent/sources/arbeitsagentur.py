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

# angebotsart: 1 = Arbeit, 4 = Ausbildung/Duales Studium, 34 = Praktikum/Trainee/Werkstudent,
# 2 = Selbstständigkeit. Werkstudent ads are filed under 34 on arbeitsagentur.de.
ANGEBOTSART = {"arbeit": 1, "praktikum": 34, "werkstudent": 34, "selbststaendig": 2}


def _job_list(data) -> list[dict]:
    """v4 puts jobs under 'stellenangebote'; newer versions rename/nest it.
    Take the first list of dicts that look like job postings."""
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if not isinstance(data, dict):
        return []
    for key in ("stellenangebote", "ergebnisliste", "jobs", "stellen", "results", "content"):
        v = data.get(key)
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v
        if isinstance(v, dict):
            found = _job_list(v)
            if found:
                return found
    for v in data.values():
        if isinstance(v, list) and v and isinstance(v[0], dict) and \
                any(k in v[0] for k in ("titel", "beruf", "refnr", "referenznummer", "arbeitgeber")):
            return v
    return []


def _ort(s: dict) -> dict:
    """v4: {'arbeitsort': {'ort': ...}}; v6: {'arbeitsorte': [{'adresse': {'ort': ...}, ...}]}"""
    o = s.get("arbeitsort") or s.get("arbeitsorte") or {}
    if isinstance(o, list):
        o = o[0] if o else {}
    if not isinstance(o, dict):
        return {}
    if isinstance(o.get("adresse"), dict):
        o = {**o["adresse"], "entfernung": o.get("entfernung", s.get("entfernung"))}
    return o


def _first(s: dict, *keys: str) -> str:
    for k in keys:
        v = s.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict):
            for kk in ("name", "titel", "von"):
                if isinstance(v.get(kk), str) and v[kk].strip():
                    return v[kk].strip()
    return ""


def _title(s: dict) -> str:
    t = _first(s, "titel", "stellenangebotsTitel", "stellentitel", "stellenbezeichnung", "bezeichnung")
    if t:
        return t
    for k, v in s.items():  # any *titel* field
        if "titel" in k.lower() and isinstance(v, str) and v.strip():
            return v.strip()
    return _first(s, "hauptberuf", "beruf")


def _external_url(s: dict) -> str:
    u = _first(s, "externeUrl", "externeURL", "stellenangebotsUrl", "bewerbungsUrl")
    if u:
        return u
    for k, v in s.items():
        if "url" in k.lower() and isinstance(v, str) and v.startswith("http"):
            return v
    return ""


def _total(data) -> int:
    if isinstance(data, dict):
        for k in ("maxErgebnisse", "anzahlErgebnisse", "totalElements", "total"):
            if data.get(k) is not None:
                try:
                    return int(data[k])
                except (TypeError, ValueError):
                    pass
    return 0


def parse_search(data: dict) -> list[Job]:
    jobs = []
    for s in _job_list(data):
        ort = _ort(s)
        refnr = s.get("refnr") or s.get("referenznummer") or ""
        company = _first(s, "arbeitgeber", "firma", "arbeitgeberName", "unternehmen")
        posted = (_first(s, "aktuelleVeroeffentlichungsdatum", "veroeffentlichungszeitraum",
                         "datumErsteVeroeffentlichung", "eintrittsdatum"))
        jobs.append(Job(
            source="arbeitsagentur",
            title=_title(s),
            company=company,
            location=", ".join(x for x in (ort.get("ort"), ort.get("region")) if x),
            url=f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}" if refnr else "",
            apply_url=_external_url(s),
            posted=posted,
            employment_type=_first(s, "beruf", "hauptberuf"),
            ats="arbeitsagentur",
            extra={"refnr": refnr, "entfernung": ort.get("entfernung") or s.get("entfernung")},
        ))
    return jobs


_working_version: list[str] = []


def _search(params: dict) -> dict:
    """The BA moves its search endpoint between versions (v6 current, v4 older).
    Try the newest first and remember which one answers."""
    from ..http import SourceBlocked
    versions = _working_version or ["v6", "v5", "v4"]
    last_err: Exception | None = None
    for v in versions:
        try:
            data = get_json(f"{BASE}/pc/{v}/jobs", params=params, headers=HEADERS)
            if not _working_version:
                _working_version.append(v)
            return data
        except SourceBlocked as e:
            last_err = e
        except Exception as e:  # 404 etc. for a retired version
            last_err = e
    raise last_err or RuntimeError("Arbeitsagentur nicht erreichbar")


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
        data = _search(params)
        batch = parse_search(data)
        if not batch and page == 1 and data and _total(data) > 0:
            keys = list(data.keys())[:12] if isinstance(data, dict) else type(data).__name__
            print(f"    (0 Treffer für '{was}'; Antwortfelder: {keys})")
        out.extend(batch)
        total = _total(data)
        if len(batch) < size or (total and page * size >= total):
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
