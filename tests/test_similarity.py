import json
import unittest
from dataclasses import replace
from pathlib import Path

from labcheck.analysis import JsonLines
from labcheck.domain import assignments
from labcheck.similarity import compare, features, stream, top_k


class SimilarityTests(unittest.TestCase):
    def setUp(self):
        self.catalog = assignments()
        self.subs = list(JsonLines(Path("data/corpus.jsonl")))
        self.index = {f.sid: f for f in stream(self.subs, self.catalog)}

    def test_variants(self):
        f = self.index
        a = f["f00-base"]
        for key in ["copy", "format"]:
            self.assertEqual(compare(a, f["f00-" + key])["score"], 1)
        self.assertLess(compare(a, f["f00-rename"])["score"], 1)
        self.assertLess(compare(a, f["f01-base"])["score"], 1)
        self.assertEqual(a.template, [1, 2])

    def test_missing(self):
        f = self.index["f00-empty"]

        def other(code):
            return features(replace(self.subs[0], code=code), self.catalog["numbers"])

        self.assertIsNone(compare(f, other(""))["score"])
        self.assertEqual(compare(f, other("print("))["reason"], "invalid_code")
        self.assertEqual(compare(f, other("return 3+2"))["score"], 0)

    def test_filter(self):
        a = self.index["f00-base"]
        rows = top_k(
            a, [a, replace(a, sid="v2"), self.index["f06-base"], self.index["f01-base"]]
        )
        self.assertEqual([r["right"] for r in rows], ["f01-base"])

    def test_splits_and_evidence(self):
        origin = {
            r["submission_id"]: r
            for r in map(
                json.loads, Path("data/origins.jsonl").read_text().splitlines()
            )
        }
        lines = {s.submission_id: len(s.code.splitlines()) for s in self.subs}
        seen = {}
        for r in origin.values():
            self.assertEqual(r["split"], seen.setdefault(r["family_id"], r["split"]))
        pairs = list(map(json.loads, Path("data/pairs.jsonl").read_text().splitlines()))
        self.assertGreaterEqual(sum(p["template_only"] for p in pairs), 5)
        for p in pairs:
            res = compare(self.index[p["left"]], self.index[p["right"]])
            for side in ("left", "right"):
                self.assertEqual(origin[p[side]]["split"], p["split"])
                for e in res["evidence"]:
                    lo, hi = e[side]
                    self.assertTrue(1 <= lo <= hi <= lines[p[side]])
