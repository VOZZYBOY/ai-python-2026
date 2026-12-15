import json
import os
from pathlib import Path

import mlflow
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from labcheck.analysis import JsonLines
from labcheck.domain import assignments, digest
from labcheck.model import SCHEMA, cosine, predict, row, vector
from labcheck.similarity import compare, stream

SEED = 42


def lines(name):
    return list(map(json.loads, Path("data", name + ".jsonl").read_text().splitlines()))


def metrics(rows, method, t):
    counts = dict(tp=0, tn=0, fp=0, fn=0, unknown=0)
    for p in rows:
        if p[method] is None:
            counts["unknown"] += 1
            continue
        yes = p[method] >= t
        counts[
            ("t" if yes == p["derivation_relation"] else "f") + ("p" if yes else "n")
        ] += 1
    hit = counts["tp"]
    pr = hit / max(1, hit + counts["fp"])
    re = hit / max(1, hit + counts["fn"])
    return counts | dict(
        precision=pr,
        recall=re,
        f1=2 * pr * re / (pr + re) if pr + re else 0,
        unknown_rate=counts["unknown"] / len(rows),
    )


def save(name, obj):
    Path("results", name + ".json").write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    )


def train():
    fs = {f.sid: f for f in stream(JsonLines(Path("data/corpus.jsonl")), assignments())}
    origins = lines("origins")
    train_ids = [r["submission_id"] for r in origins if r["split"] == "train"]
    tf = TfidfVectorizer(analyzer=str.split, lowercase=False)
    tf.fit([" ".join(fs[k].tokens) for k in train_ids])
    idf = dict(zip(tf.get_feature_names_out().tolist(), tf.idf_.tolist(), strict=True))
    vec = {k: vector(f, idf) for k, f in fs.items()}
    records = []
    for p in lines("pairs"):
        a, b = fs[p["left"]], fs[p["right"]]
        r = compare(a, b)
        j = r.pop("score")
        c = cosine(vec[a.sid], vec[b.sid])
        x = row(a, b, j, c) if j is not None and c is not None else None
        records.append(p | r | dict(token=j, tfidf=c, x=x))
    train = [r for r in records if r["split"] == "train" and r["x"]]
    lr = LogisticRegression(random_state=SEED, solver="liblinear", C=2)
    lr.fit([r["x"] for r in train], [r["derivation_relation"] for r in train])
    model = dict(
        schema=SCHEMA,
        version="ml-1.0",
        idf=idf,
        bias=float(lr.intercept_[0]),
        weights=lr.coef_[0].tolist(),
        data_hash=digest([origins, lines("pairs"), lines("corpus")]),
        catalog_hash=digest(json.loads(Path("data/assignments.json").read_text())),
    )
    for r in records:
        r["ml"] = predict(model, r["x"]) if r["x"] else None
    dev = [r for r in records if r["split"] == "dev"]
    test = [r for r in records if r["split"] == "test"]
    scores = {}
    for method in ("token", "tfidf", "ml"):
        t = max(
            (i / 100 for i in range(1, 101)),
            key=lambda v: (metrics(dev, method, v)["f1"], v),
        )
        scores[method] = dict(
            threshold=t, dev=metrics(dev, method, t), test=metrics(test, method, t)
        )
    model["thresholds"] = {k: v["threshold"] for k, v in scores.items()}
    for r in records:
        r["review_required"] = r["ml"] is None or r["ml"] >= model["thresholds"]["ml"]
    return model, scores, records


def main():
    mlflow.set_tracking_uri(
        os.getenv("MLFLOW_TRACKING_URI", Path("mlruns").resolve().as_uri())
    )
    mlflow.set_experiment("LabCheck")
    with mlflow.start_run(run_name="pair-v1") as run:
        model, scores, records = train()
        model["run_id"] = run.info.run_id
        model["checksum"] = digest(model)
        save("model", model)
        save("metrics", scores)
        Path("results/predictions.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in records)
        )
        mlflow.log_params(
            dict(
                seed=SEED,
                schema=SCHEMA,
                solver="liblinear",
                C=2,
                fit="train",
                threshold_selection="dev",
                data_hash=model["data_hash"],
                **model["thresholds"],
            )
        )
        for method, val in scores.items():
            mlflow.log_metrics({f"{method}_{k}": v for k, v in val["test"].items()})
        for path in (
            "data/origins.jsonl",
            "data/pairs.jsonl",
            "data/corpus.jsonl",
            "data/assignments.json",
            "results/model.json",
            "results/predictions.jsonl",
            "results/metrics.json",
            "requirements.txt",
        ):
            mlflow.log_artifact(path)
        print(run.info.run_id, scores)


if __name__ == "__main__":
    main()
