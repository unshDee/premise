"""Premise recorder: Claude Code hook payload on stdin -> Relate directory store.

Run as `python -m premise.recorder`. Handles PostToolUse for Read, Edit and
Write, PreToolUse and PostToolUse for Bash (the files a shell command changed,
found by snapshotting the worktree around it), UserPromptSubmit (records the
prompt) and Stop (checkpoints the store, then tells the agent what `premise
check` found). Right after an edit it also tells the agent about callers on
other branches the change could break (warn()).
Everything written is derived deterministically from the payload, files on
disk and git. Never exits 2, so it can never block a tool call or a prompt.
"""
import atexit
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import relate

T0 = time.perf_counter()
RETRY_DEADLINE_S = 10.0
TEXT_CAP = 8000
# A function's text is kept up to this, so two branches' changes to it can be
# merged from the graph (overlap.py). Classes and module code keep TEXT_CAP.
# ponytail: a longer function is cut, and its merge preview says `unknown`.
FUNCTION_CAP = 64000

SCHEMA = [f"CREATE CONSTRAINT FOR (n:{label}) REQUIRE n.{key} IS UNIQUE" for label, key in (
    ("Session", "id"), ("Prompt", "id"), ("ToolCall", "id"), ("Symbol", "key"),
    ("SymbolVersion", "key"), ("Ref", "name"))]

# Shared by the recorder and `premise check`: upsert symbol versions from $syms.
UPSERT = """
UNWIND $syms AS y
MERGE (sym:Symbol {key: y.skey}) ON CREATE SET sym.path = y.path, sym.name = y.name
MERGE (v:SymbolVersion {key: y.vkey})
  ON CREATE SET v.path = y.path, v.name = y.name, v.leaf = y.leaf, v.hash = y.hash,
                v.sig = y.sig, v.start = y.start, v.end = y.end, v.kind = y.kind,
                v.calls = y.calls, v.text = y.text
MERGE (sym)-[:HAS_VERSION]->(v)
"""
# The relationship type is substituted from fixed strings in main(), never from input.
LINK = """
MERGE (s:Session {id: $sid})
MERGE (t:ToolCall {id: $tid})
  ON CREATE SET t.tool = $tool, t.ts = $ts, t.path = $path, t.branch = $branch, t.prompt = $prompt
MERGE (s)-[:MADE]->(t)
WITH t
""" + UPSERT + """
MERGE (t)-[r:%s]->(v) SET r.via = y.via, r.callers = y.callers
"""
# Fallback for method calls on objects whose type is unknown: match by name
# against methods this session read earlier.
# ponytail: name match only, no type inference; two classes with the same
# method name both match.
RESTS_ON_METHODS = """
MATCH (s:Session)-[:MADE]->(t:ToolCall {id: $tid})
MATCH (s)-[:MADE]->(r:ToolCall)-[:READ]->(v:SymbolVersion)
WHERE r.ts < t.ts AND v.leaf IN $leafs AND v.name CONTAINS '.'
MERGE (t)-[x:RESTS_ON]->(v) ON CREATE SET x.via = 'name'
"""
# Which version calls which: lets a check follow "built on code that is itself stale".
CALLS = """
UNWIND $pairs AS y
MATCH (a:SymbolVersion {key: y.caller}), (b:SymbolVersion {key: y.callee})
MERGE (a)-[:CALLS]->(b)
"""
# With PREMISE_BIND=cypher (bind()): how each version takes its parameters, and each call a version makes,
# bound to the version of the function it was written against; binds.cypher grades the calls from these.
# A version is written once (`takes` marks it); a call once (its key: caller, callee, place in the caller).
TAKES = """
UNWIND $versions AS y
MATCH (sym:Symbol {key: y.skey})-[:HAS_VERSION]->(v:SymbolVersion {key: y.vkey})
WHERE v.takes IS NULL
SET v.takes = y.takes, v.first = y.first, v.vararg = y.vararg, v.varkw = y.varkw
WITH sym, v, y UNWIND y.params AS q
MERGE (sym)-[:PARAM]->(p:Param {name: q.name}) ON CREATE SET p.key = y.skey + '/' + q.name
CREATE (v)-[:TAKES {pos: q.pos, required: q.required, kind: q.kind}]->(p)
"""
MADE = """
UNWIND $calls AS y
MATCH (w:SymbolVersion {key: y.caller}), (old:SymbolVersion {key: y.callee})<-[:HAS_VERSION]-(sym:Symbol)
WHERE NOT EXISTS { MATCH (w)-[:MAKES]->(:Call {key: y.key}) }
CREATE (w)-[:MAKES]->(c:Call {key: y.key, name: y.name, npos: y.npos, star: y.star, kwstar: y.kwstar,
                              fills_first: y.fills_first, text: y.text, line: y.line})-[:TO]->(old)
WITH sym, c, y UNWIND y.passes AS a
MERGE (sym)-[:PARAM]->(p:Param {name: a.name}) ON CREATE SET p.key = sym.key + '/' + a.name
CREATE (c)-[:PASSES {pos: a.pos, kw: a.kw}]->(p)
"""
PROMPT = """
MERGE (s:Session {id: $sid})
MERGE (q:Prompt {id: $pid}) ON CREATE SET q.text = $text, q.ts = $ts
MERGE (s)-[:ASKED]->(q)
"""
# When the session's turn ended, returning when its previous one did: a turn is
# everything between two Stops.
STOPPED = "MERGE (s:Session {id: $sid}) WITH s, s.stopped AS prev SET s.stopped = $ts RETURN prev"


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


