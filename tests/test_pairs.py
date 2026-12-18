"""`premise pairs` on throwaway repositories.

Each case builds a repository with branches from one base, runs `premise pairs` there as a user would, and checks the
exit status, the report and the JSON."""
import contextlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from premise import demo, pairs

from helpers import CALLER, PRICING, SIG, premise

FILES = {"mod.py": "def f(a, x):\n    return a + x\n\n\ndef g(a):\n    return a\n",
         "use.py": "from mod import g\n\n\ndef h():\n    return g(1)\n"}
DROP_X = FILES["mod.py"].replace("def f(a, x):\n    return a + x", "def f(a):\n    return a")


def repo_with(where, branches, files=FILES):
    """A repository at where/repo whose main holds `files`, and one worktree per branch: {branch: {path: text}}."""
    repo, _ = demo.new_repo(where, files)
    for b, change in branches.items():
        wt = demo.worktree(repo, b)
        for path, text in change.items():
            (wt / path).write_text(text)
        demo.commit(wt, f"{b}: change")
    return repo


def run_pairs(repo, *args):
    """(exit status, stdout) of `premise pairs` run in `repo`."""
    r = premise("pairs", *args, cwd=repo, env={**os.environ, "COLUMNS": "110", "NO_COLOR": "1"})
    assert r.returncode in (0, 1), r.stderr
    return r.returncode, r.stdout


def state(repo):
    """Everything `premise pairs` must leave as it was in the user's repository."""
    def g(*a):
        return demo.git(*a, cwd=repo).stdout
    return {"status": g("status", "--porcelain"), "branch": g("branch", "--show-current"), "staged": g("diff", "--cached"),
            "refs": g("for-each-ref", "--format=%(refname) %(objectname)"), "worktrees": g("worktree", "list", "--porcelain"),
            "config": (repo / ".git" / "config").read_bytes(),
            "temp": sorted(p.name for p in Path(tempfile.gettempdir()).glob("premise-pairs-*"))}


@pytest.fixture
def one(tmp_path):
    """a removes a parameter of f, b adds a call passing it and a function that calls that one, c adds an unrelated
    function: one pair, (a, b), and the code built on b's call is listed. The working tree and index are dirty, and so
    is an agent worktree."""
    repo = repo_with(tmp_path / "one", {
        "a": {"mod.py": DROP_X},
        "b": {"report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, x=2)\n\n\ndef summary(n):\n    return total(n) + 1\n"},
        "c": {"extra.py": "def unrelated(n):\n    return n * 2\n"}})
    (repo / "notes.txt").write_text("uncommitted\n")
    (repo / "use.py").write_text(FILES["use.py"] + "# staged\n")
    demo.git("add", "use.py", cwd=repo)
    (repo.parent / "wt-a" / "scratch.py").write_text("x = 1\n")
    return repo


def test_one_pair_report_and_repository_untouched(one):
    before = state(one)
    code, out = run_pairs(one)
    after = state(one)
    assert code == 1, out
    assert "✗ a and b merge without a conflict" in out and "f() in mod.py changed on a" in out, out
    assert "report.py line 5" in out and "f(n, x=2)" in out and "update the call to fit def f(a):" in out, out
    assert "Reached from:" in out and "report.py  summary() → total() → old f()" in out, out
    assert "in 1 of them, other code is built on the broken call" in " ".join(out.split()), out
    assert " c " not in out and "and c" not in out and "c and" not in out, out
    # untouched: refs, current branch, status, index, worktrees, config, and no temp directory left behind
    assert before == after, {k: (before[k], after[k]) for k in before if before[k] != after[k]}
    assert state(one) == before


