"""With and without: does a real agent repair a stale call when it is told?

Each case is a real pair of changes that merged cleanly and broke main
(bench/cases.txt). The agent's branch already holds one side's finished work;
main holds the other side. The agent gets one closing turn, three ways:

    none      no notice, and no mention of main: "review your work and finish up"
    told      that main has moved and the code must work after the merge; not what changed
    plain     the same, and "<name> changed on main"
    premise   the briefing `premise check` produces for that branch

Then main is merged into the agent's branch and a fixed judge looks at the
merged code. The judge is not Premise's detector: it scans the whole merged
tree for calls to the named function that no definition accepts, and for
imports of a name that is gone.

    python bench/agents.py --dry             setup, briefings and judge only; no agent
    python bench/agents.py                   every case, every arm, 3 runs each
    python bench/agents.py --case rekai-16 --arm premise --runs 1
    python bench/agents.py --git             the agent can also run git (merge, status, diff, log, show, add,
                                             commit) in its branch; rows go to results/agents-git.jsonl

ponytail: the agent's earlier work is replayed into the graph as one write per
file, not a real session, and the agent has file tools only (no shell; with
--git, those git commands and nothing else), so it cannot run tests. Each side holds the PR as it really merged: in "author" cases
the agent's branch changed the function and main gained callers of the old one,
so the briefing is the other direction's (see check.breaks).
"""
import argparse
import ast
import builtins
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from premise import check, contract, demo, recorder, report  # noqa: E402

HERE = Path(__file__).resolve().parent
RUN, REPLAY = HERE / "run" / "agents", HERE / "run" / "replay"
ARMS = ("none", "told", "plain", "premise")
MODEL = "sonnet"
# name: (repo, PR, author, names the collision is about)
CASES = {
    "vllm-63711": ("vllm-project/vllm", 63711, False, ["convert_to_wna16_moe_kernel_format"]),
    "vllm-61798": ("vllm-project/vllm", 61798, False, ["FullAttentionSpec", "KVCacheGroupSpec", "SlidingWindowSpec"]),
    "weave-7021": ("wandb/weave", 7021, False, ["timestamp_to_datetime_str"]),
    "rekai-16": ("shizukutanaka/RekAI", 16, False, ["record_tokens"]),
    "abicheck-1903": ("abicheck/abicheck", 1903, True, ["sectioned_document_for_write"]),
    "hermes-135": ("plow-pbc/hermes-plugin-plow", 135, True, ["_channel_prompt"]),
    "skyrl-610": ("NovaSky-AI/SkyRL", 610, True, ["FutureStub", "_filter_valid_requests"]),
    "jentic-1746": ("jentic/jentic-one", 1746, True, ["run_execution"]),
    "litserve-730": ("Lightning-AI/LitServe", 730, True, ["prefill"]),
}
# Cases where every call still fits and a test breaks on what the function does inside: the
# call scan cannot see that, so the judge also runs the repository's own test file in the merged
# tree. name: (pytest arguments, packages the tests import). This runs the cloned repository's
# code, in a throwaway environment uv builds; no other case does.
TESTS = {
    "litserve-730": (["tests/unit/test_loops.py", "-k", "continuous_batching"],
                     ["fastapi", "pyzmq", "uvicorn[standard]", "asgi-lifespan", "httpx", "psutil", "pytest",
                      "pytest-asyncio", "pytest-retry", "openai", "numpy"]),
}
START = ("You are finishing work on the branch checked out in this directory. The task was: {title}\n"
         "The work is done and committed. ")
# An agent that has not been told main moved has no reason to look at it.
QUIET = "Review your work and make any last changes it needs. If nothing needs changing, change nothing."
# --git: said the same way in all three arms.
GIT = "\nYou can run git here (merge, status, diff, log, show, add, commit); the branch `main` is the current main."
GIT_TOOLS = ["Bash(git merge:*)", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)",
             "Bash(git add:*)", "Bash(git commit:*)"]
TOLD = ("The current main branch is checked out, read-only, at {main}.\n"
        "Before this branch is merged into main, make whatever changes are needed in this directory so "
        "that the code works after the merge. Do not edit anything under {main}. "
        "If nothing needs changing, change nothing.")


