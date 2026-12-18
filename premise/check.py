"""Queries over the Premise graph: the staleness check in both directions.

`check()` is the only writer here. It snapshots what the base ref and the fork
point say about the symbols a branch rested on (deterministically, from git),
then runs one Cypher traversal (stale.cypher). `breaks()` is the other
direction: functions the branch changed that new code on the base still calls
the old way.
"""
import ast
import builtins
import re
import subprocess
import sys
import time
from pathlib import Path

import relate

from . import contract, langs, recorder

STALE = Path(__file__).with_name("stale.cypher").read_text()
BINDS = Path(__file__).with_name("binds.cypher").read_text()
BREAKING = ("signature", "removed", "file")
BRIEFED = ("broken", "changed")  # verdicts the agent is told about at the end of its turn
CALLERS = "MATCH (:ToolCall {id: $edit})-[:WROTE]->(v:SymbolVersion) WHERE v.name IN $names RETURN v.text AS text, v.key AS key"
# Functions in the same file that the caller versions $callers call: a test's helper that builds the
# stub it passes or fills the queue it passes.
# The caller versions edit $edit wrote, each with the version of the same symbol the edit replaced (null for a
# new one): for another language (PREMISE_LANGS), a call counts only when the edit added it.
ADDED = """
MATCH (e:ToolCall {id: $edit})-[:WROTE]->(v:SymbolVersion) WHERE v.name IN $names
OPTIONAL MATCH (e)-[:REPLACED]->(o:SymbolVersion) WHERE o.name = v.name
RETURN v.text AS text, v.key AS key, o.text AS was
"""
HELPERS = """
UNWIND $callers AS k MATCH (v:SymbolVersion {key: k})-[:CALLS]->(h:SymbolVersion)
WHERE h.path = v.path RETURN DISTINCT h.text AS text, h.name AS name
"""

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
# The other direction. A function this branch changed (it REPLACED the version
# at the fork, which the base still holds), and a caller the base gained since
# the fork (`c`: on the base now, not at the fork) that calls that version.
MINE = """
MATCH (:ToolCall {branch: $branch})-[:REPLACED]->(was:SymbolVersion)<-[:HAS]-(:Ref {name: $fork})
MATCH (was)<-[:HAS_VERSION]-(sym:Symbol)
WHERE was.kind = 'symbol' AND was.name <> '<module>'
RETURN DISTINCT was.leaf AS leaf, was.text AS text, was.sig AS sig, sym.key AS symbol
"""
BREAKS = """
MATCH (e:ToolCall {branch: $branch})-[:REPLACED]->(was:SymbolVersion)<-[:HAS]-(:Ref {name: $fork})
MATCH (:Ref {name: $now})-[:HAS]->(was)<-[:CALLS]-(c:SymbolVersion)<-[:HAS]-(:Ref {name: $now})
MATCH (was)<-[:HAS_VERSION]-(sym:Symbol)
OPTIONAL MATCH (f:Ref {name: $fork})-[:HAS]->(c)
WITH e, was, sym, c, f WHERE f IS NULL AND was.kind = 'symbol' AND was.name <> '<module>'
RETURN e.id AS edit, was.key AS callee, sym.key AS symbol, was.text AS was, was.sig AS sig,
       c.key AS caller, c.text AS text, c.path AS caller_file, c.name AS caller_name
"""
# What `check` remembers about it: the branch's edit BREAKS a caller version on the base.
BREAK = """
MATCH (e:ToolCall {id: $edit}), (c:SymbolVersion {key: $caller})
MERGE (e)-[g:BREAKS {callee: $callee}]->(c) ON CREATE SET g.ts = $ts
"""
BROKEN = """
MATCH (e:ToolCall {branch: $branch})-[g:BREAKS]->(c:SymbolVersion)
MATCH (was:SymbolVersion {key: g.callee})<-[:HAS_VERSION]-(sym:Symbol)
OPTIONAL MATCH (n:Ref {name: $now})-[:HAS]->(c)
OPTIONAL MATCH (rw:ToolCall {branch: $branch})-[:REPLACED]->(c)
RETURN e.id AS edit, e.ts AS ts, sym.key AS symbol, was.text AS was, was.sig AS sig, c.key AS ckey,
       c.path AS caller_file, c.name AS caller, c.text AS text, g.ts AS flagged, g.told AS told,
       n IS NOT NULL AS on_base, collect(DISTINCT rw.id) AS fixes
ORDER BY ts, symbol, caller_file, caller
"""
TOLD_BREAKS = """
MATCH (:ToolCall {branch: $branch})-[g:BREAKS]->(c:SymbolVersion)
WHERE c.key IN $callers AND g.told IS NULL SET g.told = $ts
"""
# The branch's own latest word on a symbol: the newest edit that touched it
# either wrote a version (the row is WROTE) or only removed one.
LATEST = """
MATCH (t:ToolCall {branch: $branch})-[r:WROTE|REPLACED]->(v:SymbolVersion)<-[:HAS_VERSION]-(:Symbol {key: $symbol})
RETURN type(r) AS how, v.text AS text, v.sig AS sig, t.ts AS ts ORDER BY ts DESC, how DESC LIMIT 1
"""
# With PREMISE_BIND=cypher, the same queries with the version keys grade() hands to binds.cypher.
LATEST_KEY = LATEST.replace("RETURN type(r) AS how,", "RETURN v.key AS key, type(r) AS how,")
BROKEN_KEY = BROKEN.replace("RETURN e.id AS edit,", "RETURN g.callee AS callee, e.id AS edit,")
SUPERSEDED = "MATCH (:ToolCall {branch: $branch})-[:REPLACED]->(v:SymbolVersion) RETURN v.key AS key"
EDITS = """
MATCH (t:ToolCall) WHERE t.branch IN $branches AND t.tool <> 'Read'
OPTIONAL MATCH (t)-[:WROTE]->(v:SymbolVersion)
RETURN t.id AS id, t.ts AS ts, t.branch AS branch, t.tool AS tool, t.path AS file,
       collect(DISTINCT v.name) AS wrote
ORDER BY ts
"""

