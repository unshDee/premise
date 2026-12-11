"""Regression checks for recorder and check edge cases. Run: .venv/bin/python bench/checks.py"""
import contextlib
import io
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import relate
from rich.console import Console

from premise import check, demo, recorder, report

ROOT = Path(__file__).resolve().parent.parent
W = Path(tempfile.mkdtemp(prefix="premise-checks-"))
PRICING = "def total(items, tax_rate):\n    \"\"\"Sum with tax.\"\"\"\n    return sum(items) * (1 + tax_rate)\n\n\ndef fmt(x):\n    return str(x)\n"
CALLER = "from pricing import total\n\n\ndef refund(items):\n    return -total(items, 0.2)\n"


def scenario(name, files):
    repo, store = demo.new_repo(W / name, files)
    os.environ["PREMISE_STORE"] = str(store)
    return repo, store


def race(name, files, on_b, on_a, full=False):
    """B and A fork from the same base; A lands on main; return check(B)
    findings as (symbol, severity), or with `full` as (symbol, verdict, changes)."""
    repo, store = scenario(name, files)
    b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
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


def b_writes_caller(b):
    b.read("pricing.py")
    b.write("refunds.py", CALLER)


def edits(*pairs):
    def run(a):
        a.read("pricing.py")
        for old, new in pairs:
            a.edit("pricing.py", old, new)
    return run


SIG = ("def total(items, tax_rate):", "def total(items, *, tax_rate):")
base = {"pricing.py": PRICING}

# --- what check flags ---------------------------------------------------------
assert race("signature", base, b_writes_caller, edits(SIG)) == [("pricing.py#total", "signature")]
# The caller is found through its import even if the session never Read the definition.
assert race("no-read", base, lambda b: b.write("refunds.py", CALLER), edits(SIG)) == [("pricing.py#total", "signature")]
# A docstring-only change is reported, but as a body change, not a breaking one.
assert race("docstring", base, b_writes_caller, edits(('"""Sum with tax."""', '"""Sum, tax included."""'))) \
    == [("pricing.py#total", "body")]
# A change that is reverted before landing leaves nothing stale.
assert race("revert", base, b_writes_caller, edits(SIG, SIG[::-1])) == []
# A syntax error in the same file, fixed before landing, flags nothing.
assert race("syntax", base, b_writes_caller, edits(("def fmt(x):", "def fmt(x:"), ("def fmt(x:", "def fmt(x):"))) == []
# Same function name in another module: only the imported one counts.
assert race("same-name", {**base, "tax.py": "def total(x):\n    return x\n"},
            lambda b: (b.read("pricing.py"), b.read("tax.py"),
                       b.write("vat.py", "from tax import total\n\n\ndef vat(x):\n    return total(x)\n")),
            edits(SIG)) == []
# `import mod` / `mod.f()` resolves too, and a removed function is reported as removed.
assert race("removed", base, lambda b: b.write("r.py", "import pricing\n\n\ndef r(x):\n    return pricing.fmt(x)\n"),
            edits(("\n\ndef fmt(x):\n    return str(x)\n", ""))) == [("pricing.py#fmt", "removed")]
# Calling a class rests on its __init__ signature.
cart = {"cart.py": "class Cart:\n    def __init__(self, items):\n        self.items = items\n"}
assert race("class-init", cart, lambda b: b.write("use.py", "from cart import Cart\n\n\ndef make():\n    return Cart([])\n"),
            lambda a: (a.read("cart.py"), a.edit("cart.py", "def __init__(self, items):", "def __init__(self, items, owner):"))) \
    == [("cart.py#Cart", "signature")]
# A method called on a module-level instance, in a package that is not at the
# repo root (RekAI #16: `metrics.record_tokens(n)` after main added an argument).
# The same method name on another class is left alone.
meter = {"app/kit/meter.py": "class Meter:\n    def record(self, n):\n        pass\n\n\nclass Other:\n    def record(self, n):\n        pass\n\n\nmeter = Meter()\n",
         "app/kit/__init__.py": ""}
assert race("method", meter,
            lambda b: b.write("app/kit/use.py", "from kit.meter import meter\n\n\ndef use(n):\n    meter.record(n)\n"),
            lambda a: (a.read("app/kit/meter.py"), [a.edit("app/kit/meter.py", f"class {c}:\n    def record(self, n):", f"class {c}:\n    def record(self, n, who):") for c in ("Meter", "Other")])) \
    == [("app/kit/meter.py#Meter.record", "signature")]
# An inherited method, and a body change a caller visibly depends on (LitServe
# #730 against #758): prefill now unpacks 3 values from its queue, and B's new
# test puts 2-tuples in it. Same signature, so the check finds it as a body
# change, and grades it `changed`.
loops = {"loops.py": "class Loop:\n    def prefill(self, q):\n        rid, x = q.get()\n        return x\n\n\nclass Default(Loop):\n    pass\n"}
assert race("inherited", loops,
            lambda b: b.write("test_loops.py", "from queue import Queue\n\nfrom loops import Default\n\n\n"
                              "def test_prefill():\n    q = Queue()\n    q.put((0, 'hi'))\n    loop = Default()\n    assert loop.prefill(q) == 'hi'\n"),
            lambda a: (a.read("loops.py"), a.edit("loops.py", "rid, x = q.get()", "rid, x, headers = q.get()")), full=True) \
    == [("loops.py#Loop.prefill", "changed", ["now unpacks what it reads from `q` into 3 values, not 2"])]
# A body change a caller visibly depends on through a helper (cosmos-rl #709
# against #707): shutdown now calls self.release(), and B's new test calls it
# through the class on a SimpleNamespace that a helper in the same file builds
# without one. The helper is read through its CALLS edge.
workers = {"worker.py": "class Worker:\n    def shutdown(self):\n        self.signal.set()\n"}
stub_test = ("from types import SimpleNamespace\nfrom threading import Event\n\nfrom worker import Worker\n\n\n"
             "class TestShutdown:\n    @staticmethod\n    def _worker():\n        return SimpleNamespace(signal=Event())\n\n"
             "    def test_sets_signal(self):\n        w = self._worker()\n        Worker.shutdown(w)\n        assert w.signal.is_set()\n")
assert race("stub", workers, lambda b: b.write("test_worker.py", stub_test),
            lambda a: (a.read("worker.py"), a.edit("worker.py", "        self.signal.set()", "        self.release()\n        self.signal.set()")),
            full=True) \
    == [("worker.py#Worker.shutdown", "changed", ["now reads `self.release`"])]


# A caller changed through Bash (sed, a script) is found by snapshotting the
# worktree around the call; a Bash call that changes nothing records no tool call.
def b_runs_script(b):
    (b.cwd / ".premise").mkdir(exist_ok=True)
    (b.cwd / ".premise" / "x").write_text("")
    b.bash("PreToolUse")
    b.bash("PostToolUse")
    b.bash("PreToolUse")
    (b.cwd / "refunds.py").write_text(CALLER)
    b.bash("PostToolUse")


# .premise is gitignored here, as in a real setup: the snapshot must not trip on that.
assert race("bash", {**base, ".gitignore": ".premise\n", "refunds.py": "def refund(items):\n    return 0\n"}, b_runs_script, edits(SIG)) \
    == [("pricing.py#total", "signature")]
got = check.read(W, "MATCH (t:ToolCall {branch: 'b'}) OPTIONAL MATCH (t)-[:REPLACED]->(v) "
                    "RETURN t.id AS id, t.tool AS tool, v.name AS gone ORDER BY gone")
assert got == [{"id": "s-b_02", "tool": "Bash", "gone": "<module>"}, {"id": "s-b_02", "tool": "Bash", "gone": "refund"}], got

# `git merge main` through Bash brings in A's change: not an edit by B's session.
# A file B then changes and commits in one Bash call is.
repo, store = scenario("bash-merge", base)
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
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

# Agents run Bash calls in parallel: the hooks in one worktree take turns instead of failing on git's index lock.
repo, store = scenario("bash-parallel", base)
s = demo.Session(repo, "s", store)
with ThreadPoolExecutor(4) as pool:
    for event in ("PreToolUse", "PostToolUse"):
        assert [r.returncode for _, r in pool.map(lambda _: s.bash(event), range(4))] == [0] * 4
assert not (store.parent / "dropped.jsonl").exists()

# --- recorder edge cases ------------------------------------------------------
# CRLF file: editing one function replaces exactly the version that was read.
repo, store = scenario("crlf", {"m.py": "def keep():\r\n    return 1\r\n\r\n\r\ndef change():\r\n    return 2\r\n"})
s = demo.Session(repo, "s", store)
s.read("m.py")
s.edit("m.py", "return 2", "return 3")
read = {x["n"]: x["h"] for x in check.read(repo, "MATCH (:ToolCall {id:'s_01'})-[:READ]->(v) RETURN v.name AS n, v.hash AS h")}
gone = check.read(repo, "MATCH (:ToolCall {id:'s_02'})-[:REPLACED]->(v) RETURN v.name AS n, v.hash AS h")
wrote = check.read(repo, "MATCH (:ToolCall {id:'s_02'})-[:WROTE]->(v) RETURN v.name AS n")
assert gone == [{"n": "change", "h": read["change"]}], gone
assert wrote == [{"n": "change"}], wrote
assert b"\r\n" in (repo / "m.py").read_bytes()

