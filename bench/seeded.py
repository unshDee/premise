"""Seeded test: mechanical changes to real functions, with answers known in advance.

    uv run python bench/seeded.py                      all 13 repositories, then the result files
    uv run python bench/seeded.py --repos pallets/flask --sites 5 --out /some/dir
                                                       a subset, rows to another directory
    uv run python bench/seeded.py --report             rebuild the result files from the rows already run
    uv run python bench/seeded.py --check              offline self-test on a tiny synthetic repository

This is a seeded test. Every break in it is made by this script, mechanically,
on real code; none of them happened. It measures how much of real Python code
the recorder and `premise check --from-git` handle correctly, by kind of
change. It does not measure how often such a break happens.

Repositories: the 13 of bench/false_alarms.py. Each is pinned to the merge
commit of the first PR in its list, bench/results/false-alarms/lists/
<owner>__<repo>.json (the list `gh pr list --state merged` returned on
2026-11-29), fetched with --depth 1.

Sites. Every Python file at the pinned commit goes through recorder.parse(),
and every call in every span through recorder.resolve_calls(), one call at a
time, so each call node in the file (found with `ast`) is matched to what the
recorder resolves it to. A target is a module-level function, a class, or a
method of a class, that at least one call from another file resolves to. The
sample: targets in a shuffled order (random.Random(SEED)), one calling node
chosen at random for each, kept until SITES targets per repository have a
usable branch B (below). The sample is written to bench/run/seeded/<repo>/
sample.json before any check runs.

Branch B adds one new file, seeded_caller_<n>.py, in the caller's directory:
the import the call's first name needs, copied from the recorder's import table
for the caller's file, and one function `seeded_caller` that returns the call,
copied as written. Calls on an object need the object's class: `x.m(...)` with
`x` bound to a class `K` becomes `seeded_obj.m(...)` in
`def seeded_caller(seeded_obj: K)`, and `self.m(...)` / `cls.m(...)` are made
inside `class SeededCaller(C)`, where C is the caller's class, imported from
the caller's file. B is kept only if the recorder resolves its call to the
same target (else the site is dropped, counted by reason).

Branch A changes the target with one change (applied as text; only the header,
the names, one inserted line, or the docstring change):

  breaking   remove_param            remove a parameter the call passes
             add_required_param      add a parameter with no default (positional
                                     if that is valid there, else keyword-only)
             rename_keyword_param    rename a parameter the call passes by keyword
             remove_function         delete the def (or the class)
             rename_function         rename the def (or the class)
  control    add_default_param       add `seeded_opt=None` at the end (keyword-only
                                     after *args)
             rename_positional_param rename a parameter the call passes only by position
             body_noop               insert `pass` as the first statement after any docstring
             docstring_only          add " Seeded edit." to the docstring

For a class, the parameter, body and docstring changes go to its own
__init__; remove and rename apply to the class. A renamed parameter is
renamed in the body too. A removed parameter is left in the body.

Truth comes from the standard library only: inspect.Signature built from the
`ast` arguments of the def (positional-only, defaults, *args, keyword-only,
**kwargs), and Signature.bind() with the call's arguments, plus one implicit
first argument for a bound call (an instance method called on an instance or
through self, a classmethod, a class's __init__). Whether the receiver is the
class or an instance is read from what the recorder resolves the receiver
expression to, so that one input is the recorder's. A removed or renamed name
does not bind. Dropped, counted by reason, because the standard library cannot
decide: *args or **kwargs at the call; a decorator outside SAFE_DECORATORS; a
name bound more than once in its scope (overloads, properties with setters,
conditional defs); a class with a decorator (dataclass), a metaclass, its own
__new__, or a base that changes how it is called (NamedTuple, Enum ...); for
removing or renaming a method, a class base outside the repository and the
standard library, or a base or a __getattr__ that would still supply the name;
for removing a module function, a module __getattr__. The call must bind at
the pinned commit, else the case is dropped. A breaking change after which the
call still binds (a removed positional parameter absorbed by *args), or a
control after which it does not, is skipped: it is not that kind.

The system under test is the real pipeline: for each case, branch B checked
out in a git worktree, base = the pinned commit with A on top,
fromgit.record() then check.check(), the two functions `premise check
--from-git` calls, into a fresh Relate store that is deleted afterwards.
`reported` is True when the result has a finding for the target, from B's
file, with verdict `broken` (the verdict that makes the check exit 1). The
other direction (branch A, base with B's call) runs for a random REVERSE share
of the cases, read from the result's `breaks`. Before running, git merge-tree
must merge A and B cleanly, else the case is dropped.

Cross-file call coverage: two proxies from `ast`, since which function a call
reaches at run time is not decidable from the text: (1) bare-name calls `f()`
where `f` is imported into the file, not defined at its top level, and defined
at the top level of another file; (2) attribute calls `x.f()` where `f` is
defined in another file and nowhere in the calling file, and is not a method of
a builtin type (str, list, dict ...). The share of each that the recorder
resolves to a function in another file is reported.

Where this differs from the design it was written to, and why:

- Pinned commit: the merge commit of the first PR in each list, a rule that
  needs nothing but the list already in the repository and one shallow fetch.
- Classes are targets too, because the recorder resolves `C(...)` to the class.
  Their parameter, body and docstring changes go to their own __init__;
  remove and rename apply to the class.
- B cannot always copy the call alone: `x.m()` resolves only through the line
  that bound `x`. So a call on a bound object is rewritten to `seeded_obj.m()`
  with the parameter `seeded_obj: K`, and `self.m()` / `cls.m()` are made from a
  subclass of the caller's class. The arguments are copied as written.
- A breaking change after which the call still binds (a removed positional
  parameter that *args takes, or that a later parameter with a default takes)
  is skipped, not graded, and so is a control after which it does not bind.
- remove_function and rename_function need no signature, so they are kept for
  calls whose signature cannot be decided (a decorator, *args at the call).
- `reported` is the verdict `broken` only. `changed` would also tell an agent;
  verdicts are listed per kind in seeded.md.
- The other direction runs on a random REVERSE share of the cases, not all.
- The scan runs in WORKERS processes, each with its own recorder parse cache.

Changes to this script after a run, each followed by a full run again:

- Before the first full run, trial runs on flask and litellm (10 sites each)
  timed the cases (about 0.6 to 1.5 s each, one direction) and set SITES. The
  flask trial showed that B's copied call, written at column 0, made Premise's
  grading in git's merged code fail to parse methods (a bug in Premise, listed
  in seeded.md, that real code with a column-0 string line also meets). B now
  indents the call's first line like a statement; the other lines keep the
  indentation they have in the caller's file.
- After run 1 (2026-12-04): the call node was looked up by its start alone, and
  `f().g()` starts where `f()` does. On 6 sites the case was built on the outer
  call (`failing_toolset().filtered(...)` for `failing_toolset`), so B copied
  the wrong call and the truth was computed for it. The node is now matched by
  start and end, and its name must be the one the recorder resolved.
"""
import abc
import argparse
import ast
import builtins
import collections.abc
import contextlib
import copy
import enum
import inspect
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import tokenize
import typing
import warnings
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

BENCH = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCH.parent))
from premise import recorder  # noqa: E402

warnings.filterwarnings("ignore", category=SyntaxWarning)  # ast.parse on old escape sequences

SEED = int(os.environ.get("SEEDED_SEED", 20261204))
SITES = 60          # targets per repository; set from a timed trial on litellm before the run
REVERSE = 0.25      # share of cases also run in the other direction
WORKERS = int(os.environ.get("SEEDED_WORKERS", 8))
RUN = BENCH / "run" / "seeded"
LISTS = BENCH / "results" / "false-alarms" / "lists"
RESULTS = BENCH / "results"

