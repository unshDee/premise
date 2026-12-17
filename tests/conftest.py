import json

import pytest

from premise import check, demo

from helpers import premise, sessions


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    """scenario(name, files): a fresh repository holding `files` on main, and the store the hooks write to
    (PREMISE_STORE points at it for the rest of the test)."""
    def make(name, files):
        repo, store = demo.new_repo(tmp_path / name, files)
        monkeypatch.setenv("PREMISE_STORE", str(store))
        return repo, store
    return make


@pytest.fixture
def race(scenario):
    """race(name, files, on_b, on_a, full=False): B and A fork from the same base; A lands on main; returns
    check(B)'s findings as (symbol, severity), or with `full` as (symbol, verdict, changes)."""
    def run(name, files, on_b, on_a, full=False):
        repo, store = scenario(name, files)
        b, a = sessions(repo, store, "ba")
        on_b(b)
        on_a(a)
        demo.commit(a.cwd, "a")
        demo.commit(b.cwd, "b")
        assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
        result = check.check(b.cwd)
        assert not result["error"], result["error"]
        if full:
            return [(f["symbol"], f["verdict"], f["changes"]) for f in result["findings"]]
        return [(f["symbol"], f["severity"]) for f in result["findings"]]
    return run


@pytest.fixture
def built(tmp_path, monkeypatch):
    """built(name, first="a"): the demo's race (premise.demo.build) in a fresh directory, with PREMISE_STORE on its store."""
    def make(name, **kw):
        paths = demo.build(tmp_path / name, **kw)
        monkeypatch.setenv("PREMISE_STORE", str(paths["store"]))
        return paths
    return make


@pytest.fixture
def from_git(scenario):
    """from_git(name, files, on_b, on_main): branch b and main each change `files` with plain git, no session; git
    merges the two without a conflict. `premise check --from-git` on b: (exit code, sorted (symbol, verdict) of its
    findings and breaks graded broken). b's worktree is at tmp_path/name/wt-b."""
    def run(name, files, on_b, on_main):
        repo, _ = scenario(name, files)
        b = demo.worktree(repo, "b")
        for change, at in ((on_b, b), (on_main, repo)):
            change(at)
            demo.commit(at, "change")
        res = premise("check", "--from-git", "--base", "main", "--json", cwd=b)
        out = json.loads(res.stdout)
        assert out["merges_cleanly"], name
        return res.returncode, sorted({(f["symbol"], f["verdict"]) for f in out["findings"] + out["breaks"] if f["verdict"] == "broken"})
    return run
