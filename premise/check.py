"""Queries over the Premise graph: the staleness check, impact, and browsing.

`check()` is the only writer here. It snapshots what the base ref and the fork
point say about the symbols a branch rested on (deterministically, from git),
then runs one Cypher traversal (stale.cypher).
"""
import subprocess
import time
from pathlib import Path

import relate

from . import recorder

STALE = Path(__file__).with_name("stale.cypher").read_text()
BREAKING = ("signature", "removed", "file")

SNAPSHOT_RESET = """
MERGE (r:Ref {name: $name}) SET r.commit = $commit, r.ts = $ts
WITH r OPTIONAL MATCH (r)-[h:HAS]->() DELETE h
"""
SNAPSHOT = "MATCH (r:Ref {name: $name}) WITH r " + recorder.UPSERT + " MERGE (r)-[:HAS]->(v)"

# Downstream of a symbol: edits that rest on any version of it, then edits that
# rest on what those edits wrote, up to 4 hops.
# ponytail: from hop 2 on this follows everything an edit wrote, not only the
# symbols that call the previous hop, so deep results over-approximate.
IMPACT = """
MATCH (sym:Symbol {key: $key})-[:HAS_VERSION]->(v0:SymbolVersion)
MATCH (v0) (()<-[:RESTS_ON]-(e:ToolCall)-[:WROTE]->()){1,4} (w:SymbolVersion)
WITH last(e) AS x, size(e) AS hops, w
// Relate 1.0.1: grouping by a node taken from a path group loses its
// properties, so group by the scalar fields instead.
WITH x.id AS edit, x.branch AS branch, x.tool AS tool, x.path AS file, x.ts AS ts,
     x.prompt AS pid, min(hops) AS depth, collect(DISTINCT w.path + '#' + w.name) AS wrote
OPTIONAL MATCH (q:Prompt {id: pid})
RETURN edit, branch, tool, file, depth, wrote, q.text AS prompt
ORDER BY depth, ts
"""
SYMBOLS = """
MATCH (sym:Symbol)-[:HAS_VERSION]->(v:SymbolVersion)
OPTIONAL MATCH (v)<-[:RESTS_ON]-(e:ToolCall)
WITH sym, count(DISTINCT v) AS versions, count(DISTINCT e) AS dependents
WHERE dependents > 0
RETURN sym.key AS symbol, versions, dependents ORDER BY dependents DESC, symbol
"""
TIMELINE = """
MATCH (s:Session)-[:MADE]->(t:ToolCall)
OPTIONAL MATCH (t)-[r]->(v:SymbolVersion)
OPTIONAL MATCH (q:Prompt {id: t.prompt})
RETURN t.id AS id, t.ts AS ts, t.branch AS branch, s.id AS session, t.tool AS tool,
       t.path AS file, q.text AS prompt,
       collect(DISTINCT type(r) + ' ' + v.path + '#' + v.name) AS touched
ORDER BY ts DESC LIMIT 500
"""
BRANCHES = "MATCH (t:ToolCall) RETURN t.branch AS branch, count(t) AS calls ORDER BY branch"


def git(root, *args):
    r = subprocess.run(["git", *args], cwd=root, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def snapshot(conn, name, commit, root, paths):
    """Record which symbol versions `commit` holds for `paths` under Ref `name`."""
    syms = []
    for path in paths:
        syms += recorder.parse(git(root, "show", f"{commit}:{path}"), Path(path).suffix, path)[0]
    conn.execute(SNAPSHOT_RESET, {"name": name, "commit": commit, "ts": time.time_ns()})
    conn.execute(SNAPSHOT, {"name": name, "syms": syms})


def check(cwd, branch=None, base="main"):
    """Stale edits on `branch` (default: the branch checked out in `cwd`) against `base`."""
    root, main_root, current = recorder.git_context(Path(cwd).resolve())
    branch = branch or current
    out = {"branch": branch, "base": base, "findings": [], "error": None}
    base_commit = (git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}") or b"").decode().strip()
    fork_commit = (git(root, "merge-base", base, branch) or b"").decode().strip()
    if not base_commit or not fork_commit:
        out["error"] = f"cannot compare: no common history between '{base}' and '{branch}'"
        return out
    now, fork = f"now:{base}:{branch}", f"fork:{base}:{branch}"  # one snapshot pair per (base, branch)
    conn, _ = recorder.connect(recorder.store_path(main_root))
    try:
        conn.autocommit = False
        paths = [r["path"] for r in conn.execute(
            "MATCH (:ToolCall {branch: $branch})-[:RESTS_ON]->(v:SymbolVersion) RETURN DISTINCT v.path AS path",
            {"branch": branch})]
        snapshot(conn, now, base_commit, root, paths)
        snapshot(conn, fork, fork_commit, root, paths)
        conn.commit()
        for r in conn.execute(STALE, {"branch": branch, "now": now, "fork": fork}):
            f = dict(r)
            f["changed_by"] = [c for c in f["changed_by"] if c.get("edit")]
            out["findings"].append(f)
    finally:
        conn.close()
    out.update(base_commit=base_commit, fork_commit=fork_commit,
               breaking=sum(f["severity"] in BREAKING for f in out["findings"]))
    return out


def read(cwd, query, params=None):
    """Rows of a read-only query; [] when no store exists yet."""
    store = recorder.store_path(recorder.git_context(Path(cwd).resolve())[1])
    if not store.exists():
        return []
    conn = relate.connect(str(store), read_only=True)
    try:
        return [dict(r) for r in conn.execute(query, params or {})]
    finally:
        conn.close()
