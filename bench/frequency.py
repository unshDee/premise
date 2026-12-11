"""How often does git merge a PR cleanly and leave the default branch with a
call that does not fit the function it calls? Counted from git history alone.

    python bench/frequency.py owner/repo [--days 14 --until 2026-11-25]
    python bench/frequency.py owner/repo --pr N [--pr M]   named PRs (known cases)
    python bench/frequency.py --check                      offline self-check
    python bench/frequency.py --table                      Markdown table of the results

The event, for a PR P merged into the default branch at merge commit M, with
head = P's last commit, base = the default branch just before M and
fork = merge-base(head, base):

- One side adds a call: its commits (fork..head, or fork..base) leave the
  exact text of a call more often in a file than it was there at fork.
- The call resolves, the way the recorder resolves calls, to a function or
  class f in the repository, and the side that added the call left f's
  parameters as they were at fork (it may have edited f's body).
- The other side changed f's parameter list or removed f: the call binds to f
  as it was at fork (contract.fits) and does not bind to f on that side, or a
  positional argument now goes to another parameter (contract.shifted). A
  removed f counts even when its parameters cannot be read (a dataclass).
- git merges head and base without a conflict (git merge-tree), and at M
  itself the call is still there and still does not bind, or its name is
  bound nowhere the caller's import points to.

"caller merged last" is the direction where P added the call; "changer
merged last" is the one where P changed f and the base had added the call.
Then it walks the default branch forward from M to the first commit after
which the call binds or is gone.

Not counted, on purpose (a miss is better than a wrong case): calls through
*args or **kwargs; functions with decorators other than OK_DECORATORS; names
defined twice in one file; classes without their own __init__, with
decorators (dataclasses), a metaclass or __new__; a method looked up on its
class (`Cls.m(obj)`) unless it is a static or class method; a removed name the
caller's module could still bind (re-export, __getattr__, star import, a
string with that name); removed methods; calls the recorder cannot resolve
(inherited methods, return values, untyped objects).
"""
import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from replay import base_of, sh  # bench/ is on sys.path when run as a script

from premise import contract, recorder

HERE = Path(__file__).resolve().parent
RUN = HERE / "run" / "frequency"
RESULTS = HERE / "results" / "frequency.json"
# Decorators that leave the parameter list a call binds to as written.
OK_DECORATORS = {"staticmethod", "classmethod", "abstractmethod", "override", "cache", "lru_cache",
                 "contextmanager", "asynccontextmanager", "no_grad", "inference_mode"}


def dotted(e):
    """`f` -> "f", `a.b.f` -> "a.b.f", anything else -> None."""
    parts = []
    while isinstance(e, ast.Attribute):
        parts.append(e.attr)
        e = e.value
    return ".".join([e.id, *reversed(parts)]) if isinstance(e, ast.Name) else None


def PARAMS(c):
    """The part of a contract a call binds to."""
    return c["params"], c["kwonly"], c["defaults"], c["vararg"], c["kwarg"]


@lru_cache(maxsize=4096)
def call_node(text):
    """The ast.Call node of a call's source text."""
    return ast.parse(text, mode="eval").body


