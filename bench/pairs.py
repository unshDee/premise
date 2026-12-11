"""Pairs of open pull requests that merge without a conflict and leave a call that does not work.

    uv run python bench/pairs.py owner/repo [--days 30] [--limit 1000] [--out DIR] [--no-premise]

Needs git 2.38 or newer (for `git merge-tree --write-tree`), the GitHub CLI `gh` signed in (`gh auth login`), and
network access to github.com. Run it from the root of a Premise clone.

For one GitHub repository: list the open, non-draft pull requests into its default branch that were updated in the last
`--days` days, most recently updated first, up to `--limit`; fetch their heads and only the Python file contents needed
(blobless clone, batched fetches, no lazy fetches); for each pull request A, find the functions whose parameters it
changes so that an existing call may no longer bind (a parameter removed or renamed, a new required one, a removed
function); for each other pull request B, find the calls B adds to such a name that bind to A's old parameters and not
to A's new ones (candidate pairs); merge A into the tip and then B, and B and then A, with `git merge-tree --write-tree`
(without `--quiet`, which can call a conflicting merge clean); in the merged tree, bind B's call to the definition it
resolves to with `inspect.Signature.bind` (the independent check); and run `premise check --from-git` on B's head with
"tip merged with A" as the base (one direction only; `--no-premise` skips it).
Writes OUT/rows.jsonl (one row per candidate pair) and OUT/pairs.md (a table).

What it does and does not do:
- It writes only under OUT: the clone, temporary worktrees and stores, the reports and the two result files. OUT
  defaults to bench/run/pairs/<owner>__<repo>/, which is git-ignored. A clone already in OUT/clone is reused.
- In its clone, git maintenance and gc are off (maintenance.auto false, gc.auto 0) and hooks are off
  (core.hooksPath=/dev/null); submodules and LFS files are not fetched.
- It never imports, installs, builds or runs the scanned repository's code, tests or hooks: Python files are parsed
  with `ast`, and `premise check` runs with the worktree left off `sys.path`.
- It never writes to GitHub: `gh` is used only to read the list of pull requests.

A row it marks "does not fit" still needs reading by hand: resolution is by name and import, not by type.
Python files are parsed with the running interpreter's `ast`; files it cannot parse (newer syntax) are counted and
named in the output, and are skipped.
"""
import argparse
import ast
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from premise import contract
from premise.check import rebound

ROOT = Path(__file__).resolve().parent.parent
os.environ["GIT_NO_LAZY_FETCH"] = "1"  # every blob is fetched in a batch first; a missing one is an error, not a fetch
UNPARSED = set()


class Repo:
    def __init__(self, repo, out):
        self.repo, self.root = repo, out / "clone"
        if not self.root.exists():
            r = self.run("git", "-c", "core.hooksPath=/dev/null", "-c", "maintenance.auto=false", "-c", "gc.auto=0",
                         "clone", "-q", "--no-checkout", "--filter=blob:none", "--no-recurse-submodules",
                         f"https://github.com/{repo}.git", str(self.root), cwd=out, lazy=True)
            if r.returncode:
                sys.exit(f"pairs.py: could not clone {repo}: {r.stderr.decode(errors='replace').strip()}")
        for k, v in (("core.hooksPath", "/dev/null"), ("maintenance.auto", "false"), ("gc.auto", "0")):
            self.git("config", k, v)
        self.branch = self.git("symbolic-ref", "--short", "refs/remotes/origin/HEAD").split("/", 1)[1]

    def run(self, *a, cwd=None, lazy=False, input=None):
        env = {**os.environ, "GIT_NO_LAZY_FETCH": "0" if lazy else "1", "GIT_LFS_SKIP_SMUDGE": "1",
               **{f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "pairs"), ("EMAIL", "pairs@localhost"))}}
        return subprocess.run(a, cwd=cwd or self.root, capture_output=True, text=input is not None or None, env=env, input=input)

    def git(self, *a, lazy=False):
        r = self.run("git", "-c", "core.hooksPath=/dev/null", *a, lazy=lazy)
        return r.stdout.decode(errors="replace").strip()

    def blob(self, rev, path):
        r = self.run("git", "cat-file", "blob", f"{rev}:{path}")
        return r.stdout.decode(errors="replace") if r.returncode == 0 else None

    def fetch_blobs(self, oids):
        """Fetch the objects among `oids` that are not here, in batches. Returns how many were missing."""
        oids = sorted({o for o in oids if o and set(o) != {"0"}})
        if not oids:
            return 0
        r = self.run("git", "cat-file", "--batch-check", input="\n".join(oids) + "\n")
        miss = [l.split()[0] for l in r.stdout.splitlines() if l.endswith("missing")]
        for i in range(0, len(miss), 500):
            self.git("-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "--no-tags", "--no-write-fetch-head",
                     "--recurse-submodules=no", "--filter=blob:none", "origin", *miss[i:i + 500], lazy=True)
        return len(miss)

    def tree_blobs(self, *revs, py=False):
        return {l.split()[2] for rev in revs for l in self.git("ls-tree", "-r", rev).splitlines()
                if l.split()[1] == "blob" and (not py or l.endswith(".py"))}


