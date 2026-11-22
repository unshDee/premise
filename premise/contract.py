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
    for n in _own(fn):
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
    a = fn.args
    pos = [p.arg for p in a.posonlyargs + a.args]
    defaults = dict(zip(pos[len(pos) - len(a.defaults):], map(ast.unparse, a.defaults)))
    defaults.update({p.arg: ast.unparse(d) for p, d in zip(a.kwonlyargs, a.kw_defaults) if d})
    if pos[:1] in (["self"], ["cls"]):
        pos = pos[1:]
    return {"returns": sorted(returns), "raises": sorted(raises), "defaults": defaults,
            "params": pos, "kwonly": [p.arg for p in a.kwonlyargs],
            "vararg": bool(a.vararg), "kwarg": bool(a.kwarg), "generator": gen,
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
    # returns: the result is compared with that literal, truth-tested, or
    # (for a new None) dereferenced with no None check in sight.
    bound = {t.id for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr))
             and getattr(n, "value", None) in calls or isinstance(getattr(n, "value", None), ast.Await)
             and n.value.value in calls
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
    changed            contract changed and a caller visibly deals with that part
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
    if not changes:
        return "touched", []
    hit = [ch for ch in changes if any(uses(t, leaf, ch) for t in trees)]
    return ("changed", hit) if hit else ("changed elsewhere", changes)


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
    assert verdict("class A:\n    pass\n", "class A:\n    x = 1\n", [], "A")[0] == "unknown"
    assert header("@cache\nasync def f(\n    a,  # first\n    b=(1, 2),\n) -> int:\n    return a\n") == "async def f(a, b=(1, 2)) -> int:"
    print("contract checks passed")


if __name__ == "__main__":
    demo()