def store_path(main_root):
    return Path(os.environ.get("PREMISE_STORE") or main_root / ".premise" / "store")


def sha(b):
    return hashlib.sha256(b).hexdigest()[:16]


def parse(src, suffix, rel):
    """(symbols, imports) for file content `src` (bytes, or None if absent).

    symbols: one entry per function/class span with a content hash and a
    signature hash, plus a <module> pseudo-symbol for top-level statements.
    Anything that is not parseable Python becomes one whole-file entry
    (kind='file'). imports: {"from": {local: (module, name, level)},
    "mod": {alias: module}, "binds": {symbol: {variable: class name}},
    "classes": {names of classes}, "bases": {class: [base names as written]}}.
    """
    imports = {"from": {}, "mod": {}, "binds": {}, "classes": set(), "bases": {}}
    if src is None:
        return [], imports
    # Claude Code hands originalFile over with LF endings even for CRLF files.
    src = src.replace(b"\r\n", b"\n")
    lines = src.count(b"\n") + 1

    def entry(name, start, end, digest, sig, kind, calls=(), text=b"", cap=TEXT_CAP):
        return {"skey": f"{rel}#{name}", "vkey": f"{rel}#{name}@{digest}", "path": rel,
                "name": name, "leaf": name.rsplit(".", 1)[-1], "hash": digest, "sig": sig,
                "start": start, "end": end, "kind": kind, "calls": sorted(calls),
                "text": text.decode(errors="replace")[:cap]}

    whole_file = [entry("<file>", 1, lines, sha(src), sha(src), "file")]
    if suffix != ".py":
        if not os.environ.get("PREMISE_LANGS"):
            return whole_file, imports
        from . import langs  # experimental: functions of other languages, from tree-sitter tags queries
        found = langs.functions(src, suffix) if langs.on(suffix) else None
        if found is None:
            return whole_file, imports
        return [entry(name, n.start_point[0] + 1, n.end_point[0] + 1, sha(n.text), sha(header), "symbol", calls, n.text, FUNCTION_CAP)
                if n is not None else entry(name, 1, lines, sha(header), "", "symbol", calls, header)
                for name, n, header, calls in found], imports

    import tree_sitter
    import tree_sitter_python
    tree = tree_sitter.Parser(tree_sitter.Language(tree_sitter_python.language())).parse(src)
    if tree.root_node.has_error:
        return whole_file, imports

    def text(node):
        return node.text.decode()

    def call_ref(fn):
        """`total` -> "total", `pkg.mod.f` -> "pkg.mod.f", `expr().f` -> ".f"."""
        parts = []
        while fn.type == "attribute":
            parts.append(text(fn.child_by_field_name("attribute")))
            fn = fn.child_by_field_name("object")
        if fn.type == "identifier":
            return ".".join(reversed([*parts, text(fn)]))
        return "." + parts[0] if parts else None

    def bind(binds, target, cls):
        """`x = Cls(...)`, `self.x = Cls(...)`, `x: Cls`: x holds a Cls.
        ponytail: plain names only (no Optional[Cls], no `Cls | None`, no
        strings), and a name bound to two classes in one span is dropped."""
        name = call_ref(target) if target is not None and target.type in ("identifier", "attribute") else None
        if cls is not None and cls.type == "type":
            cls = cls.named_children[0] if cls.named_children else None
        ref = call_ref(cls) if cls is not None and cls.type in ("identifier", "attribute") else None
        if name and ref and not ref.startswith(".") and (name.count(".") == 0 or name.startswith("self.") and name.count(".") == 1):
            binds[name] = ref if binds.get(name, ref) == ref else ""

    def scan(node, calls, binds):
        stack = [node]  # iterative: long expressions nest thousands deep
        while stack:
            n = stack.pop()
            if n.type == "assignment":
                right, kind = n.child_by_field_name("right"), n.child_by_field_name("type")
                if kind is not None and (kind.text.split(b".")[-1] == b"Final" or kind.text[:1] in (b'"', b"'")):
                    kind = None  # `x: Final = Cls(...)`, `x: "Cls" = Cls(...)`: the call names the class
                bind(binds, n.child_by_field_name("left"), kind
                     or (right.child_by_field_name("function") if right is not None and right.type == "call" else None))
            elif n.type in ("typed_parameter", "typed_default_parameter"):
                bind(binds, n.child_by_field_name("name") or n.named_children[0], n.child_by_field_name("type"))
            if n.type == "call":
                ref = call_ref(n.child_by_field_name("function"))
                if ref:
                    calls.add(ref)
            elif n.type == "import_statement":
                for c in n.named_children:
                    if c.type == "aliased_import":
                        imports["mod"][text(c.child_by_field_name("alias"))] = text(c.child_by_field_name("name"))
                    else:  # `import a.b` binds `a`
                        imports["mod"][text(c).split(".")[0]] = text(c).split(".")[0]
            elif n.type == "import_from_statement":
                mod = n.child_by_field_name("module_name")
                level = len(text(mod)) - len(text(mod).lstrip("."))
                for c in n.children_by_field_name("name"):
                    name = c.child_by_field_name("name") if c.type == "aliased_import" else c
                    local = c.child_by_field_name("alias") if c.type == "aliased_import" else c
                    imports["from"][text(local)] = (text(mod).lstrip("."), text(name), level)
            stack.extend(n.children)
        return calls

    out, loose, loose_calls = [], [], set()

    def walk(node, prefix):
        for c in node.children:
            d = c.child_by_field_name("definition") if c.type == "decorated_definition" else c
            if d.type in ("function_definition", "class_definition"):
                name = prefix + text(d.child_by_field_name("name"))
                body = d.child_by_field_name("body")
                # Signature = decorators + header, whitespace-insensitive.
                header = b" ".join(src[c.start_byte:body.start_byte].split())
                kept = c.text
                if d.type == "class_definition" and len(kept) > TEXT_CAP:
                    # A class too long to keep whole keeps its header and its own __init__: that is what a
                    # call to the class binds to (contract.of). ponytail: the rest of the body is not kept,
                    # so a change elsewhere in such a class reads as no change to the class itself; its
                    # methods are symbols of their own.
                    init = next((m for m in body.children for f in [m.child_by_field_name("definition") or m]
                                 if f.type == "function_definition" and text(f.child_by_field_name("name")) == "__init__"), None)
                    if init is not None:
                        kept = src[c.start_byte:body.start_byte].rstrip() + b"\n" + src[src.rfind(b"\n", 0, init.start_byte) + 1:init.end_byte]
                e = entry(name, c.start_point[0] + 1, c.end_point[0] + 1, sha(c.text),
                          sha(header), "symbol", scan(c, set(), imports["binds"].setdefault(name, {})), kept,
                          FUNCTION_CAP if d.type == "function_definition" else TEXT_CAP)
                out.append(e)
                walk(body, name + ".")
                if d.type == "class_definition":  # calling a class calls __init__
                    imports["classes"].add(name)
                    sup = d.child_by_field_name("superclasses")
                    imports["bases"][name] = [r for b in (sup.named_children if sup else [])
                                              if b.type in ("identifier", "attribute") and (r := call_ref(b))]
                    init = next((x for x in out if x["name"] == name + ".__init__"), None)
                    if init:
                        e["sig"] = sha((e["sig"] + init["sig"]).encode())
            elif not prefix:  # module-level statement outside any def
                loose.append(c.text)
                scan(c, loose_calls, imports["binds"].setdefault("<module>", {}))

    walk(tree.root_node, "")
    out.append(entry("<module>", 1, lines, sha(b"\n".join(loose)), "", "symbol",
                     loose_calls, b"\n".join(loose)))
    return out, imports


