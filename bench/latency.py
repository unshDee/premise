"""Part 1.3: wall-clock latency the hook adds per call. Run: .venv/bin/python bench/latency.py

Each sample is one full hook process (interpreter start, import, open store,
write, close), which is what Claude Code waits for. Baseline is a Python
process that only parses the payload, i.e. the floor for any Python hook.
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import replay

BENCH = Path(__file__).resolve().parent
REPO, STORE = BENCH / "run" / "lat-repo", BENCH / "run" / "lat-store"
CYCLES = 120

shutil.rmtree(REPO, ignore_errors=True)
shutil.rmtree(STORE, ignore_errors=True)
for f in ("hook.log", STORE.name + ".ready"):
    (STORE.parent / f).unlink(missing_ok=True)
shutil.copytree(BENCH / "fixture", REPO, ignore=shutil.ignore_patterns("__pycache__"))
subprocess.run(["git", "init", "-q", "-b", "main"], cwd=REPO, check=True)

samples = {"Read": [], "Read(span)": [], "Edit pre": [], "Edit post": []}
order = []
labels = ["Ship to", "Deliver to"]
for i in range(CYCLES):
    tid = f"toolu_lat_{i:04d}"
    samples["Read"].append(replay.read(REPO, "sess-lat", tid + "r", STORE, "pricing.py")[0])
    samples["Read(span)"].append(
        replay.read(REPO, "sess-lat", tid + "s", STORE, "pricing.py", offset=6, limit=5)[0])
    f = REPO / "shipping.py"
    inp = {"file_path": str(f), "old_string": labels[i % 2], "new_string": labels[(i + 1) % 2]}
    samples["Edit pre"].append(replay.hook("PreToolUse", "Edit", inp, REPO, "sess-lat", tid + "e", STORE)[0])
    f.write_text(f.read_text().replace(inp["old_string"], inp["new_string"]))
    samples["Edit post"].append(replay.hook("PostToolUse", "Edit", inp, REPO, "sess-lat", tid + "e", STORE)[0])
    order += [samples[k][-1] for k in samples]

baseline = []
for _ in range(100):
    t = time.perf_counter()
    subprocess.run([sys.executable, "-c", "import sys, json; json.load(sys.stdin)"],
                   input="{}", text=True, capture_output=True)
    baseline.append((time.perf_counter() - t) * 1000)


def stats(xs):
    q = statistics.quantiles(xs, n=100)
    return {"n": len(xs), "median_ms": round(statistics.median(xs), 1), "p95_ms": round(q[94], 1),
            "max_ms": round(max(xs), 1)}


everything = [x for xs in samples.values() for x in xs]
result = {
    "mode": "fast-exit (no close/checkpoint)" if os.environ.get("PREMISE_FAST_EXIT") else "default (close checkpoints)",
    "all_hook_calls": stats(everything),
    "by_kind": {k: stats(v) for k, v in samples.items()},
    "edit_pre_plus_post": stats([a + b for a, b in zip(samples["Edit pre"], samples["Edit post"])]),
    "baseline_python_noop": stats(baseline),
    "drift": {"first_100_median_ms": round(statistics.median(order[:100]), 1),
              "last_100_median_ms": round(statistics.median(order[-100:]), 1)},
    "store_bytes": sum(p.stat().st_size for p in STORE.rglob("*") if p.is_file()),
    "hook_errors": sum(1 for line in open(STORE.parent / "hook.log")) - len(everything),
}
(BENCH / "results" / ("latency-fast-exit.json" if os.environ.get("PREMISE_FAST_EXIT") else "latency.json")).write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
