import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from labcheck.api import create_app
from tests.test_api import fixture, wait


class ReviewTests(unittest.TestCase):
    def test_decisions(self):
        users, (a, b, t, other) = fixture()
        with TemporaryDirectory() as d:
            db = Path(d) / "db"
            with TestClient(create_app(db, users)) as c:
                c.post(
                    "/submissions",
                    headers=a,
                    json=json.loads(Path("data/submission.json").read_text()),
                )
                jid = c.post(
                    "/submissions/s01/analysis",
                    headers=a,
                    json={"idempotency_key": "one"},
                ).json()["job_id"]
                wait(c, jid, a)
                rid = c.get("/submissions/s01/reports", headers=t).json()[0][
                    "report_id"
                ]
                url = f"/reports/{rid}/decisions"
                self.assertEqual(c.get(url, headers=t).json(), [])
                body = dict(outcome="policy_violation", rationale="  ")
                self.assertEqual(c.post(url, json=body, headers=t).status_code, 422)
                body.update(
                    rationale="Внутренняя заметка",
                    feedback="Объясните ход решения",
                    outcome="needs_clarification",
                )
                for h, status in [(a, 403), (b, 404), (other, 404)]:
                    self.assertEqual(
                        c.post(url, json=body, headers=h).status_code, status
                    )
                for choice in [
                    body,
                    dict(outcome="no_issue", feedback="Пояснение принято"),
                ]:
                    self.assertEqual(
                        c.post(url, json=choice, headers=t).status_code, 201
                    )
            with TestClient(create_app(db, users)) as c:
                self.assertEqual(len(c.get(url, headers=t).json()), 2)
                rows = c.get(url, headers=a).json()
                self.assertNotIn("rationale", rows[0])
                self.assertNotIn("teacher_id", rows[0])
                self.assertEqual(rows[-1]["feedback"], "Пояснение принято")