def binds(src, name):
    """Could this module bind `name`? True when it cannot be ruled out."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return True
    for n in ast.walk(tree):
        if (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name in (name, "__getattr__")
                or isinstance(n, ast.Name) and n.id == name and not isinstance(n.ctx, ast.Load)
                or isinstance(n, ast.alias) and (n.name == "*" or (n.asname or n.name).split(".")[0] == name)
                or isinstance(n, ast.Constant) and n.value == name  # lazy-import tables, __all__
                or isinstance(n, ast.Call) and dotted(n.func) in ("globals", "setattr")):
            return True
    return False


def binding(syms, imports, name):
    """(contract, ast node) of what a call to `name` binds its arguments to, or
    None when that cannot be read without guessing."""
    e = syms.get(name)
    if e is None or name in imports["dupes"]:
        return None
    tree = contract._tree(e["full"])
    node = tree.body[0] if tree and tree.body else None
    if isinstance(node, ast.ClassDef):
        init = syms.get(f"{name}.__init__")
        if node.decorator_list or node.keywords or f"{name}.__new__" in syms or not init:
            return None
        tree = contract._tree(init["full"])
        e, node = init, tree.body[0] if tree and tree.body else None
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or any(
            (dotted(d.func if isinstance(d, ast.Call) else d) or "").rsplit(".", 1)[-1] not in OK_DECORATORS
            for d in node.decorator_list):
        return None
    c = contract.of(e["full"])
    return (c, node) if c else None


class Repo:
    """A clone, read through one `git cat-file --batch` process."""

    def __init__(self, root):
        self.root = Path(root)
        self.cat = subprocess.Popen(["git", "cat-file", "--batch"], cwd=self.root,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.parses, self.callss = {}, {}

    def git(self, *a, check=True):
        return sh("git", *a, cwd=self.root, check=check).decode(errors="replace").strip()

    def rel(self, f):
        return str(f.relative_to(self.root)) if f.is_relative_to(self.root) else str(f)

    @lru_cache(maxsize=32)
    def tree(self, commit):
        """{path: blob id} of the Python files at `commit`."""
        out = {}
        for line in sh("git", "ls-tree", "-r", "-z", commit, cwd=self.root).decode(errors="replace").split("\0"):
            meta, _, path = line.partition("\t")
            if path.endswith(".py") and meta.split()[1:2] == ["blob"]:
                out[path] = meta.split()[2]
        return out

    def read(self, commit, path):
        oid = self.tree(commit).get(path)
        if oid is None:
            return None
        self.cat.stdin.write(oid.encode() + b"\n")
        self.cat.stdin.flush()
        head = self.cat.stdout.readline().split()
        if head[1] == b"missing":
            return None
        data = self.cat.stdout.read(int(head[2]))
        self.cat.stdout.read(1)
        return data

    def _key(self, commit, path):
        key = (path, self.tree(commit).get(path))
        if len(self.parses) > 3000:  # ponytail: drop the whole cache, an LRU if memory or speed matters
            self.parses.clear()
            self.callss.clear()
        return key

    def parsed(self, commit, path):
        """({name: entry with its full source}, imports) of `path` at `commit`."""
        key = self._key(commit, path)
        if key not in self.parses:
            src = self.read(commit, path)
            entries, imports = recorder.parse(src, ".py", path)
            lines = (src or b"").replace(b"\r\n", b"\n").split(b"\n")
            for e in entries:
                e["full"] = b"\n".join(lines[e["start"] - 1:e["end"]]).decode(errors="replace")
            names = Counter(e["name"] for e in entries)
            imports["dupes"] = {n for n, k in names.items() if k > 1}
            self.parses[key] = ({e["name"]: e for e in entries}, imports)
        return self.parses[key]

    def calls(self, commit, path):
        """[(call text, called name, line)] in `path` at `commit`, in source order.
        Only text is kept: AST nodes of every file read do not fit in memory."""
        key = self._key(commit, path)
        if key not in self.callss:
            out = []
            try:
                tree = ast.parse(self.read(commit, path) or b"")
            except (SyntaxError, ValueError, RecursionError):
                tree = None
            for n in ast.walk(tree) if tree else ():
                if isinstance(n, ast.Call) and dotted(n.func):
                    out.append((n.lineno, n.col_offset, ast.unparse(n), dotted(n.func)))
            self.callss[key] = [(x, r, line) for line, _, x, r in sorted(out)]
        return self.callss[key]

    def resolve(self, commit, path, ref, line):
        """The entry that `ref`, called on `line` of `path`, refers to at `commit`."""
        syms, imports = self.parsed(commit, path)
        spans = [e for e in syms.values() if e["start"] <= line <= e["end"] and e["name"] != "<module>"]
        w = min(spans, key=lambda e: e["end"] - e["start"], default=syms.get("<module>"))
        if w is None:
            return None
        files, repo = self.tree(commit), self

        class Cache(dict):  # resolve_calls' {file: parsed}, served from this commit's parses
            def __contains__(self, f):
                return True

            def __getitem__(self, f):
                return repo.parsed(commit, repo.rel(f))

            def __setitem__(self, f, v):
                pass

        targets = recorder.resolve_calls([{**w, "calls": [ref]}], list(syms.values()), imports, self.root / path,
                                         self.root, None, lambda f: self.rel(f) in files, Cache())[0]
        return targets[0] if targets else None

    def gone(self, commit, path, ref):
        """True when nothing the caller's import points to can bind the called
        name any more; None when that cannot be told."""
        imports, parts, files = self.parsed(commit, path)[1], ref.split("."), self.tree(commit)
        head, leaf = parts[0], parts[-1]
        if head in imports["from"]:
            module, name, level = imports["from"][head]
            module = module if len(parts) == 1 else ".".join(filter(None, [module, name, *parts[1:-1]]))
            leaf = name if len(parts) == 1 else leaf
        elif head in imports["mod"]:
            module, level = ".".join(imports["mod"][head].split(".") + parts[1:-1]), 0
        elif len(parts) == 1:
            return None if binds(self.read(commit, path), head) else True
        else:
            return None  # a method on an object
        target = recorder.module_file(module, level, self.root / path, self.root, lambda f: self.rel(f) in files)
        if target is None:
            return None
        pkg = self.rel(target).removesuffix("__init__.py")
        if pkg != self.rel(target) and any(p.startswith(f"{pkg}{leaf}/") or p == f"{pkg}{leaf}.py" for p in files):
            return None  # a submodule of that name
        return None if binds(self.read(commit, self.rel(target)), leaf) else True

    def state(self, commit, path, ref, old, text=None):
        """True while `path` at `commit` holds a call to `ref` (with this text, if
        given) that does not bind to what it resolves to there, False when every
        such call binds or none is left, None when that cannot be told."""
        for x, r, line in self.calls(commit, path):
            if r != ref or text not in (None, x):
                continue
            node = call_node(x)
            t = self.resolve(commit, path, ref, line)
            if t is None:
                return self.gone(commit, path, ref)
            b = binding(*self.parsed(commit, t["path"]), t["name"])
            if b is None:
                return None
            if not contract.fits(node, b[0]) or old and contract.shifted(node, old, b[0]):
                return True
        return False


def side(R, fork, mine, theirs, merge, leaves=None, reached=None):
    """Calls that the commits fork..mine add and that the commits fork..theirs
    break. Returns (counts, findings). `reached`, if given, gets every added call
    that reaches a function fork..theirs changed (parameters or body)."""
    counts, found = Counter(), []
    changed = set(R.git("diff", "--name-only", "-z", fork, theirs, "--", "*.py").split("\0")) - {""}
    for path in filter(None, R.git("diff", "--name-only", "-z", "--diff-filter=AM", fork, mine, "--", "*.py").split("\0")):
        src = R.read(mine, path)
        if src is None or leaves is not None and not any(f"{x}(".encode() in src for x in leaves):
            continue
        # A call is added when its exact text occurs more often in the file than at fork.
        before, now, seen = Counter(x for x, _, _ in R.calls(fork, path)), Counter(x for x, _, _ in R.calls(mine, path)), set()
        for text, ref, line in R.calls(mine, path):
            if now[text] <= before[text] or text in seen or leaves is not None and ref.rsplit(".", 1)[-1] not in leaves:
                continue
            seen.add(text)
            counts["added"] += 1
            node = call_node(text)
            t = R.resolve(mine, path, ref, line)
            if not t:
                continue
            counts["resolved"] += 1
            counts["elsewhere"] += t["path"] != path
            if t["path"] not in changed:
                continue
            old_syms, old_imports = R.parsed(fork, t["path"])
            if t["name"] not in old_syms:
                continue  # this side wrote f
            was = old_syms[t["name"]]["hash"]
            new = R.parsed(theirs, t["path"])[0].get(t["name"])
            if new and new["hash"] == was:
                continue
            counts["callee_changed"] += 1
            if reached is not None:
                reached.append({"path": path, "line": line, "call": text, "callee": f"{t['path']}#{t['name']}"})
            # What the call bound to at fork. A removed name breaks any call, so a
            # removed class or function whose parameters cannot be read still counts.
            old = binding(old_syms, old_imports, t["name"]) or (None, None)
            if old[0] is None and new:
                counts["callee_unreadable"] += 1  # dataclass, other decorator, no own __init__: not counted
                continue
            if old[0] and not contract.fits(node, old[0]):
                continue
            edited = t["hash"] != was  # this side edited f too: count it only if it kept f's parameters
            if edited and (lambda b: not b or not old[0] or PARAMS(b[0]) != PARAMS(old[0]))(
                    binding(*R.parsed(mine, t["path"]), t["name"])):
                continue
            obj = ref.rsplit(".", 1)[0] if "." in ref and "." in t["name"] else None
            on = obj and obj.split(".")[0] not in ("self", "cls") and R.resolve(mine, path, obj, line)
            if on and on["name"] == t["name"].rsplit(".", 1)[0] and not any(
                    dotted(d) in ("staticmethod", "classmethod") for d in getattr(old[1], "decorator_list", ())):
                continue  # `Cls.m(obj, ...)`: a method looked up on its class, self passed by hand
            if new:
                b = binding(*R.parsed(theirs, t["path"]), t["name"])
                if not b or contract.fits(node, b[0]) and not contract.shifted(node, old[0], b[0]):
                    continue
            counts["breaks"] += 1
            if R.state(merge, path, ref, old[0], text) is not True:
                continue  # fixed by the merge, or cannot be confirmed at the merge commit
            found.append({"path": path, "text": text, "ref": ref, "callee": f"{t['path']}#{t['name']}",
                          "old": old[0], "node": node, "edited": edited, "line": next(n for x, _, n in R.calls(merge, path) if x == text)})
    return counts, found


def changed_leaves(R, fork, head):
    """Names of functions and classes whose header the commits fork..head changed or that they removed."""
    out = set()
    for path in filter(None, R.git("diff", "--name-only", "-z", fork, head, "--", "*.py").split("\0")):
        new = R.parsed(head, path)[0]
        for name, e in R.parsed(fork, path)[0].items():
            if e["kind"] == "symbol" and name != "<module>" and (name not in new or new[name]["sig"] != e["sig"]):
                out.add(name.rsplit(".", 2)[-2] if name.endswith(".__init__") else e["leaf"])
    return out


@lru_cache(maxsize=None)
def pr_of(R, repo, commit):
    """The PR that put `commit` on the default branch, from its subject or the GitHub API."""
    s = R.git("log", "-1", "--format=%s", commit)
    m = re.search(r"\(#(\d+)\)\s*$", s) or re.match(r"Merge pull request #(\d+)", s)
    if m or not repo:
        return int(m[1]) if m else None
    got = api(f"repos/{repo}/commits/{commit}/pulls")
    return next((p["number"] for p in got if p.get("merged_at")), None)


def api(path):
    """`gh api`, cached on disk."""
    f = RUN / "api" / (re.sub(r"[^\w.-]", "_", path) + ".json")
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(sh("gh", "api", path))
    return json.loads(f.read_text())


def walk(R, commits, test):
    return next((c for c in commits if test(c)), None)


def examine(R, repo, p, tip):
    """One merged PR -> one row."""
    n, m, head = p["number"], (p.get("mergeCommit") or {}).get("oid"), p["headRefOid"]
    row = {"pr": n, "status": "usable", "events": []}
    if not m or any(R.git("cat-file", "-t", c, check=False) != "commit" for c in (head, m)):
        return {**row, "status": "no-commits"}
    base = base_of(R.git, n, m, head)
    fork = R.git("merge-base", head, base, check=False) if base else ""
    if not fork:
        return {**row, "status": "no-merge-base"}
    row.update(merge=m, base_commits=int(R.git("rev-list", "--count", f"{fork}..{base}")))
    counts, fwd = side(R, fork, head, base, m)
    row.update(counts)
    if fork == base:
        return {**row, "status": "base-unmoved"}
    leaves = changed_leaves(R, fork, head)
    back, rev = side(R, fork, base, head, m, leaves) if leaves else ({}, [])
    row.update({f"reverse_{k}": v for k, v in back.items() if k in ("callee_changed", "callee_unreadable", "breaks")})
    found = [("caller merged last", x) for x in fwd] + [("changer merged last", x) for x in rev]
    # Not --quiet: git 2.54 exits 0 with --quiet on some merges that conflict (see inside.py).
    if found and subprocess.run(["git", "merge-tree", "--write-tree", base, head], cwd=R.root,
                                capture_output=True).returncode:
        return {**row, "conflicted": len(found)}  # git did not merge them cleanly: not the event
    on_base = R.git("rev-list", "--first-parent", "--reverse", f"{fork}..{base}").split()
    for direction, f in found:
        dpath, name = f["callee"].split("#")
        if direction == "caller merged last":  # the first base commit after which f no longer takes the call
            def broke(c):
                s = R.parsed(c, dpath)
                b = name in s[0] and binding(*s, name)
                return name not in s[0] or bool(b) and (not contract.fits(f["node"], b[0]) or bool(f["old"]) and contract.shifted(f["node"], f["old"], b[0]))
            other = walk(R, R.git("rev-list", "--first-parent", "--reverse", f"{fork}..{base}", "--", dpath).split(), broke)
            changer, caller = other, m
        else:  # the first base commit that holds the added copy of the call
            def holds(c, at_fork=[x for x, _, _ in R.calls(fork, f["path"])].count(f["text"])):
                return [x for x, _, _ in R.calls(c, f["path"])].count(f["text"]) > at_fork
            other = walk(R, on_base, holds)
            changer, caller = m, other
        later = R.git("rev-list", "--first-parent", "--reverse", f"{m}..{tip}", "--", f["path"], dpath).split()
        states = ((c, R.state(c, f["path"], f["ref"], f["old"])) for c in later[:300])
        fix = next(((c, s) for c, s in states if s is not True), None)
        t0 = int(R.git("log", "-1", "--format=%ct", m))
        at_merge = R.parsed(m, dpath)[0].get(name)
        row["events"].append({
            "direction": direction, "file": f["path"], "line": f["line"], "call": f["text"][:300], "callee": f["callee"],
            "old": contract.header(R.parsed(fork, dpath)[0][name]["full"]),
            "new": contract.header(at_merge["full"]) if at_merge else None,
            "changer": {"pr": changer and pr_of(R, repo, changer), "commit": changer},
            "caller": {"pr": caller and pr_of(R, repo, caller), "commit": caller},
            "fix": fix and {"commit": fix[0], "pr": pr_of(R, repo, fix[0]), "unclear": fix[1] is None,
                            "commits": int(R.git("rev-list", "--count", "--first-parent", f"{m}..{fix[0]}")),
                            "hours": round((int(R.git("log", "-1", "--format=%ct", fix[0])) - t0) / 3600, 1)},
            "test": "test" in f["path"].lower(), "both_edited_f": f["edited"]})
    return row


def listed(repo, branch, days, until, only):
    """Merged PRs into `branch`: the named ones, or every PR merged in the window (one query per day)."""
    fields = "number,mergeCommit,headRefOid,mergedAt,baseRefName"
    if only:
        return [json.loads(sh("gh", "pr", "view", str(n), "--repo", repo, "--json", fields)) for n in only]
    f = RUN / f"{repo.replace('/', '__')}.{until}.{days}d.prs.json"
    if not f.exists():
        out = []
        for d in range(days):
            day = (date.fromisoformat(until) - timedelta(days=d)).isoformat()
            got = json.loads(sh("gh", "pr", "list", "--repo", repo, "--state", "merged", "--base", branch, "--limit", "1000",
                                "--search", f"merged:{day}", "--json", fields))
            assert len(got) < 1000, f"{day}: search results capped"
            out += got
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(out))
    return json.loads(f.read_text())


def prefetch(R, rows):
    """A blobless clone fetches a missing blob one request at a time: fetch the
    Python files of every PR's head, merge commit and base in one go."""
    want = set()
    for p in rows:
        n, m, head = p["number"], (p.get("mergeCommit") or {}).get("oid"), p["headRefOid"]
        if not m or any(R.git("cat-file", "-t", c, check=False) != "commit" for c in (head, m)):
            continue
        base = base_of(R.git, n, m, head)
        fork = base and R.git("merge-base", head, base, check=False)
        for c in filter(None, {head, m, base, fork}):
            want |= set(R.tree(c).values())
    return fetch_blobs(R, want)


