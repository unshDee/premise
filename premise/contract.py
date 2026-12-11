"""A function's contract: what a parser can read about its results.

Returned literals, raised error names, parameter defaults and the parameter
list. This is not behaviour. An unchanged contract never means the function
behaves the same; Premise only reports changes it can name.

    python -m premise.contract      runs the self-check
"""
import ast
import copy
import textwrap

NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
FALSY = {"None", "False", "True", "0", "''", "[]", "{}", "()"}  # literals a truth test tells apart
PLAIN = {"staticmethod", "classmethod", "abstractmethod", "override"}  # decorators that leave how it is called alone
AWAITABLE = ("Awaitable", "Coroutine", "Future", "Task")  # a return annotation naming one: a plain def may return one
CORO = {"send", "throw", "close", "__await__"}  # what code reads from a coroutine object itself


def _tree(text):
    try:
        return ast.parse(textwrap.dedent(text))
    except (SyntaxError, ValueError, RecursionError):
        pass
    try:  # a method with a line at column 0 (inside a string) cannot be dedented: parse it where it is
        return ast.Module(ast.parse("if 1:\n" + text).body[0].body, []) if text[:1] in (" ", "\t") else None
    except (SyntaxError, ValueError, RecursionError):
        return None


def _own(fn):
    """Nodes in a function's body, not descending into nested defs."""
    stack = list(fn.body)
    while stack:
        n = stack.pop()
        if isinstance(n, NESTED):
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


def _lit(e):
    if e is None:
        return "None"
    if isinstance(e, ast.Constant):
        return repr(e.value)
    if isinstance(e, (ast.List, ast.Tuple, ast.Dict)) and not getattr(e, "elts", getattr(e, "keys", None)):
        return ast.unparse(e)
    return None


def _bare(n):
    """Statement `n` as source with the arguments of the calls in it left out (not
    those of a statement that is itself a call, `out.append(v)`): the shape of a
    value, not what it was built from, which `passes` names."""
    n = copy.deepcopy(n)
    top = n.value if isinstance(n, ast.Expr) else None
    for c in ast.walk(n):
        if isinstance(c, ast.Call) and c is not top:
            c.args, c.keywords = [], []
    return ast.unparse(n)


def _leaf(e):
    return e.attr if isinstance(e, ast.Attribute) else e.id if isinstance(e, ast.Name) else None


def header(text):
    """The `def ...:` header of a function's source, on one line, even when it
    spans several or the body is cut short.
    ponytail: counts brackets without reading strings, so a default like ")"
    ends the header early."""
    out, depth = [], 0
    for line in (text or "").splitlines():
        s = line.split("#")[0].strip()
        if not out and not s.startswith(("def ", "async def ", "class ")):
            continue
        out.append(s)
        depth += sum(s.count(c) for c in "([{") - sum(s.count(c) for c in ")]}")
        if depth <= 0 and s.endswith(":"):
            break
    return " ".join(out).replace("( ", "(").replace(" )", ")").replace(",)", ")")


def _fields(cls):
    """The `__init__` a `@dataclass` or `typing.NamedTuple` class gets from its
    annotated fields, as a def with an empty body. None when its text does not
    show all of it: another base class (whose fields come first), a metaclass,
    `init=False`, an `init` or `kw_only` that is not a literal, or fields in an
    order Python itself rejects."""
    deco = [d for d in cls.decorator_list if _leaf(d.func if isinstance(d, ast.Call) else d) == "dataclass"]
    named = [_leaf(b) for b in cls.bases] == ["NamedTuple"]
    if len(deco) + named != 1 or cls.keywords or deco and any(_leaf(b) != "object" for b in cls.bases):
        return None

    def flags(call):  # {keyword: value} of `dataclass(...)` or `field(...)`; None if `init` or `kw_only` is not a literal
        got = {k.arg: k.value for k in getattr(call, "keywords", [])}
        return None if any(k in got and not isinstance(got[k], ast.Constant) for k in ("init", "kw_only")) else got
    lit = lambda got, k, d: got[k].value if k in got else d
    opts = flags(deco[0] if deco else None)
    if opts is None or not lit(opts, "init", True):
        return None
    args, kw = ast.arguments([], [], None, [], [], None, []), lit(opts, "kw_only", False)
    for n in cls.body:
        if not isinstance(n, ast.AnnAssign) or not isinstance(n.target, ast.Name):
            continue
        a = n.annotation
        kind = (str(a.value) if isinstance(a, ast.Constant) else ast.unparse(a)).split("[")[0].strip().rsplit(".", 1)[-1]
        kw = kw or kind == "KW_ONLY"
        f = n.value if deco and isinstance(n.value, ast.Call) and _leaf(n.value.func) == "field" else None
        got = flags(f)
        if got is None or f and f.args:
            return None
        if kind in ("ClassVar", "KW_ONLY") or not lit(got, "init", True):
            continue
        default = got.get("default") or ("default_factory" in got and ast.Call(got["default_factory"], [], [])) or (
            None if f else n.value)
        if lit(got, "kw_only", kw):
            args.kwonlyargs.append(ast.arg(n.target.id))
            args.kw_defaults.append(default)
        elif default is None and args.defaults:
            return None  # a required field after one with a default: Python refuses the class
        else:
            args.args.append(ast.arg(n.target.id))
            args.defaults += [default] if default else []
    return ast.FunctionDef("__init__", args, [], [], None)


