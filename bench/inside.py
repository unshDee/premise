"""How often did a merged PR, while it was open, take in the default branch and
get a call that does not bind, and then fix it before it merged? Counted from
git history alone, with frequency.py's detector. No model judges anything.

    uv run python bench/inside.py owner/repo [--days 14 --until 2026-11-25]
    uv run python bench/inside.py owner/repo --pr N [--pr M]   named PRs only
    uv run python bench/inside.py --check                      offline self-check
    uv run python bench/inside.py --table                      writes bench/results/inside.md

The PRs are the ones frequency.py counts: every PR merged into the default
branch in the window (frequency.listed). For a merged PR P with head H (its
last commit, which GitHub keeps at refs/pull/N/head even after a squash merge)
and base B (the default branch just before P's merge commit M, replay.base_of),
the rule, written before the script was run on any real repository:

Where P took in the default branch. Two kinds of commit are examined.

1. A merge from the default branch: a commit C in `git rev-list H ^B` (also in
   the history of any commit P's branch pointed to before a force-push, see 2)
   with exactly two parents, one on the first-parent line of the default
   branch (theirs) and one not on it (mine). fork = merge-base(mine, theirs);
   the merged tree is C's own tree.
2. A force-push onto a newer base: a HeadRefForcePushedEvent in P's GitHub
   timeline, from commit b to commit a, both still fetchable from GitHub, where
   merge-base(b, B) is a proper ancestor of merge-base(a, B). mine = b, theirs
   = merge-base(a, B), fork = merge-base(b, B); the merged tree is a's tree
   (what the branch held after the push, including any edits made in the same
   rewrite).

The event. At such a commit, frequency.side() finds a call that one side added
(fork..mine or fork..theirs leaves its exact text more often in a file than at
fork), that resolves to a function or class f, that bound to f at fork, whose
f the other side changed the parameters of or removed so that the call does
not bind there, and that, in the merged tree, is still there and still does not
bind (or its name is bound nowhere the caller's import points to). All of
frequency.py's exclusions apply unchanged. In addition git must merge mine and
theirs without a conflict (`git merge-tree`); events at a merge that conflicted
are listed apart and not counted. One counted case is one (PR, file, call
text, f); when the same call is found at several commits of one PR, the first
one counts.

The fix (as corrected, see below). From the commit where the case was found, walk P's later states: the
commits that descend from it (not the first-parent line, which after a merge made
with the default branch as first parent is the default branch's own commits) up to the next commit P's branch pointed to before a
force-push, then that push's new commit, and so on up to H. The fix is the
first commit at which no call to that name in that file fails to bind
(frequency.Repo.state is not True; when state cannot tell, the fix is marked
unclear). Commits counts the commits walked, hours the committer-time
difference. A case with no fix up to H is checked at M: still there means it
reached the default branch, the event frequency.py counts; those are reported
apart and not counted as fixed inside the PR.

Correction made after the first run, before any total was read: the walk
first used frequency.Repo.state(c, file, name, f at fork) on every call to the
name, which also tests contract.shifted against f's parameters at fork. A call
rewritten for f's new parameters (an argument added in front) is "shifted"
from the old ones, so a fixed call still read as broken, and hand checks of
home-assistant #194132 and its neighbours showed cases marked unfixed whose
calls bound at the merge. A state is now broken when the call with its
original text is still there and does not bind (or is shifted), or when any
call to that name in that file does not bind; shifted is tested only on the
original text. The counting rule above is unchanged.

The weaker count: commits where a call one side added resolves to a function
the other side changed at all (parameters or body; frequency.py's
callee_changed, either direction). This includes the counted cases and the
far more common case where the call still binds.

What this cannot see:
- A PR rebased or force-pushed when the commit before the push can no longer be
  fetched, or whose timeline holds more than 100 force-pushes (reported).
- A break the author fixed before pushing: amended locally, fixed in the merge
  commit itself, or fixed in the same rewrite that rebased the branch. Every
  state counted here is one that was pushed to GitHub at some point.
- PRs that were never merged, merged into another branch, or merged outside
  the window, and PRs whose head GitHub no longer serves.
- Merges of anything other than the default branch's first-parent line (a
  merge of another PR's branch).
- A break that was fixed in a commit that is no longer in any state this
  script can see (a later force-push whose old commit is gone).
- Everything frequency.py's docstring excludes: calls through *args/**kwargs,
  decorated functions and dataclasses (unless removed), inherited methods,
  calls on values the recorder cannot resolve, removed names a re-export or
  __getattr__ could still bind, and every change in behaviour with the same
  parameters. And anything that is not Python.
"""
import argparse
import json
import os
import subprocess
import tempfile
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from statistics import median

