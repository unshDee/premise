"""Does the graph (premise/binds.cypher, PREMISE_BIND=cypher) give the same verdict as Python does?

    uv run python bench/binds_agree.py unit                     tests/test_contract.py's cases and 1,500 random ones
    uv run python bench/binds_agree.py inside --out DIR         bench/results/inside.json, every case
    uv run python bench/binds_agree.py replay --out DIR         the twelve replay cases (bench/cases.txt)
    uv run python bench/binds_agree.py seeded --out DIR [--repos owner/repo ...] [--seed N]
    uv run python bench/binds_agree.py report DIR [DIR ...]     -> bench/results/binds-agree.md

Two ways to grade one finding, compared:

- seeded: the real pipeline (`premise check --from-git`: fromgit.record, then check.check) with
  PREMISE_BIND=cypher, so the recorder writes TAKES, MAKES, PASSES. Every call to check.grade() that
  hands the graph its version keys is graded twice, in the same process and store: once by the graph
  (binds.cypher decides whether a call still binds) and once by Python alone (keys left out). The case
  rows (verdict, changes, exit code) are also compared with bench/results/seeded.json, which was made
  with the flag off. Cases run one at a time, in this process; nothing is written to
  bench/run/seeded/rows or bench/results/seeded*. Each clone gets its own worktree (wt-binds).
- inside, replay: contract.verdict() is graded twice: as the code calls it, and with the binding
  answered by binds.cypher over the same sources written to a scratch store (check.bound()). Inside
  cases carry only the two headers and the call; replay cases run bench/replay.replay() on the local
  clones, with the commits its rows recorded (no network).

Not compared, because the graph does not decide them: removals (no current version), the `changed`
classes, a function Premise cannot read (`unknown`), and the grading again in git's merged code
(check.confirm(), Python only).
"""
import argparse
import hashlib
import inspect
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

BENCH = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCH.parent))
sys.path.insert(0, str(BENCH))
import relate  # noqa: E402

from premise import check, contract, recorder  # noqa: E402

LOG = []  # one entry per finding graded both ways


def sha(t):
    return hashlib.sha256((t or "").encode()).hexdigest()[:16]


class Scratch:
    """A scratch store: contract.verdict()'s inputs written as versions, graded by binds.cypher."""
    def __init__(self, path):
        recorder.init_store(path)
        self.conn = relate.connect(str(path))

    def rows(self, old, new, callers, leaf, plain):
        names = (leaf,) if isinstance(leaf, str) else tuple(leaf)
        sym = "f.py#" + ("" if plain else "K.") + names[0]

        def entry(skey, text):
            h = sha(text)
            return {"skey": skey, "vkey": f"{skey}@{h}", "path": skey.split("#")[0], "name": skey.split("#")[1],
                    "leaf": skey.rsplit(".", 1)[-1], "hash": h, "sig": h, "start": 1, "end": 1, "kind": "symbol",
                    "calls": [], "text": text}
        o, n = entry(sym, old), entry(sym, new)
        cs = [entry(f"c.py#caller{i}", t) for i, t in enumerate(callers)]
        self.conn.execute(recorder.UPSERT, {"syms": [o, n, *cs]})
        check.bound(self.conn, ([c["vkey"] for c in cs], o["vkey"], n["vkey"]), old, new, callers, names, plain)
        return [dict(r) for r in self.conn.execute(check.BINDS, {"callers": [c["vkey"] for c in cs], "old": o["vkey"],
                                                                 "new": n["vkey"], "names": list(names)})]


def reached(old, new, plain=False):
    """Whether contract.verdict() gets as far as asking whether the calls bind."""
    a, b = contract.of(old or ""), contract.of(new or "")
    return bool(a and b and a["shape"] != b["shape"])


def both_verdict(scratch, source, case):
    """Wrap contract.verdict so each call is graded both ways; returns the original to restore."""
    orig = contract.verdict

    def dual(old_text, new_text, callers, leaf, helpers=(), written=None, plain=False, bind=None):
        py = orig(old_text, new_text, callers, leaf, helpers, written, plain, bind)
        if bind is not None or written is not None or new_text is None or not reached(old_text, new_text):
            return py  # graded by Python only: see the module docstring
        rows = scratch.rows(old_text or "", new_text, callers, leaf, plain)
        g = orig(old_text, new_text, callers, leaf, helpers, written, plain,
                 any(r["verdict"] == "broken" for r in rows))
        LOG.append({"source": source, "case": case(), "python": [py[0], [c["text"] for c in py[1]]],
                    "graph": [g[0], [c["text"] for c in g[1]]], "calls": Counter(r["verdict"] for r in rows),
                    "rows": [{k: r[k] for k in ("text", "verdict", "gone", "missing", "too_many", "shifted")} for r in rows]})
        return py
    contract.verdict = dual
    return orig


