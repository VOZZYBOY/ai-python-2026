"""Потоковый разбор и индекс. На каждую запись — одно сравнение с предыдущей допустимой."""

import cProfile
import gc
import json
import platform
import pstats
import random
import statistics
import tempfile
import time
import tracemalloc
from pathlib import Path

from labcheck.analysis import JsonLines
from labcheck.domain import assignments
from labcheck.similarity import compare, eligible, stream


def run(path):
    index = []
    last = {}
    for f in stream(JsonLines(path), assignments()):
        prev = last.get(f.assignment)
        if prev and eligible(f, prev):
            compare(f, prev)
        index.append(f)
        last[f.assignment] = f
    return len(index)


if __name__ == "__main__":
    data = Path("data/corpus.jsonl").read_text().splitlines()
    result = {
        "seed": 42,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "sizes": {},
    }
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "load.jsonl"
        for n in [100, 1000, 5000]:
            rng = random.Random(42)
            with path.open("w") as file:
                for i in range(n):
                    rec = json.loads(rng.choice(data))
                    rec.update(submission_id=str(i), student_id=str(i))
                    print(json.dumps(rec), file=file)
            times = []
            peaks = []
            for _ in range(3):
                gc.collect()
                tracemalloc.start()
                start = time.perf_counter()
                assert run(path) == n
                times.append(round(time.perf_counter() - start, 5))
                peaks.append(round(tracemalloc.get_traced_memory()[1] / 2**20, 4))
                tracemalloc.stop()
            result["sizes"][n] = dict(
                seconds=times,
                peak_MiB=peaks,
                median_s=statistics.median(times),
                median_MiB=statistics.median(peaks),
            )
        p = cProfile.Profile()
        p.runcall(run, path)
        with open("results/profile.txt", "w") as file:
            pstats.Stats(p, stream=file).strip_dirs().sort_stats(
                "cumulative"
            ).print_stats(12)
    Path("results/scaling.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