def test_one_pair_json(one):
    code, js = run_pairs(one, "--json")
    r = json.loads(js)
    assert code == 1 and [(p["a"], p["b"], p["verdict"]) for p in r["pairs"]] == [("a", "b", "breaks")], r["pairs"]
    assert {b["name"] for b in r["branches"]} == {"a", "b", "c"}, r["branches"]
    c = r["pairs"][0]["calls"][0]
    assert (c["function"], c["file"], c["line"], c["premise_check"], c["independent"]) == \
        ("mod.py#f", "report.py", 5, "does not fit", "does not fit"), c
    assert c["reached_from"] == [{"file": "report.py", "chain": ["report.py#summary", "report.py#total", "mod.py#f"]}], c
    # the documented JSON shape
    assert set(r) == {"source", "repository", "base", "base_commit", "branches", "pairs", "both_changed", "counts", "not_read", "no_head"}, r.keys()
    assert set(r["pairs"][0]) == {"a", "b", "verdict", "merges_cleanly", "premise_check_exit", "calls"}
    assert set(c) == {"function", "change", "was", "now", "file", "line", "call", "verdict", "premise_check",
                      "premise_check_detail", "independent", "detail", "reached_from"}, c.keys()
    assert set(r["counts"]) == {"branches", "pairs_checked", "breaks", "breaks_reached", "conflicts", "cannot_tell", "fits", "both_changed"}
    assert r["counts"]["breaks"] == 1 and r["counts"]["breaks_reached"] == 1 and r["counts"]["branches"] == 3 and r["source"] == "local"


def test_branch_option_names_the_branches(one):
    """--branch names the branches; a and c alone: no pair."""
    code, js = run_pairs(one, "--json", "--branch", "a", "--branch", "c")
    assert code == 0 and json.loads(js)["pairs"] == [], js


def test_renamed_function(tmp_path):
    """a renames f, b adds a call to the old name."""
    repo = repo_with(tmp_path / "rename", {
        "a": {"mod.py": FILES["mod.py"].replace("def f(", "def f2(")},
        "b": {"report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, 2)\n"}})
    code, out = run_pairs(repo)
    assert code == 1 and "f() in mod.py was removed on a" in out and "f(n, 2)" in out, out


def test_new_param_with_default_is_no_pair(tmp_path):
    """a adds a parameter with a default, b calls the old way: no pair."""
    repo = repo_with(tmp_path / "default", {
        "a": {"mod.py": FILES["mod.py"].replace("def f(a, x):", "def f(a, x, y=0):")},
        "b": {"report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, 2)\n"}})
    code, js = run_pairs(repo, "--json")
    assert code == 0 and json.loads(js)["pairs"] == [], js


def test_same_line_is_a_conflict_not_a_break(tmp_path):
    """a and b change the same line, so git conflicts: counted as a conflict, not a break."""
    repo = repo_with(tmp_path / "conflict", {
        "a": {"mod.py": DROP_X},
        "b": {"mod.py": FILES["mod.py"].replace("def f(a, x):\n    return a + x", "def f(a, x):\n    return x + a"),
              "report.py": "from mod import f\n\n\ndef total(n):\n    return f(n, x=2)\n"}})
    code, js = run_pairs(repo, "--json")
    r = json.loads(js)
    assert code == 0 and [(p["a"], p["b"], p["verdict"]) for p in r["pairs"]] == [("a", "b", "conflicts")], r["pairs"]
    assert r["counts"]["conflicts"] == 1 and r["counts"]["breaks"] == 0, r["counts"]
    assert r["both_changed"] == [{"a": "a", "b": "b", "function": "mod.py#f", "merges_cleanly": False}], r["both_changed"]
    code, out = run_pairs(repo)
    assert "1 conflicts in git" in out and "✗" not in out, out


def test_demo_repository_before_a_is_merged(tmp_path):
    """The demo's repository (premise demo) before a is merged: a removed convert_weights' input_dtype, b still passes it."""
    paths = demo.build(tmp_path / "demo" / "run")  # merges a into main last; the base before that is where a and b forked
    start = demo.git("merge-base", "a", "b", cwd=paths["repo"]).stdout.strip()
    code, js = run_pairs(paths["repo"], "--json", "--base", start, "--branch", "a", "--branch", "b", "--branch", "c")
    r = json.loads(js)
    assert code == 1 and [(p["a"], p["b"], p["verdict"]) for p in r["pairs"]] == [("a", "b", "breaks")], r["pairs"]
    assert {c["file"] for c in r["pairs"][0]["calls"]} == {"cpu.py", "width_log.py", "test_cpu.py"}, r["pairs"][0]["calls"]
    assert {c["function"] for c in r["pairs"][0]["calls"]} == {"kernels.py#convert_weights"}


def test_usage_and_environment_errors_exit_2(tmp_path):
    repo = repo_with(tmp_path / "errors", {})
    r = premise("pairs", "--base", "nosuch", cwd=repo)
    assert r.returncode == 2 and "nosuch" in r.stderr, r.stderr
    (tmp_path / "plain").mkdir()
    r = premise("pairs", cwd=tmp_path / "plain")
    assert r.returncode == 2 and "not in a git repository" in r.stderr, r.stderr


