"""The questions Premise asks its graph, in Cypher on Relate and in SQL on SQLite.

    uv run python bench/sql_compare.py

Copies examples/demo.rl into an in-memory SQLite database (one table per node
label and relationship type the questions touch), runs each question both ways,
checks the rows are equal, and prints the size of each query and its time.
The third question, whether a call still binds (premise/binds.cypher), needs the
data PREMISE_BIND=cypher records (TAKES, MAKES, PASSES), which examples/demo.rl
was built without: it runs on the demo scenario recorded again with the flag on,
in a temporary directory.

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
CREATE TABLE binds_version (key TEXT PRIMARY KEY, first BOOLEAN, vararg BOOLEAN, varkw BOOLEAN, takes TEXT);
CREATE TABLE wrote (edit TEXT REFERENCES tool_call, version TEXT REFERENCES symbol_version);
CREATE TABLE param (key TEXT PRIMARY KEY, name TEXT);
CREATE TABLE takes (version TEXT REFERENCES symbol_version, param TEXT REFERENCES param, pos INTEGER, required BOOLEAN);
CREATE TABLE call (key TEXT PRIMARY KEY, caller TEXT REFERENCES symbol_version, callee TEXT REFERENCES symbol_version,
                   npos INTEGER, star BOOLEAN, kwstar BOOLEAN, fills_first BOOLEAN, text TEXT);
CREATE TABLE passes (call TEXT REFERENCES call, param TEXT REFERENCES param, pos INTEGER, kw TEXT);
CREATE INDEX i6 ON takes (version); CREATE INDEX i7 ON passes (call); CREATE INDEX i8 ON wrote (edit);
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
    "binds_version": "MATCH (v:SymbolVersion) WHERE v.takes IS NOT NULL RETURN v.key, v.first, v.vararg, v.varkw, v.takes",
    "wrote": "MATCH (e:ToolCall)-[:WROTE]->(v:SymbolVersion) RETURN e.id, v.key",
    "param": "MATCH (p:Param) RETURN p.key, p.name",
    "takes": "MATCH (v:SymbolVersion)-[t:TAKES]->(p:Param) RETURN v.key, p.key, t.pos, t.required",
    "call": "MATCH (w:SymbolVersion)-[:MAKES]->(c:Call)-[:TO]->(old:SymbolVersion) "
            "RETURN c.key, w.key, old.key, c.npos, c.star, c.kwstar, c.fills_first, c.text",
    "passes": "MATCH (c:Call)-[a:PASSES]->(p:Param) RETURN c.key, p.key, a.pos, a.kw",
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

# 3. Which calls written on a branch no longer bind to the version main holds now? (premise/binds.cypher's rule)
BIND_CYPHER = """
MATCH (e:ToolCall {branch: $branch})-[:WROTE]->(w:SymbolVersion)-[:MAKES]->(c:Call)-[:TO]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WHERE cur <> old AND NOT c.star AND cur.takes <> 'unread'
WITH w, c, old, cur,
     CASE WHEN cur.first AND NOT c.fills_first THEN 1 ELSE 0 END AS s,
     CASE WHEN old.first AND NOT c.fills_first THEN 1 ELSE 0 END AS so
WITH w, c, cur,
     [(cur)-[t:TAKES]->(p:Param) WHERE t.pos IS NULL OR t.pos >= s | {name: p.name, pos: t.pos - s, required: t.required}] AS now,
     [(old)-[t:TAKES]->(p:Param) WHERE t.pos >= so | p.name] AS was_positional,
     [(c)-[a:PASSES]->(p:Param) WHERE a.kw IS NOT NULL | p.name] AS given,
     [(c)-[a:PASSES]->(p:Param) WHERE a.pos IS NOT NULL | {name: p.name, pos: a.pos}] AS placed
WITH w, c, cur, now, was_positional, given, placed, [x IN now WHERE x.pos IS NOT NULL] AS positional
WHERE any(a IN placed WHERE any(b IN positional WHERE b.pos = a.pos AND b.name <> a.name
          AND (a.name IN [x IN positional | x.name] OR b.name IN was_positional)))
   OR NOT c.kwstar AND (NOT cur.vararg AND c.npos > size(positional)
       OR NOT cur.varkw AND any(k IN given WHERE NOT k IN [x IN now | x.name])
       OR any(x IN now WHERE x.required AND NOT x.name IN given AND (x.pos IS NULL OR x.pos >= c.npos)))
