"""Part 2: scripted premise race. Rerun with: .venv/bin/python bench/race.py

Branch A changes total()'s signature. Branch B (separate worktree, same base)
adds callers of the old signature in other files. Branch C (control) edits a
different function in the same file. Reads/edits are recorded by replaying
synthesized hook payloads through the real hook script.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import relate

import replay

BENCH = Path(__file__).resolve().parent
RUN, REPO, STORE = BENCH / "run", BENCH / "run" / "repo", BENCH / "run" / "store"


def git(*args, cwd=REPO, check=True):
    return subprocess.run(["git", "-c", "user.name=premise", "-c", "user.email=premise@example.invalid",
                           *args], cwd=cwd, check=check, capture_output=True, text=True)


def session(branch):
    """Worktree for `branch` plus read/edit/write helpers bound to its session."""
    wt = RUN / f"wt-{branch}"
    git("worktree", "add", str(wt), "-b", branch)
    n = iter(range(1, 1000))
    call = lambda fn, *a, **k: fn(wt, f"sess-{branch}", f"toolu_{branch}_{next(n):02d}", STORE, *a, **k)
    return (wt, lambda *a, **k: call(replay.read, *a, **k), lambda *a: call(replay.edit, *a),
            lambda *a: call(replay.write, *a))


shutil.rmtree(RUN, ignore_errors=True)
shutil.copytree(BENCH / "fixture", REPO, ignore=shutil.ignore_patterns("__pycache__"))
git("init", "-b", "main")
git("add", "-A")
git("commit", "-m", "base")

# --- Branch B: new callers of the OLD signature, in files A never touches ---
wt_b, read, edit, write = session("b")
read("pricing.py")                      # whole-file read, as Claude's Read usually is
read("shipping.py")
edit("shipping.py", "FLAT_RATE = 4.99\n",
     "from pricing import total\n\nFLAT_RATE = 4.99\n\n\n"
     "def shipping_with_tax(items):\n    return total(items, 0.2) + shipping_cost(items)\n")   # b_03 stale
write("refunds.py", "from pricing import total\n\n\n"
      "def refund_total(items):\n    return -total(items, 0.2)\n")                              # b_04 stale
write("cli.py", "from pricing import total\n\nprint(total([('demo', 10.0)], 0.2))\n")          # b_05 stale (module level)
edit("shipping.py", 'return f"Ship to: {name}"', 'return f"Deliver to: {name}"')              # b_06 not stale
EXPECTED_STALE = {"toolu_b_03", "toolu_b_04", "toolu_b_05"}

# --- Branch A: change the signature and fix the callers that exist on base ---
wt_a, read, edit, write = session("a")
read("pricing.py")
edit("pricing.py", "def total(items, tax_rate):", "def total(items, *, tax_rate, discount=0.0):")
edit("pricing.py", "return round(subtotal * (1 + tax_rate), 2)",
     "return round(subtotal * (1 - discount) * (1 + tax_rate), 2)")
for f in ("cart.py", "invoice.py", "report.py"):
    read(f)
    edit(f, "total(items, 0.2)", "total(items, tax_rate=0.2)")

# --- Branch C (control): different function, same file as the changed one ---
wt_c, read, edit, write = session("c")
read("pricing.py")
edit("pricing.py", 'return f"{amount:.2f} {CURRENCY}"', 'return f"{amount:,.2f} {CURRENCY}"')

for b, wt in (("a", wt_a), ("b", wt_b), ("c", wt_c)):
    git("add", "-A", cwd=wt)
    git("commit", "-m", f"branch {b}", cwd=wt)
merges = {b: git("merge", "--no-edit", b, check=False).returncode for b in ("a", "b", "c")}
broken = subprocess.run([sys.executable, "-c", "import refunds; refunds.refund_total([('x', 1.0)])"],
                        cwd=REPO, capture_output=True, text=True)

NAIVE = """
MATCH (:Session {branch: $landed})-[:MADE]->(:ToolCall)-[:REPLACED]->(old:SymbolVersion)
MATCH (s:Session {branch: $branch})-[:MADE]->(r:ToolCall)-[:READ]->(old)
MATCH (s)-[:MADE]->(e:ToolCall)-[:WROTE]->() WHERE e.ts > r.ts
RETURN DISTINCT e.id AS edit ORDER BY edit
"""
conn = relate.connect(str(STORE), read_only=True)
q = (BENCH / "stale.cypher").read_text()
rows = {b: [dict(r) for r in conn.execute(q, {"landed": "a", "branch": b})] for b in ("b", "c")}
naive = {b: [r["edit"] for r in conn.execute(NAIVE, {"landed": "a", "branch": b})] for b in ("b", "c")}
kinds = [dict(r) for r in conn.execute(
    "MATCH (v:SymbolVersion) RETURN v.kind AS kind, count(v) AS n ORDER BY kind")]
conn.close()

flagged = {r["edit"] for r in rows["b"]}
result = {
    "recording": "synthesized hook payloads replayed through hooks/premise_hook.py (no live agent)",
    "git_merge_exit_codes": merges,
    "merged_code_runs": broken.returncode == 0,
    "merged_code_error": broken.stderr.strip().splitlines()[-1] if broken.stderr.strip() else None,
    "expected_stale": sorted(EXPECTED_STALE),
    "flagged_on_b": rows["b"],
    "missed": sorted(EXPECTED_STALE - flagged),
    "false_positives_on_b": sorted(flagged - EXPECTED_STALE),
    "flagged_on_control": rows["c"],
    "naive_read_before_edit_query": naive,
    "symbol_version_kinds": kinds,
}
ok = (not any(merges.values()) and flagged == EXPECTED_STALE and not rows["c"]
      and all(r["granularity"] == "symbol" for r in rows["b"]))
result["pass"] = ok
(BENCH / "results").mkdir(exist_ok=True)
(BENCH / "results" / "race.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
sys.exit(0 if ok else 1)
