"""The example stores in this directory, and what the graph page says about each.

Each example is a short race between agents, replayed through the real recorder
and hooks with premise.demo's helpers, the way `premise demo` records its race:
no node or relationship is written by hand. This file lives next to the stores
it writes so that each scenario, the words the graph page shows about it, and
the tour's queries sit in one place and cannot drift apart.

Regenerate every store and its JSON copy for the graph page (needs the Relate
CLI, for `relate clone`, and for `relate serve` and `relate push` in the
two-machine example), from the repository root:

    PYTHONPATH=$PWD uv run python examples/build.py          # stores and JSON
    PYTHONPATH=$PWD uv run python examples/build.py --json   # JSON only, after changing words or steps

bench/checks.py builds each scenario again and fails if a committed store or
its JSON copy differs from that fresh build. Times and commit ids differ on
every run, so the store comparison only asks whether each is there (canon()
below), the way bench/race.py leaves them out of its result.
"""
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from premise import demo, team  # noqa: E402

OLD, NEW = "def total(price):\n    return price\n", "def total(price, tax):\n    return price + tax\n"
CALL = ("def print_receipt(price):\n    print(price)\n",
        "from pricing import total\n\n\ndef print_receipt(price):\n    print(total(price))\n")
ASK_A, ASK_B = "Add tax to the total.", "Print the total on the receipt."


def said(res, key="reason"):
    """What a hook handed the agent: the Stop hook's reason, or a PostToolUse hook's additionalContext."""
    out = res[1].stdout.strip()
    if not out:
        return ""
    j = json.loads(out)
    return j["reason"] if key == "reason" else j["hookSpecificOutput"]["additionalContext"]


def small(run, files=None):
    """Two worktrees of a repo holding `files` (default: pricing.py and receipt.py), agent A on branch a and B on b."""
    repo, store = demo.new_repo(run, files or {"pricing.py": OLD, "receipt.py": CALL[0]})
    os.environ["PREMISE_STORE"] = str(store)
    a = demo.Session(demo.worktree(repo, "a"), "sess-a", store)
    b = demo.Session(demo.worktree(repo, "b"), "sess-b", store)
    return repo, store, a, b


def one_edit(s, ask, path, old, new):
    """The agent is asked, reads the file and edits it once."""
    s.prompt(ask)
    s.read(path)
    return s.edit(path, old, new)


def change_total(a):
    return one_edit(a, ASK_A, "pricing.py", OLD, NEW)


def call_total(b):
    return one_edit(b, ASK_B, "receipt.py", *CALL)


def lands_first(run, pair=None):
    """A's change merges into main first; B is told at the end of its turn. `pair` is another two-file case,
    {"files", "a", "b"}, with "a" and "b" the (prompt, path, old, new) of each agent's one edit."""
    repo, store, a, b = small(run, pair and pair["files"])
    one_edit(a, *pair["a"]) if pair else change_total(a)
    one_edit(b, *pair["b"]) if pair else call_total(b)
    demo.commit(a.cwd, "total(): add tax")
    demo.commit(b.cwd, "receipt: print the total")
    assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
    return store, said(b.stop())


# Three more cases of lands_first, each a different kind of change that breaks B's new call.
ORDER = "from dataclasses import dataclass\n\n\n@dataclass\nclass Order:\n    id: int\n    total: float\n"
FIELD = {"files": {"orders.py": ORDER, "refund.py": "def refund(order_id, amount):\n    raise NotImplementedError\n"},
         "a": ("Rename Order.total to amount.", "orders.py", "    total: float\n", "    amount: float\n"),
         "b": ("Write refund(): it returns a negative order.", "refund.py",
               "def refund(order_id, amount):\n    raise NotImplementedError\n",
               "from orders import Order\n\n\ndef refund(order_id, amount):\n    return Order(id=order_id, total=-amount)\n")}
LOAD = "import json\n\n\ndef load_config(path):\n    with open(path) as f:\n        text = f.read()\n    return json.loads(text)\n"
START = "def start(path):\n    print(\"starting\")\n"
ASYNC = {"files": {"config.py": LOAD, "app.py": START},
         "a": ("Make load_config() async.", "config.py", LOAD,
               "import asyncio\nimport json\n\n\nasync def load_config(path):\n    with open(path) as f:\n"
               "        text = await asyncio.to_thread(f.read)\n    return json.loads(text)\n"),
         "b": ("Print the app's name at start.", "app.py", START,
               "from config import load_config\n\n\ndef start(path):\n    cfg = load_config(path)\n"
               "    print(\"starting\", cfg[\"name\"])\n")}
SPLIT = "def split_name(full):\n    parts = full.split()\n    return parts[0], parts[-1]\n"
BADGE = "def badge(full):\n    return full.upper()\n"
ARITY = {"files": {"names.py": SPLIT, "badge.py": BADGE},
         "a": ("Return the middle name from split_name() too.", "names.py", "    return parts[0], parts[-1]\n",
               "    return parts[0], \" \".join(parts[1:-1]), parts[-1]\n"),
         "b": ("Put the last name first on the badge.", "badge.py", BADGE,
               "from names import split_name\n\n\ndef badge(full):\n    first, last = split_name(full)\n"
               "    return f\"{last.upper()}, {first}\"\n")}