def both_grade(source, case):
    """Wrap check.grade: a call that hands the graph its keys is graded by the graph and by Python alone."""
    orig, sig = check.grade, inspect.signature(check.grade)

    def dual(*a, **k):
        args = sig.bind(*a, **k).arguments
        g = orig(*a, **k)
        keys = args.get("keys")
        if keys and args["new"] is not None and args["severity"] not in ("removed", "file"):
            conn, callers, old, new = keys
            py = orig(**{**args, "keys": None})
            rows = [dict(r) for r in conn.execute(check.BINDS, {
                "callers": list(callers), "old": old, "new": new,
                "names": [args["symbol"].rsplit("#", 1)[-1].rsplit(".", 1)[-1], *args.get("also", ())]})]
            LOG.append({"source": source, "case": case(), "symbol": args["symbol"], "python": list(py), "graph": list(g),
                        "calls": Counter(r["verdict"] for r in rows), "reached": reached(args["old"], args["new"]),
                        "rows": [{k: r[k] for k in ("text", "verdict", "gone", "missing", "too_many", "shifted")} for r in rows]})
        return g
    check.grade = dual


def random_case(rng):
    """(old, new, callers, plain): two random headers of a function `f` (self or cls first, positional-only,
    defaults, *args, keyword-only, **kwargs) and one to three callers with random calls to it."""
    names = list("abcdefg")

    def header():
        first = rng.choice([[], [], ["self"], ["cls"]])
        params = rng.sample(names, rng.randint(0, 5))
        k = rng.randint(0, len(params))
        pos, kw = first + params[:k], params[k:]
        slash = rng.randint(1, len(pos)) if pos and rng.random() < .2 else 0
        defaults = rng.randint(0, len(params[:k]))
        parts = []
        for i, p in enumerate(pos):
            parts += [p + ("=1" if i >= len(pos) - defaults else "")] + ["/"] * (i + 1 == slash)
        parts += ["*args"] if rng.random() < .25 else ["*"] if kw else []
        parts += [p + rng.choice(["", "=2"]) for p in kw] + ["**kw"] * (rng.random() < .25)
        return "def f(" + ", ".join(parts) + "):\n    return 1\n"

    def call():
        args = [str(i) for i in range(rng.randint(0, 4))] + ["*xs"] * (rng.random() < .08)
        args += [f"{k}=0" for k in rng.sample(names + ["self"], rng.randint(0, 3))] + ["**kws"] * (rng.random() < .08)
        return ("f(" if rng.random() < .5 else "o.f(") + ", ".join(args) + ")"
    return header(), header(), [f"def g(o):\n    return {call()}\n" for _ in range(rng.randint(1, 3))], rng.random() < .3


def unit(n=1500):
    """tests/test_contract.py's cases, then `n` random ones (random_case, fixed seed), each verdict graded both ways."""
    import random

    import pytest
    with tempfile.TemporaryDirectory() as d:
        s = Scratch(Path(d) / "store")
        both_verdict(s, "unit", lambda: "")
        # in this process, so the cases call the wrapped contract.verdict
        assert pytest.main(["-q", "-p", "no:cacheprovider", str(BENCH.parent / "tests" / "test_contract.py")]) == 0
        rng = random.Random(20261211)
        for i in range(n):
            old, new, callers, plain = random_case(rng)
            contract.verdict(old, new, callers, "f", plain=plain)
        bad = [x for x in LOG if x["python"] != x["graph"]]
        calls = Counter(k for x in LOG for k in x["calls"].elements())
        print(f"unit: {len(LOG)} graded both ways, {sum(calls.values())} calls ({dict(calls)}), "
              f"{dict(Counter(x['python'][0] for x in LOG))}, {len(bad)} disagree")
        for x in bad:
            print(json.dumps(x, default=dict)[:800])
        return not bad