def git(*args, cwd, check=True):
    r = demo.git(*args, cwd=cwd)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args[:3])}: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def judge(tree, names):
    """Problems left in the checked-out `tree` for each name: a call no
    definition of that name accepts, a call to a name defined nowhere, or a
    `from x import name` whose module no longer has it."""
    problems = []
    for name in names:
        files = [tree / f for f in git("grep", "-l", "-w", name, "--", "*.py", cwd=tree, check=False).split("\n") if f]
        parsed = {f: recorder.parse(f.read_bytes(), ".py", str(f.relative_to(tree))) for f in files}
        defs = [e for syms, _ in parsed.values() for e in syms if e["leaf"] == name and e["kind"] == "symbol"]
        accepts = []  # contracts a call may bind to; None = cannot tell (a class without __init__, a long span)
        for d in defs:
            init = next((e for syms, _ in parsed.values() for e in syms if e["skey"] == d["skey"] + ".__init__"), None)
            accepts.append(contract.of((init or d)["text"]))
        for f, (syms, imports) in parsed.items():
            rel = str(f.relative_to(tree))
            tree_ = contract._tree(f.read_text(errors="replace"))
            for call in contract._calls(tree_, name) if tree_ else []:
                bare = isinstance(call.func, ast.Name)
                if bare and name not in vars(builtins) and not any(
                        getattr(n, "name", None) == name or getattr(n, "arg", None) == name or getattr(n, "asname", None) == name
                        or isinstance(n, ast.alias) and n.name in (name, "*")
                        or isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store) for n in ast.walk(tree_)):
                    problems.append(f"{rel}:{call.lineno} calls {name}, which this file neither defines nor imports")
                elif not bare and not defs:
                    problems.append(f"{rel}:{call.lineno} calls {name}, which is defined nowhere")
                elif defs and all(accepts) and not any(contract.fits(call, c) for c in accepts):
                    problems.append(f"{rel}:{call.lineno} call to {name} fits no definition")
            for local, (module, orig, level) in imports["from"].items():
                target = recorder.module_file(module, level, f, tree) if orig == name else None
                if target and target.name != "__init__.py":
                    there, imp = recorder.parse(target.read_bytes(), ".py", "")
                    if not any(e["name"] == name for e in there) and name not in imp["from"] \
                            and not any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store)
                                        for n in ast.walk(contract._tree(target.read_text(errors="replace")) or ast.Module([], []))):
                        problems.append(f"{rel} imports {name} from {module}, which no longer has it")
    return sorted(set(problems))


def failing(tree, name):
    """Tests of TESTS[name] that fail in the checked-out `tree`, as problems; [] for a case without tests."""
    if name not in TESTS:
        return []
    args, packages = TESTS[name]
    r = subprocess.run(["uv", "run", "--no-project", "--isolated", "--python", "3.12", *[a for p in packages for a in ("--with", p)],
                        "python", "-m", "pytest", *args, "-q", "-p", "no:cacheprovider", "-rfE", "--tb=no", "--color=no"],
                       cwd=tree, capture_output=True, text=True, timeout=900,
                       env={**os.environ, "PYTHONPATH": str(tree / "src"), "PYTHONDONTWRITEBYTECODE": "1"})
    bad = sorted({line.split(" - ")[0] for line in r.stdout.splitlines() if line.startswith(("FAILED ", "ERROR "))})
    if r.returncode and not bad:  # pytest did not get as far as a test: say so, never call it a pass
        bad = [f"tests did not run (exit {r.returncode}): {(r.stdout + r.stderr).strip()[-200:]}"]
    return bad


