"""A function's contract: what a parser can read about its results.

Returned literals, raised error names, parameter defaults and the parameter
list. This is not behaviour. An unchanged contract never means the function
behaves the same; Premise only reports changes it can name.

    python -m premise.contract      runs the self-check
"""
import ast
import textwrap

NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
FALSY = {"None", "False", "True", "0", "''", "[]", "{}", "()"}  # literals a truth test tells apart


def _tree(text):
    try:
        return ast.parse(textwrap.dedent(text))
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


def of(text):
    """Contract of the function whose source is `text`, or None if it is not
    one parseable function (a class, a module body, a truncated span).
    ponytail: explicit returns only; falling off the end is not counted as
    returning None, and a raise caught inside the same function still counts."""
    tree = _tree(text)
    fn = tree.body[0] if tree and tree.body else None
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
    if pos[:1] in (["self"], ["cls"]):
        pos = pos[1:]
    return {"returns": sorted(returns), "raises": sorted(raises), "defaults": defaults,
            "params": pos, "kwonly": [p.arg for p in a.kwonlyargs],
            "vararg": bool(a.vararg), "kwarg": bool(a.kwarg), "generator": gen,
            "passes": passes, "unpacks": unpacks,
            "shape": ast.dump(fn)}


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


def _calls(tree, leaf):
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and _leaf(n.func) == leaf]


def calls(text, leaf):
    """Does source `text` call `leaf`? True when it does not parse: cannot tell."""
    tree = _tree(text)
    return tree is None or bool(_calls(tree, leaf))


def fits(call, c):
    """Does this call still bind to the parameters in contract `c`?"""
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
    o, w = old["params"], new["params"]
    return any(a != b and (a in w or b in o) for a, b in list(zip(o, w))[:len(call.args)])


ASSERTS = {"assert_called_once_with", "assert_called_with", "assert_any_call"}
FILLS = {"put", "put_nowait", "append", "appendleft", "add"}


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


def _filled(tree, call, ch):
    """Lengths of the tuple literals `call` hands over for parameter ch["name"]:
    in a list or tuple literal passed directly, or put into the variable passed
    (`q.put((a, b))`, `items.append((a, b))`, `items = [(a, b)]`)."""
    i = ch["index"]
    arg = call.args[i] if i is not None and len(call.args) > i and not any(
        isinstance(a, ast.Starred) for a in call.args[:i + 1]) else next(
        (k.value for k in call.keywords if k.arg == ch["name"]), None)

    def tuples(e):
        return [len(t.elts) for t in getattr(e, "elts", []) if isinstance(t, ast.Tuple)
                and not any(isinstance(x, ast.Starred) for x in t.elts)]
    if isinstance(arg, (ast.List, ast.Tuple, ast.Set)):
        return tuples(arg)
    if not isinstance(arg, ast.Name):
        return []
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                and n.func.value.id == arg.id and n.args:
            out += tuples(ast.Tuple([n.args[0]])) if n.func.attr in FILLS else tuples(n.args[0]) if n.func.attr == "extend" else []
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == arg.id for t in n.targets):
            out += tuples(n.value) if isinstance(n.value, (ast.List, ast.Tuple)) else []
    return out


def uses(tree, leaf, ch):
    """Does the caller visibly deal with the part of the contract that changed?"""
    calls = _calls(tree, leaf)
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
        return any(k in ch["old"] - ch["new"] for c in calls for k in _filled(tree, c, ch))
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


def verdict(old_text, new_text, callers, leaf):
    """(verdict, changes) for a callee that went from old_text to new_text
    (None = removed) under code in `callers` (source texts) that calls `leaf`.

    broken             removed, or a recorded call no longer fits its parameters,
                       or still fits but a positional argument lands on another one
    changed            contract changed and a caller visibly deals with that part,
                       or a caller visibly depends on a change deps() names
    changed elsewhere  contract changed; no caller visibly touches that part
    touched            body changed, no contract change Premise can name
    unknown            not one parseable function on both sides
    None               only formatting or comments changed
    """
    if new_text is None:
        return "broken", [{"part": "removed", "name": leaf, "change": "removed", "text": "was removed"}]
    old, new = of(old_text), of(new_text)
    if not old or not new:
        return "unknown", []
    if old["shape"] == new["shape"]:
        return None, []
    trees = [t for t in map(_tree, callers) if t]
    if any(not fits(c, new) or shifted(c, old, new) for t in trees for c in _calls(t, leaf) if fits(c, old)):
        was, now = set(old["params"] + old["kwonly"]), set(new["params"] + new["kwonly"])
        text = "; ".join([f"no longer takes `{p}`" for p in sorted(was - now)]
                         + [f"now requires `{p}`" for p in sorted(now - was) if p not in new["defaults"]])
        return "broken", [{"part": "params", "name": leaf, "change": "changed",
                           "text": text or "takes its arguments differently"}]
    changes = diff(old, new)
    hit = [ch for ch in changes + deps(old, new) if any(uses(t, leaf, ch) for t in trees)]
    if hit:
        return "changed", hit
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
    assert verdict("class A:\n    pass\n", "class A:\n    x = 1\n", [], "A")[0] == "unknown"
    assert header("@cache\nasync def f(\n    a,  # first\n    b=(1, 2),\n) -> int:\n    return a\n") == "async def f(a, b=(1, 2)) -> int:"
    print("contract checks passed")


if __name__ == "__main__":
    demo()
