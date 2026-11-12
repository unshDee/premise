#!/usr/bin/env python3
"""Premise recorder: Claude Code hook payload on stdin -> Relate directory store.

Handles PostToolUse for Read, Edit and Write. Everything written is derived
deterministically from the payload and the file on disk; the state before an
edit comes from tool_response.originalFile, so no PreToolUse hook is needed.
Never exits 2, so it can never block a tool call.
"""
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

import relate

T0 = time.perf_counter()
RETRY_DEADLINE_S = 10.0

SCHEMA = [
    "CREATE CONSTRAINT FOR (n:Session) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT FOR (n:ToolCall) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT FOR (n:Symbol) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT FOR (n:SymbolVersion) REQUIRE n.key IS UNIQUE",
]

# The relationship type is substituted from fixed strings in main(), never from input.
LINK = """
MERGE (s:Session {id: $sid}) SET s.cwd = $cwd
MERGE (t:ToolCall {id: $tid})
  ON CREATE SET t.tool = $tool, t.ts = $ts, t.path = $path, t.branch = $branch
MERGE (s)-[:MADE]->(t)
WITH t UNWIND $syms AS y
MERGE (sym:Symbol {key: y.skey}) ON CREATE SET sym.path = y.path, sym.name = y.name
MERGE (v:SymbolVersion {key: y.vkey})
  ON CREATE SET v.path = y.path, v.name = y.name, v.leaf = y.leaf, v.hash = y.hash,
                v.start = y.start, v.end = y.end, v.kind = y.kind, v.calls = y.calls
MERGE (sym)-[:HAS_VERSION]->(v)
MERGE (t)-[:%s]->(v)
"""
# ponytail: callee resolved by bare name against symbols this session read.
# Two functions with the same leaf name both match; resolve imports if that bites.
RESTS_ON = """
MATCH (s:Session)-[:MADE]->(t:ToolCall {id: $tid})-[:WROTE]->(w:SymbolVersion)
MATCH (s)-[:MADE]->(r:ToolCall)-[:READ]->(v:SymbolVersion)
WHERE r.ts < t.ts AND v.leaf IN w.calls
MERGE (t)-[:RESTS_ON]->(v)
"""


def git_context(cwd):
    """(worktree root, main repo root, branch) by reading .git directly; no subprocess."""
    for d in [cwd, *cwd.parents]:
        dotgit = d / ".git"
        if dotgit.is_dir():
            gitdir, main = dotgit, d
        elif dotgit.is_file():  # linked worktree: "gitdir: <main>/.git/worktrees/<name>"
            gitdir = (d / dotgit.read_text().split(":", 1)[1].strip()).resolve()
            main = (gitdir / (gitdir / "commondir").read_text().strip()).resolve().parent
        else:
            continue
        head = (gitdir / "HEAD").read_text().strip()
        return d, main, head.removeprefix("ref: refs/heads/")
    return cwd, cwd, ""


def sha(b):
    return hashlib.sha256(b).hexdigest()[:16]


def symbols(src, suffix, rel):
    """Function/class spans of `src` (bytes) with content hashes, plus a <module>
    pseudo-symbol. Falls back to one whole-file entry (kind='file') for anything
    not Python. `src` is None when the file does not exist."""
    if src is None:
        return []
    # Claude Code hands originalFile over with LF endings even for CRLF files.
    src = src.replace(b"\r\n", b"\n")

    def entry(name, start, end, digest, kind, calls=()):
        return {"skey": f"{rel}#{name}", "vkey": f"{rel}#{name}@{digest}", "path": rel,
                "name": name, "leaf": name.rsplit(".", 1)[-1], "hash": digest,
                "start": start, "end": end, "kind": kind, "calls": sorted(calls)}

    if suffix != ".py":
        return [entry("<file>", 1, src.count(b"\n") + 1, sha(src), "file")]

    import tree_sitter
    import tree_sitter_python
    tree = tree_sitter.Parser(tree_sitter.Language(tree_sitter_python.language())).parse(src)
    if tree.root_node.has_error:
        return [entry("<file>", 1, src.count(b"\n") + 1, sha(src), "file")]

    def calls(node, out):
        stack = [node]  # iterative: long expressions nest thousands deep
        while stack:
            n = stack.pop()
            if n.type == "call":
                fn = n.child_by_field_name("function")
                if fn.type == "attribute":
                    fn = fn.child_by_field_name("attribute")
                if fn.type == "identifier":
                    out.add(fn.text.decode())
            stack.extend(n.children)
        return out

    out, loose, loose_calls = [], [], set()

    def walk(node, prefix):
        for c in node.children:
            d = c.child_by_field_name("definition") if c.type == "decorated_definition" else c
            if d.type in ("function_definition", "class_definition"):
                name = prefix + d.child_by_field_name("name").text.decode()
                out.append(entry(name, c.start_point[0] + 1, c.end_point[0] + 1,
                                 sha(c.text), "symbol", calls(c, set())))
                walk(d.child_by_field_name("body"), name + ".")
            elif not prefix:  # module-level statement outside any def
                loose.append(c.text)
                calls(c, loose_calls)

    walk(tree.root_node, "")
    out.append(entry("<module>", 1, src.count(b"\n") + 1, sha(b"\n".join(loose)),
                     "symbol", loose_calls))
    return out


