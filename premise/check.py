"""Queries over the Premise graph: the staleness check, impact, and browsing.

`check()` is the only writer here. It snapshots what the base ref and the fork
point say about the symbols a branch rested on (deterministically, from git),
then runs one Cypher traversal (stale.cypher).
"""
import subprocess
import time
from pathlib import Path

import relate

from . import contract, recorder

STALE = Path(__file__).with_name("stale.cypher").read_text()
BREAKING = ("signature", "removed", "file")
BRIEFED = ("broken", "changed")  # verdicts the agent is told about at the end of its turn
CALLERS = "MATCH (:ToolCall {id: $edit})-[:WROTE]->(v:SymbolVersion) WHERE v.name IN $names RETURN v.text AS text"

SNAPSHOT_RESET = """
MERGE (r:Ref {name: $name}) SET r.commit = $commit, r.ts = $ts
WITH r OPTIONAL MATCH (r)-[h:HAS]->() DELETE h
"""
SNAPSHOT = "MATCH (r:Ref {name: $name}) WITH r " + recorder.UPSERT + " MERGE (r)-[:HAS]->(v)"

# What `check` remembers about a stale edit: which version of the symbol on the
# base it was stale against, and when the agent was told.
FLAG = """
MATCH (e:ToolCall {id: $edit}), (t:SymbolVersion {key: $target})
MERGE (e)-[g:FLAGGED]->(t) ON CREATE SET g.ts = $ts, g.severity = $severity, g.by = $by
"""
TOLD = """
MATCH (e:ToolCall {branch: $branch})-[g:FLAGGED]->() WHERE e.id IN $ids SET g.told = $ts
"""
# Every flagged edit on a branch with what has happened since. `fixes` are later
# edits to the same file that rest on the version it was flagged against;
# `rewrote` are later edits that rewrote the calling function itself.
FLAGGED = """
MATCH (e:ToolCall {branch: $branch})-[g:FLAGGED]->(t:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (e)-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (f:ToolCall {branch: $branch})-[:RESTS_ON]->(t) WHERE f.path = e.path AND f.ts > e.ts
OPTIONAL MATCH (l:ToolCall {branch: $branch}) WHERE l.path = e.path AND l.ts > g.ts AND l.tool <> 'Read'
OPTIONAL MATCH (rw:ToolCall {branch: $branch})-[:WROTE]->(nv:SymbolVersion)
  WHERE rw.path = e.path AND rw.ts > g.ts AND nv.name IN d.callers
OPTIONAL MATCH (by:ToolCall) WHERE by.id IN g.by
OPTIONAL MATCH (why:Prompt {id: by.prompt})
OPTIONAL MATCH (mine:Prompt {id: e.prompt})
RETURN e.id AS edit, e.tool AS tool, e.path AS file, e.ts AS ts, d.via AS via, d.callers AS callers,
       sym.key AS symbol, g.severity AS severity, g.ts AS flagged, g.told AS told,
       old.text AS rested_on, t.text AS now, old.hash AS rested_on_hash, t.hash AS now_hash,
       t.key AS target, cur.key AS cur, mine.text AS prompt,
       collect(DISTINCT f.id) AS fixes, collect(DISTINCT l.id) AS later, collect(DISTINCT rw.id) AS rewrote,
       collect(DISTINCT {edit: by.id, branch: by.branch, prompt: why.text}) AS changed_by
ORDER BY ts, symbol
"""
# Second order: code on the branch that calls, through up to six of the branch's
# own functions, something a flagged edit wrote against the old version.
DOWNSTREAM = """
MATCH (e1:ToolCall {branch: $branch})-[:FLAGGED]->(:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (e1)-[:WROTE]->(w0:SymbolVersion)-[:CALLS]->(:SymbolVersion)<-[:HAS_VERSION]-(sym)
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (w0)
MATCH (e:ToolCall {branch: $branch})-[:WROTE]->(w)
RETURN e.id AS edit, e.tool AS tool, e.path AS file, e.ts AS ts, w.key AS vkey,
       w.path + '#' + w.name AS wrote, [x IN m | x.key] AS chain, [x IN m | x.name] AS through,
       e1.id AS root, sym.key AS symbol
ORDER BY ts
"""
SUPERSEDED = "MATCH (:ToolCall {branch: $branch})-[:REPLACED]->(v:SymbolVersion) RETURN v.key AS key"
EDITS = """
MATCH (t:ToolCall) WHERE t.branch IN $branches AND t.tool <> 'Read'
OPTIONAL MATCH (t)-[:WROTE]->(v:SymbolVersion)
RETURN t.id AS id, t.ts AS ts, t.branch AS branch, t.tool AS tool, t.path AS file,
       collect(DISTINCT v.name) AS wrote
ORDER BY ts
"""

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


def grade(conn, f):
    """(verdict, [what changed]) for a flagged edit; see contract.verdict."""
    if f["severity"] in ("removed", "file"):
        return "broken", []
    texts = [r["text"] for r in conn.execute(CALLERS, {"edit": f["edit"], "names": f["callers"] or []})]
    leaf = f["symbol"].rsplit("#", 1)[-1].rsplit(".", 1)[-1]
    v, changes = contract.verdict(f["rested_on"] or "", f["now"], texts, leaf)
    if v == "unknown" and f["now"]:  # a span too long to store whole: the header still says how it is called
        stub = [contract.header(t) + "\n    pass\n" for t in (f["rested_on"] or "", f["now"])]
        if contract.verdict(*stub, texts, leaf)[0] == "broken":
            v, changes = contract.verdict(*stub, texts, leaf)
    if v == "unknown":  # a class, or a header that does not parse: fall back to the header comparison
        v = "broken" if f["severity"] == "signature" else "touched"
    return v, [c["text"] for c in changes]