BREAKING = ("remove_param", "add_required_param", "rename_keyword_param", "remove_function", "rename_function")
CONTROLS = ("add_default_param", "rename_positional_param", "body_noop", "docstring_only")
KINDS = BREAKING + CONTROLS
NEEDS_SIGNATURE = {"remove_param", "add_required_param", "rename_keyword_param", "add_default_param",
                   "rename_positional_param", "body_noop", "docstring_only"}
SAFE_DECORATORS = {"staticmethod", "classmethod", "abstractmethod", "override", "final", "cache", "lru_cache",
                   "contextmanager", "asynccontextmanager"}
CALLED_DIFFERENTLY = {"NamedTuple", "TypedDict", "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "Protocol"}
BUILTIN_METHODS = {m for t in (str, bytes, list, dict, set, tuple, int, float, object) for m in dir(t)}
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
ENV = {**os.environ, "GIT_AUTHOR_NAME": "seeded", "GIT_AUTHOR_EMAIL": "seeded@example.invalid",
       "GIT_COMMITTER_NAME": "seeded", "GIT_COMMITTER_EMAIL": "seeded@example.invalid",
       "GIT_AUTHOR_DATE": "2026-12-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-01T00:00:00Z",
       "PYTHONSAFEPATH": "1"}  # the recorder subprocess must not import from the clone it runs in


class Skip(Exception):
    """A change that cannot be applied to this site, or a case the truth rule cannot decide."""
    def __init__(self, reason, dropped=False):
        super().__init__(reason)
        self.reason, self.dropped = reason, dropped


def git(root, *args, input=None, env=None, check=True):
    r = subprocess.run(["git", *args], cwd=root, input=input, capture_output=True, env=env or ENV)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args[:3])}: {r.stderr.decode(errors='replace').strip()[:300]}")
    return r


def out(root, *args, **kw):
    return git(root, *args, **kw).stdout.decode(errors="replace").strip()


# ---------------------------------------------------------------- truth (standard library only)

def signature(fn):
    """inspect.Signature of an ast def, from its arguments alone."""
    a, P, D = fn.args, inspect.Parameter, object()
    pos = [(x, P.POSITIONAL_ONLY) for x in a.posonlyargs] + [(x, P.POSITIONAL_OR_KEYWORD) for x in a.args]
    first = len(pos) - len(a.defaults)
    params = [P(x.arg, k, default=D if i >= first else P.empty) for i, (x, k) in enumerate(pos)]
    if a.vararg:
        params.append(P(a.vararg.arg, P.VAR_POSITIONAL))
    params += [P(x.arg, P.KEYWORD_ONLY, default=P.empty if d is None else D) for x, d in zip(a.kwonlyargs, a.kw_defaults)]
    if a.kwarg:
        params.append(P(a.kwarg.arg, P.VAR_KEYWORD))
    return inspect.Signature(params)


def binding(call, fn, implicit):
    """inspect's BoundArguments for `call` against def `fn` (None if it does not bind);
    raises Skip when the call has *args or **kwargs."""
    if any(isinstance(x, ast.Starred) for x in call.args) or any(k.arg is None for k in call.keywords):
        raise Skip("*args or **kwargs at the call", dropped=True)
    try:
        return signature(fn).bind(*["<implicit>"] * implicit, *range(len(call.args)),
                                  **{k.arg: k.arg for k in call.keywords})
    except TypeError:
        return None


def binds(call, fn, implicit):
    return fn is not None and binding(call, fn, implicit) is not None


def deco(d):
    d = d.func if isinstance(d, ast.Call) else d
    return d.attr if isinstance(d, ast.Attribute) else d.id if isinstance(d, ast.Name) else ast.unparse(d)


def scope_names(body):
    """Counter of names bound directly in a scope's statements (not inside defs, classes or lambdas)."""
    c, stack = Counter(), list(body)
    while stack:
        n = stack.pop()
        if isinstance(n, DEFS):
            c[n.name] += 1
            stack.extend(n.decorator_list)
            continue
        if isinstance(n, ast.Lambda):
            continue
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            c[n.id] += 1
        elif isinstance(n, ast.alias):
            c[(n.asname or n.name).split(".")[0]] += 1
        stack.extend(ast.iter_child_nodes(n))
    return c


def lookup(tree, qual):
    """(node, enclosing body, enclosing classes) for a span name as the recorder names
    them (module-level defs and classes, defs and classes directly in their bodies)."""
    body, node, classes = tree.body, None, []
    for i, part in enumerate(qual.split(".")):
        if node is not None:
            if not isinstance(node, ast.ClassDef):
                return None
            classes.append(node)
        hits = [n for n in body if isinstance(n, DEFS) and n.name == part]
        if not hits:
            return None
        node, parent = hits[-1], body
        body = node.body
    return node, parent, classes


def stdlib_class(name):
    for mod in (builtins, abc, typing, enum, collections.abc, contextlib):
        obj = getattr(mod, name, None)
        if isinstance(obj, type):
            return obj
    return None


def supplied(classes, cls, name, seen=None):
    """Would `name` still be found on class `cls` (an ast ClassDef) without its own
    definition? True, False, or None (a base the repository and the standard library
    do not define). `classes`: {class name: [(own names, base names)]} for the repository."""
    seen = seen if seen is not None else set()
    own = scope_names(cls.body)
    if "__getattr__" in own or "__getattribute__" in own:
        return True
    return any_base(classes, [base_name(b) for b in cls.bases], name, seen)


def base_name(b):
    b = b.value if isinstance(b, ast.Subscript) else b
    return b.attr if isinstance(b, ast.Attribute) else b.id if isinstance(b, ast.Name) else None


def any_base(classes, bases, name, seen):
    unknown = False
    for b in bases:
        if b in (None,):
            unknown = True
        elif b == "object" or b in seen:
            continue
        elif b in classes:
            seen.add(b)
            for own, more in classes[b]:
                if name in own or "__getattr__" in own or "__getattribute__" in own:
                    return True
                r = any_base(classes, more, name, seen)
                if r:
                    return True
                unknown = unknown or r is None
        elif stdlib_class(b):
            if hasattr(stdlib_class(b), name):
                return True
        else:
            unknown = True
    return None if unknown else False


# ---------------------------------------------------------------- edits on source text

class Src:
    def __init__(self, text):
        self.text, self.lines = text, text.split("\n")
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]

    def off(self, line, col):
        """Offset in text of an ast position (col counts UTF-8 bytes)."""
        return self.starts[line - 1] + len(self.lines[line - 1].encode()[:col].decode(errors="ignore"))

    def start(self, n):
        return self.off(n.lineno, n.col_offset)

    def end(self, n):
        return self.off(n.end_lineno, n.end_col_offset)


def edit(text, edits):
    for a, b, new in sorted(edits, reverse=True):
        text = text[:a] + new + text[b:]
    return text


def header_span(src, fn):
    """(start, end) of a def's `def ...:` header in src.text."""
    start = src.start(fn)
    sub, depth = src.text[start:], 0
    starts = [0] + [m.end() for m in re.finditer("\n", sub)]
    for t in tokenize.generate_tokens(io.StringIO(sub).readline):
        if t.type == tokenize.OP:
            if t.string in "([{":
                depth += 1
            elif t.string in ")]}":
                depth -= 1
            elif t.string == ":" and depth == 0:
                return start, start + starts[t.end[0] - 1] + t.end[1]
    raise Skip("header not found")


