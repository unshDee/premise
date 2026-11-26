"""Wall-clock latency the hook adds per call. Run: .venv/bin/python bench/latency.py

Each sample is one full recorder process (interpreter start, imports, open
store, write, exit), which is what Claude Code waits for. Baseline is a Python
process that only parses the payload, i.e. the floor for any Python hook.
"""
import json
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

from premise import demo

BENCH = Path(__file__).resolve().parent
RUN = BENCH / "run" / "latency"
CYCLES = 120

shutil.rmtree(RUN, ignore_errors=True)
repo, store = demo.new_repo(RUN)
s = demo.Session(repo, "sess-lat", store)
samples = {"Prompt": [], "Read": [], "Read(span)": [], "Edit": [], "Stop (checkpoint)": []}
labels = ['{backend}: W', '{backend} W']  # describe() in the fixture's kernels.py, back and forth
for i in range(CYCLES):
    if i % 10 == 0:
        samples["Prompt"].append(s.prompt(f"prompt {i}")[0])
    samples["Read"].append(s.read("kernels.py")[0])
    samples["Read(span)"].append(s.read("kernels.py", offset=6, limit=5)[0])
    samples["Edit"].append(s.edit("kernels.py", labels[i % 2], labels[(i + 1) % 2])[0])
    if i % 10 == 9:
        samples["Stop (checkpoint)"].append(s.stop()[0])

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


tool_calls = samples["Read"] + samples["Read(span)"] + samples["Edit"]
log = [json.loads(line) for line in open(store.parent / "hook.log")]
result = {
    "tool_hook_calls": stats(tool_calls),
    "by_kind": {k: stats(v) for k, v in samples.items()},
    "baseline_python_noop": stats(baseline),
    "hook_processes": len(log),
    "dropped_payloads": (store.parent / "dropped.jsonl").exists(),
}
(BENCH / "results").mkdir(exist_ok=True)
(BENCH / "results" / "latency.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
