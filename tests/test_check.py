"""What `premise check` flags when one branch's recorded edits call code another branch changed."""
import json

import pytest

from premise import check, demo, report, watch

from helpers import BASE, CALLER, CLASSIFY, SIG, b_writes_caller, edits, premise, sessions

CART = {"cart.py": "class Cart:\n    def __init__(self, items):\n        self.items = items\n"}
# RekAI #16: `metrics.record_tokens(n)` after main added an argument.
METER = {"app/kit/meter.py": "class Meter:\n    def record(self, n):\n        pass\n\n\nclass Other:\n    def record(self, n):\n        pass\n\n\nmeter = Meter()\n",
         "app/kit/__init__.py": ""}
LOOPS = {"loops.py": "class Loop:\n    def prefill(self, q):\n        rid, x = q.get()\n        return x\n\n\nclass Default(Loop):\n    pass\n"}
WORKERS = {"worker.py": "class Worker:\n    def shutdown(self):\n        self.signal.set()\n"}
STUB_TEST = ("from types import SimpleNamespace\nfrom threading import Event\n\nfrom worker import Worker\n\n\n"
             "class TestShutdown:\n    @staticmethod\n    def _worker():\n        return SimpleNamespace(signal=Event())\n\n"
             "    def test_sets_signal(self):\n        w = self._worker()\n        Worker.shutdown(w)\n        assert w.signal.is_set()\n")
INGEST = ("from classify import LowConfidence, classify\n\n\ndef ingest(d):\n    try:\n        return classify(d)\n"
          "    except LowConfidence:\n        return 'review'\n")
LOG = "from classify import classify\n\n\ndef log(d):\n    print(classify(d))\n"


def edit_both_records(a):
    a.read("app/kit/meter.py")
    for c in ("Meter", "Other"):
        a.edit("app/kit/meter.py", f"class {c}:\n    def record(self, n):", f"class {c}:\n    def record(self, n, who):")


RACES = [
    pytest.param(BASE, b_writes_caller, edits(SIG), False, [("pricing.py#total", "signature")], id="signature"),
    # The caller is found through its import even if the session never Read the definition.
    pytest.param(BASE, lambda b: b.write("refunds.py", CALLER), edits(SIG), False, [("pricing.py#total", "signature")], id="no-read"),
    # A docstring-only change is reported, but as a body change, not a breaking one.
    pytest.param(BASE, b_writes_caller, edits(('"""Sum with tax."""', '"""Sum, tax included."""')), False,
                 [("pricing.py#total", "body")], id="docstring"),
    # A change that is reverted before landing leaves nothing stale.
    pytest.param(BASE, b_writes_caller, edits(SIG, SIG[::-1]), False, [], id="revert"),
    # A syntax error in the same file, fixed before landing, flags nothing.
    pytest.param(BASE, b_writes_caller, edits(("def fmt(x):", "def fmt(x:"), ("def fmt(x:", "def fmt(x):")), False, [], id="syntax"),
    # Same function name in another module: only the imported one counts.
    pytest.param({**BASE, "tax.py": "def total(x):\n    return x\n"},
                 lambda b: (b.read("pricing.py"), b.read("tax.py"),
                            b.write("vat.py", "from tax import total\n\n\ndef vat(x):\n    return total(x)\n")),
                 edits(SIG), False, [], id="same-name"),
    # `import mod` / `mod.f()` resolves too, and a removed function is reported as removed.
    pytest.param(BASE, lambda b: b.write("r.py", "import pricing\n\n\ndef r(x):\n    return pricing.fmt(x)\n"),
                 edits(("\n\ndef fmt(x):\n    return str(x)\n", "")), False, [("pricing.py#fmt", "removed")], id="removed"),
    # Calling a class rests on its __init__ signature.
    pytest.param(CART, lambda b: b.write("use.py", "from cart import Cart\n\n\ndef make():\n    return Cart([])\n"),
                 lambda a: (a.read("cart.py"), a.edit("cart.py", "def __init__(self, items):", "def __init__(self, items, owner):")),
                 False, [("cart.py#Cart", "signature")], id="class-init"),
    # A method called on a module-level instance, in a package that is not at the repo root (RekAI #16). The same
    # method name on another class is left alone.
    pytest.param(METER, lambda b: b.write("app/kit/use.py", "from kit.meter import meter\n\n\ndef use(n):\n    meter.record(n)\n"),
                 edit_both_records, False, [("app/kit/meter.py#Meter.record", "signature")], id="rekai-16-method"),
    # An inherited method, and a body change a caller visibly depends on (LitServe #730 against #758): prefill now
    # unpacks 3 values from its queue, and B's new test puts 2-tuples in it. Same signature, so the check finds it as
    # a body change, and grades it `changed`.
    pytest.param(LOOPS, lambda b: b.write("test_loops.py", "from queue import Queue\n\nfrom loops import Default\n\n\n"
                                          "def test_prefill():\n    q = Queue()\n    q.put((0, 'hi'))\n    loop = Default()\n"
                                          "    assert loop.prefill(q) == 'hi'\n"),
                 lambda a: (a.read("loops.py"), a.edit("loops.py", "rid, x = q.get()", "rid, x, headers = q.get()")), True,
                 [("loops.py#Loop.prefill", "changed", ["now unpacks what it reads from `q` into 3 values, not 2"])],
                 id="litserve-730-inherited"),
    # A body change a caller visibly depends on through a helper (cosmos-rl #709 against #707): shutdown now calls
    # self.release(), and B's new test calls it through the class on a SimpleNamespace that a helper in the same file
    # builds without one. The helper is read through its CALLS edge.
    pytest.param(WORKERS, lambda b: b.write("test_worker.py", STUB_TEST),
                 lambda a: (a.read("worker.py"), a.edit("worker.py", "        self.signal.set()", "        self.release()\n        self.signal.set()")),
                 True, [("worker.py#Worker.shutdown", "changed", ["now reads `self.release`"])], id="cosmos-rl-709-stub"),
]


