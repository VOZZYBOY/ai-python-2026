import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .analysis import Context, JsonLines, analyze, config, registry
from .domain import Memory, assignments, ingest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["import", "inspect"])
    parser.add_argument("file", type=Path)
    parser.add_argument("--catalog", default="data/assignments.json")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--config", default="data/config.json")
    parser.add_argument("--analyzer", choices=list(registry()))
    args = parser.parse_args()
    if args.action == "inspect":
        cfg = config(args.config)
        catalog = assignments(args.catalog)
        name = args.analyzer or {"ML": "baseline", "LLM": "stub"}[cfg["mode"]]
        for sub in JsonLines(args.file):
            result = analyze(
                name, sub, Context(catalog[sub.assignment_id], cfg), registry()
            )
            print(json.dumps(asdict(result), ensure_ascii=False))
        return
    with args.file.open(encoding="utf8") as lines:
        result = ingest(lines, Memory(), assignments(args.catalog))
    manifest = result.pop("manifest")
    if args.manifest:
        args.manifest.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
