"""Pairs of open pull requests that merge without a conflict and leave a call that does not work.

    uv run python bench/pairs.py owner/repo [--days 30] [--limit 1000] [--out DIR] [--no-premise]

The same scan as `premise pairs owner/repo` (premise/pairs.py, where the method and its limits are described),
with the result written to files for bench/results/pairs.md: OUT/rows.jsonl (one row per candidate pair, with
the commits and trees it was read from), OUT/pairs.md (a table) and OUT/reports/<A>-<B>.txt (premise check's
report for each pair that merges cleanly in both orders).

Needs git 2.38 or newer, the GitHub CLI `gh` signed in (`gh auth login`) and network access to github.com. Run
it from the root of a Premise clone. It writes only under OUT, which defaults to bench/run/pairs/<owner>__<repo>/
(git-ignored), and temporary worktrees and stores under the system temp directory, removed as each check ends.
`gh` is used only to read the list of pull requests. A row it marks "does not fit" still needs reading by hand:
resolution is by name and import, not by type.
"""
import argparse
import io
import json
import sys
import time
from pathlib import Path

from rich.console import Console

from premise import pairs, report

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", help="GitHub repository, owner/name")
    ap.add_argument("--days", type=int, default=30, help="pull requests updated in the last DAYS days (default 30)")
    ap.add_argument("--limit", type=int, default=1000, help="at most LIMIT pull requests (default 1000)")
    ap.add_argument("--out", type=Path, help="output directory (default bench/run/pairs/<owner>__<repo>)")
    ap.add_argument("--no-premise", action="store_true", help="do not run premise check on clean pairs")
    a = ap.parse_args()
    out = (a.out or ROOT / "bench" / "run" / "pairs" / a.repo.replace("/", "__")).resolve()
    started = time.strftime("%Y-%m-%d %H:%M:%S %z")
    try:
        R, tip, items, about = pairs.github(a.repo, out, a.days, a.limit)
        res = pairs.scan(R, tip, items, run_premise=not a.no_premise,
                         log=lambda r: print(r["A"], r["B"], "clean both" if r["clean_both"] else "conflict", r["independent"],
                                             r.get("premise_exit"), r["verdict"], flush=True))
    except (RuntimeError, OSError) as e:
        sys.exit(f"pairs.py: {e}")
    results = res["rows"]
    for row in results:
        result = row.pop("premise_result", None)
        if "premise_exit" in row:
            text = io.StringIO()
            if result and not result.get("error"):
                Console(file=text, width=200, color_system=None).print(report.render(result))
            text.write(row.pop("premise_stderr", ""))
            (out / "reports").mkdir(exist_ok=True)
            (out / "reports" / f"{row['A']}-{row['B']}.txt").write_text(text.getvalue())
    with open(out / "rows.jsonl", "w") as w:
        for row in results:
            w.write(json.dumps({"repo": a.repo, **row}) + "\n")
    lines = [f"# Pairs of open pull requests: {a.repo}", "",
             f"Run {started}; default branch `{about['base']}` at `{tip}`. Open, non-draft pull requests into it updated since "
             f"{about['since']} (GitHub counted {about['total']}; first {len(items)} listed, most recently updated first); "
             f"{res['considered']} touch Python files and change a function or add a call; {len(results)} candidate pairs; "
             f"{sum(r['clean_both'] for r in results)} merge without a conflict in both orders.", "",
             f"Python files this interpreter ({sys.version.split()[0]}) could not parse, skipped: {len(res['unparsed'])}"
             + (f" (for example `{res['unparsed'][0]}`; run under a newer Python to read them)" if res["unparsed"] else ""), "",
             "| A | B | both orders merge | independent check | premise check exit | function A changes | call B adds |",
             "|---|---|---|---|---|---|---|"]
    for r in sorted(results, key=lambda r: (not r["clean_both"], r["independent"] != "does not fit")):
        c = next((c for c in r["calls"] if c["independent"] == r["independent"]), r["calls"][0])
        lines.append(f"| [#{r['A']}]({r['A_url']}) | [#{r['B']}]({r['B_url']}) | {'yes' if r['clean_both'] else 'no'} | "
                     f"{r['independent']} | {r.get('premise_exit', '')} | `{c['def']}`: {'; '.join(c['change'])} | `{c['call']}` |")
    lines += ["", "A row is a candidate, not a finding: read the definition and the call in the merged tree (`git show <tree>:<file>`) "
              "before reporting it. Heads move; each row is true for the commits it names."]
    (out / "pairs.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {out / 'pairs.md'} and {out / 'rows.jsonl'}; {len(res['unparsed'])} files did not parse under Python {sys.version.split()[0]}")


if __name__ == "__main__":
    main()