def module_file(module, level, importer, root, is_file=Path.is_file):
    """File a module name refers to, or None (third-party, stdlib, namespace package).
    ponytail: looks in every directory from the importer up to the repo root
    (nearest first) and in src/; no sys.path, no installed packages."""
    parts = module.split(".") if module else []
    if level:
        bases = [importer.parent if level == 1 else importer.parent.parents[level - 2]]
    else:
        bases = [d for d in importer.parents if d == root or root in d.parents] + [root / "src"]
    for b in bases:
        cands = [b.joinpath(*parts, "__init__.py")]
        if parts:
            cands.insert(0, b.joinpath(*parts).with_suffix(".py"))
        for cand in cands:
            if is_file(cand):
                return cand
    return None


def resolve_calls(written, here, imports, path, root, read=Path.read_bytes, is_file=Path.is_file, cache=None):
    """What the freshly written symbols call.

    Returns (targets, method_leafs, pairs): targets are symbol entries (current
    version on disk) reached through same-file names, imports, and methods on
    names bound to a class (`metrics = Metrics()` then `metrics.count()`);
    method_leafs are names of method calls on objects of unknown type; pairs
    are {caller, callee} version keys, one per resolved call.
    ponytail: no scope analysis, so a local variable that shadows an import
    still resolves to the import. Inherited methods are found through the
    bases a class statement names, when those resolve like any other name.
    `read` and `is_file` let `premise check` resolve against a commit's tree
    instead of the files on disk; `cache` ({file: parsed}) lets it share the
    parsed files across calls that all read the same tree.
    """
    if path.suffix != ".py":
        return resolve_names(written, here, path, root, read is Path.read_bytes) if os.environ.get("PREMISE_LANGS") else ([], [], [])
    cache = {} if cache is None else cache
    cache[path] = ({e["name"]: e for e in here}, imports)

    def file_of(f):
        if f not in cache:
            rel = str(f.relative_to(root)) if f.is_relative_to(root) else str(f)
            syms, imp = parse(read(f), f.suffix, rel)
            cache[f] = ({e["name"]: e for e in syms}, imp)
        return cache[f]

    def find(ref, f, scopes=("<module>",), hops=4):
        """Entry that dotted name `ref` refers to inside file `f`, or None."""
        local, imports = file_of(f)
        if ref in local or not hops:
            return local.get(ref)
        parts = ref.split(".")
        head, rest = parts[0], parts[1:]
        found = None
        if head in imports["from"]:
            module, name, level = imports["from"][head]
            cands = [(module, ".".join([name, *rest]))]
            if rest:  # `from pkg import mod` then `mod.f()`
                cands.append((f"{module}.{name}".strip("."), ".".join(rest)))
            for module, qual in cands:
                g = module_file(module, level, f, root, is_file)
                found = found or (g and find(qual, g, hops=hops - 1))
        elif head in imports["mod"]:
            full = imports["mod"][head].split(".") + rest
            for k in range(len(full) - 1, 0, -1):
                g = module_file(".".join(full[:k]), 0, f, root, is_file)
                found = found or (g and find(".".join(full[k:]), g, hops=hops - 1))
        else:  # a method on a name this span, its class or the module bound to a class
            key, method = (".".join(parts[:2]), parts[2:]) if head == "self" else (head, rest)
            cls = next((c for s in scopes if (c := imports["binds"].get(s, {}).get(key))), None)
            c = find(cls, f, hops=hops - 1) if cls and len(method) == 1 else None
            found = c and method_of(c, method[0], hops)
        return found or None

    def method_of(c, m, hops=4):
        """Method `m` of class entry `c`, or of the first of its bases (in the
        order the class statement names them) that has one.
        ponytail: depth first, not Python's C3 order; differs only when two
        bases share an ancestor that also defines `m`."""
        g = root / c["path"]
        syms, imp = file_of(g)
        if c["name"] not in imp["classes"]:
            return None
        found = syms.get(f"{c['name']}.{m}")
        for b in imp["bases"].get(c["name"], []) if not found and hops else ():
            base = find(b, g, hops=hops - 1)
            found = found or (base and method_of(base, m, hops - 1))
        return found

    local = cache[path][0]
    targets, leafs, pairs = {}, set(), []
    for w in written:
        cls = w["name"].rsplit(".", 1)[0] if "." in w["name"] else None
        for ref in w["calls"]:
            parts = ref.split(".")
            head, rest = parts[0], parts[1:]
            if ref.startswith("."):
                found = None
            elif head in ("self", "cls") and cls and len(rest) == 1:
                found = local.get(f"{cls}.{rest[0]}") or (cls in local and method_of(local[cls], rest[0]))
                rest = []  # an own method that does not exist is not a name match
            else:
                found = find(ref, path, (w["name"], cls, "<module>"))
            if not found and rest and head not in imports["from"] and head not in imports["mod"]:
                leafs.add(parts[-1])
            if found and found["vkey"] != w["vkey"]:
                t = targets.setdefault(found["vkey"], {**found, "via": "import" if found["path"] != w["path"] else "same-file", "callers": []})
                t["callers"].append(w["name"])
                pairs.append({"caller": w["vkey"], "callee": found["vkey"]})
    return list(targets.values()), sorted(leafs), pairs


