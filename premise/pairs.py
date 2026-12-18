"""premise pairs: which pairs of unmerged branches leave a call that does not work once both are merged.

    premise pairs [--base main] [--branch NAME ...] [--json]
    premise pairs owner/repo [--days 30] [--limit 1000] [--out DIR] [--pr N] [--json]

Where the branches come from is the only difference between the two forms:
- With no repository named: the branches of the git repository in the current directory. Every local branch
  that has commits the base does not have, or the branches named with --branch. This is the case of several
  agents working in parallel, each on its own branch or worktree, nothing merged yet. Only commits are read:
  uncommitted edits in a worktree are not seen.
- owner/repo: the open, non-draft pull requests into a GitHub repository's default branch (with --pr N: into
  the base of pull request N), updated in the last
  --days days, most recently updated first, up to --limit. Needs git 2.38 or newer and the GitHub CLI `gh`,
  signed in. `gh` only lists pull requests; their heads (refs/pull/N/head) are fetched into Premise's own
  blobless clone under --out. With --pr N, only the pairs that include pull request N are checked (N is read
  even when it is a draft or older than --days); this is what the GitHub Action runs on each pull request.

For each ordered pair (A, B) of branches: A changes a function so that an existing call may no longer bind (a
parameter removed or renamed, a new required one, a default removed, a parameter moved or made keyword-only,
*args or **kwargs removed, or the function removed), and B adds a call to that name whose arguments bind to A's
old parameters and not to A's new ones, in A's file or in a file that imports the name from A's module. Such a
pair is merged in both orders with `git merge-tree --write-tree` (the base with A and then B, the base with B
and then A). When both merges are clean, two checks read the merged code:
- `premise check --from-git` on B's head, with the base merged with A as its base; and
- an independent check that does not use Premise: B's call is resolved by name in the merged tree and its
  arguments are bound to the definition it reaches with inspect.Signature.bind.
When one says the call does not fit and the other does not say it fits, the pair breaks. When they disagree,
the pair is reported as "cannot tell". Functions that both branches of a pair changed are listed too, with
whether git merges the two branches without a conflict.

What it writes:
- In the repository here: git objects only. `git merge-tree --write-tree` writes trees and blobs, and
  `git commit-tree` writes one merge commit per merge; no ref points to them. It never checks out, creates,
  moves or deletes a branch or any other ref, and never reads or writes the index or the working tree. For
  each pair that merges cleanly it adds one detached worktree under the system temp directory
  (`git worktree add --detach`, git hooks off), runs `premise check` there with its store in the same temp
  directory, and removes both (`git worktree remove --force`) when that check ends, also on an error or Ctrl-C.
- owner/repo: a blobless clone under --out (default <system temp>/premise-pairs/<owner>__<repo>), reused by the
  next run, with git maintenance, gc and hooks off; worktrees and stores as above. Nothing is written to GitHub.
It never imports, installs or runs the code it reads: Python files are parsed with `ast`.

Exit status: 0 when no pair breaks, 1 when at least one does, 2 on a usage or environment error.

--json prints one object:
  {"source": "local" | "github", "repository": path | "owner/name", "base": name, "base_commit": sha,
   "branches": [{"name", "head", "url", "title"}],        url and title: null for local branches
   "pairs": [{"a", "b", "verdict", "merges_cleanly", "premise_check_exit", "calls": [
       {"function", "change", "was", "now", "file", "line", "call", "verdict",
        "premise_check", "premise_check_detail", "independent", "detail", "reached_from"}]}],
   "both_changed": [{"a", "b", "function", "merges_cleanly"}],
   "counts": {"branches", "pairs_checked", "breaks", "breaks_reached", "conflicts", "cannot_tell", "fits", "both_changed"},
   "not_read": [Python files this interpreter could not parse],
   "no_head": [numbers of listed pull requests with no head ref on GitHub, left out; owner/repo only]}
A pair's "a" changes the function and "b" adds the call. verdict: breaks | cannot tell | fits (neither check
says a call does not fit) | conflicts (a merge in one order or the other conflicts; nothing else is checked). "function" is path#qualname, as
premise check names it; "change" lists how the parameters changed; "was" and "now" are its def lines (now: null
when removed); "file", "line" and "call" are where b adds the call and its text. Per call, "verdict" is as for
the pair, and "premise_check" and "independent" are the two checks' verdicts (does not fit | fits | cannot tell;
independent can also be "other definition": the call reaches another function of that name), null when not
run; "premise_check_detail" and "detail" say what each read. "reached_from": code b adds that calls, through up to
six of b's functions, b's code that makes the call (from premise check's graph): [{"file", "chain": [path#name, ...,
the function a changed]}], code before tests. "breaks_reached": breaking pairs with such code.
"premise_check_exit" is premise check's exit status, null when it did not run.
"""
import argparse
import ast
import functools
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import warnings
from collections import defaultdict
from pathlib import Path

from . import contract, openprs
from .check import rebound

