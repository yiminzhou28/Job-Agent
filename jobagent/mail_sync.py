"""Read application emails from Gmail (IMAP, app password) and update the tracker.

Setup (once):
  1. Google account → Security → 2-Step Verification on → App passwords → create one for "Mail".
  2. export GMAIL_USER=you@gmail.com GMAIL_APP_PASSWORD=xxxxxxxxxxxxxxxx

Read-only: messages are opened with BODY.PEEK, so nothing is marked as read,
moved, answered or deleted.
"""
from __future__ import annotations

import email
import imaplib
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

from .models import strip_html

# Order matters: the first matching class wins.
RULES: list[tuple[str, list[str]]] = [
    ("offer", [r"\bzusage\b", r"freuen uns,? ihnen mitteilen zu (können|dürfen),? dass wir ihnen",
               r"pleased to offer", r"job offer", r"arbeitsvertrag", r"vertragsangebot"]),
    ("rejected", [r"\bleider\b", r"unfortunately", r"nicht berücksichtig", r"other candidates",
                  r"anderen? (kandidat|bewerber)", r"not (be )?(moving|move) forward",
                  r"closer match", r"cannot progress", r"absage", r"nicht weiter(verfolgen|kommen)",
                  r"engere[n]? auswahl.*nicht gereicht"]),
    ("interview", [r"interview", r"vorstellungsgespräch", r"kennenlern", r"einladung zum",
                   r"invite you to", r"gespräch.*termin", r"assessment center"]),
    ("action", [r"weitere informationen", r"unterlagen (nach|zu)reichen", r"zusatzblatt",
                r"complete your application", r"additional information", r"entwurf", r"draft"]),
    ("received", [r"vielen dank für (ihre|deine) bewerbung", r"thank you for (your application|applying)",
                  r"eingangsbestätigung", r"application (is now with us|received)",
                  r"bewerbung (ist )?(bei uns )?eingegangen", r"haben (ihre|deine) bewerbung erhalten"]),
]

NOT_APPLICATION = [r"jobalert", r"match\.indeed", r"jobs-noreply@linkedin", r"careerfairy",
                   r"newsletter", r"unsubscribe from job alerts"]

STATUS_FOR = {"offer": "offer", "rejected": "rejected", "interview": "interview",
              "action": "shortlisted", "received": "applied"}


@dataclass
class MailEvent:
    date: datetime
    sender: str
    subject: str
    kind: str          # offer / rejected / interview / action / received
    company_hint: str
    snippet: str


def _dec(s) -> str:
    try:
        return str(make_header(decode_header(s or "")))
    except Exception:
        return s or ""


def _body(msg) -> str:
    if msg.is_multipart():
        parts = [p for p in msg.walk() if p.get_content_type() in ("text/plain", "text/html")]
        part = next((p for p in parts if p.get_content_type() == "text/plain"), parts[0] if parts else None)
        if part is None:
            return ""
        raw = part.get_payload(decode=True) or b""
        text = raw.decode(part.get_content_charset() or "utf-8", "replace")
        return strip_html(text) if part.get_content_type() == "text/html" else text
    raw = msg.get_payload(decode=True) or b""
    text = raw.decode(msg.get_content_charset() or "utf-8", "replace")
    return strip_html(text) if msg.get_content_type() == "text/html" else text


def classify(sender: str, subject: str, body: str) -> str | None:
    head = f"{sender} {subject}".lower()
    if any(re.search(p, head) for p in NOT_APPLICATION):
        return None
    text = f"{subject}\n{body[:4000]}".lower()
    if not re.search(r"bewerb|application|applying|interview|stelle|position|candidate", text):
        return None
    for kind, pats in RULES:
        if any(re.search(p, text) for p in pats):
            return kind
    return None


def company_from_sender(sender: str, display: str = "") -> str:
    addr = parseaddr(sender)[1].lower()
    domain = addr.split("@")[-1]
    parts = [p for p in domain.split(".") if p not in ("com", "de", "jobs", "mail", "myhr", "m", "hr",
                                                        "noreply", "careers", "karriere", "net", "org")]
    if any(x in domain for x in ("personio", "successfactors", "indeed", "workday", "greenhouse", "lever")):
        return display or (parts[0] if parts else domain)
    return (parts[-1] if parts else domain).replace("-", " ").title()


def fetch_events(days: int = 3, user: str | None = None, password: str | None = None) -> list[MailEvent]:
    user = user or os.environ["GMAIL_USER"]
    password = password or os.environ["GMAIL_APP_PASSWORD"]
    since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
    events: list[MailEvent] = []
    with imaplib.IMAP4_SSL("imap.gmail.com") as M:
        M.login(user, password)
        M.select("INBOX", readonly=True)
        _, ids = M.search(None, f'(SINCE "{since}")')
        for mid in ids[0].split():
            _, data = M.fetch(mid, "(BODY.PEEK[])")
            msg = email.message_from_bytes(data[0][1])
            sender, subject = _dec(msg.get("From")), _dec(msg.get("Subject"))
            body = _body(msg)
            kind = classify(sender, subject, body)
            if not kind:
                continue
            display = parseaddr(sender)[0]
            events.append(MailEvent(
                date=parsedate_to_datetime(msg.get("Date")), sender=sender, subject=subject,
                kind=kind, company_hint=company_from_sender(sender, display),
                snippet=re.sub(r"\s+", " ", body)[:200]))
    return sorted(events, key=lambda e: e.date)


def apply_events(tracker, events: list[MailEvent]) -> list[str]:
    """Match each event to a tracked job by company name; log what changed."""
    log = []
    rows = tracker.conn.execute("SELECT uid, company, title, status FROM jobs").fetchall()
    for ev in events:
        hint = ev.company_hint.lower()
        subj = ev.subject.lower()
        match = next((r for r in rows if r["company"] and (r["company"].lower().split()[0] in hint
                      or r["company"].lower().split()[0] in subj)), None)
        new_status = STATUS_FOR[ev.kind]
        if match:
            tracker.set_status(match["uid"], new_status, note=f"mail {ev.date:%d.%m.} {ev.subject[:80]}")
            log.append(f"{match['company']} – {match['title'][:40]}: {new_status}")
        else:
            log.append(f"(nicht zugeordnet) {ev.company_hint}: {ev.kind} – {ev.subject[:70]}")
    return log
