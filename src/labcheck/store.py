import json
import sqlite3
from dataclasses import asdict
from uuid import uuid4

from .domain import Problem, Submission, conflict, parse
from .runner import AnalysisJob, now

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS decisions(
 decision_id TEXT PRIMARY KEY,report_id TEXT NOT NULL REFERENCES reports, teacher_id TEXT NOT NULL,
 outcome TEXT NOT NULL CHECK(outcome IN ('no_issue','needs_clarification','policy_violation')),
 rationale TEXT NOT NULL,created_at TEXT NOT NULL,feedback TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS submissions(
 id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, raw TEXT NOT NULL,
 owner TEXT NOT NULL, assignment TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
 job_id TEXT PRIMARY KEY, submission_id TEXT NOT NULL REFERENCES submissions(id),
 submission_hash TEXT NOT NULL, analyzer_id TEXT NOT NULL, config_hash TEXT NOT NULL,
 idempotency_key TEXT NOT NULL UNIQUE, created_at TEXT, updated_at TEXT, status TEXT, attempt_no INTEGER,
 error_code TEXT, refs TEXT, model_version TEXT, run_id TEXT);
CREATE TABLE IF NOT EXISTS reports(
 report_id TEXT PRIMARY KEY, job_id TEXT UNIQUE NOT NULL REFERENCES jobs, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(
 job_id TEXT REFERENCES jobs, attempt_no INTEGER, status TEXT, error_code TEXT,
 started_at TEXT, finished_at TEXT,duration_ms REAL, PRIMARY KEY(job_id,attempt_no));
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def one(self, query, *values):
        r = self.db.execute(query, values).fetchone()
        return dict(r) if r else None

    def put(self, s: Submission) -> tuple[Submission, bool]:
        old = self.one("SELECT * FROM submissions WHERE id=?", s.submission_id)
        if old:
            if old["fingerprint"] != s.fingerprint:
                raise conflict()
            return parse(old["raw"]), False
        with self.db:
            self.db.execute(
                "INSERT INTO submissions VALUES(?,?,?,?,?)",
                (
                    s.submission_id,
                    s.fingerprint,
                    json.dumps(asdict(s)),
                    s.student_id,
                    s.assignment_id,
                ),
            )
        return s, True

    def get(self, sid):
        row = self.one("SELECT raw FROM submissions WHERE id=?", sid)
        return parse(row["raw"]) if row else None

    def job(self, jid):
        return self.one("SELECT * FROM jobs WHERE job_id=?", jid)

    def existing(self, s, name, config_hash, key):
        r = self.one("SELECT * FROM jobs WHERE idempotency_key=?", key)
        if r and (r["submission_hash"], r["analyzer_id"], r["config_hash"]) != (
            s.fingerprint,
            name,
            config_hash,
        ):
            raise Problem("conflict", "idempotency_key", "Параметры анализа отличаются")
        return r

    def enqueue(self, s, name, config_hash, key, model):
        old = self.existing(s, name, config_hash, key)
        if old:
            return old
        refs = [
            r[0]
            for r in self.db.execute(
                "SELECT id FROM submissions WHERE assignment=? AND owner<>? ORDER BY id",
                (s.assignment_id, s.student_id),
            )
        ]
        t = now()
        job = AnalysisJob(
            uuid4().hex, s.submission_id, s.fingerprint, name, config_hash, key, t, t
        )
        with self.db:
            self.db.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,NULL,?,?,?)",
                (
                    *asdict(job).values(),
                    json.dumps(refs),
                    model.get("version"),
                    model.get("run_id"),
                ),
            )
        return self.job(job.job_id)

    def start(self, jid):
        t = now()
        with self.db:
            self.db.execute(
                "UPDATE jobs SET status='running',attempt_no=attempt_no+1,updated_at=?,error_code=NULL WHERE job_id=?",
                (t, jid),
            )
            job = self.job(jid)
            self.db.execute(
                "INSERT INTO attempts VALUES(?,?,'running',NULL,?,NULL,NULL)",
                (jid, job["attempt_no"], t),
            )
        return job

    def finish(self, jid, status, code=None, report=None):
        job = self.job(jid)
        if job["status"] not in ("running", "queued"):
            return
        if (status == "succeeded") != (report is not None):
            raise ValueError("report required")
        t = now()
        with self.db:
            if report:
                self.db.execute(
                    "INSERT INTO reports VALUES(?,?,?)",
                    (uuid4().hex, jid, json.dumps(asdict(report))),
                )
            self.db.execute(
                "UPDATE jobs SET status=?,error_code=?,updated_at=? WHERE job_id=?",
                (status, code, t, jid),
            )
            self.db.execute(
                """UPDATE attempts SET status=?,error_code=?,finished_at=?,
                duration_ms=round((julianday(?)-julianday(started_at))*86400000,2)
                WHERE job_id=? AND attempt_no=? AND status='running'""",
                (status, code, t, t, jid, job["attempt_no"]),
            )

    def pending(self):
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM jobs WHERE status IN ('queued','running') ORDER BY created_at"
            )
        ]

    def reports(self, sid):
        rows = self.db.execute(
            "SELECT report_id, job_id,body FROM reports JOIN jobs USING(job_id) WHERE submission_id=? ORDER BY created_at",
            (sid,),
        )
        return [
            json.loads(r["body"]) | dict(report_id=r["report_id"], job_id=r["job_id"])
            for r in rows
        ]