def init_store(store):
    """Create the store and its constraints exactly once, under an OS file lock.
    Two processes creating the same directory store at once is not safe in Relate
    1.0.1: the loser fails with "ambiguous legacy storage role ... migration required"."""
    import fcntl
    ready = store.with_name(store.name + ".ready")
    if ready.exists() and store.exists():
        return
    store.parent.mkdir(parents=True, exist_ok=True)
    with open(store.with_name(store.name + ".init.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (ready.exists() and store.exists()):
            conn = relate.connect(str(store))
            for stmt in SCHEMA:
                conn.execute(stmt)
            conn.close()
            ready.touch()


def connect(store):
    """Open the single-writer store, retrying on lock with jittered backoff."""
    init_store(store)
    retries, delay, deadline = 0, 0.005, time.monotonic() + RETRY_DEADLINE_S
    while True:
        try:
            return relate.connect(str(store)), retries
        except relate.OperationalError as e:
            if "storage locked" not in str(e) or time.monotonic() > deadline:
                raise
            retries += 1
            time.sleep(delay * random.uniform(0.5, 1.5))
            delay = min(delay * 2, 0.2)


def main():
    raw = sys.stdin.read()
    p = json.loads(raw)
    if os.environ.get("PREMISE_CAPTURE"):  # debugging aid: keep raw payloads
        with open(os.environ["PREMISE_CAPTURE"], "a") as f:
            f.write(raw.strip() + "\n")
    event, tool = p.get("hook_event_name"), p.get("tool_name")
    if event != "PostToolUse" or tool not in ("Read", "Edit", "Write"):
        return
    cwd = Path(p["cwd"])
    root, main_root, branch = git_context(cwd)
    store = Path(os.environ.get("PREMISE_STORE") or main_root / ".premise" / "store")
    retries = 0

    def log():
        with open(store.parent / "hook.log", "a") as f:
            f.write(json.dumps({"event": event, "tool": tool, "retries": retries,
                                "ms": round((time.perf_counter() - T0) * 1000, 2)}) + "\n")

    try:
        path = Path(p["tool_input"]["file_path"])
        rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
        response = p.get("tool_response") or {}
        syms = symbols(path.read_bytes() if path.exists() else None, path.suffix, rel)
        if tool == "Read":
            # Prefer the lines the tool reports it returned; fall back to the request.
            got = response.get("file") or {}
            if got.get("numLines"):
                lo, hi = got["startLine"], got["startLine"] + got["numLines"] - 1
            else:
                lo = p["tool_input"].get("offset") or 1
                hi = lo + p["tool_input"]["limit"] - 1 if p["tool_input"].get("limit") else 10**9
            syms = [s for s in syms if s["start"] <= hi and s["end"] >= lo]
        else:
            # originalFile is the content before the edit, or null for a new file.
            # A missing key (KeyError) means the payload shape changed: fail loudly.
            before = response["originalFile"]
            pre = symbols(None if before is None else before.encode(), path.suffix, rel)
            pre_keys, post_keys = {s["vkey"] for s in pre}, {s["vkey"] for s in syms}
            gone = [s for s in pre if s["vkey"] not in post_keys]
            syms = [s for s in syms if s["vkey"] not in pre_keys]

        args = {"sid": p["session_id"], "branch": branch, "cwd": str(cwd),
                "tid": p["tool_use_id"], "tool": tool, "ts": time.time_ns(), "path": rel,
                "syms": syms}
        conn, retries = connect(store)
        conn.autocommit = False
        if tool == "Read":
            conn.execute(LINK % "READ", args)
        else:
            conn.execute(LINK % "WROTE", args)
            for rel_type in ("REPLACED", "RESTS_ON"):  # an edit rests on what it replaces
                conn.execute(LINK % rel_type, {**args, "syms": gone})
            conn.execute(RESTS_ON, {"tid": args["tid"]})
        conn.commit()  # durable here: the WAL is fsync'd on commit
        if os.environ.get("PREMISE_FAST_EXIT"):
            # ponytail: skips close(), whose checkpoint costs ~45 ms. The WAL then grows
            # until something checkpoints; do that from the Stop hook if this is adopted.
            log()
            sys.stdout.flush()
            os._exit(0)
        conn.close()
    except Exception:
        # Never lose an event: whatever failed, keep the payload for replay.
        store.parent.mkdir(parents=True, exist_ok=True)
        with open(store.parent / "dropped.jsonl", "a") as f:
            f.write(raw.strip() + "\n")
        log()
        raise
    log()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # non-blocking: exit 1, never 2
        print(f"premise hook: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
