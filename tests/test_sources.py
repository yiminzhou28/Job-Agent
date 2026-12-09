"""Offline tests: parsers run on small fixture payloads shaped like the real APIs."""
from jobagent.sources.arbeitsagentur import parse_search
from jobagent.sources.ats import (parse_greenhouse, parse_lever, parse_ashby, parse_smartrecruiters,
                                  parse_personio, parse_workday, parse_recruitee, detect_board)
from jobagent.sources.arbeitnow import parse as parse_arbeitnow


def test_arbeitsagentur():
    data = {"maxErgebnisse": 1, "stellenangebote": [{
        "refnr": "10001-123-S", "titel": "Werkstudent (m/w/d) Data Science",
        "arbeitgeber": "Siemens AG", "arbeitsort": {"ort": "München", "region": "Bayern"},
        "aktuelleVeroeffentlichungsdatum": "2026-12-01", "externeUrl": "https://jobs.siemens.com/x"}]}
    [j] = parse_search(data)
    assert j.company == "Siemens AG" and j.location == "München, Bayern"
    assert j.url.endswith("10001-123-S") and j.apply_url == "https://jobs.siemens.com/x"


def test_greenhouse():
    [j] = parse_greenhouse("acme", {"jobs": [{"id": 1, "title": "ML Intern", "location": {"name": "Munich"},
                                              "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                                              "content": "&lt;p&gt;Python&lt;/p&gt;<p>PyTorch</p>"}]})
    assert j.title == "ML Intern" and "PyTorch" in j.description


def test_lever():
    [j] = parse_lever("helsing", [{"text": "Working Student AI", "categories": {"location": "Munich",
                                   "commitment": "Working Student"}, "hostedUrl": "https://jobs.lever.co/h/1",
                                   "applyUrl": "https://jobs.lever.co/h/1/apply", "descriptionPlain": "Python"}])
    assert j.apply_url.endswith("/apply") and j.employment_type == "Working Student"


def test_ashby():
    [j] = parse_ashby("x", {"jobs": [{"title": "Intern", "location": "Munich", "jobUrl": "u", "isRemote": False}]})
    assert j.ats == "ashby" and j.extra["remote"] is False


def test_smartrecruiters():
    [j] = parse_smartrecruiters("BoschGroup", {"totalFound": 1, "content": [{
        "id": "744", "name": "Praktikum KI", "company": {"name": "Bosch"},
        "location": {"city": "München", "country": "de"}, "typeOfEmployment": {"label": "Internship"}}]})
    assert j.company == "Bosch" and j.url.endswith("/BoschGroup/744")


def test_recruitee():
    [j] = parse_recruitee("acme", {"offers": [{"title": "Werkstudent", "location": "München",
                                               "careers_url": "c", "careers_apply_url": "c/apply"}]})
    assert j.apply_url == "c/apply"


def test_personio():
    xml = """<workzag-jobs><position><id>42</id><subcompany>Acme GmbH</subcompany><office>München</office>
    <name>Werkstudent Data</name><employmentType>working_student</employmentType>
    <jobDescriptions><jobDescription><name>Aufgaben</name><value>&lt;p&gt;SQL&lt;/p&gt;</value></jobDescription></jobDescriptions>
    </position></workzag-jobs>"""
    [j] = parse_personio("acme", xml)
    assert j.url == "https://acme.jobs.personio.de/job/42" and "SQL" in j.description


def test_workday():
    [j] = parse_workday("https://t.wd3.myworkdayjobs.com/en-US", "External", "T",
                        {"total": 1, "jobPostings": [{"title": "Intern", "externalPath": "/job/Munich/Intern_R1",
                                                      "locationsText": "Munich"}]})
    assert j.url == "https://t.wd3.myworkdayjobs.com/en-US/External/job/Munich/Intern_R1"


def test_arbeitnow():
    [j] = parse_arbeitnow({"data": [{"title": "Data Intern", "company_name": "X", "location": "Munich",
                                     "url": "u", "job_types": ["internship"], "remote": False}]})
    assert j.employment_type == "internship"


def test_detect():
    assert detect_board("https://jobs.lever.co/helsing/abc") == ("lever", "helsing")
    assert detect_board("https://job-boards.greenhouse.io/celonis") == ("greenhouse", "celonis")
    assert detect_board("https://acme.jobs.personio.de/") == ("personio", "acme")
    assert detect_board("https://siemens.wd3.myworkdayjobs.com/External")[0] == "workday"
    assert detect_board("https://jobs.bmwgroup.com/") is None


def test_arbeitsagentur_v6_shape():
    data = {"anzahlErgebnisse": 1, "ergebnisliste": [{
        "referenznummer": "10001-999-S", "titel": "Werkstudent KI", "arbeitgeber": "BMW AG",
        "arbeitsorte": [{"ort": "München"}]}]}
    [j] = parse_search(data)
    assert j.extra["refnr"] == "10001-999-S" and j.location.startswith("München") and j.company == "BMW AG"


def test_arbeitsagentur_v6_real_shape():
    data = {"maxErgebnisse": 1, "stellenangebote": [{
        "stellenangebotsTitel": "Werkstudent Data Engineering (m/w/d)",
        "arbeitsorte": [{"adresse": {"strasse": "Hansastraße", "plz": "80339", "ort": "München",
                                     "region": "BAYERN", "land": "DEUTSCHLAND"}, "breite": 48.1, "laenge": 11.5}],
        "veroeffentlichungszeitraum": {"von": "2026-11-02"},
        "hauptberuf": "Informatiker/in", "firma": "360 Consulting GmbH",
        "referenznummer": "10001-1003396765-S", "entfernung": 4}]}
    [j] = parse_search(data)
    assert j.title == "Werkstudent Data Engineering (m/w/d)"
    assert j.company == "360 Consulting GmbH" and j.location == "München, BAYERN"
    assert j.posted == "2026-11-02" and j.extra["entfernung"] == 4


def test_arbeitsagentur_v6_title_fallback():
    [j] = parse_search({"stellenangebote": [{"hauptberuf": "Informatiker/in", "firma": "X",
                                              "referenznummer": "1"}]})
    assert j.title == "Informatiker/in"
