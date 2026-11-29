"""N sessions writing to one store at once, flat out (no think time).
Run: .venv/bin/python bench/concurrency.py [writers=2]

Each worker replays 150 Reads of cpu.py and 30 Writes = 180 recorder processes.
Loss check: every ToolCall and every READ/WROTE edge must be in the store.
"""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import relate

from premise import demo, recorder

BENCH = Path(__file__).resolve().parent
RUN = BENCH / "run" / "concurrency"
REPO, STORE = RUN / "repo", RUN / "store"
READS, WRITES = 150, 30

if sys.argv[1:2] == ["worker"]:
    s, failures = demo.Session(REPO, sys.argv[2], STORE), 0
    for i in range(READS):
        failures += s.read("cpu.py")[1].returncode != 0
        if i % (READS // WRITES) == 0:
            body = f"def scratch_{i}():\n    return {i}\n"
            failures += s.write(f"scratch_{s.sid}.py", body)[1].returncode != 0
    sys.exit(failures)

writers = int(sys.argv[1]) if len(sys.argv) > 1 else 2
shutil.rmtree(RUN, ignore_errors=True)
demo.new_repo(RUN)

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

log = [json.loads(line) for line in open(RUN / "hook.log")]
conn = relate.connect(str(STORE), read_only=True)
one = lambda q: conn.execute(q).single()["n"]
got = {"tool_calls": one("MATCH (t:ToolCall) RETURN count(t) AS n"),
       "read_edges": one("MATCH (:ToolCall)-[r:READ]->() RETURN count(r) AS n"),
       "wrote_edges": one("MATCH (:ToolCall)-[r:WROTE]->() RETURN count(r) AS n"),
       "sessions": one("MATCH (s:Session) RETURN count(s) AS n")}
conn.close()
# Each Read links every symbol of cpu.py; each Write creates one new function
# version (the <module> version is unchanged after the first).
per_read = len(recorder.parse((REPO / "cpu.py").read_bytes(), ".py", "cpu.py")[0])
assert per_read, "cpu.py has no symbols: the fixture changed"
want = {"tool_calls": writers * (READS + WRITES), "read_edges": writers * READS * per_read,
        "wrote_edges": writers * (WRITES + 1), "sessions": writers}
dropped = RUN / "dropped.jsonl"
result = {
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
(BENCH / "results").mkdir(exist_ok=True)
(BENCH / "results" / f"concurrency-{writers}w.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
sys.exit(1 if result["writes_lost"] or deadlock else 0)