def of(text):
    """Contract of the function whose source is `text`, or None if it is not
    one parseable function (a module body, a truncated span). A class with an
    `__init__` of its own has that method's contract, since calling the class
    calls it; `shape` is still the whole class. A dataclass or NamedTuple
    without one has the `__init__` its fields make (_fields). Another class
    without one: None.
    `async`: whether a call returns a coroutine to await; None (cannot tell)
    for a generator, a decorator that could wrap it, or a return annotation
    that names an awaitable. `arity`: the lengths of the tuples it returns,
    when every explicit return is a tuple literal without a starred element.
    ponytail: explicit returns only; falling off the end is not counted as
    returning None, and a raise caught inside the same function still counts."""
    tree = _tree(text)
    top = fn = tree.body[0] if tree and tree.body else None
    if isinstance(fn, ast.ClassDef):
        fn = next((n for n in fn.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"), None) or _fields(fn)
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    returns, raises, gen = set(), set(), False
    a = fn.args
    params = {p.arg for p in a.posonlyargs + a.args + a.kwonlyargs} - {"self", "cls"}
    passes, unpacks, derived = {}, {}, {p: {p} for p in params}  # derived: local name -> params it was computed from
    own = list(_own(fn))
    # `request = q.get()`: what `request` holds was read from parameter q.
    # ponytail: three passes over the body, so a chain of up to three names.
    for n in own * 3:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            got = {p for m in ast.walk(n.value) if isinstance(m, ast.Name) for p in derived.get(m.id, ())}
            if got:
                derived.setdefault(n.targets[0].id, set()).update(got)
    for n in (m for s in fn.body for m in ast.walk(s)):  # nested defs too: a helper inside it makes the call
        if isinstance(n, ast.Call) and _leaf(n.func):
            passes.setdefault(_leaf(n.func), set()).add(_shape(n))
    for n in own:
        pair =(n.targets[0], n.value) if isinstance(n, ast.Assign) and len(n.targets) == 1 else (
            (n.target, n.iter) if isinstance(n, (ast.For, ast.AsyncFor)) else (None, None))
        if isinstance(pair[0], (ast.Tuple, ast.List)) and not any(isinstance(e, ast.Starred) for e in pair[0].elts):
            for p in {p for m in ast.walk(pair[1]) if isinstance(m, ast.Name) for p in derived.get(m.id, ())}:
                unpacks.setdefault(p, set()).add(len(pair[0].elts))
        if isinstance(n, ast.Return):
            vals = [n.value]
            while vals:  # `a if c else None` and `a or None` can each return either side
                v = vals.pop()
                if isinstance(v, ast.IfExp):
                    vals += [v.body, v.orelse]
                elif isinstance(v, ast.BoolOp):
                    vals += v.values
                elif _lit(v):
                    returns.add(_lit(v))
        elif isinstance(n, ast.Raise) and n.exc is not None:
            name = _leaf(n.exc.func if isinstance(n.exc, ast.Call) else n.exc)
            if name and name[0].isupper():  # `raise err` re-raises a variable
                raises.add(name)
        elif isinstance(n, (ast.Yield, ast.YieldFrom)):
            gen = True
    pos = [p.arg for p in a.posonlyargs + a.args]
    defaults = dict(zip(pos[len(pos) - len(a.defaults):], map(ast.unparse, a.defaults)))
    defaults.update({p.arg: ast.unparse(d) for p, d in zip(a.kwonlyargs, a.kw_defaults) if d})
    bound = pos[:1] == ["self"]
    first = pos[0] if pos[:1] in (["self"], ["cls"]) and top is fn else None  # see _for()
    if pos[:1] in (["self"], ["cls"]):
        pos = pos[1:]
    rets = [n.value for n in own if isinstance(n, ast.Return)]
    tuples = all(isinstance(v, ast.Tuple) and not any(isinstance(e, ast.Starred) for e in v.elts) for v in rets)
    wrapped = any(_leaf(d) not in PLAIN for d in fn.decorator_list) or fn.returns and any(
        w in ast.unparse(fn.returns) for w in AWAITABLE)
    return {"async": None if gen or wrapped else isinstance(fn, ast.AsyncFunctionDef),
            "arity": sorted({len(v.elts) for v in rets}) if rets and tuples and not gen else None,
            "returns": sorted(returns), "raises": sorted(raises), "defaults": defaults,
            "params": pos, "kwonly": [p.arg for p in a.kwonlyargs], "posonly": [p.arg for p in a.posonlyargs],
            "vararg": bool(a.vararg), "kwarg": bool(a.kwarg), "generator": gen,
            "passes": passes, "unpacks": unpacks, "self": bound, "first": first,
            "reads": _reads(own, params | ({"self"} if bound else set())),
            "shape": ast.dump(top), "own": own}


def _reads(own, params):
    """{parameter: attributes the body reads from it}: `self.x` and `cfg.x`,
    leaving out an attribute the body sets on it, one it tests with hasattr(),
    a read inside a `try` that catches AttributeError (or Exception, or all),
    dunder names, and a parameter the body binds to something else."""
    store, guard, safe, rebound = set(), set(), set(), set()
    for n in own:
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and not isinstance(n.ctx, ast.Load):
            store.add((n.value.id, n.attr))
        elif isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            rebound.add(n.id)
        elif isinstance(n, ast.Call) and _leaf(n.func) == "hasattr" and len(n.args) == 2 \
                and isinstance(n.args[0], ast.Name) and isinstance(n.args[1], ast.Constant):
            guard.add((n.args[0].id, n.args[1].value))
        elif isinstance(n, (ast.Try, ast.TryStar)) and any(
                h.type is None or {_leaf(e) for e in (h.type.elts if isinstance(h.type, ast.Tuple) else [h.type])}
                & {"AttributeError", "Exception", "BaseException"} for h in n.handlers):
            safe |= {id(m) for s in n.body for m in ast.walk(s)}
    out = {}
    for n in own:
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name) \
                and n.value.id in params - rebound and (n.value.id, n.attr) not in store | guard \
                and id(n) not in safe and not n.attr.startswith("__"):
            out.setdefault(n.value.id, set()).add(n.attr)
    return out


def diff(old, new):
    """Named changes between two contracts: [{part, name, change, text}]."""
    out = []

    def add(part, name, change, text):
        out.append({"part": part, "name": name, "change": change, "text": text})

    for part, gained, lost in (("returns", "can now return {}", "no longer returns {}"),
                               ("raises", "can now raise {}", "no longer raises {}")):
        for v in sorted(set(new[part]) - set(old[part])):
            add(part, v, "added", gained.format(v))
        for v in sorted(set(old[part]) - set(new[part])):
            add(part, v, "removed", lost.format(v))
    for p, was in old["defaults"].items():
        now = new["defaults"].get(p)
        if now is not None and now != was:
            add("defaults", p, "changed", f"default of `{p}` changed from {was} to {now}")
            out[-1]["index"] = old["params"].index(p) if p in old["params"] else None
    if old["generator"] != new["generator"]:
        add("generator", "", "changed", "is now a generator" if new["generator"] else "is no longer a generator")
    plain, coro = (old, new) if new["async"] else (new, old)
    # `return self._load()` in the plain def, where the async one had `await self._load()`: it hands back the
    # same coroutine, so a call is awaited either way
    wraps = {_leaf(r.value.func) for r in plain["own"] if isinstance(r, ast.Return) and isinstance(r.value, ast.Call)} & {
        _leaf(a.value.func) for a in coro["own"] if isinstance(a, ast.Await) and isinstance(a.value, ast.Call)}
    if None not in (old["async"], new["async"]) and old["async"] != new["async"] and not wraps:
        add("async", "", "added" if new["async"] else "removed",
            "is now `async def`: a call must be awaited" if new["async"] else "is no longer `async def`: a call must not be awaited")
    if old["arity"] and new["arity"] and old["arity"] != new["arity"]:
        add("arity", "", "changed", f"now returns {_n(new['arity'])} values, not {_n(old['arity'])}")
        out[-1].update(old=set(old["arity"]), new=set(new["arity"]))
    return out


def _n(arities):
    return " or ".join(map(str, sorted(arities)))


def deps(old, new):
    """Changes a caller can depend on only in ways the grading checks one by
    one, so they are named only when one does (see uses): which keyword
    arguments the function passes to each function it calls (a test asserts
    on them through a mock), and how many values it unpacks from what it reads
    out of a parameter (a caller fills that parameter with tuples)."""
    out = []
    for g in sorted(set(old["passes"]) | set(new["passes"])):
        was, now = old["passes"].get(g, set()), new["passes"].get(g, set())
        if was == now or None in was | now:  # *args or **kwargs in a call: cannot tell
            continue
        kw_was, kw_now = {k for s in was for k in s[1]}, {k for s in now for k in s[1]}
        text = "; ".join([f"now passes `{k}` to `{g}`" for k in sorted(kw_now - kw_was)]
                         + [f"no longer passes `{k}` to `{g}`" for k in sorted(kw_was - kw_now)]) or (
            f"no longer calls `{g}`" if not now else f"now calls `{g}`" if not was
            else f"now calls `{g}` with {_n({s[0] for s in now})} positional arguments, not {_n({s[0] for s in was})}")
        out.append({"part": "passes", "name": g, "change": "changed", "text": text, "old": was, "new": now})
    for p in sorted(set(old["unpacks"]) | set(new["unpacks"])):
        was, now = old["unpacks"].get(p, set()), new["unpacks"].get(p, set())
        if was and now and was != now:
            out.append({"part": "unpacks", "name": p, "change": "changed", "old": was, "new": now,
                        "index": old["params"].index(p) if p in old["params"] else None,
                        "text": f"now unpacks what it reads from `{p}` into {_n(now)} values, not {_n(was)}"})
    return out


def reads(old, new):
    """Attributes the function now reads from a parameter that it did not read
    before (`self.x`, `cfg.x`). Kept apart from deps() because nearly every
    body change reads something new: it is named only when a caller passes
    that parameter an object whose attributes it lists in full, without that
    one (see uses), and check.could_brief does not search the base for it."""
    return [{"part": "reads", "name": p, "attr": x, "change": "added", "self": new["self"],
             "index": new["params"].index(p) if p in new["params"] else None, "text": f"now reads `{p}.{x}`"}
            for p in sorted(new["reads"]) for x in sorted(new["reads"][p] - old["reads"].get(p, set()))]


def _built(own):
    """{shape (_bare): source} of what a function whose body nodes are `own`
    returns beyond literals: each returned expression, and for a returned name
    the statements that build it (`out = {}`, `out[k] = v`, `out.append(v)`).
    ponytail: one name deep; `return {"w": packed}` does not follow `packed`."""
    rets = [n.value for n in own if isinstance(n, ast.Return) and n.value is not None and _lit(n.value) is None]
    names = {v.id for v in rets if isinstance(v, ast.Name)}
    root = lambda t: root(t.value) if isinstance(t, (ast.Subscript, ast.Attribute)) else getattr(t, "id", None)
    return {_bare(n): ast.unparse(n) for n in [ast.Return(v) for v in rets] + [n for n in own if (
        isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)) and n.value is not None
        and any(root(t) in names for t in getattr(n, "targets", [getattr(n, "target", None)]))
        or isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
        and root(n.value.func.value) in names)]}


