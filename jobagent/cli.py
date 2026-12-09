"""Command line: python -m jobagent <command>"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config
from .db import Tracker, STATUSES
from .models import Job

DB_PATH = config.DATA / "jobs.db"


def _tracker() -> Tracker:
    return Tracker(DB_PATH)


def _row_to_job(r) -> Job:
    j = Job(source=r["source"], title=r["title"], company=r["company"], location=r["location"] or "",
            url=r["url"] or "", apply_url=r["apply_url"] or "", description=r["description"] or "",
            ats=r["ats"] or "", extra=json.loads(r["extra"] or "{}"))
    j.score = r["score"] or 0
    return j


def cmd_search(a):
    from .pipeline import run_pipeline
    res = run_pipeline(config.search(), config.profile(), _tracker(), days=a.days, use_llm=a.llm)
    print(f"\nGefunden: {res['found']} · neu: {res['new']} · Shortlist: {res['shortlisted']}")
    cmd_report(a, quiet=True)
    print(f"Dashboard: {config.OUTPUT / 'dashboard.html'}")


def cmd_list(a):
    rows = _tracker().list(status=a.status, min_score=a.min, limit=a.n)
    for r in rows:
        print(f"{r['uid'][:8]}  {r['score']:>5.0f}  {r['status']:<12} {r['title'][:55]:<55}  {r['company'][:28]}")


def cmd_show(a):
    r = _tracker().get(a.uid)
    if not r:
        sys.exit("nicht gefunden")
    print(f"{r['title']} — {r['company']} ({r['location']})\nScore {r['score']}  Status {r['status']}")
    print("Gründe:", ", ".join(json.loads(r["score_reasons"] or "[]")))
    print("Link:", r["apply_url"] or r["url"])
    print("\n" + (r["description"] or "(keine Beschreibung)")[:3000])


def cmd_letter(a):
    from .letters import generate_letter, save_letter
    r = _tracker().get(a.uid)
    if not r:
        sys.exit("nicht gefunden")
    job, prof = _row_to_job(r), config.profile()
    text = generate_letter(job, prof, lang=a.lang)
    out = save_letter(job, text, config.OUTPUT / "letters", prof)
    _tracker().set_status(r["uid"], "letter_ready")
    print(text + f"\n\n→ gespeichert: {out}")


def cmd_apply(a):
    from .apply import assist
    t = _tracker()
    r = t.get(a.uid)
    if not r:
        sys.exit("nicht gefunden")
    prof = config.profile()
    docs = prof.get("documents", {})
    letters = sorted((config.OUTPUT / "letters").glob(f"Anschreiben {r['company'][:20]}*.pdf"))
    files = {"cv": config.ROOT / docs.get("cv_de" if a.lang == "de" else "cv_en", "")}
    if letters:
        files["cover_letter"] = letters[-1]
    log = assist(r["apply_url"] or r["url"], prof, files)
    if "SUBMITTED_BY_USER" in log:
        t.set_status(r["uid"], "applied")
        print("✓ als 'applied' markiert")
    else:
        t.set_status(r["uid"], "filled", note="form filled, not submitted")


def cmd_status(a):
    _tracker().set_status(a.uid, a.status, a.note or "")
    print("ok")


def cmd_report(a, quiet=False):
    from .report import build_report
    t = _tracker()
    p = build_report(t, config.OUTPUT / "dashboard.html")
    t.export_csv(config.OUTPUT / "jobs.csv")
    if not quiet:
        print(p)


def cmd_detect(a):
    from .sources import detect_board
    print(detect_board(a.url) or "Kein öffentlicher Feed erkannt — Firma wird über die Arbeitsagentur abgedeckt.")


def cmd_mail(a):
    from .mail_sync import fetch_events, apply_events
    events = fetch_events(days=a.days)
    for line in apply_events(_tracker(), events) or ["Keine neuen Bewerbungs-Mails."]:
        print(line)
    cmd_report(a, quiet=True)


def cmd_followup(a):
    from .followup import due_followups, draft
    prof = config.profile().get("personal", {})
    name = f"{prof.get('first_name', '')} {prof.get('last_name', '')}".strip()
    items = due_followups(_tracker())
    if not items:
        print("Nichts nachzufassen.")
    for it in items:
        flag = "  (wahrscheinlich keine Antwort mehr)" if it["ghosted"] else ""
        print(f"\n{it['uid'][:8]}  {it['company']} – {it['title']}  · {it['days']} Tage{flag}")
        if a.draft:
            print(draft(it, name))


def cmd_prep(a):
    from .prep import interview_pack
    r = _tracker().get(a.uid)
    if not r:
        sys.exit("nicht gefunden")
    text = interview_pack(_row_to_job(r), config.profile())
    out = config.OUTPUT / "interviews" / f"{r['company'][:30]} {r['title'][:40]}.md".replace("/", "-")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text + f"\n\n→ {out}")


def cmd_daily(a):
    """search → mail sync (if configured) → follow-ups → dashboard, in one go."""
    import os
    a.days, a.llm = 3, a.llm
    cmd_search(a)
    if os.environ.get("GMAIL_APP_PASSWORD"):
        a.days = 3
        cmd_mail(a)
    a.draft = False
    print("\nNachfassen:")
    cmd_followup(a)


def cmd_go(a):
    from .batch import run_batch
    run_batch(_tracker(), top=a.top, search_first=not a.no_search, open_forms=not a.letters_only)
    cmd_report(a, quiet=True)


def cmd_agent(a):
    from .agent import run_agent
    goal = " ".join(a.goal) or input("Ziel: ")
    print(run_agent(goal, _tracker()))
    cmd_report(a, quiet=True)


def cmd_debug_ba(a):
    """Print the raw shape of one Arbeitsagentur result (for fixing parsers)."""
    from .sources.arbeitsagentur import _search, _job_list, parse_search
    data = _search({"was": "Informatik", "wo": "München", "umkreis": 30, "angebotsart": 34,
                    "page": 1, "size": 2, "pav": "false"})
    items = _job_list(data)
    print("Top-level:", list(data.keys()) if isinstance(data, dict) else type(data))
    if items:
        print("Feldnamen:", list(items[0].keys()))
        print("Felder eines Treffers:", json.dumps(items[0], ensure_ascii=False, indent=1)[:1200])
    for j in parse_search(data):
        print("→ geparst:", j.title, "|", j.company, "|", j.location, "|", j.extra.get("refnr"))


def cmd_stats(a):
    for s, n in sorted(_tracker().stats().items()):
        print(f"{s:<14}{n}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobagent", description="Persönlicher Job-Such-Agent (München)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="alle Quellen durchsuchen, bewerten, speichern")
    s.add_argument("--days", type=int, default=14, help="nur Anzeigen der letzten N Tage")
    s.add_argument("--llm", action="store_true", help="Top-Treffer zusätzlich mit Claude bewerten")
    s.set_defaults(f=cmd_search)

    s = sub.add_parser("list", help="Shortlist anzeigen")
    s.add_argument("--status", choices=STATUSES)
    s.add_argument("--min", type=float, default=None)
    s.add_argument("-n", type=int, default=40)
    s.set_defaults(f=cmd_list)

    s = sub.add_parser("show"); s.add_argument("uid"); s.set_defaults(f=cmd_show)

    s = sub.add_parser("letter", help="Anschreiben generieren")
    s.add_argument("uid"); s.add_argument("--lang", choices=["de", "en"]); s.set_defaults(f=cmd_letter)

    s = sub.add_parser("apply", help="Formular im Browser vorausfüllen (Absenden machst du)")
    s.add_argument("uid"); s.add_argument("--lang", choices=["de", "en"], default="de"); s.set_defaults(f=cmd_apply)

    s = sub.add_parser("status"); s.add_argument("uid"); s.add_argument("status", choices=STATUSES)
    s.add_argument("--note"); s.set_defaults(f=cmd_status)

    s = sub.add_parser("report", help="Dashboard + CSV neu bauen"); s.set_defaults(f=cmd_report)
    s = sub.add_parser("detect", help="erkennt das Bewerbungssystem einer Karriere-URL")
    s.add_argument("url"); s.set_defaults(f=cmd_detect)
    s = sub.add_parser("stats"); s.set_defaults(f=cmd_stats)
    s = sub.add_parser("debug-ba", help="Rohdaten eines Arbeitsagentur-Treffers anzeigen")
    s.set_defaults(f=cmd_debug_ba)
    s = sub.add_parser("mail", help="Gmail lesen und Status (Absage/Interview/…) automatisch aktualisieren")
    s.add_argument("--days", type=int, default=3); s.set_defaults(f=cmd_mail)
    s = sub.add_parser("followup", help="Bewerbungen ohne Antwort seit 14+ Tagen (+ Entwurf zum Nachfassen)")
    s.add_argument("--draft", action="store_true"); s.set_defaults(f=cmd_followup)
    s = sub.add_parser("go", help="Ein Durchlauf: suchen → filtern → Anschreiben → Bewerbungen nacheinander öffnen")
    s.add_argument("--top", type=int, default=10)
    s.add_argument("--no-search", action="store_true", help="nur bereits gefundene Stellen")
    s.add_argument("--letters-only", action="store_true", help="nur Anschreiben/E-Mail-Entwürfe, keine Formulare")
    s.set_defaults(f=cmd_go)
    s = sub.add_parser("agent",help="Ziel in eigenen Worten: der Agent entscheidet selbst, welche Schritte nötig sind")
    s.add_argument("goal", nargs="*"); s.set_defaults(f=cmd_agent)
    s = sub.add_parser("daily",help="alles auf einmal: suchen, Mails syncen, Nachfass-Liste, Dashboard")
    s.add_argument("--llm", action="store_true"); s.set_defaults(f=cmd_daily)
    s = sub.add_parser("prep", help="Interview-Vorbereitungspaket erzeugen")
    s.add_argument("uid"); s.set_defaults(f=cmd_prep)

    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
