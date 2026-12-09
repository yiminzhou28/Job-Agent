"""One-stop run: search → filter → letters → applications, one after another.

For each of the top N jobs:
  * the posting asks for applications by email → a ready .eml draft (letter in
    the body, CV + letter attached) is written to output/mail; double-click it,
    check it in Mail, press Send.
  * otherwise → the application page opens pre-filled; you check it, click
    Submit, then press [s] and the next one opens.
"""
from __future__ import annotations

import re
from email.message import EmailMessage
from pathlib import Path

from . import config
from .db import Tracker

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
APPLY_HINT = re.compile(r"bewerb|application|apply|lebenslauf|unterlagen|cv", re.I)
SKIP_ADDR = re.compile(r"^(no-?reply|datenschutz|privacy|info@arbeitsagentur|support)", re.I)


def application_email(description: str) -> str | None:
    """An address the posting says to send applications to, if any."""
    for m in EMAIL_RE.finditer(description or ""):
        addr = m.group(0).rstrip(".")
        if SKIP_ADDR.match(addr):
            continue
        window = description[max(0, m.start() - 200): m.end() + 50]
        if APPLY_HINT.search(window):
            return addr
    return None


def build_eml(to: str, job, letter: str, profile: dict, attachments: list[Path], out_dir: Path) -> Path:
    p = profile.get("personal", {})
    name = f"{p.get('first_name', '')} {p.get('last_name', '')}".strip()
    msg = EmailMessage()
    msg["To"] = to
    msg["From"] = f"{name} <{p.get('email', '')}>"
    msg["Subject"] = f"Bewerbung als {job.title} – {name}"
    msg["X-Unsent"] = "1"  # Apple Mail / Outlook open it as an editable draft
    msg.set_content(letter)
    for f in attachments:
        if f and f.exists():
            msg.add_attachment(f.read_bytes(), maintype="application", subtype="pdf", filename=f.name)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w\- ]", "_", f"{job.company} {job.title}")[:70].strip()
    path = out_dir / f"{safe}.eml"
    path.write_bytes(bytes(msg))
    return path


def run_batch(tracker: Tracker, top: int = 10, min_score: float | None = None,
              search_first: bool = True, open_forms: bool = True) -> list[str]:
    from .cli import _row_to_job
    from .letters import generate_letter, save_letter

    cfg, prof = config.search(), config.profile()
    if search_first:
        from .pipeline import run_pipeline
        res = run_pipeline(cfg, prof, tracker, days=14)
        print(f"\nGefunden: {res['found']} · neu: {res['new']} · Shortlist: {res['shortlisted']}")

    min_score = cfg.get("scoring", {}).get("min_score", 35) if min_score is None else min_score
    rows = [r for r in tracker.list(min_score=min_score, limit=200)
            if r["status"] in ("new", "shortlisted", "letter_ready")][:top]
    if not rows:
        print("Keine offenen Stellen über dem Mindestscore.")
        return []

    print(f"\nTop {len(rows)}:")
    for i, r in enumerate(rows, 1):
        print(f"  {i:>2}. {r['score']:>3.0f}  {r['title'][:60]} – {r['company'][:30]}")
    keep = input("\nWelche bewerben? (Enter = alle, z. B. 1 3 5, q = abbrechen) > ").strip()
    if keep.lower() == "q":
        return []
    if keep:
        idx = {int(x) for x in keep.split() if x.isdigit()}
        rows = [r for i, r in enumerate(rows, 1) if i in idx]

    docs = prof.get("documents", {})
    log = []
    for n, r in enumerate(rows, 1):
        job = _row_to_job(r)
        print(f"\n[{n}/{len(rows)}] {job.title} – {job.company}")
        letter = generate_letter(job, prof)
        pdf = save_letter(job, letter, config.OUTPUT / "letters", prof)
        cv = config.ROOT / docs.get("cv_de", "")
        to = application_email(job.description)
        if to:
            eml = build_eml(to, job, letter, prof, [cv, pdf if pdf.suffix == ".pdf" else None],
                            config.OUTPUT / "mail")
            tracker.set_status(r["uid"], "letter_ready", note=f"E-Mail-Entwurf an {to}")
            print(f"  ✉  Bewerbung per E-Mail an {to} → Entwurf: {eml}")
            log.append(f"mail-draft {job.company}")
            continue
        tracker.set_status(r["uid"], "letter_ready")
        if not open_forms:
            log.append(f"letter {job.company}")
            continue
        from .apply import assist
        files = {"cv": cv}
        if pdf.suffix == ".pdf":
            files["cover_letter"] = pdf
        result = assist(job.apply_url or job.url, prof, files)
        if "SUBMITTED_BY_USER" in result:
            tracker.set_status(r["uid"], "applied")
            log.append(f"applied {job.company}")
        else:
            tracker.set_status(r["uid"], "filled")
            log.append(f"filled {job.company}")
    print("\nFertig:", ", ".join(log))
    return log