# Before either side lands: the `rests_on` question, asked by the recorder right
# after an edit (`me`), for each function that edit changed. `was` is any
# version of that function this branch has replaced, so a body edit followed by
# a signature edit still compares with the version the other side saw. `e` is
# an edit on another branch that rests on `was`, and `c` the calling code it
# wrote; `c` is left out once a later edit on its own branch has replaced it,
# or once this branch was WARNED about it for that version. `now` is what `me`
# wrote in its place (null: removed).
OTHERS = """
MATCH (me:ToolCall)-[:REPLACED]->(:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
WHERE me.id IN $edits
MATCH (sym)-[:HAS_VERSION]->(was:SymbolVersion)
WHERE EXISTS { MATCH (:ToolCall {branch: me.branch})-[:REPLACED]->(was) }
MATCH (was)<-[d:RESTS_ON]-(e:ToolCall)
WHERE e.branch <> me.branch AND d.via <> 'edit'
MATCH (e)-[:WROTE]->(c:SymbolVersion)
WHERE c.name IN d.callers
  AND NOT EXISTS { MATCH (:ToolCall {branch: e.branch})-[:REPLACED]->(c) }
  AND NOT EXISTS { MATCH (:ToolCall {branch: me.branch})-[:WARNED {callee: was.key}]->(c) }
OPTIONAL MATCH (me)-[:WROTE]->(now:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (q:Prompt {id: e.prompt})
RETURN DISTINCT me.id AS edit, was.key AS callee, sym.key AS symbol, was.text AS was, was.sig AS sig,
       now.text AS now, now.sig AS now_sig, e.branch AS branch, c.key AS caller, c.path AS file,
       c.name AS name, c.text AS text, q.text AS prompt
ORDER BY symbol, branch, file, name
"""
OTHERS_KEY = OTHERS.replace("now.text AS now,", "now.text AS now, now.key AS now_key,")
# What the recorder remembers: this branch's edit was WARNED that it changes the
# version `callee` that caller version `c`, on another branch, calls.
WARN = """
UNWIND $rows AS r
MATCH (me:ToolCall {id: r.edit}), (c:SymbolVersion {key: r.caller})
MERGE (me)-[w:WARNED {callee: r.callee}]->(c) ON CREATE SET w.told = $ts
"""
# Callers this session's edits were WARNED about since `$since`, the end of its
# previous turn: the Stop hook leaves those out of its own message.
WARNED_THIS_TURN = """
MATCH (:Session {id: $sid})-[:MADE]->(:ToolCall)-[w:WARNED]->(c:SymbolVersion) WHERE w.told > $since
RETURN DISTINCT split(w.callee, '@')[0] AS symbol, c.key AS caller
"""

BRANCHES = "MATCH (t:ToolCall) RETURN t.branch AS branch, count(t) AS calls ORDER BY branch"

# `premise blame`: who wrote this exact version of a symbol, and on what premise.
# $versions holds one {symbol, hash} per symbol of a file as it is on disk,
# hashed the way the recorder hashes it. For each: every edit that WROTE that
# version, its session, the prompt it belongs to, the version of each function
# the written code calls that the edit RESTS_ON, and what `premise check`
# found: the edit FLAGGED for that callee; callers on the base that the
# branch's change to this symbol BREAKS (recorded on whichever of the branch's
# edits replaced the version at the fork); another branch's change that
# BREAKS this very version.
# Newest edit first, this branch's before other branches'.
# Limit: the OPTIONAL MATCHes multiply rows before collect(DISTINCT); fine
# for tens of callees and callers, aggregate each in its own WITH if not.
BLAME = """
UNWIND $versions AS x
MATCH (:Symbol {key: x.symbol})-[:HAS_VERSION]->(v:SymbolVersion {hash: x.hash})<-[:WROTE]-(e:ToolCall)<-[:MADE]-(s:Session)
OPTIONAL MATCH (s)-[:ASKED]->(q:Prompt {id: e.prompt})
OPTIONAL MATCH (e)-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(callee:Symbol) WHERE v.name IN d.callers
OPTIONAL MATCH (e)-[g:FLAGGED]->(:SymbolVersion)<-[:HAS_VERSION]-(callee)
OPTIONAL MATCH (:ToolCall {branch: e.branch})-[b:BREAKS]->(caller:SymbolVersion) WHERE b.callee STARTS WITH x.symbol + '@'
OPTIONAL MATCH (v)<-[k:BREAKS]-(by:ToolCall)
RETURN x.symbol AS symbol, e.id AS edit, e.tool AS tool, e.ts AS ts, e.branch AS branch, s.id AS session,
       q.text AS prompt, v.text AS text,
       collect(DISTINCT {symbol: callee.key, path: old.path, name: old.name, hash: old.hash, sig: old.sig,
                         kind: old.kind, text: old.text, via: d.via, flagged: g.severity}) AS rests_on,
       collect(DISTINCT caller.path + '#' + caller.name) AS breaks,
       collect(DISTINCT {branch: by.branch, symbol: split(k.callee, '@')[0]}) AS broken_by
ORDER BY symbol, branch = $branch DESC, ts DESC
"""
# Every recorded edit that wrote or removed a version of each symbol, newest first.
HISTORY = """
UNWIND $symbols AS key
MATCH (:Symbol {key: key})-[:HAS_VERSION]->(v:SymbolVersion)<-[r:WROTE|REPLACED]-(e:ToolCall)
OPTIONAL MATCH (q:Prompt {id: e.prompt})
RETURN key AS symbol, e.id AS edit, e.tool AS tool, e.ts AS ts, e.branch AS branch, q.text AS prompt,
       collect(CASE WHEN type(r) = 'WROTE' THEN v.hash END)[0] AS wrote,
       collect(CASE WHEN type(r) = 'REPLACED' THEN v.hash END)[0] AS replaced
ORDER BY symbol, ts DESC
"""


