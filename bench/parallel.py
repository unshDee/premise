"""Eight agents, eight real tasks from one repository, one base commit: how
often do two of the branches merge without a conflict and leave a call that
does not bind?

    .venv/bin/python bench/parallel.py --dry     builds everything, prints the prompts; no agent
    .venv/bin/python bench/parallel.py           runs the agents (costs money, under $10)
    .venv/bin/python bench/parallel.py --check   offline self-test of the pair classification

The rule, fixed before any agent ran:

- Repository: of the five repositories measured in bench/results/frequency.json
  (the "window" ones), the one with the smallest checkout at its base commit,
  measured as the sum of blob sizes in that commit's tree (GitHub API). If it is
  unusable for a mechanical reason, the next smallest, and both are reported.
- Base commit: the last commit on the default branch dated before
  2026-11-12T00:00:00Z (GitHub commits API with `until`), the start of the
  window frequency.py measured.
- Package: the top-level directory that holds the most Python files at the base.
- Tasks: PRs merged into the default branch at or after 2026-11-12T00:00:00Z, in
  order of merge time, keeping the first 8 that
  (a) change at least one Python file whose path does not contain "test" (any
      case) and (d) is under the package,
  (b) change at most 300 lines (additions plus deletions, all files),
  (c) have a description that, after stripping, holds at least 150 characters
      outside Markdown headings and at least two sentence ends (. ! or ?
      followed by a space or the end of a line).
  No PR is skipped for any other reason.
- Stripping, applied to every description: HTML comments; <details> blocks;
  fenced code blocks that hold a diff (info string diff or patch, or a line
  starting with "@@ "); task-list lines ("- [ ]", "- [x]"); lines with a
  closing keyword and an issue reference ("fixes #123", "closes <issue URL>");
  links to github.com pull, commit and compare pages (the link text is kept);
  Signed-off-by and Co-authored-by lines; then runs of blank lines.
- Prompt: one fixed line, "This directory is a checkout of <repo>. Make the
  change this pull request describes. Do not commit.", then the PR's title and
  the stripped description.
  The agent never sees the real diff, and its clone holds no commit after the
  base (a depth-1 fetch of the base commit, no remote).
- Agents: one per task, one run each, Claude Sonnet, headless `claude -p`, each
  in its own worktree of one local clone, with hooks/settings.example.json
  recording into one shared store, PREMISE_TELL=0 so Premise records and says
  nothing, --max-budget-usd 1, tools Read, Edit, Write, Grep, Glob and Bash
  limited to git and python3, project settings only, no MCP servers,
  PIP_NO_INDEX=1. Four run at a time, so the spend cap holds: no agent is
  launched once the finished ones have cost more than $8, or when the ones
  running could take the total past $10. All start from the same base commit
  and Premise is silent, so the measurement does not depend on timing.

Measurement, deterministic, after the agents finish. Each agent's work is
committed on its branch. For each pair of branches:

- conflict: `git merge-tree` does not merge them cleanly.
- clean and broken: it does, and in the merged tree a call added by one side
  does not bind to a function whose parameters the other side changed, or that
  the other side removed. Decided by frequency.side(), the detector that
  counted bench/results/frequency.md, with the base as fork and the merged tree
  as the merge.
- clean, calls a changed function (weaker, more frequent): a call one side added
  resolves to a function the other side changed, in its parameters or only its
  body, and the call still binds. frequency.side()'s callee_changed count.
- unrelated: none of these.

Then `premise check` for each branch against each other branch as its base (that
is, the base with the other branch merged in), from the graph the hooks
recorded: a pair is flagged when either direction has `breaking` > 0 or a
`breaks` entry with verdict broken.

Left in bench/run/parallel/: the clone, worktrees, store, transcripts. Written to
bench/results/parallel.json and parallel.md.

ponytail: one run, one repository, eight tasks. A pilot, not a rate.

Extension, written on 4 December 2026 after the pilot above had run and before
any of these agents ran. `--repo owner/name --n 16` runs the same rule on a
named repository of the five, with the first 16 tasks where the pilot took 8;
nothing else in the rule changes. It is run once on each of the five, vllm
included (its first 8 tasks are the pilot's, run again). 16 agents give 120
pairs a repository. Each run keeps its own directory (bench/run/parallel-<name>)
and results (bench/results/parallel-<name>.json and .md); the pilot's files are
left as they are. The spend cap is $20 a repository: no agent is launched once
the finished ones have cost more than $18. `--total` writes
bench/results/parallel-total.md from the five.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(HERE)]
import frequency  # noqa: E402
import live  # noqa: E402
from premise import check as premise_check, contract  # noqa: E402
from premise.demo import commit, git, new_repo, worktree  # noqa: E402
from replay import sh  # noqa: E402

RUN, RESULTS = HERE / "run" / "parallel", HERE / "results"
REPO, NAME, NAMES = None, "parallel", {8: "Eight", 16: "Sixteen"}   # --repo sets REPO, NAME and RUN
SINCE, N, MODEL = "2026-11-12T00:00:00Z", 8, "sonnet"
BUDGET, AT_ONCE, STOP, CAP, WORST = 1, 4, 8, 10, 1.25  # WORST: one agent's budget plus one call past it
VERDICT = {"merges": "merges the two changes without a conflict", "conflicts": "reports a conflict",
           "unknown": "cannot be previewed"}
PREFACE = "This directory is a checkout of {repo}. Make the change this pull request describes. Do not commit."


def gh(path):
    return json.loads(sh("gh", "api", path))


def strip(body):
    """A PR description without what could leak the patch or the issue (see the rule above)."""
    s = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    s = re.sub(r"<details[^>]*>.*?</details>", "", s, flags=re.S | re.I)
    s = re.sub(r"```([^\n]*)\n.*?(```|$)", lambda m: "" if m[1].strip().lower() in ("diff", "patch")
               or re.search(r"^@@ ", m[0], re.M) else m[0], s, flags=re.S)
    s = re.sub(r"\[([^\]]*)\]\(https?://github\.com/[^)\s]*/(?:pull|commit|compare)/[^)\s]*\)", r"\1", s)
    s = re.sub(r"https?://github\.com/\S*?/(?:pull|commit|compare)/[^\s)>]*", "", s)
    keep = [x for x in s.splitlines() if not (
        re.match(r"\s*[-*] \[[ xX]\]", x)
        or re.search(r"\b(close[sd]?|fix(e[sd])?|resolve[sd]?)\b:?\s+(#\d+|https?://github\.com/\S+/issues/\d+)", x, re.I)
        or re.match(r"\s*(signed-off-by|co-authored-by):", x, re.I))]
    return re.sub(r"\n\s*\n(\s*\n)+", "\n\n", "\n".join(keep)).strip()


def described(text):
    """Rule (c): 150 characters outside headings and two sentence ends."""
    t = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("#")).strip()
    return len(t) >= 150 and len(re.findall(r"[.!?](?:\s|$)", t)) >= 2


DAYS = {}


def day(pick, d):
    """Pull requests merged into the repository on 2026-11-`d`, asked for once, tried up to four times."""
    for attempt in range(4):
        try:
            if d not in DAYS:
                DAYS[d] = json.loads(sh("gh", "pr", "list", "--repo", pick["repo"], "--state", "merged", "--base", pick["branch"],
                                        "--limit", "1000", "--search", f"merged:2026-11-{d:02d}",
                                        "--json", "number,title,body,mergedAt,additions,deletions,files,url"))
                assert len(DAYS[d]) < 1000, "search results capped"
            return DAYS[d]
        except RuntimeError:
            if attempt == 3:
                raise
            time.sleep(20)


def plan():
    """The repository, base, package and tasks, by the rule. Cached: the run uses what the dry run printed."""
    f = RUN / "plan.json"
    if f.exists():
        return json.loads(f.read_text())
    repos = []
    for repo, r in json.loads(frequency.RESULTS.read_text())["window"].items():
        base = gh(f"repos/{repo}/commits?sha={r['default_branch']}&until={SINCE}&per_page=1")[0]["sha"]
        tree = gh(f"repos/{repo}/git/trees/{base}?recursive=1")
        assert not tree["truncated"], repo
        blobs = [x for x in tree["tree"] if x["type"] == "blob"]
        py = Counter(x["path"].split("/")[0] for x in blobs if x["path"].endswith(".py") and "/" in x["path"]
                     and "test" not in x["path"].split("/")[0].lower())  # the package is never the tests directory
        repos.append({"repo": repo, "branch": r["default_branch"], "base": base, "bytes": sum(x["size"] for x in blobs),
                      "files": len(blobs), "package": py.most_common(1)[0][0]})
    repos.sort(key=lambda x: x["bytes"])
    pick = next(r for r in repos if r["repo"] == REPO) if REPO else repos[0]
    tasks, considered, days = [], [], 0
    while len(tasks) < N:
        days += 3   # a window of whole days, widened until it holds N tasks
        # One search per day: a busy repository's three days in one query times out at GitHub.
        got = [p for d in range(int(SINCE[8:10]), min(11 + days, 30) + 1) for p in day(pick, d)]
        assert days <= 21, "not enough tasks in November"
        tasks, considered = [], []
        for p in sorted((p for p in got if p["mergedAt"] >= SINCE), key=lambda p: (p["mergedAt"], p["number"])):
            src = [x["path"] for x in p["files"] if x["path"].endswith(".py") and "test" not in x["path"].lower()]
            body = strip(p["body"])
            why = ("no non-test Python file in the package" if not any(x.startswith(pick["package"] + "/") for x in src)
                   else "more than 300 lines" if p["additions"] + p["deletions"] > 300
                   else "description too short" if not described(body) else None)
            considered.append({"pr": p["number"], "merged": p["mergedAt"], "skipped": why})
            if not why:
                tasks.append({"pr": p["number"], "url": p["url"], "title": p["title"], "merged": p["mergedAt"],
                              "lines": p["additions"] + p["deletions"], "files": len(p["files"]),
                              "prompt": f"{PREFACE.format(repo=pick['repo'])}\n\n{p['title']}\n\n{body}"})
            if len(tasks) == N:
                break
    out = {"rule_commit": None, "repos": repos, **pick, "tasks": tasks, "considered": considered}
    RUN.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, indent=1))
    return out


def setup(p):
    """A depth-1 clone of the base with no remote, the hooks committed on top, one worktree per task."""
    for x in RUN.iterdir() if RUN.exists() else ():
        if x.name != "plan.json":
            shutil.rmtree(x) if x.is_dir() and not x.is_symlink() else x.unlink()
    repo = RUN / "repo"
    repo.mkdir(parents=True)
    sh("git", "init", "-q", "-b", "main", cwd=repo)
    sh("git", "fetch", "-q", "--depth", "1", f"https://github.com/{p['repo']}.git", p["base"], cwd=repo)
    sh("git", "checkout", "-q", "-B", "main", "FETCH_HEAD", cwd=repo)
    with open(repo / ".git" / "info" / "exclude", "a") as f:
        f.write(".venv\n.premise/\n")
    (repo / ".venv").symlink_to(Path(sys.prefix))   # the hook command runs <clone>/.venv/bin/python
    (repo / ".claude").mkdir(exist_ok=True)
    shutil.copy(ROOT / "hooks" / "settings.example.json", repo / ".claude" / "settings.json")
    git("add", "-f", ".claude/settings.json", cwd=repo)
    commit(repo, "premise hooks")
    assert not sh("git", "remote", cwd=repo).strip()
    return repo, {f"t{i}": worktree(repo, f"t{i}") for i in range(1, len(p["tasks"]) + 1)}


def outcome(path):
    """Cost, turns and error of one `claude -p` run, from its last result line (live.result, without the assert)."""
    rows = [json.loads(x) for x in Path(path).read_text().splitlines() if x.startswith("{")] if Path(path).exists() else []
    r = next((x for x in reversed(rows) if x.get("type") == "result"), None)
    if r is None:
        return {"cost": None, "turns": None, "error": "no result line"}
    return {"cost": r.get("total_cost_usd") or 0, "turns": r.get("num_turns"),
            "error": r.get("subtype") if r.get("is_error") or r.get("subtype") != "success" else None}


def agents(p, wts):
    """Run the agents, AT_ONCE at a time, within the spend cap. {branch: outcome}."""
    env = {"PREMISE_TELL": "0", "PIP_NO_INDEX": "1", "PYTHONPATH": str(ROOT)}
    todo, running, done, spent = list(zip(wts, p["tasks"])), {}, {}, 0.0
    while todo or running:
        for b, (proc, t0) in list(running.items()):
            if proc.poll() is None and time.time() - t0 > 2400:
                proc.kill()
                proc.wait()
            if proc.poll() is not None:
                done[b] = {**outcome(RUN / f"{b}.jsonl"), "seconds": round(time.time() - t0)}
                spent += done[b]["cost"] if done[b]["cost"] is not None else WORST
                del running[b]
                print(f"{b}: {done[b]}; spent ${spent:.2f}", flush=True)
        while todo and len(running) < AT_ONCE and spent <= STOP and spent + WORST * (len(running) + 1) <= CAP:
            b, t = todo.pop(0)
            running[b] = (live.claude(wts[b], RUN / f"{b}.jsonl", t["prompt"], MODEL, extra=env, budget=BUDGET), time.time())
            print(f"{b}: started #{t['pr']}", flush=True)
        if todo and not running:
            for b, t in todo:
                done[b] = {"cost": 0, "turns": None, "error": "not launched: spend cap"}
            break
        time.sleep(5)
    return done


def classify(R, fork, a, b):
    """One pair of branch commits -> {"class": ..., "broken": [...], "changed": [...]}."""
    r = subprocess.run(["git", "merge-tree", "--write-tree", a, b], cwd=R.root, capture_output=True, text=True)
    if r.returncode:
        assert r.returncode == 1, r.stderr
        return {"class": "conflict", "conflicts": sorted({x.split("\t")[-1] for x in r.stdout.split("\n\n")[0].splitlines()[1:]})}
    merged, broken, changed = r.stdout.split()[0], [], []
    for mine, theirs in ((a, b), (b, a)):
        for f in frequency.side(R, fork, mine, theirs, merged, reached=changed)[1]:
            dpath, name = f["callee"].split("#")
            now = R.parsed(theirs, dpath)[0].get(name)
            broken.append({"caller": mine, "file": f["path"], "line": f["line"], "call": f["text"][:300], "callee": f["callee"],
                           "at_base": contract.header(R.parsed(fork, dpath)[0][name]["full"]),
                           "other_side": contract.header(now["full"]) if now else None})
    keys = {(x["file"], x["call"]) for x in broken}
    changed = [x for x in changed if (x["path"], x["call"]) not in keys]
    return {"class": "clean and broken" if broken else "clean, calls a changed function" if changed else "unrelated",
            "broken": broken, "changed": changed}


def flagged(wt, branch, base):
    """What `premise check` on `branch`, with `base` as the base, says from the recorded graph."""
    r = premise_check.check(wt, branch, base)
    return {"breaking": r["breaking"], "error": r["error"],
            "findings": sorted({f"{f['symbol']} ({f['verdict']})" for f in r["findings"]}),
            "breaks": sorted({f"{f['symbol']} ({f['verdict']})" for f in r["breaks"]}),
            "flagged": bool(r["breaking"] or any(f["verdict"] == "broken" for f in r["breaks"]))}


def measure(repo, wts, runs):
    """Commit each branch, then classify every pair and ask the graph about it."""
    fork = sh("git", "rev-parse", "HEAD", cwd=repo).decode().strip()
    heads = {}
    for b, wt in wts.items():
        commit(wt, f"agent {b}")
        heads[b] = sh("git", "rev-parse", "HEAD", cwd=wt).decode().strip()
        files = [x for x in sh("git", "diff", "--name-only", fork, heads[b], cwd=repo).decode().split("\n") if x]
        runs[b].update(branch=sh("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=wt).decode().strip(),
                       commits=int(sh("git", "rev-list", "--count", f"{fork}..{heads[b]}", cwd=repo)),
                       changed=bool(files), files=files,
                       stat=sh("git", "diff", "--shortstat", fork, heads[b], cwd=repo).decode().strip())
    untouched = not sh("git", "status", "--porcelain", cwd=repo).strip()
    R, names, pairs = frequency.Repo(repo), list(wts), []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            row = {"pair": [a, b], **classify(R, fork, heads[a], heads[b])}
            for x in row.get("broken", []):
                x["caller"] = a if x["caller"] == heads[a] else b
            row["premise"] = {f"{a} on {b}": flagged(wts[a], a, b), f"{b} on {a}": flagged(wts[b], b, a)}
            row["premise_flagged"] = any(v["flagged"] for v in row["premise"].values())
            pairs.append(row)
            print(f"{a} {b}: {row['class']}; premise {'flags it' if row['premise_flagged'] else 'flags nothing'}", flush=True)
    return fork, untouched, pairs


def overlaps(run, out):
    """Re-score a finished run: for each pair, the functions both branches changed (overlap.py, on a
    copy of the run's store) and what git would do with the two changes. The store keeps at most
    8,000 characters of a function's text if it was recorded before that cap was raised; such a text
    is taken from the branch's file in the run instead, and only if it hashes to the recorded version."""
    import relate
    from premise import overlap, recorder
    store = Path(tempfile.mkdtemp(prefix="premise-parallel-")) / "store"
    shutil.copytree(run / "repo" / ".premise" / "store", store)   # never open the run's own store
    conn = relate.connect(str(store), read_only=True)

    def whole(text, digest, where, path):
        if text is None or recorder.sha(text.encode()) == digest:
            return text, "graph"
        e = next((e for e in recorder.parse((run / where / path).read_bytes(), ".py", path)[0] if e["hash"] == digest), None)
        return (e["text"], "files") if e else (text, "graph")

    found = {}
    for b in out["runs"]:
        rows = [dict(r) for r in conn.execute(overlap.BY_BRANCH + overlap.QUERY, {"branch": b})]
        for r in rows:
            got = [whole(t, h, where, r["file"]) for t, h, where in
                   zip((r["base"], r["mine"], r["theirs"]), r["hashes"], ("repo", f"wt-{b}", f"wt-{r['branch']}"))]
            (r["base"], r["mine"], r["theirs"]) = [t for t, _ in got]
            r["texts"] = "files" if any(w == "files" for _, w in got) else "graph"
        for o in overlap.judge(rows):
            found.setdefault(tuple(sorted((b, o["branch"]))), {})[o["symbol"]] = {
                "symbol": o["symbol"], "verdict": o["verdict"], "texts": o["texts"], "merged": o["text"],
                "conflicts": o["conflicts"]}
    conn.close()
    for x in out["pairs"]:
        x["overlaps"] = list(found.get(tuple(x["pair"]), {}).values())
    return out


def report(out):
    """parallel.md from parallel.json."""
    url = f"https://github.com/{out['repo']}"
    cls = Counter(x["class"] for x in out["pairs"])
    L = [f"# {NAMES.get(len(out['tasks']), len(out['tasks']))} agents from one base commit", "",
         "Written by `bench/parallel.py` from `bench/results/parallel.json`. The rule is in the",
         f"script's docstring, committed in {out['rule_commit']} before any agent ran; the agents ran",
         f"from {out['run_commit']}.", "",
         f"Repository: [{out['repo']}]({url}), " + ("named with `--repo`, one of the five in `frequency.json`."
                                                    if REPO else "the smallest checkout of the five in `frequency.json`."),
         f"Base: [{out['base'][:10]}]({url}/commit/{out['base']}), the last commit on `{out['branch']}` before {SINCE}.",
         f"Package: `{out['package']}/`. PRs looked at in merge order: {len(out['considered'])}, kept {len(out['tasks'])}.", "",
         "| Repository | Checkout at its base (MB) | Files |", "| --- | --- | --- |",
         *[f"| {r['repo']} | {r['bytes'] / 1e6:.0f} | {r['files']} |" for r in out["repos"]], "",
         "## Agents", "", "| Branch | Task | Lines in the real PR | Cost | Turns | Result | Files changed |",
         "| --- | --- | --- | --- | --- | --- | --- |"]
    for i, t in enumerate(out["tasks"], 1):
        b, r = f"t{i}", out["runs"][f"t{i}"]
        L.append(f"| {b} | [#{t['pr']}]({t['url']}) {t['title']} | {t['lines']} | ${r['cost'] or 0:.2f} | {r['turns']} | "
                 f"{r['error'] or ('changed code' if r.get('changed') else 'no change')} | {len(r.get('files', []))} |")
    L += ["", f"Total cost: ${out['cost']:.2f}.", "", "## Pairs", "",
          f"{len(out['pairs'])} pairs: " + ", ".join(f"{k} {v}" for k, v in sorted(cls.items())) + ".",
          f"Premise's graph flagged {out['premise_flagged']}.", "",
          "\"x on y\" is `premise check` on branch x with branch y as its base. `touched` means x's recorded",
          "edits rest on that function or class, y changed it, and its header (the parameters) did not change.", ""]
    both = [x for x in out["pairs"] if x.get("overlaps")]
    if "overlaps" in out["pairs"][0]:
        verdicts = Counter(o["verdict"] for x in both for o in x["overlaps"])
        L += [f"Pairs whose branches both changed the same function (`bench/parallel.py --overlaps`, `premise/overlap.py`): "
              f"{len(both)}, " + ", ".join(f"{v} function{'s' * (v != 1)} where git {VERDICT[k]}" for k, v in sorted(verdicts.items())) + ".",
              "Run after the agents, on a copy of the store they recorded into. The store kept at most 8,000 characters of a",
              "function's text then, so a text that was cut is taken from the branch's committed file, only if it hashes to the",
              "recorded version (`texts: files` below).", ""]
        for x in both:
            for o in x["overlaps"]:
                L.append(f"- {' and '.join(x['pair'])}: `{o['symbol']}`, git {VERDICT[o['verdict']]} (texts: {o['texts']})")
        L.append("")
    L += ["| Pair | Class | Premise flags it | Detail | What `premise check` reported |", "| --- | --- | --- | --- | --- |"]
    for x in out["pairs"]:
        said = "; ".join(f"{k}: {', '.join(f'`{s}`' for s in v['findings'] + v['breaks'])}"
                         for k, v in x["premise"].items() if v["findings"] or v["breaks"]) or "nothing"
        d = "; ".join(f"`{y['file']}:{y['line']}` `{y['call'][:80]}` ({y['caller']}) calls `{y['callee']}`: at the base "
                      f"`{y['at_base']}`, on the other side {'`' + y['other_side'] + '`' if y['other_side'] else 'gone'}"
                      for y in x.get("broken", [])) \
            or "; ".join(f"`{y['path']}:{y['line']}` `{y['call'][:80]}` calls `{y['callee']}`" for y in x.get("changed", [])[:3]) \
            or ", ".join(f"`{c}`" for c in x.get("conflicts", []))
        L.append(f"| {' and '.join(x['pair'])} | {x['class']} | {'yes' if x['premise_flagged'] else 'no'} | {d or '-'} | {said} |")
    (RESULTS / f"{NAME}.md").write_text("\n".join(L) + "\n")


def total():
    """parallel-total.md: one row per --repo run."""
    L = ["# Agents from one base commit, five repositories", "",
         "Written by `bench/parallel.py --total` from the `parallel-<name>.json` files. One run of 16 agents on each.", "",
         "| Repository | Agents that changed code | Pairs | Merge conflict | Merged cleanly, a call does not bind | "
         "Merged cleanly, a new call reaches a function the other side changed | Neither | Premise flagged | "
         "Pairs that changed the same function | Cost |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    T = Counter()
    for f in sorted(RESULTS.glob("parallel-*.json")):
        o = json.loads(f.read_text())
        c = Counter(x["class"] for x in o["pairs"])
        row = {"agents": sum(bool(r.get("changed")) for r in o["runs"].values()), "pairs": len(o["pairs"]), "conflict": c["conflict"],
               "broken": c["clean and broken"], "changed": c["clean, calls a changed function"], "unrelated": c["unrelated"],
               "flagged": o["premise_flagged"], "same": sum(bool(x.get("overlaps")) for x in o["pairs"]), "cost": o["cost"]}
        T.update(row)
        same = row["same"] if "overlaps" in o["pairs"][0] else "not scored"
        L.append(f"| [{o['repo']}](https://github.com/{o['repo']}) | {row['agents']} of {len(o['runs'])} | {row['pairs']} | {row['conflict']} | "
                 f"{row['broken']} | {row['changed']} | {row['unrelated']} | {row['flagged']} | {same} | ${row['cost']:.2f} |")
    L.append(f"| Total | {T['agents']} | {T['pairs']} | {T['conflict']} | {T['broken']} | {T['changed']} | {T['unrelated']} | "
             f"{T['flagged']} | {T['same']} | ${T['cost']:.2f} |")
    (RESULTS / "parallel-total.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


def self_check():
    """Four branches on a tiny repository: one broken pair, one conflict, one weaker pair, three unrelated."""
    run = Path(tempfile.mkdtemp(prefix="premise-parallel-"))
    repo, _ = new_repo(run, {"a.py": "def f(x, y):\n    return x + y\n"})
    edits = {"A": {"a.py": "def f(x):\n    return x\n"},                        # drops y
             "B": {"d.py": "from a import f\n\n\ndef h():\n    return f(1, 2)\n"},  # calls f the old way
             "C": {"a.py": "def f(x, y, z=0):\n    return x + y + z\n"},          # same lines as A
             "D": {"e.py": "def k():\n    return 1\n"}}
    heads = {}
    for b, files in edits.items():
        wt = worktree(repo, b)
        for name, text in files.items():
            (wt / name).write_text(text)
        commit(wt, b)
        heads[b] = sh("git", "rev-parse", "HEAD", cwd=wt).decode().strip()
    R, fork = frequency.Repo(repo), sh("git", "rev-parse", "main", cwd=repo).decode().strip()
    got = {a + b: classify(R, fork, heads[a], heads[b]) for a, b in ("AB", "AC", "AD", "BC", "BD", "CD")}
    want = {"AB": "clean and broken", "AC": "conflict", "BC": "clean, calls a changed function",
            "AD": "unrelated", "BD": "unrelated", "CD": "unrelated"}
    assert {k: v["class"] for k, v in got.items()} == want, got
    [x] = got["AB"]["broken"]
    assert (x["file"], x["line"], x["call"], x["at_base"], x["other_side"]) == ("d.py", 5, "f(1, 2)", "def f(x, y):", "def f(x):"), x
    assert got["AC"]["conflicts"] == ["a.py"], got["AC"]
    s = strip("Adds X.\nFixes #12\n<!-- t -->\nSee [the PR](https://github.com/o/r/pull/3).\n- [ ] done\n\n\n"
              "```diff\n@@ -1 +1 @@\n```\nSigned-off-by: x")
    assert s == "Adds X.\n\nSee the PR.", s
    print("parallel checks passed")


def main():
    global REPO, NAME, RUN, N, STOP, CAP
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="build everything and print the prompts; launch nothing")
    ap.add_argument("--check", action="store_true", help="offline self-test")
    ap.add_argument("--report", action="store_true", help="rewrite parallel.md from parallel.json")
    ap.add_argument("--overlaps", nargs="?", const=RUN, type=Path, metavar="RUN",
                    help="add to parallel.json the functions both branches of a pair changed, from the run's store; then --report")
    ap.add_argument("--repo", help="one of the five repositories in frequency.json (the extension in the docstring)")
    ap.add_argument("--n", type=int, default=8, help="tasks, with --repo")
    ap.add_argument("--rescore", action="store_true", help="ask Premise again about every pair of a finished run; no agent runs")
    ap.add_argument("--total", action="store_true", help="write parallel-total.md from the --repo runs")
    a = ap.parse_args()
    if a.check:
        return self_check()
    if a.total:
        return total()
    if a.repo:
        pilot = RUN
        REPO, NAME, N = a.repo, "parallel-" + a.repo.split("/")[1].lower(), a.n
        RUN, STOP, CAP = HERE / "run" / NAME, 18, 20
        if a.overlaps == pilot:
            a.overlaps = RUN
    if a.overlaps:
        out = overlaps(a.overlaps, json.loads((RESULTS / f"{NAME}.json").read_text()))
        (RESULTS / f"{NAME}.json").write_text(json.dumps(out, indent=1) + "\n")
        return report(out)
    if a.rescore:
        # Premise's answers only, from the worktrees and store the run left; the agents' work and the pairs' classes stand.
        # The first answers are kept beside the new ones as premise_first / premise_flagged_first.
        out = json.loads((RESULTS / f"{NAME}.json").read_text())
        wt = lambda b: RUN / f"wt-{b}"
        for x in out["pairs"]:
            a_, b_ = x["pair"]
            x.setdefault("premise_first", x["premise"])
            x["premise"] = {f"{a_} on {b_}": flagged(wt(a_), a_, b_), f"{b_} on {a_}": flagged(wt(b_), b_, a_)}
            x["premise_flagged"] = any(v["flagged"] for v in x["premise"].values())
        out.setdefault("premise_flagged_first", out["premise_flagged"])
        out["premise_flagged"] = sum(x["premise_flagged"] for x in out["pairs"])
        out["rescored_at"] = sh("git", "rev-parse", "--short", "HEAD", cwd=ROOT).decode().strip() + " plus uncommitted changes" * bool(
            sh("git", "status", "--porcelain", "premise", cwd=ROOT).strip())
        (RESULTS / f"{NAME}.json").write_text(json.dumps(out, indent=1) + "\n")
        print(f"premise flagged {out['premise_flagged_first']} at first, {out['premise_flagged']} now")
        return report(out)
    if a.report:
        return report(json.loads((RESULTS / f"{NAME}.json").read_text()))
    p = plan()
    print(f"{p['repo']} at {p['base']} ({p['bytes'] / 1e6:.0f} MB), package {p['package']}/, "
          f"{len(p['considered'])} PRs looked at, {len(p['tasks'])} kept")
    for i, t in enumerate(p["tasks"], 1):
        print(f"\n===== t{i}: #{t['pr']} {t['url']} ({t['lines']} lines, merged {t['merged']})\n{t['prompt']}")
    repo, wts = setup(p)
    print(f"\nclone {repo}, worktrees {', '.join(wts)}; agents: {MODEL}, ${BUDGET} each, {AT_ONCE} at a time, "
          f"stop launching past ${STOP}, cap ${CAP}")
    if a.dry:
        return
    rule = sh("git", "log", "--diff-filter=A", "--format=%h", "--", "bench/parallel.py", cwd=ROOT).decode().split()[-1]
    head = sh("git", "rev-parse", "--short", "HEAD", cwd=ROOT).decode().strip()
    runs = agents(p, wts)
    fork, untouched, pairs = measure(repo, wts, runs)
    out = {**p, "rule_commit": rule, "run_commit": head, "fork": fork, "clone_main_untouched": untouched, "runs": runs, "pairs": pairs,
           "cost": sum(r.get("cost") or 0 for r in runs.values()),
           "totals": dict(Counter(x["class"] for x in pairs)), "premise_flagged": sum(x["premise_flagged"] for x in pairs)}
    (RESULTS / f"{NAME}.json").write_text(json.dumps(out, indent=1) + "\n")
    report(out)
    keep = RESULTS / NAME
    keep.mkdir(exist_ok=True)
    for b in wts:
        f = RUN / f"{b}.jsonl"
        text = live.trim(f, RUN) if f.exists() else ""
        if text and "/Users/" not in text and "/home/" not in text:
            (keep / f"{b}.txt").write_text(text)
        else:
            print(f"{b}: transcript not copied (machine path or empty)")
    print(f"cost ${out['cost']:.2f}; {out['totals']}; premise flagged {out['premise_flagged']}")


if __name__ == "__main__":
    main()