def warned(run):
    repo, store, a, b = small(run)
    call_total(b)
    return store, said(change_total(a), "context")


def caller_first(run):
    repo, store, a, b = small(run)
    change_total(a)
    call_total(b)
    demo.commit(b.cwd, "receipt: print the total")
    assert demo.git("merge", "--no-edit", "b", cwd=repo).returncode == 0
    return store, said(a.stop())


def relate_cli():
    return shutil.which("relate") or shutil.which("relate", path=Path.home() / ".local" / "bin")


def two_machines(run):
    """A on machine 1 and B on machine 2, each recording into its own store. At the end of each turn the Stop hook,
    with PREMISE_TEAM set, pushes that store into a shared store served by `relate serve` (premise/team.py) and asks
    it about the branch. Returns the shared store and what B was told.
    ponytail: the two machines are two stores and two worktrees of one repository on this machine, as in bench/team.py."""
    import relate
    import socket
    import time
    repo, _ = demo.new_repo(run, {"pricing.py": OLD, "receipt.py": CALL[0]})
    one, two, shared = run / "machine-1" / "store", run / "machine-2" / "store", run / "shared"
    for store in (one, two):   # each clone's id (premise/team.py makes a random one), fixed so a rebuild matches
        store.parent.mkdir(parents=True)
        store.with_name("store.team-id").write_text(store.parent.name)
    a = demo.Session(demo.worktree(repo, "a"), "sess-a", one)
    b = demo.Session(demo.worktree(repo, "b"), "sess-b", two)
    change_total(a)
    call_total(b)
    for store, sid in ((one, "sess-a"), (two, "sess-b")):   # each machine's store holds only its own agent
        conn = relate.connect(str(store), read_only=True)
        assert [r["s"] for r in conn.execute("MATCH (s:Session) RETURN s.id AS s")] == [sid], store
        conn.close()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = subprocess.Popen([relate_cli(), "serve", "-d", str(shared), "--http", str(port), "--auth", "none"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.environ["PREMISE_TEAM"] = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        assert said(a.stop()) == ""   # machine 1 pushes first: B's edit is not in the shared graph yet
        told = said(b.stop())         # machine 2 pushes, and the shared graph now joins B's edit to A's
    finally:
        del os.environ["PREMISE_TEAM"]
        server.terminate()
        server.wait()
    return shared, told


def committed_told(name):
    """What the agent was told, from the committed JSON copy: for checking an example that needs the Relate CLI to record."""
    return json.loads(json_path(name).read_text())["story"]["told"]["text"]


def race(run):
    paths = demo.build(run)
    os.environ["PREMISE_STORE"] = str(paths["store"])
    return paths["store"], demo.tell(paths, "b")


def fixed(run):
    paths = demo.build(run)
    os.environ["PREMISE_STORE"] = str(paths["store"])
    return paths["store"], demo.resolve(paths)


SMALL_AGENTS = [
    {"session": "sess-a", "name": "Agent A", "branch": "a", "did": "Changed pricing.py: total() now takes a tax.",
     "code": {"edit": "sess-a_02", "name": "total"}},
    {"session": "sess-b", "name": "Agent B", "branch": "b", "did": "Changed receipt.py: print_receipt() now prints total(price).",
     "code": {"edit": "sess-b_02", "name": "print_receipt"}},
]
AGENT_A = {"session": "sess-a", "name": "Agent A", "branch": "a",
           "did": "Removed the input_dtype parameter from convert_weights() in kernels.py, in two edits, and from its "
                  "three existing callers in loader.py, export.py and benchmark.py.",
           "code": {"edit": "sess-a_02", "last": "sess-a_03", "name": "convert_weights"}}
AGENT_C = {"session": "sess-c", "name": "Agent C", "branch": "c", "aside": True,
           "did": "Changed what describe(), another function in kernels.py, returns. Its parameters stay the same.",
           "code": {"edit": "sess-c_02", "name": "describe"}}
RACE_AGENTS = [
    AGENT_A,
    {"session": "sess-b", "name": "Agent B", "branch": "b",
     "did": "Wrote three new callers of convert_weights() that still pass input_dtype, in cpu.py, width_log.py and "
            "test_cpu.py, and warm_up(), which calls one of them. One of the three:",
     "code": {"edit": "sess-b_04", "name": "log_width"}},
    AGENT_C,
]
FIXED_AGENTS = [
    AGENT_A,
    {"session": "sess-b", "name": "Agent B", "branch": "b",
     "did": "Was told at the end of its turn, merged main, and removed input_dtype from its three calls. One of them:",
     "code": {"edit": "sess-b_09", "name": "log_width"}},
    AGENT_C,
]
SESSIONS = ("MATCH (s:Session)-[:ASKED]->(p:Prompt)\n"
            "RETURN s.id AS session, p.text AS asked\nORDER BY session")
CHANGES = lambda name: ("MATCH (e:ToolCall {branch: 'a'})-[r:REPLACED|WROTE]->(v:SymbolVersion {name: '%s'})\n"
                        "RETURN e.id AS edit, type(r) AS how, v.key AS version\nORDER BY how" % name)
CHANGE_TOTAL = CHANGES("total")
# The shared graph holds each prompt's id but not its text (premise/team.py keeps that on each machine), so the
# page takes what each agent was asked from here, the prompts each machine's agent was given.
TEAM_AGENTS = [SMALL_AGENTS[0] | {"machine": "machine 1", "asked": ASK_A},
               SMALL_AGENTS[1] | {"machine": "machine 2", "asked": ASK_B}]
# The first four lines of team.RELIES, the question the end-of-turn hook asks the shared graph, for branch b.
RELIES_CORE = "\n".join(team.RELIES.strip().splitlines()[:4]).replace("$branch", "'b@machine-2'")
ASKED = {"ASKED": "the session was given this prompt"}
EDITED = {"REPLACED": "the edit removed this version", "WROTE": "the edit wrote this version"}
CALLED = {"WROTE": "the edit wrote this code", "CALLS": "this code calls that version"}
TYPE_ERROR = ("print_receipt() calls total(price) with one argument, but total() now needs two. "
              "Python raises a TypeError.")
# The queries of lands-first's steps, for the function or class `name`.
CALLS_OLD = lambda name: ("MATCH (e:ToolCall {branch: 'b'})-[:WROTE]->(c:SymbolVersion)-[:CALLS]->(v:SymbolVersion {name: '%s'})\n"
                          "RETURN e.id AS edit, c.key AS wrote, v.key AS calls" % name)
RESTS = lambda name: ("MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: '%s'})\n"
                      "RETURN e.id AS edit, e.path AS file, d.callers AS callers, v.key AS rests_on" % name)
MAIN_HAS = lambda name: ("MATCH (r:Ref)-[:HAS]->(v:SymbolVersion {name: '%s'})\n"
                         "RETURN r.name AS snapshot, v.key AS version\nORDER BY snapshot" % name)
WHO = {"title": "Who was asked what", "say": "Premise records each agent session as a node, linked to the prompt "
                                             "the agent was given.", "terms": ASKED, "cypher": SESSIONS}
LANDS_GIT = ["Git", "A's branch merges into main first. B's branch would merge too, with no conflict: "
                    "the agents changed different files."]
FLAG_SAYS = {"FLAGGED": "B's edit relies on code main has changed; it points at main's version"}


def lands_steps(name, shown, changes, calls, flags):
    """lands-first's tour for another function or class `name`, written `shown` in the text: (title, say) for A's
    change and B's call, and what the last step says about the flag."""
    return [WHO,
            {"title": changes[0], "say": changes[1], "terms": EDITED, "cypher": CHANGES(name)},
            {"title": calls[0], "say": calls[1], "terms": CALLED, "cypher": CALLS_OLD(name)},
            {"title": "B's edit rests on version 1", "say": "From that call, Premise links B's edit to the exact version "
                                                            "it relies on. The check looks at this link later.",
             "terms": {"RESTS_ON": f"B's edit relies on this version of {shown}"}, "cypher": RESTS(name)},
            {"title": "A's change merges into main", "say": "A's branch merges into main. When B's turn ends, the check "
                                                            "takes two snapshots of main: where B's branch started, and "
                                                            f"main now. They hold different versions of {shown}.",
             "terms": {"HAS": "this snapshot of main holds this version"}, "cypher": MAIN_HAS(name)},
            {"title": "The check flags B's edit", "say": flags, "terms": FLAG_SAYS,
             "cypher": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion)\n"
                       "RETURN e.id AS edit, e.path AS file, g.severity AS severity, g.by AS changed_by, "
                       "v.key AS now_on_main, g.told IS NOT NULL AS told"}]

# Every example: the scenario that records it, the words the page shows, and the steps.
# The page opens each example on the code the agents changed (from the store: what each agent's
# code["edit"] replaced and what code["last"], by default the same edit, wrote), then draws the graph
# one step at a time, and ends on what the agent was told. A step's `cypher` runs on the example's store
# when it is exported, and again in the browser; the drawing adds the nodes whose key a row returns and
# the relationships of the types the step names that join them. `terms` explains, in plain words, the
# relationship types the step adds. `outcome` says what Git does and what happens after the merge.
EXAMPLES = [
    {"name": "lands-first", "build": lands_first, "tab": "Start here", "sub": "Agent A adds a parameter to total(). Agent B's new code still calls total() the old way.",
     "title": "A changes total(). B's new code still calls the old one.", "callee": "total",
     "agents": SMALL_AGENTS,
     "outcome": [LANDS_GIT, ["After both merge", TYPE_ERROR]],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "total", "symbol": "pricing.py#total", "branch": "b", "now": "now:main:b", "fork": "fork:main:b"},
     "steps": [
         WHO,
         {"title": "A changes total()", "say": "Each edit is a node too. A's edit replaced total(price), version 1, "
                                               "with total(price, tax), version 2.", "terms": EDITED, "cypher": CHANGE_TOTAL},
         {"title": "B calls the old total()", "say": "B's edit wrote print_receipt(), which calls total(price), version 1. "
                                                     "B never opened pricing.py: the recorder found the call in B's code.",
          "terms": CALLED,
          "cypher": CALLS_OLD("total")},
         {"title": "B's edit rests on version 1", "say": "From that call, Premise links B's edit to the exact version "
                                                         "it relies on. The check looks at this link later.",
          "terms": {"RESTS_ON": "B's edit relies on this version of total()"},
          "cypher": RESTS("total")},
         {"title": "A's change merges into main", "say": "A's branch merges into main. When B's turn ends, the check takes "
                                                      "two snapshots of main: where B's branch started, and main now. "
                                                      "They hold different versions of total().",
          "terms": {"HAS": "this snapshot of main holds this version"},
          "cypher": MAIN_HAS("total")},
         {"title": "The check flags B's edit", "say": "B's edit relies on version 1, but main now has version 2, which "
                                                      "needs a tax. The check records that as FLAGGED and tells B.",
          "terms": FLAG_SAYS,
          "cypher": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion)\n"
                    "RETURN e.id AS edit, e.path AS file, g.severity AS change, v.key AS now_on_main, "
                    "g.told IS NOT NULL AS told"},
     ]},
    {"name": "warned", "build": warned, "tab": "What if nothing is merged yet?", "sub": "A is told about B's code right after it edits total().",
     "title": "B calls total() first. Then A changes it and is told at once.", "callee": "total",
     "agents": SMALL_AGENTS,
     "outcome": [
         ["Git", "Nothing is merged yet. Both branches are still open."],
         ["If both merge", TYPE_ERROR],
     ],
     "told": {"to": "Agent A", "when": "right after A's edit"},
     "params": {"name": "total", "symbol": "pricing.py#total", "branch": "a", "now": "now:main:a", "fork": "fork:main:a"},
     "steps": [
         {"title": "Who was asked what", "say": "This time B works first. Each session is a node, linked to its prompt.",
          "terms": ASKED, "cypher": SESSIONS},
         {"title": "B calls total()", "say": "B's edit wrote print_receipt(), which calls total(price), version 1. "
                                             "So B's edit rests on that version.",
          "terms": CALLED | {"RESTS_ON": "B's edit relies on this version of total()"},
          "cypher": "MATCH (e:ToolCall {branch: 'b'})-[:RESTS_ON]->(v:SymbolVersion {name: 'total'})\n"
                    "MATCH (e)-[:WROTE]->(c:SymbolVersion)-[:CALLS]->(v)\n"
                    "RETURN e.id AS edit, c.key AS wrote, v.key AS rests_on"},
         {"title": "A changes total()", "say": "Then A, on its own branch, replaces total(price), version 1, with "
                                               "total(price, tax), version 2. Nothing is merged.",
          "terms": EDITED, "cypher": CHANGE_TOTAL},
         {"title": "A hook asks the graph", "say": "Right after A's edit, a hook asks: does an edit on another branch "
                                                   "rest on the version A just replaced? It finds B's edit and the "
                                                   "caller it wrote.", "terms": {},
          "cypher": "MATCH (me:ToolCall {branch: 'a'})-[:REPLACED]->(was:SymbolVersion)<-[d:RESTS_ON]-(e:ToolCall)\n"
                    "WHERE e.branch <> me.branch\n"
                    "MATCH (e)-[:WROTE]->(c:SymbolVersion) WHERE c.name IN d.callers\n"
                    "RETURN me.id AS changed_by, was.key AS replaced, e.id AS other_edit, e.branch AS branch, "
                    "c.key AS caller"},
         {"title": "A is told", "say": "Premise tells A at once and records a WARNED link from A's edit to B's "
                                       "caller, so A is told only once.",
          "terms": {"WARNED": "A was told about this caller on another branch"},
          "cypher": "MATCH (e:ToolCall)-[w:WARNED]->(c:SymbolVersion)\n"
                    "RETURN e.id AS edit, w.callee AS about, c.key AS caller"},
     ]},
    {"name": "caller-first", "build": caller_first, "tab": "What if B merges first?", "sub": "A is told that its edit to total() would break B's code on main.",
     "title": "B's call merges into main first. A, who changed total(), is told.", "callee": "total",
     "agents": SMALL_AGENTS,
     "outcome": [
         ["Git", "B's branch merges into main first. A's branch would merge too, with no conflict."],
         ["After both merge", TYPE_ERROR],
     ],
     "told": {"to": "Agent A", "when": "at the end of A's turn"},
     "params": {"name": "total", "symbol": "pricing.py#total", "branch": "a", "now": "now:main:a", "fork": "fork:main:a"},
     "steps": [
         {"title": "Who was asked what", "say": "Each agent session is a node, linked to the prompt it was given.",
          "terms": ASKED, "cypher": SESSIONS},
         {"title": "A changes total()", "say": "A's edit replaced total(price), version 1, with total(price, tax), "
                                               "version 2. No code calls total() yet, so there is nothing to warn A about.",
          "terms": EDITED, "cypher": CHANGE_TOTAL},
         {"title": "B's code merges into main", "say": "Then B wrote print_receipt(), which calls total(price), version 1, "
                                                      "and B's branch merged into main. The snapshot of main taken at "
                                                      "the end of A's turn holds that caller.",
          "terms": CALLED | {"HAS": "this snapshot of main holds this version"},
          "cypher": "MATCH (:Ref {name: 'now:main:a'})-[:HAS]->(c:SymbolVersion)-[:CALLS]->(v:SymbolVersion)\n"
                    "MATCH (e:ToolCall)-[:WROTE]->(c)\n"
                    "RETURN e.id AS written_by, c.key AS caller_on_main, v.key AS calls"},
         {"title": "A's edit breaks it", "say": "That caller calls the version A replaced. The check grades the call "
                                                "against total(price, tax), finds it broken, and tells A.",
          "terms": {"BREAKS": "A's change breaks this caller on main"},
          "cypher": "MATCH (e:ToolCall)-[k:BREAKS]->(c:SymbolVersion)\n"
                    "RETURN e.id AS edit, k.callee AS changed, c.key AS caller, k.told IS NOT NULL AS told"},
     ]},
    {"name": "demo", "build": race, "tab": "A realistic case", "sub": "Three agents. One removes a parameter that three files written by another still pass.",
     "title": "A removes a parameter. B's new code still passes it, in three files.", "callee": "convert_weights",
     "agents": RACE_AGENTS,
     "outcome": [
         LANDS_GIT,
         ["After both merge", "B's three callers pass input_dtype, which convert_weights() no longer takes. Python "
                              "raises a TypeError in each, and in warm_up(), which calls one of them."],
     ],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "convert_weights", "symbol": "kernels.py#convert_weights", "branch": "b",
                "now": "now:main:b", "fork": "fork:main:b"},
     "steps": [
         {"title": "Who was asked what", "say": "Three agents this time, each on its own branch with its own prompt.",
          "terms": ASKED, "cypher": SESSIONS},
         {"title": "B writes three callers", "say": "B works first. Three of its edits write code that calls "
                                                    "convert_weights(), version 1, which takes input_dtype. Each edit "
                                                    "rests on that version.",
          "terms": CALLED | {"RESTS_ON": "B's edit relies on this version of convert_weights()"},
          "cypher": "MATCH (e:ToolCall {branch: 'b'})-[:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'})\n"
                    "MATCH (e)-[:WROTE]->(c:SymbolVersion)-[:CALLS]->(v)\n"
                    "RETURN e.id AS edit, e.path AS file, c.key AS wrote, v.key AS rests_on\nORDER BY edit"},
         {"title": "A chain of calls", "say": "B also wrote warm_up(), which calls log_width(). Relate follows CALLS "
                                              "links for up to six steps, so warm_up() reaches convert_weights() too.",
          "terms": {"CALLS": "this code calls that version"},
          "cypher": "MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){2,6} "
                    "(:SymbolVersion {name: 'convert_weights'})\n"
                    "MATCH (e:ToolCall)-[:WROTE]->(w)\n"
                    "RETURN e.id AS written_by, w.key AS caller, [x IN m | x.key] AS through\nORDER BY caller"},
         {"title": "A changes convert_weights()", "say": "Then A edits convert_weights() twice. The first edit removes "
                                                         "input_dtype from its parameters (version 2), the second "
                                                         "removes the code that used it (version 3).",
          "terms": EDITED,
          "cypher": "MATCH (e:ToolCall {branch: 'a'})-[r:REPLACED|WROTE]->(v:SymbolVersion {name: 'convert_weights'})\n"
                    "RETURN e.id AS edit, type(r) AS how, v.key AS version\nORDER BY how"},
         {"title": "A is warned at once", "say": "Right after A's first edit, a hook finds B's three callers on "
                                                 "branch b and tells A, as in example 2. A goes ahead.",
          "terms": {"WARNED": "A was told about this caller on another branch"},
          "cypher": "MATCH (e:ToolCall)-[w:WARNED]->(c:SymbolVersion)\n"
                    "RETURN e.id AS edit, w.callee AS about, c.key AS caller\nORDER BY caller"},
         {"title": "C is never flagged", "say": "C also edited kernels.py, but only describe(), and kept its "
                                                "parameters. Main still has the describe() that C's edit relies on, "
                                                "so C is never flagged.",
          "terms": {"RESTS_ON": "C's edit relies on this version of describe()",
                    "HAS": "this snapshot of main holds this version"},
          "cypher": "MATCH (e:ToolCall {branch: 'c'})-[:RESTS_ON]->(v:SymbolVersion)\n"
                    "OPTIONAL MATCH (r:Ref {name: 'now:main:c'})-[:HAS]->(v)\n"
                    "OPTIONAL MATCH (e)-[g:FLAGGED]->()\n"
                    "RETURN e.id AS edit, v.key AS rests_on, r.name AS main_has_it, count(g) AS flagged"},
         {"title": "The check flags B's edits", "say": "A's branch merges into main. At the end of B's turn, the check "
                                                       "finds that B's three edits rely on version 1 while main has "
                                                       "version 3, and flags all three.",
          "terms": FLAG_SAYS,
          "cypher": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion)\n"
                    "RETURN e.id AS edit, e.path AS file, g.severity AS change, v.key AS now_on_main, "
                    "g.told IS NOT NULL AS told\nORDER BY edit"},
     ]},
    {"name": "demo-fixed", "build": fixed, "tab": "After the agent is told", "sub": "Case 4 again: B merges main and fixes its three calls.",
     "title": "B is told, merges main and fixes its three callers.", "callee": "convert_weights",
     "agents": FIXED_AGENTS,
     "outcome": [
         ["Before the fix", "B's three callers passed input_dtype, which convert_weights() on main no longer takes."],
         ["After the fix", "Each call matches the convert_weights() on main."],
     ],
     "told": {"to": "Agent B", "when": "at the end of B's turn, before the fix",
              "note": "B did what it suggests: it merged main and updated the three calls."},
     "params": {"name": "convert_weights", "symbol": "kernels.py#convert_weights", "branch": "b",
                "now": "now:main:b", "fork": "fork:main:b"},
     "steps": [
         {"title": "B's edits were flagged", "say": "The same situation as example 4. At the end of B's turn, B's three "
                                                    "edits were flagged against convert_weights(), version 3, the "
                                                    "version on main.",
          "terms": FLAG_SAYS,
          "cypher": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion)\n"
                    "RETURN e.id AS edit, e.path AS file, v.key AS now_on_main, g.told IS NOT NULL AS told\n"
                    "ORDER BY edit"},
         {"title": "B fixes its callers", "say": "B merged main and edited the three files again. Each fix rests on "
                                                 "version 3, the version main has now.",
          "terms": {"RESTS_ON": "the fix relies on this version of convert_weights()",
                    "HAS": "this snapshot of main holds this version"},
          "cypher": "MATCH (fix:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'})"
                    "<-[:HAS]-(:Ref {name: 'now:main:b'})\n"
                    "RETURN fix.id AS fix, fix.path AS file, d.callers AS callers, v.key AS rests_on\nORDER BY fix"},
         {"title": "The findings close", "say": "Each flagged edit now has a later edit to the same file that rests "
                                                "on the new version. The check counts the finding as fixed; the "
                                                "record stays in the graph.", "terms": {},
          "cypher": "MATCH (e:ToolCall)-[:FLAGGED]->(v:SymbolVersion)<-[:RESTS_ON]-(fix:ToolCall)\n"
                    "WHERE fix.path = e.path AND fix.ts > e.ts\n"
                    "RETURN e.id AS flagged, fix.id AS fixed_by, fix.path AS file, v.key AS rests_on\nORDER BY flagged"},
     ]},
    # Three more kinds of change, each as in lands-first. After demo-fixed, not after caller-first: demo-fixed and
    # the demo's steps refer to the demo as example 4, and the pages say the two-machine example comes last.
    {"name": "field-renamed", "build": lambda run: lands_first(run, FIELD), "tab": "A dataclass field is renamed",
     "sub": "Agent A renames a field of Order. Agent B's new code still passes the old name.",
     "title": "A renames Order.total to amount. B's new code still passes total.", "callee": "Order",
     "agents": [
         {"session": "sess-a", "name": "Agent A", "branch": "a",
          "did": "Changed orders.py: the field total of the dataclass Order is now named amount.",
          "code": {"edit": "sess-a_02", "name": "Order"}},
         {"session": "sess-b", "name": "Agent B", "branch": "b",
          "did": "Changed refund.py: refund() now returns Order(id=order_id, total=-amount).",
          "code": {"edit": "sess-b_02", "name": "refund"}}],
     "outcome": [LANDS_GIT, ["After both merge", "refund() passes total to Order, which no longer has a field named "
                                                 "total. Python raises TypeError: Order.__init__() got an unexpected "
                                                 "keyword argument 'total'."]],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "Order", "symbol": "orders.py#Order", "branch": "b", "now": "now:main:b", "fork": "fork:main:b"},
     "steps": lands_steps(
         "Order", "Order",
         ("A renames the field", "A's edit replaced Order, version 1, with version 2, where the field total is "
                                 "named amount. A dataclass is called with its fields as arguments."),
         ("B calls the old Order", "B's edit wrote refund(), which calls Order(id=order_id, total=-amount), version 1. "
                                   "B never opened orders.py: the recorder found the call in B's code."),
         "B's edit relies on version 1, but main now has version 2. The check records that as FLAGGED, with the part "
         "of Order that changed: its body, where the fields are. The message to B names the change: Order no longer "
         "takes total and now requires amount.")},
    {"name": "now-async", "build": lambda run: lands_first(run, ASYNC), "tab": "A function becomes async",
     "sub": "Agent A makes load_config() async. Agent B's new code calls it without await.",
     "title": "A makes load_config() async. B's new code does not await it.", "callee": "load_config",
     "agents": [
         {"session": "sess-a", "name": "Agent A", "branch": "a",
          "did": "Changed config.py: load_config() is now async def.",
          "code": {"edit": "sess-a_02", "name": "load_config"}},
         {"session": "sess-b", "name": "Agent B", "branch": "b",
          "did": "Changed app.py: start() now calls load_config(path) and prints the name from it.",
          "code": {"edit": "sess-b_02", "name": "start"}}],
     "outcome": [LANDS_GIT, ["After both merge", "start() calls load_config(path) without await, so cfg is a "
                                                 "coroutine, not the config. Python raises TypeError: 'coroutine' "
                                                 "object is not subscriptable."]],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "load_config", "symbol": "config.py#load_config", "branch": "b", "now": "now:main:b",
                "fork": "fork:main:b"},
     "steps": lands_steps(
         "load_config", "load_config()",
         ("A makes load_config() async", "A's edit replaced load_config(), version 1, with async def load_config(), "
                                         "version 2. Its parameters stay the same."),
         ("B calls the old load_config()", "B's edit wrote start(), which calls load_config(path), version 1, and reads "
                                           "cfg[\"name\"] from the result. B never opened config.py: the recorder found "
                                           "the call in B's code."),
         "B's edit relies on version 1, but main now has version 2. The check records that as FLAGGED, with the part "
         "of load_config() that changed: its signature, since def became async def. The message to B names the "
         "change: load_config() is now async def, so a call must be awaited.")},
    {"name": "returns-more", "build": lambda run: lands_first(run, ARITY), "tab": "A function returns one more value",
     "sub": "Agent A makes split_name() return a middle name too. Agent B's new code unpacks two values.",
     "title": "A makes split_name() return three values. B's new code unpacks two.", "callee": "split_name",
     "agents": [
         {"session": "sess-a", "name": "Agent A", "branch": "a",
          "did": "Changed names.py: split_name() now returns the first, middle and last name.",
          "code": {"edit": "sess-a_02", "name": "split_name"}},
         {"session": "sess-b", "name": "Agent B", "branch": "b",
          "did": "Changed badge.py: badge() now unpacks first, last = split_name(full).",
          "code": {"edit": "sess-b_02", "name": "badge"}}],
     "outcome": [LANDS_GIT, ["After both merge", "badge() unpacks two values from split_name(), which now returns "
                                                 "three. Python raises ValueError: too many values to unpack "
                                                 "(expected 2)."]],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "split_name", "symbol": "names.py#split_name", "branch": "b", "now": "now:main:b",
                "fork": "fork:main:b"},
     "steps": lands_steps(
         "split_name", "split_name()",
         ("A changes split_name()", "A's edit replaced split_name(), version 1, which returns two values, with "
                                    "version 2, which returns three. Its first line stays the same."),
         ("B calls the old split_name()", "B's edit wrote badge(), which unpacks split_name(full), version 1, into "
                                          "first and last. B never opened names.py: the recorder found the call in "
                                          "B's code."),
         "B's edit relies on version 1, but main now has version 2. The check records that as FLAGGED, with the part "
         "of split_name() that changed: its body, since its first line is the same. The message to B names the "
         "change: split_name() now returns 3 values, not 2.")},
    {"name": "team", "build": two_machines, "cli": True, "tab": "Two machines",
     "sub": "A and B are on different machines. Each pushes to one shared graph, and B is told about A's change.",
     "title": "A changes total() on machine 1. B calls the old total() on machine 2.", "callee": "total",
     "agents": TEAM_AGENTS,
     "outcome": [
         ["Git", "Nothing is merged. A's branch is only on machine 1 and B's branch only on machine 2, so neither "
                 "agent can see the other's change."],
         ["After both merge", TYPE_ERROR],
     ],
     "told": {"to": "Agent B", "when": "at the end of B's turn, on machine 2"},
     "params": {"name": "total", "symbol": "pricing.py#total", "branch": "b@machine-2", "now": "now:main:b", "fork": "fork:main:b"},
     "steps": [
         {"title": "Machine 1 records A's change", "say": "Machine 1 records into its own store: A's session, A's prompt "
                                                         "and A's edit, which replaced total(price), version 1, with "
                                                         "total(price, tax), version 2. Nothing of B's. The query picks "
                                                         "out A's session in the shared graph, which has the prompt's "
                                                         "id but not its text: that stays on machine 1. The branch is "
                                                         "named after the clone it was recorded in: a@machine-1.",
          "terms": ASKED | EDITED,
          "cypher": "MATCH (s:Session {id: 'sess-a'})-[:ASKED]->(p:Prompt)\n"
                    "MATCH (s)-[:MADE]->(e:ToolCall)-[r:REPLACED|WROTE]->(v:SymbolVersion {name: 'total'})\n"
                    "RETURN s.id AS session, p.id AS prompt, e.id AS edit, e.branch AS branch, type(r) AS how, "
                    "v.key AS version\nORDER BY how"},
         {"title": "Machine 2 records B's call", "say": "Machine 2 records into a second store. B's edit wrote print_receipt(), "
                                                       "which calls total(price). From machine 2's copy of pricing.py the "
                                                       "recorder stored total(price), version 1, and linked B's edit to it. "
                                                       "In the shared graph B's branch is named b@machine-2: its name plus an id for machine 2's clone.",
          "terms": CALLED | {"RESTS_ON": "B's edit relies on this version of total()"},
          "cypher": "MATCH (s:Session {id: 'sess-b'})-[:ASKED]->(p:Prompt)\n"
                    "MATCH (s)-[:MADE]->(e:ToolCall)-[:WROTE]->(c:SymbolVersion)-[:CALLS]->(v:SymbolVersion {name: 'total'})\n"
                    "MATCH (e)-[:RESTS_ON]->(v)\n"
                    "RETURN s.id AS session, p.id AS prompt, e.id AS edit, e.branch AS branch, c.key AS wrote, "
                    "v.key AS rests_on"},
         {"title": "Both stores are pushed into one graph", "say": "At the end of each turn, the hook copies the machine's "
                                                                  "store, takes the prompt text out of the copy, names each "
                                                                  "branch after its clone and pushes the copy with relate push. "
                                                                  "Snapshots of main (Ref) are not pushed. relate push merges "
                                                                  "nodes on their unique keys. A code version's key is its "
                                                                  "file, name and a hash of its text, so total(price), version "
                                                                  "1, from both machines is one node in the shared graph. It "
                                                                  "joins A's edit to B's edit.",
          "cmd": f"relate push --to $PREMISE_TEAM -d <copy of .premise/store> --labels {team.LABELS} --json",
          "terms": {},
          "cypher": "MATCH (s1:Session)-[:MADE]->(a:ToolCall)-[:REPLACED]->(v:SymbolVersion {name: 'total'})\n"
                    "MATCH (s2:Session)-[:MADE]->(b:ToolCall)-[:RESTS_ON]->(v)\n"
                    "WHERE a.branch <> b.branch\n"
                    "RETURN v.key AS version, COUNT { (x:SymbolVersion {key: v.key}) } AS nodes_with_this_key,\n"
                    "       a.id AS replaced_by, b.id AS rests_on_it, [s1.id, s2.id] AS sessions"},
         {"title": "At the end of B's turn, the hook asks the shared graph",
          "say": "After the push from machine 2, the hook asks the shared graph: does an edit on branch b@machine-2 rest on a "
                 "version that an edit on another branch replaced? These are the first lines of that query in "
                 "premise/team.py. It returns B's edit, the version it rests on, and A's edit, which replaced it.",
          "terms": {},
          "cypher": RELIES_CORE + "\nRETURN mine.id AS edit, mine.path AS file, old.key AS rests_on, other.id AS changed_by, "
                                  "other.branch AS branch, why.id AS prompt"},
     ]},
]
STORE = {"demo": "demo.rl"}  # the demo race keeps the name the docs and the README use
VOLATILE = {"ts", "told", "stopped", "commit"}  # times and commit ids: different on every run


