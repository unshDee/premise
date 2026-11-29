"""What the two contract parts that read a function's body (`passes` and `unpacks`, contract.deps)
add to the Stop hook. Run: uv run python bench/contract_cost.py

"without" is this checkout's premise package with premise/contract.py as it was just before those
parts (commit d2ab3d0^) and check.could_brief without contract.deps, the two places they were
added. "with" is this checkout. Each Stop hook sample is one recorder process, as in
bench/stop.py: per round, a fresh copy of the store for each side, the two sides interleaved.

Repos: the demo collision in both directions (bench/stop.py), and the two real cases these parts
catch, set up as bench/agents.py sets up a case: the PR's work replayed into a store, main at the
base it merged into. NeMo RL #3391 is the side whose test asserts the old arguments (main changed
`setup`); LitServe #730 is the side that changed `prefill`, merged after #758's test (the other
direction). Those need the replay's clones in
bench/run/replay (run bench/replay.py on those lines of bench/cases.txt first); without them
they are skipped.

Second measure, in one process: every contract.verdict call that one check makes on each repo,
recorded once and then timed under both contract modules.

Writes bench/results/contract-cost.json.
"""
import importlib.util
import json
import os
import shutil
import statistics
import time
from pathlib import Path

import agents
import stop
from premise import check, contract

BENCH = Path(__file__).resolve().parent
RUN = BENCH / "run" / "contract-cost"
ROUNDS, CALLS, REPS = 10, 2, 200
REAL = {"nemo-rl-3391": ("NVIDIA-NeMo/RL", 3391, False, ["setup"]),
        "litserve-730": ("Lightning-AI/LitServe", 730, True, ["prefill"])}


def without():
    """A copy of this premise package without the two parts; returns the directory holding it."""
    code = RUN / "without"
    shutil.rmtree(code, ignore_errors=True)
    shutil.copytree(BENCH.parent / "premise", code / "premise", ignore=shutil.ignore_patterns("__pycache__"))
    old = stop.demo.git("show", "d2ab3d0^:premise/contract.py", cwd=BENCH.parent)
    assert old.returncode == 0 and "def deps" not in old.stdout
    (code / "premise" / "contract.py").write_text(old.stdout)
    f = code / "premise" / "check.py"
    src = f.read_text()
    new = "bool(contract.diff(old, now) or contract.deps(old, now))"
    assert src.count(new) == 1
    f.write_text(src.replace(new, "bool(contract.diff(old, now))"))
    return code


def verdict_calls(cwd, store):
    """The (args) of every contract.verdict call one check on `cwd` makes, on a copy of `store`."""
    calls, real = [], contract.verdict
    contract.verdict = lambda *a: calls.append(a) or real(*a)
    os.environ["PREMISE_STORE"] = str(stop.fresh(store, "verdicts"))
    try:
        check.check(cwd, base="main")
    finally:
        contract.verdict = real
        del os.environ["PREMISE_STORE"]
    return calls


def per_check_ms(module, calls):
    """Median over REPS of the time to run every recorded verdict call once, in ms."""
    xs = []
    for _ in range(REPS):
        t = time.perf_counter()
        for a in calls:
            module.verdict(*a)
        xs.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(xs), 4)


def main():
    codes = {"with": BENCH.parent, "without": without()}
    spec = importlib.util.spec_from_file_location("contract_without", codes["without"] / "premise" / "contract.py")
    old_contract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old_contract)
    repos = {"demo-b": stop.REPOS["demo-b"], "demo-a": stop.REPOS["demo-a"]}
    for name, case in REAL.items():
        if (agents.REPLAY / "repos" / case[0].replace("/", "__")).exists():
            agents.CASES[name] = case
            repos[name] = stop.real(name)
        else:
            print(f"{name}: skipped, no clone in {agents.REPLAY / 'repos'}")
    result = {"rounds": ROUNDS, "calls_per_round": CALLS, "verdict_reps": REPS, "repos": {},
              "code": stop.demo.git("describe", "--always", "--dirty", cwd=BENCH.parent).stdout.strip()}
    for name, setup in repos.items():
        cwd, store = setup()
        for code in codes.values():  # warm git's and the OS's caches
            stop.stop(code, cwd, stop.fresh(store, "warm"))
        samples = {k: {"first": [], "later": []} for k in codes}
        said = {}
        for r in range(ROUNDS):
            stores = {k: stop.fresh(store, k) for k in codes}
            for i in range(CALLS):
                for k in list(codes)[::1 if (r + i) % 2 == 0 else -1]:
                    ms, out = stop.stop(codes[k], cwd, stores[k])
                    samples[k]["first" if i == 0 else "later"].append(ms)
                    if i == 0:
                        said[k] = json.loads(out)["reason"] if out.strip() else None
        calls = verdict_calls(cwd, store)
        row = {**{k: {kind: stop.stats(xs) for kind, xs in v.items()} for k, v in samples.items()},
               "first_stop_tells": said,
               "verdict_calls_per_check": len(calls),
               "verdict_ms_per_check": {"with": per_check_ms(contract, calls),
                                        "without": per_check_ms(old_contract, calls)}}
        result["repos"][name] = row
        print(name, json.dumps({k: v for k, v in row.items() if k != "first_stop_tells"}), flush=True)
    (BENCH / "results" / "contract-cost.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
