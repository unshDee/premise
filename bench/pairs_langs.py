"""Pairs of open pull requests in JavaScript, TypeScript, Go, Rust or Java (experimental, PREMISE_LANGS).

For each repository (a clone in a directory named after it, in the current directory), reads the open pull
requests with fewer than 60 changed files that target the default branch, and lists the pairs (A, B) where A
changes the first line of a function and B's added lines contain a call of that name. For each pair that git
merges without a conflict (the default branch, then A, then B), runs `premise check --from-git` with
PREMISE_LANGS=1 on B against the default branch with A merged, and prints HIT when the check reports that
function as breaking. It reads code with git and never runs it. A hit is then run on a GitHub runner with
.github/workflows/pairs-run.yml; results are in bench/results/langs-pairs.md.

    git clone https://github.com/ollama/ollama && uv run --project <premise> python <premise>/bench/pairs_langs.py ollama/ollama

The candidate list is a rough filter on diff lines (regular expressions); the grading is Premise's.
"""
import json, os, re, subprocess, sys, itertools, collections
P = str(__import__("pathlib").Path(__file__).resolve().parent.parent)
EXT = ("*.go", "*.ts", "*.tsx", "*.js", "*.jsx", "*.rs", "*.java")
DEFS = [re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?(\w+)\s*[\[(]"), re.compile(r"\bfunction\s*\*?\s*(\w+)\s*[(<]"),
        re.compile(r"\b(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*(?::[^=>]+)?=>"),
        re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(\w+)"),
        re.compile(r"^\s+(?:(?:public|private|protected|static|async|override|readonly)\s+)*(\w+)\s*(?:<[^>]*>)?\([^)]*\)\s*(?::[^{]+)?\{\s*$")]
CALL = re.compile(r"\b([A-Za-z_]\w{4,})\s*\(")
SKIP = {"function", "return", "switch", "catch", "while", "append", "print", "println", "printf", "sprintf", "errorf", "string", "require", "expect", "describe", "assert", "equal"}
def git(d, *a, check=False):
    return subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, errors="replace")
def name_of(line):
    for r in DEFS:
        m = r.search(line)
        if m and m.group(1).lower() not in SKIP: return m.group(1)
def facts(d, base, ref):
    fork = git(d, "merge-base", base, ref).stdout.strip()
    if not fork: return None
    minus, plus, calls = {}, {}, set()
    for line in git(d, "diff", "-U0", "--no-color", fork, ref, "--", *EXT).stdout.splitlines():
        if line.startswith(("+++", "---")): continue
        if line[:1] in "+-":
            n = name_of(line[1:])
            if n: (minus if line[0] == "-" else plus)[n] = " ".join(line[1:].split())
            elif line[0] == "+" and not line[1:].lstrip().startswith(("//", "*", "#")):
                calls.update(c for c in CALL.findall(line[1:]) if c.lower() not in SKIP)
    changed = {n for n, t in minus.items() if plus.get(n) != t and len(n) >= 5}
    return fork, changed, calls
def main(repo):
    d = repo.split("/")[1]
    if not os.path.isdir(d): return
    prs = json.loads(subprocess.run(["gh", "pr", "list", "-R", repo, "--state", "open", "--limit", "200", "--json", "number,changedFiles,baseRefName"], capture_output=True, text=True).stdout or "[]")
    head = git(d, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").stdout.strip()
    info = {}
    for p in prs:
        if p["changedFiles"] >= 60 or "origin/" + p["baseRefName"] != head: continue
        ref = f"pr-{p['number']}"
        if git(d, "rev-parse", "-q", "--verify", ref).returncode and git(d, "fetch", "-q", "origin", f"pull/{p['number']}/head:{ref}").returncode: continue
        f = facts(d, head, ref)
        if f and (f[1] or f[2]): info[p["number"]] = f
    cands = []
    for a, b in itertools.permutations(info, 2):
        names = info[a][1] & info[b][2]
        names -= info[b][1]  # B changes it too
        if names: cands.append((a, b, sorted(names)))
    print(repo, len(info), "prs with facts,", len(cands), "candidate pairs", flush=True)
    done = 0
    for a, b, names in sorted(cands, key=lambda c: len(c[2]))[int(os.environ.get("PAIRS_FROM", 0)):int(os.environ.get("PAIRS_TO", 80))]:
        t = git(d, "merge-tree", "--write-tree", head, f"pr-{a}")
        if t.returncode: continue
        ca = git(d, "commit-tree", t.stdout.split()[0], "-p", head, "-p", f"pr-{a}", "-m", f"base+{a}").stdout.strip()
        if not ca or git(d, "merge-tree", "--write-tree", ca, f"pr-{b}").returncode: continue
        wt = os.path.abspath(f"wt-pairs-{d}"); store = os.path.abspath(f"store-pairs-{d}")
        subprocess.run(["rm", "-rf", wt, store]); git(d, "worktree", "prune")
        if git(d, "worktree", "add", "-q", "-B", f"pairs-{d}", wt, f"pr-{b}").returncode: continue
        r = subprocess.run(["nice", "-n", "10", "timeout", "150", "uv", "run", "--project", P, "premise", "check", "--from-git", "--base", ca, "--json"],
                           cwd=wt, capture_output=True, text=True, env={**os.environ, "PREMISE_LANGS": "1", "PREMISE_STORE": store})
        git(d, "worktree", "remove", "--force", wt); done += 1
        try: out = json.loads(r.stdout)
        except Exception: print("  ", repo, a, b, "no json", r.stderr[-200:].replace("\n", " "), flush=True); continue
        hits = [(x["symbol"], x["severity"], x.get("changes"), x.get("file"), x.get("callers")) for x in out.get("findings", []) + out.get("breaks", [])
                if x["verdict"] == "broken" and x["symbol"].rsplit("#", 1)[-1].rsplit(".", 1)[-1] in names]
        other = [x["symbol"] for x in out.get("findings", []) if x["verdict"] == "broken"]
        print("  ", "HIT" if hits else "no ", repo, f"A=#{a} B=#{b}", names[:4], hits[:3], "| all broken:", other[:4], flush=True)
        if hits: json.dump({"repo": repo, "a": a, "b": b, "base": head, "names": names, "hits": hits}, open(f"hit-{d}-{a}-{b}.json", "w"))
    print(repo, "ran", done, flush=True)
for repo in sys.argv[1:]:
    try: main(repo)
    except Exception as e: print(repo, "FAILED", repr(e)[:200], flush=True)