def git(root, *args):
    r = subprocess.run(["git", *args], cwd=root, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def cat_file(root):
    """(show, process): show(commit, path) is `git show commit:path` (bytes, or
    None if absent) answered by one long-lived `git cat-file --batch`."""
    p = subprocess.Popen(["git", "cat-file", "--batch"], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL)

    def show(commit, path):
        if "\n" in str(path):  # the batch reads one name per line
            return git(root, "show", f"{commit}:{path}")
        p.stdin.write(f"{commit}:{path}\n".encode())
        p.stdin.flush()
        head = p.stdout.readline().split()  # "<sha> <type> <size>", or "<name> missing"
        return p.stdout.read(int(head[-1]) + 1)[:-1] if head[-1].isdigit() else None
    return show, p


def snapshot(conn, name, commit, show, paths):
    """Record which symbol versions `commit` holds for `paths` under Ref `name`.
    One version per symbol: a name defined twice in one scope (@overload stubs, a property's setter) holds the
    last definition, as resolve_calls() reads it, so an unchanged file never compares one overload with another.
    Limit: a change to an earlier overload alone is not seen."""
    syms = {}
    for path in paths:
        syms.update((s["skey"], s) for s in recorder.parse(show(commit, path), Path(path).suffix, path)[0])
    conn.execute(SNAPSHOT_RESET, {"name": name, "commit": commit, "ts": time.time_ns()})
    conn.execute(SNAPSHOT, {"name": name, "syms": list(syms.values())})


def aliases(src, leaf):
    """Other names the file with content `src` (bytes or None) imports `leaf` under: `from m import leaf as x`."""
    return tuple(sorted(local for local, (_, name, _) in recorder.parse(src, ".py", "")[1]["from"].items()
                        if name == leaf and local != leaf))


def bound(conn, keys, old, new, texts, leaf, plain):
    """Whether a call in the callers no longer binds to the version `new`, answered in the graph by
    binds.cypher (PREMISE_BIND=cypher). `keys` is (caller version keys in the order of `texts`, key of the
    version `old` they were written against, key of `new`). What binds.cypher reads is written first where
    the recorder has not written it (a store recorded with the flag off, a caller on the base, a caller the
    branch rewrote since): parsed from the same sources, so nothing new is decided here."""
    callers, old_key, new_key = keys
    conn.execute(recorder.TAKES, {"versions": recorder.takes([(old_key, old), (new_key, new)])})
    rows = recorder.made([(k, t, old_key, old) for k, t in zip(callers, texts)], leaf, plain)
    if rows:
        conn.execute(recorder.MADE, {"calls": rows})
    return any(r["verdict"] == "broken" for r in conn.execute(BINDS, {
        "callers": list(callers), "old": old_key, "new": new_key, "names": list(leaf)}))


def grade(severity, symbol, old, new, texts, helpers=(), also=(), keys=None):
    """(verdict, [what changed]) for `symbol` going from source `old` to `new`
    under callers with source `texts`, which call the functions with source
    `helpers`; see contract.verdict. `also`: other names the callers' file
    imports the function under (aliases()). `keys`: (conn, caller version
    keys, old version key, new version key); with PREMISE_BIND=cypher the
    graph answers whether a call no longer binds (bound())."""
    suffix = Path(symbol.rsplit("#", 1)[0]).suffix
    other = suffix != ".py" and langs.on(suffix)  # experimental: another language, graded on argument count only
    leaf = (symbol.rsplit("#", 1)[-1].rsplit(".", 1)[-1], *also)
    if other:
        return langs.grade(suffix, severity, old, new, texts, leaf[0])
    if severity in ("removed", "file"):
        return "broken", []
    plain = "." not in symbol.rsplit("#", 1)[-1]
    bind = bound(keys[0], keys[1:], old, new, texts, leaf, plain) if keys and new is not None and recorder.bind() else None
    v, changes = contract.verdict(old or "", new, texts, leaf, helpers, plain=plain, bind=bind)
    if v == "unknown" and new:  # a span too long to store whole: the header still says how it is called
        stub = [contract.header(t) + "\n    pass\n" for t in (old or "", new)]  # (a class's stub has no __init__: still unknown)
        if contract.verdict(*stub, texts, leaf, plain=plain, bind=bind)[0] == "broken":
            v, changes = contract.verdict(*stub, texts, leaf, plain=plain, bind=bind)
    if v == "unknown":  # a class without its own __init__, a span cut too short to parse, a header that does not
        # parse: Premise cannot tell whether the calls fit, so it neither fails the check nor tells the agent
        v = "touched"
    return v, [c["text"] for c in changes]


def unread(old, new, texts=()):
    """Why grade() could not read whether calls fit going from source `old` to
    `new` (contract.verdict said `unknown`), in a few words; None if it could."""
    for t in (new, old):
        tree = contract._tree(t) if t else None
        if contract.of(t or ""):
            continue
        if not t:
            return "the version the calls were written against was not recorded"
        if tree is None:
            return "it is too long to store whole" if len(t) >= recorder.TEXT_CAP else "its source does not parse"
        if tree.body and isinstance(tree.body[0], ast.ClassDef):
            return "the class has no __init__ of its own"
        return "its source does not parse"
    if any(t and contract._tree(t) is None for t in texts):
        return f"the code that calls it does not parse under Python {sys.version_info[0]}.{sys.version_info[1]}"
    return None


def innermost(items, key=lambda name: (name,)):
    """`items` without any whose span holds another's: a class and its method
    are both spans that call a function, and the method is the caller to name.
    `key(item)` is (span name, *fields the other item must also share)."""
    keys = [key(x) for x in items]
    return [x for x, (n, *k) in zip(items, keys) if not any(m.startswith(n + ".") and j == k for m, *j in keys)]


def could_brief(was, sig, new):
    """False when no caller can be briefed about a change from source `was`
    (signature hash `sig`) to `new` (the branch's LATEST row, None if removed),
    whatever it does: grade() briefs only a removal, a call that stops fitting,
    or a contract change (contract.verdict)."""
    if new is None:
        return True
    old, now = contract.of(was or ""), contract.of(new["text"] or "")
    if not old or not now:  # a class or a cut span: grade() may still read a call that stops fitting from the header
        return new["sig"] != sig
    def bind(c):
        return (c["params"], c["kwonly"], sorted(c["defaults"]), c["vararg"], c["kwarg"])
    return bind(old) != bind(now) or bool(contract.diff(old, now) or contract.deps(old, now))


def merged_tree(root, ours, theirs, merge_base):
    """(tree, clean): the id of the tree git produces when it merges `theirs`
    into `ours` from `merge_base`, built with `git merge-tree --write-tree`,
    which writes objects only: the user's index and working tree are not
    touched. `tree` is None when that merge conflicts (`clean` False) or git
    cannot build it (`clean` None: a git too old to take a tree here).
    `ours` and `theirs` are each a commit, branch or tree id, or a Path: the
    worktree there as it is now, uncommitted edits included, snapshotted
    through the recorder's private index (recorder.worktree_tree)."""
    try:
        ours, theirs = (recorder.worktree_tree(x) if isinstance(x, Path) else x for x in (ours, theirs))
    except (RuntimeError, OSError):
        return None, None
    r = subprocess.run(["git", "merge-tree", "--write-tree", f"--merge-base={merge_base}", ours, theirs],
                       cwd=root, capture_output=True)
    clean = {0: True, 1: False}.get(r.returncode)
    return (r.stdout.split()[0].decode() if clean and r.stdout else None), clean


def renames(root, old, new):
    """{path at `old`: path at `new`} for each file git's own rename detection says moved between the two."""
    out = (git(root, "diff", "--name-status", "-z", "--find-renames", "--diff-filter=R", old, new) or b"").decode().split("\0")
    return {out[i + 1]: out[i + 2] for i in range(0, len(out) - 2, 3)}


def rebound(src, name):
    """What the module with source `src` binds `name` to other than with a def or class, at its top level or
    under an if/try there: the other name for `name = other`, True for an import or any other value, None if
    nothing binds it."""
    try:
        stack = list(ast.parse(src or b"").body)
    except (SyntaxError, ValueError, RecursionError):
        return None
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.Import, ast.ImportFrom)) and any((a.asname or a.name.split(".")[0]) == name for a in n.names):
            return True
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value and any(
                isinstance(t, ast.Name) and t.id == name for t in (n.targets if isinstance(n, ast.Assign) else [n.target])):
            return n.value.id if isinstance(n.value, ast.Name) else True
        stack += [c for c in ast.iter_child_nodes(n) if isinstance(c, (ast.stmt, ast.excepthandler))
                  and not isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    return None


PRESET = set(dir(builtins)) | {"__file__", "__path__", "__builtins__", "__annotations__", "__class__", "__qualname__",
                                "__module__", "__dict__"}  # bound without a statement in the file


def names_bound(nodes):
    """Names the ast `nodes` bind: assigned, deleted, imported, defined, parameters, `global`, `except ... as`."""
    out = set()
    for n in nodes:
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            out.add(n.id)
        elif isinstance(n, ast.alias):
            out.add(n.asname or n.name.split(".")[0])
        elif isinstance(n, ast.arg):
            out.add(n.arg)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            out.update(n.names)
        elif isinstance(getattr(n, "name", None), str):  # def, class, except-as, match capture, type parameter
            out.add(n.name)
        elif isinstance(getattr(n, "rest", None), str):  # match {**rest}
            out.add(n.rest)
    return out


def loads(tree, lines=None):
    """{name: [line, ...]} of the plain names `tree` reads, on `lines` (default: all), not counting annotations,
    which may never be evaluated."""
    skip = {id(x) for n in ast.walk(tree) for a in (getattr(n, "annotation", None), getattr(n, "returns", None))
            if isinstance(a, ast.AST) for x in ast.walk(a)}
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in skip and (lines is None or n.lineno in lines):
            out.setdefault(n.id, []).append(n.lineno)
    return out


def unbound(branch_src, merged, added, base_src=None):
    """{name: [qualname of the def or class that reads it, or '<module>']} for the names lines `added` (numbers in
    `branch_src`) read that the branch's version of the file binds at its top level (outside any def or class),
    and that the merged version (source `merged()`, None if absent; called only when needed) still reads and binds
    nowhere: a NameError when that line runs.
    `base_src`, if given, is checked first: a name the base's version binds somewhere is not looked for in the
    merge. A file with a star import, a module __getattr__, or a call to globals() or exec() is skipped: names
    can come from those. Annotations are not counted (under `from __future__ import annotations` or Python 3.14
    they are not evaluated on import)."""
    try:
        mine = ast.parse(branch_src)
        top, stack = [], list(mine.body)
        while stack:  # the module's own statements, not what is inside a def, class, lambda or comprehension
            n = stack.pop()
            top.append(n)
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.ListComp,
                                  ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                stack += ast.iter_child_nodes(n)
        want = (set(loads(mine, added)) & names_bound(top)) - PRESET
        if want and base_src is not None:
            want -= names_bound(ast.walk(ast.parse(base_src)))
        src = want and merged()
        if src is None or not want:
            return {}
        merged = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return {}
    if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "__getattr__" for n in merged.body) \
            or any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names)
                   or isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("globals", "exec")
                   for n in ast.walk(merged)):
        return {}
    read, spans = loads(merged), []

    def walk(body, prefix):
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                spans.append((min([n.lineno] + [d.lineno for d in n.decorator_list]), n.end_lineno, prefix + n.name))
                walk(n.body, prefix + n.name + ".")
    walk(merged.body, "")
    def where(line):
        return min(((e - s, q) for s, e, q in spans if s <= line <= e), default=(0, "<module>"))[1]
    return {x: sorted({where(line) for line in read[x]}) for x in sorted(want - names_bound(ast.walk(merged))) if x in read}


