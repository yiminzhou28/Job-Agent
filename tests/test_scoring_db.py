from jobagent.config import load_yaml
from jobagent.db import Tracker
from jobagent.models import Job
from jobagent.scoring import rule_score
from jobagent.apply import match_field, match_file
from jobagent.pipeline import dedup
from jobagent.letters import generate_letter
from jobagent.report import build_report

CFG = load_yaml("search.yaml")


def J(title, company="Acme", desc=""):
    return Job(source="test", title=title, company=company, location="München", description=desc)


def test_student_role_beats_plain():
    a = rule_score(J("Werkstudent Data Science (m/w/d)", "Siemens AG", "Python, SQL"), CFG)
    b = rule_score(J("Data Scientist", "Acme", "Python"), CFG)
    assert a.score > b.score and "big company" in a.score_reasons


def test_excludes():
    assert rule_score(J("Senior ML Engineer"), CFG).score == -100
    assert rule_score(J("Ausbildung Fachinformatiker"), CFG).score == -100


def test_masters_requirement_not_penalised():
    a = rule_score(J("Werkstudent KI", desc="Masterstudium erforderlich"), CFG)
    b = rule_score(J("Werkstudent KI", desc=""), CFG)
    assert a.score == b.score


def test_thesis_offer_penalised():
    assert rule_score(J("Masterarbeit Machine Learning"), CFG).score < rule_score(J("Praktikum Machine Learning"), CFG).score


def test_language_cross_bonus():
    s = rule_score(J("Werkstudent Data Analyst", desc="Chinesischkenntnisse von Vorteil, SQL"), CFG)
    assert "specialist × language" in s.score_reasons


def test_short_word_boundary():
    # 'ki' must not match inside 'Kita'
    s = rule_score(J("Praktikum Kita-Verwaltung"), CFG)
    assert "ki" not in s.score_reasons


def test_dedup_keeps_longest():
    a, b = J("Werkstudent X", desc="short"), J("Werkstudent X", desc="a much longer description")
    [k] = dedup([a, b])
    assert k.description.startswith("a much")


def test_tracker(tmp_path):
    t = Tracker(tmp_path / "j.db")
    j = rule_score(J("Werkstudent KI", "BMW AG"), CFG)
    assert t.upsert(j) is True and t.upsert(j) is False
    t.set_status(j.uid[:8], "applied")
    assert t.get(j.uid)["applied_at"]
    t.export_csv(tmp_path / "x.csv")
    assert build_report(t, tmp_path / "d.html").read_text().count("<tr data-g") >= 1


def test_field_matching():
    assert match_field("Vorname | firstName") == "first_name"
    assert match_field("E-Mail-Adresse | email") == "email"
    assert match_field("Passwort | password") is None
    assert match_file("Lebenslauf hochladen") == "cv"
    assert match_file("Anschreiben (optional)") == "cover_letter"


def test_template_letter_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    txt = generate_letter(J("Werkstudent KI", "Infineon"), load_yaml("profile.yaml"))
    assert "Infineon" in txt and "Immatrikulation" in txt


def test_balance_and_grind():
    calm = rule_score(J("Werkstudent Data", desc="Gleitzeit, Homeoffice, Vergütung nach Tarif"), CFG)
    grind = rule_score(J("Werkstudent Data", desc="hohe Belastbarkeit und Bereitschaft zu Überstunden, auch am Wochenende"), CFG)
    plain = rule_score(J("Werkstudent Data"), CFG)
    assert calm.score > plain.score > grind.score
    assert any(r.startswith("grind") for r in grind.score_reasons)


def test_hourly_wage():
    from jobagent.scoring import hourly_wage
    assert hourly_wage("Vergütung: 20,50 € pro Stunde") == 20.5
    assert hourly_wage("15 EUR/h brutto") == 15
    assert hourly_wage("30 Mitarbeitende") is None
    rich = rule_score(J("Werkstudent Data", desc="Wir zahlen 22 € pro Stunde"), CFG)
    assert "pay 22 €/h" in rich.score_reasons


def test_growth_travel_and_long_hours():
    grow = rule_score(J("Werkstudent Data", desc="Mentoring, Weiterbildung und Übernahmemöglichkeit"), CFG)
    travel = rule_score(J("Werkstudent Consulting", desc="Reisebereitschaft, Workshops beim Kunden"), CFG)
    long = rule_score(J("Werkstudent Data", desc="hohe Belastbarkeit, Bereitschaft zu Überstunden"), CFG)
    plain = rule_score(J("Werkstudent Data"), CFG)
    assert grow.score > plain.score > long.score
    assert any(r.startswith("active") for r in travel.score_reasons)
    on_call = rule_score(J("Werkstudent Data", desc="Rufbereitschaft nach Absprache"), CFG)
    assert on_call.score == plain.score  # on-call alone is not penalised


def test_small_company_penalty():
    big = rule_score(J("Werkstudent Data", "Siemens AG"), CFG)
    small = rule_score(J("Werkstudent Data", "Tiny Startup GmbH"), CFG)
    assert big.score - small.score == CFG["scoring"]["big_company_bonus"] + CFG["scoring"]["small_company_penalty"]
