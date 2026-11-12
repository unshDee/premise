"""Replays synthesized Claude Code hook payloads through hooks/premise_hook.py.

Payload shapes follow the hooks reference (PreToolUse / PostToolUse input for
Read, Edit, Write; tool_response fields as seen in a live 2.1.322 session). No
live agent is involved: the driver performs the file change itself.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "premise_hook.py"


def hook(event, tool, tool_input, cwd, sid, tid, store, response=None):
    """Run the hook once; return (wall ms, CompletedProcess)."""
    payload = {"session_id": sid, "transcript_path": "/dev/null", "cwd": str(cwd),
               "permission_mode": "default", "hook_event_name": event, "tool_name": tool,
               "tool_input": tool_input, "tool_use_id": tid}
    if event == "PostToolUse":
        payload["tool_response"] = response or {}
    t = time.perf_counter()
    r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), text=True,
                       capture_output=True, env={**os.environ, "PREMISE_STORE": str(store)})
    ms = (time.perf_counter() - t) * 1000
    if r.returncode:
        print(f"hook failed ({tid}): {r.stderr.strip()}", file=sys.stderr)
    return ms, r


def read(cwd, sid, tid, store, path, **span):
    return hook("PostToolUse", "Read", {"file_path": str(Path(cwd) / path), **span},
                cwd, sid, tid, store)


def edit(cwd, sid, tid, store, path, old, new):
    f = Path(cwd) / path
    inp = {"file_path": str(f), "old_string": old, "new_string": new, "replace_all": False}
    src = f.read_bytes().decode()  # bytes, so CRLF survives the round trip
    assert src.count(old) == 1, f"{path}: old_string must match exactly once"
    f.write_bytes(src.replace(old, new).encode())
    return hook("PostToolUse", "Edit", inp, cwd, sid, tid, store, {"filePath": str(f), "originalFile": src.replace("\r\n", "\n")})  # as live


def write(cwd, sid, tid, store, path, content):
    f = Path(cwd) / path
    inp = {"file_path": str(f), "content": content}
    before = f.read_text() if f.exists() else None
    f.write_text(content)
    return hook("PostToolUse", "Write", inp, cwd, sid, tid, store,
                {"filePath": str(f), "type": "update" if before is not None else "create",
                 "originalFile": before})