def header(fn, args=None, name=None):
    f = type(fn)(name=name or fn.name, args=args or fn.args, body=[ast.Pass()], decorator_list=[],
                 returns=fn.returns, type_comment=None, type_params=getattr(fn, "type_params", []), lineno=1)
    return ast.unparse(f).split("\n")[0]


def rows(a):
    pos = a.posonlyargs + a.args
    first = len(pos) - len(a.defaults)
    r = [(x, "posonly" if i < len(a.posonlyargs) else "pos", a.defaults[i - first] if i >= first else None)
         for i, x in enumerate(pos)]
    r += [(a.vararg, "vararg", None)] if a.vararg else []
    r += [(x, "kwonly", d) for x, d in zip(a.kwonlyargs, a.kw_defaults)]
    return r + ([(a.kwarg, "kwarg", None)] if a.kwarg else [])


def arguments(r):
    pick = lambda k: [x for x, kind, _ in r if kind == k]  # noqa: E731
    return ast.arguments(posonlyargs=pick("posonly"), args=pick("pos"), vararg=next(iter(pick("vararg")), None),
                         kwonlyargs=pick("kwonly"), kw_defaults=[d for _, k, d in r if k == "kwonly"],
                         kwarg=next(iter(pick("kwarg")), None),
                         defaults=[d for _, k, d in r if k in ("posonly", "pos") and d is not None])


def renames_in_body(src, fn, old, new):
    """Edits renaming every use of `old` in fn's body, not inside a nested def or lambda that rebinds it."""
    edits, stack = [], list(fn.body)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and \
                old in {a.arg for a, _, _ in rows(n.args)}:
            continue
        if isinstance(n, ast.Name) and n.id == old:
            edits.append((src.start(n), src.end(n), new))
        stack.extend(ast.iter_child_nodes(n))
    return edits


def line_alone(src, first_line, first_col, end):
    """Does the code from (first_line, first_col) to offset `end` sit on lines of its own?"""
    before = src.lines[first_line - 1][:first_col]
    line_end = src.text.find("\n", end)
    after = src.text[end:len(src.text) if line_end < 0 else line_end]
    return not before.strip() and (not after.strip() or after.strip().startswith("#"))


def change(kind, src, node, fn, parent, call, implicit, rng):
    """(new text, description) for `kind` applied to the target `node` (fn: the def whose
    parameters change: node itself, or a class's __init__). Raises Skip."""
    text, name = src.text, node.name
    if kind in ("remove_function", "rename_function"):
        if kind == "remove_function":
            first = min([d.lineno for d in node.decorator_list] + [node.lineno])
            col = min([d.col_offset - 1 for d in node.decorator_list] + [node.col_offset])  # '@' precedes it
            if not line_alone(src, first, max(col, 0), src.end(node)):
                raise Skip("the def shares a line with other code")
            a = src.starts[first - 1]
            b = src.starts[node.end_lineno] if node.end_lineno < len(src.starts) else len(text)
            keep = " " * node.col_offset + "pass\n" if len(parent) == 1 else ""
            return text[:a] + keep + text[b:], f"removed `{name}`"
        m = re.compile(r"(?:async\s+)?(?:def|class)\s+").match(text, src.start(node))
        if not m or not text.startswith(name, m.end()):
            raise Skip("name not found after def")
        return edit(text, [(m.end(), m.end() + len(name), name + "_seeded")]), f"renamed `{name}` to `{name}_seeded`"

    r = rows(fn.args)
    names = [x.arg for x, _, _ in r]
    hs, he = header_span(src, fn)
    bound = binding(call, fn, implicit)
    passed = {} if bound is None else {k: v for k, v in bound.arguments.items()
                                       if signature(fn).parameters[k].kind not in (inspect.Parameter.VAR_POSITIONAL,
                                                                                   inspect.Parameter.VAR_KEYWORD)
                                       and v != "<implicit>"}
    by_kw = [k for k, v in passed.items() if v == k and isinstance(v, str)]
    by_pos = [k for k, v in passed.items() if isinstance(v, int)]
    if kind == "remove_param":
        if not passed:
            raise Skip("the call passes no named parameter")
        p = rng.choice(sorted(passed))
        new = [x for x in r if x[0].arg != p]
        return edit(text, [(hs, he, header(fn, arguments(new)))]), f"removed parameter `{p}`"
    if kind in ("add_required_param", "add_default_param"):
        p = "seeded_new" if kind == "add_required_param" else "seeded_opt"
        if p in names:
            raise Skip("parameter name already taken")
        arg = ast.arg(arg=p)
        if kind == "add_required_param":
            positional = not fn.args.vararg and not fn.args.defaults
            new = [x for x in r if x[1] in ("posonly", "pos")] + [(arg, "pos" if positional else "kwonly", None)] + \
                [x for x in r if x[1] not in ("posonly", "pos")]
            where = "positional" if positional else "keyword-only"
        else:
            positional = not fn.args.vararg
            if positional:
                new = [x for x in r if x[1] in ("posonly", "pos")] + [(arg, "pos", ast.Constant(None))] + \
                    [x for x in r if x[1] not in ("posonly", "pos")]
            else:
                new = [x for x in r if x[1] != "kwarg"] + [(arg, "kwonly", ast.Constant(None))] + \
                    [x for x in r if x[1] == "kwarg"]
            where = "positional" if positional else "keyword-only"
        return edit(text, [(hs, he, header(fn, arguments(new)))]), f"added {where} parameter `{p}`" + \
            ("" if kind == "add_required_param" else " = None")
    if kind in ("rename_keyword_param", "rename_positional_param"):
        pool = by_kw if kind == "rename_keyword_param" else [p for p in by_pos if p not in by_kw]
        if not pool:
            raise Skip("the call passes no parameter " + ("by keyword" if kind == "rename_keyword_param" else "by position"))
        p = rng.choice(sorted(pool))
        q = p + "_seeded"
        if q in names:
            raise Skip("parameter name already taken")
        new = [(ast.arg(arg=q, annotation=x.annotation) if x.arg == p else x, k, d) for x, k, d in r]
        return edit(text, [(hs, he, header(fn, arguments(new)))] + renames_in_body(src, fn, p, q)), \
            f"renamed parameter `{p}` to `{q}`"
    body = fn.body
    doc = isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str)
    if "\n" not in text[he:src.start(body[0])]:
        raise Skip("body on the header line")
    if kind == "body_noop":
        indent = src.lines[body[0].lineno - 1][:body[0].col_offset] if body[0].col_offset else ""
        if indent.strip():
            raise Skip("first statement shares its line")
        if doc:
            e = src.end(body[0])
            if not line_alone(src, body[0].lineno, body[0].col_offset, e):
                raise Skip("docstring shares its line")
            nl = text.find("\n", e)
            at = len(text) if nl < 0 else nl
            return text[:at] + "\n" + indent + "pass" + text[at:], "inserted `pass` after the docstring"
        at = src.starts[body[0].lineno - 1]
        return text[:at] + indent + "pass\n" + text[at:], "inserted `pass` as the first statement"
    if kind == "docstring_only":
        if not doc:
            raise Skip("no docstring")
        e = src.end(body[0])
        q = 3 if text[e - 3:e] in ('"""', "'''") else 1
        if text[e - q - 1] == "\\" or text[e - q - 1] == text[e - 1]:
            raise Skip("docstring ends in a backslash or quote")
        return text[:e - q] + " Seeded edit." + text[e - q:], "added text to the docstring"
    raise ValueError(kind)


# ---------------------------------------------------------------- scanning a repository

