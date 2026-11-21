"""Export one example store to the JSON the graph page (graph.html) loads into Relate in the browser.

examples/build.py calls export() for every example after recording it; run that, not this file.
The output is deterministic (store order, sorted keys), so a re-export of the same store gives the same bytes.
bench/checks.py re-exports in memory and fails if a committed file differs.

What it holds: every node (labels, properties) and relationship (type, start and end as node indexes, properties),
the store's uniqueness constraints, the example's story (from examples/build.py, with each agent's prompt and code
read from the store, and what the hook told the agent), the tour's steps with the rows Relate returns for each,
the saved questions from premise/questions.cypher with this example's parameters, and, for the demo race, the
read-only queries the docs give for examples/demo.rl.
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


def questions(params):
    out = []
    for block in re.split(r"(?m)^// ## ", (ROOT / "premise" / "questions.cypher").read_text())[1:]:
        name, rest = block.split("\n", 1)
        ask = re.search(r"(?ms)^// Ask this when: (.*?)\n// Parameters:", block)[1]
        documented = json.loads(re.search(r"(?m)^// Parameters: (\{.*?\})", block)[1])
        out.append({"name": name, "ask": re.sub(r"\s*\n//\s*", " ", ask).strip(),
                    "statement": ("// ## " + block).rstrip("\n") + "\n",
                    "parameters": {k: params[k] for k in documented}})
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
    agents = []
    for a in ex["agents"]:  # before: what code["edit"] replaced; after: what code["last"] (default: the same edit) wrote
        c = a["code"]
        code = {r["how"]: r for r in q(CODE, {"edit": c["edit"], "name": c["name"]}) if r["how"] == "REPLACED"} | {
            r["how"]: r for r in q(CODE, {"edit": c.get("last", c["edit"]), "name": c["name"]}) if r["how"] == "WROTE"}
        assert "WROTE" in code, (ex["name"], a)
        agents.append({k: a[k] for k in ("session", "name", "branch", "did")} | {
            "asked": asked[a["session"]], "path": code["WROTE"]["path"], "edit": a["code"]["edit"],
            "before": code["REPLACED"]["text"] if "REPLACED" in code else None, "after": code["WROTE"]["text"]})
    steps = []
    for s in ex["steps"]:
        got = conn.execute(s["cypher"])
        res = [dict(r) for r in got]
        cols = list(res[0]) if res else []
        assert res, (ex["name"], s["cypher"])
        steps.append({"say": s["say"], "cypher": s["cypher"], "columns": cols, "rows": [[r[c] for c in cols] for r in res]})
    conn.close()
    line = lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    story = {k: ex[k] for k in ("name", "tab", "title", "adds", "happened", "landed")} | {
        "source": str(Path(store).resolve().relative_to(ROOT)), "agents": agents, "told": ex["told"] | {"text": told}}
    parts = {"story": line(story), "constraints": cons, "nodes": nodes, "relationships": rels, "steps": steps,
             "questions": questions(ex["params"]), "start": start() if ex["name"] == "demo" else []}
    body = ",\n".join(f'"{k}":' + (v if isinstance(v, str) else "[\n" + ",\n".join(map(line, v)) + ("\n]" if v else "]"))
                      for k, v in parts.items())
    return "{\n" + body + "\n}\n"