def fetch_blobs(R, want):
    """Fetch, in one request, the blobs in `want` that the clone does not have."""
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}
    have = subprocess.run(["git", "cat-file", "--batch-check"], cwd=R.root, input="\n".join(want).encode(),
                          capture_output=True, env=env).stdout.decode().splitlines()
    missing = [x.split()[0] for x in have if x.endswith(" missing")]
    if missing:
        subprocess.run(["git", "-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "origin", "--no-tags",
                        "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin"],
                       cwd=R.root, input="\n".join(missing).encode(), check=True)
    return len(missing)


def setup(repo, days, until, only=()):
    """The clone, its default branch, the merged PRs (with their heads fetched), a Repo and its tip."""
    root = RUN / "repos" / repo.replace("/", "__")
    if not root.exists():
        sh("git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", "--single-branch",
           f"https://github.com/{repo}.git", str(root))
    branch = sh("git", "rev-parse", "--abbrev-ref", "origin/HEAD", cwd=root).decode().strip().split("/", 1)[1]
    prs = listed(repo, branch, days, until, only)
    sh("git", "fetch", "-q", "origin", cwd=root)
    for i in range(0, len(prs), 300):
        sh("git", "fetch", "-q", "--filter=blob:none", "origin",
           *[f"+refs/pull/{p['number']}/head:refs/pr/{p['number']}" for p in prs[i:i + 300]], cwd=root, check=False)
    R = Repo(root)
    return root, branch, prs, R, R.git("rev-parse", "origin/HEAD")


