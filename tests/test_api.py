import asyncio
import json
import secrets
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from labcheck.analysis import Context, Requirements
from labcheck.api import create_app
from labcheck.domain import Memory, Problem, assignments, parse
from labcheck.store import Store


def fixture():
    keys = [secrets.token_hex(12) for _ in range(4)]
    users = dict(
        zip(
            keys,
            [
                dict(role="student", id="student-01"),
                dict(role="student", id="student-02"),
                dict(role="teacher", id="t1", assignments=["numbers"]),
                dict(role="teacher", id="t2", assignments=["words"]),
            ],
            strict=True,
        )
    )
    return users, [{"Authorization": "Bearer " + k} for k in keys]


def wait(c, jid, headers):
    c.portal.call(asyncio.wait_for, c.app.state.pool.idle.wait(), 5)
    return c.get("/jobs/" + jid, headers=headers).json()


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db"
        self.users, (self.a, self.b, self.t, self.foreign) = fixture()
        self.s, self.other, _ = map(
            json.loads, Path("data/submissions.jsonl").read_text().splitlines()
        )
        self.body = {"idempotency_key": "one"}

    def app(self, **kwargs):
        return create_app(self.path, self.users, **kwargs)

    def test_permissions_restart(self):
        url = "/submissions/s01/analysis"
        reports = "/submissions/s01/reports"
        with TestClient(self.app()) as c:
            self.assertEqual(c.post("/submissions", json=self.s).status_code, 401)
            self.assertEqual(
                c.post("/submissions", json=self.s, headers=self.b).status_code, 404
            )
            for sub, h in [(self.s, self.a), (self.other, self.b)]:
                self.assertEqual(
                    c.post("/submissions", json=sub, headers=h).status_code, 201
                )
            r = c.post(url, json=self.body, headers=self.a)
            self.assertEqual(r.status_code, 202)
            jid = r.json()["job_id"]
            self.assertEqual(
                c.post(url, json=self.body, headers=self.a).json(), r.json()
            )
            self.assertEqual(
                c.post(
                    url, json=self.body | {"analyzer_id": "stub"}, headers=self.a
                ).status_code,
                409,
            )
            job = wait(c, jid, self.a)
            self.assertEqual(job["status"], "succeeded")
            self.assertTrue(job["run_id"])
            for h in (self.b, self.foreign):
                self.assertEqual(c.get(reports, headers=h).status_code, 404)
                self.assertEqual(
                    c.post("/jobs/" + jid + "/cancel", headers=h).status_code, 404
                )
            self.assertNotIn("s02", c.get(reports, headers=self.a).text)
        with TestClient(self.app()) as c:
            rows = c.get(reports, headers=self.t).json()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["similarity"][0]["right"], "s02")

    def test_cancel_and_overflow(self):
        class Hanging:
            async def analyze(self, s, c):
                started.set()
                await asyncio.Event().wait()

        started = asyncio.Event()
        with TestClient(
            self.app(
                adapters={"ml": Hanging},
                limits={"concurrency_limit": 1, "queue_limit": 1},
            )
        ) as c:
            c.post("/submissions", json=self.s, headers=self.a)

            def launch(k):
                return c.post(
                    "/submissions/s01/analysis",
                    json={"idempotency_key": k},
                    headers=self.a,
                )

            first = launch("a").json()["job_id"]
            c.portal.call(asyncio.wait_for, started.wait(), 2)
            second = launch("b").json()["job_id"]
            self.assertEqual(launch("c").status_code, 429)
            for jid in [second, first]:
                self.assertTrue(
                    c.post("/jobs/" + jid + "/cancel", headers=self.t).json()[
                        "requested"
                    ]
                )
            for jid in [first, second]:
                self.assertEqual(wait(c, jid, self.a)["status"], "cancelled")
            self.assertFalse(
                c.post("/submissions", json=self.s, headers=self.a).json()["accepted"]
            )

    def test_rollback_and_contract(self):
        store = Store(self.path)
        self.addCleanup(store.db.close)
        s = parse(self.s)
        for repo in (store, Memory()):
            self.assertTrue(repo.put(s)[1])
            self.assertFalse(repo.put(s)[1])
            with self.assertRaises(Problem):
                repo.put(parse(self.s | {"code": "pass"}))
        jid = store.enqueue(s, "baseline", "cfg", "k", {})["job_id"]
        store.start(jid)
        store.db.execute(
            "CREATE TRIGGER fail BEFORE UPDATE ON jobs BEGIN SELECT RAISE(ABORT,'stop'); END"
        )
        report = Requirements().analyze(s, Context(assignments()["numbers"], {}))
        with self.assertRaises(sqlite3.IntegrityError):
            store.finish(jid, "succeeded", report=report)
        self.assertEqual(store.job(jid)["status"], "running")
        self.assertEqual(store.reports("s01"), [])
        store.db.execute("DROP TRIGGER fail")
        for _ in range(2):
            store.finish(jid, "succeeded", report=report)
        self.assertEqual(len(store.reports("s01")), 1)
