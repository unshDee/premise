"""premise: TUI by default; `check` for CI; `demo` for a seeded race; `hook` for Claude Code."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(prog="premise", description=__doc__)
    ap.add_argument("command", nargs="?", default="tui", choices=["tui", "check", "demo", "hook"])
    ap.add_argument("--base", default="main", help="ref the branch will merge into (default: main)")
    ap.add_argument("--branch", help="branch to check (default: the one checked out here)")
    ap.add_argument("--json", action="store_true", help="check: print findings as JSON")
    ap.add_argument("--strict", action="store_true", help="check: body-only changes also fail")
    args = ap.parse_args()

    if args.command == "hook":  # same as `python -m premise.recorder`
        from . import recorder
        return recorder.main()

    cwd = Path.cwd()
    if args.command == "demo":
        from . import demo
        paths = demo.build(Path(tempfile.mkdtemp(prefix="premise-demo-")) / "run")
        os.environ["PREMISE_STORE"] = str(paths["store"])
        cwd = paths["b"]
        print(f"demo repo: {paths['repo']}\nchecking branch b in {cwd}")

    if args.command == "check":
        from . import check
        result = check.check(cwd, args.branch, args.base)
        if args.json:
            print(json.dumps(result, indent=2))
        elif result["error"]:
            print(f"premise: {result['error']}", file=sys.stderr)
        else:
            for f in result["findings"]:
                who = ", ".join(f"{c['edit']} on {c['branch']}" for c in f["changed_by"]) or "an unrecorded change"
                print(f"{f['severity'].upper():9} {f['file']}  ({f['tool']} {f['edit']})\n"
                      f"          rests on {f['symbol']}, changed on {result['base']} by {who}")
            n = len(result["findings"])
            print(f"{n} stale edit{'s' * (n != 1)} on {result['branch']} against {result['base']}"
                  f" ({result['breaking']} breaking)")
        if result["error"]:
            return 2
        return 1 if result["breaking"] or (args.strict and result["findings"]) else 0

    from .tui import PremiseApp
    PremiseApp(cwd, args.branch, args.base).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
