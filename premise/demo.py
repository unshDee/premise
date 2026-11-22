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

    def bash(self, event):
        """One half of a Bash call: "PreToolUse", then, once the caller has changed
        files itself, "PostToolUse". ponytail: not captured from a live session."""
        self.n += event == "PreToolUse"
        return hook(self._payload(event, tool_name="Bash", tool_input={"command": "true"},
                                  tool_use_id=f"{self.sid}_{self.n:02d}"), self.store)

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
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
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


def build(run, first="a"):
    """The race, modelled on vllm-project/vllm #65542 and #63711, which merged
    cleanly and broke the main branch (fixed in #65810). A removes the
    `input_dtype` parameter of convert_weights(); B, in another worktree from
    the same base, adds callers that still pass it, in files A never touches;
    C (control) edits a different function in the same file. `first` (A by
    default) lands on main; the others are left unmerged.
    Returns {"repo", "store", "a", "b", "c"} paths, and in "warned" the text
    the hook handed A right after its first edit.
    ponytail: in the real case B also edited the function A changed; here it does not."""
    shutil.rmtree(run, ignore_errors=True)
    repo, store = new_repo(run)
    call = 'convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")'

    b = Session(worktree(repo, "b"), "sess-b", store)
    b.prompt("Serve 8-bit weights on the CPU path and log the width each layer is served at.")
    b.read("kernels.py")                    # whole-file read, as Claude's Read usually is
    b.read("cpu.py")
    b.edit("cpu.py", "CPU_THREADS = 8\n",
           "from kernels import convert_weights\n\nCPU_THREADS = 8\n\n\n"
           f"def serve_on_cpu(layer):\n    return {call}\n")                                       # stale
    b.write("width_log.py", "from kernels import convert_weights, describe\n\n\n"
            f"def log_width(layer):\n    packed = {call}\n"
            '    return describe("cpu", layer["bits"]), len(packed["weights"])\n')                  # stale
    b.write("test_cpu.py", "from kernels import convert_weights\n\n\n"
            "def test_cpu_conversion_keeps_every_weight():\n"
            '    layer = {"weights": [0.5, 1.0], "scale": 0.5}\n'
            f'    assert len({call}["weights"]) == 2\n')                                           # stale
    b.edit("cpu.py", 'return f"CPU path: {name}"', 'return f"CPU: {name}"')                         # fine
    b.write("warmup.py", "from width_log import log_width\n\n\n"
            "def warm_up(layers):\n    return [log_width(x) for x in layers]\n")  # built on a stale edit
    b.stop()

    a = Session(worktree(repo, "a"), "sess-a", store)
    a.prompt("Remove 8-bit activation support from convert_weights(); nothing uses it.")
    a.read("kernels.py")
    warned = a.edit("kernels.py", "def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):",
                    "def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):")[1].stdout  # B's callers exist
    warned = json.loads(warned)["hookSpecificOutput"]["additionalContext"] if warned.strip() else ""
    a.edit("kernels.py", '    if input_dtype == "int8":\n        packed = repack_int8(packed)\n', "")
    for f in ("loader.py", "export.py", "benchmark.py"):
        a.read(f)
        a.edit(f, ", input_dtype=None)", ")")
    a.stop()

    c = Session(worktree(repo, "c"), "sess-c", store)
    c.prompt("Drop the colon from the load-time path name.")
    c.read("kernels.py")
    c.edit("kernels.py", 'return f"{backend}: W{num_bits}A16"', 'return f"{backend} W{num_bits}A16"')
    c.stop()

    for s, msg in ((a, "convert_weights(): remove input_dtype and the 8-bit activation path"),
                   (b, "CPU path: serve 8-bit weights, log the width"), (c, "describe: no colon")):
        commit(s.cwd, msg)
    assert git("merge", "--no-edit", first, cwd=repo).returncode == 0
    return {"repo": repo, "store": store, "a": a.cwd, "b": b.cwd, "c": c.cwd, "warned": warned}


def resolve(paths):
    """What happens next: at the end of B's next turn the Stop hook tells B about
    the three stale edits; B merges main and updates its callers. Returns the
    text the hook handed to the agent."""
    b = Session(paths["b"], "sess-b", paths["store"])
    b.n, b.pid = 7, "sess-b_p0"
    out = b.stop()[1].stdout
    told = json.loads(out)["reason"] if out.strip() else ""
    assert git("merge", "--no-edit", "main", cwd=b.cwd).returncode == 0
    for f in ("cpu.py", "width_log.py", "test_cpu.py"):
        b.edit(f, ', input_dtype="bf16")', ")")
    b.stop()
    commit(b.cwd, "stop passing input_dtype to convert_weights()")
    return told


def tell(paths, branch):
    """The text the Stop hook hands `branch`'s agent at the end of its next turn."""
    out = Session(paths[branch], f"sess-{branch}", paths["store"]).stop()[1].stdout
    return json.loads(out)["reason"] if out.strip() else ""