def source_of(header):
    """Source for a one-line header as inside.json keeps it: `def f(...):`, or `class K(...): def __init__(...):`."""
    if header.startswith("class ") and ": def __init__" in header:
        cls, init = header.split(": def __init__", 1)
        return f"{cls}:\n    def __init__{init}\n        pass\n"
    return header + "\n    pass\n"


def inside(out):
    data = json.loads((BENCH / "results" / "inside.json").read_text())["window"]
    with tempfile.TemporaryDirectory() as d:
        s = Scratch(Path(d) / "store")
        n = Counter()
        for repo, w in data.items():
            for group in ("cases", "conflicted"):
                for c in w.get(group, []):
                    n[group] += 1
                    name = c["callee"].split("#")[1]
                    leaf, plain = name.rsplit(".", 1)[-1], "." not in name
                    if c["other_side"] is None:
                        n["removed (not graded by the query)"] += 1
                        continue
                    caller = f"def caller():\n    return {c['call']}\n"
                    tag = f"{repo}#{c['pr']} {c['file']}:{c['line']} {c['call'][:80]} ({group})"
                    orig = both_verdict(s, "inside", lambda: tag)
                    try:
                        old, new = source_of(c["at_fork"]), source_of(c["other_side"])
                        before = len(LOG)
                        check.grade("signature", c["callee"], old, new, [caller])
                        if len(LOG) == before:
                            n["not reached (Python cannot read one side, or no change)"] += 1
                    finally:
                        contract.verdict = orig
        write(out, "inside", n)


def replay(out):
    import replay as R
    for line in (BENCH / "cases.txt").read_text().splitlines():
        repo, *rest = line.split()
        prs = [int(rest[i + 1]) for i in range(len(rest)) if rest[i] == "--pr"]
        root = R.OUT / "repos" / repo.replace("/", "__")
        for k, v in (("maintenance.auto", "false"), ("gc.auto", "0")):
            subprocess.run(["git", "config", k, v], cwd=root)
        rows = {r["pr"]: r for r in map(json.loads, (R.OUT / "cases" / f"{repo.replace('/', '__')}.jsonl").read_text().splitlines())}
        if not prs:
            prs = list(rows)
        for pr in prs:
            r = rows[pr]
            if "head" not in r:
                continue
            R.base_of = lambda *a, b=r["base"]: b
            with tempfile.TemporaryDirectory() as d:
                s = Scratch(Path(d) / "store")
                orig = both_verdict(s, "replay", lambda: f"{repo}#{pr}")
                try:
                    got = R.replay(repo, root, {"number": pr, "mergeCommit": {"oid": r["head"]}, "headRefOid": r["head"]})
                finally:
                    contract.verdict = orig
            key = lambda row: [(f["callee"], f["caller_file"], f["verdict"], f["changes"])
                               for f in row.get("findings", []) + row.get("reverse", [])]
            same = key(got) == key(r)
            LOG.append({"source": "replay-row", "case": f"{repo}#{pr}", "same_as_recorded": same,
                        "verdicts": [f["verdict"] for f in got["findings"]],
                        "reverse": [f["verdict"] for f in got.get("reverse", [])]})
            print(repo, pr, "findings as recorded" if same else "FINDINGS DIFFER", flush=True)
    write(out, "replay", Counter())


