import email
from email import policy

from jobagent.batch import application_email, build_eml
from jobagent.models import Job


def test_application_email_found():
    d = "Wir freuen uns auf Ihre Bewerbung mit Lebenslauf an karriere@acme-gmbh.de. Datenschutz: datenschutz@acme-gmbh.de"
    assert application_email(d) == "karriere@acme-gmbh.de"


def test_application_email_ignores_unrelated():
    assert application_email("Fragen zum Datenschutz: datenschutz@acme.de") is None
    assert application_email("Kontakt für Presse: presse@acme.de, Tel. 089 123") is None


def test_build_eml(tmp_path):
    cv = tmp_path / "CV.pdf"
    cv.write_bytes(b"%PDF-1.4 test")
    job = Job(source="t", title="Werkstudent KI", company="Acme GmbH")
    prof = {"personal": {"first_name": "Yimin", "last_name": "Zhou", "email": "y@example.com"}}
    p = build_eml("hr@acme.de", job, "Sehr geehrte Damen und Herren, …", prof, [cv, None], tmp_path / "mail")
    msg = email.message_from_bytes(p.read_bytes(), policy=policy.default)
    assert msg["To"] == "hr@acme.de" and msg["X-Unsent"] == "1"
    assert "Werkstudent KI" in msg["Subject"]
    assert [part.get_filename() for part in msg.iter_attachments()] == ["CV.pdf"]
