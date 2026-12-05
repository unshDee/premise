"""premise check --tests "<pytest command>": a change in what a function does.

A call can still fit a function whose behaviour the other side changed, and no
comparison of signatures sees that. A test does. `select()` stores which
function calls which in the code git's merge produces, and one path query
(REACH) picks the tests that reach, through up to four calls, a function the
base changed and also code the branch changed (or the other way round): only
such a test can pass on each side and fail after the merge. `run()` runs those
tests in the merged code and runs each failing one again on each side alone. A
test that fails only in the merged code is a finding, stored as a FAILS edge
from the test's version to the changed version it reaches.

    python -m premise.tests     self-check on a throwaway repository (needs uv, for pytest)

ponytail: pytest only (node ids, and the FAILED/ERROR summary lines). The
command runs in a plain copy of each tree with that copy first on PYTHONPATH;
a package that must be built or installed to import is not handled. A test
that reaches the changed function only through a fixture or a callback is not
picked: there is no call to follow.
"""
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import recorder

HOPS, ROUNDS, FILES, TESTS, TIMEOUT = 4, 3, 300, 200, 1800
# Tests of the merged code ($ref) that reach a changed version through 1..HOPS calls.
REACH = """
MATCH (:Ref {name: $ref})-[:HAS]->(t:SymbolVersion) WHERE t.leaf STARTS WITH 'test'
MATCH (t) (()-[:CALLS]->(m:SymbolVersion)){1,%d} (c:SymbolVersion)
WHERE c.key IN $changed
RETURN t.key AS test, t.path AS file, t.name AS name, c.key AS callee, c.path + '#' + c.name AS symbol,
       [x IN m | x.key] AS chain, [x IN m | x.name] AS through
""" % HOPS
RESET = "MERGE (r:Ref {name: $name}) SET r.commit = $commit, r.ts = $ts WITH r OPTIONAL MATCH (r)-[h:HAS]->() DELETE h"
HAS = "MATCH (r:Ref {name: $name}) WITH r " + recorder.UPSERT + " MERGE (r)-[:HAS]->(v)"
FAIL = """
MATCH (t:SymbolVersion {key: $test}), (c:SymbolVersion {key: $callee})
MERGE (t)-[x:FAILS {branch: $branch}]->(c) ON CREATE SET x.ts = $ts
SET x.message = $message
RETURN x.told AS told
"""
PASSED = "MATCH (t:SymbolVersion)-[x:FAILS {branch: $branch}]->() WHERE NOT t.key IN $failing DELETE x"
TOLD = "MATCH (t:SymbolVersion)-[x:FAILS {branch: $branch}]->() WHERE t.key IN $tests SET x.told = $ts"


def is_test(path):
    name = Path(path).name
    return name.startswith("test_") or name.endswith("_test.py")


