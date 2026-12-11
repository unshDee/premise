"""Experimental: functions and the names they call in languages other than Python.

On only when PREMISE_LANGS is set. Each language's tree-sitter grammar package ships a
tags query (the one code navigation uses) that marks function and method definitions and
call sites; that is all this reads, so one piece of code serves every language below.
There are no imports and no types here: a call is a name, and recorder.resolve_names
decides which function a name means.
"""
import importlib
import os

# suffix: (grammar module, its language function, modules whose tags query comes first)
LANGS = {
    ".js": ("tree_sitter_javascript", "language", ()),
    ".jsx": ("tree_sitter_javascript", "language", ()),
    ".mjs": ("tree_sitter_javascript", "language", ()),
    ".cjs": ("tree_sitter_javascript", "language", ()),
    ".ts": ("tree_sitter_typescript", "language_typescript", ("tree_sitter_javascript",)),
    ".tsx": ("tree_sitter_typescript", "language_tsx", ("tree_sitter_javascript",)),
    ".go": ("tree_sitter_go", "language", ()),
    ".rs": ("tree_sitter_rust", "language", ()),
    ".java": ("tree_sitter_java", "language", ()),
}
# Files that can call each other: a name is looked up only among these suffixes.
FAMILY = {s: tuple(t for t in LANGS if LANGS[t][0].split("_")[2] in ("javascript", "typescript"))
          if LANGS[s][0].split("_")[2] in ("javascript", "typescript") else (s,) for s in LANGS}
# Call sites a grammar's own tags query leaves out.
EXTRA = {"tree_sitter_rust": "(call_expression function: (scoped_identifier name: (identifier) @name)) @reference.call"}
_tools = {}


def on(suffix):
    return bool(os.environ.get("PREMISE_LANGS")) and suffix in LANGS


def _load(suffix):
    if suffix not in _tools:
        import tree_sitter
        mod, fn, first = LANGS[suffix]
        m = importlib.import_module(mod)
        lang = tree_sitter.Language(getattr(m, fn)())
        query = "\n".join([importlib.import_module(f).TAGS_QUERY for f in first] + [m.TAGS_QUERY, EXTRA.get(mod, "")])
        _tools[suffix] = (tree_sitter.Parser(lang), tree_sitter.Query(lang, query))
    return _tools[suffix]


def functions(src, suffix):
    """[(name, node, header bytes, calls)] for the functions and methods of `src`, then
    ("<module>", None, the bytes outside every function and class, the calls made outside any function);
    None when the grammar package is missing. A method is named `Class.method`. Calls are bare names.
    ponytail: a function defined inside another function is part of the outer one; of two
    functions with the same name in one file only the first is kept."""
    try:
        import tree_sitter
        parser, query = _load(suffix)
    except ImportError:  # a grammar package is missing: the file is recorded whole, as with the flag off
        return None
    tree = parser.parse(src)  # a file the grammar reads only in part still gives the functions it does read
    defs, calls, classes = {}, [], []
    for _, caps in tree_sitter.QueryCursor(query).matches(tree.root_node):
        name = caps.get("name")
        if not name:
            continue
        for kind, nodes in caps.items():
            n = nodes[0]
            if kind in ("definition.function", "definition.method"):
                defs.setdefault((n.start_byte, n.end_byte), (name[0].text.decode(), n))
            elif kind in ("definition.class", "definition.interface", "reference.implementation"):
                classes.append((n.start_byte, n.end_byte, name[0].text.decode()))
            elif kind == "reference.call":
                calls.append((name[0].start_byte, name[0].text.decode()))
    spans = [s for s in sorted(defs) if not any(o != s and o[0] <= s[0] and s[1] <= o[1] for o in defs)]
    out, seen = [], set()
    for s, e in spans:
        leaf, n = defs[s, e]
        inside = [c for c in classes if c[0] <= s and e <= c[1]]
        name = (max(inside)[2] + "." if inside else "") + leaf
        if name in seen:
            continue
        seen.add(name)
        body = _body(n)
        header = b" ".join(src[s:body.start_byte if body is not None else e].split())
        out.append((name, n, header, sorted({c for at, c in calls if s <= at < e})))
    cut = [c[:2] for c in sorted(classes) if not any(o != c and o[0] <= c[0] and c[1] <= o[1] for o in classes)]
    cut = sorted(cut + [s for s in spans if not any(a <= s[0] and s[1] <= b for a, b in cut)])
    rest = b"".join(src[a:b] for a, b in zip([0] + [e for _, e in cut], [s for s, _ in cut] + [len(src)]) if a < b)
    loose = sorted({c for at, c in calls if not any(s <= at < e for s, e in spans)})
    return out + [("<module>", None, rest, loose)]


def _body(n):
    """The body node of a definition: its own, or that of the function a declarator is given."""
    for d in (n, n.child_by_field_name("value"), n.child_by_field_name("right"),
              *(c.child_by_field_name("value") for c in n.named_children)):
        if d is not None and d.child_by_field_name("body") is not None:
            return d.child_by_field_name("body")
    return None