from frequency import RUN, Repo, changed_leaves, fetch_blobs, listed, setup, side
from replay import base_of, sh

from premise import contract

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "inside.json"
TABLE = HERE / "results" / "inside.md"
NO_LAZY = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}


def present(R, shas):
    """The commits in `shas` the clone has, without fetching any."""
    out = subprocess.run(["git", "cat-file", "--batch-check"], cwd=R.root, input="\n".join(shas).encode(),
                         capture_output=True, env=NO_LAZY).stdout.decode().splitlines()
    return {x.split()[0] for x in out if x.split()[1:2] == ["commit"]}


def ancestor(R, a, b):
    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], cwd=R.root, env=NO_LAZY).returncode == 0


def pushes_of(repo, numbers):
    """{PR number: {"more": over 100, "events": [[time, before, after], ...]}} of head force-pushes, 50 PRs per
    query. (timelineItems' totalCount counts every item whatever itemTypes says, so it is not used.)"""
    f = RUN / "inside" / f"{repo.replace('/', '__')}.pushes.json"
    got = json.loads(f.read_text()) if f.exists() else {}
    todo, (owner, name) = [n for n in numbers if str(n) not in got], repo.split("/")
    for i in range(0, len(todo), 50):
        q = " ".join(f"p{n}: pullRequest(number: {n}) {{ timelineItems(itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT], first: 100)"
                     " { pageInfo { hasNextPage } nodes { ... on HeadRefForcePushedEvent { createdAt beforeCommit { oid } afterCommit { oid } } } } }"
                     for n in todo[i:i + 50])
        for tries in range(5):  # GitHub answers a heavy query with a 502 now and then
            try:
                data = json.loads(sh("gh", "api", "graphql", "-f", f'query=query {{ repository(owner: "{owner}", name: "{name}") {{ {q} }} }}'))
                break
            except RuntimeError:
                if tries == 4:
                    raise
                time.sleep(30)
        for n in todo[i:i + 50]:
            t = data["data"]["repository"][f"p{n}"]["timelineItems"]
            got[str(n)] = {"more": t["pageInfo"]["hasNextPage"], "events": [
                [x["createdAt"], (x["beforeCommit"] or {}).get("oid"), (x["afterCommit"] or {}).get("oid")] for x in t["nodes"]]}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(got))
    return got


