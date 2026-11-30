"""PR replay: on real merged pull requests, how often did the base branch
change a function that the PR's new code calls, after the PR last synced?

    python bench/replay.py owner/repo [owner/repo ...] [--prs 15]
    python bench/replay.py owner/repo --pr 123 --pr 456    named PRs only, written
                                                          to cases/ and left out of the summary
    python bench/replay.py --summary
    python bench/replay.py --sample 20     flagged cases to label by hand

One JSON line per PR goes to bench/run/replay/<owner>__<repo>.jsonl. Needs
`gh` (logged in) and `git`. Three commits per PR: head (the PR's last commit),
base (the base branch just before the merge) and sync (their merge base: the
last point where the PR had the base's changes).

This measures exposure, not harm: merged PRs passed their checks.
ponytail: calls are resolved from the code (imports, same-file names, and
methods on a name the code binds to a class; nothing inherited or returned
from a call); the share resolved is reported with the result.
"""
import argparse
import builtins
import json
import random
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from premise import check, contract, recorder  # noqa: E402

OUT = Path(__file__).resolve().parent / "run" / "replay"
BRIEFED = ("broken", "changed")  # verdicts that would interrupt an agent


def sh(*cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd[:4])}...: {r.stderr.decode(errors='replace')[:300]}")
    return r.stdout


def symbols(src, rel):
    """{name: entry} with the full source of each span in entry["full"]."""
    entries, imports = recorder.parse(src, ".py", rel)
    lines = (src or b"").replace(b"\r\n", b"\n").split(b"\n")
    for e in entries:
        e["full"] = b"\n".join(lines[e["start"] - 1:e["end"]]).decode(errors="replace")
    return {e["name"]: e for e in entries}, imports


def base_of(git, n, m, head):
    """The base branch just before PR n's merge commit m ("" if git cannot tell)."""
    parents = git("rev-list", "--parents", "-n1", m).split()[1:]
    if len(parents) == 2:
        return parents[0]
    if f"(#{n})" in git("log", "-1", "--format=%s", m):  # squash merge
        return git("rev-parse", f"{m}~1")
    # rebase merge: the PR's commits were replayed onto the base
    return git("rev-parse", f"{m}~{max(1, int(git('rev-list', '--count', head, f'^{m}')))}", check=False)


def replay(repo, root, pr):
    """One PR -> one result row."""
    def git(*a, check=True):
        return sh("git", *a, cwd=root, check=check).decode(errors="replace").strip()

    def show(commit, f):
        r = subprocess.run(["git", "show", f"{commit}:{f}"], cwd=root, capture_output=True)
        return r.stdout if r.returncode == 0 else None

    n, m, head = pr["number"], (pr.get("mergeCommit") or {}).get("oid"), pr["headRefOid"]
    row = {"repo": repo, "pr": n, "author": (pr.get("author") or {}).get("login"),
           "bot": bool((pr.get("author") or {}).get("is_bot")), "status": "usable", "findings": []}
    if not m or any(subprocess.run(["git", "cat-file", "-e", c], cwd=root, capture_output=True).returncode
                    for c in (head, m)):  # merged into a branch other than the default one
        return {**row, "status": "no-commits"}
    base = base_of(git, n, m, head)
    sync = git("merge-base", head, base, check=False) if base else ""
    if not sync:
        return {**row, "status": "no-merge-base"}
    row.update(head=head, base=base, sync=sync, base_commits=int(git("rev-list", "--count", f"{sync}..{base}")))
    pr_files = [f for f in git("diff", "--name-only", "--diff-filter=AM", sync, head, "--", "*.py").split("\n") if f]
    if not pr_files:
        return {**row, "status": "no-python"}
    if sync == base:
        return {**row, "status": "base-unmoved"}
    # Git's merge of the two: `premise check` grades a finding again there (check.confirm), and so does this.
    r = subprocess.run(["git", "merge-tree", "--write-tree", head, base], cwd=root, capture_output=True)
    row["merge"] = {0: "clean", 1: "conflicts"}.get(r.returncode, "error")
    tree = r.stdout.split()[0].decode() if r.returncode == 0 else None
    merged = (lambda f: show(tree, f)) if tree else None
    row.update(side(root, git, show, sync, head, base, merged))
    # The other direction: the base's new code calls a function this PR changed.
    row["reverse"] = side(root, git, show, sync, base, head, merged).get("findings", [])
    return row