def ast_ref(f):
    """The recorder's name for a call's function (recorder.parse's call_ref, on an ast node)."""
    parts = []
    while isinstance(f, ast.Attribute):
        parts.append(f.attr)
        f = f.value
    if isinstance(f, ast.Name):
        return ".".join(reversed(parts + [f.id]))
    return "." + parts[0] if parts else None


def innermost(spans, lines):
    """[span or None] by line number: the smallest span holding each line (the deepest, on a tie)."""
    best = [None] * (lines + 2)
    for e in sorted(spans, key=lambda e: (e["start"] - e["end"], len(e["name"]))):
        best[e["start"]:e["end"] + 1] = [e] * (e["end"] - e["start"] + 1)
    return best


def resolve(root, rel, pairs_in, entries, imports, cache):
    """{(span name, ref): target entry} for calls `ref` made from spans w, as the recorder resolves them."""
    fakes = [{**w, "calls": [ref], "vkey": w["vkey"] + "\0" + ref} for w, ref in pairs_in]
    names = {w["vkey"]: w["name"] for w, _ in pairs_in}
    targets, _, pairs = recorder.resolve_calls(fakes, entries, imports, root / rel, root, cache=cache)
    by = {t["vkey"]: t for t in targets}
    out = {}
    for p in pairs:
        caller, ref = p["caller"].split("\0", 1)
        out[names[caller], ref] = by[p["callee"]]
    return out


SCAN = {}


def scan_init(root):
    SCAN.update(root=root, cache={})


def scan_files(rels):
    """For each file: what the recorder resolves each of its call nodes to, and the names it defines.
    Runs in a worker; the recorder's parse cache stays in the worker across chunks, without texts."""
    root, cache, out = SCAN["root"], SCAN["cache"], []
    for rel in rels:
        src = (root / rel).read_bytes()
        entries, imports = recorder.parse(src, ".py", rel)
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError, RecursionError):
            tree = None
        if tree is None or any(e["kind"] == "file" for e in entries):
            out.append({"rel": rel, "failed": True})
            continue
        cache[root / rel] = ({e["name"]: e for e in entries}, imports)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        spans = [e for e in entries if e["kind"] == "symbol" and e["name"] != "<module>"]
        module = next(e for e in entries if e["name"] == "<module>")
        best = innermost(spans, module["end"])
        where = [best[n.lineno] or module for n in calls]
        refs = [ast_ref(n.func) for n in calls]
        named = {e["name"]: e for e in entries}
        keys = sorted({(w["name"], r) for w, r in zip(where, refs) if r})
        res = resolve(root, rel, [(named[x], r) for x, r in keys], entries, imports, cache)
        info = {"rel": rel, "found": [], "calls": [], "from": sorted(imports["from"]),
                "top": sorted({e["name"] for e in entries if "." not in e["name"] and not e["name"].startswith("<")}),
                "any": sorted({e["leaf"] for e in entries if not e["name"].startswith("<")}),
                "classes": [(n.name, sorted(scope_names(n.body)), [base_name(b) for b in n.bases])
                            for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]}
        for n, w, r in zip(calls, where, refs):
            t = res.get((w["name"], r)) if r else None
            cross = t is not None and t["path"] != rel
            f = n.func
            info["calls"].append((type(f).__name__, f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute)
                                  else None, cross, t is not None))
            if cross:
                info["found"].append((t["vkey"], rel, n.lineno, n.col_offset, n.end_lineno, n.end_col_offset, w["name"], r))
        out.append(info)
    for syms, _ in cache.values():  # names, keys and spans are all resolution needs
        for e in syms.values():
            e["text"] = ""
    return out


def scan(root, files, workers=WORKERS):
    """(calls, stats, classes). calls: [(target vkey, caller rel, line, col, end line, end col, span name, ref)] for every
    call node that the recorder resolves to a span in another file."""
    chunks = [files[i:i + 100] for i in range(0, len(files), 100)]
    with ProcessPoolExecutor(workers, initializer=scan_init, initargs=(root,)) as ex:
        infos = [x for part in ex.map(scan_files, chunks) for x in part]
    stats, found = Counter(), []
    top_defs, any_defs, classes = defaultdict(set), defaultdict(set), defaultdict(list)
    for i in infos:
        if i.get("failed"):
            stats["files not parsed"] += 1
            continue
        stats["files"] += 1
        for name in i["top"]:
            top_defs[name].add(i["rel"])
        for name in i["any"]:
            any_defs[name].add(i["rel"])
        for name, own, bases in i["classes"]:
            classes[name].append((set(own), bases))
    for i in infos:
        if i.get("failed"):
            continue
        rel, mine_top, mine_any, imported = i["rel"], set(i["top"]), set(i["any"]), set(i["from"])
        found += [tuple(x) for x in i["found"]]
        for ftype, leaf, cross, resolved in i["calls"]:
            stats["call nodes"] += 1
            stats["resolved to another file"] += cross
            stats["resolved in the same file"] += resolved and not cross
            if ftype == "Name" and leaf in imported and leaf not in mine_top and top_defs.get(leaf, set()) - {rel}:
                stats["bare-name proxy"] += 1
                stats["bare-name proxy, resolved"] += cross
            elif ftype == "Attribute" and leaf not in BUILTIN_METHODS and leaf not in mine_any \
                    and any_defs.get(leaf, set()) - {rel}:
                stats["attribute proxy"] += 1
                stats["attribute proxy, resolved"] += cross
    return found, stats, dict(classes)


# ---------------------------------------------------------------- building a site

def import_line(imports, head):
    if head in imports["from"]:
        module, name, level = imports["from"][head]
        return f"from {'.' * level}{module} import {name}" + (f" as {head}" if head != name else "")
    module = imports["mod"][head]
    return f"import {module}" + (f" as {head}" if head != module else "")


def own_import(rel, top):
    stem = Path(rel).stem
    return f"from . import {top}" if stem == "__init__" else f"from .{stem} import {top}"


def is_class(entry, cache, root):
    return entry["name"] in cache[root / entry["path"]][1]["classes"]


def receiver(ref, w, entries, imports, rel, root, cache):
    """'instance' or 'class': what the expression before a method's name refers to,
    as the recorder resolves it."""
    head = ref.split(".")[0]
    if head == "self":
        return "instance"
    if head == "cls":
        return "class"
    prefix = ref.rsplit(".", 1)[0]
    t = resolve(root, rel, [(w, prefix)], entries, imports, cache).get((w["name"], prefix))
    return "class" if t is not None and is_class(t, cache, root) else "instance"