def resolve_names(written, here, path, root, on_disk=True, most=20):
    """resolve_calls for a language other than Python (experimental, PREMISE_LANGS): by name only.

    A called name means the caller's own class's method of that name, else the only function
    of that name in the same file, else the only function of that name in the repository's
    other files of the same language (found with `git grep`, working tree, when `on_disk`).
    ponytail: no imports, no types, no scopes. A name with two definitions, or one that
    occurs in more than `most` files, resolves to nothing."""
    from . import langs
    funcs = [e for e in here if e["kind"] == "symbol" and e["name"] != "<module>"]
    wanted = {c for w in written for c in w["calls"]}
    far = {}
    wanted -= {e["leaf"] for e in funcs}  # a name this file defines never resolves to another file
    if on_disk and wanted and path.suffix in langs.FAMILY:
        # one alternation, not one -e per name: git tries every -e pattern on every line
        r = subprocess.run(["git", "grep", "-I", "-o", "-w", "-E", "--untracked", "-e", "(" + "|".join(re.escape(c) for c in sorted(wanted)) + ")",
                            "--", *[f"*{s}" for s in langs.FAMILY[path.suffix]]], cwd=root, capture_output=True, text=True, errors="replace")
        files = {}
        for line in r.stdout.splitlines():
            f, _, name = line.rpartition(":")
            if name in wanted and root / f != path:
                files.setdefault(name, set()).add(f)
        parsed = {}
        for name, fs in files.items():
            if len(fs) > most:
                continue
            for f in sorted(fs):
                if f not in parsed:
                    g = root / f
                    parsed[f] = [e for e in parse(g.read_bytes() if g.is_file() else None, g.suffix, f)[0]
                                 if e["kind"] == "symbol" and e["name"] != "<module>"]
                far.setdefault(name, []).extend(e for e in parsed[f] if e["leaf"] == name)
    targets, pairs = {}, []
    for w in written:
        cls = w["name"].rsplit(".", 1)[0] if "." in w["name"] else None
        for c in w["calls"]:
            own = [e for e in funcs if e["name"] == f"{cls}.{c}"] if cls else []
            near = own or [e for e in funcs if e["leaf"] == c]
            found = near if near else far.get(c, [])
            if len(found) == 1 and found[0]["vkey"] != w["vkey"]:
                t = targets.setdefault(found[0]["vkey"], {**found[0], "via": "import" if found[0]["path"] != w["path"] else "same-file", "callers": []})
                t["callers"].append(w["name"])
                pairs.append({"caller": w["vkey"], "callee": found[0]["vkey"]})
    return list(targets.values()), [], pairs