# Branch is recorded per tool call, and the prompt is linked to it.
repo, store = scenario("branch", {"m.py": "def f():\n    return 1\n"})
s = demo.Session(repo, "s", store)
s.prompt("do the thing")
s.read("m.py")
demo.git("checkout", "-q", "-b", "other", cwd=repo)
s.write("n.py", "def g():\n    return 2\n")
got = check.read(repo, "MATCH (t:ToolCall) MATCH (q:Prompt {id: t.prompt}) RETURN t.id AS id, t.branch AS b, q.text AS p ORDER BY id")
assert got == [{"id": "s_01", "b": "main", "p": "do the thing"}, {"id": "s_02", "b": "other", "p": "do the thing"}], got

# Deeply nested expression: no RecursionError, the read is recorded.
repo, store = scenario("deep", {"big.py": "x = " + " + ".join(["f(1)"] * 3000) + "\n"})
s = demo.Session(repo, "s", store)
assert s.read("big.py")[1].returncode == 0
assert check.read(repo, "MATCH (:ToolCall {id:'s_01'})-[:READ]->(v) RETURN v.calls AS c") == [{"c": ["f"]}]

# A payload the recorder cannot process exits 1 (never 2) and is kept for replay.
repo, store = scenario("drop", {"m.py": "def f():\n    return 1\n"})
with contextlib.redirect_stderr(io.StringIO()):  # demo.hook prints the failure this case expects
    res = demo.Session(repo, "s", store)._tool("Edit", {"file_path": str(repo / "m.py")}, {"x": 1})[1]
assert res.returncode == 1, res.returncode
assert len((store.parent / "dropped.jsonl").read_text().splitlines()) == 1

# Store deleted while its .ready marker survives: constraints come back.
repo, store = scenario("marker", {"m.py": "def f():\n    return 1\n"})
s = demo.Session(repo, "s", store)
s.read("m.py")
s.stop()
shutil.rmtree(store)
s.read("m.py")
assert len(check.read(repo, "SHOW CONSTRAINTS")) == 6

# The committed hook command works from a linked worktree, where .venv does not exist.
cmd = json.loads((ROOT / "hooks" / "settings.example.json").read_text())["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
wt = W / "wt"
assert demo.git("worktree", "add", "-q", "--detach", str(wt), cwd=ROOT).returncode == 0
try:
    payload = {"session_id": "s", "cwd": str(wt), "hook_event_name": "PostToolUse", "tool_name": "Read",
               "tool_input": {"file_path": str(wt / "README.md")}, "tool_response": {}, "tool_use_id": "t1"}
    for project_dir in (wt, ROOT):
        res = subprocess.run(cmd, shell=True, input=json.dumps(payload), text=True, capture_output=True,
                             env={**os.environ, "CLAUDE_PROJECT_DIR": str(project_dir),
                                  "PREMISE_STORE": str(W / "wt-store")})
        assert res.returncode == 0, res.stderr
    assert not (wt / ".venv").exists()
finally:
    demo.git("worktree", "remove", "--force", str(wt), cwd=ROOT)

# Second order, to any depth: h() calls total(); mid() calls h(); top() calls mid().
# Only h's edit is stale against main, but mid and top are built on it. Rewriting
# mid so it no longer calls h drops both from the list.
repo, store = scenario("chain", {"pricing.py": PRICING})
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.write("h.py", "from pricing import total\n\n\ndef h(items):\n    return total(items, 0.2)\n")
b.write("mid.py", "from h import h\n\n\ndef mid(items):\n    return h(items) + 1\n")
b.write("top.py", "from mid import mid\n\n\ndef top(items):\n    return mid(items) * 2\n")
a.edit("pricing.py", "def total(items, tax_rate):", "def total(items, *, tax_rate):")
demo.commit(a.cwd, "a")
demo.commit(b.cwd, "b")
assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
r = check.check(b.cwd)
assert [f["file"] for f in r["findings"]] == ["h.py"], r["findings"]
assert {d["wrote"]: d["through"] for d in r["indirect"]} == {
    "mid.py#mid": ["h"], "top.py#top": ["mid", "h"]}, r["indirect"]
b.edit("mid.py", "return h(items) + 1", "return 1")
assert check.check(b.cwd)["indirect"] == []

# agy (Antigravity CLI) payloads: no originalFile, different tool names, "continue" not "block".
repo, store = scenario("agy", {"pricing.py": PRICING, "notes.py": "def note():\n    return 1\n"})
wt = demo.worktree(repo, "b")
a = demo.Session(demo.worktree(repo, "a"), "s-a", store)


def agy(event, name=None, **args):
    payload = {"conversationId": "agy-1", "cwd": str(wt), "hookEventName": event, "lastUserInput": "add refunds",
               "toolCall": {"id": f"call_{name}_{len(args)}", "name": name, "args": args}, "error": ""}
    return demo.hook(payload, store)[1].stdout.strip()


assert agy("PreInvocation") == "{}"
assert agy("PostToolUse", "read_file", Path=str(wt / "pricing.py")) == "{}"
(wt / "refunds.py").write_text(CALLER)
agy("PostToolUse", "write_file", Path=str(wt / "refunds.py"), Content=CALLER)
(wt / "notes.py").write_text("from pricing import total\n\n\ndef note():\n    return total([], 0.2)\n")
agy("PostToolUse", "edit_file", Path=str(wt / "notes.py"), Target="def note():\n    return 1",
    Replacement="from pricing import total\n\n\ndef note():\n    return total([], 0.2)")
assert agy("PostToolUse", "run_command", CommandLine="ls") == "{}"
a.edit("pricing.py", "def total(items, tax_rate):", "def total(items, *, tax_rate):")
demo.commit(a.cwd, "a")
demo.commit(wt, "b")
assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
said = json.loads(agy("Stop"))
assert said["decision"] == "continue" and "refunds.py (refund)" in said["reason"] and "notes.py (note)" in said["reason"], said
assert agy("Stop") == "{}"
r = check.check(wt)
assert sorted(f["file"] for f in r["findings"]) == ["notes.py", "refunds.py"], r["findings"]
assert r["findings"][0]["prompt"] == "add refunds"

# Codex payloads: Claude-shaped, but every edit is one apply_patch call covering several files.
repo, store = scenario("codex", {"pricing.py": PRICING, "notes.py": "def note():\n    return 1\n"})
wt = demo.worktree(repo, "b")
a = demo.Session(demo.worktree(repo, "a"), "s-a", store)
(wt / "refunds.py").write_text(CALLER)
(wt / "notes.py").write_text("from pricing import total\n\n\ndef note():\n    return total([], 0.2)\n")
patch = (f"*** Begin Patch\n*** Update File: {wt}/notes.py\n@@\n+from pricing import total\n+\n+\n def note():\n"
         f"-    return 1\n+    return total([], 0.2)\n*** Add File: {wt}/refunds.py\n"
         + "".join(f"+{line}\n" for line in CALLER.splitlines()) + "*** End Patch")
codex = {"session_id": "cx-1", "turn_id": "cx-turn-1", "cwd": str(wt), "hook_event_name": "PostToolUse"}
demo.hook({**codex, "hook_event_name": "UserPromptSubmit", "prompt": "add refunds"}, store)
demo.hook({**codex, "tool_name": "apply_patch", "tool_input": {"command": patch},
           "tool_response": "Success.", "tool_use_id": "exec-1"}, store)
a.edit("pricing.py", "def total(items, tax_rate):", "def total(items, *, tax_rate):")
demo.commit(a.cwd, "a")
demo.commit(wt, "b")
assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
said = json.loads(demo.hook({**codex, "hook_event_name": "Stop", "stop_hook_active": False}, store)[1].stdout)
assert said["decision"] == "block" and "refunds.py (refund)" in said["reason"] and "notes.py (note)" in said["reason"], said
r = check.check(wt)
assert sorted((f["file"], f["edit"]) for f in r["findings"]) == [("notes.py", "exec-1"), ("refunds.py", "exec-1#1")], r["findings"]
assert r["findings"][0]["prompt"] == "add refunds"

# Told once, and a merge alone is not a fix: after B merges main without touching
# its callers, the three edits stay open. Rewriting the callers resolves them.
paths = demo.build(W / "tell")
os.environ["PREMISE_STORE"] = str(paths["store"])
# The demo's first scene: A was warned at its edit, before anything landed, about B's three callers.
assert all(f"{f} (" in paths["warned"] for f in ("cpu.py", "width_log.py", "test_cpu.py")), paths["warned"]
b = demo.Session(paths["b"], "sess-b", paths["store"])
reason = json.loads(b.stop()[1].stdout)["reason"]
assert "kernels.py#convert_weights on main no longer takes `input_dtype`" in reason, reason
assert "warmup.py (warm_up, through log_width)" in reason, reason
assert b.stop()[1].stdout == ""                                   # not repeated
assert demo.git("merge", "--no-edit", "main", cwd=paths["b"]).returncode == 0
r = check.check(paths["b"])
assert len(r["findings"]) == 3 and r["breaking"] == 3, r["findings"]
assert report.evidence(r)[1].plain.endswith(" of kernels.py#convert_weights <-RESTS_ON-") and report.evidence(r)[2].plain =="    ToolCall sess-b_03 (branch b, cpu.py serve_on_cpu())", report.evidence(r)

# Fixed without merging: told, then B rewrites the caller in place. That edit is the fix, and is not itself flagged.
b.n = 7  # continue the recorded session's tool-call numbering
b.edit("width_log.py", ', input_dtype="bf16")', ")")
r = check.check(paths["b"])
assert sorted(f["file"] for f in r["findings"]) == ["cpu.py", "test_cpu.py"], r["findings"]
assert [f["file"] for f in r["resolved"]] == ["width_log.py"] and not r["indirect"], (r["resolved"], r["indirect"])

# The demo's other order: B's callers land first, and A, the function's author, is told about them.
paths = demo.build(W / "author", first="b")
os.environ["PREMISE_STORE"] = str(paths["store"])
said = demo.tell(paths, "a")
assert all(f"{f} (" in said for f in ("cpu.py", "width_log.py", "test_cpu.py")) and "warmup.py" not in said, said

paths = demo.build(W / "resolve")
os.environ["PREMISE_STORE"] = str(paths["store"])
assert demo.resolve(paths).startswith("Premise: 3 edits")
r = check.check(paths["b"])
assert not r["findings"] and len(r["resolved"]) == 3 and all(f["fixes"] for f in r["resolved"]), r

# The watch page's model: lanes, ordered events and links, before and after the fix.
from premise import watch  # noqa: E402

paths = demo.build(W / "watch")
os.environ["PREMISE_STORE"] = str(paths["store"])
m = watch.model(paths["b"])
assert [lane["name"] for lane in m["lanes"]] == ["main", "a", "b"], m["lanes"]
assert sorted(link["kind"] for link in m["links"]) == ["built", "stale", "stale", "stale"], m["links"]
assert [e["type"] for e in m["events"]].count("land") == 1 and not any(link["fixed_by"] for link in m["links"])
# Each edit carries the recorded text of what it wrote and replaced, as diff rows [sign, old line, new line, text].
code = {e["id"]: {b["name"]: b for b in e["code"]} for e in m["events"] if e["type"] == "edit"}
assert code["sess-b_03"]["serve_on_cpu"]["new"] and all(r[0] == "+" for r in code["sess-b_03"]["serve_on_cpu"]["rows"])
assert [r[:3] for r in code["sess-a_02"]["convert_weights"]["rows"][:3]] == [["-", 6, None], ["+", None, 6], [" ", 7, 7]], code["sess-a_02"]
assert not any(b["truncated"] for blocks in code.values() for b in blocks.values())
demo.resolve(paths)
m = watch.model(paths["b"])
assert "told" in [e["type"] for e in m["events"]] and all(link["fixed_by"] for link in m["links"]), m["links"]
json.dumps(m)

from premise import contract, report  # noqa: E402
contract.demo()

# A branch nothing was recorded on is reported as that, not as checked and clean.
assert report.render(check.check(paths["b"], "main")).plain == "No edits were recorded on main, so there is nothing to check."
assert check.check(paths["b"], "c")["recorded"] == 1

# A function keeps its name and parameters but stops raising: the caller that
# catches that error is `changed` (briefed, check still exits 0); a caller that
# only passes the result on is `changed elsewhere` (reported, not briefed).
CLASSIFY = "class LowConfidence(Exception):\n    pass\n\n\ndef classify(doc):\n    if doc < 0.6:\n        raise LowConfidence(doc)\n    return 'ok'\n"
repo, store = scenario("contract", {"classify.py": CLASSIFY})
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.write("ingest.py", "from classify import LowConfidence, classify\n\n\ndef ingest(d):\n    try:\n        return classify(d)\n"
                     "    except LowConfidence:\n        return 'review'\n")
b.write("log.py", "from classify import classify\n\n\ndef log(d):\n    print(classify(d))\n")
a.edit("classify.py", "        raise LowConfidence(doc)", "        return None")
demo.commit(a.cwd, "a")
demo.commit(b.cwd, "b")
assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
result = check.check(b.cwd, tell=True)
assert {f["file"]: f["verdict"] for f in result["findings"]} == {"ingest.py": "changed", "log.py": "changed elsewhere"}, result["findings"]
assert result["breaking"] == 0 and [f["file"] for f in result["untold"]] == ["ingest.py"]
said = report.agent_message(result, result["untold"])
assert "no longer raises LowConfidence" in said and "Re-check" in said, said

# A finding is graded again in the code git produces by merging main into the branch. A gives total() a
# required `currency` and updates the call in checkout(); B edits checkout() a few lines away and does not
# commit, as at the end of a turn. B's own checkout() still calls total() the old way, but git's merge
# takes A's call: not told, `premise check` exits 0, listed as fitting after the merge. B's and A's index
# files are left as they were.
SHOP = ("from pricing import total\n\n\ndef checkout(items):\n    \"\"\"Charge for items.\"\"\"\n    count = len(items)\n"
        "    log = [count]\n    due = total(items, 0.2)\n    return due\n")


def merges(name, b_edit, commit_b=False):
    """(check result, what the Stop hook told B, `premise check` exit code on B, B's index before and after)."""
    repo, store = scenario(name, {**base, "shop.py": SHOP})
    b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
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
    code = subprocess.run([sys.executable, "-m", "premise", "check"], cwd=b.cwd, capture_output=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT)}).returncode
    after = (index.read_bytes(), demo.git("status", "--porcelain", cwd=b.cwd).stdout)
    r = check.check(b.cwd)
    r["findings"] = [f for f in r["findings"] if f["symbol"] == "pricing.py#total"]  # not B's edit resting on checkout()
    return r, json.loads(out)["reason"] if out.strip() else "", code, before, after