def side(root, git, show, sync, mine, theirs, merged=None):
    """Functions `theirs` changed since `sync` that code `mine` wrote since then calls.
    `merged`: show(path) for git's merge of the two, or None when it conflicts."""
    row = {"findings": []}
    pr_files = [f for f in git("diff", "--name-only", "--diff-filter=AM", sync, mine, "--", "*.py").split("\n") if f]
    base_files = [f for f in git("diff", "--name-only", sync, theirs, "--", "*.py").split("\n") if f]
    head, base = mine, theirs

    # What the base changed while the PR was open: {(file, name): (old, new|None)}
    moved = {}
    for f in base_files:
        old, new = symbols(show(sync, f), f)[0], symbols(show(base, f), f)[0]
        for name, e in old.items():
            if e["kind"] == "symbol" and name != "<module>" and (name not in new or new[name]["hash"] != e["hash"]):
                moved[(f, name)] = (e, new.get(name))
    row["base_changed_functions"] = len(moved)
    if not moved:
        return row

    # Upper bound: base changes with a nameable contract change (or a removal),
    # matched to the PR's calls by bare name, so method calls count too.
    named, nameable = {}, 0
    for (f, name), (old, new) in moved.items():
        co, cn = contract.of(old["full"]), new and contract.of(new["full"])
        nameable += bool(new is None or (co and cn and contract.diff(co, cn)))
        if new is None or (co and cn and (contract.diff(co, cn) or contract.deps(co, cn))):
            named.setdefault(old["leaf"], []).append((f, name, old, new))
    row["base_contract_changes"] = nameable
    row["loose"] = []

    # What the PR's new code calls, resolved in the PR's own tree.
    git("checkout", "-q", "-f", "--detach", head)
    calls = resolved = 0
    for f in pr_files:
        here, imports = symbols((root / f).read_bytes(), f)
        before = symbols(show(sync, f), f)[0]
        # No class with methods: its span would re-count every call in its methods,
        # including ones this PR did not write. A function with nested defs counts,
        # as it does in the recorder (a test that defines stub classes inside it).
        written = [e for name, e in here.items() if (name not in before or before[name]["hash"] != e["hash"])
                   and not (contract.header(e["full"]).startswith("class ") and any(o.startswith(name + ".") for o in here))]
        for w in written:
            for leaf in {c.rsplit(".", 1)[-1] for c in w["calls"]} & set(named):
                for cf, cname, old, new in named[leaf]:
                    if w["name"] == cname and cf == f:
                        continue
                    v, changes = contract.verdict(old["full"], new and new["full"], [w["full"]], leaf)
                    row["loose"].append({"callee": f"{cf}#{cname}", "caller": f"{f}#{w['name']}", "verdict": v,
                                         "changes": [c["text"] for c in changes], "candidates": len(named[leaf]),
                                         "test": "test" in f.lower()})
        targets, _, pairs = recorder.resolve_calls(written, list(here.values()), imports, root / f, root)
        calls += sum(1 for w in written for c in w["calls"] if c not in vars(builtins))
        resolved += len(pairs)
        for t in targets:
            hit = moved.get((t["path"], t["name"]))
            if not hit:  # untouched by base
                continue
            old, new = hit
            callers = [here[c]["full"] for c in t["callers"]]
            # Functions in the same file that those callers call, as check.HELPERS reads them.
            helpers = [h["name"] for h in targets
                       if h["path"] == f and h["name"] in here and set(h["callers"]) & set(t["callers"])]
            v, changes = contract.verdict(old["full"], new and new["full"], callers, t["leaf"],
                                          [here[h]["full"] for h in helpers])
            first, callee = v, f"{t['path']}#{t['name']}"
            v, changes, fits = check.confirm(v, [c["text"] for c in changes], lambda: merged, old["full"], callee,
                                             f, t["callers"], helpers, callers)
            row["findings"].append({
                "callee": callee, "caller_file": f, "callers": t["callers"],
                "verdict": v or "format-only", "changes": changes,
                "before_merge": first if v != first else None, "fits_after_merge": fits,
                "test": "test" in f.lower(), "both": hit[0]["hash"] != t["hash"],  # the PR changed the callee too
                "old": old["full"][:4000], "new": new and new["full"][:4000]})
    row.update(calls=calls, resolved=resolved)
    return row


