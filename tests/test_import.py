import json
import unittest
from pathlib import Path

from labcheck.domain import Memory, Problem, assignments, ingest, parse


class ImportTests(unittest.TestCase):
    def test_mixed(self):
        repo = Memory()
        with open("data/mixed.jsonl") as file:
            r = ingest(file, repo, assignments())
        self.assertEqual((r["accepted"], r["duplicate"], len(r["manifest"])), (2, 1, 2))
        self.assertEqual(
            [(e["line"], e["code"]) for e in r["errors"]],
            [(3, "format"), (4, "conflict")],
        )
        self.assertEqual(
            repo.items["s01"], parse(Path("data/submission.json").read_text())
        )

    def test_invalid(self):
        with open("data/invalid_submissions.jsonl") as file:
            r = ingest(file, Memory(), assignments())
        self.assertEqual(
            [e["field"] for e in r["errors"]],
            [
                "$",
                "timestamp",
                "student_id",
                "unknown",
                "ai_declaration.used",
                "code",
                "ai_declaration.description",
            ],
        )
        with self.assertRaises(Problem):
            parse({})
        with self.assertRaises(Problem):
            parse("[]")

    def test_input_preserved(self):
        raw = json.loads(Path("data/submission.json").read_text())
        before = json.dumps(raw)
        sub = parse(raw)
        self.assertEqual(json.dumps(raw), before)
        repo = Memory()
        repo.put(sub)
        self.assertIs(repo.put(parse(raw))[0], sub)
