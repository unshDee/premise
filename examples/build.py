"""The example stores in this directory, and what the graph page says about each.

Each example is a short race between agents, replayed through the real recorder
and hooks with premise.demo's helpers, the way `premise demo` records its race:
no node or relationship is written by hand. This file lives next to the stores
it writes so that each scenario, the words the graph page shows about it, and
the tour's queries sit in one place and cannot drift apart.

Regenerate every store and its JSON copy for the graph page (needs the Relate
CLI, for `relate clone`), from the repository root:

    PYTHONPATH=$PWD .venv/bin/python examples/build.py          # stores and JSON
    PYTHONPATH=$PWD .venv/bin/python examples/build.py --json   # JSON only, after changing words or steps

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
from premise import demo  # noqa: E402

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


def small(run):
    """Two worktrees of a repo holding pricing.py and receipt.py, agent A on branch a and B on b."""
    repo, store = demo.new_repo(run, {"pricing.py": OLD, "receipt.py": CALL[0]})
    os.environ["PREMISE_STORE"] = str(store)
    a = demo.Session(demo.worktree(repo, "a"), "sess-a", store)
    b = demo.Session(demo.worktree(repo, "b"), "sess-b", store)
    return repo, store, a, b


def change_total(a):
    a.prompt(ASK_A)
    a.read("pricing.py")
    return a.edit("pricing.py", OLD, NEW)


def call_total(b):
    b.prompt(ASK_B)
    b.read("receipt.py")
    return b.edit("receipt.py", *CALL)


def lands_first(run):
    repo, store, a, b = small(run)
    change_total(a)
    call_total(b)
    demo.commit(a.cwd, "total(): add tax")
    demo.commit(b.cwd, "receipt: print the total")
    assert demo.git("merge", "--no-edit", "a", cwd=repo).returncode == 0
    return store, said(b.stop())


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


def race(run):
    paths = demo.build(run)
    os.environ["PREMISE_STORE"] = str(paths["store"])
    return paths["store"], demo.tell(paths, "b")


def fixed(run):
    paths = demo.build(run)
    os.environ["PREMISE_STORE"] = str(paths["store"])
    return paths["store"], demo.resolve(paths)


SMALL_AGENTS = [
    {"session": "sess-a", "name": "Agent A", "branch": "a", "did": "Edited pricing.py: total() now takes a tax.",
     "code": {"edit": "sess-a_02", "name": "total"}},
    {"session": "sess-b", "name": "Agent B", "branch": "b", "did": "Edited receipt.py: print_receipt() now calls total(price).",
     "code": {"edit": "sess-b_02", "name": "print_receipt"}},
]
RACE_AGENTS = [
    {"session": "sess-a", "name": "Agent A", "branch": "a",
     "did": "Removed the input_dtype parameter from convert_weights() in kernels.py, in two edits, and from its "
            "three existing callers in loader.py, export.py and benchmark.py.",
     "code": {"edit": "sess-a_02", "last": "sess-a_03", "name": "convert_weights"}},
    {"session": "sess-b", "name": "Agent B", "branch": "b",
     "did": "Wrote three new callers of convert_weights() that still pass input_dtype, in cpu.py, width_log.py and "
            "test_cpu.py, and warm_up(), which calls one of them.",
     "code": {"edit": "sess-b_04", "name": "log_width"}},
    {"session": "sess-c", "name": "Agent C", "branch": "c",
     "did": "Changed what describe(), another function in kernels.py, returns. Its parameters stay the same.",
     "code": {"edit": "sess-c_02", "name": "describe"}},
]
SESSIONS = ("MATCH (s:Session)-[:ASKED]->(p:Prompt)\n"
            "RETURN s.id AS session, p.text AS asked\nORDER BY session")

# Every example: the scenario that records it, the words the page shows, and the tour.
# A step's `cypher` runs on the example's store when it is exported, and again in the browser;
# the drawing lights the nodes whose key a row returns and the relationships of the types the step
# names that join them.
EXAMPLES = [
    {"name": "lands-first", "build": lands_first, "tab": "Lands first", "landed": "a",
     "title": "A changes total(). B still calls the old one.",
     "adds": "The smallest case: one function, one caller, one finding.",
     "agents": SMALL_AGENTS,
     "happened": [
         "Both agents start from the same commit of main, each in its own branch and worktree.",
         "A's change lands on main first. Git would merge B's branch too, with no conflict, because the two "
         "agents changed different files.",
         "The merged code would fail: print_receipt() calls total() with one argument, and total() now needs two.",
     ],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "total", "symbol": "pricing.py#total", "branch": "b", "now": "now:main:b", "fork": "fork:main:b"},
     "steps": [
         {"say": "Two agents, two sessions. Each session ASKED one prompt.", "cypher": SESSIONS},
         {"say": "Every tool call is a node. A's edit REPLACED the old total(price) and WROTE the new total(price, tax).",
          "cypher": "MATCH (e:ToolCall {branch: 'a'})-[r:REPLACED|WROTE]->(v:SymbolVersion {name: 'total'})\n"
                    "RETURN e.id AS edit, type(r) AS how, v.key AS version\nORDER BY how"},
         {"say": "B's edit calls total(). The recorder linked it to the version it calls, total(price), with RESTS_ON. "
                 "B never read pricing.py: the import is enough.",
          "cypher": "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'total'})\n"
                    "RETURN e.id AS edit, e.path AS file, d.callers AS callers, v.key AS rests_on"},
         {"say": "When B's turn ended, premise check took two snapshots of main: where b forked, and now. "
                 "Each snapshot HAS a version of total(), and they differ.",
          "cypher": "MATCH (r:Ref)-[:HAS]->(v:SymbolVersion {name: 'total'})\n"
                    "RETURN r.name AS snapshot, v.key AS version\nORDER BY snapshot"},
         {"say": "So B's edit rests on a version main has replaced. The check recorded it as FLAGGED, "
                 "and B was told once.",
          "cypher": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion)\n"
                    "RETURN e.id AS edit, e.path AS file, g.severity AS change, v.key AS now_on_main, "
                    "g.told IS NOT NULL AS told"},
     ]},
    {"name": "warned", "build": warned, "tab": "Warned early", "landed": None,
     "title": "B calls total() first. A changes it and is warned at once.",
     "adds": "The warning comes right after the edit, while neither branch has merged.",
     "agents": SMALL_AGENTS,
     "happened": [
         "B's edit is recorded first, on branch b. Then A changes total() on branch a. Nothing is merged.",
         "Every worktree records into the same graph, so when A edits, the graph already holds B's call to the "
         "old total().",
         "The hook that runs after A's edit finds B's edit and tells A next to the edit's result. "
         "The edit is not blocked.",
     ],
     "told": {"to": "Agent A", "when": "right after A's edit"},
     "params": {"name": "total", "symbol": "pricing.py#total", "branch": "a", "now": "now:main:a", "fork": "fork:main:a"},
     "steps": [
         {"say": "B's edit, on branch b, RESTS_ON total(price), the version it calls.",
          "cypher": "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'total'})\n"
                    "RETURN e.id AS edit, e.path AS file, d.callers AS callers, v.key AS rests_on"},
         {"say": "Later, A's edit on branch a REPLACED that same version and WROTE total(price, tax).",
          "cypher": "MATCH (e:ToolCall {branch: 'a'})-[r:REPLACED|WROTE]->(v:SymbolVersion {name: 'total'})\n"
                    "RETURN e.id AS edit, type(r) AS how, v.key AS version\nORDER BY how"},
         {"say": "Right after the edit, the hook asks: which edits on other branches rest on a version this edit "
                 "replaced? This is the question, cut down from OTHERS in premise/check.py.",
          "cypher": "MATCH (me:ToolCall {branch: 'a'})-[:REPLACED]->(was:SymbolVersion)<-[d:RESTS_ON]-(e:ToolCall)\n"
                    "WHERE e.branch <> me.branch\n"
                    "MATCH (e)-[:WROTE]->(c:SymbolVersion) WHERE c.name IN d.callers\n"
                    "RETURN me.id AS changed_by, was.key AS replaced, e.id AS other_edit, e.branch AS branch, "
                    "c.key AS caller"},
         {"say": "A was told, and a WARNED edge from A's edit to B's caller records it, so A is not told twice.",
          "cypher": "MATCH (e:ToolCall)-[w:WARNED]->(c:SymbolVersion)\n"
                    "RETURN e.id AS edit, w.callee AS about, c.key AS caller"},
     ]},
    {"name": "caller-first", "build": caller_first, "tab": "Caller first", "landed": "b",
     "title": "B's call lands on main first. A, who changed total(), is told.",
     "adds": "The other direction. The agent that changed the function is told which callers on main it breaks.",
     "agents": SMALL_AGENTS,
     "happened": [
         "A changes total() on branch a. After that, B writes a call to the old total() on branch b.",
         "A was not warned at its edit: B's call did not exist yet.",
         "B's branch lands on main first. When A's turn ends, premise check reads main, finds B's caller there "
         "and grades it against A's total(price, tax): broken.",
     ],
     "told": {"to": "Agent A", "when": "at the end of A's turn"},
     "params": {"name": "total", "symbol": "pricing.py#total", "branch": "a", "now": "now:main:a", "fork": "fork:main:a"},
     "steps": [
         {"say": "A's edit REPLACED total(price) and WROTE total(price, tax).",
          "cypher": "MATCH (e:ToolCall {branch: 'a'})-[r:REPLACED|WROTE]->(v:SymbolVersion {name: 'total'})\n"
                    "RETURN e.id AS edit, type(r) AS how, v.key AS version\nORDER BY how"},
         {"say": "B's caller is on main now: the snapshot of main HAS it, and it CALLS total(price).",
          "cypher": "MATCH (:Ref {name: 'now:main:a'})-[:HAS]->(c:SymbolVersion)-[:CALLS]->(v:SymbolVersion)\n"
                    "RETURN c.key AS caller_on_main, v.key AS calls"},
         {"say": "That is the version A's branch replaced. A's edit BREAKS that caller, and A was told once.",
          "cypher": "MATCH (e:ToolCall)-[k:BREAKS]->(c:SymbolVersion)\n"
                    "RETURN e.id AS edit, k.callee AS changed, c.key AS caller, k.told IS NOT NULL AS told"},
     ]},
    {"name": "demo", "build": race, "tab": "Demo race", "landed": "a",
     "title": "Three agents, three callers, and a chain of calls",
     "adds": "More callers, code that reaches the function through another function, and an agent who is "
             "never flagged. This is examples/demo.rl, the race premise demo records.",
     "agents": RACE_AGENTS,
     "happened": [
         "The race is modelled on two vllm pull requests that merged cleanly and broke main.",
         "B records its edits first. Then A changes convert_weights(), and is warned right away about B's three "
         "callers, as in example 2. Then C edits describe().",
         "A's change lands on main. When B's turn ends, premise check finds B's three callers, and warm_up(), "
         "which calls one of them.",
     ],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "convert_weights", "symbol": "kernels.py#convert_weights", "branch": "b",
                "now": "now:main:b", "fork": "fork:main:b"},
     "steps": [
         {"say": "Three agents, three sessions, one prompt each.", "cypher": SESSIONS},
         {"say": "A edited convert_weights() twice. Each edit REPLACED one version and WROTE the next: the first "
                 "version takes input_dtype, the last does not.",
          "cypher": "MATCH (e:ToolCall {branch: 'a'})-[r:REPLACED|WROTE]->(v:SymbolVersion {name: 'convert_weights'})\n"
                    "RETURN e.id AS edit, type(r) AS how, v.key AS version\nORDER BY how"},
         {"say": "Three of B's edits RESTS_ON the old convert_weights(), through an import.",
          "cypher": "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'})\n"
                    "RETURN e.id AS edit, e.path AS file, d.via AS via, d.callers AS callers, v.key AS rests_on\n"
                    "ORDER BY edit"},
         {"say": "Code CALLS code, version to version. A quantified path pattern follows CALLS for up to six steps: "
                 "warm_up() reaches convert_weights() through log_width().",
          "cypher": "MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (:SymbolVersion {name: 'convert_weights'})\n"
                    "RETURN w.key AS caller, [x IN m | x.key] AS through\nORDER BY caller"},
         {"say": "A's change landed on main, so the check FLAGGED B's three edits, and B was told once.",
          "cypher": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion)\n"
                    "RETURN e.id AS edit, e.path AS file, g.severity AS change, v.key AS now_on_main, "
                    "g.told IS NOT NULL AS told\nORDER BY edit"},
         {"say": "C edited describe(), in the same file. C's edit RESTS_ON only the describe() it changed, and main "
                 "still HAS that version, so C is never flagged.",
          "cypher": "MATCH (e:ToolCall {branch: 'c'})-[:RESTS_ON]->(v:SymbolVersion)\n"
                    "OPTIONAL MATCH (r:Ref {name: 'now:main:c'})-[:HAS]->(v)\n"
                    "OPTIONAL MATCH (e)-[g:FLAGGED]->()\n"
                    "RETURN e.id AS edit, v.key AS rests_on, r.name AS main_has_it, count(g) AS flagged"},
     ]},
    {"name": "demo-fixed", "build": fixed, "tab": "Fixed", "landed": "a",
     "title": "B is told, merges main and fixes its three callers",
     "adds": "How a finding closes: a later edit to the same file rests on the new version.",
     "agents": RACE_AGENTS,
     "happened": [
         "The same race as example 4. B is told at the end of its turn.",
         "B merges main and removes input_dtype from its three calls.",
         "The findings stay in the graph as a record. premise check counts each as fixed, because a later edit "
         "to the same file rests on the version main has now.",
     ],
     "told": {"to": "Agent B", "when": "at the end of B's turn"},
     "params": {"name": "convert_weights", "symbol": "kernels.py#convert_weights", "branch": "b",
                "now": "now:main:b", "fork": "fork:main:b"},
     "steps": [
         {"say": "B's three edits were FLAGGED and B was told.",
          "cypher": "MATCH (e:ToolCall)-[g:FLAGGED]->(v:SymbolVersion)\n"
                    "RETURN e.id AS edit, e.path AS file, v.key AS now_on_main, g.told IS NOT NULL AS told\n"
                    "ORDER BY edit"},
         {"say": "B's fixes are new edits. Each RESTS_ON the convert_weights() that main has now.",
          "cypher": "MATCH (fix:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'})"
                    "<-[:HAS]-(:Ref {name: 'now:main:b'})\n"
                    "RETURN fix.id AS fix, fix.path AS file, d.callers AS callers, v.key AS rests_on\nORDER BY fix"},
         {"say": "Each flagged edit has a later edit to the same file that rests on the new version. "
                 "That is what closes a finding.",
          "cypher": "MATCH (e:ToolCall)-[:FLAGGED]->(v:SymbolVersion)<-[:RESTS_ON]-(fix:ToolCall)\n"
                    "WHERE fix.path = e.path AND fix.ts > e.ts\n"
                    "RETURN e.id AS flagged, fix.id AS fixed_by, fix.path AS file, v.key AS rests_on\nORDER BY flagged"},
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
    return json.dumps([{k: ex[k] for k in ("name", "tab", "title")} for ex in EXAMPLES], indent=1) + "\n"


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
    cli = shutil.which("relate") or shutil.which("relate", path=Path.home() / ".local" / "bin")
    if not cli and not keep:
        sys.exit("examples/build.py needs the Relate CLI for `relate clone`: curl -sSfL https://relatedb.ai/install.sh | bash")
    exporter = runpy.run_path(str(ROOT / "site" / "graph_export.py"))
    export = exporter["export"]
    json_path("x").parent.mkdir(exist_ok=True)
    json_path("index").write_text(index())
    for ex in EXAMPLES:
        store, told = record(ex)
        dest = store_path(ex["name"])
        if not keep:
            dest.unlink(missing_ok=True)
            subprocess.run([cli, "clone", str(store), str(dest)], check=True, capture_output=True)
        assert canon(dest) == canon(store), f"{dest} differs from a fresh build: run without --json"
        json_path(ex["name"]).write_text(export(ex, dest, told))
        data = json.loads(json_path(ex["name"]).read_text())
        print(f"{dest.relative_to(ROOT)}, {json_path(ex['name']).relative_to(ROOT)}: {len(data['nodes'])} nodes, "
              f"{len(data['relationships'])} relationships", file=sys.stderr)
    print("site/graph.html now loads graph.js?v=" + exporter["stamp"](), file=sys.stderr)