def list_prs(repo, base, days, limit):
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
    q = ("query($q:String!,$c:String){search(query:$q,type:ISSUE,first:50,after:$c){issueCount pageInfo{hasNextPage endCursor}"
         " nodes{... on PullRequest{number title url updatedAt headRefOid}}}}")
    prs, cursor, total = [], None, 0
    while len(prs) < limit:
        args = ["gh", "api", "graphql", "-f", f"query={q}", "-f",
                f"q=repo:{repo} is:pr is:open draft:false base:{base} updated:>={since} sort:updated-desc"]
        for _ in range(4):
            r = subprocess.run(args + (["-f", f"c={cursor}"] if cursor else []), capture_output=True, text=True)
            if r.returncode == 0:
                break
            time.sleep(5)
        else:
            sys.exit(f"pairs.py: `gh api graphql` failed four times: {r.stderr.strip()}")
        s = json.loads(r.stdout)["data"]["search"]
        total, prs = s["issueCount"], prs + s["nodes"]
        if not s["pageInfo"]["hasNextPage"]:
            break
        cursor = s["pageInfo"]["endCursor"]
    return prs[:limit], total, since


def parse(src, path):
    try:
        return ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        UNPARSED.add(path)
        return None


def defs(src, path):
    """{qualname: (node, source)} of top-level functions and classes and their methods; a name defined twice: None."""
    mod = parse(src, path)
    if mod is None:
        return None
    out, lines = {}, src.splitlines(keepends=True)

    def walk(body, prefix):
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                q = prefix + n.name
                start = min([n.lineno] + [d.lineno for d in n.decorator_list])
                out[q] = None if q in out else (n, "".join(lines[start - 1:n.end_lineno]))
                if isinstance(n, ast.ClassDef):
                    walk(n.body, q + ".")
    walk(mod.body, "")
    return out


def incompatible(o, n):
    """Ways a call that binds to contract `o` may not bind to `n` (premise.contract.of shapes)."""
    why, was, now = [], set(o["params"]) | set(o["kwonly"]), set(n["params"]) | set(n["kwonly"])
    why += [f"parameter `{p}` removed or renamed" for p in o["params"] + o["kwonly"] if p not in now and not n["kwarg"]]
    why += [f"new required parameter `{p}`" for p in n["params"] + n["kwonly"] if p not in was and p not in n["defaults"]]
    why += [f"`{p}` lost its default" for p in n["params"] + n["kwonly"] if p in was and p in o["defaults"] and p not in n["defaults"]]
    why += [f"`{p}` moved" for i, p in enumerate(o["params"]) if p in n["params"] and n["params"].index(p) != i][:1]
    why += [f"`{p}` became keyword-only" for p in o["params"] if p in n["kwonly"]]
    why += ["*args removed"] * (o["vararg"] and not n["vararg"]) + ["**kwargs removed"] * (o["kwarg"] and not n["kwarg"])
    return why


def shape(c):
    return None if c is None else {k: c[k] for k in ("params", "kwonly", "defaults", "vararg", "kwarg", "first")}