r, said, code, before, after = merges("merge-fits", ('"""Charge for items."""', '"""Charge for items, once."""'))
assert [(f["file"], f["verdict"], f["fits_after_merge"]) for f in r["findings"]] == [("shop.py", "touched", True)], r["findings"]
assert (code, r["breaking"]) == (0, 0) and "pricing.py#total" not in said, (said, code)
# Both changed checkout(): the same-function notice (overlap.py) still shows B git's merge of it, once.
assert said.startswith("Premise: branch a has also changed checkout() in shop.py") and "'EUR'" in said, said
assert before == after and before[1] == " M shop.py\n", (before, after)
con = Console(width=200, record=True, file=io.StringIO())
con.print(report.render(r))
shown = con.export_text()
assert "shop.py  checkout()  (fits the new version in git's merge of main into b)" in shown and "To fix" not in shown, shown
# The call fits without git's merge too (`touched`, not graded again): still nothing to fix.
con.print(report.render({**r, "findings": [{**f, "fits_after_merge": False} for f in r["findings"]]}))
assert "To fix" not in (shown := con.export_text()) and "the calls still fit" in shown, shown
# Code built on that call is listed, but not as broken.
d = {"edit": r["findings"][0]["edit"], "root": r["findings"][0]["edit"], "symbol": "pricing.py#total", "file": "app.py",
     "wrote": "app.py#run", "through": ["shop.checkout"]}
con.print(report.render({**r, "findings": [{**f, "fits_after_merge": False} for f in r["findings"]], "indirect": [d]}))
assert "Built on those edits:\n" in (shown := con.export_text()) and "so broken" not in shown, shown
# The same, but B's edit also adds a call the old way: git's merge still calls total() without `currency`.
r, said, code, _, _ = merges("merge-broken", ('"""Charge for items."""', '"""Charge for items."""\n    fee = total([1], 0.1)'))
assert [(f["file"], f["verdict"], f["fits_after_merge"]) for f in r["findings"]] == [("shop.py", "broken", False)], r["findings"]
assert "pricing.py#total on main now requires `currency`" in said and "shop.py (checkout)" in said and code == 1, (said, code)
assert "Git merges the two branches without a conflict" in said, said
# `premise check --from-git` on a clone of the committed branch, as on a pull request: the same rule, exit 0.
r, said, code, _, _ = merges("merge-fits-ci", ('"""Charge for items."""', '"""Charge for items, once."""'), True)
runner = W / "merge-fits-ci" / "runner"
for args, at in ((["clone", "-q", str(W / "merge-fits-ci" / "repo"), str(runner)], W), (["fetch", "-q", "origin", "b:b"], runner),
                 (["checkout", "-q", "b"], runner)):
    assert demo.git(*args, cwd=at).returncode == 0, args