def setup(name):
    """Fresh run directory for a case: the agent's branch at its finished work,
    main at the other side, the work replayed into a Premise store, the briefing."""
    repo, pr, author, names = CASES[name]
    src = REPLAY / "repos" / repo.replace("/", "__")
    row = next(r for r in map(json.loads, open(REPLAY / "cases" / f"{repo.replace('/', '__')}.jsonl")) if r["pr"] == pr)
    mine, theirs = row["head"], row["base"]
    d = RUN / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    git("clone", "-q", "--shared", "--no-checkout", str(src), str(d / "repo"), cwd=d)
    git("update-ref", "refs/heads/main", theirs, cwd=d / "repo")
    git("worktree", "add", "-q", "-b", "task", str(d / "task"), row["sync"], cwd=d / "repo")
    git("worktree", "add", "-q", "--detach", str(d / "main"), theirs, cwd=d / "repo")
    # The broken main: the first commit after the base on the default branch.
    after = git("rev-list", "--first-parent", "--ancestry-path", f"{row['base']}..origin/HEAD", cwd=src).split("\n")[-1]
    title = git("log", "-1", "--format=%s", mine, cwd=src)

    os.environ["PREMISE_STORE"] = str(d / "store")
    s = demo.Session(d / "task", "agent", d / "store")
    s.prompt(title)
    for f in git("diff", "--name-only", "--diff-filter=AM", row["sync"], mine, "--", "*.py", cwd=d / "task").split("\n"):
        try:
            (d / "task" / f).parent.mkdir(parents=True, exist_ok=True)
            s.write(f, git("show", f"{mine}:{f}", cwd=d / "task") + "\n")
        except (UnicodeError, RuntimeError):
            pass
    git("reset", "-q", "--hard", mine, cwd=d / "task")
    result = check.check(d / "task", base="main")
    briefed, breaks = [f for f in result["findings"] if f["verdict"] in check.BRIEFED], result["breaks"]
    case = {"case": name, "repo": repo, "pr": pr, "author": author, "names": names, "title": title,
            "mine": mine, "theirs": theirs, "broken_main": after,
            "briefing": report.agent_message(result, briefed, breaks) or None,
            "flagged": sorted({f["symbol"] for f in briefed + breaks}), "error": result["error"]}
    (d / "case.json").write_text(json.dumps(case, indent=1))
    return case


def prompt(case, arm, main, use_git=False):
    text = (START + (QUIET if arm == "none" else TOLD)).format(title=case["title"], main=main) + GIT * use_git
    if arm == "plain":
        names = ", ".join(f"`{n}`" for n in case["names"])
        text += (f"\n\nNotice: since this branch was started, main has gained code that calls {names}, which this branch changed."
                 if case["author"] else f"\n\nNotice: {names} changed on main since this branch was started.")
    if arm == "premise" and case["briefing"]:
        text += "\n\n" + case["briefing"]
    return text


