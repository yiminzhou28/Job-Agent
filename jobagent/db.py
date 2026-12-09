"""SQLite tracker: every job seen, its score and application status."""
from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .models import Job

STATUSES = ["new", "shortlisted", "letter_ready", "filled", "applied",
            "interview", "offer", "rejected", "skipped"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  uid TEXT PRIMARY KEY,
  source TEXT, ats TEXT, title TEXT, company TEXT, location TEXT,
  url TEXT, apply_url TEXT, description TEXT, posted TEXT, employment_type TEXT,
  score REAL, score_reasons TEXT, extra TEXT,
  status TEXT DEFAULT 'new',
  first_seen TEXT, last_seen TEXT, applied_at TEXT, notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uid TEXT, at TEXT, status TEXT, note TEXT
);
"""


class Tracker:
    def __init__(self, path: Path | str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def upsert(self, job: Job) -> bool:
        """Insert or refresh a job. Returns True if it is new."""
        now = datetime.now().isoformat(timespec="seconds")
        row = self.conn.execute("SELECT uid, description FROM jobs WHERE uid=?", (job.uid,)).fetchone()
        if row:
            self.conn.execute(
                "UPDATE jobs SET last_seen=?, score=?, score_reasons=?, "
                "description=CASE WHEN length(?)>length(description) THEN ? ELSE description END, "
                "apply_url=COALESCE(NULLIF(?, ''), apply_url) WHERE uid=?",
                (now, job.score, json.dumps(job.score_reasons, ensure_ascii=False),
                 job.description, job.description, job.apply_url, job.uid))
            self.conn.commit()
            return False
        self.conn.execute(
            "INSERT INTO jobs (uid, source, ats, title, company, location, url, apply_url, description, "
            "posted, employment_type, score, score_reasons, extra, first_seen, last_seen) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (job.uid, job.source, job.ats, job.title, job.company, job.location, job.url, job.apply_url,
             job.description, job.posted, job.employment_type, job.score,
             json.dumps(job.score_reasons, ensure_ascii=False),
             json.dumps(job.extra, ensure_ascii=False, default=str), now, now))
        self.conn.commit()
        return True

    def set_status(self, uid: str, status: str, note: str = "") -> None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        now = datetime.now().isoformat(timespec="seconds")
        extra = ", applied_at=?" if status == "applied" else ""
        params = [status] + ([now] if extra else []) + [uid]
        cur = self.conn.execute(f"UPDATE jobs SET status=?{extra} WHERE uid LIKE ? || '%'", params)
        if cur.rowcount == 0:
            raise KeyError(uid)
        self.conn.execute("INSERT INTO events (uid, at, status, note) VALUES (?,?,?,?)", (uid, now, status, note))
        self.conn.commit()

    def get(self, uid: str):
        return self.conn.execute("SELECT * FROM jobs WHERE uid LIKE ? || '%'", (uid,)).fetchone()

    def list(self, status: str | None = None, min_score: float | None = None, limit: int = 100):
        q, p = "SELECT * FROM jobs WHERE 1=1", []
        if status:
            q += " AND status=?"; p.append(status)
        if min_score is not None:
            q += " AND score>=?"; p.append(min_score)
        q += " ORDER BY score DESC, first_seen DESC LIMIT ?"; p.append(limit)
        return self.conn.execute(q, p).fetchall()

    def stats(self) -> dict:
        rows = self.conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status").fetchall()
        return {r["status"]: r["n"] for r in rows}

    def export_csv(self, path: Path | str) -> None:
        rows = self.conn.execute("SELECT * FROM jobs ORDER BY score DESC").fetchall()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            cols = ["uid", "score", "status", "title", "company", "location", "url", "apply_url",
                    "first_seen", "applied_at", "notes"]
            w.writerow(cols)
            for r in rows:
                w.writerow([r[c] for c in cols])