res = subprocess.run([sys.executable, "-m", "premise", "check", "--from-git", "--base", "origin/main", "--json"], cwd=runner,
                     env={k: v for k, v in os.environ.items() if not k.startswith("PREMISE_")} | {"PYTHONPATH": str(ROOT)},
                     capture_output=True, text=True)
assert res.returncode == 0 and [(f["file"], f["verdict"], f["fits_after_merge"]) for f in json.loads(res.stdout)["findings"]
                                if f["symbol"] == "pricing.py#total"] == [("shop.py", "touched", True)], res
# B changed the same line as A: git reports a conflict, so the first grading stands (committed or not),
# and the message does not say that git merges the two without a conflict.
for commit_b in (False, True):
    r, said, code, _, _ = merges(f"merge-conflict-{commit_b}", ("total(items, 0.2)", "total(items, 0.25)"), commit_b)
    assert [(f["file"], f["verdict"], f["fits_after_merge"]) for f in r["findings"]] == [("shop.py", "broken", False)], r
    assert "shop.py (checkout)" in said and code == 1 and "without a conflict" not in said, (said, code)
    assert r["merges_cleanly"] is False, r["merges_cleanly"]

# The other direction: A changes total(); a caller of the old total() lands on
# main from B first, in a file A never touches. A is told once at the end of
# its turn and `premise check` on A exits 1. Merging main alone is not a fix;
# updating the caller is.
repo, store = scenario("author-last", base)
a, b = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ab")
a.edit("pricing.py", *SIG)
b.write("refunds.py", CALLER)
demo.commit(b.cwd, "b")
assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0


def cli():
    res = subprocess.run([sys.executable, "-m", "premise", "check", "--json"], cwd=a.cwd, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(ROOT)})
    out = json.loads(res.stdout)
    return res.returncode, [(f["symbol"], f["caller_file"], f["caller"], f["verdict"]) for f in out["breaks"]], out


out = a.stop()[1].stdout
said = json.loads(out)["reason"] if out else ""
assert "pricing.py#total on a takes its arguments differently" in said and "refunds.py (refund)" in said, said
assert "def total(items, tax_rate):" in said and "def total(items, *, tax_rate):" in said, said
assert a.stop()[1].stdout == ""                                   # not repeated
assert cli()[:2] == (1, [("pricing.py#total", "refunds.py", "refund", "broken")]), cli()
assert "a changed total()" in report.render(check.check(a.cwd)).renderables[0].plain
assert not check.check(b.cwd)["breaks"]                           # B changed nothing main calls
demo.commit(a.cwd, "a")
assert demo.git("merge", "--no-edit", "main", cwd=a.cwd).returncode == 0
assert cli()[:2] == (1, [("pricing.py#total", "refunds.py", "refund", "broken")]), cli()
# The watch page shows a branch with only this direction, open and then fixed.
cut = lambda: [(s["name"], c["file"], c["where"], c["open"]) for p in watch.model(a.cwd)["panels"] if p["branch"] == "a"
               for s in p["breaks"] for c in s["callers"]]
assert cut() == [("total()", "refunds.py", "refund()", True)], cut()
a.edit("refunds.py", "total(items, 0.2)", "total(items, tax_rate=0.2)")
code, still, out = cli()
assert (code, still) == (0, []) and [f["caller_file"] for f in out["breaks_resolved"]] == ["refunds.py"], out
assert cut() == [("total()", "refunds.py", "refund()", False)], cut()
assert a.stop()[1].stdout == ""

# The other direction, `changed`: A's classify() stops raising after callers of
# the old one landed on main. The caller that catches the error is briefed with
# "Re-check" and the check exits 0; the caller that only passes the result on is not reported.
repo, store = scenario("contract-author-last", {"classify.py": CLASSIFY})
a, b = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ab")
a.edit("classify.py", "        raise LowConfidence(doc)", "        return None")
b.write("ingest.py", "from classify import LowConfidence, classify\n\n\ndef ingest(d):\n    try:\n        return classify(d)\n"
                     "    except LowConfidence:\n        return 'review'\n")
b.write("log.py", "from classify import classify\n\n\ndef log(d):\n    print(classify(d))\n")
demo.commit(b.cwd, "b")
assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
result = check.check(a.cwd, tell=True)
assert [(f["caller_file"], f["verdict"]) for f in result["breaks"]] == [("ingest.py", "changed")], result["breaks"]
said = report.agent_message(result, [], result["untold_breaks"])
assert "no longer raises LowConfidence" in said and "Re-check" in said and "ingest.py (ingest)" in said, said
assert "log.py" not in said, said
assert cli()[0] == 0, cli()

# Before either side lands: B on b records a caller of total(); A on a then
# changes total() so that call no longer fits, and is told right after that
# edit, through PostToolUse additionalContext. Told once: a revert and the same
# edit again stay silent. A body-only edit and an edit to fmt(), which nobody
# else calls, are silent. At the end of A's turn, after B's caller has landed
# on main, the Stop hook does not say the same caller again; `premise check` still does.
def warned(res):
    out = res[1].stdout
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out.strip() else ""


repo, store = scenario("early", base)
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.prompt("Add refunds.")
b.write("refunds.py", CALLER)
a.prompt("Prices need a currency.")
NEW = ("def total(items, tax_rate):", "def total(items, tax_rate, currency):")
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
# B rewrote its caller so it no longer calls total(): nothing to warn about.
repo, store = scenario("early-rewritten", base)
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.write("refunds.py", CALLER)
b.edit("refunds.py", "return -total(items, 0.2)", "return 0")
assert warned(a.edit("pricing.py", *NEW)) == ""

# The warning right after an edit is graded again in git's merge of A's worktree with B's branch. B edits
# checkout() and does not commit; A updates checkout()'s call to total() and then gives total() a required
# `currency`. B's recorded checkout() calls total() the old way, but git's merge of the two takes A's call:
# A is not warned. Still warned: B also adds a call the old way (the merged code is broken); B changed the
# same line (git reports a conflict); B's worktree is gone and B never committed, so B's branch does not
# hold the caller the graph has. With B's edit committed and its worktree gone, B's latest commit is used.
def early_merges(name, b_edit, commit_b=False, drop_b=False):
    repo, store = scenario(name, {**base, "shop.py": SHOP})
    b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
    b.edit("shop.py", *b_edit)
    if commit_b:
        demo.commit(b.cwd, "b")
    if drop_b:
        assert demo.git("worktree", "remove", "--force", str(b.cwd), cwd=repo).returncode == 0
    a.edit("shop.py", "total(items, 0.2)", "total(items, 0.2, 'EUR')")
    return warned(a.edit("pricing.py", "def total(items, tax_rate):", "def total(items, tax_rate, currency):"))


ONCE = ('"""Charge for items."""', '"""Charge for items, once."""')
assert early_merges("early-fits", ONCE) == ""
assert early_merges("early-fits-committed", ONCE, commit_b=True, drop_b=True) == ""
for name, b_edit, drop_b in (("early-broken", ('"""Charge for items."""', '"""Charge for items."""\n    fee = total([1], 0.1)'), False),
                             ("early-conflict", ("total(items, 0.2)", "total(items, 0.25)"), False),
                             ("early-uncommitted-gone", ONCE, True)):
    said = early_merges(name, b_edit, drop_b=drop_b)
    assert "pricing.py#total" in said and "shop.py (checkout)" in said and "now requires `currency`" in said, (name, said)

# A test class and its method are both recorded as calling total(): only the method is named, right after A's
# edit and at the end of B's turn. The class is not told on its own at A's next edit either.
repo, store = scenario("early-method", base)
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.write("test_refunds.py", "from pricing import total\n\n\nclass TestRefund:\n    def test_refund(self):\n"
                           "        assert total([1], 0) == 1\n")
said = warned(a.edit("pricing.py", *NEW))
assert "    test_refunds.py (TestRefund.test_refund)\n" in said and "(TestRefund)" not in said, said
assert warned(a.edit("pricing.py", *NEW[::-1])) == "" and warned(a.edit("pricing.py", *NEW)) == ""
demo.commit(a.cwd, "a"), demo.commit(b.cwd, "b")
assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
said = json.loads(b.stop()[1].stdout)["reason"]
assert "    test_refunds.py (TestRefund.test_refund)\n" in said and "TestRefund," not in said, said

# The miss of the second live run (bench/results/live-contract/second-run/unpacks): B's test fills the queue
# through make_queue(*items), a helper in its own file that puts each argument on the queue it returns, and
# A's drain() now unpacks 3 values. A is warned right after its edit (the helper is read through the test's
# CALLS edge), and once B's test has landed on main, `premise check` on A names it in the other direction.
JOBS = ("def drain(q):\n    out = {}\n    while not q.empty():\n        job_id, payload = q.get()\n"
        "        out[job_id] = payload.upper()\n    return out\n")
