"""The warning right after an edit (PostToolUse additionalContext), before either branch lands."""
import json

import pytest

from premise import check, demo

from helpers import ADDS_CALL, BASE, CALLER, NEW, ONCE, SAME_LINE, SHOP, sessions, warned


def test_warned_once_right_after_the_edit(scenario):
    """B on b records a caller of total(); A on a then changes total() so that call no longer fits, and is told right
    after that edit. Told once: a revert and the same edit again stay silent. A body-only edit and an edit to fmt(),
    which nobody else calls, are silent. At the end of A's turn, after B's caller has landed on main, the Stop hook does
    not say the same caller again; `premise check` still does."""
    repo, store = scenario("early", BASE)
    b, a = sessions(repo, store, "ba")
    b.prompt("Add refunds.")
    b.write("refunds.py", CALLER)
    a.prompt("Prices need a currency.")
    assert warned(a.edit("pricing.py", "return sum(items)", "return 0 + sum(items)")) == ""
    assert warned(a.edit("pricing.py", "def fmt(x):", "def fmt(x, width):")) == ""
    said = warned(a.edit("pricing.py", *NEW))
    assert all(s in said for s in ("pricing.py#total", "on branch b", "refunds.py (refund)", "def total(items, tax_rate):",
                                   "def total(items, tax_rate, currency):", "now requires `currency`")), said
    assert warned(a.edit("pricing.py", *NEW[::-1])) == "" and warned(a.edit("pricing.py", *NEW)) == ""
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
    assert a.stop()[1].stdout == ""
    assert [f["caller_file"] for f in check.check(a.cwd)["breaks"]] == ["refunds.py"]


def test_rewritten_caller_is_not_warned(scenario):
    """B rewrote its caller so it no longer calls total(): nothing to warn about."""
    repo, store = scenario("early-rewritten", BASE)
    b, a = sessions(repo, store, "ba")
    b.write("refunds.py", CALLER)
    b.edit("refunds.py", "return -total(items, 0.2)", "return 0")
    assert warned(a.edit("pricing.py", *NEW)) == ""


@pytest.fixture
def early_merges(scenario):
    def run(name, b_edit, commit_b=False, drop_b=False):
        repo, store = scenario(name, {**BASE, "shop.py": SHOP})
        b, a = sessions(repo, store, "ba")
        b.edit("shop.py", *b_edit)
        if commit_b:
            demo.commit(b.cwd, "b")
        if drop_b:
            assert demo.git("worktree", "remove", "--force", str(b.cwd), cwd=repo).returncode == 0
        a.edit("shop.py", "total(items, 0.2)", "total(items, 0.2, 'EUR')")
        return warned(a.edit("pricing.py", "def total(items, tax_rate):", "def total(items, tax_rate, currency):"))
    return run


# The warning right after an edit is graded again in git's merge of A's worktree with B's branch. B edits checkout()
# and does not commit; A updates checkout()'s call to total() and then gives total() a required `currency`. B's
# recorded checkout() calls total() the old way, but git's merge of the two takes A's call: A is not warned. With B's
# edit committed and its worktree gone, B's latest commit is used.
@pytest.mark.parametrize("commit_b, drop_b", [(False, False), (True, True)], ids=["uncommitted", "committed-worktree-gone"])
def test_fits_in_gits_merge_not_warned(early_merges, commit_b, drop_b):
    assert early_merges("early-fits", ONCE, commit_b=commit_b, drop_b=drop_b) == ""


# Still warned: B also adds a call the old way (the merged code is broken); B changed the same line (git reports a
# conflict); B's worktree is gone and B never committed, so B's branch does not hold the caller the graph has.
@pytest.mark.parametrize("b_edit, drop_b", [
    pytest.param(ADDS_CALL, False, id="broken"),
    pytest.param(SAME_LINE, False, id="conflict"),
    pytest.param(ONCE, True, id="uncommitted-worktree-gone"),
])
def test_still_warned(early_merges, b_edit, drop_b):
    said = early_merges("early", b_edit, drop_b=drop_b)
    assert "pricing.py#total" in said and "shop.py (checkout)" in said and "now requires `currency`" in said, said


def test_test_method_named_not_its_class(scenario):
    """A test class and its method are both recorded as calling total(): only the method is named, right after A's edit
    and at the end of B's turn. The class is not told on its own at A's next edit either."""
    repo, store = scenario("early-method", BASE)
    b, a = sessions(repo, store, "ba")
    b.write("test_refunds.py", "from pricing import total\n\n\nclass TestRefund:\n    def test_refund(self):\n"
                               "        assert total([1], 0) == 1\n")
    said = warned(a.edit("pricing.py", *NEW))
    assert "    test_refunds.py (TestRefund.test_refund)\n" in said and "(TestRefund)" not in said, said
    assert warned(a.edit("pricing.py", *NEW[::-1])) == "" and warned(a.edit("pricing.py", *NEW)) == ""
    demo.commit(a.cwd, "a")
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
    said = json.loads(b.stop()[1].stdout)["reason"]
    assert "    test_refunds.py (TestRefund.test_refund)\n" in said and "TestRefund," not in said, said


def test_queue_filled_through_a_helper(scenario):
    """The miss of the second live run (bench/results/live-contract/second-run/unpacks): B's test fills the queue through
    make_queue(*items), a helper in its own file that puts each argument on the queue it returns, and A's drain() now
    unpacks 3 values. A is warned right after its edit (the helper is read through the test's CALLS edge), and once B's
    test has landed on main, `premise check` on A names it in the other direction."""
    jobs = ("def drain(q):\n    out = {}\n    while not q.empty():\n        job_id, payload = q.get()\n"
            "        out[job_id] = payload.upper()\n    return out\n")
    repo, store = scenario("unpacks-helper", {"jobs.py": jobs})
    b, a = sessions(repo, store, "ba")
    b.write("test_jobs.py", "import queue\n\nfrom jobs import drain\n\n\ndef make_queue(*items):\n    q = queue.Queue()\n"
                            "    for item in items:\n        q.put(item)\n    return q\n\n\nclass TestDrain:\n"
                            "    def test_two(self):\n        q = make_queue((1, 'a'), (2, 'b'))\n"
                            "        assert drain(q) == {1: 'A', 2: 'B'}\n")
    unpack = "now unpacks what it reads from `q` into 3 values, not 2"
    said = warned(a.edit("jobs.py", "job_id, payload = q.get()", "job_id, payload, queued_at = q.get()"))
    assert "    test_jobs.py (TestDrain.test_two)\n" in said and unpack in said, said
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
    result = check.check(a.cwd)
    assert [(f["caller_file"], f["caller"], f["verdict"], f["changes"]) for f in result["breaks"]] \
        == [("test_jobs.py", "TestDrain.test_two", "changed", [unpack])], result["breaks"]