def build_b(root, rel, w, ref, node, ftext, fsrc, ftree, entries, imports, n):
    """(B's path, B's text, form) for a call copied into a new file next to the caller."""
    parts, head = ref.split("."), ref.split(".")[0]
    cls = w["name"].rsplit(".", 1)[0] if "." in w["name"] else None
    local = {e["name"] for e in entries}
    args = ftext[fsrc.end(node.func):fsrc.end(node)]
    call = ftext[fsrc.start(node):fsrc.end(node)]
    lines, form, params, wrap = [], None, "", None
    if head in ("self", "cls") and cls and len(parts) == 2:
        if cls not in imports["classes"]:
            raise Skip("self call outside a class")
        lines, form = [own_import(rel, cls.split(".")[0])], head
        wrap = cls
    elif head in imports["from"] or head in imports["mod"]:
        lines, form = [import_line(imports, head)], "import"
    else:
        key = ".".join(parts[:2]) if head == "self" else head
        rest = parts[2:] if head == "self" else parts[1:]
        k = next((c for s in (w["name"], cls, "<module>") if s and (c := imports["binds"].get(s, {}).get(key))), None)
        if not k or len(rest) != 1:
            raise Skip("call form not reproduced")
        khead = k.split(".")[0]
        if khead in imports["from"] or khead in imports["mod"]:
            lines = [import_line(imports, khead)]
        elif khead in local:
            lines = [own_import(rel, khead)]
        else:
            raise Skip("receiver class not importable")
        form, params, call = "bound", f"seeded_obj: {k}", f"seeded_obj.{rest[0]}{args}"
    span_node = lookup(ftree, w["name"]) if w["name"] != "<module>" else None
    is_async = "await" in call or bool(span_node and isinstance(span_node[0], ast.AsyncFunctionDef))
    d = "async def" if is_async else "def"
    # The call's first line is indented like a statement in the new function; its other lines keep
    # the indentation they have in the caller's file.
    if wrap:
        dec = "    @classmethod\n" if form == "cls" else ""
        body = (f"class SeededCaller({wrap}):\n{dec}    {d} seeded_caller({form}):\n        return (\n"
                f"            {call}\n        )\n")
    else:
        body = f"{d} seeded_caller({params}):\n    return (\n        {call}\n    )\n"
    text = "\n".join(lines) + "\n\n\n" + body
    path = str(Path(rel).parent / f"seeded_caller_{n}.py")
    if (root / path).exists():
        raise Skip("file name taken")
    return path, text, form


def b_call(btext):
    """The one call node B's seeded_caller returns."""
    tree = ast.parse(btext)
    fn = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "seeded_caller")
    return fn.body[0].value


def sites(root, repo, commit, n_sites, rng, info, found):
    """Choose the sample and build every case for it. Returns (cases, site drops, case skips)."""
    cache, classes = {}, info

    def parsed(rel):
        if root / rel not in cache:
            ents, imps = recorder.parse((root / rel).read_bytes(), ".py", rel)
            cache[root / rel] = ({e["name"]: e for e in ents}, imps)
        return list(cache[root / rel][0].values()), cache[root / rel][1]
    callers = defaultdict(list)
    for t, *rest in found:
        callers[t].append(rest)
    order = sorted(callers)
    rng.shuffle(order)
    cases, dropped, skipped, made, tried = [], Counter(), [], 0, 0
    trees = {}

    def tree(rel):
        if rel not in trees:
            text = (root / rel).read_text()
            trees[rel] = (text, Src(text), ast.parse(text))
        return trees[rel]
    for vkey in order:
        if made >= n_sites:
            break
        tried += 1
        caller = rng.choice(sorted(callers[vkey]))
        site_rng = random.Random(f"{SEED}:{repo}:{vkey}")
        try:
            cases_here = site(root, repo, commit, vkey, caller, made, cache, parsed, classes, tree, site_rng)
        except Skip as s:
            dropped[s.reason] += 1
            continue
        except (SyntaxError, UnicodeDecodeError, ValueError) as e:  # a file ast or the text edits cannot read
            dropped[f"file not readable ({type(e).__name__})"] += 1
            continue
        made += 1
        for c in cases_here:
            if "skip" in c:
                skipped.append(c)
            else:
                c["reverse"] = site_rng.random() < REVERSE
                cases.append(c)
    return cases, dropped, skipped, {"targets with a cross-file call": len(order), "targets tried": tried, "sites": made}


def site(root, repo, commit, vkey, caller, n, cache, parsed, classes, tree, rng):
    rel, line, col, end_line, end_col, span, ref = caller
    entries, imports = parsed(rel)
    target = next(e for e in parsed(vkey.split("#", 1)[0])[0] if e["vkey"] == vkey)
    g = target["path"]
    gtext, gsrc, gtree = tree(g)
    if "\r" in gtext:
        raise Skip("target file has CR line endings")
    found = lookup(gtree, target["name"])
    if not found:
        raise Skip("target is nested in a function")
    node, parent, outer = found
    kind = "class" if isinstance(node, ast.ClassDef) else "method" if outer else "function"
    ftext, fsrc, ftree = tree(rel)
    # `f().g()` and `f()` start at the same place: the end position tells them apart.
    cnode = next((x for x in ast.walk(ftree) if isinstance(x, ast.Call) and (x.lineno, x.col_offset, x.end_lineno,
                                                                           x.end_col_offset) == (line, col, end_line, end_col)), None)
    if cnode is None or ast_ref(cnode.func) != ref:
        raise Skip("call node not found")
    w = {e["name"]: e for e in entries}[span]
    bpath, btext, form = build_b(root, rel, w, ref, cnode, ftext, fsrc, ftree, entries, imports, n)
    # The recorder must resolve B's call to the same target.
    bents, bimps = recorder.parse(btext.encode(), ".py", bpath)
    if any(e["kind"] == "file" for e in bents):
        raise Skip("B does not parse")
    bw = next(e for e in bents if e["leaf"] == "seeded_caller")
    try:
        _, _, pairs = recorder.resolve_calls([bw], bents, bimps, root / bpath, root, cache=cache)
    finally:
        cache.pop(root / bpath, None)
    if not any(p["callee"] == vkey for p in pairs):
        raise Skip("B's copied call does not resolve to the same function")
    call = b_call(btext)
    bref = ast_ref(call.func)

    # How the call binds.
    fn = node
    if kind == "class":
        fn = next((x for x in node.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name == "__init__"), None)
        implicit = 1
    elif kind == "function":
        implicit = 0
    else:
        decos = {deco(d) for d in node.decorator_list}
        if "staticmethod" in decos:
            implicit = 0
        elif "classmethod" in decos:
            implicit = 1
        else:
            implicit = int(receiver(bref, bw, bents, bimps, bpath, root, cache) == "instance") if form == "import" else \
                int(form in ("self", "bound"))
            cache.pop(root / bpath, None)
    undecidable = None
    if kind == "class":
        cdecos = [deco(d) for d in node.decorator_list]
        if cdecos:
            undecidable = f"class has a decorator ({cdecos[0]})"
        elif any(k.arg == "metaclass" for k in node.keywords):
            undecidable = "class has a metaclass"
        elif "__new__" in scope_names(node.body):
            undecidable = "class defines __new__"
        elif {base_name(b) for b in node.bases} & CALLED_DIFFERENTLY:
            undecidable = "class base changes how it is called"
        elif fn is None:
            undecidable = "class has no __init__ of its own"
    if not undecidable and fn is not None:
        bad = [deco(d) for d in fn.decorator_list if deco(d) not in SAFE_DECORATORS]
        if bad:
            undecidable = f"decorator {bad[0]}"
        elif scope_names((outer[-1].body if outer else gtree.body) if kind != "class" else node.body)[fn.name] > 1:
            undecidable = "name bound more than once in its scope"
    if scope_names(outer[-1].body if outer else gtree.body)[node.name] > 1:
        raise Skip("name bound more than once in its scope")
    before = None
    if not undecidable:
        try:
            before = binds(call, fn, implicit)
        except Skip as s:
            undecidable = s.reason
    if before is False:
        raise Skip("the call does not bind at the pinned commit")

    row = {"repo": repo, "commit": commit, "site": n, "target": f"{g}#{target['name']}", "target_kind": kind,
           "target_line": node.lineno, "caller_file": rel, "caller_line": line, "caller_span": span,
           "call": ast.unparse(cnode)[:300], "form": form, "b_file": bpath, "implicit_first_argument": bool(implicit)}
    out = []
    for k in KINDS:
        case = {**row, "kind": k, "breaking": k in BREAKING}
        try:
            if k in NEEDS_SIGNATURE and undecidable:
                raise Skip(undecidable, dropped=True)
            if k in ("remove_function", "rename_function"):
                if kind == "method" and node.name.startswith("__") and node.name.endswith("__"):
                    raise Skip("special method")
                if kind == "method":
                    sup = supplied(classes, outer[-1], node.name)
                    if sup is None:
                        raise Skip("class has a base outside the repository and the standard library", dropped=True)
                    if sup:
                        raise Skip("a base or __getattr__ would still supply the name", dropped=True)
                elif "__getattr__" in scope_names(gtree.body):
                    raise Skip("module defines __getattr__", dropped=True)
            new, what = change(k, gsrc, node, fn, parent, call, implicit, rng)
            try:
                nt = ast.parse(new)
            except SyntaxError:
                raise Skip("edit does not parse")
            if any(e["kind"] == "file" for e in recorder.parse(new.encode(), ".py", g)[0]):
                raise Skip("edit does not parse")
            if k in ("remove_function", "rename_function"):
                after = False
            else:
                hit = lookup(nt, target["name"])
                nf = hit and hit[0]
                if nf is not None and kind == "class":
                    nf = next((x for x in nf.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))
                               and x.name == "__init__"), None)
                after = binds(call, nf, implicit)
            if after == (k in BREAKING):
                raise Skip("the call " + ("still binds" if after else "no longer binds") + " after the change")
            case.update(change=what, truth="binds" if after else "does not bind", a_text=new, b_text=btext)
        except Skip as s:
            case.update(skip=s.reason, dropped=s.dropped)
        out.append(case)
    return out