repo, store = scenario("unpacks-helper", {"jobs.py": JOBS})
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.write("test_jobs.py", "import queue\n\nfrom jobs import drain\n\n\ndef make_queue(*items):\n    q = queue.Queue()\n"
                        "    for item in items:\n        q.put(item)\n    return q\n\n\nclass TestDrain:\n"
                        "    def test_two(self):\n        q = make_queue((1, 'a'), (2, 'b'))\n"
                        "        assert drain(q) == {1: 'A', 2: 'B'}\n")
UNPACK = "now unpacks what it reads from `q` into 3 values, not 2"
said = warned(a.edit("jobs.py", "job_id, payload = q.get()", "job_id, payload, queued_at = q.get()"))
assert "    test_jobs.py (TestDrain.test_two)\n" in said and UNPACK in said, said
demo.commit(b.cwd, "b")
assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
result = check.check(a.cwd)
assert [(f["caller_file"], f["caller"], f["verdict"], f["changes"]) for f in result["breaks"]] \
    == [("test_jobs.py", "TestDrain.test_two", "changed", [UNPACK])], result["breaks"]

# Both branches change the same function, a few lines apart, before either is merged. A is told right
# after its edit, with the function as git would merge it; told once; told again once B's version
# changes. B, whose edit came first, is told at the end of its turn, once. `premise check` lists it and still exits 0.
PLAN = ("def plan(blocks):\n    free = blocks - 2\n    reserve = 1\n    pad = 0\n    left = free - reserve\n"
        "    return left\n\n\ndef other():\n    return 1\n")
repo, store = scenario("overlap", {"plan.py": PLAN})
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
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
assert subprocess.run([sys.executable, "-m", "premise", "check"], cwd=a.cwd, capture_output=True,
                      env={**os.environ, "PYTHONPATH": str(ROOT)}).returncode == 0
# The same line changed two ways: git will report a conflict; A is shown B's version.
repo, store = scenario("overlap-conflict", {"plan.py": PLAN})
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.edit("plan.py", "blocks - 2", "blocks - 3")
said = warned(a.edit("plan.py", "blocks - 2", "blocks - 4"))
assert "Git will report a conflict in this function when the two branches are merged. plan() as branch b has it now:\n" \
       "    def plan(blocks):\n        free = blocks - 3\n" in said, said
# Both changed plan(), then git merged B into A's branch by hand (no hook saw the merge): B's version is
# already in A's branch, so `premise check` on A lists nothing. Before B commits, it is still listed.
repo, store = scenario("overlap-git-merged", {"plan.py": PLAN})
b, a = (demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in "ba")
b.edit("plan.py", "blocks - 2", "blocks - 3")
a.edit("plan.py", "return left", "return max(left, 0)")
assert [o["branch"] for o in check.check(a.cwd)["overlaps"]] == ["b"]
demo.commit(b.cwd, "b"), demo.commit(a.cwd, "a")
assert demo.git("merge", "--no-edit", "b", cwd=a.cwd).returncode == 0
assert check.check(a.cwd)["overlaps"] == []
# A forked after B was merged, so A started from B's version: nothing to say. Nor for another function in the file.
repo, store = scenario("overlap-merged", {"plan.py": PLAN})
b = demo.Session(demo.worktree(repo, "b"), "s-b", store)
b.edit("plan.py", "blocks - 2", "blocks - 3")
demo.commit(b.cwd, "b")
assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
a = demo.Session(demo.worktree(repo, "a"), "s-a", store)
assert warned(a.edit("plan.py", "return left", "return max(left, 0)")) == ""
c = demo.Session(demo.worktree(repo, "c"), "s-c", store)
assert warned(c.edit("plan.py", "return 1", "return 2")) == ""
assert c.stop()[1].stdout == "" and check.check(a.cwd)["overlaps"] == []

# `premise blame`: the recorded edit that wrote a line, its prompt and its callee;
# a line outside any function is the file's top-level code; after a change no
# hook saw, no recorded edit wrote the code on disk (exit 1), and the last one that did is named.
repo, store = scenario("blame", base)
s = demo.Session(repo, "s", store)
s.prompt("add refunds")
s.write("refunds.py", CALLER)


def blame(target):
    res = subprocess.run([sys.executable, "-m", "premise", "blame", target, "--json"], cwd=repo, capture_output=True,
                         text=True, env={**os.environ, "PYTHONPATH": str(ROOT)})
    return res.returncode, json.loads(res.stdout)["entries"][0]


code, e = blame("refunds.py:5")
assert code == 0 and (e["name"], e["edit"]["id"], e["edit"]["prompt"]) == ("refund", "s_01", "add refunds"), e
assert [(c["symbol"], c["base"]) for c in e["rests_on"]] == [("pricing.py#total", "same")], e["rests_on"]
code, e = blame("refunds.py:1")
assert code == 0 and (e["name"], e["edit"]["id"]) == ("<module>", "s_01"), e
(repo / "refunds.py").write_text(CALLER.replace("0.2", "0.25"))
code, e = blame("refunds.py:5")
assert code == 1 and e["edit"] is None and e["latest"]["id"] == "s_01", e

# Saved questions (premise/questions.cypher): each runs unchanged, with the
# parameters it documents, on the demo graph.
QUESTIONS = {}
for block in re.split(r"(?m)^// ## ", (ROOT / "premise" / "questions.cypher").read_text())[1:]:
    QUESTIONS[block.split("\n", 1)[0]] = ("// ## " + block, json.loads(re.search(r"(?m)^// Parameters: (\{.*?\})", block)[1]))
conn = relate.connect(str(ROOT / "examples" / "demo.rl"), read_only=True)
got = {name: [dict(r) for r in conn.execute(q, p)] for name, (q, p) in QUESTIONS.items()}
# A was warned at its edit about B's three callers: on branch a, `findings` lists them as WARNED.
warned = [dict(r) for r in conn.execute(QUESTIONS["findings"][0], {"branch": "a"})]
conn.close()
assert all(r["ts"] and r["told"] for r in warned) and sorted((r["kind"], r["edit"], r["target"], r["detail"]) for r in warned) == [
    ("WARNED", "sess-a_02", t, "kernels.py#convert_weights")
    for t in ("cpu.py#serve_on_cpu", "test_cpu.py#test_cpu_conversion_keeps_every_weight", "width_log.py#log_width")], warned
assert len(got) == 6 and all(got.values()), {name: len(rows) for name, rows in got.items()}
assert sorted((r["edit"], r["severity"]) for r in got["stale"]) == [(f"sess-b_0{i}", "signature") for i in (3, 4, 5)]
assert ["log_width", "convert_weights"] in [r["through"] for r in got["reaches"] if r["caller"] == "warm_up"], got["reaches"]

# Every example store (examples/*.rl, demo.rl included) matches its scenario replayed through the recorder again,
# times and commit ids aside, and its JSON copy for the graph page (site/graph-data/) matches a re-export of the store,
# with what the fresh run told the agent.
EX = runpy.run_path(str(ROOT / "examples" / "build.py"))
exporter = runpy.run_path(str(ROOT / "site" / "graph_export.py"))
export = exporter["export"]
# The page loads graph.js?v=<hash of the script and the data>, so a browser never pairs new HTML with an old cached
# script or old data. Run after any change to them.
assert exporter["stamped"]() == (exporter["version"](),) * 2, \
    f"graph.html and graph.js carry version {exporter['stamped']()}, the files are {exporter['version']()}: run .venv/bin/python site/graph_export.py"
regen = "run PYTHONPATH=$PWD .venv/bin/python examples/build.py"


def without_binds(lines):
    """A store's canon() lines without what PREMISE_BIND=cypher adds (recorder.TAKES, recorder.MADE): the example
    stores are built with the flag off, and with it on the rest of a fresh build must still match them."""
    if not recorder.bind():
        return lines
    out = []
    for line in lines:
        x = json.loads(line)
        if x[0] == "node" and set(x[1]) & {"Param", "Call"} or x[0] == "rel" and x[1] in ("PARAM", "TAKES", "MAKES", "TO", "PASSES"):
            continue
        if x[0] == "node" and "SymbolVersion" in x[1]:
            x[2] = {k: v for k, v in x[2].items() if k not in ("takes", "first", "vararg", "varkw")}
        out.append(json.dumps(x, sort_keys=True))
    return sorted(out)
assert EX["json_path"]("index").read_text() == EX["index"](), f"site/graph-data/index.json is out of date: {regen}"
assert sorted(p.name for p in (ROOT / "examples").glob("*.rl")) == sorted(EX["store_path"](e["name"]).name for e in EX["EXAMPLES"])
cli = EX["relate_cli"]()
for ex in EX["EXAMPLES"]:
    store = EX["store_path"](ex["name"])
    if ex.get("cli") and not cli:   # CI has the relate-db package but not the CLI that serves and pushes
        print(f"skipped recording {store.relative_to(ROOT)} again: it needs the Relate CLI. Checked only that its "
              "JSON copy matches it, with what the agent was told taken from that copy")
        told = EX["committed_told"](ex["name"])
    else:
        fresh, told = EX["record"](ex, W / f"example-{ex['name']}")
        assert without_binds(EX["canon"](fresh)) == EX["canon"](store), f"{store.relative_to(ROOT)} differs from a fresh build: {regen}"
    assert EX["json_path"](ex["name"]).read_text() == export(ex, store, told), \
        f"site/graph-data/{ex['name']}.json differs from {store.relative_to(ROOT)}: {regen}"