def extract(R, tip, n):
    """CHANGED (definitions whose calls may stop binding) and CALLS (calls in added lines) of PR `n` against its fork."""
    head = R.git("rev-parse", "-q", "--verify", f"refs/pr/{n}^{{commit}}")
    fork = head and R.git("merge-base", tip, head)
    if not fork:
        return None
    files = []
    for line in R.git("diff", "--raw", "-M", "--no-abbrev", fork, head, "--", "*.py").splitlines():
        if line.startswith(":"):
            meta, *paths = line.split("\t")
            files.append((meta.split()[-1][0], paths[0], paths[-1]))
    added, cur = defaultdict(set), None
    for line in R.git("diff", "-U0", "--no-color", "-M", fork, head, "--", "*.py").splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@") and cur:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            added[cur].update(range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1)))
    changed, calls = [], []
    for st, old_path, new_path in files:
        old = R.blob(fork, old_path) if st != "A" else None
        new = R.blob(head, new_path) if st != "D" else None
        od = defs(old, old_path) if old is not None else {}
        nd = defs(new, new_path) if new is not None else {}
        for q, v in (od or {}).items():
            leaf = q.rsplit(".", 1)[-1]
            if v is None or leaf.startswith("test") or leaf == "__init__" or nd is None:
                continue
            nv = nd.get(q, "gone")
            if nv == "gone":
                kept = "." not in q and new is not None and rebound(new.encode(), q)
                if not kept:
                    changed.append({"q": q, "leaf": leaf, "path": new_path, "why": ["removed"], "old": shape(contract.of(v[1])), "new": None})
            elif nv is not None and nv[1] != v[1]:
                oc, nc = contract.of(v[1]), contract.of(nv[1])
                why = oc and nc and incompatible(oc, nc)
                if why:
                    changed.append({"q": q, "leaf": leaf, "path": new_path, "why": why, "old": shape(oc), "new": shape(nc)})
        if new is not None and added.get(new_path):
            tree = parse(new, new_path)
            for c in ast.walk(tree) if tree else ():
                if isinstance(c, ast.Call) and c.lineno in added[new_path]:
                    f = c.func
                    leaf = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                    if leaf:
                        calls.append({"leaf": leaf, "path": new_path, "line": c.lineno, "bare": isinstance(f, ast.Name),
                                      "nargs": len(c.args), "kw": sorted(k.arg for k in c.keywords if k.arg),
                                      "star": any(isinstance(a, ast.Starred) for a in c.args) or any(k.arg is None for k in c.keywords),
                                      "text": ast.unparse(c)[:300]})
    return {"pr": n, "head": head, "fork": fork, "changed": changed, "calls": calls}


def binds(call, c):
    """Does a call of this shape bind to contract `c` (premise.contract.fits on the recorded shape)? None: cannot tell."""
    if c is None or call["star"]:
        return None
    params = ([c["first"]] if c.get("first") and call["bare"] else []) + list(c["params"])
    given = set(call["kw"])
    if call["nargs"] > len(params) and not c["vararg"] or given & set(params[:call["nargs"]]):
        return False
    if not c["kwarg"] and given - set(params) - set(c["kwonly"]):
        return False
    return all(p in given for p in params[call["nargs"]:] + c["kwonly"] if p not in c["defaults"])


def reaches(R, head, path, d, call):
    """Loose: B's file is A's file, or imports the name, its class or its module from A's module (or a package of it)."""
    if call["path"] == d["path"]:
        return True
    tree = parse(R.blob(head, call["path"]) or "", call["path"])
    pkg, imp = call["path"].rsplit("/", 1)[0].split("/") if "/" in call["path"] else [], defaultdict(set)
    for n in ast.walk(tree) if tree else ():
        if isinstance(n, ast.ImportFrom):
            mod = ".".join([*(pkg[:len(pkg) - n.level + 1] if n.level else []), *([n.module] if n.module else [])])
            for a in n.names:
                imp[a.asname or a.name] |= {mod, f"{mod}.{a.name}"}
        elif isinstance(n, ast.Import):
            for a in n.names:
                imp[a.asname or a.name.split(".")[0]].add(a.name if a.asname else a.name.split(".")[0])
    moda = d["path"].removesuffix(".py").removesuffix("/__init__").replace("/", ".").removeprefix("src.")
    hit = lambda name: any(m == moda or moda.startswith(m + ".") or m.endswith("." + moda) for m in imp.get(name, ()))
    top, method = d["q"].split(".")[0], "." in d["q"]
    root = call["text"].split(".")[0].split("(")[0]
    return hit(top) if method else hit(call["leaf"]) if call["bare"] else hit(root)