# ---------------------------------------------------------------- running cases

W = {}


def init_worker(slots, repo_dir, base_index):
    k = slots.get()
    wt = repo_dir / f"wt{k}"
    if not wt.exists():
        git(repo_dir / "repo", "worktree", "add", "-q", "--detach", str(wt), "pinned")
    W.update(k=k, wt=wt, root=repo_dir / "repo", index=repo_dir / f"index{k}", base_index=base_index,
             store=repo_dir / "stores" / f"w{k}")
    os.environ.update({x: ENV[x] for x in ("PYTHONSAFEPATH",)})


def commit(files, msg):
    root, idx = W["root"], W["index"]
    shutil.copyfile(W["base_index"], idx)
    env = {**ENV, "GIT_INDEX_FILE": str(idx)}
    info = []
    for rel, text in files.items():
        blob = out(root, "hash-object", "-w", "--stdin", input=text.encode())
        mode = (out(root, "ls-files", "-s", "--", rel, env=env).split() or ["100644"])[0]
        info.append(f"{mode} {blob}\t{rel}")
    git(root, "update-index", "--index-info", input=("\n".join(info) + "\n").encode(), env=env)
    tree = out(root, "write-tree", env=env)
    return out(root, "commit-tree", tree, "-p", "pinned", "-m", msg)


def premise(branch, base):
    """One run of the pipeline `premise check --from-git` runs, in this worker's worktree."""
    from premise import check, fromgit
    wt, k, store = W["wt"], W["k"], W["store"]
    git(W["root"], "update-ref", f"refs/heads/seeded-w{k}-base", base)
    git(wt, "checkout", "-q", "-f", "-B", f"seeded-w{k}", branch)
    shutil.rmtree(store, ignore_errors=True)
    store.mkdir(parents=True)
    os.environ["PREMISE_STORE"] = str(store / "store")
    t = time.perf_counter()
    try:
        fromgit.record(wt, f"seeded-w{k}-base")
        res = check.check(wt, None, f"seeded-w{k}-base")
        return res, time.perf_counter() - t
    finally:
        shutil.rmtree(store, ignore_errors=True)


def run_case(case):
    c = {k: v for k, v in case.items() if k not in ("a_text", "b_text")}
    try:
        a = commit({c["target"].split("#")[0]: case["a_text"]}, f"A {c['kind']}")
        b = commit({c["b_file"]: case["b_text"]}, "B")
        if git(W["root"], "merge-tree", "--write-tree", a, b, check=False).returncode:
            return {**c, "status": "dropped", "dropped_reason": "git merge-tree reports a conflict"}
        res, dt = premise(b, a)
        f = [x for x in res["findings"] if x["symbol"] == c["target"] and x["file"] == c["b_file"]]
        c["forward"] = {"verdict": f[0]["verdict"] if f else None, "changes": f[0]["changes"] if f else [],
                        "fits_after_merge": f[0]["fits_after_merge"] if f else None,
                        "reported": bool(f) and f[0]["verdict"] == "broken", "exit": int(bool(res["breaking"] or any(
                            x["verdict"] == "broken" for x in res["breaks"]))), "error": res["error"], "seconds": round(dt, 3)}
        if c["reverse"]:
            res, dt = premise(a, b)
            f = [x for x in res["breaks"] if x["symbol"] == c["target"] and x["caller_file"] == c["b_file"]]
            c["reverse_run"] = {"verdict": f[0]["verdict"] if f else None, "changes": f[0]["changes"] if f else [],
                                "reported": bool(f) and f[0]["verdict"] == "broken", "error": res["error"],
                                "seconds": round(dt, 3)}
        c["status"] = "run"
    except Exception as e:  # one odd case must not lose the run
        c.update(status="error", error=f"{type(e).__name__}: {str(e)[:300]}")
    return c


def prepare(repo, sha, dest, source=None):
    """A depth-1 clone of `repo` at `sha` in dest/repo, with branch `pinned`."""
    root = dest / "repo"
    if not (root / ".git").exists():
        root.mkdir(parents=True, exist_ok=True)
        git(root, "init", "-q")
        git(root, "fetch", "-q", "--depth", "1", source or f"https://github.com/{repo}.git", sha)
    git(root, "checkout", "-q", "-f", "-B", "pinned", sha)
    return root


def run_repo(repo, sha, dest, n_sites, source=None, workers=WORKERS, log=print):
    dest.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    root = prepare(repo, sha, dest, source)
    files = [f for f in out(root, "ls-files", "-z", "--", "*.py").split("\0") if f]
    found, stats, info = scan(root, files, workers)
    log(f"{repo}: {len(files)} files, {len(found)} resolved cross-file call nodes, scan {time.time() - t0:.0f}s")
    rng = random.Random(f"{SEED}:{repo}")
    cases, dropped, skipped, counts = sites(root, repo, sha, n_sites, rng, info, found)
    del info
    sample = [{k: v for k, v in c.items() if k not in ("a_text", "b_text")} for c in cases]
    (dest / "sample.json").write_text(json.dumps({"repo": repo, "commit": sha, "seed": SEED, "sites": n_sites,
                                                  "cases": sample}, indent=1))
    base_index = dest / "index.base"
    git(root, "read-tree", "pinned", env={**ENV, "GIT_INDEX_FILE": str(base_index)})
    log(f"{repo}: {counts['sites']} sites, {len(cases)} cases to run, {len(skipped)} skipped or dropped; "
        f"sample written {time.time() - t0:.0f}s")
    import multiprocessing as mp
    m = mp.Manager()
    slots = m.Queue()
    for k in range(workers):
        slots.put(k)
    rows_out = []
    with ProcessPoolExecutor(workers, initializer=init_worker, initargs=(slots, dest, base_index)) as ex:
        for i, fut in enumerate(as_completed([ex.submit(run_case, c) for c in cases])):
            rows_out.append(fut.result())
            if (i + 1) % 100 == 0:
                log(f"{repo}: {i + 1}/{len(cases)} {time.time() - t0:.0f}s")
    m.shutdown()
    rows_out.sort(key=lambda r: (r["site"], KINDS.index(r["kind"])))
    for c in skipped:
        rows_out.append({k: v for k, v in c.items() if k not in ("a_text", "b_text")} | {"status": "dropped" if c["dropped"] else "skipped"})
    summary = {"repo": repo, "commit": sha, "seconds": round(time.time() - t0, 1), "stats": dict(stats),
               "site_drops": dict(dropped), **counts}
    for k in range(workers):
        git(root, "worktree", "remove", "--force", str(dest / f"wt{k}"), check=False)
    return rows_out, summary


