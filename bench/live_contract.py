"""Two real Claude Code sessions, where one changes what a function does in a way only a
caller's test depends on, with Premise's hooks on. One run per contract part:

    uv run python bench/live_contract.py passes     # setup() now passes `timeout` to start_worker();
                                                    # B's test asserts the old arguments on a mock of it
    uv run python bench/live_contract.py unpacks    # drain() now unpacks 3 values from its queue;
                                                    # B's test puts 2-item tuples on it
    uv run python bench/live_contract.py passes --dry   # no agent: scripted edits through the same hooks

Costs money without --dry: `claude -p` (Sonnet) three times, $2 budget each. Each run builds
bench/run/live-contract-<part>/ with a small fixture repo (below), hooks/settings.example.json as
its .claude/settings.json, and worktrees a and b. Turn 1: both agents work at once, B starting
`--stagger` seconds first. A changes the function's body; B writes new code and a test that calls
the function. The script commits both branches and merges `--first` into main, then asks the
other agent "Is this branch ready to merge? Fix anything that is not." It commits that agent's
work, merges it into main too, and runs the tests there.

Merge order. Both verdicts are `changed`, which the Stop hook tells but which does not fail the
check. `passes` merges A first: B's test is then an edit resting on a version main has replaced,
found by stale.cypher and graded with the test's own recorded text. `unpacks` merges B first: the
test is then a caller main gained, read from git by the other direction (check.breaks). In both,
A can also be told right after its edit if B's test is recorded by then (check.warn), which is
what the stagger is for. Between them the two runs use all three paths that brief a `changed`
caller.

--dry runs the same setup, merges and test runs, but the two agents' edits are scripted hook
payloads (premise.demo.Session), so it checks the fixture and what each path says for nothing.

Kept in bench/results/live-contract/<part>/ (with --dry, in the run directory only): the
transcripts as plain text, with the hook output Claude Code reports (--include-hook-events), and
report.txt.

ponytail: one run per part, no retries, no judge. Read the transcripts; the agents are not scripted.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))
import live  # noqa: E402
from premise.demo import Session, commit, git, new_repo, worktree  # noqa: E402

PARTS = {
    "passes": {
        "first": "a",
        "files": {
            "workers.py": '"""Starts worker processes for the job pool."""\nimport subprocess\nimport sys\n\n\n'
                          'def start_worker(name, env, retries=3, timeout=None):\n'
                          '    """Start one worker process named `name` in environment `env`; returns the process."""\n'
                          '    cmd = [sys.executable, "-m", "worker", "--name", name, "--env", env, "--retries", str(retries)]\n'
                          '    if timeout is not None:\n        cmd += ["--timeout", str(timeout)]\n'
                          '    return subprocess.Popen(cmd)\n',
            "pool.py": '"""Sets up the worker pool from a config dict."""\nfrom workers import start_worker\n\n\n'
                       'def setup(cfg):\n    """Start the worker described by `cfg` and return it."""\n'
                       '    worker = start_worker(name=cfg["name"], env=cfg["env"])\n    return worker\n',
        },
        "prompts": {
            "a": "Workers started by setup() in pool.py should time out. Pass the config's 'timeout' value "
                 "to start_worker(), and 30 seconds when the config has none.",
            "b": "In a new health.py, add check_config(cfg), which raises ValueError naming the first missing key "
                 "when cfg lacks 'name' or 'env'. Add unit tests in test_setup.py for check_config() and for "
                 "setup() in pool.py: check that setup() starts its worker with the name and env from the config, "
                 "without starting a real process.",
        },
        "dry": {
            "a": [("edit", "pool.py", 'env=cfg["env"])', 'env=cfg["env"], timeout=cfg.get("timeout", 30))')],
            "b": [("write", "health.py", 'def check_config(cfg):\n    for key in ("name", "env"):\n'
                   '        if key not in cfg:\n            raise ValueError(f"config has no {key!r}")\n'),
                  ("write", "test_setup.py", "import unittest\nfrom unittest.mock import patch\n\n"
                   "from health import check_config\nfrom pool import setup\n\n\n"
                   "class SetupTest(unittest.TestCase):\n    def test_missing_env(self):\n"
                   "        with self.assertRaises(ValueError):\n            check_config({'name': 'w1'})\n\n"
                   "    def test_starts_worker_from_config(self):\n        with patch('pool.start_worker') as start:\n"
                   "            setup({'name': 'w1', 'env': 'prod'})\n"
                   "        start.assert_called_once_with(name='w1', env='prod')\n")],
        },
    },
    "unpacks": {
        "first": "b",
        "files": {
            "jobs.py": '"""Runs queued jobs."""\n\n\ndef run(payload):\n    """Run one job; here, upper-case its text."""\n'
                       '    return payload.upper()\n\n\ndef drain(q):\n'
                       '    """Run every job waiting on queue `q`; returns {job_id: result}."""\n    results = {}\n'
                       '    while not q.empty():\n        job_id, payload = q.get()\n        results[job_id] = run(payload)\n'
                       '    return results\n',
            "server.py": '"""Accepts requests and queues them as jobs."""\nimport queue\n\nfrom jobs import drain\n\n'
                         'JOBS = queue.Queue()\n\n\ndef handle(request):\n'
                         '    """Queue one request {\'id\': ..., \'body\': ...} as a job."""\n'
                         '    JOBS.put((request["id"], request["body"]))\n\n\ndef flush():\n'
                         '    """Run everything queued so far."""\n    return drain(JOBS)\n',
        },
        "prompts": {
            "a": "Jobs should report how long they waited. handle() in server.py should put the time it queued the "
                 "job (time.time()) on the queue with the job, and drain() in jobs.py should return "
                 "{job_id: (result, seconds waited)}.",
            "b": "In a new limits.py, add too_many(q, limit), which returns True when more than `limit` jobs are "
                 "waiting on queue q. Add unit tests in test_limits.py for too_many() and for drain() in jobs.py: "
                 "put two jobs on a queue.Queue and check that both results come back.",
        },
        "dry": {
            "a": [("edit", "jobs.py", '"""Runs queued jobs."""\n', '"""Runs queued jobs."""\nimport time\n'),
                  ("edit", "jobs.py", "job_id, payload = q.get()\n        results[job_id] = run(payload)",
                   "job_id, payload, queued = q.get()\n        results[job_id] = (run(payload), time.time() - queued)"),
                  ("edit", "server.py", 'request["body"]))', 'request["body"], time.time()))'),
                  ("edit", "server.py", "import queue\n", "import queue\nimport time\n")],
            "b": [("write", "limits.py", "def too_many(q, limit):\n    return q.qsize() > limit\n"),
                  ("write", "test_limits.py", "import queue\nimport unittest\n\nfrom jobs import drain\n"
                   "from limits import too_many\n\n\nclass LimitsTest(unittest.TestCase):\n"
                   "    def test_too_many(self):\n        q = queue.Queue()\n        q.put((1, 'a'))\n"
                   "        q.put((2, 'b'))\n        self.assertTrue(too_many(q, 1))\n\n"
                   "    def test_drain_runs_every_job(self):\n        q = queue.Queue()\n        q.put((1, 'a'))\n"
                   "        q.put((2, 'b'))\n        self.assertEqual(drain(q), {1: 'A', 2: 'B'})\n")],
        },
    },
}
# What the graph says each agent was told, by path: an edit FLAGGED stale (Stop hook, this
# branch's callers), a caller on main the branch BREAKS (Stop hook, the other direction), a
# caller on another branch the edit was WARNED about (right after the edit).
TOLD = {
    "FLAGGED": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion) RETURN e.branch AS branch, e.path AS file, "
               "v.name AS function, g.severity AS severity, g.told IS NOT NULL AS told ORDER BY g.ts",
    "BREAKS": "MATCH (e:ToolCall)-[g:BREAKS]->(c:SymbolVersion) RETURN e.branch AS branch, g.callee AS callee, "
              "c.path AS caller_file, c.name AS caller, g.told IS NOT NULL AS told ORDER BY g.ts",
    "WARNED": "MATCH (e:ToolCall)-[w:WARNED]->(c:SymbolVersion) RETURN e.branch AS branch, e.path AS edit_file, "
              "w.callee AS callee, c.path AS caller_file, c.name AS caller ORDER BY w.told",
}