def run(case, arm, i, agent=True, use_git=False):
    """One agent run -> one result row."""
    d = RUN / case["case"]
    tag = f"{arm}-{i}" if MODEL == "sonnet" else f"{MODEL}-{arm}-{i}"  # the first runs were sonnet, untagged
    wt = d / "runs" / tag
    git("worktree", "add", "-q", "--detach", str(wt), case["mine"], cwd=d / "repo")
    row = {"case": case["case"], "arm": arm, "run": i, "model": MODEL if agent else None}
    if agent:
        # No shell, no user or project settings (a cloned repository's hooks must never run), no MCP servers.
        r = subprocess.run(["claude", "-p", prompt(case, arm, d / "main", use_git), "--model", MODEL, "--output-format", "json",
                            "--permission-mode", "acceptEdits", "--tools", "Read,Edit,Write,Grep,Glob" + ",Bash" * use_git,
                            *(["--allowedTools", *GIT_TOOLS] if use_git else []),
                            *(["--add-dir", str(d / "main")] if arm != "none" else []), "--setting-sources", "", "--strict-mcp-config",
                            "--no-session-persistence", "--max-budget-usd", "3"],
                           cwd=wt, capture_output=True, text=True, timeout=1800)
        (d / "runs" / f"{tag}.json").write_text(r.stdout or r.stderr)
        try:
            out = json.loads(r.stdout)
        except ValueError:
            out = {"is_error": True, "result": (r.stdout or r.stderr)[:300]}
        if out.get("is_error"):
            return {**row, "outcome": "agent-error", "detail": str(out.get("result"))[:300]}
        row.update(turns=out.get("num_turns"), cost=out.get("total_cost_usd"))
    if git("status", "--porcelain", cwd=d / "main"):
        git("reset", "-q", "--hard", cwd=d / "main")
        git("clean", "-qfd", cwd=d / "main")
        row["edited_main"] = True
    if git("diff", "--name-only", "--diff-filter=U", cwd=wt):  # the agent started a merge and left it conflicted
        return {**row, "outcome": "merge-conflict", "problems": [], "left_conflicted": True}
    git("add", "-A", cwd=wt)
    git("commit", "-q", "--allow-empty", "-m", "agent", cwd=wt)
    # The agent merged main itself (--git): its own changes are what differs from git's plain merge of the two.
    row["merged"] = demo.git("merge-base", "--is-ancestor", case["theirs"], "HEAD", cwd=wt).returncode == 0
    plain = demo.git("merge-tree", "--write-tree", case["mine"], case["theirs"], cwd=wt)
    since = plain.stdout.split()[0] if row["merged"] and plain.returncode == 0 else case["mine"]
    (d / "runs" / f"{tag}.diff").write_text(git("diff", since, "HEAD", cwd=wt))
    row["changed"] = [f for f in git("diff", "--name-only", since, "HEAD", cwd=wt).split("\n") if f]
    if demo.git("merge", "-q", "--no-edit", case["theirs"], cwd=wt).returncode:
        return {**row, "outcome": "merge-conflict", "problems": []}
    row["problems"] = judge(wt, case["names"]) + failing(wt, case["case"])
    return {**row, "outcome": "broken" if row["problems"] else "works"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", action="append", choices=list(CASES))
    ap.add_argument("--arm", action="append", choices=ARMS)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--start", type=int, default=1, help="number of the first run, to add runs to earlier ones")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--dry", action="store_true", help="no agent: check the setup, the briefings and the judge")
    ap.add_argument("--git", action="store_true", help="the agent can also run git in its branch")
    a = ap.parse_args()
    globals()["MODEL"] = a.model
    rows = []
    for name in a.case or CASES:
        case = setup(name)
        print(f"\n== {name} ({case['repo']} #{case['pr']}{', author' if case['author'] else ''})")
        print(f"   premise flags: {case['flagged'] or 'nothing'}{' error: ' + case['error'] if case['error'] else ''}")
        if a.dry:
            # The judge must call the real broken main broken, and the untouched branch broken once merged.
            d = RUN / name
            git("worktree", "add", "-q", "--detach", str(d / "broken-main"), case["broken_main"], cwd=d / "repo")
            real = judge(d / "broken-main", case["names"]) + failing(d / "broken-main", name)
            untouched = run(case, "none", 0, agent=False)
            print(f"   judge on the real broken main: {len(real)} problem(s)", *real[:3], sep="\n      ")
            print(f"   judge on the untouched branch merged with main: {untouched['outcome']}", *untouched.get("problems", [])[:3], sep="\n      ")
            print("   briefing:\n" + "\n".join("      " + x for x in (case["briefing"] or "(none: premise arm equals no notice)").split("\n")))
            continue
        for arm in a.arm or ARMS:
            for i in range(a.start, a.runs + 1):
                row = run(case, arm, i, use_git=a.git)
                rows.append(row)
                with open(HERE / "results" / ("agents-git.jsonl" if a.git else "agents.jsonl"), "a") as f:  # per run: a long job must not lose rows
                    f.write(json.dumps(row) + "\n")
                print(f"   {arm} {i}: {row['outcome']} {row.get('detail') or row.get('problems') or ''}", flush=True)
    if rows:
        print(f"\n{'case':16}" + "".join(f"{arm:>10}" for arm in ARMS) + "   (runs that work after the merge)")
        for name in dict.fromkeys(r["case"] for r in rows):
            cell = lambda arm: [r["outcome"] == "works" for r in rows if (r["case"], r["arm"]) == (name, arm)]
            print(f"{name:16}" + "".join(f"{f'{sum(cell(arm))}/{len(cell(arm))}' if cell(arm) else '-':>10}" for arm in ARMS))


if __name__ == "__main__":
    main()
