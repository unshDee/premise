"""Export one example store to the JSON the graph page (graph.html) loads into Relate in the browser.

examples/build.py calls export() for every example after recording it; run that, not this file.
The output is deterministic (store order, sorted keys), so a re-export of the same store gives the same bytes.
tests/test_site.py re-exports in memory and fails if a committed file differs.

Run this file after editing site/graph.js: it stamps graph.html with version(), a hash of the script and the data,
as graph.js?v=<hash>. The script reads that version from its own URL and asks for the data with it, so a new page
never runs with a script or data a browser cached for an older one. tests/test_site.py fails if the stamp is stale.

What it holds: every node (labels, properties) and relationship (type, start and end as node indexes, properties),
the store's uniqueness constraints, the example's story (from examples/build.py, with each agent's prompt and code
read from the store, what Git and the merge do, and what the hook told the agent), the steps (title, caption, the
relationship types each adds in plain words, and the query) with the rows Relate returns for each,
the saved questions from premise/questions.cypher with this example's parameters, and, for the demo race, the
read-only queries the docs give for examples/demo.rl.

A shared graph that premise team pushed (the two-machine example) holds each prompt's id but not its text, and no
snapshots of main (Ref): both stay on each machine. There each agent's prompt comes from its "asked" in
examples/build.py, and a saved question that reads either carries a one-line note saying so.
"""
import json
import re
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent
# Titles for the queries docs.md gives for examples/demo.rl, matched by a word in each statement.
START = {"labels(n)": "What the graph holds", "RESTS_ON": "Which edits on branch b rest on convert_weights",
         ":CALLS": "Everything that reaches convert_weights"}
CODE = """
MATCH (e:ToolCall {id: $edit})-[r:REPLACED|WROTE]->(v:SymbolVersion {name: $name})
RETURN type(r) AS how, v.text AS text, v.path AS path
"""


# On a shared graph: what a saved question reads that premise team keeps on each machine, and the note it carries.
LOCAL = {":Ref": "On this shared graph it returns no rows: it reads the snapshots of main (Ref nodes) that premise "
                 "check writes into each machine's own store, and premise team does not push them.",
         "q.text": "Here prompt is null: the shared graph holds each prompt's id, not its text, which stays on the "
                   "machine where the agent was asked.",
         ":FLAGGED": "On a shared graph it lists what each machine's own check and edit hook recorded. What premise "
                     "team tells an agent is not recorded in the graph: it is kept in team-told.json beside that "
                     "machine's store."}


def questions(params, shared=False):
    out = []
    for block in re.split(r"(?m)^// ## ", (ROOT / "premise" / "questions.cypher").read_text())[1:]:
        name, rest = block.split("\n", 1)
        ask = re.search(r"(?ms)^// Ask this when: (.*?)\n// Parameters:", block)[1]
        documented = json.loads(re.search(r"(?m)^// Parameters: (\{.*?\})", block)[1])
        note = " ".join(n for k, n in LOCAL.items() if shared and k in block)
        out.append({"name": name, "ask": re.sub(r"\s*\n//\s*", " ", ask).strip(),
                    "statement": ("// ## " + block).rstrip("\n") + "\n",
                    "parameters": {k: params[k] for k in documented}} | ({"note": note} if note else {}))
    return out


def start():
    found = re.findall(r'(?m)^relate --read-only -d examples/demo\.rl "(.*)"$', (ROOT / "site" / "docs.md").read_text())
    stmts = list(dict.fromkeys(found))
    out = [{"title": t, "statement": s} for word, t in START.items() for s in stmts if word in s]
    assert len(out) == len(stmts) == len(START), stmts
    return out