# `premise mcp` from a linked worktree serves the store in the main checkout,
# and an agent's read_cypher call with a saved question gets its rows.
if not cli:
    print("skipped premise mcp: the Relate CLI is not installed")
else:
    repo, _ = scenario("mcp", base)
    s = demo.Session(demo.worktree(repo, "x"), "s", repo / ".premise" / "store")  # where the hooks put it
    s.write("refunds.py", CALLER)
    asks = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "checks", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "read_cypher", "arguments": {"statement": QUESTIONS["rests_on"][0], "parameters": {"name": "total"}}}}]
    env = {k: v for k, v in os.environ.items() if k != "PREMISE_STORE"} | {"PYTHONPATH": str(ROOT)}
    res = subprocess.run([sys.executable, "-m", "premise", "mcp"], cwd=s.cwd, env=env, capture_output=True, text=True,
                         input="".join(json.dumps(m) + "\n" for m in asks), timeout=60)
    reply = json.loads(res.stdout.splitlines()[-1])["result"]
    rows = json.loads(reply["content"][0]["text"])["rows"]
    assert not reply["isError"] and [(r["branch"], r["edit"], r["file"], r["callers"], r["via"], r["defined_in"])
                                     for r in rows] == [("x", "s_01", "refunds.py", ["refund"], "import", "pricing.py")], res

# `premise check --from-git` on a clone with no recorded sessions, as a CI runner sees a pull request:
# git merges the branch without a conflict, the check rebuilds the record from the diff and exits 1.
paths = demo.build(W / "fromgit")
runner = W / "fromgit" / "runner"
for args, at in ((["clone", "-q", str(paths["repo"]), str(runner)], W), (["fetch", "-q", str(paths["repo"]), "b:b"], runner),
                 (["checkout", "-q", "b"], runner)):
    assert demo.git(*args, cwd=at).returncode == 0, args
env = {k: v for k, v in os.environ.items() if not k.startswith("PREMISE_")} | {"PYTHONPATH": str(ROOT)}
res = subprocess.run([sys.executable, "-m", "premise", "check", "--from-git", "--base", "origin/main", "--json"],
                     cwd=runner, env=env, capture_output=True, text=True)
found = json.loads(res.stdout)
assert res.returncode == 1 and sorted(f["file"] for f in found["findings"]) == ["cpu.py", "test_cpu.py", "width_log.py"], res
assert demo.git("merge", "--no-commit", "origin/main", cwd=runner).returncode == 0   # and git sees no conflict


# `premise check --from-git` where only git's merge shows whether a call still fits (false reports found by a
# scan of open pull requests, 2026-12-11), and the same shapes where it really does not, which must stay flagged.
def from_git(name, files, on_b, on_main):
    """Branch b and main each change `files` with plain git, no session; git merges the two without a conflict.
    `premise check --from-git` on b: (exit code, sorted (symbol, verdict) of its findings and breaks graded broken)."""
    repo, _ = scenario("open-pr-" + name, files)
    b = demo.worktree(repo, "b")
    for change, at in ((on_b, b), (on_main, repo)):
        change(at)
        demo.commit(at, "change")
    res = subprocess.run([sys.executable, "-m", "premise", "check", "--from-git", "--base", "main", "--json"], cwd=b,
                         env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True)
    out = json.loads(res.stdout)
    assert out["merges_cleanly"], name
    return res.returncode, sorted({(f["symbol"], f["verdict"]) for f in out["findings"] + out["breaks"] if f["verdict"] == "broken"})


def side(*ops):
    """A change to one checkout: ("mv", old, new) renames a file with git; (path, text) writes one."""
    def run(at):
        for op in ops:
            dest = at / (op[2] if op[0] == "mv" else op[0])
            dest.parent.mkdir(parents=True, exist_ok=True)
            if op[0] == "mv":
                assert demo.git("mv", op[1], op[2], cwd=at).returncode == 0
            else:
                dest.write_text(op[1])
    return run


TESTS = ("def helper(x):\n    return x\n\n\ndef test_helper():\n    assert helper(1) == 1\n\n\n"
         + "".join(f"def test_n{i}():\n    assert {i} + 1 == {i + 1}\n\n\n" for i in range(8)))
TWICE = "def test_helper_twice():\n    assert helper(helper(2)) == 2\n"
# 1. Main moves the test file; b edits a test, adds an import and adds a test that calls helper(). Git's merge puts
# b's edits in the moved file, next to helper(): nothing was removed (vllm #73292, #57336, #72699, #72273).
assert from_git("renamed-file", {"tests/t.py": TESTS},
                side(("tests/t.py", "import os\n\n" + TESTS.replace("helper(1) == 1", "helper(3) == 3") + TWICE)),
                side(("mv", "tests/t.py", "tests/unit/t.py"))) == (0, [])
# Still flagged: main moves the file and removes helper() (b's new test calls it in the moved file), and main moves a
# module that b's new file imports by its old name.
assert from_git("renamed-file-removed", {"tests/t.py": TESTS}, side(("tests/t.py", TESTS + TWICE)),
                side(("mv", "tests/t.py", "tests/unit/t.py"),
                     ("tests/unit/t.py", TESTS.split("\n\n\n", 2)[2]))) == (1, [("tests/t.py#helper", "broken")])
LIB = "def f(x):\n    return x\n\n\n" + "".join(f"def g{i}():\n    return {i}\n\n\n" for i in range(8))
assert from_git("renamed-module", {"pkg/__init__.py": "", "pkg/lib.py": LIB},
                side(("pkg/use.py", "from pkg.lib import f\n\n\ndef use():\n    return f(1)\n")),
                side(("mv", "pkg/lib.py", "pkg/core.py"))) == (1, [("pkg/lib.py#f", "broken")])
# 2. Two @overload stubs of one name in a Protocol, the file the same at the fork and on main: no finding
# (litellm #51413, #55816). Still flagged: an overloaded method whose parameters main really changed.
PROTO = ("from typing import Protocol, overload\n\n\nclass SupportsGet(Protocol):\n    @overload\n"
         "    def get(self, key: str) -> object: ...\n\n    @overload\n    def get(self, key: str, default: object) -> object: ...\n")
assert from_git("overloads", {"proto.py": PROTO, "other.py": "def other():\n    return 1\n"},
                side(("use.py", "from proto import SupportsGet\n\n\ndef read(m: SupportsGet):\n    return m.get('k', None)\n")),
                side(("other.py", "def other():\n    return 2\n"))) == (0, [])
STORE = ("from typing import overload\n\n\nclass Store:\n    @overload\n    def get(self, key: str) -> object: ...\n\n"
         "    @overload\n    def get(self, key: str, default: object) -> object: ...\n\n"
         "    def get(self, key, default=None):\n        return default\n")
assert from_git("overloads-changed", {"store.py": STORE},
                side(("use.py", "from store import Store\n\n\ndef read(s: Store):\n    return s.get('k', 1)\n")),
                side(("store.py", STORE.replace("key: str, default: object", "key: bytes").replace("key, default=None", "key")
                      .replace("return default", "return None")))) == (1, [("store.py#Store.get", "broken")])
# 3. A class without an __init__ of its own whose bases main changed: Premise cannot read how it is called, so it
# does not fail (scikit-learn #35466). Still flagged: a class whose own __init__ lost a parameter b passes.
CB = ("class Recording:\n    def __init__(self):\n        self.seen = []\n\n\nclass Mixin:\n    pass\n\n\n"
      "class Auto(Recording):\n    def on(self):\n        return 1\n")
assert from_git("class-bases", {"cb.py": CB},
                side(("test_cb.py", "from cb import Auto\n\n\ndef test_auto():\n    assert Auto().on() == 1\n")),
                side(("cb.py", CB.replace("class Auto(Recording):", "class Auto(Mixin, Recording):")))) == (0, [])
# Premise cannot read whether those calls fit (Auto has no __init__ of its own): the report says so, not that they fit.
text = subprocess.run([sys.executable, "-m", "premise", "check", "--from-git", "--base", "main"], cwd=W / "open-pr-class-bases" / "wt-b",
                      env={**os.environ, "PYTHONPATH": str(ROOT), "COLUMNS": "200"}, capture_output=True, text=True).stdout
assert "Premise could not read whether the calls fit" in text and "the class has no __init__ of its own" in text \
    and "Check those calls by hand" in text and "still fit" not in text and "Nothing in the calls" not in text, text
