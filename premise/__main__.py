"""premise: report on this branch (`check`, the default); `demo` for a seeded race;
`explore` to browse the graph; `hook` for Claude Code."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(prog="premise", description=__doc__)
    ap.add_argument("command", nargs="?", default="check", choices=["check", "watch", "explore", "demo", "hook"])
    ap.add_argument("--base", default="main", help="ref the branch will merge into (default: main)")
    ap.add_argument("--branch", help="branch to check (default: the one checked out here)")
    ap.add_argument("--json", action="store_true", help="check: print the result as JSON")
    ap.add_argument("--strict", action="store_true", help="check: body-only changes also fail")
    ap.add_argument("--explore", action="store_true", help="demo: open the graph explorer afterwards")
    ap.add_argument("--watch", action="store_true", help="demo: open the live page and replay the race there")
    ap.add_argument("--port", type=int, default=7373, help="watch: port on 127.0.0.1 (default 7373)")
    ap.add_argument("--no-open", action="store_true", help="watch: do not open a browser")
    args = ap.parse_args()

    if args.command == "hook":  # same as `python -m premise.recorder`
        from . import recorder
        return recorder.main()

    from rich.console import Console
    from rich.panel import Panel
    from rich.rule import Rule

    from . import check, report
    cwd, con = Path.cwd(), Console()
    if args.command == "demo":
        from . import demo
        paths = demo.build(Path(tempfile.mkdtemp(prefix="premise-demo-")) / "run")
        os.environ["PREMISE_STORE"] = str(paths["store"])
        cwd = paths["b"]
        con.print(Rule("1. Two agents, two branches. Agent a's change has landed on main", style="dim"), "")
        con.print(report.render(check.check(cwd)), "")
        con.print(Rule("2. What Premise tells agent b when its turn ends", style="dim"), "")
        con.print(Panel(demo.resolve(paths), border_style="yellow", padding=(0, 2)), "")
        con.print(Rule("3. Agent b merged main and fixed its callers", style="dim"), "")
        con.print(report.render(check.check(cwd)), "")
        con.print(f"[dim]demo repo: {paths['repo']} (sessions are replayed hook payloads, not live agents)[/dim]")
        con.print("[dim]modelled on vllm-project/vllm #65542 and #63711, which merged cleanly and broke main (fixed in #65810)[/dim]")
        if args.watch:
            args.command = "watch"
        elif not args.explore:
            return 0

    if args.command == "watch":
        from . import watch
        watch.serve(cwd, args.base, args.port, not args.no_open, autoplay=args.watch)
        return 0

    if args.command == "check":
        result = check.check(cwd, args.branch, args.base)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            con.print(report.render(result))
        if result["error"]:
            return 2
        return 1 if result["breaking"] or (args.strict and result["findings"]) else 0

    from .tui import PremiseApp
    PremiseApp(cwd, args.branch, args.base).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