def init_store(store):
    """Create the store and its constraints exactly once, under an OS file lock.
    Two processes creating the same directory store at once is not safe in Relate
    1.0.1 (not rechecked on 1.4.0): the loser fails with "ambiguous legacy storage role ... migration required"."""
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
    """Open the single-writer store, retrying on lock with jittered backoff.
    Returns (connection, number of lock conflicts hit)."""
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


def statements(p, root, branch):
    """Cypher statements (text, params) for one hook payload."""
    event, tool = p.get("hook_event_name"), p.get("tool_name")
    if event == "UserPromptSubmit":
        ts = time.time_ns()
        return [(PROMPT, {"sid": p["session_id"], "ts": ts,
                          "pid": p.get("prompt_id") or f"{p['session_id']}:{ts}",
                          "text": (p.get("prompt") or "")[:2000]})]
    path = Path(p["tool_input"]["file_path"])
    if not path.is_relative_to(root):
        return []  # outside the repository: nothing a branch could conflict on
    rel = str(path.relative_to(root))
    response = p.get("tool_response") or {}
    syms, imports = parse(path.read_bytes() if path.exists() else None, path.suffix, rel)
    args = {"sid": p["session_id"], "branch": branch, "tid": p["tool_use_id"],
            "tool": tool, "ts": time.time_ns(), "path": rel, "prompt": p.get("prompt_id")}
    if tool == "Read":
        # Prefer the lines the tool reports it returned; fall back to the request.
        got = response.get("file") or {}
        if got.get("numLines"):
            lo, hi = got["startLine"], got["startLine"] + got["numLines"] - 1
        else:
            lo = p["tool_input"].get("offset") or 1
            hi = lo + p["tool_input"]["limit"] - 1 if p["tool_input"].get("limit") else 10**9
        seen = [s for s in syms if s["start"] <= hi and s["end"] >= lo]
        return [(LINK % "READ", {**args, "syms": seen})]

    # originalFile is the content before the edit, or null for a new file.
    # A missing key (KeyError) means the payload shape changed: fail loudly.
    before = response["originalFile"]
    pre = parse(None if before is None else before.encode(), path.suffix, rel)[0]
    pre_keys, post_keys = {s["vkey"] for s in pre}, {s["vkey"] for s in syms}
    gone = [{**s, "via": "edit"} for s in pre if s["vkey"] not in post_keys]
    written = [s for s in syms if s["vkey"] not in pre_keys]
    targets, leafs, pairs = resolve_calls(written, syms, imports, path, root)
    graded = []
    if bind():  # how each version takes its parameters, and each resolved call, for binds.cypher
        texts = {e["vkey"]: e for e in written + gone + targets}
        calls = {}
        for y in pairs:
            w, t = texts[y["caller"]], texts[y["callee"]]
            names = (t["leaf"], *sorted(k for k, (_, n, _) in imports["from"].items() if n == t["leaf"] and k != t["leaf"]))
            calls.setdefault((names, "." not in t["name"]), []).append((w["vkey"], w["text"], t["vkey"], t["text"]))
        rows = [r for (names, plain), cs in calls.items() for r in made(cs, names, plain)]
        graded = [(TAKES, {"versions": takes((e["vkey"], e["text"]) for e in written + gone + targets)}),
                  *([(MADE, {"calls": rows})] if rows else [])]
    return [(LINK % "WROTE", {**args, "syms": written}),
            (LINK % "REPLACED", {**args, "syms": gone}),
            (LINK % "RESTS_ON", {**args, "syms": gone + targets}),  # an edit rests on what it replaces
            (RESTS_ON_METHODS, {"tid": args["tid"], "leafs": leafs}),
            *([(CALLS, {"pairs": pairs})] if pairs else []), *graded]


def bind():
    """Whether the graph decides if a recorded call still binds (PREMISE_BIND=cypher); off by default."""
    return os.environ.get("PREMISE_BIND") == "cypher"


def takes(versions):
    """TAKES rows for (version key, source) pairs, functions and classes only; see contract.takes()."""
    from . import contract
    out = {}
    for k, text in versions:
        if "#<" not in k and k not in out:
            t = contract.takes(text)
            out[k] = {"vkey": k, "skey": k.rsplit("@", 1)[0], "takes": "unread" if t is None else "read",
                      "first": None, "vararg": None, "varkw": None, "params": [], **(t or {})}
    return list(out.values())


def made(calls, leaf, plain):
    """MADE rows for (caller version key, caller source, callee version key, callee source) tuples, the calls
    to a function named `leaf` (a tuple of names); see contract.made()."""
    from . import contract
    rows = {}
    for caller, text, callee, old in calls:
        for c in contract.made(text, leaf, old, plain):
            key = f"{caller}>{callee}@{c['line']}:{c['col']}"
            rows[key] = {**c, "key": key, "caller": caller, "callee": callee}
    return list(rows.values())


