"""Export examples/demo.rl to site/graph.json, the data the graph explorer (graph.html) loads into Relate in the browser.

Run from the repository root: .venv/bin/python site/graph_export.py
The output is deterministic (store order, sorted keys), so a re-run on the same store gives the same bytes.
bench/checks.py re-exports in memory and fails if the committed file differs.

What it holds: every node (labels, properties) and relationship (type, start and end as node indexes, properties),
the store's uniqueness constraints, the saved questions from premise/questions.cypher with their documented
parameters, and the read-only queries the docs give for examples/demo.rl.
"""
import json
import re
import sys
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "examples" / "demo.rl"
OUT = ROOT / "site" / "graph.json"
# Titles for the queries docs.md gives for examples/demo.rl, matched by a word in each statement.
START = {"labels(n)": "What the graph holds", "RESTS_ON": "Which edits on branch b rest on convert_weights",
         ":CALLS": "Everything that reaches convert_weights"}


def questions():
    out = []
    for block in re.split(r"(?m)^// ## ", (ROOT / "premise" / "questions.cypher").read_text())[1:]:
        name, rest = block.split("\n", 1)
        ask = re.search(r"(?ms)^// Ask this when: (.*?)\n// Parameters:", block)[1]
        out.append({"name": name, "ask": re.sub(r"\s*\n//\s*", " ", ask).strip(),
                    "statement": ("// ## " + block).rstrip("\n") + "\n",
                    "parameters": json.loads(re.search(r"(?m)^// Parameters: (\{.*?\})", block)[1])})
    return out


def start():
    found = re.findall(r'(?m)^relate --read-only -d examples/demo\.rl "(.*)"$', (ROOT / "site" / "docs.md").read_text())
    stmts = list(dict.fromkeys(found))
    out = [{"title": t, "statement": s} for word, t in START.items() for s in stmts if word in s]
    assert len(out) == len(stmts) == len(START), stmts
    return out


def build():
    conn = relate.connect(str(STORE), read_only=True)
    rows = list(conn.execute("MATCH (n) RETURN id(n) AS id, labels(n) AS labels, properties(n) AS p ORDER BY id"))
    index = {r["id"]: i for i, r in enumerate(rows)}
    nodes = [{"labels": r["labels"], "properties": r["p"]} for r in rows]
    rels = [{"type": r["t"], "start": index[r["a"]], "end": index[r["b"]], "properties": r["p"]}
            for r in conn.execute("MATCH (a)-[r]->(b) RETURN id(r) AS id, id(a) AS a, id(b) AS b, type(r) AS t, "
                                  "properties(r) AS p ORDER BY id")]
    cons = sorted(({"name": r["name"], "label": r["labelsOrTypes"][0], "property": r["properties"][0]}
                   for r in conn.execute("SHOW CONSTRAINTS") if r["type"] == "NODE_PROPERTY_UNIQUENESS"),
                  key=lambda c: c["name"])
    conn.close()
    line = lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    parts = {"source": line("examples/demo.rl"), "constraints": cons, "nodes": nodes, "relationships": rels,
             "questions": questions(), "start": start()}
    body = ",\n".join(f'"{k}":' + (v if isinstance(v, str) else "[\n" + ",\n".join(map(line, v)) + "\n]")
                      for k, v in parts.items())
    return "{\n" + body + "\n}\n"


if __name__ == "__main__":
    OUT.write_text(build())
    data = json.loads(OUT.read_text())
    print(f"{OUT.relative_to(ROOT)}: {len(data['nodes'])} nodes, {len(data['relationships'])} relationships, "
          f"{len(data['questions'])} saved questions, {len(data['start'])} start queries", file=sys.stderr)
