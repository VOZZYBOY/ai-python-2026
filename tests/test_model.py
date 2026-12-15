import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from labcheck.model import load_model


class ExperimentTests(unittest.TestCase):
    def test_repeatable(self):
        from scripts.experiment import train

        model, scores, records = train()
        expected = load_model()
        for k in ("schema", "version", "data_hash", "catalog_hash", "thresholds"):
            self.assertEqual(model[k], expected[k])
        for a, b in zip(
            model["weights"] + [model["bias"]],
            expected["weights"] + [expected["bias"]],
            strict=True,
        ):
            self.assertAlmostEqual(a, b, places=10)
        self.assertEqual(set(model["idf"]), set(expected["idf"]))
        for k, v in model["idf"].items():
            self.assertAlmostEqual(v, expected["idf"][k], places=10)
        self.assertEqual(scores, json.loads(Path("results/metrics.json").read_text()))
        self.assertEqual(len(records), 204)

    def test_bad_schema_and_artifact(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "model.json"
            for change, code in [
                ({"schema": "old"}, "incompatible_schema"),
                ({"version": "0"}, "stale_artifact"),
                ({"bias": -88}, "stale_artifact"),
            ]:
                path.write_text(json.dumps(load_model() | change))
                with self.assertRaisesRegex(ValueError, code):
                    load_model(path)
