from datetime import datetime, timedelta

from jobagent.answers import answer_for
from jobagent.db import Tracker
from jobagent.followup import due_followups, draft
from jobagent.models import Job
from jobagent.report import build_report
from jobagent.sources.watch import parse_links

BANK = [{"patterns": ["gehalt", "salary"], "answer": "nach Vereinbarung"},
        {"patterns": ["arbeitserlaubnis"], "answer": ""}]


def test_answer_bank():
    assert answer_for("Gehaltsvorstellung (brutto/Jahr)", BANK) == "nach Vereinbarung"
    assert answer_for("Benötigen Sie eine Arbeitserlaubnis?", BANK) is None  # empty answer never filled
    assert answer_for("Lieblingsfarbe", BANK) is None


def test_watch_parse():
    html = """<ul><li><a href="/stellen/hiwi-ml.pdf">HiWi-Stelle Machine Learning (10h/Woche)</a></li>
              <li><a href="/team">Team</a></li>
              <li><a href="https://x.de/tutor">Tutor gesucht: Logik und diskrete Strukturen</a></li></ul>"""
    jobs = parse_links("https://www.lmu.de/lehrstuhl/", html, "LMU Lehrstuhl")
    assert [j.url for j in jobs] == ["https://www.lmu.de/stellen/hiwi-ml.pdf", "https://x.de/tutor"]


def test_followup(tmp_path):
    t = Tracker(tmp_path / "j.db")
    j = Job(source="t", title="Werkstudent KI", company="Infineon", location="München")
    t.upsert(j)
    t.set_status(j.uid, "applied")
    old = (datetime.now() - timedelta(days=20)).isoformat(timespec="seconds")
    t.conn.execute("UPDATE jobs SET applied_at=?", (old,))
    t.conn.execute("UPDATE events SET at=?", (old,))
    t.conn.commit()
    [item] = due_followups(t)
    assert item["days"] >= 20 and not item["ghosted"]
    assert "Nachfrage zu meiner Bewerbung als Werkstudent KI" in draft(item, "Yimin Zhou")
    assert "面试转化率" in build_report(t, tmp_path / "d.html").read_text()
