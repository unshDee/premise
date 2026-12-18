"""The open pull requests (or unmerged branches) that `premise pairs` reads, as a Relate graph.

    (:PullRequest {id, head, fork, ord, unparsed})-[:CHANGES {i, path, q, why, old_shape, new_shape, was, now}]->(:Name {leaf})
    (:PullRequest)-[:ADDS_CALL {i, path, line, bare, nargs, kw, star, text}]->(:Name {leaf})
    (:PullRequest)-[:EDITS]->(:Function {key: "path#qualname"})
    (:PullRequest)-[:MERGES {clean}]->(:PullRequest)

CHANGES is a definition the pull request changed so that an existing call may stop binding; ADDS_CALL is a call on
a line it added; EDITS is every function or method it changed or removed; MERGES is whether git merges the heads of
two pull requests that edit the same function without a conflict. A pull request whose head moves is deleted with
its relationships and read again, so nothing stored about it outlives its head.

Candidate pairs are one Cypher join on the name. With a file path the graph is kept between runs, and a pull
request whose head has not moved is not read again. `premise pairs owner/repo` keeps it at <--out>/open-prs.rl, a single file that `relate -d` and
`relate serve -d` open as they are.
"""
import hashlib
import json
from pathlib import Path

import relate

# A stored graph is only reused by the code that wrote it.
VERSION = hashlib.sha256(b"".join((Path(__file__).parent / n).read_bytes()
                                  for n in ("openprs.py", "pairs.py", "contract.py", "check.py"))).hexdigest()[:16]
SCHEMA = [f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
          for label, key in (("PullRequest", "id"), ("Name", "leaf"), ("Function", "key"), ("Meta", "key"))]

PUT = """CREATE (p:PullRequest {id: $id, head: $head, fork: $fork, unparsed: $unparsed})
WITH p
CALL (p) { UNWIND $changes AS r MERGE (n:Name {leaf: r.leaf})
  CREATE (p)-[:CHANGES {i: r.i, path: r.path, q: r.q, why: r.why, old_shape: r.old, new_shape: r.new, was: r.was, now: r.now}]->(n) }
CALL (p) { UNWIND $calls AS r MERGE (n:Name {leaf: r.leaf})
  CREATE (p)-[:ADDS_CALL {i: r.i, path: r.path, line: r.line, bare: r.bare, nargs: r.nargs, kw: r.kw, star: r.star, text: r.text}]->(n) }
CALL (p) { UNWIND $edits AS k MERGE (f:Function {key: k}) CREATE (p)-[:EDITS]->(f) }"""

# Per name, the calls the pull request adds and the other pull requests' changes, as two lists: in odoo one pull
# request adds hundreds of calls to `write` and 438 change one, and every pair of the two as a row is over Relate's
# 256 MB limit on one value. Python pairs them and drops most with binds(). WITH between the two hops matters too:
# in one pattern Relate 1.4 walked every relationship of a busy name for each row (8.5 million walks for 28 rows).
CANDIDATES = """MATCH (b:PullRequest {id: $b})-[c:ADDS_CALL]->(n:Name)
WITH b, n, collect(c {.*}) AS calls
MATCH (a:PullRequest)-[ch:CHANGES]->(n)
WHERE a <> b AND ($only IS NULL OR a.id = $only OR b.id = $only)
RETURN n.leaf AS leaf, calls, collect(ch {.*, A: a.id, ord: a.ord}) AS defs"""

BOTH = """MATCH (a:PullRequest)-[:EDITS]->(f:Function)<-[:EDITS]-(b:PullRequest)
WHERE a.ord < b.ord AND ($only IS NULL OR a.id = $only OR b.id = $only)
RETURN a.id AS first, b.id AS second, f.key AS key ORDER BY a.ord, b.ord, key"""