def run(repo, prs, only=()):
    OUT.mkdir(parents=True, exist_ok=True)
    root = OUT / "repos" / repo.replace("/", "__")
    if not root.exists():
        sh("git", "clone", "--quiet", "--no-checkout", "--single-branch",f"https://github.com/{repo}.git", str(root))
    fields = "number,author,mergeCommit,headRefOid"
    listed = [json.loads(sh("gh", "pr", "view", str(n), "--repo", repo, "--json", fields)) for n in only] or json.loads(
        sh("gh", "pr", "list", "--repo", repo, "--state", "merged", "--limit", str(prs), "--json", fields))
    sh("git", "fetch", "-q", "origin", cwd=root, check=False)
    sh("git", "fetch", "-q", "origin", *[f"+refs/pull/{p['number']}/head:refs/pr/{p['number']}" for p in listed],
       cwd=root, check=False)
    dest = OUT / "cases" if only else OUT
    dest.mkdir(exist_ok=True)
    with open(dest / f"{repo.replace('/', '__')}.jsonl", "w") as out:
        for p in listed:
            try:
                row = replay(repo, root, p)
            except Exception as e:  # one odd PR must not lose the repository
                row = {"repo": repo, "pr": p["number"], "status": "error", "error": str(e)[:200], "findings": []}
            out.write(json.dumps(row) + "\n")
            flags = Counter(f["verdict"] for f in row["findings"])
            rev = Counter(f["verdict"] for f in row.get("reverse", []))
            print(f"{repo}#{row['pr']}: {row['status']} {dict(flags) or ''} reverse {dict(rev) or ''}", flush=True)
            for f in (row["findings"] + [{**f, "verdict": "reverse " + f["verdict"]} for f in row.get("reverse", [])]) if only else ():
                before = f" (graded {f['before_merge']} before git's merge)" if f.get("before_merge") else ""
                print(f"    {f['verdict']}{' (both sides changed it)' if f['both'] else ''}{before}: {f['callee']} <- {f['caller_file']} {f['callers']}: {'; '.join(f['changes'])}")


def rows():
    return [json.loads(line) for f in sorted(OUT.glob("*.jsonl")) for line in f.read_text().splitlines()]


def summary():
    rs = rows()
    usable = [r for r in rs if r["status"] == "usable"]

    def flagged(verdicts, tests=True):
        return sum(1 for r in usable if any(f["verdict"] in verdicts and (tests or not f["test"]) for f in r["findings"]))

    def pct(n):
        return f"{n} ({100 * n / max(1, len(usable)):.1f}%)"

    print(f"repositories: {len({r['repo'] for r in rs})}   PRs looked at: {len(rs)}")
    print("status:", dict(Counter(r["status"] for r in rs)))
    print(f"usable PRs (Python added, base moved since last sync): {len(usable)}")
    print(f"  base changed a function the PR calls (any verdict): {pct(flagged(('broken', 'changed', 'changed elsewhere', 'touched', 'unknown', 'format-only')))}")
    print(f"  briefed (broken or changed):                        {pct(flagged(BRIEFED))}")
    print(f"  briefed, caller is not a test file:                 {pct(flagged(BRIEFED, tests=False))}")
    print(f"  base had any nameable contract change in the window:  {pct(sum(1 for r in usable if r.get('base_contract_changes')))}")
    for label, ok in (("any name match", lambda x: True), ("unique name", lambda x: x["candidates"] == 1),
                      ("unique name, not a test", lambda x: x["candidates"] == 1 and not x["test"])):
        print(f"  upper bound, briefed by bare-name match ({label}): "
              + pct(sum(1 for r in usable if any(x["verdict"] in BRIEFED and ok(x) for x in r.get("loose", [])))))
    print("findings by verdict:", dict(Counter(f["verdict"] for r in usable for f in r["findings"])))
    calls, res = sum(r.get("calls", 0) for r in usable), sum(r.get("resolved", 0) for r in usable)
    print(f"calls in new code (builtins excluded): {calls}, resolved to a function in the repository: {res} ({100 * res / max(1, calls):.0f}%)")
    print("control: format-only changes are never briefed by construction (contracts are read from the syntax tree)")


def sample(k):
    cases = [(r, f) for r in rows() for f in r["findings"] if f["verdict"] in BRIEFED]
    random.Random(0).shuffle(cases)
    for r, f in cases[:k]:
        print(f"\n=== {r['repo']}#{r['pr']}  {f['verdict']}: {f['callee']}  <- {f['caller_file']} {f['callers']}")
        print("    " + "; ".join(f["changes"]))
        print(f"    https://github.com/{r['repo']}/pull/{r['pr']}   base {r['sync'][:9]}..{r['base'][:9]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="*")
    ap.add_argument("--prs", type=int, default=15)
    ap.add_argument("--pr", type=int, action="append", default=[])
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--sample", type=int)
    a = ap.parse_args()
    for repo in a.repos:
        run(repo, a.prs, a.pr)
    if a.sample:
        sample(a.sample)
    if a.summary or (a.repos and not a.pr):
        summary()
