"""Переносимый артефакт без pickle. Применение фиксированных IDF и весов логистической регрессии."""

import json
import math
from collections import Counter
from pathlib import Path

from .domain import digest
from .similarity import Features

SCHEMA = "pair-v1"


def vector(f: Features, idf: dict) -> dict:
    tf = {k: v * idf[k] for k, v in Counter(f.tokens).items() if k in idf}
    norm = math.sqrt(sum(x * x for x in tf.values()))
    return {k: x / norm for k, x in tf.items()}


def cosine(a: dict, b: dict) -> float | None:
    if not a or not b:
        return None
    return min(1.0, sum(x * b.get(k, 0.0) for k, x in a.items()))


def row(a: Features, b: Features, j: float, c: float) -> list[float]:
    lengths = sorted([len(a.tokens), len(b.tokens)])
    return [j, c, lengths[0] / max(1, lengths[1])]


def predict(model: dict, x: list[float]) -> float:
    z = model["bias"] + sum(w * v for w, v in zip(model["weights"], x, strict=True))
    return 1 / (1 + math.exp(-z))


def load_model(path: str | Path = "results/model.json") -> dict:
    model = json.loads(Path(path).read_text())
    if not isinstance(model, dict) or model.get("schema") != SCHEMA:
        raise ValueError("incompatible_schema")
    if model.get("version") != "ml-1.0" or model.get("checksum") != digest(
        {k: v for k, v in model.items() if k != "checksum"}
    ):
        raise ValueError("stale_artifact")
    return model