def fetch_commits(R, shas):
    """Fetch commits the clone lacks (blobless); a batch GitHub refuses is split until the bad ones are alone."""
    def go(xs):
        if xs and subprocess.run(["git", "fetch", "-q", "--filter=blob:none", "--no-tags", "--no-write-fetch-head",
                                  "--recurse-submodules=no", "origin", *xs], cwd=R.root, capture_output=True).returncode \
                and len(xs) > 1:
            go(xs[:len(xs) // 2])
            go(xs[len(xs) // 2:])
    missing = sorted(set(shas) - present(R, shas))
    for i in range(0, len(missing), 200):
        go(missing[i:i + 200])


def points(R, p, base, mainline, pushes):
    """The commits where P took in the default branch: [(kind, at, mine, theirs, fork)].
    `pushes`: P's force-pushes whose two commits the clone has, oldest first."""
    out = []
    for line in R.git("rev-list", "--parents", p["headRefOid"], *[e[1] for e in pushes], f"^{base}").splitlines():
        c, *parents = line.split()
        if len(parents) != 2:
            continue
        theirs, mine = [x for x in parents if x in mainline], [x for x in parents if x not in mainline]
        if len(theirs) == 1 and len(mine) == 1:
            fork = R.git("merge-base", mine[0], theirs[0], check=False)
            if fork:
                out.append(("merge from the default branch", c, mine[0], theirs[0], fork))
    for _, b, a in pushes:
        fb, fa = (R.git("merge-base", x, base, check=False) for x in (b, a))
        if fb and fa and fb != fa and ancestor(R, fb, fa):
            out.append(("force-push onto a newer base", a, b, fa, fb))
    return out


def later(R, at, pushes, head):
    """P's states after `at`, in order: the commits that descend from it up to the next pre-push commit, that push's
    new commit, ... up to head. Descendants, not the first-parent line: where a later merge has the default branch
    as its first parent, that line is the default branch's commits, which are not states of P."""
    seq, cur = [], at
    for _, b, a in pushes:
        if cur != a and ancestor(R, cur, b):
            seq += R.git("rev-list", "--ancestry-path", "--topo-order", "--reverse", f"{cur}..{b}").split() + [a]
            cur = a
    if ancestor(R, cur, head):
        seq += R.git("rev-list", "--ancestry-path", "--topo-order", "--reverse", f"{cur}..{head}").split()
    return seq


def header(R, commit, path, name):
    """f's header at `commit`, with its __init__'s for a class; None when f is not there."""
    syms = R.parsed(commit, path)[0]
    if name not in syms:
        return None
    h = contract.header(syms[name]["full"])
    init = syms.get(f"{name}.__init__")
    return f"{h} {contract.header(init['full'])}" if h.startswith("class ") and init else h


def broken(R, c, f):
    """True while commit c still holds the case's call as written and it does not bind (or an argument
    shifted), or any call to that name in that file does not bind; None when that cannot be told."""
    s = [R.state(c, f["path"], f["ref"], f["old"], f["text"]), R.state(c, f["path"], f["ref"], None)]
    return True if True in s else None if None in s else False


def ct(R, c):
    return int(R.git("log", "-1", "--format=%ct", c))


def examine(R, p, mainline, pushes):
    """One merged PR -> one row with every point where it took in the default branch."""
    n, m, head = p["number"], (p.get("mergeCommit") or {}).get("oid"), p["headRefOid"]
    row = {"pr": n, "status": "usable", "points": [], "cases": [], "conflicted": []}
    if not m or any(R.git("cat-file", "-t", c, check=False) != "commit" for c in (head, m)):
        return {**row, "status": "no-commits"}
    base = base_of(R.git, n, m, head)
    if not base:
        return {**row, "status": "no-merge-base"}
    seen, have = set(), present(R, [x for e in pushes for x in e[1:] if x])
    pushes = [e for e in pushes if e[1] in have and e[2] in have]
    for kind, at, mine, theirs, fork in points(R, p, base, mainline, pushes):
        R.parses.clear()  # one point's parsed files and trees at a time (frequency.Repo would keep 3000 and 32)
        R.callss.clear()
        Repo.tree.cache_clear()
        reached = []
        fc, fwd = side(R, fork, mine, theirs, at, reached=reached)
        leaves = changed_leaves(R, fork, mine)
        bc, back = side(R, fork, theirs, mine, at, leaves, reached) if leaves else ({}, [])
        row["points"].append({"kind": kind, "at": at, "reached": len(reached), "breaks": fc["breaks"] + bc.get("breaks", 0)})
        found = [("PR added the call", x) for x in fwd] + [("default branch added the call", x) for x in back]
        if not found:
            continue
        # Not --quiet: git 2.54 exits 0 with --quiet on some merges that conflict (a conflict in one directory and
        # a later directory both sides changed); without it, the exit code is 1 for those.
        clean = subprocess.run(["git", "merge-tree", "--write-tree", mine, theirs], cwd=R.root,
                               capture_output=True).returncode == 0
        for direction, f in found:
            key = (f["path"], f["text"], f["callee"])
            if key in seen:
                continue
            seen.add(key)
            dpath, name = f["callee"].split("#")
            case = {"kind": kind, "at": at, "mine": mine, "theirs": theirs, "fork": fork, "direction": direction,
                    "file": f["path"], "line": f["line"], "call": f["text"][:300], "callee": f["callee"],
                    "at_fork": header(R, fork, dpath, name),
                    "other_side": header(R, theirs if direction == "PR added the call" else mine, dpath, name),
                    "in_merged_tree": header(R, at, dpath, name)}
            if not clean:
                row["conflicted"].append(case)
                continue
            seq = later(R, at, pushes, head)
            fix = next(((i, c, s) for i, c in enumerate(seq) for s in [broken(R, c, f)]
                        if s is not True), None)
            case["fix"] = fix and {"commit": fix[1], "commits": fix[0] + 1, "hours": round((ct(R, fix[1]) - ct(R, at)) / 3600, 1),
                                   "unclear": fix[2] is None}
            case["walked"] = len(seq)
            case["still_at_merge"] = broken(R, m, f) is True
            row["cases"].append(case)
    return row


def run(repo, days, until, only=(), part="0/1"):
    """Examine the window's PRs that no row file of this repository holds yet (so a stopped run resumes
    where it stopped), one row per line, flushed, into a new file; then the totals, once every PR has a
    row. `part` "i/k": every k-th of those PRs, from the i-th, so k processes can share a repository.
    Memory: parsed files and tree listings are dropped after every point and rows are not kept, so a
    worker holds one point's files, not the repository's."""
    root, branch, prs, R, tip = setup(repo, days, until, only)
    mainline = set(R.git("rev-list", "--first-parent", tip).split())
    pushed = pushes_of(repo, [p["number"] for p in prs])
    fetch_commits(R, [x for p in prs for e in pushed[str(p["number"])]["events"] for x in e[1:] if x])
    out = RUN / "inside" / f"{repo.replace('/', '__')}{'.cases' if only else ''}.jsonl"
    if not only:
        i, k = map(int, part.split("/"))
        done = set(rows_of(out))
        prs, out = [p for p in prs if p["number"] not in done][i::k], out.with_suffix(f".part{i}of{k}.{int(time.time())}.jsonl")
        print(f"{len(done)} PRs already examined, {len(prs)} to go", flush=True)
    with open(out, "w") as w:
        for i in range(0, len(prs), 100):
            batch, want = prs[i:i + 100], set()
            for p in batch:  # the Python files of every commit side() reads, in one request per 100 PRs
                try:
                    m, head = p["mergeCommit"]["oid"], p["headRefOid"]
                    base = base_of(R.git, p["number"], m, head)
                    ev = [e for e in pushed[str(p["number"])]["events"] if e[1] and e[2] and len(present(R, e[1:])) == 2]
                    for pt in points(R, p, base, mainline, sorted(ev, key=lambda e: e[0])):
                        for c in pt[1:]:
                            want |= set(Repo.tree.__wrapped__(R, c).values())  # not cached: 10 MB a tree in home-assistant
                except Exception:
                    pass  # examine() reports it
            print(f"prefetched {fetch_blobs(R, want)} blobs", flush=True)
            for p in batch:
                try:
                    row = examine(R, p, mainline, sorted(pushed[str(p["number"])]["events"], key=lambda e: e[0]))
                except Exception as e:  # one odd PR must not lose the repository
                    row = {"pr": p["number"], "status": "error", "error": f"{type(e).__name__}: {e}"[:300],
                           "points": [], "cases": [], "conflicted": []}
                row["force_pushes"] = len(pushed[str(p["number"])]["events"])
                row["force_pushes_over_100"] = pushed[str(p["number"])]["more"]
                row["force_push_commits_missing"] = sum(
                    1 for e in pushed[str(p["number"])]["events"] if not (e[1] and e[2]) or len(present(R, e[1:])) < 2)
                w.write(json.dumps(row) + "\n")
                w.flush()
                print(f"{repo}#{row['pr']}: {row['status']} points {len(row['points'])} cases {len(row['cases']) or ''}", flush=True)
                for c in row["cases"]:
                    show(repo, row["pr"], c)
    if only:
        save(repo, days, until, only, [json.loads(x) for x in out.read_text().splitlines()], branch, tip)
    else:
        try:
            collect(repo, days, until)
        except AssertionError as e:  # other parts are still running
            print(e)


def rows_of(base):
    """{PR: row} from <repo>.jsonl and every part file written next to it."""
    rows = {}
    for f in [base, *sorted(base.parent.glob(base.stem + ".part*.jsonl"))]:
        for x in f.read_text().splitlines() if f.exists() else ():
            r = json.loads(x)
            rows.setdefault(r["pr"], r)
    return rows


def collect(repo, days, until):
    """Totals from <repo>.jsonl and its parts, once every PR in the window is in one of them."""
    rows = rows_of(RUN / "inside" / f"{repo.replace('/', '__')}.jsonl")
    root = RUN / "repos" / repo.replace("/", "__")
    branch = sh("git", "rev-parse", "--abbrev-ref", "origin/HEAD", cwd=root).decode().strip().split("/", 1)[1]
    prs = listed(repo, branch, days, until, ())
    missing = [p["number"] for p in prs if p["number"] not in rows]
    assert not missing, f"{repo}: {len(missing)} PRs not examined yet, e.g. {missing[:5]}"
    save(repo, days, until, (), [rows[p["number"]] for p in prs], branch,
         sh("git", "rev-parse", "origin/HEAD", cwd=root).decode().strip())


def save(repo, days, until, only, rows, branch, tip):
    result = totals(rows)
    result.update(window={"merged_from": (date.fromisoformat(until) - timedelta(days=days - 1)).isoformat(),
                          "merged_to": until} if not only else {"prs": list(only)},
                  default_branch=branch, tip=tip,
                  cases=[{"pr": r["pr"], **c} for r in rows for c in r["cases"]],
                  conflicted=[{"pr": r["pr"], **c} for r in rows for c in r["conflicted"]])
    import fcntl
    with open(RUN / "inside.lock", "w") as lock:  # several repositories run at once
        fcntl.flock(lock, fcntl.LOCK_EX)
        saved = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
        saved.setdefault("known" if only else "window", {})[repo] = result
        RESULTS.write_text(json.dumps(saved, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("cases", "conflicted")}, indent=1))


def totals(rows):
    pts = [(r, x) for r in rows for x in r["points"]]
    merge, push = "merge from the default branch", "force-push onto a newer base"
    cases = [c for r in rows for c in r["cases"]]
    inside = [c for c in cases if c["fix"]]
    return {"prs": len(rows), "status": dict(Counter(r["status"] for r in rows)),
            "prs_merged_default_branch": sum(any(x["kind"] == merge for x in r["points"]) for r in rows),
            "merges_examined": sum(x["kind"] == merge for _, x in pts),
            "prs_force_pushed": sum(r.get("force_pushes", 0) > 0 for r in rows),
            "prs_force_pushed_onto_newer_base": sum(any(x["kind"] == push for x in r["points"]) for r in rows),
            "force_pushes_examined": sum(x["kind"] == push for _, x in pts),
            "force_push_events_missing_a_commit": sum(r.get("force_push_commits_missing", 0) for r in rows),
            "prs_over_100_force_pushes": sum(r.get("force_pushes_over_100", False) for r in rows),
            "weaker_points": sum(x["reached"] > 0 for _, x in pts),
            "weaker_prs": len({r["pr"] for r, x in pts if x["reached"] > 0}),
            "cases": len(cases), "case_prs": len({r["pr"] for r in rows if r["cases"]}),
            "cases_from_merges": sum(c["kind"] == merge for c in cases),
            "cases_from_force_pushes": sum(c["kind"] == push for c in cases),
            "fixed_inside_pr": len(inside), "fixed_inside_pr_prs": len({r["pr"] for r in rows if any(c["fix"] for c in r["cases"])}),
            "fix_unclear": sum(c["fix"]["unclear"] for c in inside),
            "not_fixed_in_pr_still_at_merge": sum(not c["fix"] and c["still_at_merge"] for c in cases),
            "not_fixed_in_pr_gone_at_merge": sum(not c["fix"] and not c["still_at_merge"] for c in cases),
            "conflicted_not_counted": sum(len(r["conflicted"]) for r in rows)}


def show(repo, pr, c):
    fix = c["fix"]
    fixed = (f"{fix['commit']}{' (cannot tell after this commit)' if fix['unclear'] else ''}, {fix['commits']} commits, "
             f"{fix['hours']} h" if fix else f"not within the PR ({c['walked']} commits walked); "
             f"{'still there at the merge into the default branch' if c['still_at_merge'] else 'gone at the merge'}")
    print(f"  {repo}#{pr} {c['kind']} {c['at']}, {c['direction']}\n    {c['file']}:{c['line']}  {c['call'][:160]}\n"
          f"    callee {c['callee']}\n    at fork      {c['at_fork']}\n    other side   {c['other_side'] or '(removed)'}\n"
          f"    fixed by {fixed}", flush=True)


def check():
    """A counted case from a merge and one from a force-push, a merge with no break, and a PR with no merge, offline."""
    d = Path(tempfile.mkdtemp(prefix="premise-inside-"))
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    clock = [1_700_000_000]

    def git(*a):  # every commit is one hour after the one before
        clock[0] += 3600 * (a[0] in ("commit", "merge"))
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

    def merge(head, other):
        git("checkout", "-q", "--detach", head)
        git("merge", "-q", "--no-edit", other)
        return git("rev-parse", "HEAD")

    def squash(n, head):
        git("checkout", "-q", "main")
        git("merge", "-q", "--squash", head)
        git("commit", "-q", "-m", f"PR {n} (#{n})")
        return {"number": n, "mergeCommit": {"oid": git("rev-parse", "HEAD")}, "headRefOid": head}

    git("init", "-q", "-b", "main")
    c0 = commit("start", {"a.py": "def f(x, y):\n    return x + y\n\n\ndef g():\n    return 1\n",
                          "s.py": "def s(a):\n    return a\n"})
    drop = commit("drop y (#1)", {"a.py": "def f(x):\n    return x\n\n\ndef g():\n    return 1\n",
                                  "s.py": "def s(dev, a):\n    return a\n"}, "main")
    git("branch", "-f", "main", drop)
    # PR 2 calls f(3, 4), merges main (which dropped y), then fixes the call: a counted case.
    h2 = commit("add h", {"c.py": "from a import f\n\n\ndef h():\n    return f(3, 4)\n",
                          "u.py": "from s import s\n\n\ndef u():\n    return s(1)\n"}, c0)
    m2 = merge(h2, drop)
    f2 = commit("fix h", {"c.py": "from a import f\n\n\ndef h():\n    return f(3)\n",
                          "u.py": "from s import s\n\n\ndef u():\n    return s(0, 1)\n"})
    # PR 3 calls g(), merges main: no break.
    h3 = commit("add k", {"d.py": "from a import g\n\n\ndef k():\n    return g()\n"}, c0)
    m3 = merge(h3, drop)
    # PR 4 never merges main.
    h4 = commit("add q", {"e.py": "def q():\n    return 2\n"}, drop)
    # PR 5 calls f(5, 6) on c0, is rebased onto main (force-push b5 -> a5), then fixed.
    b5 = commit("add r", {"r.py": "from a import f\n\n\ndef r():\n    return f(5, 6)\n"}, c0)
    a5 = commit("add r", {"r.py": "from a import f\n\n\ndef r():\n    return f(5, 6)\n"}, drop)
    f5 = commit("fix r", {"r.py": "from a import f\n\n\ndef r():\n    return f(5)\n"})
    prs = [squash(2, f2), squash(3, m3), squash(4, h4), squash(5, f5)]
    R = Repo(d)
    mainline = set(R.git("rev-list", "--first-parent", "main").split())
    pushes = {5: [["2023-11-15T00:00:00Z", b5, a5], ["2023-11-16T00:00:00Z", None, a5]]}  # the second: GitHub lost the old commit
    r2, r3, r4, r5 = (examine(R, p, mainline, pushes.get(p["number"], [])) for p in prs)
    c, cs = sorted(r2["cases"], key=lambda x: x["file"])
    assert [x["kind"] for x in r2["points"]] == ["merge from the default branch"] and c["at"] == m2, r2
    # s(1) -> s(0, 1): the fixed call is "shifted" from s(a), and still the fix
    assert (cs["call"], cs["other_side"], cs["fix"]["commit"], cs["still_at_merge"]) == ("s(1)", "def s(dev, a):", f2, False), cs
    assert (c["file"], c["line"], c["call"], c["at_fork"], c["other_side"], c["direction"]) == \
        ("c.py", 5, "f(3, 4)", "def f(x, y):", "def f(x):", "PR added the call"), c
    assert (c["fix"]["commit"], c["fix"]["commits"], c["fix"]["hours"], c["still_at_merge"]) == (f2, 1, 1.0, False), c
    assert len(r3["points"]) == 1 and r3["points"][0]["reached"] == 0 and r3["cases"] == [], r3
    assert r4["points"] == [] and r4["cases"] == [], r4
    [c] = r5["cases"]
    assert (c["kind"], c["at"], c["mine"], c["call"], c["fix"]["commit"], c["fix"]["commits"]) == \
        ("force-push onto a newer base", a5, b5, "f(5, 6)", f5, 1), c
    t = totals([r2, r3, r4, r5])
    assert (t["prs_merged_default_branch"], t["merges_examined"], t["cases"], t["fixed_inside_pr"]) == (2, 2, 3, 3), t
    print("inside checks passed")


def table():
    """bench/results/inside.md: one row per repository, then every case."""
    saved = json.loads(RESULTS.read_text())
    out = ["# PRs that took in the default branch and got a call that does not bind\n",
           "Written by `bench/inside.py --table` from `bench/results/inside.json`. The rule",
           "and what it cannot see are in the docstring of `bench/inside.py`. The window is",
           "every PR merged into the default branch from 2026-11-12 to 2026-11-25 (UTC).\n",
           "| Repository | Merged PRs | PRs that merged the default branch in | Merges from the default branch | "
           "PRs force-pushed onto a newer base | Force-pushes onto a newer base | Points where a new call reaches a function "
           "the other side changed | Cases: call does not bind | Fixed inside the PR | Still there at the merge | Merge conflicted (not counted) |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for repo, r in saved.get("window", {}).items():
        out.append(f"| {repo} | {r['prs']} | {r['prs_merged_default_branch']} | {r['merges_examined']} | "
                   f"{r['prs_force_pushed_onto_newer_base']} | {r['force_pushes_examined']} | {r['weaker_points']} | "
                   f"{len(r['cases'])} in {r['case_prs']} PRs | {r['fixed_inside_pr']} | {r['not_fixed_in_pr_still_at_merge']} | {r['conflicted_not_counted']} |")
    out.append("\nThe merged PR counts for NousResearch/hermes-agent (2097) and home-assistant/core (1728) differ by 2 from "
               "[`frequency.md`](frequency.md) (2099 and 1726; the total, 8146, is the same) because this script fetched the list of PRs "
               "merged in the window from GitHub again on 4 December 2026, while `frequency.md` was counted from the list "
               "fetched before its commit on 26 November 2026; that earlier list was not kept, so which PRs differ is not known.")
    out.append("\nCorrected on 11 December 2026. The version of 5 December 2026 counted 58 cases in 24 PRs: it decided "
               "whether git merges a point cleanly with `git merge-tree --write-tree --quiet`, which exits 0 on some merges "
               "that conflict, so cases at those merges were counted as clean. The decision now uses the exit code without "
               "`--quiet`.")
    fixed = [c["fix"] for r in saved.get("window", {}).values() for c in r["cases"] if c["fix"]]
    if fixed:
        out.append(f"\nCommits to the fix: median {median(f['commits'] for f in fixed)}, "
                   f"{min(f['commits'] for f in fixed)} to {max(f['commits'] for f in fixed)}. "
                   f"Hours: median {round(median(f['hours'] for f in fixed), 2)}, {min(f['hours'] for f in fixed)} to {max(f['hours'] for f in fixed)}.")
    for which in ("window", "known"):
        rs = saved.get(which, {})
        if rs:
            out.append(f"\n## Cases ({'in the window' if which == 'window' else 'named PRs'})\n")
        for repo, r in rs.items():
            gh = f"https://github.com/{repo}"
            for c in r["cases"]:
                fix = c["fix"]
                out.append(f"- [{repo}#{c['pr']}]({gh}/pull/{c['pr']}), {c['kind']} "
                           f"[{c['at'][:10]}]({gh}/commit/{c['at']}), {c['direction']}. `{c['file']}:{c['line']}` "
                           f"`{c['call'][:100]}` calls `{c['callee']}`: at fork `{c['at_fork']}`, on the other side "
                           + (f"`{c['other_side']}`" if c["other_side"] else "removed") + ". "
                           + (f"Fixed by [{fix['commit'][:10]}]({gh}/commit/{fix['commit']}), {fix['commits']} commits and "
                              f"{fix['hours']} hours later{' (cannot tell after this commit)' if fix['unclear'] else ''}."
                              if fix else "Not fixed inside the PR; "
                              + ("still there when it merged." if c["still_at_merge"] else "gone when it merged.")))
    TABLE.write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="*")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--until", default="2026-11-25")
    ap.add_argument("--pr", type=int, action="append", default=[])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--table", action="store_true")
    ap.add_argument("--part", default="0/1", help="i/k: run one of k parts of the PRs not yet examined")
    ap.add_argument("--collect", action="store_true", help="totals from the rows of a run and its parts")
    a = ap.parse_args()
    if a.check:
        check()
    for repo in a.repos:
        collect(repo, a.days, a.until) if a.collect else run(repo, a.days, a.until, a.pr, a.part)
    if a.table:
        table()