def regrade(show, old, symbol, caller_file, callers, helpers=(), written=None, edit=False):
    """(verdict, [what changed]) for the calls to `symbol` ("path#name") made by
    the spans named `callers` in `caller_file`, as a merged tree has them:
    show(path) reads a file of that tree (bytes, None if absent). `old` is the
    source the callers were written against, and `written` their source as
    first graded; `helpers` are names of functions in caller_file that they
    call. Graded with contract.verdict, as grade() does. None when it cannot
    tell: the merged file has none of the callers, or the function is not one
    parseable function (a class).
    A file the base renamed since the fork (`show.moved`, {old path: new
    path}, from renames()) is read at its new path, where git's merge put the
    branch's edits to it: a function there that a caller in the same file
    calls is not removed. A function there called from another file is: that
    file's import still names the old path. `edit`: the finding is the
    branch's own edit to the function (RESTS_ON via 'edit'), not a call.
    A function the merged file no longer defines, but whose name its module
    code still binds (`old_name = new_name`, an import), is not removed
    either: the calls are graded against `new_name` when it is a function of
    that file, else `touched`.
    A function or method gone from there is looked for again from the merged
    callers, as the recorder resolves calls (a renamed class, a function moved
    to another file with the import changed), and graded against what they
    reach when that is exactly one function."""
    path, _, name = symbol.partition("#")
    moved = getattr(show, "moved", {})
    def read(p):
        return show(moved.get(p, p))
    if name.startswith("<"):  # a whole file or module code: no call to grade; in a file the base renamed, not removed
        return ("touched", []) if path in moved and read(path) is not None else None
    leaf = (name.rsplit(".", 1)[-1], *aliases(read(caller_file), name.rsplit(".", 1)[-1]))

    def spans(p):
        """{name: source} with each span's whole lines: a method's first line keeps its indent, which the
        recorder's text drops, so a decorated method parses after dedent."""
        src = read(p)
        lines = (src or b"").replace(b"\r\n", b"\n").split(b"\n")
        return {e["name"]: e["text"] if e["name"] == "<module>" else
                b"\n".join(lines[e["start"] - 1:e["end"]]).decode(errors="replace")
                for e in recorder.parse(src, Path(p).suffix, p)[0] if e["kind"] == "symbol"}
    def imports_from(p):
        """Does the merged caller file import a name from the module at path `p` (absolute import)?"""
        mod = p.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        mods = {m for m, _, level in recorder.parse(read(caller_file), Path(caller_file).suffix, caller_file)[1]["from"].values()
                if not level}
        return any(m == mod or "." in m and mod.endswith("." + m) for m in mods)
    def inherited(p, spans_, name):
        """`name` as the merged file at `p` reaches it: a method `Class.m` it no longer defines is looked for on
        the bases of Class that the file defines, in order, as Python looks it up. One side may have moved the
        method to a new base class, and git put the other side's edits to it there."""
        if name in spans_ or "." not in name:
            return name
        bases = recorder.parse(read(p), Path(p).suffix, p)[1]["bases"]
        cls, m = name.rsplit(".", 1)
        todo, seen = [cls], set()
        while todo:
            c = todo.pop(0)
            if f"{c}.{m}" in spans_:
                return f"{c}.{m}"
            seen.add(c)
            todo += [b for b in bases.get(c, []) if b not in seen]
        return name
    here = spans(caller_file)
    callers = [inherited(caller_file, here, c) for c in callers or []]
    texts = [here[c] for c in callers if c in here]
    # A file the base renamed, called from another file, is read at its new path only when the merged caller
    # imports it from there (the base updated that import when it moved the file); else the import names the old path
    there = here if path == caller_file else spans(path) if path in moved and imports_from(moved[path]) \
        else {} if path in moved else spans(path)
    new = there.get(inherited(path if there is not here else caller_file, there, name))
    if new is None and "." not in name and there:
        to = rebound(read(path), name)
        new = there.get(to) if isinstance(to, str) else None
        if to and new is None:  # bound to something Premise cannot read
            return "touched", [], "the module binds the name to something Premise cannot read"
    if new is None and not edit and callers:  # gone from the merged file: the merged callers may reach a function or
        # method of that name elsewhere (one side renamed the class, or split the file and changed the import); resolved
        # again in the merge the way the recorder resolves calls, and graded against that one when there is exactly one
        root = Path("/merged")
        syms, imp = recorder.parse(read(caller_file), Path(caller_file).suffix, caller_file)
        got = recorder.resolve_calls([e for e in syms if e["name"] in callers], syms, imp, root / caller_file, root,
                                     read=lambda p: read(str(p.relative_to(root))),
                                     is_file=lambda p: read(str(p.relative_to(root))) is not None)[0]
        other = {(t["path"], t["name"]) for t in got if t["leaf"] == leaf[0] and t["skey"] != symbol}
        if len(other) == 1:
            new = spans(next(iter(other))[0]).get(next(iter(other))[1])
    if edit:  # the branch's own edit to it. Merged without a conflict, a function the base removed was moved with
        # its file, or the branch removed it too: nothing to report then. The edit calls nothing, unless the function
        # as merged calls itself (a recursive call one side added): that call is graded like any other
        if new is None:
            return None, []
        if contract._tree(new) is None or not contract.calls(new, leaf):
            return "touched", []
        texts = [new]
    if not texts:
        return None
    if new is None and not (contract.calls((read(caller_file) or b"").decode(errors="replace"), leaf) and any(contract.calls(t, leaf) for t in texts)):
        return None, []  # gone, and the merged callers (or the whole merged file, for module code cut at TEXT_CAP) no longer call it
    plain = "." not in name
    v, changes = contract.verdict(old or "", new, texts, leaf, [here[h] for h in helpers if h in here], written, plain)
    if v == "unknown" and new:  # as grade(): the headers still say how it is called
        v, changes = contract.verdict(*[contract.header(t) + "\n    pass\n" for t in (old or "", new)], texts, leaf,
                                      written=written, plain=plain)
    return None if v == "unknown" else (v, [c["text"] for c in changes])


