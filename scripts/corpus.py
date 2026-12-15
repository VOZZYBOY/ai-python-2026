"""Синтетические решения. Варианты меняются только в виде строк."""

import json
from pathlib import Path
from textwrap import indent

from labcheck.domain import assignments

BODIES = [
    "total = 0\nfor x in values:\n    total += x\nreturn total",
    "return sum(x for x in values if x % 2 == 0)",
    "result = []\nfor x in values:\n    if x > 0:\n        result.append(x)\nreturn result",
    "return [x * x for x in values]",
    "best = None\nfor x in values:\n    if best is None or best < x:\n        best = x\nreturn best",
    "return sum(values) / max(1, len(values))",
    "return sorted(set(words))",
    "result = {}\nfor x in words:\n    result[x] = result.get(x, 0) + 1\nreturn result",
    "return [x.lower() for x in words if x]",
    "return ' '.join(words)",
    "return max(words, key=len, default='')",
    "return tuple(reversed(words))",
    "return sum(1 for x in values if x < 0)",
    "result = 1\nfor x in values:\n    result *= x\nreturn result",
    "return [abs(x) for x in values]",
    "return '-'.join(x.upper() for x in words)",
    "return [x.strip() for x in words if x.strip()]",
    "return min(words, key=len, default='')",
    "return sum(x for x in values if x > 0)",
    "return sum(x for x in values if x < 0)",
    "result = []\nfor x in values:\n    if x % 3 == 0:\n        result.append(x)\nreturn result",
    "return sorted(x for x in words if len(x) > 3)",
    "return sorted(x for x in words if len(x) < 5)",
    "result = set()\nfor x in words:\n    result.add(x.lower())\nreturn len(result)",
]


def save(name, rows):
    Path(f"data/{name}.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf8"
    )


def build():
    subs = []
    origins = []
    pairs = []
    for split, start, width in [("train", 0, 6), ("dev", 12, 3), ("test", 18, 3)]:
        for col, key in enumerate(["numbers", "words"]):
            header = "\n".join(assignments()[key].template) + "\n"
            group = range(start + width * col, start + width * (col + 1))
            for i in group:
                body = BODIES[i]
                renamed = (
                    body.replace("result", "out")
                    .replace("total", "acc")
                    .replace("best", "peak")
                )
                import re

                renamed = re.sub(r"\bx\b", "element", renamed)
                variants = {
                    "base": body,
                    "copy": body,
                    "format": "# комментарий\n"
                    + body.replace(", ", ",  ").replace(" = ", "  =  "),
                    "rename": renamed,
                }
                if renamed == body:
                    variants["rename"] = body.replace("values", "items").replace(
                        "words", "items"
                    )
                if i == group.start:
                    variants["empty"] = ""
                for kind, fragment in variants.items():
                    sid = f"f{i:02}-{kind}"
                    code = header + indent(fragment, "    ") + "\n"
                    if kind == "rename" and renamed == body:
                        code = code.replace("(values)", "(items)").replace(
                            "(words)", "(items)"
                        )
                    subs.append(
                        dict(
                            submission_id=sid,
                            student_id="u-" + sid,
                            assignment_id=key,
                            timestamp="2026-09-12T12:00:00Z",
                            code=code,
                            text="Учебный пример обработки списка.",
                            ai_declaration={"used": False, "description": ""},
                        )
                    )
                    origins.append(
                        dict(
                            submission_id=sid,
                            family_id=f"f{i:02}",
                            assignment_id=key,
                            split=split,
                            variant=kind,
                            source=f"f{i:02}-base"
                            if kind not in ("base", "empty")
                            else ("assignment" if kind == "empty" else "synthetic"),
                        )
                    )

                def pair(
                    a, j, b, relation=False, template=False, i=i, key=key, split=split
                ):
                    pairs.append(
                        dict(
                            left=f"f{i:02}-{a}",
                            right=f"f{j:02}-{b}",
                            assignment_id=key,
                            split=split,
                            derivation_relation=relation,
                            template_only=template,
                        )
                    )

                j = group.start + (i - group.start + 1) % width
                for kind in ("copy", "format", "rename"):
                    pair("base", i, kind, True)
                    pair("base", j, kind)
                pair("base", j, "base")
                pair("copy", i, "rename", True)
                if i == group.start:
                    pair("empty", j, "base", False, True)
                    pair("empty", i, "copy", False, True)
    save("corpus", subs)
    save("origins", origins)
    save("pairs", pairs)


if __name__ == "__main__":
    build()