# --- the independent check: resolve B's call in the merged tree and bind it with inspect.Signature ---
def find_def(read, modpath, path, name, depth=0):
    mod = parse(read(path) or "", path) if path else None
    if mod is None or depth > 5:
        return None
    hit = None
    for n in mod.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name:
            hit = (path, name, n)
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            v = n.value
            hit = ("alias", v.id) if isinstance(v, ast.Name) and v.id != name else ("value", ast.unparse(v)[:60])
    for n in ast.walk(mod) if hit is None else ():
        if isinstance(n, (ast.ImportFrom, ast.Import)):
            for a in n.names:
                if (a.asname or a.name.split(".")[0]) == name:
                    if isinstance(n, ast.Import):
                        return ("module", modpath(a.name if a.asname else a.name.split(".")[0]))
                    pkg = path.rsplit("/", 1)[0].split("/")
                    m = ".".join([*(pkg[:len(pkg) - n.level + 1] if n.level else []), *([n.module] if n.module else [])]).removeprefix("src.")
                    sub = modpath(f"{m}.{a.name}")
                    if sub and find_def(read, modpath, modpath(m), a.name, depth + 1) is None:
                        return ("module", sub)
                    return find_def(read, modpath, modpath(m), a.name, depth + 1) or ("unresolved", f"{m}.{a.name}")
    if hit and hit[0] == "alias":
        return find_def(read, modpath, path, hit[1], depth + 1)
    return hit


def method(read, modpath, path, cls, name, depth=0):
    for n in cls.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name:
            return (path, f"{cls.name}.{name}", n)
    for b in cls.bases if depth < 5 else ():
        d = isinstance(b, ast.Name) and find_def(read, modpath, path, b.id)
        if d and len(d) == 3 and isinstance(d[2], ast.ClassDef):
            r = method(read, modpath, d[0], d[2], name, depth + 1)
            if r:
                return r
    return None


def signature(fn, drop_first):
    a, P = fn.args, inspect.Parameter
    ps = [P(x.arg, P.POSITIONAL_ONLY) for x in a.posonlyargs] + [P(x.arg, P.POSITIONAL_OR_KEYWORD) for x in a.args]
    ps = [p.replace(default=None) if i >= len(ps) - len(a.defaults) else p for i, p in enumerate(ps)]
    ps += [P(a.vararg.arg, P.VAR_POSITIONAL)] if a.vararg else []
    ps += [P(x.arg, P.KEYWORD_ONLY, **({} if d is None else {"default": None})) for x, d in zip(a.kwonlyargs, a.kw_defaults)]
    ps += [P(a.kwarg.arg, P.VAR_KEYWORD)] if a.kwarg else []
    return inspect.Signature(ps[1:] if drop_first and ps else ps)