# ---------------------------------------------------------------- report

def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "-"


def report(rows, summaries, seconds=None):
    ran = [r for r in rows if r["status"] == "run"]
    lines = ["# Seeded test: mechanical changes on real code", "",
             "This is a seeded test. Every break below was made by `bench/seeded.py`, mechanically, on real code",
             "at a pinned commit; none of them happened. It measures how much of real Python code the recorder and",
             "`premise check --from-git` handle correctly, by kind of change. It does not measure how often such a",
             "break happens. Design, truth rule and drop rules: the docstring of `bench/seeded.py`. Every case:",
             "`bench/results/seeded.json`.", ""]
    lines += [f"Seed {SEED}, {SITES} sites per repository, {len(summaries)} repositories, "
              f"{len(ran)} cases run" + (f", {seconds / 60:.0f} minutes in all" if seconds else "") + ".", ""]
    t = [r["forward"]["seconds"] for r in ran]
    if t:
        t.sort()
        lines += [f"Time per case (one direction, record + check): median {t[len(t) // 2]:.2f} s, "
                  f"90th percentile {t[int(len(t) * .9)]:.2f} s, run {WORKERS} at a time.", ""]

    def table(title, key, direction="forward"):
        lines.extend([f"## {title}", "", "| | Breaking: found | missed | total | Controls: reported broken | total |",
                      "| --- | --- | --- | --- | --- | --- |"])
        groups = defaultdict(list)
        for r in ran:
            if r.get(direction if direction == "forward" else "reverse_run"):
                groups[key(r)].append(r)
        tb = tc = fb = fc = 0
        for g in sorted(groups, key=lambda g: (KINDS.index(g), "") if g in KINDS else (len(KINDS), str(g))):
            rs = groups[g]
            res = lambda r: r["forward" if direction == "forward" else "reverse_run"]  # noqa: E731
            b = [r for r in rs if r["breaking"]]
            c = [r for r in rs if not r["breaking"]]
            nb, nc = sum(res(r)["reported"] for r in b), sum(res(r)["reported"] for r in c)
            tb, tc, fb, fc = tb + len(b), tc + len(c), fb + nb, fc + nc
            lines.append(f"| {g} | {nb} ({pct(nb, len(b))}) | {len(b) - nb} | {len(b)} | {nc} ({pct(nc, len(c))}) | {len(c)} |")
        lines.append(f"| **all** | {fb} ({pct(fb, tb)}) | {tb - fb} | {tb} | {fc} ({pct(fc, tc)}) | {tc} |")
        lines.append("")
    table("By kind of change (branch B, with the new call, checked against a base that has A)", lambda r: r["kind"])
    table("By kind of change, other direction (branch A checked against a base that has B's call)",
          lambda r: r["kind"], "reverse")
    table("By repository", lambda r: r["repo"])
    table("By kind of target", lambda r: r["target_kind"])
    table("By how B makes the call", lambda r: r["form"])

    lines += ["## What Premise said, by kind of change", "",
              "Verdict on the finding for the target from B's file (`none`: no finding for it).", "",
              "| Kind | " + " | ".join(V := ["broken", "changed", "changed elsewhere", "touched", "none"]) + " |",
              "| --- " * (len(V) + 1) + "|"]
    for k in KINDS:
        cnt = Counter(r["forward"]["verdict"] or "none" for r in ran if r["kind"] == k)
        lines.append(f"| {k} | " + " | ".join(str(cnt.get(v, 0)) for v in V) + " |")
    lines.append("")

    lines += ["## Skipped and dropped", "",
              "Skipped: the change cannot be applied to that site, or after it the call does not do what the kind",
              "says (a breaking change after which the call still binds, a control after which it does not).",
              "Dropped: the standard library cannot decide whether the call binds, or git's merge conflicts.", "",
              "| Kind | Run | Skipped | Dropped | Error |", "| --- | --- | --- | --- | --- |"]
    for k in KINDS:
        n = Counter(r["status"] for r in rows if r["kind"] == k)
        lines.append(f"| {k} | {n['run']} | {n['skipped']} | {n['dropped']} | {n['error']} |")
    lines += ["", "| Status | Reason | Cases | Kinds |", "| --- | --- | --- | --- |"]
    why = defaultdict(Counter)
    for r in rows:
        if r["status"] != "run":
            why[r["status"], r.get("skip") or r.get("dropped_reason") or r.get("error")][r["kind"]] += 1
    for (st, w), ks in sorted(why.items(), key=lambda x: (x[0][0], -sum(x[1].values()))):
        lines.append(f"| {st} | {w} | {sum(ks.values())} | " + ", ".join(f"{k} {n}" for k, n in ks.items()) + " |")
    lines += ["", "Sites dropped while drawing the sample (no case made for them):", "",
              "| Reason | Sites |", "| --- | --- |"]
    for why, n in sum((Counter(s["site_drops"]) for s in summaries), Counter()).most_common():
        lines.append(f"| {why} | {n} |")
    lines += ["", "## Cross-file calls the recorder resolves", "",
              "| Repository | Commit | Files | Call nodes | Resolved to another file | Bare-name proxy | resolved | "
              "Attribute proxy | resolved |", "| --- " * 9 + "|"]
    tot = Counter()
    for s in summaries:
        st = Counter(s["stats"])
        tot += st
        lines.append(f"| {s['repo']} | {s['commit'][:9]} | {st['files']} | {st['call nodes']} | {st['resolved to another file']} | "
                     f"{st['bare-name proxy']} | {st['bare-name proxy, resolved']} ({pct(st['bare-name proxy, resolved'], st['bare-name proxy'])}) | "
                     f"{st['attribute proxy']} | {st['attribute proxy, resolved']} ({pct(st['attribute proxy, resolved'], st['attribute proxy'])}) |")
    lines.append(f"| **all** | | {tot['files']} | {tot['call nodes']} | {tot['resolved to another file']} | {tot['bare-name proxy']} | "
                 f"{tot['bare-name proxy, resolved']} ({pct(tot['bare-name proxy, resolved'], tot['bare-name proxy'])}) | "
                 f"{tot['attribute proxy']} | {tot['attribute proxy, resolved']} ({pct(tot['attribute proxy, resolved'], tot['attribute proxy'])}) |")
    lines += ["", "Bare-name proxy: `f()` where `f` is imported into the file, not defined at its top level, and defined",
              "at the top level of another file. Attribute proxy: `x.f()` where `f` is defined in another file, nowhere",
              "in the calling file, and is not a method of a builtin type. Both are proxies: which function a call reaches",
              "at run time cannot be read from the text. The sites above are drawn only from calls the recorder resolves.", ""]
    # The hand-read causes are run 2's; print them only for a run that has a miss or a wrong report.
    wrong = any(r[d]["reported"] != r["breaking"] for r in ran for d in ("forward", "reverse_run") if r.get(d))
    lines += CLASSIFICATION if wrong else CLASSIFICATION[CLASSIFICATION.index("## What this test does not show"):]
    return "\n".join(lines) + "\n"


