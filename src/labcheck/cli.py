import argparse
import json
from pathlib import Path
from .domain import ingest, assignments, Memory


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["import"])
    parser.add_argument("file", type=Path)
    parser.add_argument("--catalog", default="data/assignments.json")
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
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
