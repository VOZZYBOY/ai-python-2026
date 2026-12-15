"""Решение человека хранится независимо от машинного результата."""

from dataclasses import asdict, dataclass
from typing import Literal
from uuid import uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .runner import now

Outcome = Literal["no_issue", "needs_clarification", "policy_violation"]


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    outcome: Outcome
    rationale: str = Field(default="", max_length=2000)
    feedback: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def required_reason(self):
        if self.outcome == "policy_violation" and not self.rationale:
            raise ValueError("Укажите обоснование решения")
        return self


@dataclass(frozen=True)
class TeacherDecision:
    decision_id: str
    report_id: str
    teacher_id: str
    outcome: Outcome
    rationale: str
    created_at: str
    feedback: str


def register_review(app, principal, visible):
    def authorize(rid, user):
        db = app.state.db
        row = db.one("SELECT job_id FROM reports WHERE report_id=?", rid)
        if not row:
            raise HTTPException(404, "not_found")
        visible(row["job_id"], user)
        return db

    @app.post("/reports/{rid}/decisions", status_code=201)
    async def decide(rid: str, body: DecisionInput, user=Depends(principal)):
        db = authorize(rid, user)
        if user["role"] != "teacher":
            raise HTTPException(403, "teacher_required")
        decision = TeacherDecision(
            uuid4().hex,
            rid,
            user["id"],
            body.outcome,
            body.rationale,
            now(),
            body.feedback,
        )
        with db.db:
            db.db.execute(
                "INSERT INTO decisions VALUES(?,?,?,?,?,?,?)",
                tuple(asdict(decision).values()),
            )
        return decision

    @app.get("/reports/{rid}/decisions")
    async def history(rid: str, user=Depends(principal)):
        db = authorize(rid, user)
        rows = [
            dict(r)
            for r in db.db.execute(
                "SELECT * FROM decisions WHERE report_id=? ORDER BY rowid", (rid,)
            )
        ]
        if user["role"] == "teacher":
            return rows
        return [
            dict(
                outcome=r["outcome"], feedback=r["feedback"], created_at=r["created_at"]
            )
            for r in rows
        ]
