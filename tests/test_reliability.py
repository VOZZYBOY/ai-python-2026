import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from labcheck.analysis import Requirements
from labcheck.api import create_app
from labcheck.reliability import Policy
from scripts.diagnostics import summary
from tests.test_api import fixture, wait


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "db"
        self.users, (self.h, self.b, self.t, _) = fixture()
        self.s, self.other, _ = map(
            json.loads, Path("data/submissions.jsonl").read_text().splitlines()
        )
        self.policy = Policy(backoff=0, jitter=0)

    def app(self, **kwargs):
        return create_app(self.path, self.users, policy=self.policy, **kwargs)

    def launch(self, c, k="key", s=None, analyzer="ml"):
        s = s or self.s
        c.post("/submissions", json=s, headers=self.h)
        return c.post(
            "/submissions/" + s["submission_id"] + "/analysis",
            json={"idempotency_key": k, "analyzer_id": analyzer},
            headers=self.h,
        ).json()["job_id"]

    def test_crash_windows(self):
        for point, count in [("before_commit", 2), ("after_commit", 1)]:
            with self.subTest(point=point):
                self.path = self.path.parent / point

                def crash(stage, point=point):
                    if stage == point:
                        raise RuntimeError("simulated crash")

                with TestClient(self.app(crash_hook=crash)) as c:
                    jid = self.launch(c)
                    self.assertEqual(
                        wait(c, jid, self.h)["status"],
                        "running" if count == 2 else "succeeded",
                    )
                    self.assertEqual(len(c.app.state.pool.failures), 1)
                with TestClient(self.app()) as c:
                    job = wait(c, jid, self.h)
                    self.assertEqual(job["status"], "succeeded")
                    self.assertEqual(job["attempt_no"], count)
                    self.assertEqual(self.launch(c), jid)
                    self.assertEqual(
                        len(c.get("/submissions/s01/reports", headers=self.h).json()), 1
                    )
                self.assertEqual(summary(self.path)["retries"], count - 1)

    def test_unavailable_and_log(self):
        with (
            self.assertLogs("labcheck.events", level="INFO") as logs,
            TestClient(self.app(model_path=self.path.parent / "missing")) as c,
        ):
            job = wait(c, self.launch(c), self.h)
            self.assertEqual((job["attempt_no"], job["error_code"]), (3, "unavailable"))
            r = c.get("/submissions/s01/reports", headers=self.h).json()[0]
            self.assertEqual(
                (r["analyzer_id"], r["review_required"], r["processing_error"]),
                ("baseline", True, "unavailable"),
            )
        for record in logs.records:
            self.assertEqual(
                set(json.loads(record.getMessage())),
                set(
                    "correlation_id job_id attempt_no status duration_ms error_code analyzer_version".split()
                ),
            )
            self.assertNotIn("solve", record.getMessage())
            self.assertNotIn(self.h["Authorization"][7:], record.getMessage())
        self.assertEqual(summary(self.path)["retries"], 2)

    def test_permanent(self):
        with TestClient(self.app()) as c:
            for n, (code, err) in enumerate(
                [("print(", "invalid_code"), ("x" * 20001, "input_too_long")]
            ):
                s = self.s | dict(submission_id="work" + str(n), code=code)
                job = wait(c, self.launch(c, str(n), s), self.h)
                self.assertEqual((job["attempt_no"], job["error_code"]), (1, err))

    def test_invalid_model_output(self):
        class Invalid:
            def analyze(self, s, c):
                if not c.references:
                    return '{"missing":'
                return replace(
                    Requirements("ml").analyze(s, c),
                    similarity=[
                        dict(
                            left=s.submission_id,
                            right="s02",
                            score=0.8,
                            evidence=[dict(left=(1, 999), right=(1, 2))],
                        )
                    ],
                )

        with TestClient(self.app(adapters={"ml": Invalid})) as c:
            self.assertEqual(
                wait(c, self.launch(c), self.h)["error_code"], "invalid_response"
            )
            c.post("/submissions", json=self.other, headers=self.b)
            job = wait(c, self.launch(c, "two"), self.h)
            self.assertEqual(
                (job["attempt_no"], job["error_code"]), (1, "invalid_evidence")
            )

    def test_timeout(self):
        class Slow:
            async def analyze(self, s, c):
                await asyncio.Event().wait()

        with TestClient(
            self.app(adapters={"ml": Slow}, limits={"timeout": 0.015})
        ) as c:
            job = wait(c, self.launch(c), self.h)
            self.assertEqual(
                (job["status"], job["attempt_no"], job["error_code"]),
                ("timed_out", 3, "timeout"),
            )

    def test_transient_then_success(self):
        self.assertAlmostEqual(Policy(random_value=lambda: 0.5).delay(2), 0.11)

        class Flaky:
            calls = 0

            def analyze(self, s, c):
                Flaky.calls += 1
                if Flaky.calls == 1:
                    raise ConnectionError
                return Requirements("ml").analyze(s, c)

        with TestClient(self.app(adapters={"ml": Flaky})) as c:
            job = wait(c, self.launch(c), self.h)
            self.assertEqual((job["status"], job["attempt_no"]), ("succeeded", 2))

    def test_failed_new_key(self):
        class Broken:
            def analyze(self, s, c):
                raise RuntimeError("internal")

        with TestClient(self.app(adapters={"ml": Broken})) as c:
            jid = self.launch(c)
            self.assertEqual(wait(c, jid, self.h)["status"], "failed")
            self.assertEqual(self.launch(c), jid)
            jid2 = self.launch(c, "new", analyzer="stub")
            self.assertNotEqual(jid, jid2)
            self.assertEqual(wait(c, jid2, self.h)["status"], "succeeded")
