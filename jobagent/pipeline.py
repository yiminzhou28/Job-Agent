"""discover → score → store. Each source failing is logged and skipped."""
from __future__ import annotations

from . import sources
from .db import Tracker
from .models import Job
from .scoring import rule_score, llm_score
from .sources.arbeitsagentur import fetch_details


def discover(cfg: dict, days: int = 14, verbose: bool = True) -> list[Job]:
    loc = cfg.get("location", {})
    city, radius = loc.get("city", "München"), loc.get("radius_km", 40)
    jobs: list[Job] = []

    def run(label, fn, *a, **kw):
        try:
            got = fn(*a, **kw)
            jobs.extend(got)
            if verbose:
                print(f"  {label:<45} {len(got):>4}")
        except Exception as e:
            print(f"  {label:<45} FEHLER: {e}")

    for q in cfg.get("queries", []):
        ql = q.lower()
        kind = ("praktikum" if ql.startswith(("praktikum", "werkstudent", "hilfswissenschaftler"))
                else "arbeit")
        # Category 34 already means Praktikum/Werkstudent, so the word itself
        # in the search text only narrows results to titles containing it.
        term = q
        if kind == "praktikum":
            for w in ("Werkstudent ", "Praktikum "):
                if q.startswith(w):
                    term = q[len(w):]
        run(f"Arbeitsagentur: {q}", sources.search_arbeitsagentur, term, wo=city, umkreis=radius,
            angebotsart=kind, veroeffentlichtseit=days)
    for b in cfg.get("boards", []) or []:
        run(f"Board: {b.get('company') or b['spec']}", sources.fetch_board, b["spec"], b.get("company", ""))
    from .sources.watch import watch_page
    for w in cfg.get("watch_pages", []) or []:
        run(f"Seite: {w['label']}", watch_page, w["url"], w["label"])
    if cfg.get("use_arbeitnow"):
        run("Arbeitnow (München/Luxemburg/Remote)", sources.search_arbeitnow)
    return dedup(jobs)


def dedup(jobs: list[Job]) -> list[Job]:
    seen: dict[str, Job] = {}
    for j in jobs:
        prev = seen.get(j.uid)
        if prev is None or len(j.description) > len(prev.description):
            seen[j.uid] = j
    return list(seen.values())


def is_local(job: Job, cfg: dict) -> bool:
    """Board feeds are global; keep Munich-area or remote/Germany-wide roles."""
    if job.source == "arbeitsagentur" or job.source.startswith("watch:"):
        return True
    loc = job.location.lower()
    keys = ("luxembourg", "luxemburg", "kirchberg", "esch-sur-alzette", "belval", "bertrange",
            "münchen", "munich", "muenchen", "garching", "unterschleißheim", "ismaning",
            "unterföhring", "planegg", "martinsried", "oberpfaffenhofen", "ottobrunn",
            "remote", "germany", "deutschland")
    return any(k in loc for k in keys) or bool(job.extra.get("remote"))


def run_pipeline(cfg: dict, profile: dict, tracker: Tracker, days: int = 14,
                 use_llm: bool = False, details_top: int = 40) -> dict:
    print("Suche läuft …")
    # drop rows an older parser stored without title/company
    tracker.conn.execute("DELETE FROM jobs WHERE trim(coalesce(title,''))='' AND trim(coalesce(company,''))=''")
    tracker.conn.commit()
    jobs = [j for j in discover(cfg, days=days)
            if is_local(j, cfg) and (j.title.strip() or j.company.strip())]
    for j in jobs:
        rule_score(j, cfg)
    jobs.sort(key=lambda j: j.score, reverse=True)

    # full descriptions for the best Arbeitsagentur hits, then re-score
    for j in [j for j in jobs if j.source == "arbeitsagentur" and j.score > 0][:details_top]:
        try:
            fetch_details(j)
            rule_score(j, cfg)
        except Exception:
            pass

    min_score = cfg.get("scoring", {}).get("min_score", 35)
    if use_llm:
        for j in [j for j in jobs if j.score >= min_score][:60]:
            try:
                llm_score(j, profile)
            except Exception as e:
                print(f"  Claude-Bewertung übersprungen ({e.__class__.__name__})")
                break

    new = sum(tracker.upsert(j) for j in jobs if j.score > -100)
    for j in jobs:
        row = tracker.get(j.uid)
        if row and row["status"] == "new" and j.score >= min_score:
            tracker.set_status(j.uid, "shortlisted")
    return {"found": len(jobs), "new": new,
            "shortlisted": len([j for j in jobs if j.score >= min_score])}
