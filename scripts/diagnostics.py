"""Сводка без исходных данных и ключей авторизации."""

import json
import os
import sqlite3
from pathlib import Path


def summary(path):
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return dict(
            statuses=dict(
                conn.execute("SELECT status,count(*) FROM jobs GROUP BY status")
            ),
            retries=conn.execute(
                "SELECT count(*) FROM attempts WHERE attempt_no>1"
            ).fetchone()[0],
            total_attempt_ms=conn.execute(
                "SELECT coalesce(sum(duration_ms),0) FROM attempts"
            ).fetchone()[0],
            errors=[
                dict(job_id=jid, attempt_no=n, error_code=code)
                for jid, n, code in conn.execute(
                    "SELECT job_id,attempt_no,error_code FROM attempts WHERE error_code IS NOT NULL"
                )
            ],
        )
    finally:
        conn.close()


if __name__ == "__main__":
    print(json.dumps(summary(os.getenv("LAB_DB", "labcheck.sqlite")), indent=2))