def run(repo, days, until, only=()):
    root, branch, prs, R, tip = setup(repo, days, until, only)
    for i in range(0, len(prs), 100):
        print(f"prefetched {prefetch(R, prs[i:i + 100])} blobs", flush=True)
    rows = []
    with open(RUN / f"{repo.replace('/', '__')}{'.cases' if only else ''}.jsonl", "w") as out:
        for p in prs:
            try:
                row = examine(R, repo, p, tip)
            except Exception as e:  # one odd PR must not lose the repository
                row = {"pr": p["number"], "status": "error", "error": f"{type(e).__name__}: {e}"[:300], "events": []}
            rows.append(row)
            out.write(json.dumps(row) + "\n")
            print(f"{repo}#{row['pr']}: {row['status']} {len(row['events']) or ''}", flush=True)
            for e in row["events"]:
                show(repo, e)
    result = totals(rows)
    result.update(window={"merged_from": (date.fromisoformat(until) - timedelta(days=days - 1)).isoformat(),
                          "merged_to": until} if not only else {"prs": list(only)},
                  default_branch=branch, tip=tip, events=[{"pr": r["pr"], **e} for r in rows for e in r["events"]])
    import fcntl
    with open(RUN / "results.lock", "w") as lock:  # several repositories run at once
        fcntl.flock(lock, fcntl.LOCK_EX)
        saved = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
        saved.setdefault("known" if only else "window", {})[repo] = result
        RESULTS.write_text(json.dumps(saved, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "events"}, indent=1))


