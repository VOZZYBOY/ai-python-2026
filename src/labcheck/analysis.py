import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

from .domain import Assignment, Submission, digest, parse


class Source(Protocol):
    def __iter__(self) -> Iterator[Submission]: ...


@dataclass
class JsonLines:
    path: Path

    def __iter__(self) -> Iterator[Submission]:
        with self.path.open(encoding="utf8") as f:
            for line in f:
                yield parse(line)


@dataclass
class InMemory:
    records: Iterable[Submission]

    def __iter__(self) -> Iterator[Submission]:
        yield from self.records


@dataclass(frozen=True)
class Context:
    assignment: Assignment
    config: dict
    references: tuple[Submission, ...] = ()

    @property
    def config_hash(self) -> str:
        return digest([asdict(self.assignment), self.config])


@dataclass(frozen=True)
class AnalysisReport:
    submission_id: str
    analyzer_id: str
    analyzer_version: str
    config_hash: str
    rubric_feedback: list[dict] = field(default_factory=list)
    similarity: list[dict] = field(default_factory=list)
    review_required: bool = False
    processing_error: str | None = None


class Analyzer(Protocol):
    def analyze(self, submission: Submission, context: Context) -> AnalysisReport: ...


def report(s: Submission, c: Context, name: str, **kwargs) -> AnalysisReport:
    return AnalysisReport(s.submission_id, name, "1.0", c.config_hash, **kwargs)


class LengthAnalyzer:
    def analyze(self, s: Submission, c: Context) -> AnalysisReport:
        counts = [
            sum(bool(line.strip()) for line in v.splitlines()) for v in (s.text, s.code)
        ]
        return report(
            s,
            c,
            "length",
            rubric_feedback=[
                dict(
                    criterion_id="length",
                    score=None,
                    explanation=f"Непустых строк текста {counts[0]}, кода {counts[1]}.",
                )
            ],
        )


def template_lines(s: Submission, a: Assignment) -> list[int]:
    return [i for i, line in enumerate(s.code.splitlines(), 1) if line in a.template]


class TemplateAnalyzer:
    def analyze(self, s: Submission, c: Context) -> AnalysisReport:
        matches = template_lines(s, c.assignment)
        return report(
            s,
            c,
            "template",
            similarity=[
                dict(
                    score=None,
                    template_only=True,
                    explanation="Разрешённый шаблон задания.",
                    evidence=[{"field": "code", "start": i, "end": i} for i in matches],
                )
            ]
            if matches
            else [],
        )


class Prepare(Protocol):
    def __call__(self, s: Submission, c: Context) -> dict[str, bool]: ...


class Feedback(Protocol):
    def __call__(self, features: dict[str, bool]) -> list[dict]: ...


def prepare(s: Submission, c: Context) -> dict[str, bool]:
    return {
        "explanation": bool(s.text.strip()),
        "solution": any(
            x.strip()
            and not x.lstrip().startswith("#")
            and x not in c.assignment.template
            for x in s.code.splitlines()
        ),
    }


def feedback(features: dict[str, bool]) -> list[dict]:
    labels = {
        "explanation": "Пояснение",
        "solution": "Код вне шаблона",
        "declaration": "Описание применения ИИ",
    }
    return [
        dict(
            criterion_id=k,
            score=None,
            status="satisfied" if ok else "insufficient_evidence",
            explanation=labels[k] + (" присутствует." if ok else " отсутствует."),
        )
        for k, ok in features.items()
    ]


@dataclass
class Requirements:
    name: str = "baseline"
    prepare_input: Prepare = prepare
    make_feedback: Feedback = feedback

    def analyze(self, s: Submission, c: Context) -> AnalysisReport:
        features = self.prepare_input(s, c)
        return report(
            s,
            c,
            self.name,
            rubric_feedback=self.make_feedback(features),
            review_required=not all(features.values()),
        )


def registry() -> dict[str, Callable[[], Analyzer]]:
    return {
        "length": LengthAnalyzer,
        "template": TemplateAnalyzer,
        "baseline": Requirements,
        "stub": lambda: Requirements("stub"),
    }


def analyze(
    name: str, s: Submission, c: Context, factories: dict[str, Callable[[], Analyzer]]
) -> AnalysisReport:
    return factories[name]().analyze(s, c)


def config(path: str = "data/config.json") -> dict:
    data = json.loads(Path(path).read_text(encoding="utf8"))
    if data["mode"] not in ("ML", "LLM"):
        raise ValueError("Укажите ML или LLM")
    return data
