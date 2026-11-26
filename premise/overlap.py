"""Two branches, not merged into each other, that both changed the same function.

Git merges such a pair without a conflict when the changes are a few lines
apart, and the merged function is one neither agent has seen. The graph holds
the text of every recorded version, so the merge can be previewed: the version
both branches started from, this branch's latest and the other branch's latest
go through `git merge-file`, the same three-way text merge git runs.

What counts: a function or method (its recorded text starts with `def`, after
any decorators) that this branch REPLACED a version of and wrote a new one, and
that another branch also wrote a version of. Each side's latest edit to it is
used, and a side whose latest edit removed it is left out.
Left out as well: both latest versions are the same text; either branch has
replaced the other's latest version (it already had it in its tree: it forked
after the other was merged, or merged it); a class or the module, which only
contain the function; and a merge whose result is one side's own version
(nothing either agent has not seen). `unknown` when the graph holds no version
both branches started from, or a text was cut at the recorder's cap.

    python -m premise.overlap      runs the self-check
"""
import subprocess
import tempfile
import time
from pathlib import Path

from . import contract, recorder

# Where the question starts: the functions one edit replaced (right after the
# edit), or every function a branch replaced (`premise check`, the shared graph).
BY_SYMBOLS = "UNWIND $symbols AS key MATCH (sym:Symbol {key: key}) WITH DISTINCT sym, $branch AS mine\n"
BY_BRANCH = """MATCH (:ToolCall {branch: $branch})-[:REPLACED]->(:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
WITH DISTINCT sym, $branch AS mine
"""
# Whether any other branch wrote a version of one of them: almost always not,
# and this is cheaper to plan and run than QUERY, so it is asked first.
ANY = "MATCH (sym)-[:HAS_VERSION]->(:SymbolVersion)<-[:WROTE]-(o:ToolCall) WHERE o.branch <> mine RETURN count(o) AS n"
# For each such function: each other branch's latest version (`other`), this
# branch's latest (`now`, written by `edit`), and the version this branch
# started from (`start`: the earliest it replaced and never wrote). `shared`:
# the other branch replaced `start` too, so both started from it. `told`: this
# branch was already told about that version of the other branch's.
QUERY = """
MATCH (sym)-[:HAS_VERSION]->(y:SymbolVersion)<-[s:WROTE|REPLACED]-(o:ToolCall)
WHERE o.branch <> mine
WITH mine, sym, o.branch AS branch, y, type(s) AS how, o ORDER BY o.ts DESC, how DESC
WITH mine, sym, branch, collect(y)[0] AS other, collect(how)[0] AS how
WHERE how = 'WROTE'
MATCH (sym)-[:HAS_VERSION]->(x:SymbolVersion)<-[r:WROTE|REPLACED]-(m:ToolCall {branch: mine})
WITH mine, sym, branch, other, x, type(r) AS how, m ORDER BY m.ts DESC, how DESC
WITH mine, sym, branch, other, collect(x)[0] AS now, collect(how)[0] AS how, collect(m.id)[0] AS edit
WHERE how = 'WROTE' AND other.key <> now.key
  AND NOT EXISTS { MATCH (:ToolCall {branch: mine})-[:REPLACED]->(other) }
  AND NOT EXISTS { MATCH (:ToolCall {branch: branch})-[:REPLACED]->(now) }
OPTIONAL MATCH (sym)-[:HAS_VERSION]->(v:SymbolVersion)<-[:REPLACED]-(f:ToolCall {branch: mine})
WHERE NOT EXISTS { MATCH (:ToolCall {branch: mine})-[:WROTE]->(v) }
WITH mine, sym, now, edit, branch, other, v, f ORDER BY f.ts
WITH mine, sym, now, edit, branch, other, collect(v)[0] AS start
RETURN edit, sym.key AS symbol, sym.path AS file, sym.name AS name, branch, other.key AS other,
       start.text AS base, now.text AS mine, other.text AS theirs, [start.hash, now.hash, other.hash] AS hashes,
       start IS NOT NULL AND EXISTS { MATCH (:ToolCall {branch: branch})-[:REPLACED]->(start) } AS shared,
       EXISTS { MATCH (:ToolCall {branch: mine})-[:OVERLAPS]->(other) } AS told
ORDER BY symbol, branch
"""
# What the recorder remembers: this edit's agent was told that `branch` holds
# version `other` of the same function, and what git would do with the two.
TOLD = """
UNWIND $rows AS r
MATCH (me:ToolCall {id: r.edit}), (v:SymbolVersion {key: r.other})
MERGE (me)-[o:OVERLAPS {branch: r.branch}]->(v) ON CREATE SET o.verdict = r.verdict, o.told = $ts
"""
SHOWN = 60  # lines of a function in a message