def confirm(verdict, changes, merged, *args, **kw):
    """(verdict, changes, fits) for a finding graded `verdict` with `changes`
    (texts) against the version on the other side, graded again in the code
    git's merge produces. `merged()` returns show(path) for the merged tree,
    or None when the merge conflicts or could not be built; it is called only
    for a verdict the agent would be told about. `args` are regrade()'s after
    `show`. A merged verdict other than `broken` replaces the first one, so a
    call that git's merge makes fit is neither told nor fails the check;
    `fits` is True when the merged verdict is not one the agent is told
    about (or, when regrade() could not read the merged code, why), and the
    first `changes` are kept to say what the other side changed. Otherwise, and when the merged code cannot tell, the first
    grading stands."""
    show = merged() if verdict in BRIEFED else None
    m = show and regrade(show, *args, **kw)
    if not m or m[0] == "broken":
        return verdict, changes, False
    return (m[0], m[1], False) if m[0] in BRIEFED else (m[0], changes, m[2] if len(m) > 2 else True)


def breaks(conn, root, show, branch, now, fork, base_commit, fork_commit, ts, merged=lambda: None):
    """(open, resolved): functions `branch` changed that code the base gained
    since the fork still calls the old way.

    The base's callers were not written by this branch's sessions, so their
    calls are resolved here, in the base commit's tree, and stored as CALLS
    edges; BREAKS (the query) then finds them. A finding is a BREAKS edge from
    the branch's edit to the caller version, and is graded again on every
    check against what the branch holds now: it closes when the branch has
    rewritten the caller to fit (after merging the base), or the function
    takes the old calls again. Each grading is then checked in git's merge of
    the base into the branch (confirm(), `merged`): a caller that fits there
    gets no BREAKS edge, and an edge it already has closes.
    Limit: only when the base still holds the function as it was at the
    fork. If both sides changed it, nothing is reported here (git usually
    reports that one as a conflict).
    Limit: a candidate is any file the base changed that mentions one of
    those names at all, parsed at both commits and stored on every check. A
    common name (`__init__`) makes that most of what the base changed: ~190
    files and 30-40 s per check on two vllm PRs, nearly all parsing and
    storing. Narrow the names (the class for a method) or skip files whose
    blobs were already stored if that matters.
    """
    def out(*args):
        return [x for x in (git(root, *args) or b"").decode().split("\0") if x]

    def current(symbol):
        rows = list(conn.execute(LATEST_KEY if recorder.bind() else LATEST, {"branch": branch, "symbol": symbol}))
        return rows[0] if rows and rows[0]["how"] == "WROTE" else None

    # Callers are searched for only where one could be briefed: a body-only change never is.
    leafs = sorted({r["leaf"] for r in conn.execute(MINE, {"branch": branch, "fork": fork})
                    if could_brief(r["text"], r["sig"], current(r["symbol"]))})
    if leafs and fork_commit != base_commit:
        # Files the base added or changed since the fork that mention one of those names at all.
        files = set(out("diff", "--name-only", "-z", "--diff-filter=AM", fork_commit, base_commit, "--", "*.py")) \
            & {x.partition(":")[2] for x in out("grep", "-lzF", *[a for leaf in leafs for a in ("-e", leaf)],
                                                base_commit, "--", "*.py")}
        tree = {str(root / x) for x in out("ls-tree", "-r", "-z", "--name-only", base_commit)} if files else set()
        pairs, new, parsed, same = [], [], {}, []  # parsed: files read at the base commit, shared by every file's calls
        for f in sorted(files):
            here, imports = recorder.parse(show(base_commit, f), ".py", f)
            old = {e["vkey"] for e in recorder.parse(show(fork_commit, f), ".py", f)[0]}
            # BREAKS wants a caller on the base that was not at the fork: only the new versions can be one.
            new += [e for e in here if e["vkey"] not in old]
            targets, _, got = recorder.resolve_calls(
                [e for e in here if e["vkey"] not in old], here, imports, root / f, root,
                read=lambda p: show(base_commit, p.relative_to(root)),
                is_file=lambda p: str(p) in tree, cache=parsed)
            pairs += got
            same += [t for t in targets if t["path"] == f]  # helpers (HELPERS), stored even if at the fork too
        conn.execute(SNAPSHOT, {"name": now, "syms": new})
        conn.execute(recorder.UPSERT, {"syms": same})
        conn.execute(recorder.CALLS, {"pairs": pairs})

    def judge(symbol, was, sig, text, caller_file, caller, key, callee=None, mine=None):
        new = current(symbol)
        severity = "removed" if not new else "signature" if new["sig"] != sig else "body"
        helpers = [dict(h) for h in conn.execute(HELPERS, {"callers": [key]})]  # of the caller version on the base
        leaf = symbol.rsplit("#", 1)[-1].rsplit(".", 1)[-1]
        also = aliases(show(base_commit, caller_file), leaf)
        keys = (conn, [mine["key"] if mine else key], callee, new["key"]) if recorder.bind() and new and callee else None
        v, changes = grade(severity, symbol, was, new and new["text"], [text], [h["text"] for h in helpers], also, keys)
        if not new and not contract.calls(text, (leaf, *also)):
            v = None  # removed, and this caller no longer calls it
        v, changes, _ = confirm(v, changes, merged, was, symbol, caller_file, [caller], [h["name"] for h in helpers], [text])
        return severity, new and new["text"], v, changes

    for r in list(conn.execute(BREAKS, {"branch": branch, "now": now, "fork": fork})):
        if judge(r["symbol"], r["was"], r["sig"], r["text"], r["caller_file"], r["caller_name"], r["caller"],
                 r["callee"])[2] in BRIEFED:
            conn.execute(BREAK, {"edit": r["edit"], "caller": r["caller"], "callee": r["callee"], "ts": ts})
    found, seen = ([], []), set()
    for f in [dict(r) for r in conn.execute(BROKEN_KEY if recorder.bind() else BROKEN, {"branch": branch, "now": now})]:
        text, on_base = f.pop("text"), f.pop("on_base")
        mine = None
        if f["fixes"]:  # the branch rewrote the caller: judge what it holds now
            mine = current(f"{f['caller_file']}#{f['caller']}")
            text = mine["text"] if mine else ""
        callee = f.pop("callee", None)
        f["severity"], f["new"], f["verdict"], f["changes"] = judge(f["symbol"], f["was"], f.pop("sig"), text,
                                                                    f["caller_file"], f["caller"], f["ckey"], callee, mine)
        if (f["symbol"], f["ckey"]) in seen:  # two edits replaced the same version
            continue
        seen.add((f["symbol"], f["ckey"]))
        if f["verdict"] not in BRIEFED:
            found[1].append(f)
        elif f["fixes"] or on_base:  # else the base has moved on from that caller
            found[0].append(f)
    return [innermost(fs, lambda f: (f["caller"], f["symbol"], f["caller_file"])) for fs in found]