PACKAGE_PARENT = Path(__file__).resolve().parent.parent  # put on PYTHONPATH for the premise check it runs
DOCS = "https://premise.anshdawda.me/docs#pairs-of-open-pull-requests"
UNPARSED = set()  # Python files this interpreter could not parse, in the current scan


class Repo:
    """git in one repository. clone=True: Premise's own blobless clone, whose missing blobs it fetches in
    batches. clone=False: the user's repository, which is never fetched into; missing objects are an error."""

    def __init__(self, root, clone=False):
        self.root, self.clone = Path(root), clone

    def prepare(self, ids):
        """Make the commits and Python blobs of these items readable. Local branches already are; github() replaces
        this for its clone, which fetches pull requests only when they are read."""

    def run(self, *a, cwd=None, lazy=False, input=None):
        env = {**os.environ, "GIT_NO_LAZY_FETCH": "0" if lazy else "1", "GIT_LFS_SKIP_SMUDGE": "1",
               **{f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "pairs"), ("EMAIL", "pairs@localhost"))}}
        return subprocess.run(a, cwd=cwd or self.root, capture_output=True, text=input is not None or None, env=env, input=input)

    def git(self, *a, lazy=False):
        r = self.run("git", "-c", "core.hooksPath=/dev/null", *a, lazy=lazy)
        return r.stdout.decode(errors="replace").strip()

    def must(self, *a):
        """git's output, or RuntimeError: for reads where an empty answer would be taken as "nothing changed"."""
        r = self.run("git", "-c", "core.hooksPath=/dev/null", *a)
        if r.returncode:
            raise RuntimeError(f"git {a[0]} failed in {self.root}: {r.stderr.decode(errors='replace').strip()}")
        return r.stdout.decode(errors="replace").strip()

    def diff_blobs(self, fork, head):
        """The blobs of the Python files a branch adds, changes or deletes. --no-renames lists both sides of a
        rename, which `diff -M` needs to read to find it: without them it fails in a blobless clone."""
        return [o for line in self.must("diff", "--raw", "--no-renames", "--no-abbrev", fork, head, "--", "*.py").splitlines()
                if line.startswith(":") for o in line.split()[2:4]]

    def blob(self, rev, path):
        r = self.run("git", "cat-file", "blob", f"{rev}:{path}")
        return r.stdout.decode(errors="replace") if r.returncode == 0 else None

    def fetch_blobs(self, oids):
        """Fetch the objects among `oids` that are not here, in batches. Returns how many were missing."""
        oids = sorted({o for o in oids if o and set(o) != {"0"}})
        if not oids or not self.clone:
            return 0
        r = self.run("git", "cat-file", "--batch-check", input="\n".join(oids) + "\n")
        miss = [line.split()[0] for line in r.stdout.splitlines() if line.endswith("missing")]
        for i in range(0, len(miss), 500):
            r = self.run("git", "-c", "core.hooksPath=/dev/null", "-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q",
                         "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "origin",
                         *miss[i:i + 500], lazy=True)
            if r.returncode:
                raise RuntimeError(f"could not fetch {len(miss[i:i + 500])} objects: {r.stderr.decode(errors='replace').strip()}")
        return len(miss)

    def tree_blobs(self, *revs, py=False):
        return {line.split()[2] for rev in revs for line in self.git("ls-tree", "-r", rev).splitlines()
                if line.split()[1] == "blob" and (not py or line.endswith(".py"))}


def need_git():
    v = re.match(r"git version (\d+)\.(\d+)", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout)
    if not v or (int(v[1]), int(v[2])) < (2, 38):
        raise RuntimeError("needs git 2.38 or newer, for `git merge-tree --write-tree`")


def local(cwd, base="main", names=None):
    """(Repo, base commit, branches, about) for the branches of the repository at `cwd`. Reads only."""
    need_git()
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True)
    if top.returncode:
        raise RuntimeError(f"{cwd} is not in a git repository; to read a GitHub repository's pull requests, name it: premise pairs owner/repo")
    R = Repo(top.stdout.strip())
    tip = R.git("rev-parse", "-q", "--verify", f"{base}^{{commit}}")
    if not tip:
        raise RuntimeError(f"no branch or commit named '{base}' in {R.root}; name the base with --base")
    if names:
        heads = {n: R.git("rev-parse", "-q", "--verify", f"{n}^{{commit}}") for n in dict.fromkeys(names)}
        missing = [n for n, h in heads.items() if not h]
        if missing:
            raise RuntimeError(f"no branch named {', '.join(missing)} in {R.root}")
    else:
        heads = dict(line.rsplit(" ", 1) for line in R.git("for-each-ref", "--format=%(refname:short) %(objectname)",
                                                      "refs/heads").splitlines())
        heads = {n: h for n, h in heads.items() if R.git("rev-list", "--count", f"{tip}..{h}") not in ("", "0")}
    items = [{"id": n, "name": n, "url": None, "title": None, "head": h} for n, h in heads.items()]
    return R, tip, items, {"source": "local", "repository": str(R.root), "base": base}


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
            raise RuntimeError(f"`gh api graphql` failed four times: {r.stderr.strip()}")
        s = json.loads(r.stdout)["data"]["search"]
        total, prs = s["issueCount"], prs + s["nodes"]
        if not s["pageInfo"]["hasNextPage"]:
            break
        cursor = s["pageInfo"]["endCursor"]
    return prs[:limit], total, since


