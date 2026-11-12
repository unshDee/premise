"""Regression checks for hook edge cases. Run: .venv/bin/python bench/checks.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import relate

import replay

ROOT = Path(__file__).resolve().parent.parent
W = Path(tempfile.mkdtemp(prefix="premise-checks-"))


def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=premise", "-c", "user.email=premise@example.invalid",
                           *args], cwd=cwd, check=True, capture_output=True, text=True)


def repo(name, files):
    r = W / name / "repo"
    r.mkdir(parents=True)
    for f, body in files.items():
        (r / f).write_bytes(body.encode())
    git("init", "-q", "-b", "main", cwd=r)
    return r, W / name / "store"


def rows(store, query):
    conn = relate.connect(str(store), read_only=True)
    out = [dict(r) for r in conn.execute(query)]
    conn.close()
    return out


# CRLF file: editing one function replaces exactly the version that was read.
r, store = repo("crlf", {"m.py": "def keep():\r\n    return 1\r\n\r\n\r\ndef change():\r\n    return 2\r\n"})
replay.read(r, "s", "t1", store, "m.py")
replay.edit(r, "s", "t2", store, "m.py", "return 2", "return 3")
read = {x["n"]: x["h"] for x in rows(store, "MATCH (:ToolCall {id:'t1'})-[:READ]->(v) RETURN v.name AS n, v.hash AS h")}
gone = rows(store, "MATCH (:ToolCall {id:'t2'})-[:REPLACED]->(v) RETURN v.name AS n, v.hash AS h")
wrote = rows(store, "MATCH (:ToolCall {id:'t2'})-[:WROTE]->(v) RETURN v.name AS n")
assert gone == [{"n": "change", "h": read["change"]}], gone
assert wrote == [{"n": "change"}], wrote
assert b"\r\n" in (r / "m.py").read_bytes()

# Branch is recorded per tool call, so a mid-session checkout does not rewrite history.
r, store = repo("branch", {"m.py": "def f():\n    return 1\n"})
git("add", "-A", cwd=r)
git("commit", "-qm", "base", cwd=r)
replay.read(r, "s", "t1", store, "m.py")
git("checkout", "-q", "-b", "other", cwd=r)
replay.write(r, "s", "t2", store, "n.py", "def g():\n    return 2\n")
got = rows(store, "MATCH (t:ToolCall) RETURN t.id AS id, t.branch AS b ORDER BY id")
assert got == [{"id": "t1", "b": "main"}, {"id": "t2", "b": "other"}], got

# Deeply nested expression: no RecursionError, the read is recorded.
r, store = repo("deep", {"big.py": "x = " + " + ".join(["f(1)"] * 3000) + "\n"})
assert replay.read(r, "s", "t1", store, "big.py")[1].returncode == 0
assert rows(store, "MATCH (:ToolCall {id:'t1'})-[:READ]->(v) RETURN v.calls AS c") == [{"c": ["f"]}]

# A payload the hook cannot process exits 1 (never 2) and is kept for replay.
r, store = repo("drop", {"m.py": "def f():\n    return 1\n"})
res = replay.hook("PostToolUse", "Edit", {"file_path": str(r / "m.py")}, r, "s", "t1", store, {"x": 1})[1]
assert res.returncode == 1, res.returncode
assert len((store.parent / "dropped.jsonl").read_text().splitlines()) == 1

# Store deleted while its .ready marker survives: constraints come back.
r, store = repo("marker", {"m.py": "def f():\n    return 1\n"})
replay.read(r, "s", "t1", store, "m.py")
shutil.rmtree(store)
replay.read(r, "s", "t2", store, "m.py")
assert len(rows(store, "SHOW CONSTRAINTS")) == 4

# The committed hook command works from a linked worktree, where .venv does not exist.
cmd = json.loads((ROOT / ".claude" / "settings.json").read_text())["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
wt = W / "wt"
git("worktree", "add", "-q", "--detach", str(wt), cwd=ROOT)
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
    git("worktree", "remove", "--force", str(wt), cwd=ROOT)

shutil.rmtree(W)
print("all checks passed")