def select(conn, root, show, ref, fork, sides, tree):
    """Tests to run: [{id, key, file, name, reaches: [{symbol, key, side, through}]}], and whether the search was cut.

    `sides` is {"base": commit, "branch": commit or tree}; `tree` is git's merge of the two.
    A version in the merged tree that is not at the fork was changed by the side
    that holds the same version (both, if neither does: git combined their edits).
    """
    def out(*args):
        r = subprocess.run(["git", *args], cwd=root, capture_output=True)
        return [x for x in r.stdout.decode().split("\0") if x] if r.returncode == 0 else []

    def parse(at, f):
        return recorder.parse(show(at, f), ".py", f)

    changed, files = {}, {}  # merged version key -> (entry, {side}); file -> sides that changed it
    for side, at in sides.items():
        for f in out("diff", "--name-only", "-z", "--diff-filter=AM", fork, at, "--", "*.py"):
            files.setdefault(f, []).append(side)
    for f, who in files.items():
        was = {e["vkey"] for e in parse(fork, f)[0]}
        held = {side: {e["vkey"] for e in parse(sides[side], f)[0]} for side in who}
        new = [e for e in parse(tree, f)[0] if e["kind"] == "symbol" and e["name"] != "<module>" and e["vkey"] not in was]
        for e in new:
            # A class's span changes with any of its methods: the method is the changed function.
            # A function that holds a changed nested def or class is itself changed: tests call it, not what is inside.
            if not re.match(r"(\s*@.*\n)*\s*class\b", e["text"]) or not any(x["name"].startswith(e["name"] + ".") for x in new):
                changed[e["vkey"]] = (e, {side for side in who if e["vkey"] in held[side]} or set(who))
    if len({s for _, who in changed.values() for s in who}) < 2:
        return [], False  # one side changed no function: no test can depend on both

    # Which version calls which, in the merged tree: files that name a changed function, then files
    # that name a function found calling one, ROUNDS times. Only spans that call one of those names
    # are resolved, and only versions on a call are stored.
    paths = {str(root / x) for x in out("ls-tree", "-r", "-z", "--name-only", tree)}
    names, reached = {e["leaf"] for e, _ in changed.values()}, set(changed)
    methods = {}  # leaf -> changed versions that are methods, outside the tests
    for k, (c, _) in changed.items():
        if "." in c["name"] and not is_test(c["path"]) and not c["leaf"].startswith("__"):
            methods.setdefault(c["leaf"], []).append(k)
    seen, parsed, pairs, syms, cut = set(), {}, [], {k: e for k, (e, _) in changed.items()}, False
    for _ in range(ROUNDS):
        hits = sorted({x.partition(":")[2] for x in out("grep", "-lzwF", *[a for n in sorted(names) for a in ("-e", n)],
                                                        tree, "--", "*.py")} - seen, key=lambda f: (not is_test(f), f))
        cut = cut or len(seen) + len(hits) > FILES
        hits = hits[:FILES - len(seen)]
        seen.update(hits)
        found = []
        for f in hits:
            here, imports = parse(tree, f)
            callers = [e for e in here if any(c.rsplit(".", 1)[-1] in names for c in e["calls"])]
            targets, _, got = recorder.resolve_calls(
                callers, here, imports, root / f, root, read=lambda p: show(tree, p.relative_to(root)),
                is_file=lambda p: str(p) in paths, cache=parsed)
            got = [p for p in got if p["callee"] in reached]
            # A method called on an object whose class is not known here: matched to a changed method by name.
            # ponytail: every changed method of that name matches; this only adds tests to run.
            leaf = {**{t["vkey"]: t["leaf"] for t in targets}, **{k: c["leaf"] for k, (c, _) in changed.items()}}
            for e in callers:
                dotted = {r.rsplit(".", 1)[-1] for r in e["calls"] if "." in r} & set(methods)
                resolved = {leaf.get(p["callee"]) for p in got if p["caller"] == e["vkey"]}
                got += [{"caller": e["vkey"], "callee": k} for n in dotted - resolved for k in methods[n] if k != e["vkey"]]
            pairs += got
            syms.update({t["vkey"]: t for t in targets}, **{e["vkey"]: e for e in callers})
            found += [e for e in callers if e["vkey"] in {p["caller"] for p in got}]
        reached |= {e["vkey"] for e in found}
        names = {e["leaf"] for e in found if not e["leaf"].startswith(("test", "<"))} - names
        if not names:
            break
    on_call = {k for p in pairs for k in p.values()}
    conn.execute(RESET, {"name": ref, "commit": tree, "ts": time.time_ns()})
    conn.execute(HAS, {"name": ref, "syms": [e for k, e in syms.items() if k in on_call]})
    conn.execute(recorder.CALLS, {"pairs": pairs})

    heirs = {}  # class name -> [(test file, class in it that lists that class as a base)]

    def inherited(cls):
        # ponytail: direct subclasses only, matched by the base's bare name; a suite inherited through two classes is not found.
        if cls not in heirs:
            heirs[cls] = [(x.partition(":")[2], e["name"])
                          for x in out("grep", "-lzE", rf"class +[A-Za-z0-9_]+\(.*{cls}", tree, "--", "*.py") if is_test(x.partition(":")[2])
                          for e in parse(tree, x.partition(":")[2])[0]
                          if "." not in e["name"] and re.match(rf"class +\w+\([^)]*\b{cls}\b", e.get("text") or "")]
        return heirs[cls]

    tests = {}
    for r in conn.execute(REACH, {"ref": ref, "changed": list(changed)}):
        if not set(r["chain"]) <= on_call:  # a path through a version from another tree
            continue
        cls, _, method = r["name"].rpartition(".")
        # pytest runs a test method once in each test class that inherits it, under that class's id.
        where = [(r["file"], r["name"])] * is_test(r["file"]) + [(f, f"{c}.{method}") for f, c in (inherited(cls) if cls else [])]
        for f, name in where:
            i = "::".join([f, *name.split(".")])
            t = tests.setdefault(i, {"key": r["test"], "file": r["file"], "name": r["name"], "reaches": {}, "id": i,
                                     "in": (f, name.rpartition(".")[0])})
            best = t["reaches"].get(r["callee"])
            if not best or len(r["through"]) - 1 < len(best["through"]):
                t["reaches"][r["callee"]] = {"symbol": r["symbol"], "key": r["callee"], "through": r["through"][:-1],
                                             "side": sorted(changed[r["callee"]][1])}
    picked = []
    for t in sorted(tests.values(), key=lambda t: t["id"]):
        t["reaches"] = list(t["reaches"].values())
        both = {s for x in t["reaches"] for s in x["side"]} | (changed[t["key"]][1] if t["key"] in changed else set())
        if len(both) > 1:
            picked.append(t)
    return picked[:TESTS], cut or len(picked) > TESTS