def tell(root, branch, p, decision="block", since=0):
    """At the end of a turn, hand the agent any breaking stale edit, any
    function it changed that new code on the base still calls the old way, and
    any function it changed that another branch has changed since (git would
    combine the two or report a conflict), that it has not been told about.

    A Stop hook that prints {"decision": "block", "reason": ...} keeps a Claude
    Code agent working with `reason` as feedback; agy spells it "continue".
    Each finding is reported once. A caller warn() already told this session
    about since `since` (the end of its previous turn) is not repeated.
    Returns True if it printed.
    """
    base = os.environ.get("PREMISE_BASE", "main")
    if branch == base or p.get("stop_hook_active") or os.environ.get("PREMISE_TELL") == "0":
        return False
    try:
        from . import check, report
        # PREMISE_TESTS: a pytest command; tests that reach both sides' changes are run in git's merged code.
        result = check.check(root, branch, base, tell=True, tests=os.environ.get("PREMISE_TESTS"))
        failed = (result["tests"] or {}).get("untold", [])
        # A caller this turn already heard about from warn(), right after the edit, is not said twice.
        said = {(r["symbol"], r["caller"]) for r in check.read(root, check.WARNED_THIS_TURN, {
            "sid": p.get("session_id"), "since": since})} if result["untold_breaks"] else set()
        breaks = [f for f in result["untold_breaks"] if (f["symbol"], f["ckey"]) not in said]
        both = result["untold_overlaps"]  # another branch changed a function this one changed, since this one's edit
        reason = report.agent_message(result, result["untold"], breaks, both, failed) \
            if result["untold"] or breaks or both or failed else ""
        if os.environ.get("PREMISE_TEAM"):  # the graph every machine pushes to; see team.py
            try:
                from . import team
                known = {f["symbol"] for f in [*result["untold"], *breaks, *both]}
                reason = "\n\n".join(x for x in (reason, team.untold(
                    store_path(git_context(Path(root))[1]), os.environ["PREMISE_TEAM"], branch, known)) if x)
            except Exception as e:  # an unreachable shared graph must not cost the local message
                print(f"premise team: {type(e).__name__}: {e}", file=sys.stderr)
        if reason:
            print(json.dumps({"decision": decision, "reason": reason}))
            return True
    except Exception as e:  # the warning is best effort; the turn was already recorded
        print(f"premise tell: {type(e).__name__}: {e}", file=sys.stderr)
    return False


def warn(conn, root, edits, branch, replaced):
    """Right after an edit, tell the agent about callers on other branches that
    rest on what it just replaced and that the change could break (check.warn),
    and about functions in `replaced` (symbol keys) that another branch has also
    changed since both started from the same version (overlap.find).

    The edit has already happened and is recorded and committed. A PostToolUse
    hook's hookSpecificOutput.additionalContext reaches the model next to the
    tool result without blocking anything; Codex documents the same shape. Best
    effort: any failure is logged and the hook stays silent.
    Returns what to log: the number of callers and functions told, or the error.
    """
    try:
        from . import check
        rows = check.warn(conn, root, edits, os.environ.get("PREMISE_BASE", "main"))
        both = []
        if replaced:
            from . import overlap
            both = [r for r in overlap.find(conn, root, branch, replaced, untold=True) if r["verdict"] != "unknown"]
        if not rows and not both:
            return 0
        if both:
            overlap.record(conn, both)
        conn.commit()
        said = overlap.message(both) if both else ""
        if rows:
            from . import report  # rich costs ~17 ms to import: only when there is something to say
            said = "\n\n".join(filter(None, [report.warn_message(rows), said]))
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": said}}))
        return len(rows) + len(both)
    except Exception as e:
        print(f"premise warn: {type(e).__name__}: {e}", file=sys.stderr)
        return f"{type(e).__name__}: {e}"


def head(path):
    """The committed content of `path`, or None if HEAD does not have it."""
    r = subprocess.run(["git", "show", f"HEAD:./{path.name}"], cwd=path.parent, capture_output=True)
    return r.stdout.decode() if r.returncode == 0 else None


def from_codex(p):
    """Split a Codex `apply_patch` call into one Edit/Write payload per file.

    Codex (0.169) sends Claude-shaped hook payloads but edits only through
    apply_patch, with the patch text and no pre-edit content. The content
    before is rebuilt by undoing each hunk in the file as it is now.
    ponytail: a hunk whose new text is not unique in the file falls back to
    HEAD, like from_agy. Reads go through shell commands and are not recorded.
    """
    files = []
    for line in p["tool_input"]["command"].splitlines():
        m = re.match(r"\*\*\* (Add|Update|Delete) File: (.+)", line)
        if m:
            files.append({"kind": m[1], "path": Path(p["cwd"]) / m[2].strip(), "hunks": [[]]})
        elif files and line.startswith("@@"):
            files[-1]["hunks"].append([])
        elif files and not line.startswith("*** "):
            files[-1]["hunks"][-1].append(line)
    out = []
    for i, f in enumerate(files):
        before = None if f["kind"] == "Add" else head(f["path"])
        if f["kind"] == "Update" and f["path"].exists():
            rebuilt = f["path"].read_text()
            for hunk in filter(None, f["hunks"]):
                new = "\n".join(x[1:] for x in hunk if x[:1] in ("", " ", "+"))
                old = "\n".join(x[1:] for x in hunk if x[:1] in ("", " ", "-"))
                if not new or rebuilt.count(new) != 1:
                    break
                rebuilt = rebuilt.replace(new, old)
            else:
                before = rebuilt
        out.append({**p, "tool_name": "Write" if f["kind"] == "Add" else "Edit",
                    "tool_input": {"file_path": str(f["path"])}, "tool_response": {"originalFile": before},
                    "tool_use_id": p["tool_use_id"] + (f"#{i}" if i else "")})
    return out