class Graph:
    def __init__(self, path=":memory:", base=""):
        """base: the branch the pull requests are read against; a graph stored for another base is not reused."""
        self.conn = relate.connect(str(path))
        for s in SCHEMA:
            self.conn.execute(s)
        if self.one("MATCH (m:Meta {key: 'version'}) RETURN m.value AS v") != f"{VERSION} {base}":
            self.conn.execute("MATCH (n) DETACH DELETE n")
            self.conn.execute("CREATE (:Meta {key: 'version', value: $v})", {"v": f"{VERSION} {base}"})

    def one(self, q, params=None):
        return next((r for r in self.conn.execute(q, params or {})), {}).get("v")

    def stale(self, items):
        """The ids among `items` that are not stored, or were stored at another head."""
        stored = {r["id"]: r["head"] for r in self.conn.execute("MATCH (p:PullRequest) RETURN p.id AS id, p.head AS head")}
        return [it["id"] for it in items if stored.get(it["id"], "") != it["head"]]

    def update(self, items, extracted, unparsed):
        """Store what extract() returned for each id in `extracted` (None: nothing to read), then keep only `items`,
        in their order."""
        self.conn.autocommit = False
        for id_, x in extracted.items():
            self.conn.execute("MATCH (p:PullRequest {id: $id}) DETACH DELETE p", {"id": id_})
            self.conn.execute(PUT, {
                "id": id_, "head": x["head"] if x else next(it["head"] for it in items if it["id"] == id_),
                "fork": x and x["fork"], "unparsed": sorted(unparsed.get(id_, ())),
                "changes": [{**d, "i": i, "old": json.dumps(d["old"]), "new": json.dumps(d["new"])}
                            for i, d in enumerate(x["changed"] if x else ())],
                "calls": [{**c, "i": i} for i, c in enumerate(x["calls"] if x else ())],
                "edits": sorted(f"{p}#{q}" for p, q in (x["edited"] if x else ()))})
        self.conn.execute("MATCH (p:PullRequest) WHERE NOT p.id IN $ids DETACH DELETE p", {"ids": [it["id"] for it in items]})
        self.conn.execute("UNWIND $rows AS r MATCH (p:PullRequest {id: r.id}) SET p.ord = r.ord",
                          {"rows": [{"id": it["id"], "ord": i} for i, it in enumerate(items)]})
        self.conn.execute("MATCH (n) WHERE (n:Name OR n:Function) AND NOT EXISTS { (n)<--() } DELETE n")
        self.conn.commit()
        self.conn.autocommit = True

    def candidates(self, only=None):
        """(A, B, def, call) for each definition A changed and call B added with the same name, in the order the
        in-memory scan used: by B, its calls, then A and its definitions. One query per B."""
        ids = [r["id"] for r in self.conn.execute(
            "MATCH (b:PullRequest) WHERE EXISTS { (b)-[:ADDS_CALL]->() } RETURN b.id AS id ORDER BY b.ord")]
        for b in ids:
            calls, defs = [], {}
            for r in self.conn.execute(CANDIDATES, {"only": only, "b": b}):
                calls += [{**c, "leaf": r["leaf"]} for c in r["calls"]]
                defs[r["leaf"]] = sorted(r["defs"], key=lambda d: (d["ord"], d["i"]))
            for c in sorted(calls, key=lambda c: c["i"]):
                for x in defs[c["leaf"]]:
                    # a null property is not stored, so {.*} leaves it out
                    d = {"q": x["q"], "leaf": c["leaf"], "path": x["path"], "why": x["why"], "old": json.loads(x["old_shape"]),
                         "new": json.loads(x["new_shape"]), "was": x.get("was"), "now": x.get("now")}
                    yield x["A"], b, d, {k: c.get(k) for k in ("leaf", "path", "line", "bare", "nargs", "kw", "star", "text")}

    def both(self, only=None):
        """{(a, b): [path#qualname, ...]}: functions both pull requests of a pair changed."""
        out = {}
        for r in self.conn.execute(BOTH, {"only": only}):
            out.setdefault((r["first"], r["second"]), []).append(r["key"])
        return out

    def merges(self):
        """{(a, b): clean} stored for pairs of pull requests at their current heads."""
        return {(r["a"], r["b"]): r["clean"] for r in self.conn.execute(
            "MATCH (a:PullRequest)-[m:MERGES]->(b:PullRequest) RETURN a.id AS a, b.id AS b, m.clean AS clean")}

    def put_merges(self, merges):
        self.conn.execute("UNWIND $rows AS r MATCH (a:PullRequest {id: r.a}), (b:PullRequest {id: r.b}) "
                          "CREATE (a)-[:MERGES {clean: r.clean}]->(b)",
                          {"rows": [{"a": a, "b": b, "clean": c} for (a, b), c in merges.items()]})

    def considered(self):
        return self.one("MATCH (p:PullRequest) WHERE EXISTS { (p)-[:CHANGES|ADDS_CALL]->() } RETURN count(p) AS v")

    def unparsed(self):
        return {f for r in self.conn.execute("MATCH (p:PullRequest) RETURN p.unparsed AS u") for f in r["u"] or ()}
