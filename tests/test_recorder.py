"""The recorder (premise.recorder) run as the hooks run it, on payloads from Claude Code, Codex and Antigravity."""
import contextlib
import io
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

from premise import check, demo

from helpers import BASE, CALLER, PRICING, ROOT

NOTE_CALLS_TOTAL = "from pricing import total\n\n\ndef note():\n    return total([], 0.2)\n"


def test_parallel_bash_calls_take_turns(scenario):
    """Agents run Bash calls in parallel: the hooks in one worktree take turns instead of failing on git's index lock."""
    repo, store = scenario("bash-parallel", BASE)
    s = demo.Session(repo, "s", store)
    with ThreadPoolExecutor(4) as pool:
        for event in ("PreToolUse", "PostToolUse"):
            assert [r.returncode for _, r in pool.map(lambda _: s.bash(event), range(4))] == [0] * 4
    assert not (store.parent / "dropped.jsonl").exists()


def test_crlf_edit_replaces_the_version_read(scenario):
    """CRLF file: editing one function replaces exactly the version that was read."""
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


def test_branch_recorded_per_tool_call(scenario):
    """Branch is recorded per tool call, and the prompt is linked to it."""
    repo, store = scenario("branch", {"m.py": "def f():\n    return 1\n"})
    s = demo.Session(repo, "s", store)
    s.prompt("do the thing")
    s.read("m.py")
    demo.git("checkout", "-q", "-b", "other", cwd=repo)
    s.write("n.py", "def g():\n    return 2\n")
    got = check.read(repo, "MATCH (t:ToolCall) MATCH (q:Prompt {id: t.prompt}) RETURN t.id AS id, t.branch AS b, q.text AS p ORDER BY id")
    assert got == [{"id": "s_01", "b": "main", "p": "do the thing"}, {"id": "s_02", "b": "other", "p": "do the thing"}], got


def test_deeply_nested_expression(scenario):
    """Deeply nested expression: no RecursionError, the read is recorded."""
    repo, store = scenario("deep", {"big.py": "x = " + " + ".join(["f(1)"] * 3000) + "\n"})
    s = demo.Session(repo, "s", store)
    assert s.read("big.py")[1].returncode == 0
    assert check.read(repo, "MATCH (:ToolCall {id:'s_01'})-[:READ]->(v) RETURN v.calls AS c") == [{"c": ["f"]}]


def test_unprocessable_payload_is_kept(scenario):
    """A payload the recorder cannot process exits 1 (never 2) and is kept for replay."""
    repo, store = scenario("drop", {"m.py": "def f():\n    return 1\n"})
    with contextlib.redirect_stderr(io.StringIO()):  # demo.hook prints the failure this case expects
        res = demo.Session(repo, "s", store)._tool("Edit", {"file_path": str(repo / "m.py")}, {"x": 1})[1]
    assert res.returncode == 1, res.returncode
    assert len((store.parent / "dropped.jsonl").read_text().splitlines()) == 1


def test_constraints_come_back_after_store_deleted(scenario):
    """Store deleted while its .ready marker survives: constraints come back."""
    repo, store = scenario("marker", {"m.py": "def f():\n    return 1\n"})
    s = demo.Session(repo, "s", store)
    s.read("m.py")
    s.stop()
    shutil.rmtree(store)
    s.read("m.py")
    assert len(check.read(repo, "SHOW CONSTRAINTS")) == 6


def test_hook_command_from_linked_worktree(tmp_path):
    """The committed hook command works from a linked worktree, where .venv does not exist."""
    cmd = json.loads((ROOT / "hooks" / "settings.example.json").read_text())["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    wt = tmp_path / "wt"
    assert demo.git("worktree", "add", "-q", "--detach", str(wt), cwd=ROOT).returncode == 0
    try:
        payload = {"session_id": "s", "cwd": str(wt), "hook_event_name": "PostToolUse", "tool_name": "Read",
                   "tool_input": {"file_path": str(wt / "README.md")}, "tool_response": {}, "tool_use_id": "t1"}
        for project_dir in (wt, ROOT):
            res = subprocess.run(cmd, shell=True, input=json.dumps(payload), text=True, capture_output=True,
                                 env={**os.environ, "CLAUDE_PROJECT_DIR": str(project_dir),
                                      "PREMISE_STORE": str(tmp_path / "wt-store")})
            assert res.returncode == 0, res.stderr
        assert not (wt / ".venv").exists()
    finally:
        demo.git("worktree", "remove", "--force", str(wt), cwd=ROOT)


def test_antigravity_payloads(scenario):
    """agy (Antigravity CLI) payloads: no originalFile, different tool names, "continue" not "block"."""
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
    (wt / "notes.py").write_text(NOTE_CALLS_TOTAL)
    agy("PostToolUse", "edit_file", Path=str(wt / "notes.py"), Target="def note():\n    return 1",
        Replacement=NOTE_CALLS_TOTAL.rstrip("\n"))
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


def test_codex_apply_patch(scenario):
    """Codex payloads: Claude-shaped, but every edit is one apply_patch call covering several files."""
    repo, store = scenario("codex", {"pricing.py": PRICING, "notes.py": "def note():\n    return 1\n"})
    wt = demo.worktree(repo, "b")
    a = demo.Session(demo.worktree(repo, "a"), "s-a", store)
    (wt / "refunds.py").write_text(CALLER)
    (wt / "notes.py").write_text(NOTE_CALLS_TOTAL)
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

