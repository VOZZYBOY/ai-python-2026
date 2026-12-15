"""Неизменяемые входные данные. Никакого выполнения присланного кода."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


class Problem(ValueError):
    def __init__(self, code: str, field: str, message: str):
        self.details = dict(code=code, field=field, message=message)
        super().__init__(message)


@dataclass(frozen=True)
class Declaration:
    used: bool
    description: str


@dataclass(frozen=True)
class Submission:
    submission_id: str
    student_id: str
    assignment_id: str
    timestamp: str
    text: str
    code: str
    ai_declaration: Declaration

    @property
    def fingerprint(self) -> str:
        return digest(asdict(self))


@dataclass(frozen=True)
class Assignment:
    assignment_id: str
    description: str
    template: tuple[str, ...]


def assignments(path: str | Path = "data/assignments.json") -> dict[str, Assignment]:
    return {
        r["assignment_id"]: Assignment(
            r["assignment_id"], r["description"], tuple(r["template"])
        )
        for r in json.loads(Path(path).read_text(encoding="utf8"))
    }


def check_keys(obj: object, model: type, prefix: str = "") -> None:
    if not isinstance(obj, dict):
        raise Problem("schema", prefix or "$", "Ожидается объект")
    fields = set(model.__annotations__)
    for name in sorted(fields ^ set(obj)):
        raise Problem(
            "schema",
            prefix + name,
            "Неизвестное поле" if name in obj else "Отсутствует поле",
        )


def parse(raw: str | dict) -> Submission:
    try:
        obj = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError as exc:
        raise Problem("format", "$", f"Ошибка JSON в столбце {exc.colno}") from exc
    check_keys(obj, Submission)
    for key, value in obj.items():
        if key == "ai_declaration":
            continue
        if not isinstance(value, str) or (
            key.endswith("_id")
            and (not value.strip() or "/" in value or value.strip() != value)
        ):
            raise Problem(
                "schema",
                key,
                "Требуется строка, идентификатор должен быть непустым и без / или внешних пробелов",
            )
    try:
        if datetime.fromisoformat(obj["timestamp"]).utcoffset() is None:
            raise ValueError
    except ValueError as exc:
        raise Problem(
            "schema", "timestamp", "Укажите дату и время ISO 8601 с часовым поясом"
        ) from exc
    ai = obj["ai_declaration"]
    check_keys(ai, Declaration, "ai_declaration.")
    if type(ai["used"]) is not bool:
        raise Problem("schema", "ai_declaration.used", "Ожидается true или false")
    if not isinstance(ai["description"], str) or (
        ai["used"] and not ai["description"].strip()
    ):
        raise Problem(
            "schema",
            "ai_declaration.description",
            "При использовании ИИ опишите его вклад",
        )
    return Submission(**(obj | {"ai_declaration": Declaration(**ai)}))


class Repository(Protocol):
    def put(self, sub: Submission) -> tuple[Submission, bool]: ...


def conflict() -> Problem:
    return Problem("conflict", "submission_id", "Идентификатор занят другой версией")


class Memory:
    def __init__(self):
        self.items: dict[str, Submission] = {}

    def put(self, sub: Submission) -> tuple[Submission, bool]:
        old = self.items.get(sub.submission_id)
        if old and old.fingerprint != sub.fingerprint:
            raise conflict()
        self.items[sub.submission_id] = old or sub
        return old or sub, old is None


def ingest(
    lines: Iterable[str], repo: Repository, catalog: dict[str, Assignment]
) -> dict:
    result = {"accepted": 0, "duplicate": 0, "errors": [], "manifest": []}
    for n, line in enumerate(lines, 1):
        try:
            sub = parse(line)
            if sub.assignment_id not in catalog:
                raise Problem(
                    "schema", "assignment_id", "Задание отсутствует в каталоге"
                )
            sub, new = repo.put(sub)
            result["accepted" if new else "duplicate"] += 1
            if new:
                result["manifest"].append(
                    dict(
                        submission_id=sub.submission_id,
                        assignment_id=sub.assignment_id,
                        student_id=sub.student_id,
                        sha256=sub.fingerprint,
                        processing_version="1.0",
                    )
                )
        except Problem as exc:
            result["errors"].append(dict(line=n, **exc.details))
    return result
