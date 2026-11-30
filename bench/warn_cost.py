"""What grading the warning right after an edit again in git's merge adds to that edit's hook.
Run: uv run python bench/warn_cost.py [COMMIT]

"without" is the premise package at COMMIT (default b302266, the commit before check.warn graded
in git's merge), "with" is this checkout. The repo is the demo collision before anything is merged
(premise/demo.py): B's session has written its three callers of convert_weights() in worktree b
and not committed them; A has read kernels.py in worktree a. Each sample is one recorder process
on one Edit payload from A, on a fresh copy of the store, the two sides interleaved:

  no caller     pack_factor() body: no edit on another branch rests on it
  silent        describe() body: B's log_width() calls it; graded `touched`, so nobody is told
  warns         convert_weights() loses `input_dtype`: B's three callers no longer fit, and git's
                merge of a and b (both worktrees snapshotted) still has them; A is told

Writes bench/results/warn-cost.json.
"""
import io
import json
import shutil
import statistics
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import stop
from premise import demo

BENCH = Path(__file__).resolve().parent
RUN = BENCH / "run" / "warn-cost"
ROUNDS = 20
EDITS = {"no caller": ("    return 32 // num_bits", "    return 32 // num_bits  # bits per word"),
         "silent": ('return f"{backend}: W{num_bits}A16"', 'return f"{backend} W{num_bits}A16"'),
         "warns": ("def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):",
                   "def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):")}


def without(commit):
    code = RUN / "without"
    shutil.rmtree(code, ignore_errors=True)
    tar = subprocess.run(["git", "archive", commit, "premise"], cwd=BENCH.parent, capture_output=True, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(tar)).extractall(code, filter="data")
    return code


def setup():
    """The demo's B session, as in demo.build, up to A's first edit; returns (worktree a, store)."""
    for d in ("repo", "store", "wt-a", "wt-b"):
        shutil.rmtree(RUN / d, ignore_errors=True)
    repo, store = demo.new_repo(RUN)
    call = 'convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")'
    b = demo.Session(demo.worktree(repo, "b"), "sess-b", store)
    b.read("kernels.py")
    b.edit("cpu.py", "CPU_THREADS = 8\n", f"from kernels import convert_weights\n\nCPU_THREADS = 8\n\n\n"
                                          f"def serve_on_cpu(layer):\n    return {call}\n")
    b.write("width_log.py", "from kernels import convert_weights, describe\n\n\n"
            f"def log_width(layer):\n    packed = {call}\n"
            '    return describe("cpu", layer["bits"]), len(packed["weights"])\n')
    b.write("test_cpu.py", "from kernels import convert_weights\n\n\ndef test_cpu_conversion_keeps_every_weight():\n"
            f'    layer = {{"weights": [0.5, 1.0], "scale": 0.5}}\n    assert len({call}["weights"]) == 2\n')
    b.stop()
    a = demo.Session(demo.worktree(repo, "a"), "sess-a", store)
    a.read("kernels.py")
    a.stop()
    return a.cwd, store


def edit(code, cwd, store, old, new):
    """(wall ms, what the agent was told) for one recorder process on A's Edit, run from the package at `code`."""
    f = cwd / "kernels.py"
    src = (demo.FIXTURE / "kernels.py").read_text()
    f.write_text(src.replace(old, new))
    payload = demo.Session(cwd, "sess-a", store)._payload(
        "PostToolUse", tool_name="Edit", tool_input={"file_path": str(f), "old_string": old, "new_string": new,
                                                     "replace_all": False},
        tool_response={"filePath": str(f), "originalFile": src}, tool_use_id="sess-a_bench")
    t = time.perf_counter()
    r = subprocess.run([sys.executable, "-m", "premise.recorder"], input=json.dumps(payload), text=True,
                       capture_output=True, env=stop.env(code, store), cwd=code)
    ms = (time.perf_counter() - t) * 1000
    f.write_text(src)
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    return ms, json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else ""


def main():
    commit = sys.argv[1] if len(sys.argv) > 1 else "b302266"
    codes = {"with": BENCH.parent, "without": without(commit)}
    cwd, store = setup()
    result = {"rounds": ROUNDS, "without": commit,
              "code": demo.git("describe", "--always", "--dirty", cwd=BENCH.parent).stdout.strip(), "edits": {}}
    for kind, (old, new) in EDITS.items():
        for code in codes.values():  # warm git's and the OS's caches, and each worktree's private index
            edit(code, cwd, stop.fresh(store, "warm"), old, new)
        samples, said = {k: [] for k in codes}, {}
        for r in range(ROUNDS):
            for k in list(codes)[::1 if r % 2 == 0 else -1]:
                ms, said[k] = edit(codes[k], cwd, stop.fresh(store, k), old, new)
                samples[k].append(ms)
            assert bool(said["with"]) == (kind == "warns") and said["with"] == said["without"], said
        result["edits"][kind] = {k: {"n": len(xs), "median_ms": round(statistics.median(xs), 1),
                                     "min_ms": round(min(xs), 1), "max_ms": round(max(xs), 1)}
                                 for k, xs in samples.items()}
        print(kind, json.dumps(result["edits"][kind]), flush=True)
    (BENCH / "results" / "warn-cost.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