def returned(old, new):
    """The change in what the function returns that diff() does not name (it
    names returned literals only): a returned expression, or a statement that
    builds a returned name, that is new or gone. Never a reason to tell a
    caller on its own: verdict() adds it to the changes of a `changed`
    verdict, which is already told, so the agent hears the whole change to
    that function. Not to a `broken` one, whose call no longer fits and which
    shows both signatures.
    ponytail: at most three statements each way, each cut at 100 characters."""
    was, now = _built(old["own"]), _built(new["own"])
    gained, lost = sorted(now[k] for k in now.keys() - was.keys()), sorted(was[k] for k in was.keys() - now.keys())

    def code(xs):
        return " and ".join(f"`{x if len(x) <= 100 else x[:97] + '...'}`" for x in xs[:3]) + " and more" * (len(xs) > 3)
    text = (f"{code(gained)} where it had {code(lost)}" if gained and lost
            else f"now also {code(gained)}" if gained else f"no longer {code(lost)}")
    return [{"part": "built", "name": "", "change": "changed",
             "text": "changed how it builds what it returns: " + text}] if gained or lost else []


def _calls(tree, leaf):
    """Calls to `leaf`: a name, or a tuple of names (the function's own and what a caller's file imports it as)."""
    names = (leaf,) if isinstance(leaf, str) else leaf
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and _leaf(n.func) in names]


def _for(call, c):
    """Contract `c` as this call binds to it. A first parameter named `self` or `cls` is left out of
    a contract, as for a method; a call by bare name (`f(x)`) is to a plain function, which takes it."""
    return {**c, "params": [c["first"], *c["params"]]} if c.get("first") and isinstance(call.func, ast.Name) else c


def takes(text):
    """How the function with source `text` takes its parameters, as rows for the graph (binds.cypher): read
    from the whole source, else from its header alone, as check.grade() falls back to for a span cut at the
    stored-text limit. Parse only: no verdict here. `first`: the parameter list starts with a `self`/`cls`
    that a call through an attribute fills itself; `pos` counts it. None when neither parses."""
    c = of(text or "") or of(header(text) + "\n    pass\n")
    if not c:
        return None
    full = [c["first"]] * bool(c["first"]) + c["params"]
    kind = lambda p: "keyword" if p in c["kwonly"] else "positional" if p in c["posonly"] else "either"
    return {"first": bool(c["first"]), "vararg": c["vararg"], "varkw": c["kwarg"],
            "params": [{"name": p, "pos": full.index(p) if p in full else None, "required": p not in c["defaults"],
                        "kind": kind(p)} for p in full + c["kwonly"]]}


def made(text, leaf, old_text, plain=False):
    """The calls to `leaf` (a name or a tuple of names) in caller source `text`, as rows for the graph:
    which parameter of the version with source `old_text` each argument lands on, as fits() and shifted()
    bind it (_for). Parse only. A call that does not fit that version is left out, as verdict() leaves it
    out; [] when `text` or `old_text` does not parse. `plain`: the callee is a module-level function."""
    tree, c = _tree(text or ""), of(old_text or "") or of(header(old_text) + "\n    pass\n")
    if tree is None or c is None:
        return []
    if plain and c["first"]:
        c = {**c, "params": [c["first"], *c["params"]], "first": None}
    out = []
    for call in _calls(tree, leaf):
        if not fits(call, c):
            continue
        star = any(isinstance(a, ast.Starred) for a in call.args)
        o = _for(call, c)["params"]
        out.append({"name": _leaf(call.func), "npos": len(call.args), "star": star,
                    "kwstar": any(k.arg is None for k in call.keywords),
                    "fills_first": plain or isinstance(call.func, ast.Name),
                    "line": call.lineno, "col": call.col_offset, "text": ast.unparse(call)[:300],
                    "passes": [] if star else [{"name": p, "pos": i} for i, p in enumerate(o[:len(call.args)])]
                    + [{"name": k.arg, "kw": k.arg} for k in call.keywords if k.arg]})
    return out


def calls(text, leaf):
    """Does source `text` call `leaf`? True when it does not parse: cannot tell."""
    tree = _tree(text)
    return tree is None or bool(_calls(tree, leaf))


def fits(call, c):
    """Does this call still bind to the parameters in contract `c`?"""
    c = _for(call, c)
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return True  # *args / **kwargs at the call site: cannot tell
    given = {k.arg for k in call.keywords}
    if len(call.args) > len(c["params"]) and not c["vararg"]:
        return False
    if not c["kwarg"] and given - set(c["params"]) - set(c["kwonly"]):
        return False
    need = [p for p in c["params"][len(call.args):] + c["kwonly"] if p not in c["defaults"]]
    return all(p in given for p in need)


def shifted(call, old, new):
    """Does a positional argument of this call now land on a different parameter?
    True when a parameter was removed, inserted or reordered under it; a plain
    rename in place is not a shift."""
    if any(isinstance(a, ast.Starred) for a in call.args):
        return False  # cannot tell which positions it fills
    o, w = _for(call, old)["params"], _for(call, new)["params"]
    return any(a != b and (a in w or b in o) for a, b in list(zip(o, w))[:len(call.args)])


ASSERTS = {"assert_called_once_with", "assert_called_with", "assert_any_call"}
FILLS = {"put", "put_nowait", "append", "appendleft", "add"}
# What a helper may build the object it fills from: these keep what is put in them as it is.
CONTAINERS = {"Queue", "SimpleQueue", "LifoQueue", "PriorityQueue", "deque", "list", "set"}


def _shape(call):
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None
    return len(call.args), tuple(sorted(k.arg for k in call.keywords))


