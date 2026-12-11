import math
import random
import time
import tracemalloc
from tempfile import TemporaryDirectory
from pathlib import Path

from lagfolio.bounds.direct import direct_support
from lagfolio.desk import Desk
from lagfolio.samples.normalize import readings


def manifest(run="routine", overlap=0):
    rows = []
    for tick in range(5):
        traces = {"A": {"counter": tick, "trace": f"prefill-{tick}"}}
        if tick >= overlap:
            traces["B"] = {"counter": tick + 5, "trace": f"decode-{tick}"}
        rows.append({"tick": tick, "tracks": traces})
    return {
        "run": run,
        "clocks": ["A", "B", "R", "X"],
        "primary": "A",
        "peer": "B",
        "window": [0, 4],
        "budget": 2,
        "overlap": overlap,
        "frames": rows,
    }


def pulse(identifier, start, end, lo, hi):
    return {"id": identifier, "from": start, "to": end, "band": [lo, hi]}


def demo(desk):
    run = manifest()
    desk.call("open", run)
    desk.call(
        "upload",
        {
            "run": "routine",
            "packet": "regular",
            "observations": [pulse("handshake", "A", "B", 4, 6)],
        },
    )
    desk.call("seal", {"run": "routine"})
    edition = desk.call("issue", {"run": "routine", "edition": "morning"})
    desk.call("connect", {"reader": "viewer", "station": "analysis"})
    desk.call(
        "slide",
        {
            "reader": "viewer",
            "run": "routine",
            "revision": 1,
            "guard": 2,
            "socket": "normal",
        },
    )
    receipt = desk.call(
        "collect",
        {"edition": "morning", "reader": "viewer", "request": "slice-start", "tick": 0},
    )
    return {
        "edition": edition,
        "receipt": receipt,
        "report": desk.call("report", {"run": "routine"}),
    }


def bench(count, runs):
    clocks = manifest()
    edges = [pulse(f"p{i}", "A", "B", 3 + (i % 2), 7 - (i % 2)) for i in range(count)]
    timings = []
    out = None
    tracemalloc.start()
    try:
        for _ in range(runs):
            began = time.perf_counter()
            rows = readings(edges, clocks["clocks"])
            out = direct_support(clocks, rows)["band"]
            timings.append(time.perf_counter() - began)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    ordered = sorted(timings)
    percentile = ordered[math.ceil(len(ordered) * 0.95) - 1]
    return {
        "rows": count,
        "runs": runs,
        "band": out,
        "rows_per_second": round(count * runs / sum(ordered), 1),
        "p95_ms": round(percentile * 1000, 3),
        "peak_bytes": peak,
    }


def fuzz(seed, rounds):
    rng = random.Random(seed)
    for i in range(rounds):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            band = [rng.randrange(-6, 1), rng.randrange(0, 7)]
            original = [
                pulse("first", "A", "B", *band),
                pulse("second", "B", "A", -band[1], -band[0]),
            ]
            expected = None
            for index in range(2):
                desk = Desk(path / f"{index}.sqlite3")
                desk.call("open", manifest())
                rows = original.copy()
                if index:
                    rows *= 2
                    rng.shuffle(rows)
                desk.call(
                    "upload", {"run": "routine", "observations": rows, "packet": "p"}
                )
                desk.call("seal", {"run": "routine"})
                report = desk.call("report", {"run": "routine"})
                if expected is not None and expected != report:
                    return {"seed": seed, "rounds": rounds, "mismatch": i}
                expected = report
    return {"seed": seed, "rounds": rounds, "mismatch": None}