@pytest.mark.parametrize("files, on_b, on_a, full, want", RACES)
def test_what_check_flags(race, request, files, on_b, on_a, full, want):
    assert race(request.node.callspec.id, files, on_b, on_a, full=full) == want


def b_runs_script(b):
    (b.cwd / ".premise").mkdir(exist_ok=True)
    (b.cwd / ".premise" / "x").write_text("")
    b.bash("PreToolUse")
    b.bash("PostToolUse")
    b.bash("PreToolUse")
    (b.cwd / "refunds.py").write_text(CALLER)
    b.bash("PostToolUse")


def test_caller_changed_through_bash(race, tmp_path):
    """A caller changed through Bash (sed, a script) is found by snapshotting the worktree around the call; a Bash
    call that changes nothing records no tool call. .premise is gitignored here, as in a real setup: the snapshot must
    not trip on that."""
    files = {**BASE, ".gitignore": ".premise\n", "refunds.py": "def refund(items):\n    return 0\n"}
    assert race("bash", files, b_runs_script, edits(SIG)) == [("pricing.py#total", "signature")]
    got = check.read(tmp_path, "MATCH (t:ToolCall {branch: 'b'}) OPTIONAL MATCH (t)-[:REPLACED]->(v) "
                               "RETURN t.id AS id, t.tool AS tool, v.name AS gone ORDER BY gone")
    assert got == [{"id": "s-b_02", "tool": "Bash", "gone": "<module>"}, {"id": "s-b_02", "tool": "Bash", "gone": "refund"}], got


def test_git_merge_through_bash_is_not_an_edit(scenario):
    """`git merge main` through Bash brings in A's change: not an edit by B's session. A file B then changes and commits
    in one Bash call is."""
    repo, store = scenario("bash-merge", BASE)
    b, a = sessions(repo, store, "ba")
    edits(SIG)(a)
    demo.commit(a.cwd, "a")
    assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
    b.bash("PreToolUse")
    assert demo.git("merge", "--no-edit", "main", cwd=b.cwd).returncode == 0
    b.bash("PostToolUse")
    b.bash("PreToolUse")
    (b.cwd / "refunds.py").write_text(CALLER)
    demo.commit(b.cwd, "b")
    b.bash("PostToolUse")
    got = check.read(repo, "MATCH (t:ToolCall {branch: 'b'}) RETURN t.id AS id")
    assert got == [{"id": "s-b_02"}], got


def test_code_built_on_a_stale_edit(scenario):
    """Second order, to any depth: h() calls total(); mid() calls h(); top() calls mid(). Only h's edit is stale against
    main, but mid and top are built on it. Rewriting mid so it no longer calls h drops both from the list."""
    repo, store = scenario("chain", BASE)
    b, a = sessions(repo, store, "ba")
    b.write("h.py", "from pricing import total\n\n\ndef h(items):\n    return total(items, 0.2)\n")
    b.write("mid.py", "from h import h\n\n\ndef mid(items):\n    return h(items) + 1\n")
    b.write("top.py", "from mid import mid\n\n\ndef top(items):\n    return mid(items) * 2\n")
    a.edit("pricing.py", *SIG)
    demo.commit(a.cwd, "a")
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
    r = check.check(b.cwd)
    assert [f["file"] for f in r["findings"]] == ["h.py"], r["findings"]
    assert {d["wrote"]: d["through"] for d in r["indirect"]} == {"mid.py#mid": ["h"], "top.py#top": ["mid", "h"]}, r["indirect"]
    b.edit("mid.py", "return h(items) + 1", "return 1")
    assert check.check(b.cwd)["indirect"] == []