def pytest(command, cwd, ids):
    """{failing id: message} for running `command` on the test `ids` in the checked-out tree `cwd`."""
    r = subprocess.run([*shlex.split(command), *ids, "-q", "-rfE", "--tb=no", "--color=no", "-p", "no:cacheprovider"],
                       cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": os.pathsep.join(
                           [str(cwd), str(cwd / "src"), *filter(None, [os.environ.get("PYTHONPATH")])])})
    bad = {}
    for line in r.stdout.splitlines():
        if line.startswith(("FAILED ", "ERROR ")):
            where, _, why = line.split(" ", 1)[1].partition(" - ")
            for i in ids:  # a parametrized id, or a file that failed to import, covers each id it holds
                if where.split("[")[0] in (i, i.split("::")[0]):
                    bad.setdefault(i, why.strip())
    if r.returncode not in (0, 1, 2) or (r.returncode and not bad):  # pytest did not get as far as a test
        raise RuntimeError(f"tests did not run (exit {r.returncode}): {(r.stdout + r.stderr).strip()[-300:]}")
    return bad


def run(root, command, picked, sides, tree, store, branch, tell=False):
    """Run the `picked` tests in the merged `tree`, each failing one again on each side that has it.
    Returns {"ran", "failed": [...]}: a failed entry has only_merged True when the test passes on
    every side that has it, and is recorded as FAILS edges in `store`; `untold` are those not yet told."""
    out = {"command": command, "ran": len(picked), "failed": [], "untold": []}
    if not picked:
        return out
    tmp = Path(tempfile.mkdtemp(prefix="premise-tests-"))

    def show(at, f):
        r = subprocess.run(["git", "show", f"{at}:{f}"], cwd=root, capture_output=True)
        return r.stdout if r.returncode == 0 else None
    try:
        def checkout(name, at):
            d = tmp / name
            d.mkdir()
            a = subprocess.Popen(["git", "archive", at], cwd=root, stdout=subprocess.PIPE)
            subprocess.run(["tar", "-x", "-C", str(d)], stdin=a.stdout, check=True)
            if a.wait():
                raise RuntimeError(f"git archive {at} failed")
            return d
        bad = pytest(command, checkout("merged", tree), [t["id"] for t in picked])
        alone = {}
        for side, at in sides.items() if bad else ():
            def there(f, name):
                return any(e["name"] == name for e in recorder.parse(show(at, f), ".py", f)[0])
            # The side has the test, and the class that runs it when the test is inherited.
            has = [t["id"] for t in picked if t["id"] in bad and there(t["file"], t["name"])
                   and (not t["in"][1] or there(*t["in"]))]
            alone[side] = (set(has), pytest(command, checkout(side, at), has) if has else {})
        for t in picked:
            if t["id"] in bad:
                fails_on = sorted(s for s, (has, b) in alone.items() if t["id"] in b)
                out["failed"].append({**t, "message": bad[t["id"]], "fails_on": fails_on, "only_merged": not fails_on,
                                      "on": sorted(s for s, (has, _) in alone.items() if t["id"] in has)})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    found = [f for f in out["failed"] if f["only_merged"]]
    conn, _ = recorder.connect(store)
    try:
        ts = time.time_ns()
        conn.execute(PASSED, {"branch": branch, "failing": [f["key"] for f in found]})
        for f in found:
            told = [r["told"] for x in f["reaches"] for r in conn.execute(FAIL, {
                "test": f["key"], "callee": x["key"], "branch": branch, "ts": ts, "message": f["message"][:500]})]
            f["told"] = next((x for x in told if x), None)
        if tell:
            out["untold"] = [f for f in found if not f["told"]]
            conn.execute(TOLD, {"branch": branch, "tests": [f["key"] for f in out["untold"]], "ts": ts})
    finally:
        conn.close()
    return out


