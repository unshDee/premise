"""A finding is graded again in the code git produces by merging main into the branch.

A gives total() a required `currency` and updates the call in checkout(); B edits checkout() a few lines away and does
not commit, as at the end of a turn. B's own checkout() still calls total() the old way, but git's merge takes A's call:
not told, `premise check` exits 0, listed as fitting after the merge. B's and A's index files are left as they were."""
import io
import json
from pathlib import Path

import pytest
from rich.console import Console

from premise import check, demo, report

from helpers import ADDS_CALL, BASE, ONCE, SAME_LINE, SHOP, premise, sessions, without_premise_env


@pytest.fixture
def merges(scenario):
    def run(name, b_edit, commit_b=False):
        """(check result, what the Stop hook told B, `premise check` exit code on B, B's index before and after)."""
        repo, store = scenario(name, {**BASE, "shop.py": SHOP})
        b, a = sessions(repo, store, "ba")
        b.edit("shop.py", *b_edit)
        a.edit("shop.py", "total(items, 0.2)", "total(items, 0.2, 'EUR')")
        a.edit("pricing.py", "def total(items, tax_rate):", "def total(items, tax_rate, currency):")
        demo.commit(a.cwd, "a")
        assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
        if commit_b:
            demo.commit(b.cwd, "b")
        index = Path(demo.git("rev-parse", "--absolute-git-dir", cwd=b.cwd).stdout.strip()) / "index"
        before = (index.read_bytes(), demo.git("status", "--porcelain", cwd=b.cwd).stdout)
        out = b.stop()[1].stdout
        code = premise("check", cwd=b.cwd).returncode
        after = (index.read_bytes(), demo.git("status", "--porcelain", cwd=b.cwd).stdout)
        r = check.check(b.cwd)
        r["findings"] = [f for f in r["findings"] if f["symbol"] == "pricing.py#total"]  # not B's edit resting on checkout()
        return r, json.loads(out)["reason"] if out.strip() else "", code, before, after
    return run


def graded(r):
    return [(f["file"], f["verdict"], f["fits_after_merge"]) for f in r["findings"]]


def test_fits_in_gits_merge(merges):
    r, said, code, before, after = merges("merge-fits", ONCE)
    assert graded(r) == [("shop.py", "touched", True)], r["findings"]
    assert (code, r["breaking"]) == (0, 0) and "pricing.py#total" not in said, (said, code)
    # Both changed checkout(): the same-function notice (overlap.py) still shows B git's merge of it, once.
    assert said.startswith("Premise: branch a has also changed checkout() in shop.py") and "'EUR'" in said, said
    assert before == after and before[1] == " M shop.py\n", (before, after)
    con = Console(width=200, record=True, file=io.StringIO())
    con.print(report.render(r))
    shown = con.export_text()
    assert "shop.py  checkout()  (fits the new version in git's merge of main into b)" in shown and "To fix" not in shown, shown
    # The call fits without git's merge too (`touched`, not graded again): still nothing to fix.
    unmerged = [{**f, "fits_after_merge": False} for f in r["findings"]]
    con.print(report.render({**r, "findings": unmerged}))
    assert "To fix" not in (shown := con.export_text()) and "the calls still fit" in shown, shown
    # Code built on that call is listed, but not as broken.
    d = {"edit": r["findings"][0]["edit"], "root": r["findings"][0]["edit"], "symbol": "pricing.py#total", "file": "app.py",
         "wrote": "app.py#run", "through": ["shop.checkout"]}
    con.print(report.render({**r, "findings": unmerged, "indirect": [d]}))
    assert "Built on those edits:\n" in (shown := con.export_text()) and "so broken" not in shown, shown


def test_old_call_added_stays_broken(merges):
    """The same, but B's edit also adds a call the old way: git's merge still calls total() without `currency`."""
    r, said, code, _, _ = merges("merge-broken", ADDS_CALL)
    assert graded(r) == [("shop.py", "broken", False)], r["findings"]
    assert "pricing.py#total on main now requires `currency`" in said and "shop.py (checkout)" in said and code == 1, (said, code)
    assert "Git merges the two branches without a conflict" in said, said


def test_from_git_on_a_clone_fits(merges, tmp_path):
    """`premise check --from-git` on a clone of the committed branch, as on a pull request: the same rule, exit 0."""
    merges("merge-fits-ci", ONCE, True)
    runner = tmp_path / "merge-fits-ci" / "runner"
    for args, at in ((["clone", "-q", str(tmp_path / "merge-fits-ci" / "repo"), str(runner)], tmp_path),
                     (["fetch", "-q", "origin", "b:b"], runner), (["checkout", "-q", "b"], runner)):
        assert demo.git(*args, cwd=at).returncode == 0, args
    res = premise("check", "--from-git", "--base", "origin/main", "--json", cwd=runner, env=without_premise_env())
    assert res.returncode == 0 and [(f["file"], f["verdict"], f["fits_after_merge"]) for f in json.loads(res.stdout)["findings"]
                                    if f["symbol"] == "pricing.py#total"] == [("shop.py", "touched", True)], res


@pytest.mark.parametrize("commit_b", [False, True], ids=["uncommitted", "committed"])
def test_same_line_conflict_keeps_first_grading(merges, commit_b):
    """B changed the same line as A: git reports a conflict, so the first grading stands (committed or not), and the
    message does not say that git merges the two without a conflict."""
    r, said, code, _, _ = merges(f"merge-conflict-{commit_b}", SAME_LINE, commit_b)
    assert graded(r) == [("shop.py", "broken", False)], r
    assert "shop.py (checkout)" in said and code == 1 and "without a conflict" not in said, (said, code)
    assert r["merges_cleanly"] is False, r["merges_cleanly"]
