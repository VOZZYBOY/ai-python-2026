"""Слова для TF-IDF и позиции триграмм для объяснения Jaccard."""

import io
import tokenize as tok
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .analysis import template_lines
from .domain import Assignment, Submission


@dataclass
class Features:
    sid: str
    student: str
    assignment: str
    tokens: list[str]
    grams: dict[tuple, tuple[int, int]]
    template: list[int]
    error: str | None = None


def features(s: Submission, a: Assignment) -> Features:
    template = template_lines(s, a)
    f = Features(s.submission_id, s.student_id, s.assignment_id, [], {}, template)
    ignored = {
        tok.COMMENT,
        tok.NL,
        tok.NEWLINE,
        tok.INDENT,
        tok.DEDENT,
        tok.ENDMARKER,
        tok.ENCODING,
    }
    positions = []
    try:
        for t in tok.generate_tokens(io.StringIO(s.code).readline):
            if t.type in ignored or t.start[0] in template:
                continue
            if t.type == tok.ERRORTOKEN:
                raise ValueError()
            f.tokens.append(t.string)
            positions.append((t.start[0], t.end[0]))
    except (tok.TokenError, IndentationError, ValueError):
        f.error = "invalid_code"
        f.tokens.clear()
    for i in range(len(f.tokens) - 2):
        f.grams.setdefault(
            tuple(f.tokens[i : i + 3]), (positions[i][0], positions[i + 2][1])
        )
    return f


def stream(
    source: Iterable[Submission], catalog: dict[str, Assignment]
) -> Iterator[Features]:
    for sub in source:
        yield features(sub, catalog[sub.assignment_id])


def eligible(a: Features, b: Features) -> bool:
    return a.assignment == b.assignment and a.student != b.student and a.sid != b.sid


def compare(a: Features, b: Features) -> dict:
    if not eligible(a, b):
        raise ValueError("Недопустимая пара")
    shared = a.grams.keys() & b.grams.keys()
    total = len(a.grams) + len(b.grams) - len(shared)
    score = len(shared) / total if total and not (a.error or b.error) else None
    evidence = [dict(left=a.grams[g], right=b.grams[g]) for g in sorted(shared)[:3]]
    return dict(
        left=a.sid,
        right=b.sid,
        score=score,
        evidence=evidence,
        template_lines=[a.template, b.template],
        reason=a.error
        or b.error
        or ("insufficient_evidence" if score is None else None),
    )


def top_k(query: Features, index: Iterable[Features], k: int = 3) -> list[dict]:
    rows = [compare(query, b) for b in index if eligible(query, b)]
    return sorted(
        (r for r in rows if r["score"] is not None), key=lambda r: -r["score"]
    )[:k]