def export(ex, store, told):
    conn = relate.connect(str(store), read_only=True)
    q = lambda stmt, p=None: [dict(r) for r in conn.execute(stmt, p or {})]
    rows = q("MATCH (n) RETURN id(n) AS id, labels(n) AS labels, properties(n) AS p ORDER BY id")
    index = {r["id"]: i for i, r in enumerate(rows)}
    nodes = [{"labels": r["labels"], "properties": r["p"]} for r in rows]
    rels = [{"type": r["t"], "start": index[r["a"]], "end": index[r["b"]], "properties": r["p"]}
            for r in q("MATCH (a)-[r]->(b) RETURN id(r) AS id, id(a) AS a, id(b) AS b, type(r) AS t, "
                       "properties(r) AS p ORDER BY id")]
    cons = sorted(({"name": r["name"], "label": r["labelsOrTypes"][0], "property": r["properties"][0]}
                   for r in q("SHOW CONSTRAINTS") if r["type"] == "NODE_PROPERTY_UNIQUENESS"), key=lambda c: c["name"])
    asked = {r["s"]: r["text"] for r in q("MATCH (s:Session)-[:ASKED]->(p:Prompt) RETURN s.id AS s, p.text AS text")}
    shared = any("machine" in a for a in ex["agents"])   # pushed by premise team: no prompt text, no Ref
    assert not shared or not any(asked.values()), (ex["name"], "the shared graph holds prompt text")
    agents = []
    for a in ex["agents"]:  # before: what code["edit"] replaced; after: what code["last"] (default: the same edit) wrote
        c = a["code"]
        code = {r["how"]: r for r in q(CODE, {"edit": c["edit"], "name": c["name"]}) if r["how"] == "REPLACED"} | {
            r["how"]: r for r in q(CODE, {"edit": c.get("last", c["edit"]), "name": c["name"]}) if r["how"] == "WROTE"}
        assert "WROTE" in code, (ex["name"], a)
        agents.append({k: a[k] for k in ("session", "name", "machine", "branch", "did", "aside") if k in a} | {
            "asked": a["asked"] if shared else asked[a["session"]], "path": code["WROTE"]["path"], "edit": a["code"]["edit"],
            "before": code["REPLACED"]["text"] if "REPLACED" in code else None, "after": code["WROTE"]["text"]})
    steps = []
    for s in ex["steps"]:
        got = conn.execute(s["cypher"])
        res = [dict(r) for r in got]
        cols = list(res[0]) if res else []
        assert res, (ex["name"], s["cypher"])
        steps.append({k: s[k] for k in ("title", "say", "cmd", "terms", "cypher") if k in s} | {
            "columns": cols, "rows": [[r[c] for c in cols] for r in res]})
    conn.close()
    line = lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    story = {k: ex[k] for k in ("name", "tab", "sub", "title", "callee", "outcome")} | {
        "source": str(Path(store).resolve().relative_to(ROOT)), "agents": agents, "told": ex["told"] | {"text": told}}
    parts = {"story": line(story), "constraints": cons, "nodes": nodes, "relationships": rels, "steps": steps,
             "questions": questions(ex["params"], shared), "start": start() if ex["name"] == "demo" else []}
    body = ",\n".join(f'"{k}":' + (v if isinstance(v, str) else "[\n" + ",\n".join(map(line, v)) + ("\n]" if v else "]"))
                      for k, v in parts.items())
    return "{\n" + body + "\n}\n"


BUILD = re.compile(r"^const BUILD = '[0-9a-f]*';", re.M)   # graph.js's own copy of the version
SCRIPT = re.compile(r'src="graph\.js(\?v=[0-9a-f]*)?"')


def version():
    """A hash of everything graph.html loads that can change between deploys: graph.js (its BUILD line aside, which
    holds this very hash) and site/graph-data/."""
    import hashlib
    h = hashlib.sha256()
    for f in [ROOT / "site" / "graph.js", *sorted((ROOT / "site" / "graph-data").glob("*.json"))]:
        body = f.read_bytes()
        if f.suffix == ".js":
            body = BUILD.sub("const BUILD = '';", body.decode()).encode()
        h.update(f.name.encode() + b"\0" + body)
    return h.hexdigest()[:12]


def stamped():
    """(the version graph.html asks for, the version graph.js says it is)."""
    html = SCRIPT.search((ROOT / "site" / "graph.html").read_text())
    js = BUILD.search((ROOT / "site" / "graph.js").read_text())
    return (html[1] or "")[3:] if html else None, js[0].split("'")[1] if js else None


def stamp():
    """Write version() into graph.html's script URL and into graph.js's BUILD constant. Returns the version."""
    page, script, v = ROOT / "site" / "graph.html", ROOT / "site" / "graph.js", version()
    html, js = page.read_text(), script.read_text()
    assert len(SCRIPT.findall(html)) == 1 and len(BUILD.findall(js)) == 1, "graph.html loads graph.js once; graph.js has one BUILD"
    page.write_text(SCRIPT.sub(f'src="graph.js?v={v}"', html))
    script.write_text(BUILD.sub(f"const BUILD = '{v}';", js))
    return v


if __name__ == "__main__":
    print("site/graph.html now loads graph.js?v=" + stamp())