def remote_heads(R, numbers):
    """The pull request numbers among `numbers` whose refs/pull/N/head exists on origin."""
    have = set()
    for i in range(0, len(numbers), 200):
        out = R.git("ls-remote", "origin", *(f"refs/pull/{n}/head" for n in numbers[i:i + 200]), lazy=True)
        have |= {int(line.split()[1].split("/")[2]) for line in out.splitlines()}
    return have


def github(repo, out, days=30, limit=1000, pr=None):
    """(Repo, tip, pull requests, about) for a GitHub repository's open pull requests, in a clone under `out`.
    pr: a pull request number to include even if the search leaves it out (a draft, or not updated lately)."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise RuntimeError(f"'{repo}' is not a GitHub repository name of the form owner/name")
    need_git()
    if not shutil.which("gh"):
        raise RuntimeError("reading pull requests needs the GitHub CLI `gh` (https://cli.github.com), signed in with `gh auth login`")
    if subprocess.run(["gh", "auth", "status"], capture_output=True).returncode:
        raise RuntimeError("`gh` is not signed in to github.com; run `gh auth login` first")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    R = Repo(out / "clone", clone=True)
    if not R.root.exists():
        r = R.run("git", "-c", "core.hooksPath=/dev/null", "-c", "maintenance.auto=false", "-c", "gc.auto=0",
                  "clone", "-q", "--no-checkout", "--filter=blob:none", "--no-recurse-submodules",
                  f"https://github.com/{repo}.git", str(R.root), cwd=out, lazy=True)
        if r.returncode:
            raise RuntimeError(f"could not clone {repo}: {r.stderr.decode(errors='replace').strip()}")
    for k, v in (("core.hooksPath", "/dev/null"), ("maintenance.auto", "false"), ("gc.auto", "0")):
        R.git("config", k, v)
    branch = R.git("symbolic-ref", "--short", "refs/remotes/origin/HEAD").split("/", 1)[1]
    if pr is not None:  # compared with the other open pull requests into its own base, which may not be the default
        r = subprocess.run(["gh", "api", f"repos/{repo}/pulls/{pr}", "--jq",
                            "{number, title, url: .html_url, state, base: .base.ref, headRefOid: .head.sha}"], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"could not read pull request #{pr} of {repo}: {r.stderr.strip()}")
        given = json.loads(r.stdout)
        if given["state"] != "open":
            raise RuntimeError(f"pull request #{pr} is {given['state']}; only open pull requests are compared")
        branch = given["base"]
    prs, total, since = list_prs(repo, branch, days, limit)
    if pr is not None and all(p["number"] != pr for p in prs):
        prs.append({k: given[k] for k in ("number", "title", "url", "headRefOid")})
    # A pull request can be listed with no head ref on GitHub (its source was deleted). One such ref fails the
    # whole `git fetch` it is in, so ask which heads exist first and leave the others out, saying so.
    have = remote_heads(R, [p["number"] for p in prs])
    missing = [p["number"] for p in prs if p["number"] not in have]
    if pr in missing:
        raise RuntimeError(f"pull request #{pr} has no head ref on GitHub, so it cannot be read")
    if missing:
        print(f"premise pairs: {len(missing)} pull request(s) have no head ref on GitHub and are left out: "
              + ", ".join(f"#{n}" for n in missing), file=sys.stderr)
    prs = [p for p in prs if p["number"] not in missing]

    def fetch(*refspecs):
        for i in range(0, len(refspecs), 100):
            r = R.run("git", "-c", "core.hooksPath=/dev/null", "fetch", "-q", "--filter=blob:none", "--no-tags",
                      "--no-recurse-submodules", "origin", *refspecs[i:i + 100], lazy=True)
            if r.returncode:  # an old refs/pr/N from an earlier run would otherwise be read as the current head
                raise RuntimeError(f"git fetch from {repo} failed: {r.stderr.decode(errors='replace').strip()}")

    fetch(f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    tip = R.git("rev-parse", f"origin/{branch}")
    # Each item's head is the one GitHub lists. A pull request is fetched, with the blobs of the Python files it
    # changes, only when the scan reads it: when it is not in the stored graph at that head, or is in a candidate pair.
    items = [{"id": p["number"], "name": f"#{p['number']}", "url": p["url"], "title": p["title"], "head": p["headRefOid"]}
             for p in prs]
    by_id, done = {it["id"]: it for it in items}, set()

    def prepare(ids):
        todo = [n for n in dict.fromkeys(ids) if n not in done]
        fetch(*(f"+refs/pull/{n}/head:refs/pr/{n}" for n in todo))
        oids = []
        for n in todo:
            h = R.git("rev-parse", "-q", "--verify", f"refs/pr/{n}^{{commit}}")
            by_id[n]["head"] = h  # pushed to since it was listed: read what was fetched
            f = h and R.git("merge-base", tip, h)
            oids += R.diff_blobs(f, h) if f else []
        R.fetch_blobs(oids)
        done.update(todo)

    R.prepare = prepare
    return R, tip, items, {"source": "github", "repository": repo, "base": branch, "total": total, "since": since,
                           "no_head": missing, "graph": out / "open-prs.rl"}


def parse(src, path):
    try:
        with warnings.catch_warnings():  # the scanned code's own warnings (invalid escapes) are not Premise's
            warnings.simplefilter("ignore")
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


def extract(R, tip, item):
    """For one branch against its fork from `tip`: CHANGED (definitions whose calls may stop binding), CALLS (calls
    on added lines) and EDITED ({(path, qualname)} of every existing function or method it changed or removed)."""
    head = item["head"]
    fork = head and R.git("merge-base", tip, head)
    if not fork:
        return None
    files = []
    for line in R.must("diff", "--raw", "-M", "--no-abbrev", fork, head, "--", "*.py").splitlines():
        if line.startswith(":"):
            meta, *paths = line.split("\t")
            files.append((meta.split()[-1][0], paths[0], paths[-1]))
    added, cur = defaultdict(set), None
    for line in R.must("diff", "-U0", "--no-color", "-M", fork, head, "--", "*.py").splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@") and cur:
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            added[cur].update(range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1)))
    changed, calls, edited = [], [], set()
    for st, old_path, new_path in files:
        old = R.blob(fork, old_path) if st != "A" else None
        new = R.blob(head, new_path) if st != "D" else None
        od = defs(old, old_path) if old is not None else {}
        nd = defs(new, new_path) if new is not None else {}
        for q, v in (od or {}).items():
            if v is None or nd is None:
                continue
            nv, leaf = nd.get(q, "gone"), q.rsplit(".", 1)[-1]
            if not isinstance(v[0], ast.ClassDef) and (nv == "gone" or nv is not None and nv[1] != v[1]):
                edited.add((new_path, q))  # functions only: a class's text changes with any of its methods
            if leaf.startswith("test") or leaf == "__init__":
                continue
            if nv == "gone":
                kept = "." not in q and new is not None and rebound(new.encode(), q)
                if not kept:
                    changed.append({"q": q, "leaf": leaf, "path": new_path, "why": ["removed"], "old": shape(contract.of(v[1])),
                                    "new": None, "was": contract.header(v[1]), "now": None})
            elif nv is not None and nv[1] != v[1]:
                oc, nc = contract.of(v[1]), contract.of(nv[1])
                why = oc and nc and incompatible(oc, nc)
                if why:
                    changed.append({"q": q, "leaf": leaf, "path": new_path, "why": why, "old": shape(oc), "new": shape(nc),
                                    "was": contract.header(v[1]), "now": contract.header(nv[1])})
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
    return {"pr": item["id"], "item": item, "head": head, "fork": fork, "changed": changed, "calls": calls, "edited": edited}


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
    imp = imports(R, head, call["path"])
    moda = d["path"].removesuffix(".py").removesuffix("/__init__").replace("/", ".").removeprefix("src.")
    def hit(name):
        return any(m == moda or moda.startswith(m + ".") or m.endswith("." + moda) for m in imp.get(name, ()))
    top, method = d["q"].split(".")[0], "." in d["q"]
    root = call["text"].split(".")[0].split("(")[0]
    return hit(top) if method else hit(call["leaf"]) if call["bare"] else hit(root)


@functools.lru_cache(maxsize=4096)
def imports(R, head, path):
    """{name bound by an import in `path` at `head`: {modules it may come from}}."""
    tree = parse(R.blob(head, path) or "", path)
    pkg, imp = path.rsplit("/", 1)[0].split("/") if "/" in path else [], defaultdict(set)
    for n in ast.walk(tree) if tree else ():
        if isinstance(n, ast.ImportFrom):
            mod = ".".join([*(pkg[:len(pkg) - n.level + 1] if n.level else []), *([n.module] if n.module else [])])
            for a in n.names:
                imp[a.asname or a.name] |= {mod, f"{mod}.{a.name}"}
        elif isinstance(n, ast.Import):
            for a in n.names:
                imp[a.asname or a.name.split(".")[0]].add(a.name if a.asname else a.name.split(".")[0])
    return imp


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
            chain.append(n)
            body = n.body
        cls = next((x for x in reversed(chain) if isinstance(x, ast.ClassDef)), None)
        if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
            out.append(("cannot tell", "*args or **kwargs at the call"))
            continue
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
            out.append(("does not fit", f"`{ast.unparse(f)}` is defined nowhere the merged file can reach"))
            continue
        if r[0] in ("cannot tell", "value", "module", "unresolved", "alias"):
            out.append(("cannot tell", str(r[1])))
            continue
        if r[0] == "missing method":
            out.append(("cannot tell", f"{r[1]} not found on the class or its bases in reach: check by hand"))
            continue
        path, qual, node = r
        same = path == d["path"] and qual == d["q"]
        if isinstance(node, ast.ClassDef):
            init = method(read, modpath, path, node, "__init__")
            if not init:
                out.append(("cannot tell" if same else "other definition", f"{qual} has no readable __init__"))
                continue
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


@functools.lru_cache(maxsize=None)
def merge(R, ours, theirs):
    """(exit, tree) of `git merge-tree --write-tree ours theirs`, after fetching the blobs git needs for it. Cached:
    a pull request in many candidate pairs is merged onto the base once (10 to 20 seconds each on odoo)."""
    mb = R.git("merge-base", ours, theirs)
    # Limit: a submodule (mode 160000) is a commit of another repository, which origin refuses to send: left out.
    sides = [{line.split("\t")[1]: line.split()[2:5] for line in R.git("diff", "--raw", "--no-abbrev", "--no-renames", mb, s).splitlines()
              if line.startswith(":") and "160000" not in line[1:].split()[:2]} for s in (ours, theirs)]
    both = set(sides[0]) & set(sides[1])
    R.fetch_blobs(o for s in sides for p, (a, b, st) in s.items() if p in both or st[0] in "AD" for o in (a, b))
    r = R.run("git", "merge-tree", "--write-tree", ours, theirs)  # not --quiet: it can call a conflicting merge clean
    return r.returncode, r.stdout.decode().split("\n")[0].strip()


def premise_check(R, base, head):
    """(exit, result, stderr) of `premise check --from-git --base <base> --json` on commit `head`, in a detached
    worktree under the system temp directory. The worktree and the check's store are removed before it returns.
    exit is None on a timeout or when the worktree could not be added; result is None when no JSON came back."""
    R.fetch_blobs(R.tree_blobs(head, base, R.git("merge-base", base, head)))
    tmp = Path(tempfile.mkdtemp(prefix="premise-pairs-"))
    wt = tmp / "worktree"
    try:
        r = R.run("git", "-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "--detach", str(wt), head)
        if r.returncode:
            return None, None, f"could not add a worktree: {r.stderr.decode(errors='replace').strip()}"
        # `python -m` would put the worktree (the code being read) first on sys.path; drop it before importing anything.
        run_premise = ("import sys; sys.path[:] = [p for p in sys.path if p not in ('', '.')]; import runpy; "
                       "runpy.run_module('premise', run_name='__main__', alter_sys=True)")
        p = subprocess.run([sys.executable, "-c", run_premise, "check", "--from-git", "--base", base, "--json"], cwd=wt,
                           capture_output=True, text=True, timeout=900,
                           env={**os.environ, "PREMISE_STORE": str(tmp / "store"), "PREMISE_TELL": "0", "NO_COLOR": "1",
                                "GIT_NO_LAZY_FETCH": "1", "PYTHONPATH": str(PACKAGE_PARENT)})
        try:
            result = json.loads(p.stdout)
        except ValueError:
            result = None
        return p.returncode, result, p.stderr[-2000:]
    except subprocess.TimeoutExpired:
        return None, None, "premise check did not finish in 900 seconds"
    finally:
        R.run("git", "worktree", "remove", "--force", str(wt))
        shutil.rmtree(tmp, ignore_errors=True)


def premise_says(result, c):
    """premise check's verdict on one of B's calls: its finding on A's function in B's file."""
    if result is None or result.get("error"):
        return "cannot tell", (result or {}).get("error") or "premise check did not run to the end"
    fs = [f for f in result["findings"] if f["symbol"] == c["function"] and f["file"] == c["file"]]
    if any(f["verdict"] == "broken" for f in fs):
        return "does not fit", "; ".join(dict.fromkeys(x for f in fs for x in f["changes"])) or "graded broken"
    if any(f.get("unread") for f in fs):
        return "cannot tell", next(f["unread"] for f in fs if f.get("unread"))
    return "fits", "the calls fit in git's merge" if fs else "no finding on this call"


def reached(result, c):
    """Code B adds that calls, through up to six of B's functions, B's code that calls A's function (premise check's
    `indirect` rows, from check.DOWNSTREAM): [{"file", "chain": [path#name, ..., A's function]}], code before tests."""
    rows = [d for d in (result or {}).get("indirect", []) if d["symbol"] == c["function"]]
    return sorted(({"file": d["file"], "chain": [d["wrote"], *(k.rpartition("@")[0] for k in d["chain"]), d["symbol"]]}
                   for d in rows), key=lambda x: (is_test(x["file"]), len(x["chain"]), x["file"], x["chain"]))


def is_test(path):
    return bool(re.search(r"(^|/)(tests?/|test_[^/]*$|[^/]*_test\.py$|conftest\.py$)", path))


def combine(p, i):
    """One verdict from premise check's (`p`) and the independent check's (`i`); None: not run."""
    says = {p, i} - {None}
    if "does not fit" in says:
        return "cannot tell" if says & {"fits", "other definition"} else "breaks"
    return "cannot tell" if says <= {"cannot tell"} else "fits"


def scan(R, tip, items, run_premise=True, log=None, only=None, graph=None, base=""):
    """Every candidate pair among `items` (from local() or github()), merged and checked; with `only` (an item's
    id), just the pairs that include that item. What each item changes and calls is kept in an openprs.Graph, at
    `graph` (a file, reused between runs for the same `base` branch) or in memory.
    Returns {"rows": [one per candidate pair], "both": [...], "considered": n, "unparsed": [...]}.
    `log(row)` is called as each pair is done."""
    UNPARSED.clear()
    g = openprs.Graph(graph or ":memory:", base)
    info = {it["id"]: it for it in items}
    stale = g.stale(items)
    R.prepare(stale)
    extracted, unparsed = {}, {}
    for i in stale:
        before = set(UNPARSED)
        extracted[i] = extract(R, tip, info[i])
        unparsed[i] = UNPARSED - before
    g.update(items, extracted, unparsed)
    found = [(A, B, d, call) for A, B, d, call in g.candidates(only)
             if (binds(call, d["old"]) is not False if d["new"] is None
                 else binds(call, d["old"]) is True and binds(call, d["new"]) is False)]
    R.prepare([x for A, B, _, _ in found for x in (A, B)])
    cands = {}
    for A, B, d, call in found:
        if reaches(R, info[B]["head"], call["path"], d, call):
            cands.setdefault((A, B), []).append({"def": d, "call": call})
    results = []
    for (A, B), cs in cands.items():
        ah, bh = info[A]["head"], info[B]["head"]
        row = {"tip": tip, "A": A, "B": B, "A_url": info[A]["url"], "B_url": info[B]["url"],
               "A_title": info[A]["title"], "B_title": info[B]["title"], "A_head": ah, "B_head": bh}
        e1, t1 = merge(R, tip, ah)
        e2, t2 = merge(R, tip, bh)
        if e1 == 0:
            row["tip_A"] = R.git("commit-tree", t1, "-p", tip, "-p", ah, "-m", f"tip + {info[A]['name']}")
            row["merge_AB_exit"], row["tree"] = merge(R, row["tip_A"], bh)
        if e2 == 0:
            row["tip_B"] = R.git("commit-tree", t2, "-p", tip, "-p", bh, "-m", f"tip + {info[B]['name']}")
            row["merge_BA_exit"], row["tree_BA"] = merge(R, row["tip_B"], ah)
        row["clean_both"] = row.get("merge_AB_exit") == 0 and row.get("merge_BA_exit") == 0
        row["calls"] = []
        for c in cs:
            v = independent(R, row["tree"], c) if row["clean_both"] else ("not checked", "a merge conflicts")
            d = c["def"]
            row["calls"].append({"def": f"{d['path']}:{d['q']}", "function": f"{d['path']}#{d['q']}", "change": d["why"],
                                 "was": d["was"], "now": d["now"], "file": c["call"]["path"], "line": c["call"]["line"],
                                 "call": f"{c['call']['path']}:{c['call']['line']}", "text": c["call"]["text"][:200],
                                 "independent": v[0], "detail": v[1], "premise": None, "premise_detail": None})
        row["independent"] = next((v for v in ("does not fit", "cannot tell", "fits", "other definition")
                                   if any(c["independent"] == v for c in row["calls"])), "not checked")
        if row["clean_both"] and run_premise:
            row["premise_exit"], row["premise_result"], row["premise_stderr"] = premise_check(R, row["tip_A"], bh)
            for c in row["calls"]:
                c["premise"], c["premise_detail"] = premise_says(row["premise_result"], c)
                c["reached"] = reached(row["premise_result"], c)
        for c in row["calls"]:
            c["verdict"] = combine(c["premise"], c["independent"]) if row["clean_both"] else "conflicts"
        row["verdict"] = next(v for v in ("conflicts", "breaks", "cannot tell", "fits")
                              if v == "fits" or any(c["verdict"] == v for c in row["calls"]))
        results.append(row)
        if log:
            log(row)
    # Functions both branches of a pair changed: one merge of the two heads per such pair.
    # Limit: one merge-tree per pair; with many pull requests touching one busy function this grows as its square.
    shared, known = g.both(only), g.merges()
    R.prepare([x for pair in shared if pair not in known for x in pair])
    both, new = [], {}
    for (a, b), ks in shared.items():
        if (a, b) not in known:
            e, _ = merge(R, info[a]["head"], info[b]["head"])
            known[a, b] = new[a, b] = {0: True, 1: False}.get(e)
        both += [{"a": a, "b": b, "function": k, "merges_cleanly": known[a, b]} for k in ks]
    g.put_merges({k: v for k, v in new.items() if v is not None})
    return {"rows": results, "both": both, "considered": g.considered(), "unparsed": sorted(UNPARSED | g.unparsed())}


def summary(about, tip, items, s):
    """The --json object (its shape is in this module's docstring)."""
    name = {it["id"]: it["name"] for it in items}
    pairs = [{"a": name[r["A"]], "b": name[r["B"]], "verdict": r["verdict"], "merges_cleanly": r["clean_both"],
              "premise_check_exit": r.get("premise_exit"),
              "calls": [{"function": c["function"], "change": c["change"], "was": c["was"], "now": c["now"],
                         "file": c["file"], "line": c["line"], "call": c["text"], "verdict": c["verdict"],
                         "premise_check": c["premise"], "premise_check_detail": c["premise_detail"],
                         "independent": None if c["independent"] == "not checked" else c["independent"],
                         "detail": c["detail"], "reached_from": c.get("reached", [])} for c in r["calls"]]} for r in s["rows"]]
    def count(v):
        return sum(p["verdict"] == v for p in pairs)
    return {"source": about["source"], "repository": about["repository"], "base": about["base"], "base_commit": tip,
            "branches": [{k: it[k] for k in ("name", "head", "url", "title")} for it in items],
            "pairs": pairs,
            "both_changed": [{**b, "a": name[b["a"]], "b": name[b["b"]]} for b in s["both"]],
            "counts": {"branches": len(items), "pairs_checked": len(pairs), "breaks": count("breaks"),
                       "conflicts": count("conflicts"), "cannot_tell": count("cannot tell"), "fits": count("fits"),
                       "breaks_reached": sum(p["verdict"] == "breaks" and any(c["verdict"] == "breaks" and c["reached_from"]
                                                                              for c in p["calls"]) for p in pairs),
                       "both_changed": len(s["both"])},
            "not_read": s["unparsed"], "no_head": about.get("no_head", [])}


def render(r, about):
    """The report for a person: one block per pair that breaks or cannot be told, then the counts."""
    from rich.console import Group
    from rich.text import Text

    from .report import chain, plural
    def short(symbol):
        return symbol.partition("#")[2] + "()"  # path#Class.name -> Class.name()
    url = {b["name"]: b["url"] for b in r["branches"]}
    parts = []

    def call_lines(c, b):
        where = c["function"].partition("#")[0]
        what = f"was removed on {c['a']}" if c["now"] is None else f"changed on {c['a']}: " + "; ".join(c["change"])
        out = [Text.assemble("  ", (short(c["function"]), "bold"), f" in {where} {what}")]
        if c["now"] is not None:
            w = max(len("before:"), len(c["a"]) + 4)
            out += [Text(f"    {'before:':<{w}} {c['was']}", style="dim"), Text(f"    {'on ' + c['a'] + ':':<{w}} {c['now']}", style="dim")]
        out.append(Text.assemble(f"  {b} adds, in ", (f"{c['file']}", "bold"), f" line {c['line']}:  ", c["call"][:150] + "…" * (len(c["call"]) > 150)))
        if c.get("reached_from"):
            out.append(Text("  Reached from:", style="dim"))
            for x in c["reached_from"][:5]:
                d = {"wrote": x["chain"][0], "through": [n.partition("#")[2] for n in x["chain"][1:-1]], "symbol": x["chain"][-1]}
                out.append(Text.assemble("    ", x["file"], ("  " + chain(d), "dim")))
            if len(c["reached_from"]) > 5:
                out.append(Text(f"    and {len(c['reached_from']) - 5} more", style="dim"))
        return out

    for p in r["pairs"]:
        a, b = p["a"], p["b"]
        if p["verdict"] not in ("breaks", "cannot tell"):
            continue
        shown = [{**c, "a": a} for c in p["calls"] if c["verdict"] == p["verdict"]]
        if parts:
            parts.append(Text(""))
        if p["verdict"] == "breaks":
            parts.append(Text(f"✗ {a} and {b} merge without a conflict, in either order, and then a call {b} adds "
                              "does not work", style="bold red"))
        else:
            parts.append(Text(f"? {a} and {b} merge without a conflict, in either order; cannot tell whether a call "
                              f"{b} adds still works", style="bold yellow"))
        parts += [Text(f"  {n}: {url[n]}", style="dim") for n in (a, b) if url.get(n)]
        for c in shown[:5]:
            parts += call_lines(c, b)
            if p["verdict"] == "cannot tell":
                parts.append(Text(f"    premise check: {c['premise_check'] or 'not run'} ({c['premise_check_detail']}); "
                                  f"independent check: {c['independent']} ({c['detail']})", style="dim"))
        if len(shown) > 5:
            parts.append(Text(f"  and {plural(len(shown) - 5, 'more call')}", style="dim"))
        c, the = shown[0], "the call" if len(shown) == 1 else "the calls"
        if p["verdict"] == "breaks":
            fix = (f"remove or replace {the}; {short(c['function'])} no longer exists on {a}" if c["now"] is None
                   else f"update {the} to fit {c['now']}" if len(c["now"]) <= 60
                   else f"update {the} to fit the definition on {a} above")
            parts.append(Text(f"  To fix: whichever of {a} and {b} merges second, {fix}", style="dim"))
        else:
            parts.append(Text(f"  Read the call by hand in git's merge of {a} and {b}.", style="dim"))
    clean_both = [x for x in r["both_changed"] if x["merges_cleanly"]]
    by_pair = {}
    for x in clean_both:
        by_pair.setdefault((x["a"], x["b"]), []).append(x["function"])
    if by_pair:
        parts += [Text(""), Text("! Functions both branches of a pair changed, where git merges the two branches without "
                                 "a conflict, into a function neither branch has run:", style="bold yellow")]
    for (a, b), fns in list(by_pair.items())[:10]:
        files = dict.fromkeys(f.partition("#")[0] for f in fns)
        parts.append(Text(f"  {a} and {b}: " + "; ".join(
            ", ".join(f.partition("#")[2] + "()" for f in fns if f.startswith(path + "#")) + f" in {path}" for path in files)))
    if len(by_pair) > 10:
        parts.append(Text(f"  and {plural(len(by_pair) - 10, 'more pair')}; --json lists them all", style="dim"))
    k = r["counts"]
    what = (f"{k['branches']} branch{'es' * (k['branches'] != 1)}" if about["source"] == "local"
            else plural(k["branches"], "pull request"))
    head = (f"{what} ahead of {about['base']}" if about["source"] == "local" else
            f"{what} into {about['base']} of {about['repository']} (GitHub counted {about['total']} updated since "
            f"{about['since']})")
    tail = [Text(""), Text(f"{head}; {plural(k['pairs_checked'], 'pair')} where one changes a function the other calls "
                           "the old way:"),
            Text(f"  {k['breaks']} merge{'s' * (k['breaks'] == 1)} without a conflict and leave{'s' * (k['breaks'] == 1)} "
                 "a call that does not work" + (f"; in {k['breaks_reached']} of them, other code is built on the broken call"
                                                if k["breaks"] else "")),
            Text(f"  {k['conflicts']} conflict{'s' * (k['conflicts'] == 1)} in git, which reports {'it' if k['conflicts'] == 1 else 'them'} itself"),
            Text(f"  {k['cannot_tell']} cannot tell"),
            Text(f"  {k['fits']} where neither check reads a call that does not fit"),
            Text(f"Changed on both branches of a pair: {plural(k['both_changed'], 'function')}"
                 + (f"; for {len(clean_both)}, git merges the two branches without a conflict" if k["both_changed"] else "")
                 + (" (listed above)." if clean_both else ".")),
            Text(f"Not read: {plural(len(r['not_read']), 'Python file')} this Python could not parse"
                 + (f", for example {r['not_read'][0]}" if r["not_read"] else "")
                 + (f"; {plural(len(r['no_head']), 'pull request')} with no head ref on GitHub" if r.get("no_head") else "")
                 + ". Python only; the code is parsed, never run.",
                 style="dim")]
    if not parts:
        parts = [Text("✓ No pair of these branches leaves a call that does not work once both are merged.", style="bold green")]
    return Group(*parts, *tail)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="premise pairs", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Which pairs of unmerged branches merge without a conflict and leave a call that does not work.\n"
                    "With no repository: the branches of the git repository here (it writes git objects only). With\n"
                    "owner/repo: that "
                    "GitHub repository's open pull requests (needs `gh`).",
        epilog="Exit status: 0 no pair breaks, 1 at least one does, 2 usage or environment error.\n"
               "Limits: Python only, parsed and never run; it sees calls, not a removed class used as a value, and a\n"
               "method called on a variable only when the variable is assigned from the class or annotated with it.\n"
               f"Only committed work is read. More: {DOCS}")
    ap.add_argument("repo", nargs="?", help="owner/name of a GitHub repository; default: the repository here")
    ap.add_argument("--base", default="main", help="local: the branch the others will merge into (default: main)")
    ap.add_argument("--branch", action="append", metavar="NAME",
                    help="local: a branch to include; repeat it (default: every local branch with commits the base lacks)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON (shape: pydoc premise.pairs)")
    ap.add_argument("--days", type=int, default=30, help="owner/repo: pull requests updated in the last DAYS days (default 30)")
    ap.add_argument("--limit", type=int, default=1000, help="owner/repo: at most LIMIT pull requests (default 1000)")
    ap.add_argument("--pr", type=int, metavar="N", help="owner/repo: only the pairs that include pull request N")
    ap.add_argument("--out", type=Path, help="owner/repo: where its clone is kept (default: <temp>/premise-pairs/<owner>__<repo>)")
    a = ap.parse_args(argv)
    try:
        if a.repo:
            if a.branch:
                ap.error("--branch is for the branches of the repository here, not for owner/repo")
            out = a.out or Path(tempfile.gettempdir()) / "premise-pairs" / a.repo.replace("/", "__")
            R, tip, items, about = github(a.repo, out.resolve(), a.days, a.limit, a.pr)
        else:
            if a.pr is not None:
                ap.error("--pr is for owner/repo")
            R, tip, items, about = local(Path.cwd(), a.base, a.branch)
        r = summary(about, tip, items, scan(R, tip, items, only=a.pr, graph=about.get("graph"), base=about["base"]))
    except (RuntimeError, OSError) as e:
        print(f"premise pairs: {e}", file=sys.stderr)
        return 2
    except Exception:  # 1 means a pair breaks; a crash must not read as one
        traceback.print_exc()
        print("premise pairs: stopped on an error; please report it: https://github.com/unshDee/premise/issues", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r, indent=2))
    else:
        from rich.console import Console
        Console().print(render(r, about))
    return 1 if r["counts"]["breaks"] else 0
