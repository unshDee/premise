"""Wall time of the Stop hook, which runs the check. Run: .venv/bin/python bench/stop.py [--vs DIR]

Each sample is one full recorder process on a Stop payload, which is what
Claude Code waits for. The first Stop of a round tells the agent (and writes
that it did); the later ones find nothing new. Every round starts from a fresh
copy of the store, after one untimed warm-up call.

Repos: the demo race on B after A landed, and on A after B landed (the other
direction); then the real cases of bench/agents.py, set up only (no agent).
--vs DIR also times the premise checkout at DIR, interleaved with this one, on
its own copy of each store, and asserts that both tell the agent the same thing
and give the same `premise check --json`.
"""
import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import agents  # bench/agents.py
from premise import demo

BENCH = Path(__file__).resolve().parent
RUN = BENCH / "run" / "stop"
ROUNDS, CALLS = 5, 2  # per round: the first Stop, then CALLS - 1 more (a vllm check takes 30-70 s)


def demo_b():
    paths = demo.build(RUN / "demo-b")
    return paths["b"], paths["store"]


def demo_a():
    """The author merges last: main is rewound to the fork and B lands instead of A."""
    paths = demo.build(RUN / "demo-a")
    fork = demo.git("merge-base", "a", "b", cwd=paths["repo"]).stdout.strip()
    demo.git("reset", "-q", "--hard", fork, cwd=paths["repo"])
    assert demo.git("merge", "--no-edit", "b", cwd=paths["repo"]).returncode == 0
    return paths["a"], paths["store"]


def real(name):
    def setup():
        agents.setup(name)
        return agents.RUN / name / "task", agents.RUN / name / "store"
    return setup


REPOS = {"demo-b": demo_b, "demo-a": demo_a, **{name: real(name) for name in agents.CASES}}


def env(code, store):
    return {**os.environ, "PREMISE_STORE": str(store), "PYTHONPATH": str(code)}


def stop(code, cwd, store):
    """(wall ms, stdout) of one recorder process on a Stop payload, running the premise package at `code`."""
    payload = demo.Session(cwd, "bench", store)._payload("Stop")
    t = time.perf_counter()
    r = subprocess.run([sys.executable, "-m", "premise.recorder"], input=json.dumps(payload), text=True,
                       capture_output=True, env=env(code, store), cwd=code)  # -m puts the cwd first on sys.path
    ms = (time.perf_counter() - t) * 1000
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr  # tell() reports a failed check on stderr
    return ms, r.stdout


def check_json(code, cwd, store):
    r = subprocess.run([sys.executable, "-m", "premise", "check", "--json"], cwd=cwd, capture_output=True, text=True,
                       env=env(code, store))
    # When each copy flagged or told something differs; whether it did must not.
    return r.returncode, json.loads(r.stdout, object_hook=lambda d: {
        k: bool(v) if k in ("flagged", "told") else v for k, v in d.items()})


def fresh(store, label):
    s = store.with_name(f"{store.name}-{label}")
    shutil.rmtree(s, ignore_errors=True)
    shutil.copytree(store, s)
    s.with_name(s.name + ".ready").touch()
    return s


def stats(xs):
    return {"n": len(xs), "median_ms": round(statistics.median(xs), 1), "max_ms": round(max(xs), 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vs", type=Path, help="another premise checkout to time against this one")
    ap.add_argument("--repo", action="append", choices=list(REPOS))
    a = ap.parse_args()
    codes = {"this": BENCH.parent, **({"vs": a.vs.resolve()} if a.vs else {})}
    result = {"rounds": ROUNDS, "calls_per_round": CALLS, "repos": {},
              "code": {k: demo.git("describe", "--always", "--dirty", cwd=c).stdout.strip() for k, c in codes.items()}}
    for name in a.repo or REPOS:
        cwd, store = REPOS[name]()
        for code in codes.values():  # warm git's and the OS's caches
            stop(code, cwd, fresh(store, "warm"))
        samples = {k: {"first": [], "later": []} for k in codes}
        for r in range(ROUNDS):
            stores = {k: fresh(store, k) for k in codes}
            for i in range(CALLS):
                said = {}
                for k in list(codes)[::1 if (r + i) % 2 == 0 else -1]:
                    ms, said[k] = stop(codes[k], cwd, stores[k])
                    samples[k]["first" if i == 0 else "later"].append(ms)
                assert len(set(said.values())) == 1, said
                assert i == 0 or not said["this"], said  # each finding is told once
                told = told if i else bool(said["this"])
        same = {k: check_json(codes[k], cwd, stores[k]) for k in codes}
        assert len({json.dumps(v, sort_keys=True) for v in same.values()}) == 1, name
        result["repos"][name] = {"told_agent": told, "check_exit": same["this"][0],
                                 **{k: {kind: stats(xs) for kind, xs in v.items()} for k, v in samples.items()}}
        print(name, json.dumps(result["repos"][name]), flush=True)
    (BENCH / "results").mkdir(exist_ok=True)
    (BENCH / "results" / "stop.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
