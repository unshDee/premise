"""Replays synthesized Claude Code hook payloads through the real recorder,
and builds the demo race used by `premise demo` and bench/race.py.

Payload shapes match what Claude Code 2.1.322 sent in a live session. No live
agent is involved here: the driver performs each file change itself.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).resolve().parent / "fixture"  # shipped as package data


def hook(payload, store):
    """Run the recorder once on `payload`; return (wall ms, CompletedProcess)."""
    env = {**os.environ, "PREMISE_STORE": str(store), "PYTHONPATH": str(REPO_ROOT)}
    t = time.perf_counter()
    r = subprocess.run([sys.executable, "-m", "premise.recorder"], input=json.dumps(payload),
                       text=True, capture_output=True, env=env)
    ms = (time.perf_counter() - t) * 1000
    if r.returncode:
        print(f"hook failed ({payload.get('tool_use_id')}): {r.stderr.strip()}", file=sys.stderr)
    return ms, r


def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=premise", "-c", "user.email=premise@example.invalid",
                           *args], cwd=cwd, capture_output=True, text=True)


class Session:
    """One agent session in `cwd`, recording through the hook into `store`."""

    def __init__(self, cwd, sid, store):
        self.cwd, self.sid, self.store, self.n, self.pid = Path(cwd), sid, Path(store), 0, None

    def _payload(self, event, **extra):
        return {"session_id": self.sid, "transcript_path": "/dev/null", "cwd": str(self.cwd),
                "permission_mode": "default", "hook_event_name": event, "prompt_id": self.pid, **extra}

    def _tool(self, tool, tool_input, response):
        self.n += 1
        return hook(self._payload("PostToolUse", tool_name=tool, tool_input=tool_input,
                                  tool_response=response, tool_use_id=f"{self.sid}_{self.n:02d}"),
                    self.store)

    def prompt(self, text):
        self.pid = f"{self.sid}_p{self.n}"
        return hook(self._payload("UserPromptSubmit", prompt=text), self.store)

    def stop(self):
        return hook(self._payload("Stop"), self.store)

    def read(self, path, **span):
        return self._tool("Read", {"file_path": str(self.cwd / path), **span}, {})

    def edit(self, path, old, new):
        f = self.cwd / path
        src = f.read_bytes().decode()  # bytes, so CRLF survives the round trip
        assert src.count(old) == 1, f"{path}: old_string must match exactly once"
        f.write_bytes(src.replace(old, new).encode())
        return self._tool("Edit", {"file_path": str(f), "old_string": old, "new_string": new,
                                   "replace_all": False},
                          {"filePath": str(f), "originalFile": src.replace("\r\n", "\n")})  # as live

    def write(self, path, content):
        f = self.cwd / path
        before = f.read_text() if f.exists() else None
        f.write_text(content)
        return self._tool("Write", {"file_path": str(f), "content": content},
                          {"filePath": str(f), "type": "update" if before is not None else "create",
                           "originalFile": before})


def new_repo(run, files=None):
    """Fresh git repo at run/repo (fixture files by default) and a store path beside it."""
    run = Path(run).resolve()
    repo = run / "repo"
    if files is None:
        shutil.copytree(FIXTURE, repo, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        repo.mkdir(parents=True)
        for name, body in files.items():
            (repo / name).write_bytes(body.encode())
    git("init", "-q", "-b", "main", cwd=repo)
    git("add", "-A", cwd=repo)
    git("commit", "-qm", "base", cwd=repo)
    return repo, run / "store"


def worktree(repo, branch):
    wt = repo.parent / f"wt-{branch}"
    git("worktree", "add", "-q", str(wt), "-b", branch, cwd=repo)
    return wt


def commit(wt, message):
    git("add", "-A", cwd=wt)
    git("commit", "-qm", message, cwd=wt)


def build(run):
    """The race: A changes total()'s signature and lands on main; B, in another
    worktree from the same base, adds callers of the old signature in files A
    never touches; C (control) edits a different function in the same file.
    Returns {"repo", "store", "a", "b", "c"} paths. B and C are left unmerged."""
    shutil.rmtree(run, ignore_errors=True)
    repo, store = new_repo(run)

    b = Session(worktree(repo, "b"), "sess-b", store)
    b.prompt("Add refunds, a small CLI demo and tax-inclusive shipping.")
    b.read("pricing.py")                    # whole-file read, as Claude's Read usually is
    b.read("shipping.py")
    b.edit("shipping.py", "FLAT_RATE = 4.99\n",
           "from pricing import total\n\nFLAT_RATE = 4.99\n\n\n"
           "def shipping_with_tax(items):\n    return total(items, 0.2) + shipping_cost(items)\n")  # stale
    b.write("refunds.py", "from pricing import total\n\n\n"
            "def refund_total(items):\n    return -total(items, 0.2)\n")                             # stale
    b.write("cli.py", "from pricing import total\n\nprint(total([('demo', 10.0)], 0.2))\n")         # stale
    b.edit("shipping.py", 'return f"Ship to: {name}"', 'return f"Deliver to: {name}"')             # fine
    b.write("support.py", "from refunds import refund_total\n\n\n"
            "def goodwill_credit(items):\n    return refund_total(items) / 2\n")  # built on a stale edit
    b.stop()

    a = Session(worktree(repo, "a"), "sess-a", store)
    a.prompt("Add an optional discount to total() and make tax_rate keyword-only.")
    a.read("pricing.py")
    a.edit("pricing.py", "def total(items, tax_rate):", "def total(items, *, tax_rate, discount=0.0):")
    a.edit("pricing.py", "return round(subtotal * (1 + tax_rate), 2)",
           "return round(subtotal * (1 - discount) * (1 + tax_rate), 2)")
    for f in ("cart.py", "invoice.py", "report.py"):
        a.read(f)
        a.edit(f, "total(items, 0.2)", "total(items, tax_rate=0.2)")
    a.stop()

    c = Session(worktree(repo, "c"), "sess-c", store)
    c.prompt("Show thousands separators in format_money().")
    c.read("pricing.py")
    c.edit("pricing.py", 'return f"{amount:.2f} {CURRENCY}"', 'return f"{amount:,.2f} {CURRENCY}"')
    c.stop()

    for s, msg in ((a, "total(): keyword-only tax_rate, optional discount"),
                   (b, "refunds, cli demo, shipping with tax"), (c, "format_money: thousands separators")):
        commit(s.cwd, msg)
    assert git("merge", "--no-edit", "a", cwd=repo).returncode == 0  # A lands first
    return {"repo": repo, "store": store, "a": a.cwd, "b": b.cwd, "c": c.cwd}


def resolve(paths):
    """What happens next: at the end of B's next turn the Stop hook tells B about
    the three stale edits; B merges main and updates its callers. Returns the
    text the hook handed to the agent."""
    b = Session(paths["b"], "sess-b", paths["store"])
    b.n, b.pid = 7, "sess-b_p0"
    out = b.stop()[1].stdout
    told = json.loads(out)["reason"] if out.strip() else ""
    assert git("merge", "--no-edit", "main", cwd=b.cwd).returncode == 0
    b.edit("shipping.py", "total(items, 0.2)", "total(items, tax_rate=0.2)")
    b.edit("refunds.py", "total(items, 0.2)", "total(items, tax_rate=0.2)")
    b.edit("cli.py", "total([('demo', 10.0)], 0.2)", "total([('demo', 10.0)], tax_rate=0.2)")
    b.stop()
    commit(b.cwd, "update callers of total() to the new signature")
    return told
