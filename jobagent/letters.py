"""Tailored Anschreiben / cover letters.

With ANTHROPIC_API_KEY: Claude writes a letter tailored to the posting, under
strict honesty rules (only facts from profile.yaml, gaps stated plainly).
Without a key: a clean German template is filled in, to edit by hand.
"""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from .models import Job

LETTER_PROMPT = """Schreibe ein Anschreiben für die folgende Stelle.

HARTE REGELN:
1. Verwende ausschließlich Fakten aus dem Profil. Erfinde keine Projekte, Tools, Noten, Zahlen oder Erfahrungen.
2. Übertreibe nicht. Wenn die Stelle etwas verlangt, das im Profil fehlt oder unter "not_yet"/"honesty_notes" steht,
   sag es ehrlich und kurz und zeige Lernbereitschaft (z. B. "ROS habe ich noch nicht eingesetzt, arbeite mich aber gezielt ein").
3. Erwähne die Durchschnittsnote nicht.
4. Sag, dass die Immatrikulation während der gesamten Tätigkeit gesichert ist (bei Werkstudent/Praktikum).
5. Frühester Start: {start}. Gehalt nur falls gefragt: {salary}.
6. Sprache: {lang_name}. Länge: max. 1 Seite (ca. 250–330 Wörter). Ton: höflich-formell ({address_form}), natürlich, keine Floskelketten.
7. Konkreter Bezug auf 2–3 Anforderungen aus der Ausschreibung, jeweils mit einem passenden echten Beleg aus dem Profil.
8. Kein Betreff-Platzhalter, keine eckigen Klammern; gib nur den Brieftext ab "{salutation}" bis zur Grußformel mit Namen.

PROFIL (JSON):
{profile}

STELLE:
Titel: {title}
Unternehmen: {company}
Ort: {location}
Ausschreibung:
{description}
"""

TEMPLATE_DE = """{salutation}

mit großem Interesse habe ich Ihre Ausschreibung „{title}" gelesen. Ich studiere Informatik (B.Sc., Anwendungsfach Statistik) an der LMU München und möchte mein Wissen aus Studium und Praxis gern in Ihrem Team bei {company} einbringen.

Im Studium und in meiner aktuellen Tätigkeit als Tutorin für Datenbanksysteme an der LMU arbeite ich regelmäßig mit Python, SQL und R. Im Statistik-Praxisprojekt zum International Stroke Trial habe ich ein vierköpfiges Team geleitet und den Teil zu wiederkehrenden Schlaganfällen ausgewertet. Derzeit arbeite ich in einem Computer-Vision-Projekt mit PyTorch, in das ich mich gerade einarbeite. Ein Praktikum im Bereich IT & Data bei der Hua Xia Bank hat mir zudem Einblick in den Umgang mit Daten in einem großen Unternehmen gegeben.

Neben Deutsch und Englisch spreche ich Chinesisch als Muttersprache sowie Japanisch; als Messe-Dolmetscherin (u. a. ISPO München) habe ich gelernt, auch unter Zeitdruck präzise zu kommunizieren.

Meine Immatrikulation ist während der gesamten Tätigkeit gesichert. Ich kann ab dem {start} beginnen.

Über die Gelegenheit zu einem persönlichen Gespräch freue ich mich sehr.

Mit freundlichen Grüßen
{name}
"""


def _lang(job: Job) -> str:
    llm = job.extra.get("llm", {}) if isinstance(job.extra, dict) else {}
    if llm.get("language") in ("de", "en"):
        return llm["language"]
    text = f"{job.title} {job.description[:1500]}".lower()
    en = sum(text.count(w) for w in (" the ", " and ", " you ", " we ", " with "))
    de = sum(text.count(w) for w in (" der ", " die ", " und ", " sie ", " wir ", " mit "))
    return "en" if en > de else "de"


def generate_letter(job: Job, profile: dict, lang: str | None = None,
                    model: str = "claude-sonnet-5-5") -> str:
    lang = lang or _lang(job)
    pers = profile.get("personal", {})
    name = f"{pers.get('first_name', '')} {pers.get('last_name', '')}".strip()
    prefs = profile.get("preferences", {})
    start = prefs.get("start_date", "01.03.2027")
    salutation = "Sehr geehrte Damen und Herren," if lang == "de" else "Dear Hiring Team,"

    if not os.environ.get("ANTHROPIC_API_KEY"):
        return TEMPLATE_DE.format(salutation="Sehr geehrte Damen und Herren,", title=job.title,
                                  company=job.company, start=start, name=name)

    import anthropic
    client = anthropic.Anthropic()
    prompt = LETTER_PROMPT.format(
        start=start, salary=prefs.get("salary", "nach Vereinbarung"),
        lang_name="Deutsch" if lang == "de" else "Englisch",
        address_form="Sie-Form" if lang == "de" else "formal",
        salutation=salutation,
        profile=json.dumps(profile, ensure_ascii=False),
        title=job.title, company=job.company, location=job.location,
        description=job.description[:8000],
    )
    msg = client.messages.create(model=model, max_tokens=1500,
                                 messages=[{"role": "user", "content": prompt}])
    return msg.content[0].text.strip()


def save_letter(job: Job, text: str, out_dir: Path, profile: dict) -> Path:
    """Write .md and (if reportlab is installed) a simple DIN-style PDF."""
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in f"{job.company} {job.title}")[:80].strip()
    md = out_dir / f"Anschreiben {safe}.md"
    md.write_text(text, encoding="utf-8")
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError:
        return md
    p = profile.get("personal", {})
    pdf = md.with_suffix(".pdf")
    styles = getSampleStyleSheet()
    body = styles["BodyText"]; body.fontSize = 11; body.leading = 15
    sender = "<br/>".join(x for x in (f"{p.get('first_name','')} {p.get('last_name','')}", p.get("street", ""),
                                      f"{p.get('postal_code','')} {p.get('city','')}".strip(),
                                      p.get("email", ""), p.get("phone", "")) if x)
    story = [Paragraph(sender, body), Spacer(1, 0.8 * cm),
             Paragraph(job.company, body), Spacer(1, 0.6 * cm),
             Paragraph(f"München, {date.today().strftime('%d.%m.%Y')}", body), Spacer(1, 0.6 * cm),
             Paragraph(f"<b>Bewerbung als {job.title}</b>", body), Spacer(1, 0.4 * cm)]
    for para in text.split("\n\n"):
        story += [Paragraph(para.replace("\n", "<br/>"), body), Spacer(1, 0.25 * cm)]
    SimpleDocTemplate(str(pdf), pagesize=A4, leftMargin=2.5 * cm, rightMargin=2 * cm,
                      topMargin=2 * cm, bottomMargin=2 * cm).build(story)
    return pdf
