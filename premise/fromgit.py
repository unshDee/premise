"""premise check --from-git: the check for a place with no recorded sessions, such as CI.

A pull request's runner never saw the agent work, so its store is empty. This
rebuilds the record from git: every file the branch changed since it forked
from the base goes through the real recorder as one Write (the file at the fork
point as what it replaced, the file now as what was written). The recorder
parses it, finds the calls, and links the edit to the version of each function
it calls, as it does for a live agent. `premise check` then runs unchanged.

The checkout must be at the branch's head, with the base ref fetched.

ponytail: one edit per file, no prompts and no reads, so the report cannot say
which prompt led to an edit. Python files only, as the recorder's parser.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from . import recorder


def record(cwd, base="main"):
    """Feed the branch's changed files to the recorder. Returns how many were recorded."""
    root, _, branch = recorder.git_context(Path(cwd).resolve())

    def git(*args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True)

    fork = git("merge-base", base, "HEAD").stdout.decode().strip()
    if not fork:
        raise RuntimeError(f"no common history between '{base}' and HEAD; fetch the base branch with its history")
    other = []
    if os.environ.get("PREMISE_LANGS"):  # experimental: other languages too
        from . import langs
        other = [f"*{s}" for s in langs.LANGS]
    sid, n = f"git:{branch[:40]}", 0
    for rel in git("diff", "--name-only", "--diff-filter=AM", fork, "HEAD", "--", "*.py", *other).stdout.decode().split("\n"):
        if not rel:
            continue
        before = git("show", f"{fork}:{rel}")
        n += 1
        payload = {"session_id": sid, "cwd": str(root), "hook_event_name": "PostToolUse", "tool_name": "Write",
                   "tool_use_id": f"{sid}_{n:03d}", "prompt_id": None,
                   "tool_input": {"file_path": str(root / rel), "content": (root / rel).read_text(errors="replace")},
                   "tool_response": {"filePath": str(root / rel), "type": "update" if before.returncode == 0 else "create",
                                     "originalFile": before.stdout.decode(errors="replace") if before.returncode == 0 else None}}
        r = subprocess.run([sys.executable, "-P", "-m", "premise.recorder"], input=json.dumps(payload), text=True,
                           capture_output=True, cwd=root, env={**os.environ, "PREMISE_TELL": "0"})
        if r.returncode:
            raise RuntimeError(f"recording {rel} failed: {r.stderr.strip()[:300]}")
    return n
