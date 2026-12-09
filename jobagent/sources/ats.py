"""Company career boards via the ATS vendors' PUBLIC job-board endpoints.

These are the read-only endpoints the vendors publish so companies can show
their openings anywhere (no login, no key):

  Greenhouse      boards-api.greenhouse.io/v1/boards/{board}/jobs
  Lever           api.lever.co/v0/postings/{company}  (EU: api.eu.lever.co)
  Ashby           api.ashbyhq.com/posting-api/job-board/{board}
  SmartRecruiters api.smartrecruiters.com/v1/companies/{company}/postings
  Recruitee       {company}.recruitee.com/api/offers/
  Personio        {company}.jobs.personio.de/xml
  Workday         {host}/wday/cxs/{tenant}/{site}/jobs  (JSON used by the career page itself)

Big Munich employers on SAP SuccessFactors / Avature / own portals don't
expose such a feed; most of them also publish to the Arbeitsagentur, which is
why that source is the backbone of the agent.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

from ..http import get_json, post_json, get_text, SourceBlocked
from ..models import Job, strip_html


# ---------- parsers (pure functions, unit-tested with fixtures) ----------

def parse_greenhouse(board: str, data: dict) -> list[Job]:
    out = []
    for j in data.get("jobs", []):
        out.append(Job(
            source=f"greenhouse:{board}", ats="greenhouse",
            title=j.get("title", ""), company=board,
            location=(j.get("location") or {}).get("name", ""),
            url=j.get("absolute_url", ""), apply_url=j.get("absolute_url", ""),
            description=strip_html(j.get("content", "")),
            posted=j.get("updated_at", ""),
            extra={"id": j.get("id")},
        ))
    return out


def parse_lever(company: str, data: list) -> list[Job]:
    out = []
    for j in data:
        cats = j.get("categories", {}) or {}
        out.append(Job(
            source=f"lever:{company}", ats="lever",
            title=j.get("text", ""), company=company,
            location=cats.get("location", "") or "",
            url=j.get("hostedUrl", ""), apply_url=j.get("applyUrl", "") or j.get("hostedUrl", ""),
            description=j.get("descriptionPlain", "") or strip_html(j.get("description", "")),
            employment_type=cats.get("commitment", "") or "",
            posted=str(j.get("createdAt", "")),
        ))
    return out


def parse_ashby(board: str, data: dict) -> list[Job]:
    out = []
    for j in data.get("jobs", []):
        out.append(Job(
            source=f"ashby:{board}", ats="ashby",
            title=j.get("title", ""), company=board,
            location=j.get("location", "") or "",
            url=j.get("jobUrl", ""), apply_url=j.get("applyUrl", "") or j.get("jobUrl", ""),
            description=j.get("descriptionPlain", "") or strip_html(j.get("descriptionHtml", "")),
            employment_type=j.get("employmentType", "") or "",
            posted=j.get("publishedAt", "") or "",
            extra={"remote": j.get("isRemote")},
        ))
    return out


def parse_smartrecruiters(company: str, data: dict) -> list[Job]:
    out = []
    for j in data.get("content", []):
        loc = j.get("location", {}) or {}
        jid = j.get("id", "")
        url = f"https://jobs.smartrecruiters.com/{company}/{jid}"
        out.append(Job(
            source=f"smartrecruiters:{company}", ats="smartrecruiters",
            title=j.get("name", ""), company=(j.get("company") or {}).get("name", company),
            location=", ".join(x for x in (loc.get("city"), loc.get("country")) if x),
            url=url, apply_url=url,
            employment_type=(j.get("typeOfEmployment") or {}).get("label", ""),
            posted=j.get("releasedDate", ""),
        ))
    return out


def parse_recruitee(company: str, data: dict) -> list[Job]:
    out = []
    for j in data.get("offers", []):
        out.append(Job(
            source=f"recruitee:{company}", ats="recruitee",
            title=j.get("title", ""), company=j.get("company_name", company),
            location=j.get("location", "") or j.get("city", ""),
            url=j.get("careers_url", ""), apply_url=j.get("careers_apply_url", "") or j.get("careers_url", ""),
            description=strip_html(j.get("description", "")),
            employment_type=j.get("employment_type_code", "") or "",
            posted=j.get("published_at", "") or "",
        ))
    return out


def parse_personio(company: str, xml_text: str) -> list[Job]:
    root = ET.fromstring(xml_text)
    out = []
    for p in root.findall("position"):
        pid = (p.findtext("id") or "").strip()
        desc = " ".join(strip_html(d.findtext("value") or "") for d in p.findall("jobDescriptions/jobDescription"))
        url = f"https://{company}.jobs.personio.de/job/{pid}"
        out.append(Job(
            source=f"personio:{company}", ats="personio",
            title=(p.findtext("name") or "").strip(),
            company=(p.findtext("subcompany") or company).strip(),
            location=(p.findtext("office") or "").strip(),
            url=url, apply_url=url, description=desc,
            employment_type=(p.findtext("employmentType") or "").strip(),
            posted=(p.findtext("createdAt") or "").strip(),
        ))
    return out


def parse_workday(base: str, site: str, company: str, data: dict) -> list[Job]:
    out = []
    for j in data.get("jobPostings", []):
        path = j.get("externalPath", "")
        url = f"{base}/{site}{path}" if path else ""
        out.append(Job(
            source=f"workday:{company}", ats="workday",
            title=j.get("title", ""), company=company,
            location=j.get("locationsText", "") or "",
            url=url, apply_url=url, posted=j.get("postedOn", "") or "",
        ))
    return out


# ---------- fetchers ----------

def fetch_greenhouse(board: str) -> list[Job]:
    return parse_greenhouse(board, get_json(
        f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"}))


def fetch_lever(company: str) -> list[Job]:
    for host in ("api.lever.co", "api.eu.lever.co"):
        try:
            data = get_json(f"https://{host}/v0/postings/{company}", params={"mode": "json"})
            if data:
                return parse_lever(company, data)
        except Exception:
            continue
    return []


def fetch_ashby(board: str) -> list[Job]:
    return parse_ashby(board, get_json(f"https://api.ashbyhq.com/posting-api/job-board/{board}"))


def fetch_smartrecruiters(company: str, query: str = "") -> list[Job]:
    jobs, offset = [], 0
    while True:
        data = get_json(f"https://api.smartrecruiters.com/v1/companies/{company}/postings",
                        params={"limit": 100, "offset": offset, "q": query})
        batch = parse_smartrecruiters(company, data)
        jobs.extend(batch)
        offset += 100
        if not batch or offset >= int(data.get("totalFound", 0)):
            return jobs


def fetch_recruitee(company: str) -> list[Job]:
    return parse_recruitee(company, get_json(f"https://{company}.recruitee.com/api/offers/"))


def fetch_personio(company: str) -> list[Job]:
    return parse_personio(company, get_text(f"https://{company}.jobs.personio.de/xml?language=de"))


def fetch_workday(careers_url: str, company: str = "", search: str = "", max_jobs: int = 200) -> list[Job]:
    """careers_url like https://siemens.wd3.myworkdayjobs.com/en-US/External"""
    u = urlparse(careers_url)
    parts = [p for p in u.path.split("/") if p]
    site = parts[-1] if parts else ""
    tenant = u.netloc.split(".")[0]
    base = f"{u.scheme}://{u.netloc}"
    api = f"{base}/wday/cxs/{tenant}/{site}/jobs"
    jobs, offset = [], 0
    while offset < max_jobs:
        data = post_json(api, {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": search})
        batch = parse_workday(f"{base}/{'/'.join(parts[:-1])}".rstrip("/"), site, company or tenant, data)
        jobs.extend(batch)
        offset += 20
        if len(batch) < 20 or offset >= int(data.get("total", 0) or 0):
            break
    return jobs


# ---------- board detection from a careers URL ----------

_PATTERNS = [
    ("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/([^/?#]+)"),
    ("lever", r"jobs(?:\.eu)?\.lever\.co/([^/?#]+)"),
    ("ashby", r"jobs\.ashbyhq\.com/([^/?#]+)"),
    ("smartrecruiters", r"(?:careers|jobs)\.smartrecruiters\.com/([^/?#]+)"),
    ("recruitee", r"([a-z0-9-]+)\.recruitee\.com"),
    ("personio", r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)"),
    ("workday", r"(\w+\.wd\d+\.myworkdayjobs\.com/.+)"),
]


def detect_board(url: str) -> tuple[str, str] | None:
    """Return (ats, slug) for a careers URL, e.g. ('lever', 'helsing')."""
    for ats, pat in _PATTERNS:
        m = re.search(pat, url, flags=re.I)
        if m:
            return ats, (url if ats == "workday" else m.group(1))
    return None


_FETCHERS = {
    "greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby,
    "smartrecruiters": fetch_smartrecruiters, "recruitee": fetch_recruitee,
    "personio": fetch_personio,
}


def fetch_board(spec: str, company: str = "") -> list[Job]:
    """spec = 'lever:helsing' or 'workday:https://...' or a careers URL."""
    if ":" in spec and spec.split(":", 1)[0] in (*_FETCHERS, "workday"):
        ats, slug = spec.split(":", 1)
    else:
        found = detect_board(spec)
        if not found:
            raise ValueError(f"Unknown board: {spec}")
        ats, slug = found
    try:
        if ats == "workday":
            return fetch_workday(slug, company=company)
        jobs = _FETCHERS[ats](slug)
        if company:
            for j in jobs:
                j.company = company
        return jobs
    except SourceBlocked as e:
        print(f"  ! {e}")
        return []