def totals(rows):
    usable = [r for r in rows if "merge" in r]
    return {"prs": len(rows), "status": dict(Counter(r["status"] for r in rows)), "usable": len(usable),
            "base_moved": sum(r["status"] == "usable" for r in rows),
            "added_resolved_call": sum(r.get("resolved", 0) > 0 for r in usable),
            "added_call_elsewhere": sum(r.get("elsewhere", 0) > 0 for r in usable),
            "callee_changed_on_base": sum(r.get("callee_changed", 0) > 0 for r in usable),
            "callee_changed_unreadable_only": sum(r.get("callee_changed", 0) > 0
                                                  and r.get("callee_changed") == r.get("callee_unreadable") for r in usable),
            "binding_broken_before_merge": sum(r.get("breaks", 0) > 0 for r in usable),
            "reverse_callee_changed": sum(r.get("reverse_callee_changed", 0) > 0 for r in usable),
            "reverse_binding_broken_before_merge": sum(r.get("reverse_breaks", 0) > 0 for r in usable),
            "callee_changed_either": sum(r.get("callee_changed", 0) + r.get("reverse_callee_changed", 0) > 0 for r in usable),
            "prs_with_event": sum(bool(r["events"]) for r in rows),
            # one per pair of PRs, however many calls the pair broke
            "pairs": len({(e["changer"]["commit"], e["caller"]["commit"]) for r in rows for e in r["events"]}),
            "calls_added": sum(r.get("added", 0) for r in usable), "calls_resolved": sum(r.get("resolved", 0) for r in usable)}


