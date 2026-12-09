"""Follow-up reminders and German follow-up drafts (never sent automatically)."""
from __future__ import annotations

from datetime import datetime

FOLLOWUP_DAYS = 14
GHOSTED_DAYS = 45

TEMPLATE = """Betreff: Nachfrage zu meiner Bewerbung als {title}

Sehr geehrte Damen und Herren,

am {applied} habe ich mich bei Ihnen als {title} beworben. Da mich die Stelle weiterhin sehr interessiert, wollte ich höflich nachfragen, ob es zum Stand meiner Bewerbung bereits Neuigkeiten gibt.

Für Rückfragen oder ein persönliches Gespräch stehe ich gerne zur Verfügung.

Mit freundlichen Grüßen
{name}
"""


def due_followups(tracker, now: datetime | None = None) -> list[dict]:
    """Applied jobs with no status change for FOLLOWUP_DAYS days."""
    now = now or datetime.now()
    out = []
    rows = tracker.conn.execute(
        "SELECT j.uid, j.title, j.company, j.applied_at, j.status, "
        "(SELECT MAX(at) FROM events e WHERE e.uid LIKE substr(j.uid,1,8) || '%') AS last_event "
        "FROM jobs j WHERE j.status='applied'").fetchall()
    for r in rows:
        last = r["last_event"] or r["applied_at"]
        if not last:
            continue
        days = (now - datetime.fromisoformat(last)).days
        if days >= FOLLOWUP_DAYS:
            out.append({"uid": r["uid"], "title": r["title"], "company": r["company"],
                        "applied_at": r["applied_at"], "days": days,
                        "ghosted": days >= GHOSTED_DAYS})
    return sorted(out, key=lambda d: -d["days"])


def draft(item: dict, name: str) -> str:
    applied = datetime.fromisoformat(item["applied_at"]).strftime("%d.%m.%Y")
    return TEMPLATE.format(title=item["title"], applied=applied, name=name)
