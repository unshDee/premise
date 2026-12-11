"""Checks for `premise pairs` on throwaway repositories. Run: uv run python bench/pairs_check.py

Each case builds a repository in a temp directory with branches from one base, runs `premise pairs` there as a
user would, and checks the exit status, the report and the JSON. The last case runs it on the demo's repository
(premise demo), before branch a is merged.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from premise import demo  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="pairs-check-"))
BASE = {"mod.py": "def f(a, x):\n    return a + x\n\n\ndef g(a):\n    return a\n",
        "use.py": "from mod import g\n\n\ndef h():\n    return g(1)\n"}


def repo_with(name, branches, files=BASE):
    """A repository at TMP/name/repo whose main holds `files`, and one worktree per branch: {branch: {path: text}}."""
    repo, _ = demo.new_repo(TMP / name, files)
    for b, change in branches.items():
        wt = demo.worktree(repo, b)
        for path, text in change.items():
            (wt / path).write_text(text)
        demo.commit(wt, f"{b}: change")
    return repo


def pairs(repo, *args):
    """(exit status, stdout) of `premise pairs` run in `repo`."""
    r = subprocess.run([sys.executable, "-m", "premise", "pairs", *args], cwd=repo, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(ROOT), "COLUMNS": "110", "NO_COLOR": "1"})
    assert r.returncode in (0, 1), r.stderr
    return r.returncode, r.stdout


def state(repo):
    """Everything `premise pairs` must leave as it was in the user's repository."""
    g = lambda *a: demo.git(*a, cwd=repo).stdout
    return {"status": g("status", "--porcelain"), "branch": g("branch", "--show-current"), "staged": g("diff", "--cached"),
            "refs": g("for-each-ref", "--format=%(refname) %(objectname)"), "worktrees": g("worktree", "list", "--porcelain"),
            "config": (repo / ".git" / "config").read_bytes(),
            "temp": sorted(p.name for p in Path(tempfile.gettempdir()).glob("premise-pairs-*"))}


# 1. a removes a parameter of f, b adds a call passing it and a function that calls that one, c adds an unrelated
# function: one pair, (a, b), and the code built on b's call is listed.
repo = repo_with("one", {
    "a": {"mod.py": BASE["mod.py"].replace("def f(a, x):\n    return a + x", "def f(a):\n    return a")},
    "b": {"report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, x=2)\n\n\ndef summary(n):\n    return total(n) + 1\n"},
    "c": {"extra.py": "def unrelated(n):\n    return n * 2\n"}})
(repo / "notes.txt").write_text("uncommitted\n")                     # 5: a dirty working tree and index stay as they are
(repo / "use.py").write_text(BASE["use.py"] + "# staged\n")
demo.git("add", "use.py", cwd=repo)
(repo.parent / "wt-a" / "scratch.py").write_text("x = 1\n")         # and a dirty agent worktree
before = state(repo)
code, out = pairs(repo)
after = state(repo)
print(out)
assert code == 1, out
assert "✗ a and b merge without a conflict" in out and "f() in mod.py changed on a" in out, out
assert "report.py line 5" in out and "f(n, x=2)" in out and "update the call to fit def f(a):" in out, out
assert "Reached from:" in out and "report.py  summary() → total() → old f()" in out, out
assert "in 1 of them, other code is built on the broken call" in " ".join(out.split()), out
assert " c " not in out and "and c" not in out and "c and" not in out, out
code, js = pairs(repo, "--json")
r = json.loads(js)
assert code == 1 and [(p["a"], p["b"], p["verdict"]) for p in r["pairs"]] == [("a", "b", "breaks")], r["pairs"]
assert {b["name"] for b in r["branches"]} == {"a", "b", "c"}, r["branches"]
c = r["pairs"][0]["calls"][0]
assert (c["function"], c["file"], c["line"], c["premise_check"], c["independent"]) == \
    ("mod.py#f", "report.py", 5, "does not fit", "does not fit"), c
