"""Развернуть прилагаемый снимок MLflow с локальными URI без перезаписи запусков."""

import json
import shutil
from pathlib import Path


def restore():
    run_id = "a66e735bf5ca4e79bf88ac85d659c55c"
    if json.loads(Path("results/model.json").read_text())["run_id"] != run_id:
        raise ValueError("Для восстановления нужен исходный снимок релиза")
    root = Path("mlruns").resolve()
    root.mkdir(exist_ok=True)
    for name, value in json.loads(Path("results/mlflow.json").read_text()).items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(name)
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.write_text(value.replace("@ROOT@", root.as_uri()))
    artifacts = next(root.glob("*/" + run_id)) / "artifacts"
    artifacts.mkdir(exist_ok=True)
    for src in (
        "data/origins.jsonl",
        "data/pairs.jsonl",
        "data/corpus.jsonl",
        "data/assignments.json",
        "results/model.json",
        "results/predictions.jsonl",
        "results/metrics.json",
        "requirements.txt",
    ):
        dest = artifacts / Path(src).name
        if not dest.exists():
            shutil.copyfile(src, dest)


if __name__ == "__main__":
    restore()