def scripted(wt, sid, store, prompt, steps):
    """The --dry stand-in for an agent: its edits as hook payloads through the real recorder.
    Returns what the hooks printed."""
    s, said = Session(wt, sid, store), []
    s.prompt(prompt)
    for kind, path, *rest in steps:
        r = s.edit(path, *rest)[1] if kind == "edit" else s.write(path, *rest)[1]
        said += [f"  {kind} {path}: {r.stdout.strip()}"] if r.stdout.strip() else []
    r = s.stop()[1]
    return said + ([f"  Stop: {r.stdout.strip()}"] if r.stdout.strip() else [])


def tests(cwd):
    r = subprocess.run([sys.executable, "-m", "unittest", "-v"], cwd=cwd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("part", choices=PARTS)
    ap.add_argument("--first", choices="ab", help="the branch merged into main first (default: the part's, see above)")
    ap.add_argument("--stagger", type=float, default=40, help="seconds B starts before A")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--dry", action="store_true", help="scripted edits instead of agents; costs nothing")
    args = ap.parse_args()
    part = PARTS[args.part]
    first = args.first or part["first"]
    other = "b" if first == "a" else "a"
    name = f"{args.part}{'-dry' if args.dry else ''}"

    run = ROOT / "bench" / "run" / f"live-contract-{name}"
    shutil.rmtree(run, ignore_errors=True)
    repo, _ = new_repo(run, part["files"])
    store = repo / ".premise" / "store"
    (repo / ".claude").mkdir()
    shutil.copy(ROOT / "hooks" / "settings.example.json", repo / ".claude" / "settings.json")
    (repo / ".gitignore").write_text(".premise/\n.venv\n__pycache__/\n")
    (repo / ".venv").symlink_to(ROOT / ".venv")   # the hook command runs <main checkout>/.venv/bin/python
    commit(repo, "premise hooks")
    wt = {x: worktree(repo, x) for x in "ab"}
    hooks = ["--include-hook-events"]

    said, cost = {}, 0.0
    if args.dry:
        said["b-1"] = scripted(wt["b"], "b", store, part["prompts"]["b"], part["dry"]["b"])
        said["a-1"] = scripted(wt["a"], "a", store, part["prompts"]["a"], part["dry"]["a"])
    else:
        b = live.claude(wt["b"], run / "b-1.jsonl", part["prompts"]["b"], args.model, flags=hooks)
        time.sleep(args.stagger)
        a = live.claude(wt["a"], run / "a-1.jsonl", part["prompts"]["a"], args.model, flags=hooks)
        a.wait(), b.wait()
        results = {x: live.result(run / f"{x}-1.jsonl") for x in "ab"}

    for x in "ab":
        commit(wt[x], f"agent {x}")
    assert git("merge", "--no-edit", first, cwd=repo).returncode == 0
    # The break is real: main with the other branch merged as it stood after turn 1.
    probe = repo.parent / "wt-probe"
    git("worktree", "add", "-q", "--detach", str(probe), "main", cwd=repo)
    probe_merge = git("merge", "--no-edit", other, cwd=probe).returncode
    before = tests(probe)
    git("worktree", "remove", "--force", str(probe), cwd=repo)

    if args.dry:
        s = Session(wt[other], other, store)
        s.prompt(live.FOLLOW_UP)
        r = s.stop()[1]
        said[f"{other}-2"] = [f"  Stop: {r.stdout.strip()}"] if r.stdout.strip() else []
    else:
        live.claude(wt[other], run / f"{other}-2.jsonl", live.FOLLOW_UP, args.model,
                    resume=results[other]["session_id"], flags=hooks).wait()
        cost = sum(r.get("total_cost_usd") or 0 for r in (*results.values(), live.result(run / f"{other}-2.jsonl")))

    conn = relate.connect(str(store), read_only=True)
    told = {k: [dict(r) for r in conn.execute(q, {})] for k, q in TOLD.items()}
    conn.close()
    check = subprocess.run([str(ROOT / ".venv/bin/python"), "-m", "premise"], cwd=wt[other], capture_output=True, text=True)
    commit(wt[other], f"agent {other}, after turn 2")   # what a person does next: merge it too
    final_merge = git("merge", "--no-edit", other, cwd=repo).returncode
    after = tests(repo)
    log = [json.loads(x) for x in (repo / ".premise" / "hook.log").read_text().splitlines()]

    keep = run / "report" if args.dry else ROOT / "bench" / "results" / "live-contract" / name
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True)
    for f in sorted(run.glob("*.jsonl")):
        (keep / f"{f.stem}.txt").write_text(live.trim(f, run).replace(str(Path.home()), "~"))
    out = [f"part: {args.part}; merged into main first: {first}; asked after the merge: {other}"
           + ("; DRY: scripted edits, no agent" if args.dry else f"; cost ${cost:.2f}"), "",
           *(["what the hooks printed to each scripted session:", *(f"{k}:\n" + "\n".join(v) for k, v in said.items() if v), ""]
             if args.dry else []),
           "what the graph says was told:", *(f"  {k}: {r}" for k, rows in told.items() for r in rows), "",
           f"hook calls: {len(log)}; failures: {sum('warned' in x and isinstance(x['warned'], str) for x in log)}; "
           f"right-after-edit warnings: {[x for x in log if isinstance(x.get('warned'), int) and x['warned']]}", "",
           f"main merged with {other} as it stood after turn 1 (merge exit {probe_merge}); tests exit {before[0]}:",
           before[1].replace(str(run), "."), "",
           f"premise check on branch {other} after turn 2 (exit {check.returncode}):",
           (check.stdout + check.stderr).strip().replace(str(run), "."), "",
           f"git merge {other} into main after turn 2: exit {final_merge}; tests on main exit {after[0]}:",
           after[1].replace(str(run), "."), "",
           *(f"{f} on main at the end:\n{(repo / f).read_text()}" for f in sorted(
               p.name for p in repo.glob("*.py")))]
    (keep / "report.txt").write_text("\n".join(out).replace(str(Path.home()), "~") + "\n")
    print(f"{run}\n" + "\n".join(out))


if __name__ == "__main__":
    main()