assert c["reached_from"] == [{"file": "report.py", "chain": ["report.py#summary", "report.py#total", "mod.py#f"]}], c
# 5. untouched: refs, current branch, status, index, worktrees, config, and no temp directory left behind
assert before == after, {k: (before[k], after[k]) for k in before if before[k] != after[k]}
assert state(repo) == before
# 6. the documented JSON shape
assert set(r) == {"source", "repository", "base", "base_commit", "branches", "pairs", "both_changed", "counts", "not_read"}, r.keys()
assert set(r["pairs"][0]) == {"a", "b", "verdict", "merges_cleanly", "premise_check_exit", "calls"}
assert set(c) == {"function", "change", "was", "now", "file", "line", "call", "verdict", "premise_check",
                  "premise_check_detail", "independent", "detail", "reached_from"}, c.keys()
assert set(r["counts"]) == {"branches", "pairs_checked", "breaks", "breaks_reached", "conflicts", "cannot_tell", "fits", "both_changed"}
assert r["counts"]["breaks"] == 1 and r["counts"]["breaks_reached"] == 1 and r["counts"]["branches"] == 3 and r["source"] == "local"
# --branch names the branches; a and c alone: no pair
code, js = pairs(repo, "--json", "--branch", "a", "--branch", "c")
assert code == 0 and json.loads(js)["pairs"] == [], js

# 2. a renames f, b adds a call to the old name.
repo = repo_with("rename", {
    "a": {"mod.py": BASE["mod.py"].replace("def f(", "def f2(")},
    "b": {"report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, 2)\n"}})
code, out = pairs(repo)
assert code == 1 and "f() in mod.py was removed on a" in out and "f(n, 2)" in out, out

# 3. a adds a parameter with a default, b calls the old way: no pair.
repo = repo_with("default", {
    "a": {"mod.py": BASE["mod.py"].replace("def f(a, x):", "def f(a, x, y=0):")},
    "b": {"report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, 2)\n"}})
code, js = pairs(repo, "--json")
assert code == 0 and json.loads(js)["pairs"] == [], js

# 4. a and b change the same line, so git conflicts: counted as a conflict, not a break.
repo = repo_with("conflict", {
    "a": {"mod.py": BASE["mod.py"].replace("def f(a, x):\n    return a + x", "def f(a):\n    return a")},
    "b": {"mod.py": BASE["mod.py"].replace("def f(a, x):\n    return a + x", "def f(a, x):\n    return x + a"),
          "report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, x=2)\n"}})
code, js = pairs(repo, "--json")
r = json.loads(js)
assert code == 0 and [(p["a"], p["b"], p["verdict"]) for p in r["pairs"]] == [("a", "b", "conflicts")], r["pairs"]
assert r["counts"]["conflicts"] == 1 and r["counts"]["breaks"] == 0, r["counts"]
assert r["both_changed"] == [{"a": "a", "b": "b", "function": "mod.py#f", "merges_cleanly": False}], r["both_changed"]
code, out = pairs(repo)
assert "1 conflicts in git" in out and "✗" not in out, out

# 7. the demo's repository before a is merged: a removed convert_weights' input_dtype, b still passes it.
paths = demo.build(TMP / "demo" / "run")  # merges a into main last; the base before that is where a and b forked
start = demo.git("merge-base", "a", "b", cwd=paths["repo"]).stdout.strip()
code, js = pairs(paths["repo"], "--json", "--base", start, "--branch", "a", "--branch", "b", "--branch", "c")
r = json.loads(js)
assert code == 1 and [(p["a"], p["b"], p["verdict"]) for p in r["pairs"]] == [("a", "b", "breaks")], r["pairs"]
assert {c["file"] for c in r["pairs"][0]["calls"]} == {"cpu.py", "width_log.py", "test_cpu.py"}, r["pairs"][0]["calls"]
assert {c["function"] for c in r["pairs"][0]["calls"]} == {"kernels.py#convert_weights"}

# usage and environment errors exit 2
r = subprocess.run([sys.executable, "-m", "premise", "pairs", "--base", "nosuch"], cwd=paths["repo"], capture_output=True,
                   text=True, env={**os.environ, "PYTHONPATH": str(ROOT)})
assert r.returncode == 2 and "nosuch" in r.stderr, r.stderr
r = subprocess.run([sys.executable, "-m", "premise", "pairs"], cwd=TMP, capture_output=True, text=True,
                   env={**os.environ, "PYTHONPATH": str(ROOT)})
assert r.returncode == 2 and "not in a git repository" in r.stderr, r.stderr

print("pairs checks passed")