def check(cwd, branch=None, base="main", tell=False):
    """Edits on `branch` (default: the one checked out in `cwd`) that rest on code `base` has changed.

    Every stale edit found is recorded as a FLAGGED edge, so the result also
    carries history: `findings` are still open, `resolved` were fixed by a later
    edit that rests on the new version. With `tell`, open breaking findings not
    yet reported to the agent are returned in `untold` and marked as told.
    """
    root, main_root, current = recorder.git_context(Path(cwd).resolve())
    branch = branch or current
    out = {"branch": branch, "base": base, "findings": [], "resolved": [], "indirect": [], "built_on": [], "untold": [], "edits": [],
           "error": None, "breaking": 0, "recorded": 0}
    base_commit = (git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}") or b"").decode().strip()
    fork_commit = (git(root, "merge-base", base, branch) or b"").decode().strip()
    if not base_commit or not fork_commit:
        out["error"] = f"cannot compare: no common history between '{base}' and '{branch}'"
        return out
    now, fork = f"now:{base}:{branch}", f"fork:{base}:{branch}"  # one snapshot pair per (base, branch)
    ts = time.time_ns()
    conn, _ = recorder.connect(recorder.store_path(main_root))
    try:
        conn.autocommit = False
        paths = [r["path"] for r in conn.execute(
            "MATCH (:ToolCall {branch: $branch})-[:RESTS_ON]->(v:SymbolVersion) RETURN DISTINCT v.path AS path",
            {"branch": branch})]
        snapshot(conn, now, base_commit, root, paths)
        snapshot(conn, fork, fork_commit, root, paths)
        for r in list(conn.execute(STALE, {"branch": branch, "now": now, "fork": fork})):
            conn.execute(FLAG, {"edit": r["edit"], "target": r["target"], "severity": r["severity"], "ts": ts,
                                "by": [c["edit"] for c in r["changed_by"] if c.get("edit")]})
        seen, rows, informed = {}, [dict(r) for r in conn.execute(FLAGGED, {"branch": branch, "now": now})], {}
        for f in rows:  # when the branch's agent was first told about each changed version
            if f["told"]:
                informed[f["target"]] = min(f["told"], informed.get(f["target"], f["told"]))
        for f in rows:
            # An edit made after the agent was told is not a stale premise: the agent knew.
            # A flagged caller rewritten after that counts as fixed, merged or not.
            # ponytail: Premise cannot judge whether the rewrite is right, only that it happened.
            if f["ts"] > informed.get(f["target"], f["ts"]):
                continue
            f["changed_by"] = [c for c in f["changed_by"] if c.get("edit")]
            removed = f["severity"] == "removed"
            f["fixes"] = sorted({x for x in (f.pop("later") if removed else f["fixes"] + f["rewrote"]) if x})
            f.pop("rewrote", None)
            f["now"] = None if removed else f["now"]
            cur = f.pop("cur")
            f["verdict"], f["changes"] = grade(conn, f)
            if f["verdict"] is None:  # only formatting or comments changed
                continue
            # Still open while the base holds what it was flagged against (or still lacks the symbol).
            if f["fixes"] or (cur is None if removed else cur == f["target"]):
                seen[f["edit"], f["symbol"]] = f
        for f in seen.values():
            out["resolved" if f["fixes"] else "findings"].append(f)
        # Built on an open finding, through versions the branch has not rewritten since.
        open_edits = {f["edit"]: f for f in out["findings"]}
        gone = {r["key"] for r in conn.execute(SUPERSEDED, {"branch": branch})}
        flagged = {f["edit"]: f for f in seen.values()}
        indirect, history = {}, {}
        for r in conn.execute(DOWNSTREAM, {"branch": branch}):
            d = dict(r)
            direct = d["edit"] in flagged and d["wrote"].partition("#")[2] in (flagged[d["edit"]]["callers"] or [])
            if d["root"] not in flagged or direct:
                continue
            key, live = (d["edit"], d["wrote"]), not gone & {d.pop("vkey"), *d["chain"]}
            for into in (history, *([indirect] if live and d["root"] in open_edits else [])):
                if key not in into or len(d["chain"]) < len(into[key]["chain"]):
                    into[key] = d
        out["indirect"] = list(indirect.values())
        out["built_on"] = list(history.values())  # ever built on a flagged edit, fixed or not
        out["breaking"] = sum(f["verdict"] == "broken" for f in out["findings"])
        if tell:
            out["untold"] = [f for f in out["findings"] if f["verdict"] in BRIEFED and not f["told"]]
            conn.execute(TOLD, {"branch": branch, "ids": [f["edit"] for f in out["untold"]], "ts": ts})
        branches = sorted({branch} | {c["branch"] for f in seen.values() for c in f["changed_by"]})
        out["edits"] = [dict(r) for r in conn.execute(EDITS, {"branches": branches})]
        out["recorded"] = sum(e["branch"] == branch for e in out["edits"])  # 0: this branch was never seen editing
        conn.commit()
    finally:
        conn.close()
    landed = (git(root, "log", "-1", "--format=%ct", base_commit) or b"0").decode().strip()
    clean = subprocess.run(["git", "merge-tree", "--write-tree", base, branch], cwd=root, capture_output=True)
    out.update(base_commit=base_commit, fork_commit=fork_commit, base_ts=int(landed) * 10**9,
               merges_cleanly={0: True, 1: False}.get(clean.returncode))  # None: git too old to say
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
