"""Two real Claude Code sessions on two separate clones, joined only by a shared graph.

    .venv/bin/python bench/live_team.py        # needs the `relate` CLI; costs about a dollar

Each clone stands for one machine: its own checkout, its own .premise/store. Nothing is
merged and neither clone fetches the other's branch. A shared Relate store is served on
loopback and both sessions run with PREMISE_TEAM set, so each end-of-turn hook pushes its
store there and asks about its branch. Turn 1: both agents work (B starts `--stagger`
seconds before A). Turn 2: B is asked whether its branch is ready. Then the script, as a
person would, commits both branches, merges both into main and runs the merged code.

Left in bench/run/live-team/: the transcripts, both stores and the shared store. Copied to
bench/results/live-team/: the transcripts as plain text, the merge result, what the shared
graph answers for each branch.

ponytail: one run, no retries, no judge. Read the transcripts; the agents are not scripted.
"""
import argparse
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))
import live  # noqa: E402
from premise import team  # noqa: E402
from premise.demo import commit, git, new_repo  # noqa: E402

RUN_CODE = "import cpu, width_log; layer = {'weights': [0.5, 1.0], 'scale': 0.5, 'bits': 8}; print(cpu.serve_on_cpu(layer)); width_log.log_width(layer)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stagger", type=float, default=25, help="seconds B starts before A")
    ap.add_argument("--model", default="sonnet")
    args = ap.parse_args()

    run = ROOT / "bench" / "run" / "live-team"
    shutil.rmtree(run, ignore_errors=True)
    repo, _ = new_repo(run)
    (repo / ".claude").mkdir()
    shutil.copy(ROOT / "hooks" / "settings.example.json", repo / ".claude" / "settings.json")
    (repo / ".gitignore").write_text(".premise/\n.venv\n__pycache__/\n")
    commit(repo, "premise hooks")
    clone = {}
    for x in "ab":   # one clone per machine, each on its own branch
        clone[x] = run / f"machine-{x}"
        assert git("clone", "-q", str(repo), str(clone[x]), cwd=run).returncode == 0
        git("checkout", "-q", "-b", x, cwd=clone[x])
        (clone[x] / ".venv").symlink_to(ROOT / ".venv")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(["relate", "serve", "-d", str(run / "shared"), "--http", str(port), "--auth", "none"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def claude(x, turn, prompt, resume=None):
            return live.claude(clone[x], run / f"{x}-{turn}.jsonl", prompt, args.model, resume, {"PREMISE_TEAM": url})

        b = claude("b", 1, live.PROMPTS["b"])
        time.sleep(args.stagger)
        a = claude("a", 1, live.PROMPTS["a"])
        a.wait(), b.wait()
        first = {x: live.result(run / f"{x}-1.jsonl") for x in "ab"}
        claude("b", 2, live.FOLLOW_UP, resume=first["b"]["session_id"]).wait()
        second = live.result(run / "b-2.jsonl")
        answers = {x: team.team(clone[x] / ".premise" / "store", url, x) for x in "ab"}
    finally:
        server.terminate()
        server.wait()

    for x in "ab":   # what a person does next: commit, bring both branches together, run the code
        commit(clone[x], f"agent {x}")
        git("fetch", "-q", str(clone[x]), f"{x}:{x}", cwd=repo)
    merges = [git("merge", "--no-edit", x, cwd=repo).returncode for x in "ab"]
    ran = subprocess.run([sys.executable, "-c", RUN_CODE], cwd=repo, capture_output=True, text=True)

    keep = ROOT / "bench" / "results" / "live-team"
    keep.mkdir(parents=True, exist_ok=True)
    for f in sorted(run.glob("*.jsonl")):
        (keep / f"{f.stem}.txt").write_text(live.trim(f, run))
    cost = sum(r.get("total_cost_usd") or 0 for r in (*first.values(), second))
    out = [f"git merge a, git merge b into main: exit codes {merges}",
           f"merged code: exit {ran.returncode}", (ran.stdout + ran.stderr).strip().replace(str(run), "."), "",
           "premise team, asked for each branch after the run:"]
    for x in "ab":
        out += [f"[{x}]", team.render(answers[x], x)]
    (keep / "report.txt").write_text("\n".join(out) + "\n")
    print(f"{run}\ncost ${cost:.2f}\n" + "\n".join(out))


if __name__ == "__main__":
    main()