assert from_git("class-init", {"cart.py": "class Cart:\n    def __init__(self, items, owner):\n        self.items = items\n"},
                side(("use.py", "from cart import Cart\n\n\ndef make():\n    return Cart([], owner=1)\n")),
                side(("cart.py", "class Cart:\n    def __init__(self, items):\n        self.items = items\n"))) \
    == (1, [("cart.py#Cart", "broken")])
# 4. Main renames a function and keeps the old name bound to it (scikit-learn #35475): graded against the function the
# name holds. Still flagged: the same rename without the old name, and with it when the function lost a parameter.
IDX = "def _safe_indexing(x, i):\n    return x[i]\n"
USE = side(("use.py", "from idx import _safe_indexing\n\n\ndef first(x):\n    return _safe_indexing(x, 0)\n"))
for main, want in (("def safe_indexing(x, i):\n    return x[i]\n\n\n_safe_indexing = safe_indexing\n", (0, [])),
                   ("def safe_indexing(x, i):\n    return x[i]\n", (1, [("idx.py#_safe_indexing", "broken")])),
                   ("def safe_indexing(x):\n    return x[0]\n\n\n_safe_indexing = safe_indexing\n", (1, [("idx.py#_safe_indexing", "broken")]))):
    assert from_git(f"alias-{len(main)}", {"idx.py": IDX}, USE, side(("idx.py", main))) == want, main
# 5. A caller whose stored source does not parse (here: cut at the stored-text limit inside a string, so it fails under
# every Python version): its calls were not read, so the report says Premise could not read them, never that they fit.
LIB = "def load(path, mode):\n    if not path:\n        raise ValueError(path)\n    return open(path, mode)\n"
LONG = "from lib import load\n\n\ndef run():\n    note = \"" + "x" * (recorder.FUNCTION_CAP + 100) + "\"\n    return load('x.txt', 'r')\n"
assert from_git("caller-unread", {"lib.py": LIB}, side(("app.py", LONG)),
                side(("lib.py", LIB.replace("path, mode", "path").replace(", mode)", ")").replace("raise ValueError(path)", "return None")))) \
    == (0, [])  # a parameter removed, and what it returns and raises changed (contract.verdict names that part)
text = subprocess.run([sys.executable, "-m", "premise", "check", "--from-git", "--base", "main"], cwd=W / "open-pr-caller-unread" / "wt-b",
                      env={**os.environ, "PYTHONPATH": str(ROOT), "COLUMNS": "200"}, capture_output=True, text=True).stdout
assert "Premise could not read whether the calls fit" in text and "the code that calls it does not parse under Python " \
    f"{sys.version_info[0]}.{sys.version_info[1]}" in text and "still fit" not in text, text
# 6. Main moves a test directory and updates the test file's import of its conftest helpers; b adds a test that calls
# one. Git's merge puts b's test in the moved file, which imports the helper from its new path: nothing was removed
# (vllm #72465 with #68642). Still flagged above: a new file that imports a moved module by its old name.
HELP = "def gen(x):\n    return x\n\n\n" + "".join(f"def h{i}():\n    return {i}\n\n\n" for i in range(8))
USES = "from tests.rl.conftest import gen\n\n\n" + "".join(f"def test_n{i}():\n    assert gen({i}) == {i}\n\n\n" for i in range(8))
assert from_git("moved-conftest", {"tests/__init__.py": "", "tests/rl/__init__.py": "", "tests/rl/conftest.py": HELP,
                                   "tests/rl/test_a.py": USES},
                side(("tests/rl/test_a.py", USES + "def test_more():\n    assert gen(9) == 9\n")),
                side(("mv", "tests/rl", "tests/e2e/rl"),
                     ("tests/e2e/rl/test_a.py", USES.replace("tests.rl.conftest", "tests.e2e.rl.conftest")))) == (0, [])
# 7. b adds a recursive call inside a function it edits; main adds a required keyword-only parameter to that function
# in its header, far from b's lines. Git merges both; the recursive call lacks the parameter (pydantic-ai #16267 with
# #14712). Still flagged after the merge, not graded as b's own edit that calls nothing.
NOTE = "def note(source, *, tags, sealed):\n    \"\"\"A note.\"\"\"\n" + "".join(f"    v{i} = {i}\n" for i in range(6)) + "    return source\n"
assert from_git("recursive-call", {"framing.py": NOTE},
                side(("framing.py", NOTE.replace("    return source\n", "    if tags:\n        return note(source, tags=[], sealed=sealed)\n    return source\n"))),
                side(("framing.py", NOTE.replace("tags, sealed):", "tags, sealed, voiced):")))) == (1, [("framing.py#note", "broken")])
# 8. Main deletes a class and its import in a test file; b adds a test whose parametrize list names the class, a value
# and not a call. Git merges both; the merged test file names something it neither defines nor imports: NameError
# when pytest imports it (vllm #71722 with #72111).
LAYOUT = "class RangeLayout:\n    pass\n\n\nclass HeadLayout:\n    pass\n"
PARAM = ("import pytest\n\nfrom layout import HeadLayout, RangeLayout\n\n\n"
         "@pytest.mark.parametrize('cls', [RangeLayout, HeadLayout])\ndef test_a(cls):\n    assert cls\n\n\n"
         + "".join(f"def test_n{i}():\n    assert {i} + 1 == {i + 1}\n\n\n" for i in range(8)))
NEW_TEST = "@pytest.mark.parametrize('cls', [RangeLayout])\ndef test_b(cls):\n    assert cls\n"
MAIN = side(("layout.py", LAYOUT.split("\n\n\n")[1]),
            ("test_l.py", PARAM.replace("HeadLayout, RangeLayout", "HeadLayout").replace("[RangeLayout, HeadLayout]", "[HeadLayout]")))
assert from_git("removed-class-value", {"layout.py": LAYOUT, "test_l.py": PARAM}, side(("test_l.py", PARAM + NEW_TEST)), MAIN) \
    == (1, [("test_l.py#RangeLayout", "broken")])
text = subprocess.run([sys.executable, "-m", "premise", "check", "--from-git", "--base", "main"], cwd=W / "open-pr-removed-class-value" / "wt-b",
                      env={**os.environ, "PYTHONPATH": str(ROOT), "COLUMNS": "200"}, capture_output=True, text=True).stdout
assert "RangeLayout() in test_l.py was removed on main" in text and "test_b()" in text, text
# Not flagged: main keeps the name bound in that file under a try (a conditional import); the file has a star import;
# b's new line names the class only in annotations, which `from __future__ import annotations` leaves unevaluated.
TRY = "\n\ntry:\n    from layout import RangeLayout\nexcept ImportError:\n    RangeLayout = None\n"
assert from_git("removed-class-try", {"layout.py": LAYOUT, "test_l.py": PARAM}, side(("test_l.py", PARAM + NEW_TEST)),
                side(("test_l.py", PARAM.replace("from layout import HeadLayout, RangeLayout", "from layout import HeadLayout" + TRY)))) \
    == (0, [])
STAR = PARAM.replace("import pytest\n", "import pytest\n\nfrom helpers import *\n")
assert from_git("removed-class-star", {"layout.py": LAYOUT, "test_l.py": STAR, "helpers.py": "X = 1\n"}, side(("test_l.py", STAR + NEW_TEST)),
                side(("layout.py", LAYOUT.split("\n\n\n")[1]),
                     ("test_l.py", STAR.replace("HeadLayout, RangeLayout", "HeadLayout").replace("[RangeLayout, HeadLayout]", "[HeadLayout]")))) \
    == (0, [])
FUT = "from __future__ import annotations\n\n" + PARAM
assert from_git("removed-class-annotation", {"layout.py": LAYOUT, "test_l.py": FUT},
                side(("test_l.py", FUT + "def make(x: RangeLayout) -> RangeLayout:\n    return x\n")),
                side(("layout.py", LAYOUT.split("\n\n\n")[1]),
                     ("test_l.py", FUT.replace("HeadLayout, RangeLayout", "HeadLayout").replace("[RangeLayout, HeadLayout]", "[HeadLayout]")))) \
    == (0, [])

# 9. Main adds a required parameter to a method; b adds a test that calls it on a local variable annotated `Final` (or
# with the class in a string) and assigned from the class, in the test itself and in a function nested in it (litellm
# #50719 with #45907 and #50223).
STREAM = "class Streaming:\n    def start(self, raw):\n        return raw\n\n    def get(self, key):\n        return key\n"
NEW_START = side(("stream.py", STREAM.replace("start(self, raw)", "start(self, raw, body)")))
for test in ("    s: Final = Streaming()\n    s.start('x')\n",
             "    s: Final = Streaming()\n\n    def turn():\n        return s.start('x')\n\n    turn()\n",
             "    s: 'Streaming' = Streaming()\n    s.start('x')\n"):
    assert from_git(f"final-local-{len(test)}", {"stream.py": STREAM},
                    side(("test_s.py", f"from typing import Final\n\nfrom stream import Streaming\n\n\ndef test_s():\n{test}")),
                    NEW_START) == (1, [("stream.py#Streaming.start", "broken")]), test
