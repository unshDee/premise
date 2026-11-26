"""Two real Claude Code sessions change the same function on two branches, with Premise's hooks on.

    .venv/bin/python bench/live_overlap.py        # costs money: `claude -p` (Sonnet) three times

Both tasks edit convert_weights() in the demo fixture's kernels.py, a few lines apart, and
nothing is merged. B starts `--stagger` seconds before A. A's edit comes second, so A should
get the notice right after it (the hook adds it next to the tool result; the saved transcript
does not hold that text, so the graph's OVERLAPS relationship is the record of it). B is asked
a second question, and hears at the end of that turn. The script then commits both branches,
merges both into main as a person would, and runs the merged function.

Kept in bench/results/live-overlap/: the transcripts as plain text and report.txt.

ponytail: one run, no retries, no judge. Read the transcripts; the agents are not scripted.
"""
import argparse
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
from premise.demo import commit, git, new_repo, worktree  # noqa: E402

PROMPTS = {
    "a": "In kernels.py, make convert_weights() clamp every packed weight to the signed 8-bit range, "
         "-127 to 127, right after the weights are rounded.",
    "b": "In kernels.py, add a 4-bit activation path to convert_weights(): when input_dtype is 'int4', "
         "shift the packed values into the unsigned 4-bit range with a new repack_int4() that adds 8 to each value.",
}
TOLD = """
MATCH (e:ToolCall)-[o:OVERLAPS]->(v:SymbolVersion)
RETURN e.branch AS told_branch, e.id AS edit, o.branch AS other_branch, o.verdict AS verdict, v.name AS function
ORDER BY o.told
"""
RUN_CODE = ("import kernels; print(kernels.convert_weights('cpu', [0.5, 100.0, -100.0], 0.5, 'int4')); "
            "print(kernels.convert_weights('cpu', [0.5, 100.0, -100.0], 0.5, 'int8'))")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stagger", type=float, default=25, help="seconds B starts before A")
    ap.add_argument("--model", default="sonnet")
    args = ap.parse_args()

    run = ROOT / "bench" / "run" / "live-overlap"
    shutil.rmtree(run, ignore_errors=True)
    repo, _ = new_repo(run)
    (repo / ".claude").mkdir()
    shutil.copy(ROOT / "hooks" / "settings.example.json", repo / ".claude" / "settings.json")
    (repo / ".gitignore").write_text(".premise/\n.venv\n__pycache__/\n")
    (repo / ".venv").symlink_to(ROOT / ".venv")
    commit(repo, "premise hooks")
    wt = {x: worktree(repo, x) for x in "ab"}

    b = live.claude(wt["b"], run / "b-1.jsonl", PROMPTS["b"], args.model)
    time.sleep(args.stagger)
    a = live.claude(wt["a"], run / "a-1.jsonl", PROMPTS["a"], args.model)
    a.wait(), b.wait()
    first = {x: live.result(run / f"{x}-1.jsonl") for x in "ab"}
    live.claude(wt["b"], run / "b-2.jsonl", live.FOLLOW_UP, args.model, resume=first["b"]["session_id"]).wait()
    second = live.result(run / "b-2.jsonl")

    conn = relate.connect(str(repo / ".premise" / "store"), read_only=True)
    told = [dict(r) for r in conn.execute(TOLD, {})]
    conn.close()
    check = subprocess.run([str(ROOT / ".venv/bin/python"), "-m", "premise"], cwd=wt["a"], capture_output=True, text=True)

    for x in "ab":   # what a person does next
        commit(wt[x], f"agent {x}")
    merges = [git("merge", "--no-edit", x, cwd=repo).returncode for x in "ab"]
    ran = subprocess.run([sys.executable, "-c", RUN_CODE], cwd=repo, capture_output=True, text=True)

    keep = ROOT / "bench" / "results" / "live-overlap"
    keep.mkdir(parents=True, exist_ok=True)
    for f in sorted(run.glob("*.jsonl")):
        (keep / f"{f.stem}.txt").write_text(live.trim(f, run))
    cost = sum(r.get("total_cost_usd") or 0 for r in (*first.values(), second))
    out = ["what the graph says each agent was told (OVERLAPS):", *(f"  {r}" for r in told), "",
           "premise check on branch a, before any merge:", check.stdout.strip().replace(str(run), "."), "",
           f"git merge a, git merge b into main: exit codes {merges}",
           f"merged convert_weights(), run on int4 then int8 (exit {ran.returncode}):",
           (ran.stdout + ran.stderr).strip().replace(str(run), "."), "",
           "kernels.py on main after both merges:", (repo / "kernels.py").read_text()]
    (keep / "report.txt").write_text("\n".join(out) + "\n")
    print(f"{run}\ncost ${cost:.2f}\n" + "\n".join(out))


if __name__ == "__main__":
    main()