def merge(base, mine, theirs, other="the other branch"):
    """{"verdict", "text", "conflicts"} for a three-way merge of three
    function texts with `git merge-file`. `merges`: `text` is the combined
    function. `conflicts`: `conflicts` holds each conflicting region as git
    writes it (--diff3). `unknown`: no common version (`base` None)."""
    if base is None:
        return {"verdict": "unknown", "text": None, "conflicts": []}
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, text in (("mine", mine), ("base", base), ("theirs", theirs)):
            (Path(d) / name).write_text(text + "\n")
            paths.append(str(Path(d) / name))
        r = subprocess.run(["git", "merge-file", "-p", "--diff3", "-L", "this branch", "-L", "where both started",
                            "-L", other, *paths], capture_output=True, text=True)
    if r.returncode > 127:  # git reports an error as a negative count
        raise RuntimeError(f"git merge-file: {r.stderr.strip()}")
    if r.returncode == 0:
        return {"verdict": "merges", "text": r.stdout.removesuffix("\n"), "conflicts": []}
    regions, cur = [], None
    for line in r.stdout.splitlines():
        if line.startswith("<<<<<<< "):
            cur = []
        if cur is not None:
            cur.append(line)
        if line.startswith(">>>>>>> "):
            regions.append("\n".join(cur))
            cur = None
    return {"verdict": "conflicts", "text": None, "conflicts": regions}


def judge(rows):
    """Query rows -> overlaps, each with its merge preview (see the module docstring for what is left out)."""
    out = []
    for r in rows:
        if not contract.header(r["mine"]).startswith(("def ", "async def ")):
            continue  # a class or the module: the function inside it is its own row
        # A text the recorder cut no longer hashes to its version.
        whole = all(recorder.sha(t.encode()) == h for t, h in zip((r["base"], r["mine"], r["theirs"]), r["hashes"]) if t)
        r = {**r, **merge(r["base"] if r["shared"] and whole else None, r["mine"], r["theirs"], r["branch"])}
        if r["verdict"] != "merges" or r["text"] not in (r["mine"], r["theirs"]):
            out.append(r)
    # A function nested in another is its own row: keep the innermost of the two.
    return [r for r in out if not any(q["branch"] == r["branch"] and q["symbol"].startswith(r["symbol"] + ".") for q in out)]


def find(conn, root, branch, symbols=None, untold=False):
    """Overlaps of `branch` with every other live branch: for the functions in
    `symbols` (right after an edit), or for every function the branch replaced.
    With `untold`, only versions this branch was not told about yet, and the
    merge is previewed only for those. `root` None skips the live-branch check.
    ponytail: a merge done outside a recorded edit (git merge through Bash) is
    not in the graph; it shows up only as a merge whose result is this
    branch's own version, which is left out."""
    anchor, params = BY_SYMBOLS if symbols is not None else BY_BRANCH, {"branch": branch, "symbols": symbols or []}
    if not next(iter(conn.execute(anchor + ANY, params)))["n"]:
        return []
    rows = [dict(r) for r in conn.execute(anchor + QUERY, params)]
    rows = judge([r for r in rows if not (untold and r["told"])])
    if rows and root is not None:
        def refs(*flags):
            return set(subprocess.run(["git", "for-each-ref", *flags, "--format=%(refname:short)", "refs/heads/"],
                                      cwd=root, capture_output=True, text=True).stdout.split())
        live, merged = refs(), refs("--merged", "HEAD")
        rows = [r for r in rows if r["branch"] in live and not (r["branch"] in merged and committed(root, r))]
    return rows


def committed(root, r):
    """Is the other branch's version of the function what its last commit holds? Asked only for a
    branch git has already merged into this one: then that version is already in this branch and
    there is nothing left to combine. An edit the other branch has not committed yet still counts."""
    from . import recorder
    src = subprocess.run(["git", "show", f"{r['branch']}:{r['file']}"], cwd=root, capture_output=True).stdout
    return any(e["skey"] == r["symbol"] and e["hash"] == r["hashes"][2] for e in recorder.parse(src, ".py", r["file"])[0])


