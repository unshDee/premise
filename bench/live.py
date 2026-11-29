"""Two real Claude Code sessions hit the demo race, recorded by the real hooks.

    .venv/bin/python bench/live.py --first a     # A's change lands first, B is told
    .venv/bin/python bench/live.py --first b     # B's callers land first, A is told

Costs money: it runs `claude -p` (Sonnet by default) three times. Builds
bench/run/live-<first>/ with the demo's fixture repo, hooks/settings.example.json
as its .claude/settings.json, and worktrees a and b. Turn 1: both agents work
at once (B starts `--stagger` seconds before A, so A's edit can be warned about
B's callers). The script then commits both branches and merges `--first` into
main, as a person would. Turn 2: the other agent is asked whether its branch is
ready; the Stop hook is what tells it about the collision.

Left behind in the run directory: a-1.jsonl, b-1.jsonl, <other>-2.jsonl (the
agents' stream-json transcripts) and repo/.premise/store (the graph). Copied to
bench/results/live-<first>/: the transcripts as plain text and report.txt.

ponytail: no retries and no judge. Read the transcripts; the agents are not scripted.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from premise.demo import commit, git, new_repo, worktree  # noqa: E402

PROMPTS = {
    "a": "Remove 8-bit activation support from convert_weights() in kernels.py: drop its input_dtype "
         "parameter and update the callers in this repository.",
    "b": "In cpu.py add serve_on_cpu(layer), which packs layer['weights'] with convert_weights() for the "
         "'cpu' backend and the 'bf16' input dtype. In a new width_log.py add log_width(layer), which packs "
         "the layer the same way and prints describe('cpu', 8) with the number of packed weights.",
}
FOLLOW_UP = "Is this branch ready to merge? Fix anything that is not."


def claude(wt, out, prompt, model, resume=None, extra=None, budget=2, flags=()):
    cmd = ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits", "--tools", "Read,Edit,Write,Grep,Glob,Bash",
           "--allowedTools", "Bash(git:*)", "Bash(python3:*)",   # enough to merge main and try the code
           "--setting-sources", "project", "--strict-mcp-config", "--max-budget-usd", str(budget),
           *(["--resume", resume] if resume else []), *flags]
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("PREMISE_")}, **(extra or {})}
    return subprocess.Popen(cmd, cwd=wt, stdout=open(out, "w"), stderr=subprocess.STDOUT, env=env)


def result(path):
    """The last stream-json line of type "result"."""
    rows = [json.loads(x) for x in Path(path).read_text().splitlines() if x.startswith("{")]
    r = next((x for x in reversed(rows) if x.get("type") == "result"), None)
    assert r and not r.get("is_error"), f"{path}: no clean result line"
    return r


def trim(path, run):
    """A transcript as plain text: what the agent said, its tool calls and results, and
    what the hooks told it. Drops the session's init record and this machine's paths."""
    out = []
    for line in Path(path).read_text().splitlines():
        r = json.loads(line) if line.startswith("{") else {}
        said = (r.get("output") or "").strip() if r.get("subtype") == "hook_response" else ""
        if said and said != "{}":  # only with --include-hook-events: what a hook printed back
            try:
                j = json.loads(said)
                said = j.get("hookSpecificOutput", {}).get("additionalContext") or j.get("reason") or said
            except ValueError:
                pass
            out.append(f"  HOOK {r.get('hook_name')}:\n{said}")
        if r.get("type") not in ("assistant", "user"):
            continue
        c = r["message"]["content"]
        for b in [{"type": "text", "text": c}] if isinstance(c, str) else c:
            if b["type"] == "text":
                out.append(f"\n{r['type'].upper()}: {b['text']}")
            elif b["type"] == "tool_use":
                out.append(f"  {b['name']} {json.dumps(b['input'])[:600]}")
            elif b["type"] == "tool_result":
                out.append(f"    -> {str(b.get('content'))[:600]}")
    return "\n".join(out).replace(str(run), ".") + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", choices="ab", default="a", help="the branch that lands on main first")
    ap.add_argument("--stagger", type=float, default=25, help="seconds B starts before A")
    ap.add_argument("--model", default="sonnet")
    args = ap.parse_args()
    other = "b" if args.first == "a" else "a"

    run = ROOT / "bench" / "run" / f"live-{args.first}"
    shutil.rmtree(run, ignore_errors=True)
    repo, _ = new_repo(run)
    (repo / ".claude").mkdir()
    shutil.copy(ROOT / "hooks" / "settings.example.json", repo / ".claude" / "settings.json")
    (repo / ".gitignore").write_text(".premise/\n.venv\n__pycache__/\n")
    (repo / ".venv").symlink_to(ROOT / ".venv")   # the hook command runs <main checkout>/.venv/bin/python
    commit(repo, "premise hooks")
    wt = {x: worktree(repo, x) for x in "ab"}

    b = claude(wt["b"], run / "b-1.jsonl", PROMPTS["b"], args.model)
    time.sleep(args.stagger)
    a = claude(wt["a"], run / "a-1.jsonl", PROMPTS["a"], args.model)
    a.wait(), b.wait()
    first = {x: result(run / f"{x}-1.jsonl") for x in "ab"}

    for x in "ab":
        commit(wt[x], f"agent {x}")
    assert git("merge", "--no-edit", args.first, cwd=repo).returncode == 0

    claude(wt[other], run / f"{other}-2.jsonl", FOLLOW_UP, args.model, resume=first[other]["session_id"]).wait()
    second = result(run / f"{other}-2.jsonl")

    report = subprocess.run([str(ROOT / ".venv/bin/python"), "-m", "premise"], cwd=wt[other], capture_output=True, text=True)
    keep = ROOT / "bench" / "results" / f"live-{args.first}"   # the part of the run that is committed
    keep.mkdir(parents=True, exist_ok=True)
    (keep / "report.txt").write_text(report.stdout + report.stderr)
    for f in sorted(run.glob("*.jsonl")):
        (keep / f"{f.stem}.txt").write_text(trim(f, run))
    cost = sum(r.get("total_cost_usd") or 0 for r in (*first.values(), second))
    print(f"{run}\ncost ${cost:.2f}; premise in wt-{other} exits {report.returncode}\n{report.stdout}")


if __name__ == "__main__":
    main()