# Not flagged: `.get` on a dict and a method on what a function returns, both annotated `Final`, while main changes
# Streaming.get; and a call that passes the new parameter.
assert from_git("final-dict", {"stream.py": STREAM},
                side(("test_s.py", "from typing import Final\n\nfrom stream import Streaming\n\n\ndef make():\n    return Streaming()\n\n\n"
                      "def test_s():\n    d: Final = dict()\n    m: Final = make()\n    return d.get('k'), m.get('k')\n")),
                side(("stream.py", STREAM.replace("get(self, key)", "get(self, key, default)")))) == (0, [])
assert from_git("final-fits", {"stream.py": STREAM},
                side(("test_s.py", "from typing import Final\n\nfrom stream import Streaming\n\n\ndef test_s():\n"
                      "    s: Final = Streaming()\n    s.start('x', body=None)\n")), NEW_START) == (0, [])

# 10. b renames a class (its method keeps its parameters) and updates the line in run() that makes one; main changes
# run() elsewhere, so main's run() still calls the method on the old class. Git's merge has b's line: the call reaches
# the renamed class's method and fits (litellm #50719 renames _RefusedTurns; #45907 and #50223 edit the caller).
# Still flagged: the same rename where the renamed class's method also lost the parameter the call passes.
TURNS = ("class Turns:\n    def hook(self, exc, data):\n        return data\n\n\n"
         "def run(x):\n    t = Turns()\n" + "".join(f"    v{i} = {i}\n" for i in range(8)) + "    return t.hook(x, {})\n")
MAIN_RUN = side(("turns.py", TURNS.replace("    return t.hook", "    v9 = 9\n    return t.hook")))
assert from_git("renamed-class", {"turns.py": TURNS},
                side(("turns.py", TURNS.replace("class Turns:", "class Failed:").replace("t = Turns()", "t = Failed()"))),
                MAIN_RUN) == (0, [])
assert from_git("renamed-class-changed", {"turns.py": TURNS},
                side(("turns.py", TURNS.replace("class Turns:", "class Failed:").replace("t = Turns()", "t = Failed()")
                      .replace("hook(self, exc, data)", "hook(self, data)"))),
                MAIN_RUN)[0] == 1

# 11. Main splits util.py into three files (no rename git can see) and changes the caller's import; b adds a call to
# price() with the same arguments. The merged call reaches rates.py#price and fits (litellm #57394 with #57961).
# Still flagged: the same split where price() also gains a required parameter.
FNS = {n: f"def {n}(x):\n    \"\"\"{n} of x.\"\"\"\n    y = x * 2\n    return y + {i}\n" for i, n in enumerate(("price", "rate", "fee"))}
UTIL = "\n\n".join(FNS.values())
SHOP = "from util import price\n\n\ndef total(x):\n    return price(x)\n"
NEW_CALL = side(("shop.py", SHOP + "\n\ndef tax(x):\n    return price(x) / 10\n"))
for name, fn in (("split-file", FNS["price"]), ("split-file-changed", FNS["price"].replace("price(x)", "price(x, cur)"))):
    split = side(*[(f"{n}s.py", fn if n == "price" else FNS[n]) for n in FNS],
                 ("shop.py", SHOP.replace("from util import", "from prices import")))
    def drop(at, split=split):
        split(at)
        (at / "util.py").unlink()
    assert from_git(name, {"util.py": UTIL, "shop.py": SHOP}, NEW_CALL, drop)[0] == (name != "split-file"), name

# 12. Module code longer than the recorder keeps (TEXT_CAP) makes an Engine at its top; main removes the class and that
# line; b adds a line at the end of the module. The merged module no longer calls Engine (litellm #50495 with #46730).
# Still flagged: b's added line itself makes an Engine.
APP = "from engine import Engine\n\nENGINE = Engine()\n" + "".join(f"VALUE_{i} = {i} * 2 + 1\n" for i in range(600))
NO_ENGINE = side(("engine.py", "class Other:\n    pass\n"), ("app.py", APP.replace("from engine import Engine\n\nENGINE = Engine()\n", "")))
for name, line in (("long-module", "LAST = 1\n"), ("long-module-call", "LAST = Engine()\n")):
    assert from_git(name, {"engine.py": "class Engine:\n    pass\n\n\nclass Other:\n    pass\n", "app.py": APP},
                    side(("app.py", APP + line)), NO_ENGINE)[0] == (name == "long-module-call"), name

# 13. Experimental, PREMISE_LANGS: languages other than Python. b adds a caller in a new file; main changes the
# function. A removed function is reported in every language; a changed one is graded on argument count in
# TypeScript, Go and Rust only, and a call that still fits (an optional parameter) is not reported as breaking,
# nor is a call to a function that only moved to another file.
TS = "export function total(items: number[], rate: number): number {\n  return items.length * rate;\n}\n"
TS_CALL = 'import { total } from "./pricing";\n\nexport function refund(items: number[]): number {\n  return total(items, 0.2);\n}\n'
GO = "package pkg\n\nfunc Width(n int) int {\n\treturn n * 2\n}\n\nfunc Old(n int) int {\n\treturn n\n}\n"
GO_CALL = "package pkg\n\nfunc Report(n int) int {\n\treturn Width(n) + Old(n)\n}\n"
RS = "pub fn total(items: &[i32]) -> f64 {\n    items.len() as f64\n}\n"
JS = "export function total(items, rate) {\n  return items.length * rate;\n}\n"
JS_CALL = 'import { total } from "./pricing.js";\n\nexport function refund(items) {\n  return total(items, 0.2);\n}\n'
JAVA = "class Pricing {\n  static int total(int a) {\n    return a;\n  }\n\n  static int keep(int a) {\n    return a;\n  }\n}\n"
OTHER = [  # name, files, b adds, main writes, findings graded broken with the flag on
    ("ts", {"src/pricing.ts": TS}, ("src/refunds.ts", TS_CALL), ("src/pricing.ts", TS.replace("rate: number)", "rate: number, currency: string)")),
     [("src/pricing.ts#total", "broken")]),
    ("ts-optional", {"src/pricing.ts": TS}, ("src/refunds.ts", TS_CALL), ("src/pricing.ts", TS.replace("rate: number)", "rate: number, currency?: string)")), []),
    ("go", {"pkg/width.go": GO}, ("pkg/report.go", GO_CALL), ("pkg/width.go", GO.split("func Old")[0].replace("(n int)", "(n, m int)")),
     [("pkg/width.go#Old", "broken"), ("pkg/width.go#Width", "broken")]),
    ("rust", {"src/pricing.rs": RS}, ("src/refunds.rs", "pub fn refund(items: &[i32]) -> f64 {\n    pricing::total(items)\n}\n"),
     ("src/pricing.rs", RS.replace("items: &[i32])", "items: &[i32], rate: f64)")), [("src/pricing.rs#total", "broken")]),
    ("go-moved", {"pkg/width.go": GO}, ("pkg/report.go", GO_CALL),  # Old moves to another file of the package: still there
     (("pkg/width.go", GO.split("func Old")[0]), ("pkg/old.go", "package pkg\n\nfunc Old(n int) int {\n\treturn n\n}\n")), []),
    ("js-changed", {"pricing.js": JS}, ("refunds.js", JS_CALL), ("pricing.js", JS.replace("(items, rate)", "(items, rate, currency)")), []),
    ("js-removed", {"pricing.js": JS + "\nexport function keep() {\n  return 1;\n}\n"}, ("refunds.js", JS_CALL),
     ("pricing.js", "export function keep() {\n  return 1;\n}\n"), [("pricing.js#total", "broken")]),
    ("java-removed", {"Pricing.java": JAVA}, ("Refunds.java", "class Refunds {\n  int refund(int a) {\n    return Pricing.total(a);\n  }\n}\n"),
     ("Pricing.java", JAVA.split("  static int total")[0] + "  static int keep" + JAVA.split("  static int keep")[1]),
     [("Pricing.java#Pricing.total", "broken")]),
]
for name, files, adds, writes, want in OTHER:
    assert from_git("off-" + name, files, side(adds), side(*(writes if isinstance(writes[0], tuple) else (writes,)))) == (0, []), name  # flag off: as before, nothing recorded
os.environ["PREMISE_LANGS"] = "1"
for name, files, adds, writes, want in OTHER:
    got = from_git("on-" + name, files, side(adds), side(*(writes if isinstance(writes[0], tuple) else (writes,))))
    assert got == (1 if want else 0, want), (name, got)
# The same through the hooks of two live sessions (b writes the caller, a edits the function), not from git.
got = race("langs-live", {"src/pricing.ts": TS}, lambda b: b.write("src/refunds.ts", TS_CALL),
           lambda a: a.edit("src/pricing.ts", "rate: number)", "rate: number, currency: string)"), full=True)
assert got == [("src/pricing.ts#total", "broken", ["now takes 3 arguments where a call passes 2"])], got
del os.environ["PREMISE_LANGS"]

shutil.rmtree(W)
print("all checks passed")
