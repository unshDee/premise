"""Both branches change the same function: overlap.merge/judge/message, and the notices the hooks give."""
import json

import pytest

from premise import check, demo, recorder, report
from premise.overlap import judge, merge, message, shown

from helpers import premise, sessions, warned

BASE = "def plan(blocks):\n    free = blocks - 2\n    reserve = 1\n    pad = 0\n    left = free - reserve\n    return left"
MINE = BASE.replace("blocks - 2", "blocks - 3")
THEIRS = BASE.replace("return left", "return max(left, 0)")
PLAN = ("def plan(blocks):\n    free = blocks - 2\n    reserve = 1\n    pad = 0\n    left = free - reserve\n"
        "    return left\n\n\ndef other():\n    return 1\n")


def row(mine=MINE, theirs=THEIRS, shared=True):
    """A row as QUERY returns it."""
    return {"edit": "e", "symbol": "w.py#plan", "file": "w.py", "name": "plan", "branch": "b", "other": "v",
            "base": BASE, "mine": mine, "theirs": theirs, "shared": shared, "told": False,
            "hashes": [recorder.sha(t.encode()) for t in (BASE, mine, theirs)]}


def test_merge_combines_changes_a_few_lines_apart():
    m = merge(BASE, MINE, THEIRS, "b")
    assert m["verdict"] == "merges" and "blocks - 3" in m["text"] and "max(left, 0)" in m["text"], m
    said = message([{**row(), **m}])
    assert said.startswith("Premise: branch b has also changed plan() in w.py since") and "    def plan(blocks):" in said, said


def test_merge_same_line_conflicts():
    c = merge(BASE, MINE, BASE.replace("blocks - 2", "blocks - 4"), "b")
    assert c["verdict"] == "conflicts" and len(c["conflicts"]) == 1, c
    assert c["conflicts"][0].splitlines() == ["<<<<<<< this branch", "    free = blocks - 3", "||||||| where both started",
                                              "    free = blocks - 2", "=======", "    free = blocks - 4", ">>>>>>> b"], c


def test_merge_without_common_start():
    assert merge(None, MINE, THEIRS)["verdict"] == "unknown"


@pytest.mark.parametrize("r, want", [
    pytest.param(row(), ["merges"], id="real-combination"),
    pytest.param(row(theirs=MINE.replace("return left", "return max(left, 0)")), [], id="theirs-holds-mine"),
    pytest.param(row(mine="class W:\n    " + MINE.replace("\n", "\n    ")), [], id="class"),
    pytest.param(row(shared=False), ["unknown"], id="no-common-start"),
    pytest.param({**row(), "theirs": THEIRS[:20]}, ["unknown"], id="cut-text"),
])
def test_judge(r, want):
    assert [x["verdict"] for x in judge([r])] == want


def test_shown_dedents_methods():
    assert shown("def f(self):\n        x = 1\n        return x") == ["def f(self):", "    x = 1", "    return x"]
    assert shown("@d\n    def f(self):\n        return 1") == ["@d", "def f(self):", "    return 1"]


def test_told_with_the_merged_function(scenario):
    """Both branches change the same function, a few lines apart, before either is merged. A is told right after its
    edit, with the function as git would merge it; told once; told again once B's version changes. B, whose edit came
    first, is told at the end of its turn, once. `premise check` lists it and still exits 0."""
    repo, store = scenario("overlap", {"plan.py": PLAN})
    b, a = sessions(repo, store, "ba")
    assert warned(b.edit("plan.py", "blocks - 2", "blocks - 3")) == ""
    said = warned(a.edit("plan.py", "return left", "return max(left, 0)"))
    assert said.startswith("Premise: branch b has also changed plan() in plan.py since you both started from the same version.\n"
                           "Git would merge the two changes without a conflict."), said
    assert "    def plan(blocks):\n        free = blocks - 3\n" in said and "        return max(left, 0)\n" in said, said
    assert warned(a.edit("plan.py", "pad = 0", "pad = 1")) == ""                       # told once
    out = b.stop()[1].stdout
    assert "Premise: branch a has also changed plan() in plan.py" in json.loads(out)["reason"], out
    assert b.stop()[1].stdout == ""                                                     # once
    assert warned(b.edit("plan.py", "blocks - 3", "blocks - 5")) == ""                # B had been told about that version of A's
    said = warned(a.edit("plan.py", "pad = 1", "pad = 2"))
    assert "        free = blocks - 5\n" in said and "        pad = 2\n" in said, said   # B's version changed: said again
    r = check.check(a.cwd)
    assert [(o["symbol"], o["branch"], o["verdict"]) for o in r["overlaps"]] == [("plan.py#plan", "b", "merges")], r["overlaps"]
    assert "plan() in plan.py was changed on a and on branch b" in "\n".join(
        x.plain for x in report.render(r).renderables if hasattr(x, "plain")), report.render(r)
    assert premise("check", cwd=a.cwd).returncode == 0


def test_same_line_shows_their_version(scenario):
    """The same line changed two ways: git will report a conflict; A is shown B's version."""
    repo, store = scenario("overlap-conflict", {"plan.py": PLAN})
    b, a = sessions(repo, store, "ba")
    b.edit("plan.py", "blocks - 2", "blocks - 3")
    said = warned(a.edit("plan.py", "blocks - 2", "blocks - 4"))
    assert "Git will report a conflict in this function when the two branches are merged. plan() as branch b has it now:\n" \
           "    def plan(blocks):\n        free = blocks - 3\n" in said, said


def test_merged_by_hand_is_not_listed(scenario):
    """Both changed plan(), then git merged B into A's branch by hand (no hook saw the merge): B's version is already in
    A's branch, so `premise check` on A lists nothing. Before B commits, it is still listed."""
    repo, store = scenario("overlap-git-merged", {"plan.py": PLAN})
    b, a = sessions(repo, store, "ba")
    b.edit("plan.py", "blocks - 2", "blocks - 3")
    a.edit("plan.py", "return left", "return max(left, 0)")
    assert [o["branch"] for o in check.check(a.cwd)["overlaps"]] == ["b"]
    demo.commit(b.cwd, "b")
    demo.commit(a.cwd, "a")
    assert demo.git("merge", "--no-edit", "b", cwd=a.cwd).returncode == 0
    assert check.check(a.cwd)["overlaps"] == []


def test_forked_after_merge_says_nothing(scenario):
    """A forked after B was merged, so A started from B's version: nothing to say. Nor for another function in the file."""
    repo, store = scenario("overlap-merged", {"plan.py": PLAN})
    (b,) = sessions(repo, store, "b")
    b.edit("plan.py", "blocks - 2", "blocks - 3")
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
    a = demo.Session(demo.worktree(repo, "a"), "s-a", store)
    assert warned(a.edit("plan.py", "return left", "return max(left, 0)")) == ""
    c = demo.Session(demo.worktree(repo, "c"), "s-c", store)
    assert warned(c.edit("plan.py", "return 1", "return 2")) == ""
    assert c.stop()[1].stdout == "" and check.check(a.cwd)["overlaps"] == []