def show(repo, e):
    gh = f"https://github.com/{repo}"
    link = lambda x: f"#{x['pr']} {gh}/pull/{x['pr']} ({(x['commit'] or '')[:10]})" if x["pr"] else f"commit {x['commit']}"
    fix = e["fix"]
    fixed = "none up to the tip of the clone" if not fix else \
        f"{link(fix)}{' (cannot tell after this commit)' if fix['unclear'] else ''}, {fix['commits']} commits, {fix['hours']} h"
    print(f"  {e['direction']}: {e['file']}:{e['line']}  {e['call'][:120]}\n"
          f"    callee {e['callee']}\n    was  {e['old']}\n    now  {e['new'] or '(gone)'}\n"
          f"    changed by {link(e['changer'])}\n    call added by {link(e['caller'])}\n    fixed by {fixed}")


def check():
    """One event and one non-event in a synthetic repository, offline."""
    d = Path(tempfile.mkdtemp(prefix="premise-frequency-"))
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    clock = [1_700_000_000]

    def git(*a):  # every commit is one hour after the one before
        clock[0] += 3600 * (a[0] == "commit")
        e = {**env, "GIT_AUTHOR_DATE": f"{clock[0]} +0000", "GIT_COMMITTER_DATE": f"{clock[0]} +0000"}
        return subprocess.run(["git", *a], cwd=d, env=e, capture_output=True, check=True, text=True).stdout.strip()

    def commit(msg, files, parent=None):
        if parent:
            git("checkout", "-q", "--detach", parent)
        for f, text in files.items():
            (d / f).write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", msg)
        return git("rev-parse", "HEAD")

    git("init", "-q", "-b", "main")
    c0 = commit("start", {"a.py": "def f(x, y):\n    return x + y\n", "b.py": "from a import f\n\n\ndef g():\n    return f(1, 2)\n"})
    commit("drop y (#1)", {"a.py": "def f(x):\n    return x\n", "b.py": "from a import f\n\n\ndef g():\n    return f(1)\n"})
    h2 = commit("add h", {"c.py": "from a import f\n\n\ndef h():\n    return f(3, 4)\n"}, c0)
    h3 = commit("add k", {"e.py": "from a import f\nfrom b import g\n\n\ndef k(v):\n    return f(*v), g()\n"}, c0)
    main = []
    for n, h in ((2, h2), (3, h3)):  # squash each PR onto main
        git("checkout", "-q", "main")
        git("merge", "-q", "--squash", h)
        git("commit", "-q", "-m", f"PR {n} (#{n})")
        main.append(git("rev-parse", "HEAD"))
    tip = commit("fix h (#4)", {"c.py": "from a import f\n\n\ndef h():\n    return f(3)\n"}, "main")
    git("branch", "-f", "main", tip)
    R = Repo(d)
    hit = examine(R, None, {"number": 2, "mergeCommit": {"oid": main[0]}, "headRefOid": h2}, tip)
    miss = examine(R, None, {"number": 3, "mergeCommit": {"oid": main[1]}, "headRefOid": h3}, tip)
    [e] = hit["events"]
    assert (e["file"], e["line"], e["call"], e["old"], e["new"]) == ("c.py", 5, "f(3, 4)", "def f(x, y):", "def f(x):"), e
    assert (e["changer"]["pr"], e["caller"]["pr"], e["fix"]["pr"], e["fix"]["commits"], e["fix"]["hours"]) == (1, 2, 4, 2, 2.0), e
    assert hit["elsewhere"] == 1 and miss["events"] == [] and miss["resolved"] == 2, miss  # f(*v) cannot tell; g() fits
    print("frequency checks passed")