def seeded(out, repos, seed):
    os.environ["SEEDED_SEED"] = str(seed)
    import seeded as S
    os.environ["PREMISE_BIND"] = "cypher"
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    published = {}
    if seed == 20261204:
        for r in json.loads((BENCH / "results" / "seeded.json").read_text())["cases"]:
            published[r["repo"], r["site"], r["kind"]] = r
    cur = {}
    both_grade("seeded", lambda: cur.get("id"))
    work = out / "work"
    for f in sorted(S.LISTS.glob("*.json")):
        repo = f.stem.replace("__", "/", 1)
        if repos and repo not in repos or (out / f"seeded-{f.stem}.jsonl").exists():
            continue
        sha_ = json.loads(f.read_text())[0]["mergeCommit"]["oid"]
        dest = S.RUN / f.stem
        root = S.prepare(repo, sha_, dest)
        for k, v in (("maintenance.auto", "false"), ("gc.auto", "0")):
            S.git(root, "config", k, v)
        t0 = time.time()
        files = [x for x in S.out(root, "ls-files", "-z", "--", "*.py").split("\0") if x]
        found, _, info = S.scan(root, files, 1)
        import random
        cases = S.sites(root, repo, sha_, S.SITES, random.Random(f"{S.SEED}:{repo}"), info, found)[0]
        del info
        (work / f.stem).mkdir(parents=True, exist_ok=True)
        S.git(root, "read-tree", "pinned", env={**S.ENV, "GIT_INDEX_FILE": str(work / f.stem / "index.base")})
        wt = dest / "wt-binds"
        if not wt.exists():
            S.git(root, "worktree", "add", "-q", "--detach", str(wt), "pinned")
        S.W.update(k="binds", wt=wt, root=root, index=work / f.stem / "index", base_index=work / f.stem / "index.base",
                   store=work / f.stem / "store")
        print(f"{repo}: {len(cases)} cases, sample {time.time() - t0:.0f}s", flush=True)
        rows = []
        for i, c in enumerate(cases):
            cur["id"] = f"{repo}:{c['site']}:{c['kind']}"
            start = len(LOG)
            row = S.run_case(c)
            row["graded"] = LOG[start:]
            p = published.get((repo, c["site"], c["kind"]))
            if p:
                keep = lambda x: {k: x.get(k) for k in ("verdict", "changes", "reported", "exit")} if x else None
                row["published_same"] = (keep(p.get("forward")) == keep(row.get("forward"))
                                         and keep(p.get("reverse_run")) == keep(row.get("reverse_run")))
            rows.append(row)
            if (i + 1) % 50 == 0:
                print(f"{repo}: {i + 1}/{len(cases)} {time.time() - t0:.0f}s", flush=True)
        S.git(root, "worktree", "remove", "--force", str(wt), check=False)
        (out / f"seeded-{f.stem}.jsonl").write_text("".join(json.dumps(r, default=dict) + "\n" for r in rows))
        print(f"{repo}: done {time.time() - t0:.0f}s", flush=True)
    shutil.rmtree(work, ignore_errors=True)


def write(out, name, counts):
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.jsonl").write_text("".join(json.dumps(x, default=dict) + "\n" for x in LOG))
    bad = [x for x in LOG if "python" in x and x["python"] != x["graph"]]
    print(name, dict(counts), f"{sum('python' in x for x in LOG)} graded both ways, "
          f"{sum(sum(x['calls'].values()) for x in LOG if 'calls' in x)} calls, {len(bad)} disagree")
    for x in bad:
        print(json.dumps(x, default=dict)[:1000])


def report(dirs):
    """Counts per source from the rows the other modes wrote, and every disagreement."""
    graded = {}
    for d in dirs:
        for f in sorted(d.glob("*.jsonl")):
            for x in map(json.loads, f.read_text().splitlines()):
                for g in x.get("graded", [x] if "python" in x else []):
                    graded.setdefault(f.stem.split("-")[0], []).append(g)
                if "published_same" in x:
                    graded.setdefault("seeded cases", []).append(x)
    for src, xs in graded.items():
        if src == "seeded cases":
            print(f"seeded cases compared with bench/results/seeded.json: {len(xs)}, "
                  f"same {sum(x['published_same'] for x in xs)}, status {dict(Counter(x['status'] for x in xs))}")
            for x in xs:
                if not x["published_same"]:
                    print("  differs:", x["repo"], x["site"], x["kind"], x.get("forward"), x.get("reverse_run"))
            continue
        calls = Counter()
        for x in xs:
            calls.update(x["calls"])
        bad = [x for x in xs if x["python"] != x["graph"]]
        print(f"{src}: {len(xs)} findings graded both ways, {sum(calls.values())} calls {dict(calls)}, "
              f"verdicts {dict(Counter(x['python'][0] for x in xs))}, {len(xs) - len(bad)} agree, {len(bad)} disagree")
        for x in bad:
            print("  DISAGREE", json.dumps(x, default=dict)[:1500])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["unit", "inside", "replay", "seeded", "report"])
    ap.add_argument("dirs", nargs="*", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--repos", nargs="*")
    ap.add_argument("--seed", type=int, default=20261204)
    a = ap.parse_args()
    if a.what == "unit":
        sys.exit(0 if unit() else 1)
    if a.what == "report":
        return report(a.dirs)
    if a.what == "inside":
        inside(a.out)
    elif a.what == "replay":
        replay(a.out)
    elif a.what == "seeded":
        a.out.mkdir(parents=True, exist_ok=True)
        seeded(a.out, a.repos, a.seed)


if __name__ == "__main__":
    main()