def test_only_keeps_pairs_with_that_branch(tmp_path):
    """premise pairs with `only` (the Action's --pr): a makes tax_rate keyword-only, b and c each add a positional call.
    Both pairs break; only=b keeps just (a, b)."""
    repo = tmp_path / "pairs-only"
    repo.mkdir()

    def g(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True, capture_output=True)

    g("init", "-q", "-b", "main")
    (repo / "pricing.py").write_text(PRICING)
    g("add", ".")
    g("commit", "-qm", "base")
    for name, path, text in (("a", "pricing.py", PRICING.replace(*SIG)), ("b", "refunds.py", CALLER), ("c", "credits.py", CALLER)):
        g("checkout", "-qb", name, "main")
        (repo / path).write_text(text)
        g("add", ".")
        g("commit", "-qm", name)
    g("checkout", "-q", "main")
    with contextlib.chdir(repo):
        R, tip, items, _ = pairs.local(repo)
        assert sorted((r["A"], r["B"], r["verdict"]) for r in pairs.scan(R, tip, items)["rows"]) == [("a", "b", "breaks"), ("a", "c", "breaks")]
        assert [(r["A"], r["B"]) for r in pairs.scan(R, tip, items, only="b")["rows"]] == [("a", "b")]


def test_remote_heads_leaves_out_a_pull_request_with_no_head(tmp_path):
    """aider #6141 is listed as open but has no refs/pull/N/head; one such ref used to fail the whole batch fetch."""
    origin = tmp_path / "origin"
    g = lambda *a, cwd=origin: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd,  # noqa: E731
                                              check=True, capture_output=True)
    origin.mkdir()
    g("init", "-q", "-b", "main")
    g("commit", "-q", "--allow-empty", "-m", "base")
    for n in (1, 3):
        g("update-ref", f"refs/pull/{n}/head", "HEAD")
    g("clone", "-q", str(origin), str(tmp_path / "clone"), cwd=tmp_path)
    assert pairs.remote_heads(pairs.Repo(tmp_path / "clone"), [1, 2, 3]) == {1, 3}


def test_blobless_clone_reads_a_branch_that_moves_a_file(tmp_path):
    """lerobot #5216 moves files with edits. In a blobless clone `git diff -M` must read both sides of a move to
    find it; it used to fail silently there, and the branch was read as changing nothing."""
    origin = tmp_path / "origin"
    g = lambda *a, cwd=origin: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd,  # noqa: E731
                                              check=True, capture_output=True, text=True).stdout.strip()
    origin.mkdir()
    g("init", "-q", "-b", "main")
    g("config", "uploadpack.allowFilter", "true")
    body = "".join(f"def helper_{i}(a):\n    return a + {i}\n\n\n" for i in range(20))
    (origin / "old.py").write_text(body)
    (origin / "mod.py").write_text("def f(a, x):\n    return a + x\n")
    g("add", "-A")
    g("commit", "-q", "-m", "base")
    g("checkout", "-q", "-b", "pr")
    g("mv", "old.py", "new.py")
    (origin / "new.py").write_text(body + "def helper_extra(a):\n    return a\n")
    (origin / "mod.py").write_text("def f(a):\n    return a\n")
    g("add", "-A")
    g("commit", "-q", "-m", "move and change")
    g("clone", "-q", "--no-checkout", "--filter=blob:none", origin.as_uri(), str(tmp_path / "clone"), cwd=tmp_path)
    R = pairs.Repo(tmp_path / "clone", clone=True)
    tip, head = R.git("rev-parse", "origin/main"), R.git("rev-parse", "origin/pr")
    R.fetch_blobs(R.diff_blobs(R.git("merge-base", tip, head), head))
    x = pairs.extract(R, tip, {"id": 1, "head": head})
    assert [(d["q"], d["why"]) for d in x["changed"]] == [("f", ["parameter `x` removed or renamed"])], x["changed"]


