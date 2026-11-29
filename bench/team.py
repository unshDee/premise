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
Prompt text is not pushed unless PREMISE_TEAM_SEND_PROMPTS=1, and two clones with
a branch of the same name stay two branches on the shared graph (same_name()).

ponytail: the shared server is a second Relate store on loopback with no auth. A
Neo4j or Aura database is reached at its https:// Query API address; this file does
not run that (it needs an account). One run by hand: bench/results/aura-team.md.
"""
import contextlib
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
from premise.demo import Session, commit, git, new_repo, worktree  # noqa: E402

PLAN = ("def plan(blocks):\n    free = blocks - 2\n    reserve = 1\n    pad = 0\n    left = free - reserve\n"
        "    return left\n")
SIG = ("def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):",
       "def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):")
CALLER = ('from kernels import convert_weights\n\n\ndef log_width(layer):\n'
          '    return convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")\n')


@contextlib.contextmanager
def serve(shared):
    """`relate serve` on a free loopback port, no auth; stopped on exit."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = subprocess.Popen(["relate", "serve", "-d", str(shared), "--http", str(port), "--auth", "none"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.terminate()
        server.wait()


def same_name(run):
    """Two clones of one repository, each on a branch called `feature`, each with its own store.
    Clone 1 removes a parameter; clone 2 writes a caller that still passes it. Before the shared
    graph named a branch after its clone, both were branch `feature` there, so neither was told."""
    run.mkdir()
    repo, _ = new_repo(run)
    stores = []
    for n in (1, 2):
        git("clone", "-q", str(repo), str(run / f"clone-{n}"), cwd=run)
        git("checkout", "-q", "-b", "feature", cwd=run / f"clone-{n}")
        stores.append(run / f"clone-{n}-store" / "store")
    one = Session(run / "clone-1", "sess-c1", stores[0])
    one.read("kernels.py")
    one.edit("kernels.py", *SIG)
    two = Session(run / "clone-2", "sess-c2", stores[1])
    two.read("kernels.py")
    two.write("width_log.py", CALLER)
    with serve(run / "shared-2") as url:
        first = team.team(stores[0], url, "feature")
        told = team.team(stores[1], url, "feature")
        again = team.team(stores[1], url, "feature")   # the same branch from the same clone again: one branch
        branches = team.ask(url, "MATCH (t:ToolCall) RETURN DISTINCT t.branch AS b ORDER BY b", {})
    assert first["relies"] == first["relied_on"] == [], first
    assert [(r["function"], r["file"], r["branch"], r["change"]) for r in told["relies"]] == [
        ("convert_weights", "width_log.py", "feature in another clone", "signature")], told
    assert "was changed on branch feature in another clone (its parameters changed); width_log.py here" in team.render(told, "feature")
    assert again["relies"] == told["relies"] and '"created":0' in json.dumps(again["pushed"]).replace(" ", ""), again
    ids = [team.clone_id(s) for s in stores]
    assert ids[0] != ids[1] and [r["b"] for r in branches] == sorted(f"feature@{i}" for i in ids), branches
    print("two clones, both on branch feature: clone 2's agent is told about clone 1's change")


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

    with serve(shared) as url:
        os.environ["PREMISE_TEAM"] = url     # the end-of-turn hook now pushes and asks
        said = lambda session: (lambda out: json.loads(out)["reason"] if out.strip() else "")(session.stop()[1].stdout)  # noqa: E731
        first = said(a)                      # machine 1's turn ends; machine 2 has not pushed yet
        hook_b = said(b)                     # machine 2's turn ends: its agent is told
        repeat = said(b)                     # told once only
        hook_a = said(a)                     # machine 1's next turn ends: its agent is told too
        second = team.team(two, url, "b")    # the command, by hand
        third = team.team(one, url, "a")     # and its push adds nothing
        # A prompt's text stays on the machine that recorded it; its node and the links to it are pushed.
        prompts = team.ask(url, "MATCH (q:Prompt) OPTIONAL MATCH (t:ToolCall {prompt: q.id}) "
                                "RETURN q.id AS id, q.text AS text, count(t) AS edits ORDER BY id", {})
        os.environ["PREMISE_TEAM_SEND_PROMPTS"] = "1"
        sent = team.team(one, url, "a")      # opted in: now it is pushed
        opted = team.ask(url, "MATCH (q:Prompt {id: 'sess-a_p0'}) RETURN q.text AS text", {})
        del os.environ["PREMISE_TEAM_SEND_PROMPTS"], os.environ["PREMISE_TEAM"]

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
    assert len(prompts) == 2 and all(p["text"] is None and p["edits"] for p in prompts), prompts
    assert second["relies"][0]["prompt"] is None, second
    assert [r["prompt"] for r in sent["relied_on"]] == [None, None], sent  # B's prompt was never sent: B did not opt in
    assert opted == [{"text": "Remove 8-bit activation support from convert_weights(); nothing uses it."}], opted
    assert [(r["function"], r["file"], r["branch"]) for r in third["relied_on"]] == [
        ("convert_weights", "cpu.py", "b"), ("convert_weights", "width_log.py", "b")], third
    created = json.dumps(third["pushed"]).replace(" ", "")
    assert '"created":0' in created and not any(f'"created":{d}' in created for d in "123456789"), created
    print("machine 1's turn ends first: its agent is told nothing")
    print("machine 2's turn ends. Its agent is told:\n" + hook_b + "\n")
    print("machine 2's next turn ends: nothing is repeated")
    print("machine 1's next turn ends. Its agent is told:\n" + hook_a + "\n")
    print("the second push from machine 1 created nothing")
    print("no prompt text reached the shared graph until PREMISE_TEAM_SEND_PROMPTS=1")
    same_name(run / "same-name")
    try:  # a Bolt address is refused before anything is sent, with the address to use instead
        team.team(one, "neo4j+s://abcd1234.databases.neo4j.io", "a")
        raise AssertionError("a Bolt address was accepted")
    except RuntimeError as e:
        assert "https://<instance id>.databases.neo4j.io" in str(e), e
    shutil.rmtree(run, ignore_errors=True)


if __name__ == "__main__":
    main()