def message(result, failed):
    """Plain text for the agent: tests that fail only in the merged code."""
    base, branch = result["base"], result["branch"]
    lines = [f"Premise: {len(failed)} test{'s' * (len(failed) != 1)} pass{'es' * (len(failed) == 1)} on {branch} and on {base}, "
             f"and fail{'s' * (len(failed) == 1)} in the code git produces by merging them. Every call fits; what a function does changed."]
    for f in failed:
        lines += ["", f"{f['id']}: {f['message']}"]
        for x in f["reaches"]:
            who = base if x["side"] == ["base"] else branch if x["side"] == ["branch"] else f"{base} and {branch}"
            lines.append(f"  reaches {x['symbol']}, changed on {who}" + (f", through {' -> '.join(x['through'])}" if x["through"] else ""))
    lines += ["", f"Bringing {base} into {branch} (git merge {base}) and then making the code listed above agree resolves it."]
    return "\n".join(lines)


def demo():
    """A body-only change on main, a new caller and its test on the branch: found only by the test."""
    from . import check, demo as d
    repo = Path(tempfile.mkdtemp(prefix="premise-tests-check-")) / "repo"
    (repo / "shop").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "shop" / "__init__.py").write_text("")
    (repo / "shop" / "price.py").write_text("def total(items):\n    return sum(items)\n")
    (repo / "tests" / "test_price.py").write_text("from shop.price import total\n\n\ndef test_total():\n    assert total([1, 2]) > 0\n")
    for a in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "start"], ["checkout", "-qb", "task"]):
        assert d.git(*a, cwd=repo).returncode == 0
    (repo / "shop" / "cart.py").write_text("from shop.price import total\n\n\ndef receipt(items):\n    return f'{total(items):.2f}'\n")
    (repo / "tests" / "test_cart.py").write_text(
        "from shop.cart import receipt\n\n\ndef test_receipt():\n    assert receipt([1.5, 2]) == '3.50'\n\n\ndef test_other():\n    assert True\n")
    # A test method that a test class inherits from a suite in a file pytest does not collect.
    (repo / "tests" / "suite.py").write_text(
        "from shop.cart import receipt\n\n\nclass Suite:\n    def test_suite_receipt(self):\n        assert receipt([1.5, 2]) == '3.50'\n")
    (repo / "tests" / "test_suite.py").write_text("from suite import Suite\n\n\nclass TestSuite(Suite):\n    pass\n")
    for a in (["add", "-A"], ["commit", "-qm", "receipt"], ["checkout", "-q", "main"]):
        assert d.git(*a, cwd=repo).returncode == 0
    (repo / "shop" / "price.py").write_text("def total(items):\n    def cents(x):\n        return round(x * 100)\n    return cents(sum(items))\n")  # now in cents, through a nested def
    for a in (["commit", "-qam", "cents"], ["checkout", "-q", "task"]):
        assert d.git(*a, cwd=repo).returncode == 0
    os.environ["PREMISE_STORE"] = str(repo.parent / "store")
    command = "uv run --no-project --with pytest python -m pytest"
    r = check.check(repo, tests=command, tell=True)
    assert not r["findings"] and not r["breaks"], "nothing here is visible without running a test"
    t = r["tests"]
    assert t["ran"] == 2 and [f["id"] for f in t["failed"]] == [
        "tests/test_cart.py::test_receipt", "tests/test_suite.py::TestSuite::test_suite_receipt"], t
    f = t["failed"][0]
    assert f["only_merged"] and {"symbol": "shop/price.py#total", "side": ["base"], "through": ["receipt"]}.items() <= f["reaches"][1].items(), f
    assert t["untold"] and "test_receipt" in message(r, t["untold"])
    assert not check.check(repo, tests=command, tell=True)["tests"]["untold"], "told once"
    (repo / "shop" / "cart.py").write_text("from shop.price import total\n\n\ndef receipt(items):\n    return f'{total(items) / 100:.2f}'\n")
    assert d.git("merge", "-q", "--no-edit", "main", cwd=repo).returncode == 0
    assert not check.check(repo, tests=command)["tests"]["failed"], "fixed after merging main and updating receipt"
    print(message(r, t["untold"]))
    print("\nok")


if __name__ == "__main__":
    demo()
