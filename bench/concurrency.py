"""Part 1.4: N sessions writing to one store at once, flat out (no think time).
Run: .venv/bin/python bench/concurrency.py [writers=2]

Each worker replays 150 Reads and 30 Writes (Pre+Post) = 210 hook processes.
Loss check: every ToolCall and every READ/WROTE edge must be in the store.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import relate

import replay

BENCH = Path(__file__).resolve().parent
REPO, STORE = BENCH / "run" / "conc-repo", BENCH / "run" / "conc-store"
READS, WRITES = 150, 30

if sys.argv[1:2] == ["worker"]:
    sid, failures = sys.argv[2], 0
    for i in range(READS):
        failures += replay.read(REPO, sid, f"{sid}_r{i:03d}", STORE, "pricing.py")[1].returncode != 0
        if i % (READS // WRITES) == 0:
            body = f"def scratch_{i}():\n    return {i}\n"
            failures += replay.write(REPO, sid, f"{sid}_w{i:03d}", STORE, f"scratch_{sid}.py", body)[1].returncode != 0
    sys.exit(failures)

writers = int(sys.argv[1]) if len(sys.argv) > 1 else 2
for p in (REPO, STORE):
    shutil.rmtree(p, ignore_errors=True)
for f in ("hook.log", "dropped.jsonl", STORE.name + ".ready"):
    (STORE.parent / f).unlink(missing_ok=True)
shutil.copytree(BENCH / "fixture", REPO, ignore=shutil.ignore_patterns("__pycache__"))
subprocess.run(["git", "init", "-q", "-b", "main"], cwd=REPO, check=True)

t = time.perf_counter()
procs = [subprocess.Popen([sys.executable, __file__, "worker", f"s{i}"]) for i in range(writers)]
try:
    codes = [p.wait(timeout=600) for p in procs]
    deadlock = False
except subprocess.TimeoutExpired:
    codes, deadlock = [None], True
    for p in procs:
        p.kill()
wall = time.perf_counter() - t

log = [json.loads(line) for line in open(STORE.parent / "hook.log")]
conn = relate.connect(str(STORE), read_only=True)
one = lambda q: conn.execute(q).single()["n"]
got = {"tool_calls": one("MATCH (t:ToolCall) RETURN count(t) AS n"),
       "read_edges": one("MATCH (:ToolCall)-[r:READ]->() RETURN count(r) AS n"),
       "wrote_edges": one("MATCH (:ToolCall)-[r:WROTE]->() RETURN count(r) AS n"),
       "sessions": one("MATCH (s:Session) RETURN count(s) AS n")}
conn.close()
# pricing.py has 4 functions + <module> = 5 symbols per Read; each Write creates
# one new function version (the <module> version is unchanged after the first).
want = {"tool_calls": writers * (READS + WRITES), "read_edges": writers * READS * 5,
        "wrote_edges": writers * (WRITES + 1), "sessions": writers}
dropped = STORE.parent / "dropped.jsonl"
result = {
    "mode": "fast-exit" if os.environ.get("PREMISE_FAST_EXIT") else "default",
    "writers": writers,
    "hook_processes": len(log),
    "lock_conflicts": sum(e["retries"] for e in log),
    "calls_that_hit_a_conflict": sum(1 for e in log if e["retries"]),
    "max_retries_one_call": max(e["retries"] for e in log),
    "max_hook_ms": max(e["ms"] for e in log),
    "hook_failures": sum(c or 0 for c in codes),
    "dropped_payloads": sum(1 for _ in open(dropped)) if dropped.exists() else 0,
    "expected": want, "stored": got,
    "writes_lost": want != got,
    "deadlock": deadlock,
    "wall_s": round(wall, 1),
}
name = f"concurrency-{writers}w{'-fast-exit' if os.environ.get('PREMISE_FAST_EXIT') else ''}.json"
(BENCH / "results" / name).write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
sys.exit(1 if result["writes_lost"] or deadlock else 0)