def private_git(root):
    """(git, gitdir): git(*args, check=True) runs git in worktree `root` with
    Premise's own index (premise-index in the worktree's git dir), so the
    user's index is never read or written by what it does. On first use the
    private index starts as a copy of the user's, so `git add -A` hashes only
    files that differ from it."""
    env = dict(os.environ)

    def git(*args, check=True):
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, env=env)
        if r.returncode and check:
            raise RuntimeError(f"git {args[0]}: {r.stderr.decode(errors='replace').strip()}")
        return None if r.returncode else r.stdout

    gitdir = Path(git("rev-parse", "--absolute-git-dir").decode().strip())
    index = gitdir / "premise-index"
    if not index.exists() and (gitdir / "index").exists():
        import shutil
        shutil.copyfile(gitdir / "index", index)
    env["GIT_INDEX_FILE"] = str(index)
    return git, gitdir


def snapshot_tree(git):
    """The worktree as a git tree id: tracked and untracked files, minus
    .gitignore and the store. `git` is from private_git(); hold the lock."""
    git("add", "-A")
    # The store itself, where it is not in .gitignore. Not an exclude pathspec:
    # git add fails on one that names an ignored path.
    git("rm", "-r", "-q", "--cached", "--ignore-unmatch", ".premise")
    return git("write-tree").decode().strip()