def test_branch_with_nothing_recorded(built):
    """A branch nothing was recorded on is reported as that, not as checked and clean."""
    paths = built("watch")
    assert report.render(check.check(paths["b"], "main")).plain == "No edits were recorded on main, so there is nothing to check."
    assert check.check(paths["b"], "c")["recorded"] == 1


def test_stops_raising(scenario):
    """A function keeps its name and parameters but stops raising: the caller that catches that error is `changed`
    (briefed, check still exits 0); a caller that only passes the result on is `changed elsewhere` (reported, not briefed)."""
    repo, store = scenario("contract", {"classify.py": CLASSIFY})
    b, a = sessions(repo, store, "ba")
    b.write("ingest.py", INGEST)
    b.write("log.py", LOG)
    a.edit("classify.py", "        raise LowConfidence(doc)", "        return None")
    demo.commit(a.cwd, "a")
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
    result = check.check(b.cwd, tell=True)
    assert {f["file"]: f["verdict"] for f in result["findings"]} == {"ingest.py": "changed", "log.py": "changed elsewhere"}, result["findings"]
    assert result["breaking"] == 0 and [f["file"] for f in result["untold"]] == ["ingest.py"]
    said = report.agent_message(result, result["untold"])
    assert "no longer raises LowConfidence" in said and "Re-check" in said, said


def check_json(cwd):
    """`premise check --json` in `cwd`: (exit code, breaks as (symbol, caller file, caller, verdict), the JSON)."""
    res = premise("check", "--json", cwd=cwd)
    out = json.loads(res.stdout)
    return res.returncode, [(f["symbol"], f["caller_file"], f["caller"], f["verdict"]) for f in out["breaks"]], out


def test_author_told_about_callers_that_landed_first(scenario):
    """The other direction: A changes total(); a caller of the old total() lands on main from B first, in a file A never
    touches. A is told once at the end of its turn and `premise check` on A exits 1. Merging main alone is not a fix;
    updating the caller is. The watch page shows a branch with only this direction, open and then fixed."""
    repo, store = scenario("author-last", BASE)
    a, b = sessions(repo, store, "ab")
    a.edit("pricing.py", *SIG)
    b.write("refunds.py", CALLER)
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0

    def cut():
        return [(s["name"], c["file"], c["where"], c["open"]) for p in watch.model(a.cwd)["panels"] if p["branch"] == "a"
                for s in p["breaks"] for c in s["callers"]]

    out = a.stop()[1].stdout
    said = json.loads(out)["reason"] if out else ""
    assert "pricing.py#total on a takes its arguments differently" in said and "refunds.py (refund)" in said, said
    assert "def total(items, tax_rate):" in said and "def total(items, *, tax_rate):" in said, said
    assert a.stop()[1].stdout == ""                                   # not repeated
    assert check_json(a.cwd)[:2] == (1, [("pricing.py#total", "refunds.py", "refund", "broken")])
    assert "a changed total()" in report.render(check.check(a.cwd)).renderables[0].plain
    assert not check.check(b.cwd)["breaks"]                           # B changed nothing main calls
    demo.commit(a.cwd, "a")
    assert demo.git("merge", "--no-edit", "main", cwd=a.cwd).returncode == 0
    assert check_json(a.cwd)[:2] == (1, [("pricing.py#total", "refunds.py", "refund", "broken")])
    assert cut() == [("total()", "refunds.py", "refund()", True)], cut()
    a.edit("refunds.py", "total(items, 0.2)", "total(items, tax_rate=0.2)")
    code, still, out = check_json(a.cwd)
    assert (code, still) == (0, []) and [f["caller_file"] for f in out["breaks_resolved"]] == ["refunds.py"], out
    assert cut() == [("total()", "refunds.py", "refund()", False)], cut()
    assert a.stop()[1].stdout == ""


def test_author_told_about_caller_that_catches(scenario):
    """The other direction, `changed`: A's classify() stops raising after callers of the old one landed on main. The
    caller that catches the error is briefed with "Re-check" and the check exits 0; the caller that only passes the
    result on is not reported."""
    repo, store = scenario("contract-author-last", {"classify.py": CLASSIFY})
    a, b = sessions(repo, store, "ab")
    a.edit("classify.py", "        raise LowConfidence(doc)", "        return None")
    b.write("ingest.py", INGEST)
    b.write("log.py", LOG)
    demo.commit(b.cwd, "b")
    assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
    result = check.check(a.cwd, tell=True)
    assert [(f["caller_file"], f["verdict"]) for f in result["breaks"]] == [("ingest.py", "changed")], result["breaks"]
    said = report.agent_message(result, [], result["untold_breaks"])
    assert "no longer raises LowConfidence" in said and "Re-check" in said and "ingest.py (ingest)" in said, said
    assert "log.py" not in said, said
    assert check_json(a.cwd)[0] == 0