def _mock_of(tree, v, g):
    """Does expression `v` (what `.assert_called_once_with` is called on) stand
    for function `g`? By name (`spinup.assert_...` for `spinup`), or as the
    mock a patch call naming `g` set or returned: `monkeypatch.setattr(m, "g", v)`,
    `v = mocker.patch("pkg.g")`, `with patch("pkg.g") as v`."""
    if _leaf(v) == g:
        return True
    if not isinstance(v, ast.Name):
        return False

    def names_g(c):
        return isinstance(c, ast.Call) and any(isinstance(a, ast.Constant) and isinstance(a.value, str)
                                               and (a.value == g or a.value.endswith("." + g)) for a in c.args)
    for n in ast.walk(tree):
        if names_g(n) and any(isinstance(a, ast.Name) and a.id == v.id for a in n.args + [k.value for k in n.keywords]):
            return True
        if isinstance(n, ast.Assign) and names_g(n.value) and any(isinstance(t, ast.Name) and t.id == v.id for t in n.targets):
            return True
        if isinstance(n, ast.withitem) and names_g(n.context_expr) and isinstance(n.optional_vars, ast.Name) \
                and n.optional_vars.id == v.id:
            return True
    return False


def _arg(call, ch):
    """The expression `call` passes for parameter ch["name"], or None. For
    `self`, only the first argument of a call through the class
    (`Worker.shutdown(stub)`); such a call also moves every other argument
    one place right."""
    through_class = (_leaf(call.func.value) or "")[:1].isupper() if isinstance(call.func, ast.Attribute) else False
    if ch["name"] == "self":
        return call.args[0] if through_class and call.args and not isinstance(call.args[0], ast.Starred) else None
    i = ch["index"] if ch["index"] is None or not (ch.get("self") and through_class) else ch["index"] + 1
    return call.args[i] if i is not None and len(call.args) > i and not any(
        isinstance(a, ast.Starred) for a in call.args[:i + 1]) else next(
        (k.value for k in call.keywords if k.arg == ch["name"]), None)


def _attrs(tree, e, defs, leaf, hops=2):
    """The attribute names of the object expression `e` (in function `tree`)
    stands for, when the code lists them in full, else None. Listed in full:
    `SimpleNamespace(a=1, b=2)`; a name assigned one of those once, plus what
    `name.c = ...` sets on it; or a call to a function in `defs` (a helper in
    the caller's file) whose every return is one of those. A name used any
    other way than reading or setting its attributes, passing it to `leaf` or
    returning it (handed to another function, aliased, its __dict__ read) is
    not listed in full."""
    if isinstance(e, ast.Call) and _leaf(e.func) == "SimpleNamespace":
        return None if e.args or any(k.arg is None for k in e.keywords) else {k.arg for k in e.keywords}
    if isinstance(e, ast.Call) and _leaf(e.func) in defs and hops:
        fn = defs[_leaf(e.func)]
        got = [_attrs(fn, r.value, defs, leaf, hops - 1) for r in _own(fn) if isinstance(r, ast.Return)]
        return set().union(*got) if got and None not in got else None
    if not isinstance(e, ast.Name):
        return None
    nodes = list(ast.walk(tree))
    if any(isinstance(n, ast.arg) and n.arg == e.id for n in nodes):
        return None
    bound = [n.value for n in nodes if isinstance(n, ast.Assign) and len(n.targets) == 1
             and isinstance(n.targets[0], ast.Name) and n.targets[0].id == e.id]
    if len(bound) != 1 or sum(isinstance(n, ast.Name) and n.id == e.id and not isinstance(n.ctx, ast.Load) for n in nodes) != 1:
        return None
    ok = {id(n.value) for n in nodes if isinstance(n, (ast.Attribute, ast.Return)) and getattr(n, "attr", "") != "__dict__"} \
        | {id(a) for c in _calls(tree, leaf) for a in c.args + [k.value for k in c.keywords]}
    if any(isinstance(n, ast.Name) and n.id == e.id and isinstance(n.ctx, ast.Load) and id(n) not in ok for n in nodes):
        return None
    have = _attrs(tree, bound[0], defs, leaf, hops)
    return None if have is None else have | {n.attr for n in nodes if isinstance(n, ast.Attribute) and isinstance(
        n.ctx, ast.Store) and isinstance(n.value, ast.Name) and n.value.id == e.id}


def _fed(fn, call):
    """The arguments of `call`, a call to helper `fn`, that `fn` puts as they are
    into the object it returns, else []. Only when the helper's source shows it:
    its one return is its last statement and returns `list(items)`,
    `tuple(items)` or `[*items]` for its `*items`; or returns a name bound once,
    to a list or set literal or a new CONTAINERS object (`queue.Queue()`), and
    used only to put things in (`q.put(x)`, `out.append(x)`), where `x` is
    a parameter, put at the top of the body, or the name of a top-level
    `for x in items` over `*items`, put at the top of that loop (no break or
    continue in it). Neither parameter nor loop name may be bound again. Not
    async, and no decorator but staticmethod or classmethod."""
    if not isinstance(fn, ast.FunctionDef) or any(_leaf(d) not in ("staticmethod", "classmethod") for d in fn.decorator_list) \
            or any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return []
    a, own = fn.args, list(_own(fn))
    pos = [p.arg for p in a.posonlyargs + a.args]
    if pos[:1] in (["self"], ["cls"]) and isinstance(call.func, ast.Attribute):
        pos = pos[1:]
    star = a.vararg.arg if a.vararg else None
    given, rest = dict(zip(pos, call.args)) | {k.arg: k.value for k in call.keywords}, call.args[len(pos):]
    stores = [n.id for n in own if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)]
    rets = [n for n in own if isinstance(n, ast.Return)]
    if rets != fn.body[-1:] or rets[0].value is None or star in stores:
        return []
    r = rets[0].value
    if star and (isinstance(r, ast.Call) and _leaf(r.func) in ("list", "tuple") and len(r.args) == 1 and not r.keywords
                 and isinstance(r.args[0], ast.Name) and r.args[0].id == star
                 or isinstance(r, ast.List) and len(r.elts) == 1 and isinstance(r.elts[0], ast.Starred)
                 and isinstance(r.elts[0].value, ast.Name) and r.elts[0].value.id == star):
        return rest
    made = [n.value for n in own if isinstance(n, ast.Assign) and [getattr(t, "id", None) for t in n.targets] == [r.id]]
    if not isinstance(r, ast.Name) or stores.count(r.id) != 1 or len(made) != 1 or not (
            isinstance(made[0], (ast.List, ast.Set)) or isinstance(made[0], ast.Call) and _leaf(made[0].func) in CONTAINERS):
        return []

    def put(s):  # `r.put(x)` as a statement: the name x, else None
        c = s.value if isinstance(s, ast.Expr) else None
        return c.args[0].id if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr in FILLS \
            and isinstance(c.func.value, ast.Name) and c.func.value.id == r.id and c.args \
            and isinstance(c.args[0], ast.Name) else None
    fills = {id(c.func.value) for c in own if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
             and c.func.attr in FILLS}
    if any(isinstance(n, ast.Name) and n.id == r.id and isinstance(n.ctx, ast.Load) and n is not r and id(n) not in fills
           for n in own):
        return []  # handed on, read from or emptied: cannot tell what it holds
    out = [given[x] for s in fn.body if (x := put(s)) in given and x not in stores]
    for loop in fn.body:
        if isinstance(loop, ast.For) and isinstance(loop.target, ast.Name) and isinstance(loop.iter, ast.Name) \
                and loop.iter.id == star and stores.count(loop.target.id) == 1 \
                and not any(isinstance(n, (ast.Break, ast.Continue)) for s in loop.body for n in ast.walk(s)) \
                and any(put(s) == loop.target.id for s in loop.body):
            out += rest
    return out


