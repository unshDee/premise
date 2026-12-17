"""`premise blame`, `premise mcp`, and the saved questions of premise/questions.cypher."""
import json
import shutil
from pathlib import Path

import pytest
import relate

from premise import demo

from helpers import BASE, CALLER, ROOT, premise, questions

QUESTIONS = questions()


def test_blame(scenario):
    """The recorded edit that wrote a line, its prompt and its callee; a line outside any function is the file's
    top-level code; after a change no hook saw, no recorded edit wrote the code on disk (exit 1), and the last one that
    did is named."""
    repo, store = scenario("blame", BASE)
    s = demo.Session(repo, "s", store)
    s.prompt("add refunds")
    s.write("refunds.py", CALLER)

    def blame(target):
        res = premise("blame", target, "--json", cwd=repo)
        return res.returncode, json.loads(res.stdout)["entries"][0]

    code, e = blame("refunds.py:5")
    assert code == 0 and (e["name"], e["edit"]["id"], e["edit"]["prompt"]) == ("refund", "s_01", "add refunds"), e
    assert [(c["symbol"], c["base"]) for c in e["rests_on"]] == [("pricing.py#total", "same")], e["rests_on"]
    code, e = blame("refunds.py:1")
    assert code == 0 and (e["name"], e["edit"]["id"]) == ("<module>", "s_01"), e
    (repo / "refunds.py").write_text(CALLER.replace("0.2", "0.25"))
    code, e = blame("refunds.py:5")
    assert code == 1 and e["edit"] is None and e["latest"]["id"] == "s_01", e


def test_saved_questions_on_the_demo_graph():
    """Each saved question runs unchanged, with the parameters it documents, on the demo graph."""
    conn = relate.connect(str(ROOT / "examples" / "demo.rl"), read_only=True)
    try:
        got = {name: [dict(r) for r in conn.execute(q, p)] for name, (q, p) in QUESTIONS.items()}
        # A was warned at its edit about B's three callers: on branch a, `findings` lists them as WARNED.
        warned = [dict(r) for r in conn.execute(QUESTIONS["findings"][0], {"branch": "a"})]
    finally:
        conn.close()
    assert all(r["ts"] and r["told"] for r in warned) and sorted((r["kind"], r["edit"], r["target"], r["detail"]) for r in warned) == [
        ("WARNED", "sess-a_02", t, "kernels.py#convert_weights")
        for t in ("cpu.py#serve_on_cpu", "test_cpu.py#test_cpu_conversion_keeps_every_weight", "width_log.py#log_width")], warned
    assert len(got) == 6 and all(got.values()), {name: len(rows) for name, rows in got.items()}
    assert sorted((r["edit"], r["severity"]) for r in got["stale"]) == [(f"sess-b_0{i}", "signature") for i in (3, 4, 5)]
    assert ["log_width", "convert_weights"] in [r["through"] for r in got["reaches"] if r["caller"] == "warm_up"], got["reaches"]


@pytest.mark.skipif(not (shutil.which("relate") or shutil.which("relate", path=Path.home() / ".local" / "bin")),
                    reason="premise mcp needs the Relate CLI")
def test_mcp_from_linked_worktree(scenario, monkeypatch):
    """`premise mcp` from a linked worktree serves the store in the main checkout, and an agent's read_cypher call with
    a saved question gets its rows."""
    repo, _ = scenario("mcp", BASE)
    s = demo.Session(demo.worktree(repo, "x"), "s", repo / ".premise" / "store")  # where the hooks put it
    s.write("refunds.py", CALLER)
    asks = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "checks", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "read_cypher", "arguments": {"statement": QUESTIONS["rests_on"][0], "parameters": {"name": "total"}}}}]
    monkeypatch.delenv("PREMISE_STORE")
    res = premise("mcp", cwd=s.cwd, input="".join(json.dumps(m) + "\n" for m in asks), timeout=60)
    reply = json.loads(res.stdout.splitlines()[-1])["result"]
    rows = json.loads(reply["content"][0]["text"])["rows"]
    assert not reply["isError"] and [(r["branch"], r["edit"], r["file"], r["callers"], r["via"], r["defined_in"])
                                     for r in rows] == [("x", "s_01", "refunds.py", ["refund"], "import", "pricing.py")], res
