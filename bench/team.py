"""Two machines, one shared graph: each agent records into its own Premise store,
and `relate push` merges both stores into one Relate store served over HTTP.

    .venv/bin/python bench/team.py          # needs the `relate` CLI on PATH

Machine 1 has only agent A's session (it removes a parameter of convert_weights()).
Machine 2 has only agent B's session (it writes two callers that still pass it).
Neither store alone can connect the two. After both run `premise team`, one pattern
on the shared graph does: an edit REPLACED the version another branch's edit RESTS_ON.

Nothing here is Premise code for syncing: the merge keys are the uniqueness
constraints the recorder already declares, and versions are keyed by a hash of
their text, so the same function version from two machines is one node.

ponytail: the shared server is a second Relate store on loopback with no auth. A
Neo4j or Aura database takes the same `relate push --to`; that is not run here.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from premise import team  # noqa: E402
from premise.demo import Session, commit, new_repo, worktree  # noqa: E402

PLAN = ("def plan(blocks):\n    free = blocks - 2\n    reserve = 1\n    pad = 0\n    left = free - reserve\n"
        "    return left\n")

def main():
    if not shutil.which("relate"):
        sys.exit("the relate CLI is not on PATH")
    run = Path(tempfile.mkdtemp(prefix="premise-team-"))
    repo, _ = new_repo(run)
    (repo / "plan.py").write_text(PLAN)                   # both agents also change plan(), a few lines apart
    commit(repo, "plan")
    one, two, shared = run / "machine-1-store", run / "machine-2-store", run / "shared"
    call = 'convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")'

    b = Session(worktree(repo, "b"), "sess-b", two)       # machine 2
    b.edit("plan.py", "blocks - 2", "blocks - 3")
    b.prompt("Serve 8-bit weights on the CPU path and log the width each layer is served at.")
    b.read("kernels.py")
    b.read("cpu.py")
    b.edit("cpu.py", "CPU_THREADS = 8\n",
           f"from kernels import convert_weights\n\nCPU_THREADS = 8\n\n\ndef serve_on_cpu(layer):\n    return {call}\n")
    b.write("width_log.py", f"from kernels import convert_weights\n\n\ndef log_width(layer):\n    return {call}\n")
    b.stop()

    a = Session(worktree(repo, "a"), "sess-a", one)       # machine 1
    a.prompt("Remove 8-bit activation support from convert_weights(); nothing uses it.")
    a.read("kernels.py")
    a.edit("kernels.py", "def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):",
           "def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):")
    a.edit("plan.py", "return left", "return max(left, 0)")
    a.stop()

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(["relate", "serve", "-d", str(shared), "--http", str(port), "--auth", "none"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        os.environ["PREMISE_TEAM"] = url     # the end-of-turn hook now pushes and asks
        said = lambda session: (lambda out: json.loads(out)["reason"] if out.strip() else "")(session.stop()[1].stdout)  # noqa: E731
        first = said(a)                      # machine 1's turn ends; machine 2 has not pushed yet
        hook_b = said(b)                     # machine 2's turn ends: its agent is told
        repeat = said(b)                     # told once only
        hook_a = said(a)                     # machine 1's next turn ends: its agent is told too
        second = team.team(two, url, "b")    # the command, by hand
        third = team.team(one, url, "a")     # and its push adds nothing
    finally:
        server.terminate()
        server.wait()

    assert first == "" and repeat == "", (first, repeat)
    assert "convert_weights() in kernels.py was changed on branch a (its parameters changed); cpu.py here" in hook_b, hook_b
    assert "width_log.py on branch b still uses the old version" in hook_a, hook_a
    # The function both changed: each agent is told, with the function as git would merge it, and only as that.
    for hook, other in ((hook_b, "a"), (hook_a, "b")):
        assert f"Premise: branch {other} has also changed plan() in plan.py since you both started from the same version.\n" \
               "Git would merge the two changes without a conflict." in hook, hook
        assert "        free = blocks - 3\n" in hook and "        return max(left, 0)\n" in hook and "plan() in plan.py was changed" not in hook, hook
    assert [(r["symbol"], r["branch"], r["verdict"]) for r in second["overlaps"]] == [("plan.py#plan", "a", "merges")], second
    assert team.render(second, "b").endswith("  plan() in plan.py on branch a: git would merge the two changes without a conflict\n")
    assert [(r["function"], r["file"], r["branch"]) for r in second["relies"]] == [
        ("convert_weights", "cpu.py", "a"), ("convert_weights", "width_log.py", "a")], second
    assert second["relies"][0]["prompt"].startswith("Remove 8-bit activation support"), second
    assert [(r["function"], r["file"], r["branch"]) for r in third["relied_on"]] == [
        ("convert_weights", "cpu.py", "b"), ("convert_weights", "width_log.py", "b")], third
    created = json.dumps(third["pushed"]).replace(" ", "")
    assert '"created":0' in created and not any(f'"created":{d}' in created for d in "123456789"), created
    print("machine 1's turn ends first: its agent is told nothing")
    print("machine 2's turn ends. Its agent is told:\n" + hook_b + "\n")
    print("machine 2's next turn ends: nothing is repeated")
    print("machine 1's next turn ends. Its agent is told:\n" + hook_a + "\n")
    print("the second push from machine 1 created nothing")
    shutil.rmtree(run, ignore_errors=True)


if __name__ == "__main__":
    main()