def _filled(tree, call, ch, defs=None):
    """Lengths of the tuple literals `call` hands over for parameter ch["name"]:
    in a list or tuple literal passed directly, or put into the variable passed
    (`q.put((a, b))`, `items.append((a, b))`, `items = [(a, b)]`), or passed to
    a helper in `defs` (in the caller's file) that puts them into what it
    returns (`q = make_queue((a, b))`, see _fed)."""
    arg = _arg(call, ch)

    def tuples(e):
        return [len(t.elts) for t in getattr(e, "elts", []) if isinstance(t, ast.Tuple)
                and not any(isinstance(x, ast.Starred) for x in t.elts)]

    def fed(e):  # `make_queue(...)` or `self.make_queue(...)`
        f = getattr(e, "func", None)
        ok = isinstance(f, ast.Name) or isinstance(f, ast.Attribute) and _leaf(f.value) in ("self", "cls")
        return tuples(ast.Tuple(_fed(defs[_leaf(f)], e))) if ok and _leaf(f) in (defs or {}) else []
    if isinstance(arg, (ast.List, ast.Tuple, ast.Set)):
        return tuples(arg)
    if not isinstance(arg, ast.Name):
        return fed(arg)
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                and n.func.value.id == arg.id and n.args:
            out += tuples(ast.Tuple([n.args[0]])) if n.func.attr in FILLS else tuples(n.args[0]) if n.func.attr == "extend" else []
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == arg.id for t in n.targets):
            out += tuples(n.value) if isinstance(n.value, (ast.List, ast.Tuple)) else fed(n.value)
    return out


def uses(tree, leaf, ch, defs=None):
    """Does the caller visibly deal with the part of the contract that changed?
    `defs` ({name: def}) are functions in the caller's file it may build
    arguments with."""
    calls = _calls(tree, leaf)
    if ch["part"] == "reads":  # passes that parameter an object listed in full, without the attribute
        return any(ch["attr"] not in have for c in calls
                   if (have := _attrs(tree, _arg(c, ch), defs or {}, leaf)) is not None)
    if ch["part"] == "generator":
        return bool(calls)
    if ch["part"] == "defaults":  # relies on the default: does not pass the parameter
        return any(ch["name"] not in {k.arg for k in c.keywords} and all(k.arg for k in c.keywords)
                   and not any(isinstance(a, ast.Starred) for a in c.args)
                   and (ch["index"] is None or len(c.args) <= ch["index"]) for c in calls)
    if ch["part"] == "raises":  # catches that error around the call
        for t in (n for n in ast.walk(tree) if isinstance(n, ast.Try)):
            inside = any(c in calls for s in t.body for c in ast.walk(s))
            caught = {_leaf(e) for h in t.handlers if h.type
                      for e in (h.type.elts if isinstance(h.type, ast.Tuple) else [h.type])}
            if inside and ch["name"] in caught:
                return True
        return False
    if ch["part"] == "passes" and calls:  # asserts the old arguments on a mock standing in for that function
        return any(_shape(n) in ch["old"] - ch["new"] for n in ast.walk(tree) if isinstance(n, ast.Call)
                   and _leaf(n.func) in ASSERTS and _mock_of(tree, n.func.value, ch["name"]))
    if ch["part"] == "unpacks":  # fills that parameter with tuples of a length it no longer unpacks
        return any(k in ch["old"] - ch["new"] for c in calls for k in _filled(tree, c, ch, defs))
    nodes = list(ast.walk(tree))
    if ch["part"] == "arity":  # unpacks what a call returns into a number of names it no longer returns
        return any(len(t.elts) in ch["old"] - ch["new"] for n in nodes if isinstance(n, ast.Assign)
                   and (n.value in calls or isinstance(n.value, ast.Await) and n.value.value in calls)
                   for t in n.targets if isinstance(t, (ast.Tuple, ast.List))
                   and not any(isinstance(e, ast.Starred) for e in t.elts))
    if ch["part"] == "async" and ch["change"] == "removed":  # awaits a call
        return any(isinstance(n, ast.Await) and n.value in calls for n in nodes)
    if ch["part"] == "async":
        # Uses what a call returns at once, not awaited: a call as a statement of its own, or what it returns
        # (or a name bound to it once and used only so) read from, iterated or unpacked. A call handed to
        # another function (asyncio.run, create_task, gather), returned, or bound and used any other way: cannot tell.
        used = {id(n.value) for n in nodes if isinstance(n, ast.Subscript) or isinstance(n, ast.Attribute) and n.attr not in CORO} \
            | {id(n.iter) for n in nodes if isinstance(n, (ast.For, ast.comprehension)) and not getattr(n, "is_async", 0)} \
            | {id(n.value) for n in nodes if isinstance(n, ast.Assign) and any(isinstance(t, (ast.Tuple, ast.List)) for t in n.targets)}
        if any(id(c) in used or any(isinstance(n, ast.Expr) and n.value is c for n in nodes) for c in calls):
            return True
        for x in {t.id for n in nodes if isinstance(n, ast.Assign) and n.value in calls for t in n.targets if isinstance(t, ast.Name)}:
            named = [n for n in nodes if isinstance(n, ast.Name) and n.id == x]
            loads = [n for n in named if isinstance(n.ctx, ast.Load)]
            if len(named) - len(loads) == 1 and loads and all(id(n) in used for n in loads):
                return True
        return False
    # returns: the result is compared with that literal, truth-tested, or
    # (for a new None) dereferenced with no None check in sight.
    bound = {t.id for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr))
             and (n.value in calls or isinstance(n.value, ast.Await) and n.value.value in calls)
             for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}

    def result(e):
        return e in calls or (isinstance(e, ast.Name) and e.id in bound)

    deref = False
    for n in ast.walk(tree):
        if isinstance(n, ast.Compare) and any(map(result, [n.left, *n.comparators])) \
                and any(_lit(e) == ch["name"] for e in [n.left, *n.comparators] if isinstance(e, ast.Constant)):
            return True
        if ch["name"] in FALSY and (
                isinstance(n, (ast.If, ast.While, ast.IfExp, ast.Assert)) and result(n.test)
                or isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not) and result(n.operand)
                or isinstance(n, ast.BoolOp) and any(map(result, n.values))):
            return True
        if isinstance(n, (ast.Attribute, ast.Subscript)) and result(n.value):
            deref = True
    return deref and ch["name"] == "None" and ch["change"] == "added"


