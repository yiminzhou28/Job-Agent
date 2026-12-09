**English** | [中文](README.zh-CN.md)

# Job-Agent

An AI agent that runs my student job search in Munich end to end: it finds Werkstudent, internship and HiWi openings across several sources, ranks them against my profile, writes tailored cover letters, pre-fills application forms, and keeps track of every application by reading recruiter replies from my inbox.

Built with Python, the Claude API (tool use), Playwright and SQLite.

## Why

Student job hunting in Germany means checking the same dozen portals every day, retyping the same data into different applicant-tracking systems (Workday, SuccessFactors, Personio, …) and losing track of who replied. This project automates the repetitive parts and keeps a human decision at the step that matters: submitting an application.

## Architecture

```
                         ┌──────────────────────────────┐
  "Find AI internships   │          Agent loop          │
   starting in March  ──▶│  Claude decides → calls a    │
   and prepare the best  │  tool → reads the result →   │
   three"                │  decides the next step       │
                         └──────────────┬───────────────┘
                                        │ tools
   ┌──────────────┬──────────────┬──────┴───────┬──────────────┬──────────────┐
   │ search_jobs  │ list / show  │ write_cover_ │ open_        │ sync_gmail   │
   │              │ set_status   │ letter       │ application  │ followups    │
   └──────┬───────┴──────┬───────┴──────┬───────┴──────┬───────┴──────┬───────┘
          ▼              ▼              ▼              ▼              ▼
     Job sources    SQLite tracker   Letter writer   Browser form    Gmail (IMAP)
     + scoring                       (DE/EN, PDF)    assistant       classifier
```

| Component | What it does |
|---|---|
| **Sources** | Bundesagentur für Arbeit job search (Germany's largest job database), Arbeitnow, and the public job-board feeds of Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Personio and Workday. Plain career pages (e.g. university chairs posting HiWi jobs) can be watched for new links. Results are de-duplicated across sources. |
| **Scoring** | A transparent rule-based score (role type, field keywords, large-employer bonus, specialist × language roles), optionally refined by Claude with a one-line rationale and an honest list of skill gaps. |
| **Cover letters** | Claude writes a German or English letter per posting, using only facts from the profile file — no invented experience. Falls back to a template without an API key. |
| **Application assistant** | Playwright opens the real application page with a persistent browser profile, fills personal data, answers recurring questions from an answer bank, uploads CV and letter, handles multi-page forms, then stops for review. |
| **Email applications** | When a posting asks for applications by email, a ready-to-send draft (.eml) with letter and attachments is created instead. |
| **Inbox sync** | Reads recruiter emails and classifies them (confirmation, request for documents, interview invitation, rejection, offer) to update each application's status automatically. |
| **Tracking** | SQLite history of every job and status change, an HTML dashboard with an application funnel, CSV export, follow-up reminders with draft emails, and interview preparation packs. |

## Design principles

- **Human in the loop.** The agent never clicks the final submit button and never sends an email on its own. Opening an application form always asks for confirmation.
- **Respectful data access.** Only public job-board endpoints are used, rate-limited per host. If a site refuses access, that source is skipped — no proxies, fingerprint spoofing or CAPTCHA solving.
- **Honest applications.** Letters and form answers come only from the user's profile; known gaps are stated rather than hidden.
- **Private by default.** Personal data, CVs, the database and credentials stay local and are git-ignored.

## Usage

```bash
python -m jobagent go                 # one run: search → filter → choose → letters → applications one by one
python -m jobagent agent "<goal>"     # agent mode: Claude plans the steps itself
python -m jobagent daily              # search + inbox sync + follow-ups + dashboard (for cron)
```

Individual commands:

```bash
python -m jobagent search [--days 14] [--llm]   # discover, score and store jobs
python -m jobagent list --status shortlisted
python -m jobagent show <id>
python -m jobagent letter <id> [--lang de|en]
python -m jobagent apply <id>                   # pre-fill the form; you submit
python -m jobagent mail --days 7                # sync recruiter emails
python -m jobagent followup --draft             # no reply after 14 days + follow-up draft
python -m jobagent prep <id>                    # interview preparation pack
python -m jobagent detect <careers-url>         # which ATS a company uses
python -m jobagent report                       # rebuild dashboard and CSV
```

## Setup

```bash
git clone https://github.com/yiminzhou28/Job-Agent.git && cd Job-Agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

cp config/profile.example.yaml config/profile.yaml   # your facts (git-ignored)
cp config/answers.example.yaml config/answers.yaml   # recurring form answers (git-ignored)
# put your CV PDFs into materials/

export ANTHROPIC_API_KEY=...                         # agent mode, LLM scoring, tailored letters
export GMAIL_USER=... GMAIL_APP_PASSWORD=...         # inbox sync (Gmail app password, read-only use)
```

Search terms, radius, preferred employers and scoring weights live in `config/search.yaml`.

## Tests

```bash
pytest -q
```

The suite runs offline: source parsers are tested against fixture payloads, and the agent loop is driven by a scripted stand-in for the Claude API.

## Project structure

```
jobagent/
  agent.py        Claude tool-use loop and tool definitions
  batch.py        one-stop "go" run, email-application drafts
  pipeline.py     discover → de-duplicate → score → store
  sources/        Arbeitsagentur, Arbeitnow, ATS feeds, page watcher
  scoring.py      rule-based + LLM scoring
  letters.py      cover letters (Markdown + PDF)
  apply.py        Playwright form assistant
  mail_sync.py    recruiter-email classifier
  followup.py     follow-up reminders
  prep.py         interview preparation
  db.py           SQLite tracker
  report.py       HTML dashboard
config/           search settings, profile and answer templates
tests/
```

## License

MIT
