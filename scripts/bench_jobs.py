import asyncio
import json
import platform
import statistics
import time
from pathlib import Path

from labcheck.analysis import Context, JsonLines, Requirements, config
from labcheck.domain import assignments
from labcheck.runner import Scheduler


async def measure(limit):
    pool = Scheduler(limit, 20)
    s = next(iter(JsonLines(Path("data/submissions.jsonl"))))
    c = Context(assignments()[s.assignment_id], config())

    def adapter():
        time.sleep(0.03)
        return Requirements("stub").analyze(s, c)

    async def operation():
        await pool.invoke(adapter)

    start = time.perf_counter()
    for i in range(20):
        pool.submit(i, operation, lambda: None)
    await pool.idle.wait()
    elapsed = time.perf_counter() - start
    await pool.close()
    return dict(
        seconds=round(elapsed, 5),
        per_second=round(20 / elapsed, 3),
        errors=len(pool.failures),
    )


async def main():
    results = {
        "platform": platform.platform(),
        "jobs": 20,
        "delay_ms": 30,
        "batch_size": 1,
    }
    for limit in [1, 3]:
        runs = [await measure(limit) for _ in range(3)]
        results[str(limit)] = {
            "runs": runs,
            "median": {k: statistics.median(r[k] for r in runs) for k in runs[0]},
        }
    Path("results/jobs.json").write_text(json.dumps(results, indent=2) + "\n")
    print(results)


if __name__ == "__main__":
    asyncio.run(main())
