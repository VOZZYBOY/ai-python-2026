"""Повторы ограничены одной операцией анализа. Решения преподавателей здесь не создаются."""

import asyncio
import json
import logging
import random
from collections.abc import Callable
from dataclasses import dataclass, replace

from .analysis import AnalysisReport, Requirements

log = logging.getLogger("labcheck.events")
if not log.handlers:
    log.addHandler(logging.StreamHandler())
    log.setLevel(logging.INFO)
    log.propagate = False


@dataclass(frozen=True)
class Policy:
    max_attempts: int = 3
    backoff: float = 0.05
    jitter: float = 0.02
    random_value: Callable[[], float] = random.random
    max_chars: int = 20000

    def delay(self, n: int) -> float:
        return self.backoff * 2 ** (n - 1) + self.jitter * self.random_value()


def validate(report, name, s, c):
    if not isinstance(report, AnalysisReport) or (
        report.submission_id,
        report.analyzer_id,
        report.config_hash,
    ) != (s.submission_id, name, c.config_hash):
        raise ValueError("invalid_response")
    if (
        type(report.review_required) is not bool
        or not isinstance(report.similarity, list)
        or not isinstance(report.rubric_feedback, list)
    ):
        raise ValueError("invalid_response")
    if report.rubric_feedback != Requirements().analyze(s, c).rubric_feedback:
        raise ValueError("invalid_response")
    refs = {ref.submission_id: ref for ref in c.references}
    try:
        if name == "ml" and len(report.similarity) != len(refs):
            raise ValueError("invalid_response")
        for item in report.similarity:
            right = refs[item["right"]]
            if item["left"] != s.submission_id:
                raise ValueError("invalid_evidence")
            score = item["score"]
            if score is not None and (
                type(score) not in (int, float) or not 0 <= score <= 1
            ):
                raise ValueError("invalid_response")
            for e in item["evidence"]:
                for side, sub in [("left", s), ("right", right)]:
                    start, end = e[side]
                    if not 1 <= start <= end <= len(sub.code.splitlines()):
                        raise ValueError("invalid_evidence")
    except (TypeError, KeyError, IndexError) as exc:
        raise ValueError("invalid_evidence") from exc
    return report


def finish(db, jid, status, code=None, report=None):
    db.finish(jid, status, code, report)
    job = db.job(jid)
    attempt = db.one(
        "SELECT duration_ms FROM attempts WHERE job_id=? AND attempt_no=?",
        jid,
        job["attempt_no"],
    )
    log.info(
        json.dumps(
            dict(
                correlation_id=jid,
                job_id=jid,
                attempt_no=job["attempt_no"],
                status=status,
                duration_ms=attempt["duration_ms"] if attempt else 0,
                error_code=code,
                analyzer_version=report.analyzer_version if report else "1.0",
            )
        )
    )


class Service:
    def __init__(self, db, pool, context, factories, policy, crash_hook=None):
        self.db, self.pool = db, pool
        self.context = context
        self.factories = factories
        self.policy = policy
        self.hook = crash_hook or (lambda stage: None)

    def schedule(self, jid):
        self.pool.submit(
            jid,
            lambda: self.execute(jid),
            lambda: finish(self.db, jid, "cancelled", "cancelled"),
        )

    def recover(self):
        for job in self.db.pending():
            jid = job["job_id"]
            s = self.db.get(job["submission_id"])
            if job["config_hash"] != self.context(s).config_hash:
                finish(self.db, jid, "failed", "configuration_changed")
            elif job["attempt_no"] >= self.policy.max_attempts:
                finish(self.db, jid, "failed", "interrupted")
            elif self.pool.full:
                finish(self.db, jid, "failed", "recovery_capacity")
            else:
                if job["status"] == "running":
                    finish(self.db, jid, "queued", "interrupted")
                self.schedule(jid)

    async def execute(self, jid):
        db = self.db
        while True:
            job = db.start(jid)
            s = db.get(job["submission_id"])
            c = self.context(s, tuple(db.get(i) for i in json.loads(job["refs"])))
            name = job["analyzer_id"]
            try:
                if len(s.code) + len(s.text) > self.policy.max_chars:
                    raise ValueError("input_too_long")
                adapter = self.factories[name]()
                report = await self.pool.invoke(adapter.analyze, s, c)
                validate(report, name, s, c)
            except asyncio.CancelledError:
                raise
            except TimeoutError:
                code = "timeout"
            except ConnectionError:
                code = "unavailable"
            except ValueError as error:
                code = (
                    str(error)
                    if str(error)
                    in {
                        "input_too_long",
                        "invalid_code",
                        "invalid_evidence",
                        "stale_artifact",
                        "incompatible_schema",
                    }
                    else "invalid_response"
                )
            except Exception:  # noqa: BLE001 — изолируем сбой внешнего адаптера
                code = "adapter_error"
            else:
                self.hook("before_commit")
                finish(db, jid, "succeeded", report=report)
                self.hook("after_commit")
                return
            if (
                code in {"timeout", "unavailable"}
                and job["attempt_no"] < self.policy.max_attempts
            ):
                finish(db, jid, "queued", code)
                await asyncio.sleep(self.policy.delay(job["attempt_no"]))
                continue
            if code == "timeout":
                finish(db, jid, "timed_out", code)
            elif code in {"invalid_code", "adapter_error"}:
                finish(db, jid, "failed", code)
            else:
                fallback = Requirements().analyze(
                    replace(s, code="", text="") if code == "input_too_long" else s, c
                )
                if code == "input_too_long":
                    fallback = replace(
                        fallback,
                        rubric_feedback=[
                            dict(
                                criterion_id="solution",
                                status="insufficient_evidence",
                                score=None,
                                explanation="Превышен лимит входа.",
                            )
                        ],
                    )
                finish(
                    db,
                    jid,
                    "succeeded",
                    code,
                    replace(fallback, review_required=True, processing_error=code),
                )
            return