def store_path(name):
    return ROOT / "examples" / STORE.get(name, f"{name}.rl")


def json_path(name):
    return ROOT / "site" / "graph-data" / f"{name}.json"


def index():
    """graph-data/index.json: the examples in order, for the page's tabs."""
    return json.dumps([{k: ex[k] for k in ("name", "tab", "sub", "title")} for ex in EXAMPLES], indent=1) + "\n"


def record(example, where=None):
    """Run the example's scenario in `where` (default: a new temporary directory): (directory store, what the agent was told)."""
    run = Path(where or tempfile.mkdtemp(prefix=f"premise-{example['name']}-")) / "run"
    store, told = example["build"](run)
    assert told, f"{example['name']}: the agent was told nothing"
    return store, told


def canon(store):
    """The store's content as sorted lines, to compare two builds. A time or commit id counts only as present."""
    import relate
    conn = relate.connect(str(store), read_only=True)
    keys, out = {}, []
    same = lambda p: {k: ("set" if v is not None else None) if k in VOLATILE else v for k, v in p.items()}
    for r in conn.execute("MATCH (n) RETURN id(n) AS id, labels(n) AS l, properties(n) AS p"):
        keys[r["id"]] = r["l"][0] + ":" + str(r["p"].get("key", r["p"].get("id", r["p"].get("name"))))
        out.append(json.dumps(["node", r["l"], same(r["p"])], sort_keys=True))
    for r in conn.execute("MATCH (a)-[r]->(b) RETURN id(a) AS a, id(b) AS b, type(r) AS t, properties(r) AS p"):
        out.append(json.dumps(["rel", r["t"], keys[r["a"]], keys[r["b"]], same(r["p"])], sort_keys=True))
    conn.close()
    return sorted(out)