def independent(R, tree, cand):
    """('does not fit' | 'fits' | 'other definition' | 'cannot tell', detail) for B's call in the merged tree."""
    cache = {}

    def read(p):
        if p not in cache:
            cache[p] = R.blob(tree, p)
        return cache[p]

    def modpath(dotted):
        b = dotted.replace(".", "/")
        return next((p for p in (f"{b}.py", f"{b}/__init__.py", f"src/{b}.py", f"src/{b}/__init__.py") if read(p) is not None), None)

    c, d = cand["call"], cand["def"]
    mod = parse(read(c["path"]) or "", c["path"])
    hits = [n for n in ast.walk(mod) if isinstance(n, ast.Call) and ast.unparse(n)[:300] == c["text"]] if mod else []
    if not hits:
        return "cannot tell", "the call is not in the merged file as written"
    out = []
    for call in hits:
        f = call.func
        chain, body = [], mod.body
        while (n := next((x for x in body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                          and x.lineno <= call.lineno <= x.end_lineno), None)):
            chain.append(n); body = n.body
        cls = next((x for x in reversed(chain) if isinstance(x, ast.ClassDef)), None)
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            out.append(("cannot tell", "*args or **kwargs at the call")); continue
        if isinstance(f, ast.Name):
            local = [x for fn in chain if not isinstance(fn, ast.ClassDef) for x in ast.walk(fn) if x not in chain
                     and (isinstance(x, (ast.arg, ast.FunctionDef, ast.AsyncFunctionDef)) and getattr(x, "arg", getattr(x, "name", None)) == f.id
                          or isinstance(x, (ast.ImportFrom, ast.Import)) and any((a.asname or a.name) == f.id for a in x.names))]
            r = ("cannot tell", f"`{f.id}` is bound inside the function") if local else find_def(read, modpath, c["path"], f.id)
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in ("self", "cls") and cls:
            r = method(read, modpath, c["path"], cls, f.attr) or ("missing method", f"{cls.name}.{f.attr}")
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            m = find_def(read, modpath, c["path"], f.value.id)
            r = (find_def(read, modpath, m[1], f.attr) if m and m[0] == "module" else
                 method(read, modpath, m[0], m[2], f.attr) if m and len(m) == 3 and isinstance(m[2], ast.ClassDef) else
                 ("cannot tell", f"receiver `{f.value.id}`"))
        else:
            r = ("cannot tell", "call through an expression")
        if r is None:
            out.append(("does not fit", f"`{ast.unparse(f)}` is defined nowhere the merged file can reach")); continue
        if r[0] in ("cannot tell", "value", "module", "unresolved", "alias"):
            out.append(("cannot tell", str(r[1]))); continue
        if r[0] == "missing method":
            out.append(("cannot tell", f"{r[1]} not found on the class or its bases in reach: check by hand")); continue
        path, qual, node = r
        same = path == d["path"] and qual == d["q"]
        if isinstance(node, ast.ClassDef):
            init = method(read, modpath, path, node, "__init__")
            if not init:
                out.append(("cannot tell" if same else "other definition", f"{qual} has no readable __init__")); continue
            sig = signature(init[2], True)
        else:
            sig = signature(node, "." in qual and not isinstance(f, ast.Name)
                            and not any(ast.unparse(x) == "staticmethod" for x in node.decorator_list))
        try:
            sig.bind(*range(len(call.args)), **{k.arg: 0 for k in call.keywords})
            v = "fits"
        except TypeError as e:
            v = f"does not fit: {e}"
        out.append(("does not fit" if same and v != "fits" else "fits" if same else "other definition",
                    f"{path}:{node.lineno} {qual}{sig}; call at line {call.lineno}: {v}"))
    for want in ("does not fit", "fits", "other definition"):
        if any(o[0] == want for o in out):
            return next(o for o in out if o[0] == want)
    return out[0]


def merge(R, ours, theirs):
    """(exit, tree) of `git merge-tree --write-tree ours theirs`, after fetching the blobs git needs for it."""
    mb = R.git("merge-base", ours, theirs)
    sides = [{l.split("\t")[1]: l.split()[2:5] for l in R.git("diff", "--raw", "--no-abbrev", "--no-renames", mb, s).splitlines()
              if l.startswith(":")} for s in (ours, theirs)]
    both = set(sides[0]) & set(sides[1])
    R.fetch_blobs(o for s in sides for p, (a, b, st) in s.items() if p in both or st[0] in "AD" for o in (a, b))
    r = R.run("git", "merge-tree", "--write-tree", ours, theirs)  # not --quiet: it can call a conflicting merge clean
    return r.returncode, r.stdout.decode().split("\n")[0].strip()