def record(conn, rows, ts=None):
    """OVERLAPS edges for `rows`, which the agent is being told about."""
    if rows:
        conn.execute(TOLD, {"rows": [{k: r[k] for k in ("edit", "other", "branch", "verdict")} for r in rows],
                            "ts": ts or time.time_ns()})


def shown(text, cap=SHOWN):
    """A function's recorded text as lines indented from its `def`: the recorder
    keeps a method's first line without its indentation and the rest with it."""
    first, *rest = text.splitlines() or [""]
    pad = min((len(x) - len(x.lstrip()) for x in rest if x.strip()), default=0) - (0 if first.startswith("@") else 4)
    lines = [first, *(x[max(pad, 0):] for x in rest)]
    return [*lines[:cap], *(["..."] if len(lines) > cap else [])]


def message(rows):
    """Plain text for the agent. No prompt text from the other session."""
    out = []
    for r in rows:
        if r["verdict"] == "unknown":
            continue
        name = r["name"] + "()"
        lines = [f"Premise: branch {r['branch']} has also changed {name} in {r['file']} since you both started from the same version."]
        if r["verdict"] == "merges":
            lines += ["Git would merge the two changes without a conflict. The merged function, which neither branch has run:",
                      *("    " + x for x in shown(r["text"])),
                      "Check that your change still makes sense in that combined function."]
        else:
            lines += [f"Git will report a conflict in this function when the two branches are merged. "
                      f"{name} as branch {r['branch']} has it now:",
                      *("    " + x for x in shown(r["theirs"])),
                      "Make your change so that it also fits theirs, or tell the user the two changes need combining by hand."]
        out.append("\n".join(lines))
    return "\n\n".join(out)


def demo():
    base = "def plan(blocks):\n    free = blocks - 2\n    reserve = 1\n    pad = 0\n    left = free - reserve\n    return left"
    mine = base.replace("blocks - 2", "blocks - 3")
    theirs = base.replace("return left", "return max(left, 0)")
    m = merge(base, mine, theirs, "b")
    assert m["verdict"] == "merges" and "blocks - 3" in m["text"] and "max(left, 0)" in m["text"], m
    c = merge(base, mine, base.replace("blocks - 2", "blocks - 4"), "b")
    assert c["verdict"] == "conflicts" and len(c["conflicts"]) == 1, c
    assert c["conflicts"][0].splitlines() == ["<<<<<<< this branch", "    free = blocks - 3", "||||||| where both started",
                                              "    free = blocks - 2", "=======", "    free = blocks - 4", ">>>>>>> b"], c
    assert merge(None, mine, theirs)["verdict"] == "unknown"
    # Rows as QUERY returns them: a real combination, one side's own result, a class, no common start, a cut text.
    def row(mine=mine, theirs=theirs, shared=True):
        return {"edit": "e", "symbol": "w.py#plan", "file": "w.py", "name": "plan", "branch": "b", "other": "v",
                "base": base, "mine": mine, "theirs": theirs, "shared": shared, "told": False,
                "hashes": [recorder.sha(t.encode()) for t in (base, mine, theirs)]}
    assert [r["verdict"] for r in judge([row()])] == ["merges"]
    assert judge([row(theirs=mine.replace("return left", "return max(left, 0)"))]) == []  # theirs holds mine
    assert judge([row(mine="class W:\n    " + mine.replace("\n", "\n    "))]) == []
    assert [r["verdict"] for r in judge([row(shared=False)])] == ["unknown"]
    assert [r["verdict"] for r in judge([{**row(), "theirs": theirs[:20]}])] == ["unknown"]
    method = "def f(self):\n        x = 1\n        return x"
    assert shown(method) == ["def f(self):", "    x = 1", "    return x"], shown(method)
    assert shown("@d\n    def f(self):\n        return 1") == ["@d", "def f(self):", "    return 1"]
    said = message([{**row(), **m}])
    assert said.startswith("Premise: branch b has also changed plan() in w.py since") and "    def plan(blocks):" in said, said
    print("overlap checks passed")


if __name__ == "__main__":
    demo()
