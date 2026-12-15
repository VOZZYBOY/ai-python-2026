"""HTTP-адаптер. Один процесс владеет очередью и соединением SQLite."""

import json, os
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict
from .domain import Problem, parse, assignments
from .analysis import Context, config, registry, AnalysisReport
from .inference import ModelAdapter
from .model import load_model
from .runner import Scheduler
from .store import Store


class Launch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    idempotency_key: str = Field(min_length=1, max_length=128)
    analyzer_id: Literal["baseline", "ml", "stub"] = "ml"


def create_app(path=None, users=None, adapters=None, limits=None):
    users = users if users is not None else json.loads(os.getenv("LAB_USERS", "{}"))
    catalog = assignments()
    model = load_model()
    cfg = config() | {"checksum": model["checksum"], "batch_size": 1}
    factories = registry() | {"ml": lambda: ModelAdapter(model)}
    factories.update(adapters or {})

    def context(s, refs=()):
        return Context(catalog[s.assignment_id], cfg, refs)

    @asynccontextmanager
    async def lifespan(app):
        nonlocal db, pool
        db = Store(path or os.getenv("LAB_DB", "labcheck.sqlite"))
        pool = Scheduler(**(limits or {}))
        app.state.db = db
        app.state.pool = pool
        for job in db.pending():
            db.finish(job["job_id"], "failed", "interrupted")
        try:
            yield
        finally:
            await pool.close()
            db.db.close()

    db = pool = None
    app = FastAPI(title="LabCheck", version="1.0", lifespan=lifespan)

    async def principal(authorization: str = Header("")):
        if not authorization.startswith("Bearer ") or authorization[7:] not in users:
            raise HTTPException(401, "unauthorized")
        return users[authorization[7:]]

    def check(s, user):
        if not s or not (
            (user["role"] == "student" and s.student_id == user["id"])
            or (user["role"] == "teacher" and s.assignment_id in user["assignments"])
        ):
            raise HTTPException(404, "not_found")
        return s

    def visible(jid, user):
        job = db.job(jid)
        if not job:
            raise HTTPException(404, "not_found")
        check(db.get(job["submission_id"]), user)
        return job

    @app.exception_handler(Problem)
    async def error(request: Request, exc: Problem):
        return JSONResponse(
            exc.details, 409 if exc.details["code"] == "conflict" else 422
        )

    @app.post("/submissions", status_code=201)
    async def submit(request: Request, user=Depends(principal)):
        if user["role"] != "student":
            raise HTTPException(403, "student_required")
        try:
            payload = await request.json()
        except (ValueError, UnicodeError):
            raise HTTPException(400, "invalid_json")
        if not isinstance(payload, dict):
            raise HTTPException(422, "schema")
        s = check(parse(payload), user)
        if s.assignment_id not in catalog:
            raise HTTPException(422, "unknown_assignment")
        if db.get(s.submission_id):
            check(db.get(s.submission_id), user)
        _, new = db.put(s)
        return dict(submission_id=s.submission_id, accepted=new)

    async def execute(jid):
        job = db.start(jid)
        s = db.get(job["submission_id"])
        c = context(s, tuple(db.get(i) for i in json.loads(job["refs"])))
        try:
            adapter = factories[job["analyzer_id"]]()
            report = await pool.invoke(adapter.analyze, s, c)
            if not isinstance(report, AnalysisReport):
                raise ValueError("invalid_response")
            db.finish(jid, "succeeded", report=report)
        except TimeoutError:
            db.finish(jid, "timed_out", "timeout")
        except ConnectionError:
            db.finish(jid, "failed", "unavailable")
        except ValueError as exc:
            db.finish(
                jid,
                "failed",
                "invalid_code" if str(exc) == "invalid_code" else "invalid_response",
            )
        except Exception:
            db.finish(jid, "failed", "adapter_error")

    @app.post("/submissions/{sid}/analysis", status_code=202)
    async def launch(sid: str, body: Launch, user=Depends(principal)):
        s = check(db.get(sid), user)
        args = (s, body.analyzer_id, context(s).config_hash, body.idempotency_key)
        old = db.existing(*args)
        if old:
            return {"job_id": old["job_id"]}
        if pool.full:
            raise HTTPException(429, "queue_full")
        jid = db.enqueue(*args, model)["job_id"]
        pool.submit(
            jid, lambda: execute(jid), lambda: db.finish(jid, "cancelled", "cancelled")
        )
        return {"job_id": jid}

    @app.get("/jobs/{jid}")
    async def status(jid: str, user=Depends(principal)):
        job = visible(jid, user)
        return {k: v for k, v in job.items() if k not in ("refs", "idempotency_key")}

    @app.post("/jobs/{jid}/cancel")
    async def cancel(jid: str, user=Depends(principal)):
        visible(jid, user)
        return {"requested": pool.cancel(jid)}

    @app.get("/submissions/{sid}/reports")
    async def reports(sid: str, user=Depends(principal)):
        check(db.get(sid), user)
        rows = db.reports(sid)
        if user["role"] == "student":
            for r in rows:
                r["similarity"] = [
                    {"score": p["score"], "lines": [e["left"] for e in p["evidence"]]}
                    for p in r["similarity"]
                ]
        return rows

    return app