def table():
    """Markdown: one row per repository, then every case with its links."""
    saved = json.loads(RESULTS.read_text())
    print("# How often a clean merge leaves a call that does not bind\n\n"
          "Written by `bench/frequency.py --table` from `bench/results/frequency.json`.\n"
          "The window is every PR merged into the default branch from 2026-11-12 to\n"
          "2026-11-25 (UTC). The method and its limits are in `site/docs.md`, under\n"
          "\"Does it help?\".\n")
    print("| Repository | Merged PRs | Base had moved | Added a call to a function in another file "
          "| A new call reaches a function the other side changed | Clean merges that left a call that does not bind |\n"
          "| --- | --- | --- | --- | --- | --- |")
    for repo, r in saved.get("window", {}).items():
        print(f"| {repo} | {r['prs']} | {r['base_moved']} | {r['added_call_elsewhere']} | "
              f"{r['callee_changed_either']} | {r['pairs']} ({len(r['events'])} calls) |")
    for which in ("window", "known"):
        print(f"\n## Cases ({'in the window' if which == 'window' else 'known cases from bench/cases.txt'})\n")
        for repo, r in saved.get(which, {}).items():
            pairs = {}
            for e in r["events"]:
                pairs.setdefault((e["changer"]["commit"], e["caller"]["commit"]), []).append(e)
            for es in pairs.values():
                e, gh = es[0], f"https://github.com/{repo}"
                link = lambda x: f"[#{x['pr']}]({gh}/pull/{x['pr']}) ([{x['commit'][:10]}]({gh}/commit/{x['commit']}))" \
                    if x["pr"] else f"[{(x['commit'] or '?')[:10]}]({gh}/commit/{x['commit']})"
                fix = e["fix"]
                print(f"- {repo}, {e['direction']}. Changed by {link(e['changer'])}; call added by {link(e['caller'])}. "
                      + (f"Fixed by {link(fix)}, {fix['commits']} commits and {fix['hours']} hours later."
                         if fix else "Not fixed up to the tip of the clone."))
                for x in es:
                    print(f"  - `{x['file']}:{x['line']}` `{x['call'][:100]}` calls `{x['callee']}`: "
                          f"at fork `{x['old'][:160]}`, at the merge {'`' + x['new'][:160] + '`' if x['new'] else 'gone'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="*")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--until", default="2026-11-25")
    ap.add_argument("--pr", type=int, action="append", default=[])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--table", action="store_true")
    a = ap.parse_args()
    if a.check:
        check()
    for repo in a.repos:
        run(repo, a.days, a.until, a.pr)
    if a.table:
        table()
