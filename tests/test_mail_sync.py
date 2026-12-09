from jobagent.mail_sync import classify, company_from_sender

# Wording modelled on real German/English recruiting mails.


def test_rejection_de():
    body = ("Dennoch hat es bei der Besetzung der ausgeschriebenen Stelle für die engere Auswahl "
            "diesmal leider nicht gereicht.")
    assert classify("sew-recruiting@myhr.sew-eurodrive.com", "Ihre Bewerbung: Praktikum", body) == "rejected"


def test_rejection_en():
    body = "we have received other applications that are a closer match with the requirements"
    assert classify("SuccessFactors@bmwgroup.com", "Feedback on your application", body) == "rejected"


def test_interview():
    body = "Gerne laden wir Sie zu einem ersten virtuellen Kennenlernen ein. Bewerbung"
    assert classify("montana-jobs@m.personio.de", "Einladung zum Videointerview", body) == "interview"


def test_received():
    body = "Vielen Dank für Ihre Bewerbung bei Amazon! Wir haben deine Bewerbung erhalten."
    assert classify("noreply@mail.amazon.jobs", "Vielen Dank für Ihre Bewerbung bei Amazon.", body) == "received"


def test_action_needed():
    body = "Sie haben eine Bewerbung begonnen, diese jedoch noch nicht eingereicht. Entwurf"
    assert classify("talentacquisition@siemens.com", "Application draft reminder", body) == "action"


def test_job_alerts_ignored():
    assert classify("donotreply@jobalert.indeed.com", "Werkstudent Data bei BMW", "Bewerbung") is None
    assert classify("jobs-noreply@linkedin.com", "Intern Data Science", "application") is None


def test_company_from_sender():
    assert company_from_sender("noreply@mail.amazon.jobs") == "Amazon"
    assert company_from_sender("x@myhr.sew-eurodrive.com") == "Sew Eurodrive"
    assert company_from_sender("montana-jobs@m.personio.de", "MONTANA") == "MONTANA"