RETURN DISTINCT w.key AS caller, c.text AS call
"""
BIND_SQL = """
WITH s AS (  -- each call the branch wrote, with the version main holds now of the function it calls
  SELECT DISTINCT c.key, c.caller, c.callee, c.npos, c.kwstar, c.text, cur.key AS cur, bc.vararg, bc.varkw,
         CASE WHEN bc.first AND NOT c.fills_first THEN 1 ELSE 0 END AS s,
         CASE WHEN bo.first AND NOT c.fills_first THEN 1 ELSE 0 END AS so
  FROM tool_call e
  JOIN wrote wr ON wr.edit = e.id
  JOIN call c ON c.caller = wr.version
  JOIN has_version ho ON ho.version = c.callee
  JOIN has_version hc ON hc.symbol = ho.symbol
  JOIN ref_has r ON r.version = hc.version AND r.ref = :now
  JOIN symbol_version cur ON cur.key = hc.version
  JOIN binds_version bc ON bc.key = cur.key
  JOIN binds_version bo ON bo.key = c.callee
  WHERE e.branch = :branch AND cur.key <> c.callee AND NOT c.star AND bc.takes <> 'unread'
),
now AS (  -- what the current version takes, as each call sees it
  SELECT s.key AS call, p.name, t.pos - s.s AS pos, t.required
  FROM s JOIN takes t ON t.version = s.cur JOIN param p ON p.key = t.param
  WHERE t.pos IS NULL OR t.pos >= s.s
),
given AS (SELECT a.call, p.name FROM passes a JOIN param p ON p.key = a.param WHERE a.kw IS NOT NULL),
broken AS (
  SELECT s.key FROM s  -- shifted
  JOIN passes a ON a.call = s.key AND a.pos IS NOT NULL JOIN param pa ON pa.key = a.param
  JOIN now b ON b.call = s.key AND b.pos = a.pos AND b.name <> pa.name
  WHERE pa.name IN (SELECT name FROM now WHERE call = s.key AND pos IS NOT NULL)
     OR b.name IN (SELECT p.name FROM takes t JOIN param p ON p.key = t.param WHERE t.version = s.callee AND t.pos >= s.so)
  UNION
  SELECT s.key FROM s WHERE NOT s.kwstar AND (
       NOT s.vararg AND s.npos > (SELECT count(*) FROM now WHERE now.call = s.key AND now.pos IS NOT NULL)
    OR NOT s.varkw AND EXISTS (SELECT 1 FROM given g WHERE g.call = s.key
                               AND g.name NOT IN (SELECT name FROM now WHERE now.call = s.key))
    OR EXISTS (SELECT 1 FROM now n WHERE n.call = s.key AND n.required AND (n.pos IS NULL OR n.pos >= s.npos)
               AND n.name NOT IN (SELECT name FROM given g WHERE g.call = s.key)))
)
SELECT DISTINCT s.caller AS caller, s.text AS call FROM s WHERE s.key IN (SELECT key FROM broken)
"""


def size(q):
    lines = [x for x in q.strip().splitlines()]
    return f"{len(lines)} lines, {len(q.split())} words"


def timed(f):
    f()  # warm: parse and plan once
    t = time.perf_counter()
    rows = f()
    return rows, (time.perf_counter() - t) * 1000


def load(graph):
    """An in-memory SQLite database with the rows of `graph` that the questions read."""
    sql = sqlite3.connect(":memory:")
    sql.row_factory = sqlite3.Row
    sql.executescript(SCHEMA)
    for table, q in COPY.items():
        rows = [tuple(dict(r).values()) for r in graph.execute(q, {})]
        if rows:
            sql.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)
    return sql


def bound_demo(tmp):
    """The demo scenario recorded with PREMISE_BIND=cypher and checked once (which writes the Ref snapshots)."""
    import os
    import sys
    sys.path.insert(0, str(DEMO.parent.parent))
    from premise import check, demo
    os.environ["PREMISE_BIND"] = "cypher"
    paths = demo.build(tmp)
    os.environ["PREMISE_STORE"] = str(paths["store"])
    check.check(paths["b"])
    return paths["store"]


def main():
    import tempfile
    graph = relate.connect(str(DEMO), read_only=True)
    sql = load(graph)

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
    tmp = tempfile.TemporaryDirectory()
    for title, cy, sq, params in cases + [("calls on branch b that no longer bind", BIND_CYPHER, BIND_SQL,
                                           {"branch": "b", "now": "now:main:b"})]:
        if cy is BIND_CYPHER:
            graph.close()
            graph = relate.connect(str(bound_demo(Path(tmp.name))), read_only=True)
            sql = load(graph)
        a, ta = timed(lambda: list(graph.execute(cy, params)))
        b, tb = timed(lambda: sql.execute(sq, params).fetchall())
        assert a and norm(a) == norm(b), (title, norm(a), norm(b))
        print(f"{title}: {len(a)} rows, the same from both")
        print(f"  Cypher on Relate: {size(cy)}, {ta:.2f} ms")
        print(f"  SQL on SQLite:    {size(sq)}, {tb:.2f} ms")
    print(f"SQL also needs a schema: {size(SCHEMA)}")
    graph.close()
    tmp.cleanup()


if __name__ == "__main__":
    main()