def warn(conn, root, edits, base):
    """Callers on other branches that the change `edits` just made could break,
    before either side lands: OTHERS rows graded broken or changed, each
    recorded as a WARNED edge so it is returned once. Runs in the recorder on
    `conn`, its open writer; the caller commits.

    Left out: a branch that no longer exists, and a caller version `base`
    already holds (it has landed; `premise check` reports that from the base).
    Limit: only what was recorded. A caller rewritten or reverted by hand,
    or by a Bash command the hook missed, still counts; an edit on a detached
    HEAD (its branch is a commit id) never does; there is no age limit.
    Grading comes first: git runs only for a row that would warn (one
    `for-each-ref`, and one `git cat-file --batch` that reads each caller
    file).
    Such a row is then graded again, with confirm(), in the tree git produces
    by merging this worktree (as it is now, uncommitted edits included) with
    the caller's branch, from the commit the two branches share: the code
    that holds both changes once the two branches meet, whichever of them is
    merged into the base first. The caller's side is that branch's worktree
    as it is now when it is checked out in a local worktree, else its latest
    commit. A caller that fits there is not told. The first grading stands
    when the merge conflicts or cannot be built, or when that side does not
    hold the caller version the graph has (an edit not committed yet, on a
    branch not checked out here).
    The rows returned are the callers told: a class and its method are both
    recorded as calling, and only the method is named, but both get a
    WARNED edge so the class is not told on its own later.
    """
    rows = []
    for r in map(dict, conn.execute(OTHERS_KEY if recorder.bind() else OTHERS, {"edits": edits})):
        severity = "removed" if r["now"] is None else "signature" if r["now_sig"] != r["sig"] else "body"
        r["helpers"] = [dict(h) for h in conn.execute(HELPERS, {"callers": [r["caller"]]})]
        keys = (conn, [r["caller"]], r["callee"], r.pop("now_key")) if "now_key" in r else None
        r["verdict"], r["changes"] = grade(severity, r["symbol"], r["was"], r["now"], [r["text"]],
                                           [h["text"] for h in r["helpers"]], (), keys)
        if r["verdict"] in BRIEFED:
            rows.append(r)
    if not rows:
        return []
    live = set((git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/") or b"").decode().split())
    show, cat = cat_file(root)
    parsed, trees, where = {}, {}, {}

    def holds(rev, file):
        """Version keys of the symbols `rev` holds in `file`."""
        if (rev, file) not in parsed:
            parsed[rev, file] = {s["vkey"] for s in recorder.parse(show(rev, file), Path(file).suffix, file)[0]}
        return parsed[rev, file]

    def merged(r):
        """show(path) for git's merge of this worktree with r's branch, or None (see above)."""
        b = r["branch"]
        if b not in trees:
            if not where:  # {branch: worktree path} for every branch checked out locally
                for block in (git(root, "worktree", "list", "--porcelain") or b"").decode().split("\n\n"):
                    f = dict(line.partition(" ")[::2] for line in block.splitlines())
                    if f.get("branch", "").startswith("refs/heads/"):
                        where[f["branch"].removeprefix("refs/heads/")] = Path(f["worktree"])
            try:
                theirs = recorder.worktree_tree(where[b]) if b in where else b
            except (RuntimeError, OSError):  # a worktree that is gone: its branch's latest commit
                theirs = b
            fork = (git(root, "merge-base", "HEAD", b) or b"").decode().strip()
            trees[b] = theirs, fork and merged_tree(root, root, theirs, fork)[0]
        theirs, tree = trees[b]
        if not tree or r["caller"] not in holds(theirs, r["file"]):
            return None
        return lambda p: show(tree, p)

    out = []
    with cat:  # closes its pipes and waits for it to exit
        for r in rows:
            if r["branch"] in live and r["caller"] not in holds(base, r["file"]):
                r["verdict"], r["changes"], fits = confirm(r["verdict"], r["changes"], lambda: merged(r), r["was"],
                                                           r["symbol"], r["file"], [r["name"]],
                                                           [h["name"] for h in r["helpers"]], [r["text"]])
                if not fits:
                    out.append(r)
    conn.execute(WARN, {"rows": [{k: r[k] for k in ("edit", "caller", "callee")} for r in out], "ts": time.time_ns()})
    return innermost(out, lambda r: (r["name"], r["symbol"], r["branch"], r["file"]))


def check(cwd, branch=None, base="main", tell=False, tests=None):
    """Edits on `branch` (default: the one checked out in `cwd`) that rest on code `base` has changed.

    Every stale edit found is recorded as a FLAGGED edge, so the result also
    carries history: `findings` are still open, `resolved` were fixed by a later
    edit that rests on the new version. With `tell`, open breaking findings not
    yet reported to the agent are returned in `untold` and marked as told.
    `breaks`, `breaks_resolved` and `untold_breaks` are the same for the other
    direction; see breaks().
    An open finding graded `broken` or `changed` is graded again in the code git
    produces by merging the base into the branch (confirm()). When its calls fit
    there it keeps the merged verdict, which is not told, and `fits_after_merge`
    is True. When that merge conflicts, the first grading stands.
    With `tests` (a pytest command), the tests the graph says reach both sides'
    changes are run in that merged code; see tests.py. `tests` in the result is
    then {command, ran, failed, untold, cut}, or {skipped: why}.
    """
    root, main_root, current = recorder.git_context(Path(cwd).resolve())
    branch = branch or current
    out = {"branch": branch, "base": base, "findings": [], "resolved": [], "indirect": [], "built_on": [], "untold": [], "edits": [],
           "breaks": [], "breaks_resolved": [], "untold_breaks": [], "overlaps": [], "untold_overlaps": [],
           "error": None, "breaking": 0, "recorded": 0, "tests": None}
    base_commit = (git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}") or b"").decode().strip()
    fork_commit = (git(root, "merge-base", base, branch) or b"").decode().strip()
    if not base_commit or not fork_commit:
        out["error"] = f"cannot compare: no common history between '{base}' and '{branch}'"
        return out
    now, fork = f"now:{base}:{branch}", f"fork:{base}:{branch}"  # one snapshot pair per (base, branch)
    ts = time.time_ns()
    show, cat = cat_file(root)
    built = []  # [(tree, clean), renames] once merged() has run

    def merged():
        """show(path) for git's merge of the base into the branch, or None; built on first use only.
        Its `moved` holds the files the base renamed since the fork (see regrade())."""
        if not built:
            built.append(merged_tree(root, root if branch == current else branch, base_commit, fork_commit))
            built.append(renames(root, fork_commit, base_commit))
        tree = built[0][0]
        if not tree:
            return None

        def at(p):
            return show(tree, p)
        at.moved = built[1]
        return at
    conn, _ = recorder.connect(recorder.store_path(main_root))
    try:
        conn.autocommit = False
        paths = [r["path"] for r in conn.execute(
            "MATCH (:ToolCall {branch: $branch})-[:RESTS_ON|BREAKS]->(v:SymbolVersion) RETURN DISTINCT v.path AS path",
            {"branch": branch})]
        snapshot(conn, now, base_commit, show, paths)
        snapshot(conn, fork, fork_commit, show, paths)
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
            # Limit: Premise cannot judge whether the rewrite is right, only that it happened.
            if f["ts"] > informed.get(f["target"], f["ts"]):
                continue
            f["changed_by"] = [c for c in f["changed_by"] if c.get("edit")]
            removed = f["severity"] == "removed"
            f["fixes"] = sorted({x for x in (f.pop("later") if removed else f["fixes"] + f["rewrote"]) if x})
            f.pop("rewrote", None)
            f["now"] = None if removed else f["now"]
            cur = f.pop("cur")
            texts = [dict(r) for r in conn.execute(CALLERS, {"edit": f["edit"], "names": f["callers"] or []})]
            if f["via"] == "edit":  # the edit's own new version of the function is a caller when it calls itself
                own = f["symbol"].rsplit("#", 1)[-1]
                texts += [dict(r) for r in conn.execute(CALLERS, {"edit": f["edit"], "names": [own]})
                          if contract.calls(r["text"], own.rsplit(".", 1)[-1])]
            if langs.on(Path(f["symbol"].rsplit("#", 1)[0]).suffix):  # only the callers whose call this edit added
                leaf, suffix = f["symbol"].rsplit("#", 1)[-1].rsplit(".", 1)[-1], Path(f["file"]).suffix
                texts = [{"text": r["text"], "key": r["key"]} for r in conn.execute(ADDED, {"edit": f["edit"], "names": f["callers"] or []})
                         if langs.added(r["text"], r["was"], suffix, leaf)]
            helpers = [dict(r) for r in conn.execute(HELPERS, {"callers": [r["key"] for r in texts]})]
            # The caller's file as the branch holds it, for the names it imports the function under.
            src = (root / f["file"]).read_bytes() if branch == current and (root / f["file"]).is_file() else show(branch, f["file"])
            f["verdict"], f["changes"] = grade(f["severity"], f["symbol"], f["rested_on"], f["now"],
                                               [r["text"] for r in texts], [h["text"] for h in helpers],
                                               aliases(src, f["symbol"].rsplit("#", 1)[-1].rsplit(".", 1)[-1]),
                                               (conn, [r["key"] for r in texts], f"{f['symbol']}@{f['rested_on_hash']}",
                                                f["target"]))
            if removed and f["verdict"] == "broken" and langs.on(Path(f["symbol"].rsplit("#", 1)[0]).suffix) \
                    and langs.elsewhere(root, base_commit, *f["symbol"].rsplit("#", 1)):
                f["verdict"] = "touched"  # the base has a function of that name in another file: it may only have moved
            # Still open while the base holds what it was flagged against (or still lacks the symbol).
            live = f["fixes"] or (cur is None if removed else cur == f["target"])
            # Graded `touched` because Premise could not read whether the calls fit: why, else False.
            f["unread"] = f["verdict"] == "touched" and (
                "outside Python it reads only the number of arguments, and does not follow a function that moved"
                if langs.on(Path(f["symbol"].rsplit("#", 1)[0]).suffix)
                else unread(f["rested_on"], f["now"], [r["text"] for r in texts])) or False
            f["fits_after_merge"] = False
            if live and not f["fixes"]:  # open: grade the calls again as git's merge has them
                f["verdict"], f["changes"], f["fits_after_merge"] = confirm(
                    f["verdict"], f["changes"], merged, f["rested_on"], f["symbol"], f["file"], f["callers"],
                    [h["name"] for h in helpers], [r["text"] for r in texts], edit=f["via"] == "edit")
                if isinstance(f["fits_after_merge"], str):
                    f["unread"], f["fits_after_merge"] = f["fits_after_merge"], False
            if f["verdict"] is None:  # only formatting or comments changed
                continue
            if live:
                seen[f["edit"], f["symbol"]] = f
        for f in seen.values():
            out["resolved" if f["fixes"] else "findings"].append(f)
        # Built on an open finding, through versions the branch has not rewritten since. Not one
        # whose calls fit in git's merge: code built on it is not broken with it.
        open_edits = {f["edit"]: f for f in out["findings"]}
        fits = {(f["edit"], f["symbol"]) for f in out["findings"] if f["fits_after_merge"]}
        gone = {r["key"] for r in conn.execute(SUPERSEDED, {"branch": branch})}
        flagged = {f["edit"]: f for f in seen.values()}
        indirect, history = {}, {}
        for r in conn.execute(DOWNSTREAM, {"branch": branch}):
            d = dict(r)
            direct = d["edit"] in flagged and d["wrote"].partition("#")[2] in (flagged[d["edit"]]["callers"] or [])
            if d["root"] not in flagged or direct:
                continue
            key, live = (d["edit"], d["wrote"]), not gone & {d.pop("vkey"), *d["chain"]}
            live = live and (d["root"], d["symbol"]) not in fits
            for into in (history, *([indirect] if live and d["root"] in open_edits else [])):
                if key not in into or len(d["chain"]) < len(into[key]["chain"]):
                    into[key] = d
        out["indirect"] = list(indirect.values())
        out["built_on"] = list(history.values())  # ever built on a flagged edit, fixed or not
        # A name the branch's new lines read, which the base stopped defining or importing in that file: no call, so
        # no RESTS_ON edge; read from the files themselves (unbound()). Not in `tell`: nothing in the graph would
        # remember that the agent was told, so the Stop hook would repeat it every turn.
        last = {r["file"]: r for r in conn.execute(EDITS, {"branches": [branch]}) if (r["file"] or "").endswith(".py")}
        for path, e in ([] if tell else sorted(last.items())):
            base_src = show(base_commit, path)
            if base_src == show(fork_commit, path):  # the base did not change the file: the merge keeps the branch's names
                continue
            mine = (root / path).read_bytes() if branch == current and (root / path).is_file() else show(branch, path)
            diff = git(root, "diff", "-U0", "--no-color", fork_commit, *([] if branch == current else [branch]), "--", path)
            added = {n for m in re.finditer(rb"^@@ -\S+ \+(\d+)(?:,(\d+))?", diff or b"", re.M)
                     for n in range(int(m[1]), int(m[1]) + int(m[2] or 1))}
            at = (lambda: (m := merged()) and m(m.moved.get(path, path))) if mine and added else None
            for name, where in (unbound(mine, at, added, base_src) if at else {}).items():
                out["findings"].append({
                    "edit": e["id"], "tool": e["tool"], "file": path, "ts": e["ts"], "via": "name", "callers": where,
                    "symbol": f"{path}#{name}", "severity": "removed", "flagged": ts, "told": None, "rested_on": None,
                    "now": None, "rested_on_hash": None, "now_hash": None, "target": None, "prompt": None, "fixes": [],
                    "changed_by": [], "verdict": "broken", "changes": [], "unread": False, "fits_after_merge": False,
                    "unbound": f"`{name}` is no longer defined or imported in {path} on {base}"})
        out["breaking"] = sum(f["verdict"] == "broken" for f in out["findings"])
        out["breaks"], out["breaks_resolved"] = breaks(conn, root, show, branch, now, fork, base_commit, fork_commit, ts,
                                                       merged)
        # Functions another branch also changed since both started from the same version. An edit
        # resting on the version it replaced, which the base has changed (a `touched` finding), is
        # the same fact once that branch is merged: it is marked so the report says it once.
        from . import overlap  # not at the top: the recorder imports this module on every edit
        out["overlaps"] = overlap.find(conn, root, branch)
        for f in out["findings"]:
            f["overlap"] = f["via"] == "edit" and f["verdict"] not in BRIEFED and any(
                o["symbol"] == f["symbol"] or o["symbol"].startswith(f["symbol"] + ".") for o in out["overlaps"])
        if tell:
            out["untold_overlaps"] = [o for o in out["overlaps"] if not o["told"] and o["verdict"] != "unknown"]
            overlap.record(conn, out["untold_overlaps"], ts)
            out["untold"] = [f for f in out["findings"] if f["verdict"] in BRIEFED and not f["told"]]
            conn.execute(TOLD, {"branch": branch, "ids": [f["edit"] for f in out["untold"]], "ts": ts})
            out["untold_breaks"] = [f for f in out["breaks"] if not f["told"]]
            conn.execute(TOLD_BREAKS, {"branch": branch, "callers": [f["ckey"] for f in out["untold_breaks"]], "ts": ts})
        if tests:  # picked here, run once the store is released: a test run must not hold the writer's lock
            from . import tests as by_test
            tree, sides = merged() and built[0][0], {"base": base_commit}
            if tree:
                sides["branch"] = recorder.worktree_tree(root) if branch == current else branch
                picked = by_test.select(conn, root, show, f"merged:{base}:{branch}", fork_commit, sides, tree)
        branches = sorted({branch} | {c["branch"] for f in seen.values() for c in f["changed_by"]})
        out["edits"] = [dict(r) for r in conn.execute(EDITS, {"branches": branches})]
        out["recorded"] = sum(e["branch"] == branch for e in out["edits"])  # 0: this branch was never seen editing
        conn.commit()
    finally:
        conn.close()
        with cat:  # closes its pipes and waits for it to exit
            pass
    landed = (git(root, "log", "-1", "--format=%ct", base_commit) or b"0").decode().strip()
    if built:  # the merge the findings were graded in, which has the branch's uncommitted edits
        clean = built[0][1]
    else:
        clean = {0: True, 1: False}.get(subprocess.run(["git", "merge-tree", "--write-tree", base, branch], cwd=root,
                                                       capture_output=True).returncode)
    out.update(base_commit=base_commit, fork_commit=fork_commit, base_ts=int(landed) * 10**9,
               merges_cleanly=clean)  # None: git too old to say
    if tests and not tree:
        out["tests"] = {"skipped": "git cannot merge the two without a conflict, so there is no merged code to test"}
    elif tests:
        try:
            out["tests"] = {**by_test.run(root, tests, picked[0], sides, tree, recorder.store_path(main_root), branch, tell),
                            "cut": picked[1]}
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            out["tests"] = {"skipped": str(e)}
    return out


def blame(path, line=None, base="main", history=False):
    """Which recorded edit wrote the code in `path` as it is on disk now: the
    symbol containing `line`, or every symbol in the file. Read-only.

    Each symbol is hashed the way the recorder hashes it and matched to a
    recorded version by that hash only. For a match: the newest edit that
    wrote it (this branch first), its session and prompt, and each callee it
    rested on with what `base` holds now, judged by stale.cypher's rule and
    graded like a finding. No match: `edit` is None and `latest` is the
    newest recorded version of the symbol, if any.
    Limit: method calls the recorder matched by name only (RESTS_ON via
    'name') carry no caller, so they are not listed under what it rests on.
    Limit: FLAGGED and BREAKS edges stay after a fix, and only `premise
    check` (which writes) can tell open from fixed; blame reports that the
    edge exists and points there.
    """
    path = Path(path).resolve()
    root, _, branch = recorder.git_context(path.parent)
    out = {"file": str(path), "line": line, "branch": branch, "base": base, "entries": [], "error": None}
    if not path.is_file() or not (root / ".git").exists():
        out["error"] = f"{path}: " + ("not in a git repository" if path.is_file() else "no such file")
        return out
    rel = out["file"] = str(path.relative_to(root))
    syms = sorted(recorder.parse(path.read_bytes(), path.suffix, rel)[0], key=lambda s: (s["start"], -s["end"]))
    if line is not None:
        if not 1 <= line <= syms[0]["end"]:
            out["error"] = f"{rel} has no line {line}"
            return out
        inside = [s for s in syms if s["start"] <= line <= s["end"] and not s["name"].startswith("<")]
        syms = [min(inside, key=lambda s: s["end"] - s["start"])] if inside else syms[:1]  # <module> or <file>
    keys = [s["skey"] for s in syms]
    wrote, past = {}, {}
    for r in read(root, BLAME, {"versions": [{"symbol": s["skey"], "hash": s["hash"]} for s in syms], "branch": branch}):
        wrote.setdefault(r["symbol"], []).append(r)
    for r in read(root, HISTORY, {"symbols": keys}):
        past.setdefault(r["symbol"], []).append(r)

    def commit(ref):
        return (git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") or b"").decode().strip()
    now, fork = commit(base), (git(root, "merge-base", base, "HEAD") or b"").decode().strip()
    parsed = {}

    def at(rev, callee):
        if (rev, callee["path"]) not in parsed:
            src = git(root, "show", f"{rev}:{callee['path']}")
            parsed[rev, callee["path"]] = {e["skey"]: e for e in recorder.parse(src, Path(callee["path"]).suffix, callee["path"])[0]}
        return parsed[rev, callee["path"]].get(callee["symbol"])

    def judge(callee, text):
        """What `base` holds now for a version the edit rested on: 'same', 'unchanged'
        since the fork, the severity stale.cypher would give it, or, for a symbol
        the base did not have at the fork, 'absent' or 'added' (never stale)."""
        if not (now and fork):
            return {"base": None}
        cur, was = at(now, callee), at(fork, callee)
        if cur and cur["hash"] == callee["hash"]:
            return {"base": "same"}
        if not was:
            return {"base": "added" if cur else "absent"}
        if not cur or cur["hash"] != was["hash"]:  # stale.cypher's WHERE, given cur differs from what the edit rested on
            severity = "removed" if not cur else "file" if callee["kind"] == "file" else \
                "signature" if cur["sig"] != callee["sig"] else "body"
            verdict, changes = grade(severity, callee["symbol"], callee["text"], cur and cur["text"], [text])
            return {"base": severity, "verdict": verdict, "changes": changes}
        return {"base": "unchanged"}

    for s in syms:
        rows, hist = wrote.get(s["skey"], []), past.get(s["skey"], [])
        e = {"symbol": s["skey"], "name": s["name"], "lines": [s["start"], s["end"]], "hash": s["hash"],
             "edit": None, "also": [], "rests_on": [], "breaks": [], "broken_by": [], "latest": None}
        if rows:
            r = rows[0]
            e["edit"] = {"id": r["edit"], "tool": r["tool"], "ts": r["ts"], "branch": r["branch"],
                         "session": r["session"], "prompt": r["prompt"]}
            e["also"] = [x["edit"] for x in rows[1:]]  # the same content written again, e.g. after a revert
            callees = {}
            for c in r["rests_on"]:  # one per callee; a flagged row wins over an unflagged one
                if c["symbol"] and not callees.get(c["symbol"], {}).get("flagged"):
                    callees[c["symbol"]] = c
            for c in callees.values():
                c.update(judge(c, r["text"]))
                for k in ("text", "sig", "kind"):
                    c.pop(k)
            e["rests_on"], e["breaks"] = list(callees.values()), [b for b in r["breaks"] if b]
            e["broken_by"] = [b for b in r["broken_by"] if b["branch"]]
        else:
            e["latest"] = next(({"id": h["edit"], "tool": h["tool"], "ts": h["ts"], "branch": h["branch"],
                                 "hash": h["wrote"]} for h in hist if h["wrote"]), None)
        if history:
            e["history"] = hist
        out["entries"].append(e)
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