if __name__ == "__main__":
    # --json: keep the committed stores (their times and commit ids) and only re-export the JSON, after a change to
    # the words or the steps. A store that no longer matches its scenario is an error then: rebuild without --json.
    keep = "--json" in sys.argv[1:]
    cli = relate_cli()
    if not cli and not keep:
        sys.exit("examples/build.py needs the Relate CLI for `relate clone`: curl -sSfL https://relatedb.ai/install.sh | bash")
    exporter = runpy.run_path(str(ROOT / "site" / "graph_export.py"))
    export = exporter["export"]
    json_path("x").parent.mkdir(exist_ok=True)
    json_path("index").write_text(index())
    for ex in EXAMPLES:
        dest = store_path(ex["name"])
        if ex.get("cli") and not cli:   # --json without the CLI: this example cannot be recorded again
            print(f"{dest.relative_to(ROOT)}: kept, and what the agent was told kept from its JSON copy "
                  "(recording it needs the Relate CLI)", file=sys.stderr)
            store, told = dest, committed_told(ex["name"])
        else:
            store, told = record(ex)
        if not keep:
            dest.unlink(missing_ok=True)
            subprocess.run([cli, "clone", str(store), str(dest)], check=True, capture_output=True)
        assert canon(dest) == canon(store), f"{dest} differs from a fresh build: run without --json"
        json_path(ex["name"]).write_text(export(ex, dest, told))
        data = json.loads(json_path(ex["name"]).read_text())
        print(f"{dest.relative_to(ROOT)}, {json_path(ex['name']).relative_to(ROOT)}: {len(data['nodes'])} nodes, "
              f"{len(data['relationships'])} relationships", file=sys.stderr)
    print("site/graph.html now loads graph.js?v=" + exporter["stamp"](), file=sys.stderr)