def worktree_tree(root):
    """snapshot_tree() for worktree `root`, under the same lock as the Bash snapshots."""
    import fcntl
    git, gitdir = private_git(root)
    with open(gitdir / "premise-index.flock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return snapshot_tree(git)


def from_bash(p, root):
    """One edit payload per file a Bash call changed, with the tool kept as "Bash".

    PreToolUse snapshots the worktree as a git tree (tracked and untracked
    files, minus .gitignore) and saves its id in the worktree's git dir.
    PostToolUse takes that id back, snapshots again and diffs the two trees.
    The snapshot goes through a private index, so the user's index is never
    touched, and it does not matter whether the command also committed.
    No saved snapshot means no baseline: nothing is recorded.
    ponytail: one saved snapshot per worktree, taken under a file lock, so two
    Bash calls running at once in one worktree are recorded as one or not at
    all; key it by tool_use_id if that matters.
    ponytail: only the worktree the hook's cwd is in is snapshotted; a command
    that changes files in another worktree is missed.
    ponytail: every snapshot leaves its blobs as unreachable objects until
    `git gc`.
    A command that brings in other people's changes is not the session's edit,
    so HEAD (commit and branch) is saved with the snapshot and nothing is
    recorded when the call switched branch, moved HEAD anywhere but forward
    (reset, rebase), moved it onto commits another branch, remote or tag
    already has (merge, pull), or left a merge, rebase or cherry-pick open.
    ponytail: all or nothing per call, so a command that merges and also makes
    its own edits loses those edits, as does `sed && git commit && git push`
    (the pushed commit is on a remote ref by the time the hook looks) and any
    edit made while a merge is open; diff against the merged-in tree instead of
    the saved one if that matters.
    ponytail: `git cherry-pick` and `git stash pop` are still recorded as the
    session's edits: it chose to apply that change to its branch.
    """
    if not (root / ".git").exists():
        return []
    git, gitdir = private_git(root)
    import fcntl
    # Agents run Bash calls in parallel: one snapshot at a time per worktree, or git add fails on the index lock.
    with open(gitdir / "premise-index.flock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tree, saved = snapshot_tree(git), gitdir / "premise-tree"
        # [commit, ref]; ref is "HEAD" when detached, and the list is empty before the first commit
        head = (git("rev-parse", "HEAD", "--symbolic-full-name", "HEAD", check=False) or b"").decode().split()
        if p["hook_event_name"] == "PreToolUse":
            saved.write_text("\n".join([tree, *head]))
            return []
        if not saved.exists():
            return []
        old, *was = saved.read_text().split()
        saved.unlink()  # used once: a later call without its own PreToolUse has no baseline
        if any((gitdir / f).exists() for f in ("MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD")):
            return []
        if was and was != head:
            if was[1:] != head[1:] or git("merge-base", "--is-ancestor", was[0], head[0], check=False) is None:
                return []  # another branch, or HEAD did not move forward
            new = ("rev-list", "--count", f"{was[0]}..{head[0]}")
            # --exclude takes the name as --branches sees it, without refs/heads/
            if git(*new) != git(*new, "--not", "--exclude=" + head[1].removeprefix("refs/heads/"),
                                "--branches", "--remotes", "--tags"):
                return []  # some of the new commits were already on another ref
        out = []
        changed = git("diff", "--name-only", "--no-renames", "-z", old, tree).decode().split("\0")
        for i, rel in enumerate(filter(None, changed)):
            before = git("show", f"{old}:{rel}", check=False)
            try:
                before = None if before is None else before.decode()
            except UnicodeDecodeError:
                continue  # binary: not something an agent's code rests on
            if (root / rel).is_dir():
                continue  # a nested repository, which git lists as one entry
            out.append({**p, "tool_input": {"file_path": str(root / rel)}, "tool_response": {"originalFile": before},
                        "tool_use_id": p["tool_use_id"] + (f"#{i}" if i else "")})
        return out


AGY_TOOLS = {"read_file": "Read", "write_file": "Write", "edit_file": "Edit"}


def from_agy(p):
    """Translate an Antigravity CLI (agy 1.4) hook payload into the Claude Code shape.

    agy does not send the file's content before an edit. For edit_file it is
    rebuilt by undoing the one replacement; otherwise it is taken from HEAD.
    ponytail: HEAD is wrong for a file with earlier uncommitted changes, so that
    edit is credited with those changes too. Exact pre-edit state needs a
    PreToolUse hook that stashes the file.
    """
    sid, text = p.get("conversationId", "agy"), p.get("lastUserInput") or ""
    out = {"session_id": sid, "cwd": p["cwd"], "prompt_id": f"{sid}:{sha(text.encode())[:8]}",
           "stop_hook_active": p.get("continuationActive"), "hook_event_name": p["hookEventName"]}
    if out["hook_event_name"] == "PreInvocation":  # no prompt event in agy; MERGE makes repeats harmless
        return {**out, "hook_event_name": "UserPromptSubmit", "prompt": text}
    call = p.get("toolCall") or {}
    tool = AGY_TOOLS.get(call.get("name"))
    if out["hook_event_name"] != "PostToolUse" or not tool or p.get("error"):
        return out
    path, response = Path(call["args"]["Path"]), {}
    if tool != "Read":
        before = head(path)
        new, old = call["args"].get("Replacement"), call["args"].get("Target")
        after = path.read_text() if path.exists() else ""
        if tool == "Edit" and new and after.count(new) == 1:
            before = after.replace(new, old)
        response = {"originalFile": before}
    return {**out, "tool_name": tool, "tool_input": {"file_path": str(path)}, "tool_response": response,
            "tool_use_id": call["id"]}


def main():
    raw = sys.stdin.read()
    p = json.loads(raw)
    if os.environ.get("PREMISE_CAPTURE"):  # debugging aid: keep raw payloads
        with open(os.environ["PREMISE_CAPTURE"], "a") as f:
            f.write(raw.strip() + "\n")
    agy = "hookEventName" in p  # agy wants a JSON object on stdout from every hook
    if agy:
        p = from_agy(p)
        atexit.register(lambda: said or print("{}"))
    said = False
    p.setdefault("prompt_id", p.get("turn_id"))  # Codex names it turn_id
    event, tool = p.get("hook_event_name"), p.get("tool_name")
    calls = from_codex(p) if (event, tool) == ("PostToolUse", "apply_patch") else [p]
    bash = tool == "Bash" and event in ("PreToolUse", "PostToolUse")
    recorded = bash or event == "UserPromptSubmit" or (event == "PostToolUse" and tool in ("Read", "Edit", "Write", "apply_patch"))
    if not recorded and event != "Stop":
        return
    root, main_root, branch = git_context(Path(p["cwd"]))
    store = store_path(main_root)
    retries = 0

    def log(warned=None):
        with open(store.parent / "hook.log", "a") as f:
            f.write(json.dumps({"event": event, "tool": tool, "retries": retries,
                                "ms": round((time.perf_counter() - T0) * 1000, 2),
                                **({"warned": warned} if warned is not None else {})}) + "\n")

    try:
        if event == "Stop":  # close() checkpoints, which the per-call path skips
            conn, retries = connect(store)
            since = next(iter(conn.execute(STOPPED, {"sid": p.get("session_id"), "ts": time.time_ns()})))["prev"]
            conn.close()
            said = tell(root, branch, p, "continue" if agy else "block", since or 0)
        else:
            if bash:
                calls = from_bash(p, root)
            todo = [st for call in calls for st in statements(call, root, branch)]
            if not todo:
                return
            conn, retries = connect(store)
            conn.autocommit = False
            for text, params in todo:
                conn.execute(text, params)
            conn.commit()  # durable here: the WAL is fsync'd on commit
            warned = None
            if event == "PostToolUse" and not agy and tool != "Read" and os.environ.get("PREMISE_TELL") != "0":
                # Functions this call replaced: only then can another branch have changed the same one.
                replaced = [y["skey"] for text, params in todo if text == LINK % "REPLACED"
                            for y in params["syms"] if not y["name"].startswith("<")]
                warned = warn(conn, root, [c["tool_use_id"] for c in calls], branch, replaced)
            # Skip close(): its checkpoint costs ~45 ms and holds the writer lock.
            # The Stop hook and `premise check` checkpoint instead.
            log(warned)
            if agy:
                print("{}")
            sys.stdout.flush()
            os._exit(0)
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
