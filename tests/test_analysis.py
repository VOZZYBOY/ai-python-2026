import unittest
from dataclasses import replace
from pathlib import Path

from labcheck.analysis import (
    AnalysisReport,
    Context,
    InMemory,
    JsonLines,
    Requirements,
    analyze,
    config,
    registry,
)
from labcheck.domain import assignments


class Contract(unittest.TestCase):
    def setUp(self):
        self.source = JsonLines(Path("data/submissions.jsonl"))
        self.s = next(iter(self.source))
        self.c = Context(assignments()["numbers"], config())

    def test_sources(self):
        expected = list(self.source)
        for source in (self.source, InMemory(expected)):
            self.assertEqual(list(source), expected)
            self.assertEqual(len(list(source)), 3)

    def test_reports(self):
        before = self.s.fingerprint
        for name in ("length", "template"):
            r = analyze(name, self.s, self.c, registry())
            self.assertIsInstance(r, AnalysisReport)
            self.assertEqual((r.analyzer_id, r.submission_id), (name, "s01"))
            self.assertTrue(r.analyzer_version)
            self.assertEqual(self.s.fingerprint, before)
        self.assertEqual([x["start"] for x in r.similarity[0]["evidence"]], [1, 2])
        f = analyze("length", self.s, self.c, registry()).rubric_feedback[0]
        self.assertIsNone(f["score"])
        self.assertIn("текста 2, кода 7", f["explanation"])

    def test_extensions(self):
        factories = registry()
        factories["ai"] = lambda: Requirements(
            "ai",
            lambda s, c: {
                "declaration": not s.ai_declaration.used
                or bool(s.ai_declaration.description.strip())
            },
        )
        self.assertFalse(analyze("ai", self.s, self.c, factories).review_required)
        self.assertTrue(
            analyze("stub", replace(self.s, text=""), self.c, factories).review_required
        )
        self.assertNotEqual(
            self.c.config_hash, Context(self.c.assignment, {"mode": "LLM"}).config_hash
        )

    def test_resource_and_error(self):
        from io import StringIO
        from unittest.mock import patch

        f = StringIO("bad")
        with patch.object(Path, "open", return_value=f), self.assertRaises(ValueError):
            list(self.source)
        self.assertTrue(f.closed)

        def broken(s, c):
            raise RuntimeError("adapter")

        with self.assertRaises(RuntimeError):
            analyze("bad", self.s, self.c, {"bad": lambda: Requirements("bad", broken)})

    def test_new_template(self):
        assignment = replace(
            self.c.assignment, template=(*self.c.assignment.template, "    total = 0")
        )
        ctx = Context(assignment, self.c.config)
        r = analyze("template", self.s, ctx, registry())
        self.assertEqual([x["start"] for x in r.similarity[0]["evidence"]], [1, 2, 3])
        self.assertNotEqual(ctx.config_hash, self.c.config_hash)
