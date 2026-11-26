"""The two questions Premise asks its graph, in Cypher on Relate and in SQL on SQLite.

    .venv/bin/python bench/sql_compare.py

Copies examples/demo.rl into an in-memory SQLite database (one table per node
label and relationship type the questions touch), runs each question both ways,
checks the rows are equal, and prints the size of each query and its time.

ponytail: one small graph (the demo). The times say both are fast here, nothing
about large stores. A quantified path never repeats a relationship and the SQL
does not check that, so on a call graph with cycles the SQL needs one more
condition; the demo has none.
"""
import json
import sqlite3
import time
from pathlib import Path

import relate

DEMO = Path(__file__).resolve().parent.parent / "examples" / "demo.rl"

SCHEMA = """
CREATE TABLE tool_call (id TEXT PRIMARY KEY, branch TEXT, path TEXT);
CREATE TABLE symbol_version (key TEXT PRIMARY KEY, hash TEXT, name TEXT, path TEXT);
CREATE TABLE ref_has (ref TEXT, version TEXT REFERENCES symbol_version);
CREATE TABLE has_version (symbol TEXT, version TEXT REFERENCES symbol_version);
CREATE TABLE rests_on (edit TEXT REFERENCES tool_call, version TEXT REFERENCES symbol_version);
CREATE TABLE calls (src TEXT REFERENCES symbol_version, dst TEXT REFERENCES symbol_version);
CREATE INDEX i1 ON has_version (version); CREATE INDEX i2 ON has_version (symbol);
CREATE INDEX i3 ON ref_has (ref); CREATE INDEX i4 ON rests_on (edit); CREATE INDEX i5 ON calls (src);
"""
COPY = {  # table: the Cypher that returns its rows
    "tool_call": "MATCH (e:ToolCall) RETURN e.id, e.branch, e.path",
    "symbol_version": "MATCH (v:SymbolVersion) RETURN v.key, v.hash, v.name, v.path",
    "ref_has": "MATCH (r:Ref)-[:HAS]->(v:SymbolVersion) RETURN r.name, v.key",
    "has_version": "MATCH (s:Symbol)-[:HAS_VERSION]->(v:SymbolVersion) RETURN s.key, v.key",
    "rests_on": "MATCH (e:ToolCall)-[:RESTS_ON]->(v:SymbolVersion) RETURN e.id, v.key",
    "calls": "MATCH (a:SymbolVersion)-[:CALLS]->(b:SymbolVersion) RETURN a.key, b.key",
}

# 1. Which edits on a branch rest on a function version that main has replaced since the fork?
STALE_CYPHER = """
MATCH (e:ToolCall {branch: $branch})-[:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
RETURN e.id AS edit, e.path AS file, sym.key AS symbol
"""
STALE_SQL = """
SELECT e.id AS edit, e.path AS file, hv.symbol AS symbol
FROM tool_call e
JOIN rests_on d ON d.edit = e.id
JOIN symbol_version old ON old.key = d.version
JOIN has_version hv ON hv.version = old.key
JOIN has_version hw ON hw.symbol = hv.symbol
JOIN ref_has fork ON fork.version = hw.version AND fork.ref = :fork
JOIN symbol_version was ON was.key = hw.version
LEFT JOIN (
  SELECT hc.symbol AS symbol, v.hash AS hash
  FROM ref_has now
  JOIN has_version hc ON hc.version = now.version
  JOIN symbol_version v ON v.key = hc.version
  WHERE now.ref = :now
) cur ON cur.symbol = hv.symbol
WHERE e.branch = :branch
  AND (cur.hash IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash))
"""

# 2. What reaches a function through a chain of up to six calls, and through which functions?
CHAIN_CYPHER = """
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (:SymbolVersion {name: $name})
RETURN w.path AS file, w.name AS name, [x IN m | x.name] AS through
"""
CHAIN_SQL = """
WITH RECURSIVE chain (start, at, depth, through) AS (
  SELECT c.src, c.dst, 1, json_array(v.name)
  FROM calls c JOIN symbol_version v ON v.key = c.dst
  UNION ALL
  SELECT ch.start, c.dst, ch.depth + 1, json_insert(ch.through, '$[#]', v.name)
  FROM chain ch
  JOIN calls c ON c.src = ch.at
  JOIN symbol_version v ON v.key = c.dst
  WHERE ch.depth < 6
)
SELECT w.path AS file, w.name AS name, chain.through AS through
FROM chain
JOIN symbol_version w ON w.key = chain.start
JOIN symbol_version t ON t.key = chain.at
WHERE t.name = :name
"""


def size(q):
    lines = [x for x in q.strip().splitlines()]
    return f"{len(lines)} lines, {len(q.split())} words"


def timed(f):
    f()  # warm: parse and plan once
    t = time.perf_counter()
    rows = f()
    return rows, (time.perf_counter() - t) * 1000


def main():
    graph = relate.connect(str(DEMO), read_only=True)
    sql = sqlite3.connect(":memory:")
    sql.row_factory = sqlite3.Row
    sql.executescript(SCHEMA)
    for table, q in COPY.items():
        rows = [tuple(dict(r).values()) for r in graph.execute(q, {})]
        sql.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)

    def norm(rows):
        out = []
        for r in rows:
            r = dict(r)
            if isinstance(r.get("through"), str):
                r["through"] = json.loads(r["through"])
            out.append(json.dumps(r, sort_keys=True))
        return sorted(out)

    cases = [("stale edits on branch b", STALE_CYPHER, STALE_SQL,
              {"branch": "b", "fork": "fork:main:b", "now": "now:main:b"}),
             ("call chains to convert_weights", CHAIN_CYPHER, CHAIN_SQL, {"name": "convert_weights"})]
    for title, cy, sq, params in cases:
        a, ta = timed(lambda: list(graph.execute(cy, params)))
        b, tb = timed(lambda: sql.execute(sq, params).fetchall())
        assert a and norm(a) == norm(b), (title, norm(a), norm(b))
        print(f"{title}: {len(a)} rows, the same from both")
        print(f"  Cypher on Relate: {size(cy)}, {ta:.2f} ms")
        print(f"  SQL on SQLite:    {size(sq)}, {tb:.2f} ms")
    print(f"SQL also needs a schema: {size(SCHEMA)}")
    graph.close()


if __name__ == "__main__":
    main()