GRADED = (".ts", ".tsx", ".go", ".rs")  # an argument count the function does not take is a compile error here


def _takes(text, suffix):
    """(fewest, most) arguments the function with source `text` takes; None when it cannot be read."""
    tree, params, queue = _load(suffix)[0].parse(text.encode()), None, None
    queue = [tree.root_node]
    while queue and params is None:  # breadth first: the outermost parameter list
        n = queue.pop(0)
        params = n.child_by_field_name("parameters")
        queue.extend(n.children)
    if params is None or params.has_error:
        return None
    lo = hi = 0
    for c in params.named_children:
        pattern = c.child_by_field_name("pattern")
        if "comment" in c.type or c.type in ("self_parameter", "attribute_item") or (pattern is not None and pattern.type == "this"):
            continue
        if c.type in ("variadic_parameter_declaration", "variadic_parameter", "rest_pattern") or (pattern is not None and pattern.type == "rest_pattern"):
            return lo, float("inf")
        if c.type == "parameter_declaration":  # Go: `a, b int` is one declaration of two parameters
            k = max(1, len(c.children_by_field_name("name")))
            lo, hi = lo + k, hi + k
        elif c.type == "optional_parameter" or c.child_by_field_name("value") is not None:
            hi += 1
        else:
            lo, hi = lo + 1, hi + 1
    return lo, hi


def _passes(text, suffix, leaf):
    """How many arguments each call to `leaf` in source `text` passes; None for a call that spreads a list."""
    out, stack = [], [_load(suffix)[0].parse(text.encode()).root_node]
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        fn, args = (n.child_by_field_name("function" if n.type == "call_expression" else "name"), n.child_by_field_name("arguments")) \
            if n.type in ("call_expression", "method_invocation") else (None, None)  # method_invocation: Java
        while fn is not None and fn.type != "call_expression":  # a.b.f, pkg.F, K::f, f::<T>: the last name
            last = next((c for f in ("property", "field", "name", "function") if (c := fn.child_by_field_name(f)) is not None), None)
            if last is None:
                break
            fn = last
        if fn is None or args is None or fn.text.decode() != leaf:
            continue
        given = [a for a in args.named_children if "comment" not in a.type]
        out.append(None if args.has_error or any(a.type in ("spread_element", "variadic_argument") for a in given) else len(given))
    return out


def added(text, was, suffix, leaf):
    """Whether source `text` of a caller has more calls to `leaf` than the version `was` it replaced (None: new)."""
    try:
        return len(_passes(text, suffix, leaf)) > len(_passes(was, suffix, leaf) if was else [])
    except Exception:
        return False


def grade(suffix, severity, old, new, texts, leaf):
    """(verdict, [why]) for a function of another language going from source `old` to `new` (None: removed
    on the base) under callers with source `texts`. "broken" when a caller calls `leaf` and it was removed,
    or passes it a number of arguments the old version took and the new one does not; "touched" otherwise,
    which includes a finding with no call to it in `texts` (the branch's own edit to the function).
    ponytail: argument count only, in the languages of GRADED; no types, names or overloads."""
    try:
        counts = {n for t in texts for n in _passes(t, suffix, leaf)}
        if not counts or severity == "file":
            return "touched", []
        if severity == "removed":
            return "broken", []
        was, now = (_takes(t, suffix) if suffix in GRADED and t else None for t in (old, new))
    except Exception:  # the grammar or its package is missing or changed: do not grade
        return "touched", []
    bad = sorted(n for n in counts if n is not None and was[0] <= n <= was[1] and not now[0] <= n <= now[1]) if was and now else []
    if not bad:
        return "touched", []
    takes = str(now[0]) if now[0] == now[1] else f"{now[0]} or more" if now[1] == float("inf") else f"{now[0]} to {now[1]}"
    return "broken", [f"now takes {takes} argument{'s' * (takes != '1')} where a call passes {n}" for n in bad]


def elsewhere(root, commit, path, name, most=20):
    """Whether commit `commit` of the repository at `root` has a function named like `name` in a file of the
    same language other than `path`: a function that left `path` may only have moved there, which this mode
    does not follow. True too when the name occurs in more than `most` files (not read)."""
    import subprocess
    from pathlib import Path
    from . import recorder
    leaf = name.rsplit(".", 1)[-1]
    r = subprocess.run(["git", "grep", "-l", "-I", "-w", "-F", "-e", leaf, commit, "--", *[f"*{s}" for s in FAMILY[Path(path).suffix]]],
                       cwd=root, capture_output=True, text=True, errors="replace")
    files = [f for line in r.stdout.splitlines() if (f := line.partition(":")[2]) and f != path]
    if len(files) > most:
        return True
    for f in files:
        src = subprocess.run(["git", "show", f"{commit}:{f}"], cwd=root, capture_output=True).stdout
        if any(e["leaf"] == leaf and e["name"] != "<module>" for e in recorder.parse(src, Path(f).suffix, f)[0]):
            return True
    return False