def verdict(old_text, new_text, callers, leaf, helpers=(), written=None, plain=False, bind=None):
    """(verdict, changes) for a callee that went from old_text to new_text
    (None = removed) under code in `callers` (source texts) that calls `leaf`.
    `helpers` are source texts of functions in the callers' files that they
    call (a test's helper that builds a stub object or fills a queue); they are
    read only for that. `plain`: the callee is a module-level function.
    `bind`: whether a recorded call no longer binds, as the graph answered it
    (binds.cypher, check.bound); None: decided here, from the callers' source.
    `written`: when `callers` is code git's merge produced, the callers as they
    were written against old_text. A call in `callers` that is not one of
    theirs came in from the side that changed the function, written against
    new_text, so a positional argument landing on another parameter than in
    old_text does not count against it; it is broken only if it does not fit.

    broken             removed, or a recorded call no longer fits its parameters,
                       or still fits but a positional argument lands on another one
    changed            contract changed and a caller visibly deals with that part,
                       or a caller visibly depends on a change deps() names
    changed elsewhere  contract changed; no caller visibly touches that part
    touched            body changed, no contract change Premise can name
    unknown            not one parseable function on both sides
    None               only formatting or comments changed
    """
    name = leaf if isinstance(leaf, str) else leaf[0]
    if new_text is None:
        return "broken", [{"part": "removed", "name": name, "change": "removed", "text": "was removed"}]
    old, new = of(old_text), of(new_text)
    if not old or not new:
        return "unknown", []
    if plain:  # a module-level function: a first parameter named `self` or `cls` is an ordinary one (see _for)
        old, new = ({**c, "params": [c["first"], *c["params"]], "first": None} if c["first"] else c for c in (old, new))
    if old["shape"] == new["shape"]:
        return None, []
    trees = [t for t in map(_tree, callers) if t]
    mine = None if written is None else {ast.dump(c) for t in map(_tree, written) if t for c in _calls(t, leaf)}
    if bind if bind is not None else any(not fits(c, new) or shifted(c, old, new) and (mine is None or ast.dump(c) in mine)
                                         for t in trees for c in _calls(t, leaf) if fits(c, old)):
        was, now = set(old["params"] + old["kwonly"]), set(new["params"] + new["kwonly"])
        text = "; ".join([f"no longer takes `{p}`" for p in sorted(was - now)]
                         + [f"now requires `{p}`" for p in sorted(now - was) if p not in new["defaults"]])
        return "broken", [{"part": "params", "name": name, "change": "changed",
                           "text": text or "takes its arguments differently"}]
    if len(trees) < sum(1 for c in callers if c):  # a caller that does not parse: its calls were not read
        return "unknown", []
    changes = diff(old, new)
    found = [n for t in trees + [t for t in map(_tree, helpers) if t] for n in ast.walk(t)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    seen = {}  # a name defined twice, differently, is not followed: cannot tell which one runs
    for n in found:
        seen.setdefault(n.name, set()).add(ast.dump(n))
    defs = {n.name: n for n in found if len(seen[n.name]) == 1}
    hit = [ch for ch in changes + deps(old, new) + reads(old, new) if any(uses(t, leaf, ch, defs) for t in trees)]
    if hit:  # told: also say what changed in what it returns, which no caller is graded on
        return "changed", hit + returned(old, new)
    return ("changed elsewhere", changes) if changes else ("touched", [])


def demo():
    old = "def classify(doc, floor=0.6):\n    if doc.score < floor:\n        raise LowConfidenceError(doc)\n    return doc.label\n"
    new = "def classify(doc, floor=0.6):\n    if doc.score < floor:\n        return None\n    return doc.label\n"
    catches = "def ingest(d):\n    try:\n        label = classify(d)\n    except LowConfidenceError:\n        review(d)\n"
    derefs = "def ingest(d):\n    label = classify(d)\n    return label.upper()\n"
    ignores = "def ingest(d):\n    store(classify(d))\n"
    assert [c["text"] for c in diff(of(old), of(new))] == ["can now return None", "no longer raises LowConfidenceError"]
    assert verdict(old, new, [catches], "classify")[0] == "changed"
    assert verdict(old, new, [derefs], "classify")[0] == "changed"
    assert verdict(old, new, [ignores], "classify")[0] == "changed elsewhere"
    assert verdict(old, None, [ignores], "classify")[0] == "broken"
    # formatting and comments only: silent
    assert verdict(old, old.replace("floor=0.6", "floor = 0.6").replace("doc.label", "doc.label  # tuned"), [catches], "classify") == (None, [])
    # body changed, nothing nameable
    assert verdict(old, old.replace("doc.label", "doc.label.strip()"), [catches], "classify")[0] == "touched"
    # default changed: only a caller that leaves it out relies on it
    d = old.replace("0.6", "0.3")
    assert verdict(old, d, [ignores], "classify")[0] == "changed"
    assert verdict(old, d, ["def f(d):\n    classify(d, 0.5)\n"], "classify")[0] == "changed elsewhere"
    # new required parameter: the old call no longer binds
    v, ch = verdict(old, old.replace("doc, floor=0.6", "doc, queue, floor=0.6"), [ignores], "classify")
    assert (v, ch[0]["text"]) == ("broken", "now requires `queue`")
    # removed parameter that a call still passes (vllm #65542 against #63711)
    v, ch = verdict(old, old.replace("doc, floor=0.6", "doc"), ["def f(d):\n    classify(d, floor=0.5)\n"], "classify")
    assert (v, ch[0]["text"]) == ("broken", "no longer takes `floor`")
    # found by a live run: the call still binds, but its 4th argument now lands on group_size
    was, now = "def cw(b, w, s, dtype, group=128):\n    return b\n", "def cw(b, w, s, group=128):\n    return b\n"
    v, ch = verdict(was, now, ["def f(l):\n    cw('cpu', l, 1, 'bf16')\n"], "cw")
    assert (v, ch[0]["text"]) == ("broken", "no longer takes `dtype`")
    assert verdict(was, now, ["def f(l):\n    cw('cpu', l, 1, dtype='bf16')\n"], "cw")[0] == "broken"
    assert verdict(was, was.replace("dtype", "kind"), ["def f(l):\n    cw('cpu', l, 1, 'bf16')\n"], "cw")[0] != "broken"  # renamed in place
    # In git's merge (vllm #63711): a call written against the new version by the side that changed cw(), and
    # merged in, fits it; that its 4th argument lands elsewhere than in the old version does not count.
    merged, mine = "def f(l):\n    cw('cpu', l, 1, 64)\n", "def f(l):\n    cw('cpu', l, 1, 'bf16', 64)\n    log(l)\n"
    assert verdict(was, now, [merged], "cw")[0] == "broken"
    assert verdict(was, now, [merged], "cw", written=[mine])[0] == "touched"
    assert verdict(was, now, [merged], "cw", written=[merged])[0] == "broken"  # this side's own call shifts
    # new optional parameter: still binds
    assert verdict(old, old.replace("floor=0.6", "floor=0.6, queue=None"), [ignores], "classify")[0] == "touched"
    # found on a real PR: None moved out of a conditional expression; nothing changed
    assert verdict("def f(p):\n    return p.read() if p.ok else None\n",
                   "def f(p):\n    if not p.ok:\n        return None\n    return p.read()\n", [derefs], "f")[0] == "touched"
    # found on jentic #1746: a bare `await f()` statement crashed the grading of return changes
    assert verdict(old, new, ["async def ingest(d):\n    await classify(d)\n"], "classify")[0] == "changed elsewhere"
    # NeMo RL #3668 against #3391: setup now passes `tokenizer` to the function a test mocks and asserts on
    was = "def setup(cfg, tok):\n    actor = spinup(env=cfg.env, name=cfg.name)\n    return actor\n"
    now = was.replace("name=cfg.name)", "name=cfg.name, tokenizer=tok)")
    mocked = "def test_setup(monkeypatch):\n    gym = MagicMock()\n    monkeypatch.setattr(mod, 'spinup', gym)\n    setup(cfg, tok)\n    gym.assert_called_once_with(env=cfg.env, name=cfg.name)\n"
    v, ch = verdict(was, now, [mocked], "setup")
    assert (v, [c["text"] for c in ch]) == ("changed", ["now passes `tokenizer` to `spinup`"])
    assert verdict(was, now, ["def t():\n    with patch('pkg.mod.spinup') as m:\n        setup(1, 2)\n    m.assert_called_with(env=1, name=2)\n"], "setup")[0] == "changed"
    assert verdict(was, now, [mocked.replace("name=cfg.name)", "name=cfg.name, tokenizer=tok)")], "setup")[0] == "touched"  # asserts the new call
    assert verdict(was, now, [mocked.replace("gym.assert", "other.assert")], "setup")[0] == "touched"  # a mock of something else
    assert verdict(was, now, ["def f(c):\n    return setup(c, None)\n"], "setup")[0] == "touched"  # no mock: nothing to tell
    # LitServe #730 against #758: prefill unpacks 5 values from its queue; the test still puts 4-tuples in it
    was = "async def prefill(self, pending, api, q):\n    request = await asyncio.to_thread(self.get_request, q)\n    rid, uid, ts, x = request\n    return pending\n"
    now = was.replace("ts, x =", "ts, x, _ =")
    fills = "async def test(t):\n    q = Queue()\n    q.put((0, 'u', 1.0, 'Hello'))\n    await loop.prefill([], api, q)\n"
    v, ch = verdict(was, now, [fills], "prefill")
    assert (v, [c["text"] for c in ch]) == ("changed", ["now unpacks what it reads from `q` into 5 values, not 4"])
    assert verdict(was, now, [fills.replace("'Hello')", "'Hello', {})")], "prefill")[0] == "touched"
    assert verdict(was, now, ["async def f(q):\n    await loop.prefill([], api, q=q)\n"], "prefill")[0] == "touched"
    assert verdict(was, now, ["def f(api):\n    loop.prefill([(0, 'u', 1.0, 'x')], api, [])\n"], "prefill")[0] == "touched"  # 4-tuples, other parameter
    # Live run (bench/results/live-contract/unpacks): drain() unpacks 3 values and now returns pairs. The
    # notice for the unpacking also names the change in what it returns; that change alone tells no one.
    was = ("def drain(q):\n    results = {}\n    while not q.empty():\n        job_id, payload = q.get()\n"
           "        results[job_id] = run(payload)\n    return results\n")
    now = was.replace("payload = q.get()\n", "payload, queued_at = q.get()\n        waited = time.time() - queued_at\n") \
        .replace("= run(payload)", "= (run(payload), waited)")
    test = "def test_two_jobs(self):\n    q = Queue()\n    q.put((1, 'a'))\n    self.assertEqual(drain(q), {1: 'A'})\n"
    v, ch = verdict(was, now, [test], "drain")
    assert (v, [c["text"] for c in ch]) == ("changed", [
        "now unpacks what it reads from `q` into 3 values, not 2",
        "changed how it builds what it returns: `results[job_id] = (run(payload), waited)` where it had "
        "`results[job_id] = run(payload)`"]), ch
    assert verdict(was, was.replace("= run(payload)", "= (run(payload), 0)"), [test], "drain")[0] == "touched"
    # Second live run (bench/results/live-contract/second-run/unpacks): the test fills the queue through a
    # helper in its own file, which puts each of its arguments on the queue it returns.
    helper = "def make_queue(*items):\n    q = queue.Queue()\n    for item in items:\n        q.put(item)\n    return q\n"
    test = "def test_two(self):\n    q = make_queue((1, 'a'), (2, 'b'))\n    self.assertEqual(drain(q), {1: 'A', 2: 'B'})\n"
    v, ch = verdict(was, now, [test], "drain", [helper])
    assert (v, [c["text"] for c in ch][:1]) == ("changed", ["now unpacks what it reads from `q` into 3 values, not 2"]), ch
    assert verdict(was, now, [test.replace("'a')", "'a', 0.0)").replace("'b')", "'b', 0.0)")], "drain", [helper])[0] == "touched"
    assert verdict(was, now, [test], "drain")[0] == "touched"  # the helper is not in the file
    assert verdict(was, now, [test], "drain", [helper, helper.replace("q.put(item)", "q.put(item[0])")])[0] == "touched"  # two of them
    for other in ("def make_queue(*items):\n    q = queue.Queue()\n    return q\n",  # puts nothing
                  helper.replace("q.put(item)", "q.put((item, 0))"),  # puts something else
                  helper.replace("q.put(item)", "q.put(item)\n        q.get()"),  # takes them off again
                  helper.replace("    return q", "    q = queue.Queue()\n    return q"),  # returns another queue
                  helper.replace("queue.Queue()", "JobQueue()"),  # its own put() could store something else
                  helper.replace("def make", "@fixture\ndef make")):  # a decorator could return anything
        assert verdict(was, now, [test], "drain", [other])[0] == "touched", other
    for other, call in (("def make_queue(job):\n    q = queue.Queue()\n    q.put(job)\n    return q\n", "make_queue((1, 'a'))"),
                        ("def make_queue(*jobs):\n    return list(jobs)\n", "make_queue((1, 'a'))"),
                        ("def make_queue(*jobs):\n    return [*jobs]\n", "make_queue((1, 'a'))")):
        assert verdict(was, now, [f"def t():\n    assert drain({call}) == {{1: 'A'}}\n"], "drain", [other])[0] == "changed", other
    # cosmos-rl #707 against #709: shutdown now calls self.release_packers(); the
    # test calls it through the class on a SimpleNamespace built by a helper, without one
    was = "def shutdown(self):\n    self.signal.set()\n    self.unregister()\n"
    now = was.replace("    self.signal", "    self.release_packers()\n    self.signal")
    helper = "@staticmethod\ndef _worker(order):\n    return SimpleNamespace(signal=Event(), unregister=lambda: order.append('u'))\n"
    test = "def test_order(self):\n    order = []\n    worker = self._worker(order)\n    Worker.shutdown(worker)\n    assert order == ['u']\n"
    v, ch = verdict(was, now, [test], "shutdown", [helper])
    assert (v, [c["text"] for c in ch]) == ("changed", ["now reads `self.release_packers`"])
    assert verdict(was, now, [test], "shutdown")[0] == "touched"  # the helper is not read
    assert verdict(was, now, [test], "shutdown", [helper.replace("signal=", "release_packers=print, signal=")])[0] == "touched"
    assert verdict(was, now, [test.replace("    Worker.", "    worker.release_packers = print\n    Worker.")], "shutdown", [helper])[0] == "touched"
    assert verdict(was, now, [test.replace("    Worker.", "    configure(worker)\n    Worker.")], "shutdown", [helper])[0] == "touched"  # handed on: could gain it
    assert verdict(was, now, [test.replace("self._worker(order)", "MagicMock()")], "shutdown", [helper])[0] == "touched"
    assert verdict(was, now, [test.replace("self._worker(order)", "SimpleNamespace(signal=Event(), unregister=print)")], "shutdown")[0] == "changed"
    assert verdict(was, now, ["def f(w):\n    w.shutdown()\n"], "shutdown")[0] == "touched"  # a real object
    assert verdict(was, was.replace("    self.signal", "    if hasattr(self, 'release_packers'):\n        self.release_packers()\n    self.signal"),
                   [test], "shutdown", [helper])[0] == "touched"
    assert verdict(was, was.replace("    self.signal", "    try:\n        self.release_packers()\n    except Exception:\n        pass\n    self.signal"),
                   [test], "shutdown", [helper])[0] == "touched"
    # any parameter, not only self; a method called through the class moves the others one place
    was, now = "def run(self, cfg):\n    return cfg.a\n", "def run(self, cfg):\n    return cfg.a + cfg.b\n"
    assert verdict(was, now, ["def t():\n    Job.run(job, SimpleNamespace(a=1))\n"], "run")[0] == "changed"
    assert verdict(was, now, ["def t(job):\n    job.run(SimpleNamespace(a=1))\n"], "run")[0] == "changed"
    assert verdict(was, now, ["def t(job):\n    job.run(cfg=SimpleNamespace(a=1, b=2))\n"], "run")[0] == "touched"
    assert verdict("class A:\n    pass\n", "class A:\n    x = 1\n", [], "A")[0] == "unknown"
    # a module-level function whose first parameter is named `cls`, called through its module
    o, n, g = "def f(cls, x):\n    return x\n", "def f(cls):\n    return 1\n", ["def g():\n    return m.f(C, 1)\n"]
    assert verdict(o, n, g, "f", plain=True)[0] == "broken" and verdict(o, n, g, "f")[0] != "broken"
    # A dataclass is called through the __init__ its fields make: a ClassVar, a field(init=False) and
    # what follows KW_ONLY are left out of the positional parameters
    dc = ("@dataclass\nclass Order:\n    id: int\n    total: float\n    note: str = ''\n    tags: list = field(default_factory=list)\n"
          "    n: ClassVar[int] = 0\n    seen: bool = field(init=False)\n    _: KW_ONLY\n    who: str = 'me'\n")
    c = of(dc)
    assert (c["params"], c["kwonly"], c["defaults"]) == (["id", "total", "note", "tags"], ["who"], {"note": "''", "tags": "list()", "who": "'me'"})
    v, ch = verdict(dc, dc.replace("    total: float\n", ""), ["def f():\n    return Order(id=1, total=5)\n"], "Order")
    assert (v, [c["text"] for c in ch]) == ("broken", ["no longer takes `total`"])
    v, ch = verdict(dc, dc.replace("    note:", "    currency: str\n    note:"), ["def f():\n    return Order(1, 5)\n"], "Order")
    assert (v, [c["text"] for c in ch]) == ("broken", ["now requires `currency`"])
    assert verdict(dc, dc.replace("@dataclass", "@dataclasses.dataclass(kw_only=True)"), ["def f():\n    return Order(1, 5)\n"], "Order")[0] == "broken"
    assert verdict(dc, dc.replace("    who", "    currency: str = field(default='EUR')\n    who"), ["def f():\n    return Order(1, 5)\n"], "Order")[0] == "touched"
    assert verdict(dc, dc.replace("    n: ClassVar", "    m: ClassVar[int]\n    late: int = field(init=False)\n    n: ClassVar"),
                   ["def f():\n    return Order(1, 5)\n"], "Order")[0] == "touched"
    assert verdict(dc, dc.replace("    who", "    total: float\n    who").replace("    total: float\n    note", "    note"),
                   ["def f():\n    return Order(id=1, total=5)\n"], "Order")[0] == "touched"  # total now keyword-only: still fits
    inherits = dc.replace("class Order:", "class Order(Base):")  # Base's fields come first: cannot tell
    assert verdict(inherits, inherits.replace("    total: float\n", ""), ["def f():\n    return Order(id=1, total=5)\n"], "Order")[0] == "unknown"
    assert of(dc.replace("@dataclass", "@dataclass(init=False)")) is None and of("@dataclass\nclass A:\n    x: int = 0\n    y: int\n") is None
    nt = "class Point(NamedTuple):\n    x: int\n    y: int = 0\n"
    assert verdict(nt, nt.replace("    y: int = 0\n", ""), ["def f():\n    return Point(1, y=2)\n"], "Point")[0] == "broken"
    # def to async def: a call that is not awaited now gets a coroutine
    was, now = "def load(p):\n    data = read(p)\n    return parse(data)\n", "async def load(p):\n    data = await aread(p)\n    return parse(data)\n"
    v, ch = verdict(was, now, ["def f(p):\n    load(p)\n"], "load")
    assert (v, [c["text"] for c in ch]) == ("changed", ["is now `async def`: a call must be awaited"]), ch
    assert verdict(was, now, ["def f(p):\n    cfg = load(p)\n    return cfg.x + cfg.y\n"], "load")[0] == "changed"
    assert verdict(was, now, ["def f(p):\n    for k in load(p)['keys']:\n        print(k)\n"], "load")[0] == "changed"
    for fine in ("async def f(p):\n    return (await load(p))['x']\n",
                 "def f(p):\n    return asyncio.run(load(p))\n",
                 "async def f(p):\n    t = asyncio.create_task(load(p))\n    return await t\n",
                 "def f(p):\n    x = load(p)\n    print(x.y)\n    return x\n",  # handed back too: cannot tell
                 "def f(p):\n    c = load(p)\n    c.close()\n"):
        assert verdict(was, now, [fine], "load")[0] == "changed elsewhere", fine
    v, ch = verdict(now, was, ["async def f(p):\n    return await load(p)\n"], "load")
    assert (v, [c["text"] for c in ch]) == ("changed", ["is no longer `async def`: a call must not be awaited"]), ch
    assert verdict(now, was, ["def f(p):\n    return load(p)\n"], "load")[0] == "changed elsewhere"
    awaits = ["async def f():\n    return await load()\n"]
    assert verdict("async def load():\n    return await self._aload()\n", "def load():\n    return self._aload()\n", awaits, "load")[0] == "touched"
    assert verdict("async def load():\n    return 1\n", "@cache\ndef load():\n    return 1\n", awaits, "load")[0] == "touched"
    assert verdict("async def load():\n    return 1\n", "def load() -> Awaitable[int]:\n    return 1\n", awaits, "load")[0] == "touched"
    assert verdict("def load():\n    yield 1\n", "async def load():\n    yield 1\n", ["def f():\n    load()\n"], "load")[0] == "touched"
    # how many values it returns, against a caller that unpacks them
    was = "def split(s):\n    if not s:\n        return None, None\n    return s[0], s[1:]\n"
    now = was.replace("None, None", "None, None, 0").replace("s[1:]\n", "s[1:], len(s)\n")
    v, ch = verdict(was, now, ["def f(s):\n    head, rest = split(s)\n"], "split")
    assert (v, [c["text"] for c in ch][:1]) == ("changed", ["now returns 3 values, not 2"]), ch
    assert verdict(was, now, ["async def f(s):\n    head, rest = await split(s)\n"], "split")[0] == "changed"
    for fine in ("def f(s):\n    head, *rest = split(s)\n", "def f(s):\n    r = split(s)\n    return r[0]\n",
                 "def f(s):\n    a, b, n = split(s)\n"):
        assert verdict(was, now, [fine], "split")[0] == "changed elsewhere", fine
    assert "arity" not in [c["part"] for c in diff(of(was), of(now.replace("return None, None, 0", "return None")))]  # not all tuples
    assert of("def f(x):\n    return (*x, 1)\n")["arity"] is None and of("def f(x):\n    yield 1\n    return 1, 2\n")["arity"] is None
    assert header("@cache\nasync def f(\n    a,  # first\n    b=(1, 2),\n) -> int:\n    return a\n") == "async def f(a, b=(1, 2)) -> int:"
    print("contract checks passed")


if __name__ == "__main__":
    demo()