def premise_check(R, out, base, head, name):
    """Exit code and report of `premise check --from-git --base <base>` on `head`, in a temporary worktree."""
    R.fetch_blobs(R.tree_blobs(head, base, R.git("merge-base", base, head)))
    R.git("branch", "-f", f"pairs-base-{name}", base)
    R.git("branch", "-f", f"pairs-head-{name}", head)
    wt, store = out / "wt" / name, Path(tempfile.mkdtemp(prefix="store-", dir=out))
    R.git("worktree", "add", "-f", str(wt), f"pairs-head-{name}")
    try:
        # `python -m` would put the worktree (the scanned repository) first on sys.path; drop it before importing anything.
        run_premise = "import sys; sys.path[:] = [p for p in sys.path if p not in ('', '.')]; import runpy; runpy.run_module('premise', run_name='__main__', alter_sys=True)"
        p = subprocess.run([sys.executable, "-c", run_premise, "check", "--from-git", "--base", f"pairs-base-{name}"], cwd=wt,
                           capture_output=True, text=True, timeout=900,
                           env={**os.environ, "PREMISE_STORE": str(store), "PREMISE_TELL": "0", "NO_COLOR": "1", "COLUMNS": "200",
                                "PYTHONPATH": str(ROOT)})
        return p.returncode, p.stdout + p.stderr[-2000:]
    except subprocess.TimeoutExpired:
        return None, "timeout"
    finally:
        R.git("worktree", "remove", "--force", str(wt))
        shutil.rmtree(store, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", help="GitHub repository, owner/name")
    ap.add_argument("--days", type=int, default=30, help="pull requests updated in the last DAYS days (default 30)")
    ap.add_argument("--limit", type=int, default=1000, help="at most LIMIT pull requests (default 1000)")
    ap.add_argument("--out", type=Path, help="output directory (default bench/run/pairs/<owner>__<repo>)")
    ap.add_argument("--no-premise", action="store_true", help="do not run premise check on clean pairs")
    a = ap.parse_args()
    if not shutil.which("gh"):
        sys.exit("pairs.py needs the GitHub CLI `gh` (https://cli.github.com), signed in with `gh auth login`.")
    if subprocess.run(["gh", "auth", "status"], capture_output=True).returncode:
        sys.exit("pairs.py: `gh` is not signed in to github.com. Run `gh auth login` first.")
    v = re.match(r"git version (\d+)\.(\d+)", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout)
    if not v or (int(v[1]), int(v[2])) < (2, 38):
        sys.exit("pairs.py needs git 2.38 or newer for `git merge-tree --write-tree`.")
    out =(a.out or ROOT / "bench" / "run" / "pairs" / a.repo.replace("/", "__")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    started = time.strftime("%Y-%m-%d %H:%M:%S %z")
    R = Repo(a.repo, out)
    prs, total, since = list_prs(a.repo, R.branch, a.days, a.limit)
    refs = [f"+refs/pull/{p['number']}/head:refs/pr/{p['number']}" for p in prs]
    R.git("fetch", "-q", "--filter=blob:none", "--no-tags", "--no-recurse-submodules", "origin",
          f"+refs/heads/{R.branch}:refs/remotes/origin/{R.branch}", lazy=True)
    for i in range(0, len(refs), 100):
        R.git("fetch", "-q", "--filter=blob:none", "--no-tags", "--no-recurse-submodules", "origin", *refs[i:i + 100], lazy=True)
    tip = R.git("rev-parse", f"origin/{R.branch}")
    oids = []
    for p in prs:
        h = R.git("rev-parse", "-q", "--verify", f"refs/pr/{p['number']}^{{commit}}")
        f = h and R.git("merge-base", tip, h)
        oids += [o for l in (R.git("diff", "--raw", "-M", "--no-abbrev", f, h, "--", "*.py").splitlines() if f else [])
                 if l.startswith(":") for o in l.split()[2:4]]
    R.fetch_blobs(oids)
    info = {p["number"]: p for p in prs}
    rows = [x for x in (extract(R, tip, p["number"]) for p in prs) if x and (x["changed"] or x["calls"])]
    considered = len(rows)
    by_leaf = defaultdict(list)
    for x in rows:
        for d in x["changed"]:
            by_leaf[d["leaf"]].append((x, d))
    cands = {}
    for b in rows:
        for call in b["calls"]:
            for x, d in by_leaf.get(call["leaf"], ()):
                if x["pr"] == b["pr"]:
                    continue
                ok = binds(call, d["old"]) is not False if d["new"] is None else (binds(call, d["old"]) is True and binds(call, d["new"]) is False)
                if ok and reaches(R, b["head"], call["path"], d, call):
                    cands.setdefault((x["pr"], b["pr"]), []).append({"def": d, "call": call})
    results = []
    for (A, B), cs in cands.items():
        ah, bh = next(x["head"] for x in rows if x["pr"] == A), next(x["head"] for x in rows if x["pr"] == B)
        row = {"repo": a.repo, "tip": tip, "A": A, "B": B, "A_url": info[A]["url"], "B_url": info[B]["url"],
               "A_title": info[A]["title"], "B_title": info[B]["title"], "A_head": ah, "B_head": bh}
        e1, t1 = merge(R, tip, ah)
        e2, t2 = merge(R, tip, bh)
        if e1 == 0:
            row["tip_A"] = R.git("commit-tree", t1, "-p", tip, "-p", ah, "-m", f"tip + #{A}")
            row["merge_AB_exit"], row["tree"] = merge(R, row["tip_A"], bh)
        if e2 == 0:
            row["tip_B"] = R.git("commit-tree", t2, "-p", tip, "-p", bh, "-m", f"tip + #{B}")
            row["merge_BA_exit"], row["tree_BA"] = merge(R, row["tip_B"], ah)
        row["clean_both"] = row.get("merge_AB_exit") == 0 and row.get("merge_BA_exit") == 0
        row["calls"] = []
        for c in cs:
            v = independent(R, row["tree"], c) if row["clean_both"] else ("not checked", "a merge conflicts")
            row["calls"].append({"def": f"{c['def']['path']}:{c['def']['q']}", "change": c["def"]["why"],
                                 "call": f"{c['call']['path']}:{c['call']['line']}", "text": c["call"]["text"][:200],
                                 "independent": v[0], "detail": v[1]})
        row["independent"] = next((v for v in ("does not fit", "cannot tell", "fits", "other definition")
                                   if any(c["independent"] == v for c in row["calls"])), "not checked")
        if row["clean_both"] and not a.no_premise:
            row["premise_exit"], report = premise_check(R, out, row["tip_A"], bh, f"{A}-{B}")
            (out / "reports").mkdir(exist_ok=True)
            (out / "reports" / f"{A}-{B}.txt").write_text(report)
        results.append(row)
        print(A, B, "clean both" if row["clean_both"] else "conflict", row["independent"], row.get("premise_exit"), flush=True)
    with open(out / "rows.jsonl", "w") as w:
        for row in results:
            w.write(json.dumps(row) + "\n")
    lines = [f"# Pairs of open pull requests: {a.repo}", "",
             f"Run {started}; default branch `{R.branch}` at `{tip}`. Open, non-draft pull requests into it updated since {since} "
             f"(GitHub counted {total}; first {len(prs)} listed, most recently updated first); {considered} touch Python files "
             f"and change a function or add a call; {len(cands)} candidate pairs; "
             f"{sum(r['clean_both'] for r in results)} merge without a conflict in both orders.", "",
             f"Python files this interpreter ({sys.version.split()[0]}) could not parse, skipped: {len(UNPARSED)}"
             + (f" (for example `{sorted(UNPARSED)[0]}`; run under a newer Python to read them)" if UNPARSED else ""), "",
             "| A | B | both orders merge | independent check | premise check exit | function A changes | call B adds |",
             "|---|---|---|---|---|---|---|"]
    for r in sorted(results, key=lambda r: (not r["clean_both"], r["independent"] != "does not fit")):
        c = next((c for c in r["calls"] if c["independent"] == r["independent"]), r["calls"][0])
        lines.append(f"| [#{r['A']}]({r['A_url']}) | [#{r['B']}]({r['B_url']}) | {'yes' if r['clean_both'] else 'no'} | "
                     f"{r['independent']} | {r.get('premise_exit', '')} | `{c['def']}`: {'; '.join(c['change'])} | `{c['call']}` |")
    lines += ["", "A row is a candidate, not a finding: read the definition and the call in the merged tree (`git show <tree>:<file>`) "
              "before reporting it. Heads move; each row is true for the commits it names."]
    (out / "pairs.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {out / 'pairs.md'} and {out / 'rows.jsonl'}; {len(UNPARSED)} files did not parse under Python {sys.version.split()[0]}")


if __name__ == "__main__":
    main()
