import ast
from dataclasses import replace

from .analysis import AnalysisReport, Context, Requirements
from .domain import Submission
from .model import cosine, predict, row, vector
from .similarity import compare, eligible, features


class ModelAdapter:
    def __init__(self, model: dict):
        self.model = model

    def analyze(self, s: Submission, c: Context) -> AnalysisReport:
        base = Requirements("ml").analyze(s, c)
        a = features(s, c.assignment)
        if a.error:
            raise ValueError(a.error)
        if a.tokens:
            try:
                ast.parse(s.code)
            except (SyntaxError, ValueError, RecursionError) as exc:
                raise ValueError("invalid_code") from exc
        vec = vector(a, self.model["idf"])
        pairs = []
        for ref in c.references:
            b = features(ref, c.assignment)
            if not eligible(a, b):
                continue
            p = compare(a, b)
            j = p.pop("score")
            cosine_score = cosine(vec, vector(b, self.model["idf"]))
            score = (
                predict(self.model, row(a, b, j, cosine_score))
                if j is not None and cosine_score is not None
                else None
            )
            p.update(
                score=score,
                token=j,
                tfidf=cosine_score,
                threshold=self.model["thresholds"]["ml"],
                review_required=score is None
                or score >= self.model["thresholds"]["ml"],
            )
            if score is None:
                p["reason"] = p["reason"] or "insufficient_evidence"
            pairs.append(p)
        return replace(
            base,
            similarity=pairs,
            review_required=base.review_required
            or any(p["review_required"] for p in pairs),
        )
