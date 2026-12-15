"""Повторная оценка через адаптер релиза с тем же списком пар и фиксированной моделью."""

import json
from pathlib import Path

from labcheck.analysis import Context, JsonLines, config
from labcheck.domain import assignments
from labcheck.inference import ModelAdapter
from labcheck.model import load_model
from labcheck.reliability import validate


def evaluate():
    subs = {s.submission_id: s for s in JsonLines(Path("data/corpus.jsonl"))}
    catalog = assignments()
    model = load_model()
    adapter = ModelAdapter(model)
    rows = [
        r
        for r in map(
            json.loads, Path("results/predictions.jsonl").read_text().splitlines()
        )
        if r["split"] == "test"
    ]
    counts = dict(tp=0, tn=0, fp=0, fn=0, unknown=0)
    changed = []
    for r in rows:
        s, ref = subs[r["left"]], subs[r["right"]]
        c = Context(catalog[s.assignment_id], config(), (ref,))
        report = validate(adapter.analyze(s, c), "ml", s, c)
        p = report.similarity[0]
        if (
            (p["score"] is None) != (r["ml"] is None)
            or abs((p["score"] or 0) - (r["ml"] or 0)) > 1e-10
            or p["review_required"] != r["review_required"]
        ):
            changed.append([s.submission_id, ref.submission_id])
        if p["score"] is None:
            counts["unknown"] += 1
        else:
            yes = p["review_required"]
            counts[
                ("t" if yes == r["derivation_relation"] else "f")
                + ("p" if yes else "n")
            ] += 1
    counts["f1"] = (
        2 * counts["tp"] / max(1, 2 * counts["tp"] + counts["fp"] + counts["fn"])
    )
    return dict(
        run_id=model["run_id"],
        pairs=len(rows),
        changed=changed,
        release=counts,
        lab2=json.loads(Path("results/metrics.json").read_text())["ml"]["test"],
    )


if __name__ == "__main__":
    result = evaluate()
    Path("results/regression.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
    if result["changed"]:
        raise SystemExit(1)