def test_graph_file_is_reused_and_a_moved_branch_is_read_again(one, tmp_path, monkeypatch):
    """With a graph file, a second scan reads no branch again and gives the same pairs; a branch whose head moved
    is read again, and so is every branch when the graph was stored for another base branch."""
    graph = tmp_path / "open-prs.rl"
    read = []
    real = pairs.extract
    monkeypatch.setattr(pairs, "extract", lambda R, tip, it: read.append(it["id"]) or real(R, tip, it))

    def scan(base="main"):
        read.clear()
        R, tip, items, _ = pairs.local(one)
        s = pairs.scan(R, tip, items, run_premise=False, graph=graph, base=base)
        return [(r["A"], r["B"], r["verdict"]) for r in s["rows"]], sorted(read)

    assert scan() == ([("a", "b", "breaks")], ["a", "b", "c"])
    assert scan() == ([("a", "b", "breaks")], [])
    wt = one.parent / "wt-c"
    (wt / "extra.py").write_text("def unrelated(n):\n    return n * 3\n")
    demo.commit(wt, "c: again")
    assert scan() == ([("a", "b", "breaks")], ["c"])
    assert scan("release") == ([("a", "b", "breaks")], ["a", "b", "c"])


COLLECTION = "\n\nclass CollectionIE:\n    def _build(self, cid, cursor, extra=None):\n        return [cid, cursor, extra]\n"
FILLER = "".join(f"\n    def step_{i}(self):\n        return {i}\n" for i in range(8))
RUN = "\n    def run(self, uid):\n        return self._build(uid, 0)\n"
TIKTOK = "class UserIE:\n    def _build(self, uid, cursor):\n        return [uid, cursor]\n" + FILLER + RUN + COLLECTION


def test_method_moved_to_a_new_base_class_fits(tmp_path):
    """yt-dlp #16303 moves TikTokUserIE._build_web_query and _entries, which calls it, to a new base class in the
    same file; #17548 edits _entries, and git puts the edit in the base class. The call binds to the base class's method: not a break. Another class of the file has a
    method of the same name, so the method is not found again by its name alone."""
    moved = TIKTOK.replace("class UserIE:", "class UserBaseIE:").replace(COLLECTION, "") \
        + "\n\nclass UserIE(UserBaseIE):\n    pass\n" + COLLECTION
    repo = repo_with(tmp_path / "mro", {"a": {"ie.py": moved},
                                        "b": {"ie.py": TIKTOK.replace("self._build(uid, 0)", "self._build(uid, 1)")}},
                     files={**FILES, "ie.py": TIKTOK})
    code, js = run_pairs(repo, "--json")
    r = json.loads(js)
    assert code == 0 and [(p["a"], p["b"], p["verdict"]) for p in r["pairs"]] == [("a", "b", "fits")], r["pairs"]


def test_merge_in_a_blobless_clone_leaves_out_a_submodule(tmp_path):
    """pytorch's third_party/ideep is a submodule: its commit is in another repository, and origin refuses to send
    it. Fetching it with the blobs a merge needs used to fail the whole batch."""
    origin = tmp_path / "origin"
    g = lambda *a, cwd=origin: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd,  # noqa: E731
                                              check=True, capture_output=True, text=True).stdout.strip()
    origin.mkdir()
    g("init", "-q", "-b", "main")
    g("config", "uploadpack.allowFilter", "true")
    g("config", "uploadpack.allowAnySHA1InWant", "true")
    (origin / "mod.py").write_text("def f(a):\n    return a\n")
    g("add", "-A")
    g("commit", "-q", "-m", "base")
    g("checkout", "-q", "-b", "pr")
    g("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},third_party/sub")
    (origin / "mod.py").write_text("def f(a):\n    return a + 1\n")
    g("add", "mod.py")
    g("commit", "-q", "-m", "submodule and change")
    g("clone", "-q", "--no-checkout", "--filter=blob:none", origin.as_uri(), str(tmp_path / "clone"), cwd=tmp_path)
    R = pairs.Repo(tmp_path / "clone", clone=True)
    code, tree = pairs.merge(R, R.git("rev-parse", "origin/main"), R.git("rev-parse", "origin/pr"))
    assert code == 0 and tree, (code, tree)


def test_an_unexpected_error_exits_2_not_1(one, monkeypatch, capsys):
    """1 means a pair breaks, and the Action comments on it; a crash must not read as one."""
    def boom(*a, **k):
        raise ValueError("boom")
    monkeypatch.setattr(pairs, "scan", boom)
    monkeypatch.chdir(one)
    assert pairs.main(["--json"]) == 2
    assert "ValueError: boom" in capsys.readouterr().err