# Written by hand after reading every miss and 35 of the 109 wrongly reported controls of run 2
# (all 139 wrong reports, both directions, were also checked by their fields). Counts are run 2's.
CLASSIFICATION = """## Why Premise missed a break or reported a control, read by hand

Every miss was read (13 in the first table, 7 in the other direction), and 35 of the 109 controls reported
broken. All 139 wrong reports, in both directions, are on a class, with verdict `broken`, no named change,
and the same grading in git's merged code. No miss or wrong report in this run was a fault in the seeded
case or the truth rule; run 1's were (see the docstring), and the script was fixed and run again.

| Cause | Kind of cause | Misses | Wrong reports |
| --- | --- | --- | --- |
| The call goes through an import alias | bug in Premise | 6 (+5 other direction) | 0 |
| A plain function's first parameter is named `cls` or `self` | bug in Premise | 7 (+2 other direction) | 0 |
| A class is graded by its header, which includes its `__init__` header | limit of Premise | 0 | 109 (+30 other direction) |

**Import alias.** `from textual._binary_encode import dump as binary_dump`, then `binary_dump(data)`. The
recorder resolves the alias and records the call as resting on `dump`, but the grading
(`contract.verdict`, `contract.calls`) looks for calls by the function's own name, `dump`, and finds none.
A changed parameter list is graded `touched`; a removed or renamed function is dropped as "this caller
no longer calls it" in git's merged code, so there is no finding at all. Cases: textual `dump` (remove_param,
add_required_param, remove_function, rename_function); flask `FlaskCliRunner`, imported as
`from .testing import FlaskCliRunner as cls` and called `cls(self, **kwargs)` (remove_function,
rename_function).

**First parameter named `cls` or `self` on a plain function.** `contract.of` drops a first parameter with
either name whatever the def is, so a module-level `def is_stdlib_dataclass(cls, /)` looks as if it takes
nothing, the call `is_stdlib_dataclass(cls)` does not fit even the old version, and it is not graded.
Cases: pydantic `is_stdlib_dataclass` (remove_param, add_required_param), pydantic
`copy_internals._copy_and_set_values(self, values, fields_set, ...)` (remove_param, add_required_param,
rename_keyword_param), pydantic-ai `_utils.prepend_class_annotations(cls, injected)` (remove_param,
add_required_param).

**Class graded by its header.** `contract.of` reads only functions, so for a class `check.grade` falls
back to the signature hash, which for a class includes its `__init__` header: any change to `__init__`'s
parameters is `broken`, including ones every call still binds to. All 71 add_default_param and 38
rename_positional_param cases on a class were reported; none of the 528 and 400 on functions and methods
were. Examples: textual `Button('9', id='number-9', classes='number')` after `label` was renamed to
`label_seeded`; scikit-learn `NearestNeighbors(n_neighbors=1)` after `seeded_opt=None` was added;
mypy `RaiseStmt(exc, from_expr)` after `expr` was renamed. The same rule is why every breaking change to
a class is found.

A third bug in Premise was found while building the test and does not show in the sample: in git's merged
code a method is re-read from whole lines (`check.regrade`); when any line of it, such as a string that
continues at column 0, is indented less than the `def`, it does not parse, no call is found, and the
finding is treated as fitting the merged code and dropped. The trial run hit it only because B's call was
written at column 0, which the script no longer does.

## What this test does not show

- How often such a break happens. Every break here was made by the script.
- Calls the recorder does not resolve. The sites are drawn from resolved calls only; the table above gives
  the share of two proxies it resolves (pydantic-ai is low because its package sits in
  `pydantic_ai_slim/`, a directory the module lookup does not search).
- Real callers. B's call sits alone in a new file with one import, so a caller's other code (a local
  name that shadows an import, a helper, a second call to the same function) is not exercised.
- Changes that combine several edits, or change what a function does with the same parameters.
- Whether the call reaches the target at run time: that, and whether a receiver is the class or an
  instance, are taken from the recorder's resolution. Only the binding itself is decided by `inspect`.
- The other direction ran on a quarter of the cases (random, fixed seed).
""".splitlines()


# ---------------------------------------------------------------- self-test

def selftest():
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="selftest-", dir=RUN if RUN.exists() else None))
    src = tmp / "src"
    src.mkdir()
    (src / "lib.py").write_text(
        "import functools\n\n\ndef total(items, scale):\n    \"\"\"Sum.\"\"\"\n    return sum(items) * scale\n\n\n"
        "def wrap(f):\n    return f\n\n\n@wrap\ndef shout(text):\n    return text.upper()\n")
    (src / "use.py").write_text("from lib import total, shout\n\n\ndef run():\n    return total([1, 2], scale=3), shout('a')\n")
    for a in (("init", "-q"), ("add", "."), ("commit", "-q", "-m", "x")):
        git(src, *a)
    sha = out(src, "rev-parse", "HEAD")
    rows, summary = run_repo("selftest/lib", sha, tmp / "run", 10, source=f"file://{src}", workers=2, log=lambda *a: None)
    by = {(r["target"].split("#")[1], r["kind"]): r for r in rows}
    found = by["total", "remove_param"]
    assert found["status"] == "run" and found["truth"] == "does not bind" and found["forward"]["reported"], found
    control = by["total", "body_noop"]
    assert control["status"] == "run" and control["truth"] == "binds" and not control["forward"]["reported"], control
    drop = by["shout", "add_required_param"]
    assert drop["status"] == "dropped" and drop["skip"] == "decorator wrap", drop
    shutil.rmtree(tmp)
    print("seeded self-test: ok (a removed parameter is found, a body-only change is not reported, "
          "a call to a function with an unknown decorator is dropped)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", nargs="*")
    ap.add_argument("--sites", type=int, default=SITES)
    ap.add_argument("--out", type=Path, default=RUN / "rows")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        return selftest()
    a.out.mkdir(parents=True, exist_ok=True)
    lists = sorted(LISTS.glob("*.json"))
    t0 = time.time()
    if not a.report:
        for f in lists:
            repo = f.stem.replace("__", "/", 1)
            if a.repos and repo not in a.repos:
                continue
            sha = json.loads(f.read_text())[0]["mergeCommit"]["oid"]
            if (a.out / f"{f.stem}.summary.json").exists():  # done in an earlier, interrupted run
                continue
            rows, summary = run_repo(repo, sha, RUN / f.stem, a.sites)
            (a.out / f"{f.stem}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            (a.out / f"{f.stem}.summary.json").write_text(json.dumps(summary, indent=1))
            print(f"{repo}: done in {summary['seconds']}s", flush=True)
            shutil.rmtree(RUN / f.stem / "stores", ignore_errors=True)
    rows = [json.loads(x) for f in sorted(a.out.glob("*.jsonl")) for x in f.read_text().splitlines()]
    summaries = [json.loads(f.read_text()) for f in sorted(a.out.glob("*.summary.json"))]
    if a.out == RUN / "rows" and len(summaries) == len(lists):
        total = sum(s["seconds"] for s in summaries)
        RESULTS.joinpath("seeded.json").write_text(json.dumps({
            "note": "Seeded test: every break was made mechanically by bench/seeded.py; none happened.",
            "seed": SEED, "sites_per_repository": SITES, "repositories": summaries, "cases": rows}, indent=1))
        RESULTS.joinpath("seeded.md").write_text(report(rows, summaries, total))
        print("wrote bench/results/seeded.json and bench/results/seeded.md")
    else:
        print(report(rows, summaries))
    print(f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
