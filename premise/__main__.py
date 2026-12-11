"""premise: report on this branch (`check`, the default); `blame <path>[:<line>]`
for the recorded edit that wrote some code; `demo` for a worked example; `hook` for Claude Code;
`mcp` serves the graph read-only to an MCP host over stdio (needs the Relate CLI);
`team <url>` pushes this machine's graph into a shared one and checks this branch against every machine's edits;
`pairs [owner/repo]` lists the pairs of unmerged branches (or of a GitHub repository's open pull requests) that
merge without a conflict and leave a call that does not work (`premise pairs --help`)."""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def mcp(extra):
    """Replace this process with `relate serve` on the repository's store, read-only, MCP over stdio.
    Arguments after `premise mcp` go to `relate serve`."""
    from . import recorder
    store = recorder.store_path(recorder.git_context(Path.cwd().resolve())[1])
    cli = shutil.which("relate") or shutil.which("relate", path=Path.home() / ".local" / "bin")
    if not cli:
        sys.exit("premise mcp needs the Relate CLI, which the relate-db package does not include. "
                 "Install it to ~/.local/bin: curl -sSfL https://relatedb.ai/install.sh | bash")
    if not store.exists():
        sys.exit(f"premise mcp: no store at {store} yet. The first hook call creates it; PREMISE_STORE overrides the path")
    # A directory store may have a recorder writing to it: follow its commits. A .rl file cannot be followed.
    mode = "--read-only=live" if store.is_dir() else "--read-only"
    os.execv(cli, [cli, "serve", "-d", str(store), mode, "--mcp", "stdio", *extra])


def main():
    if sys.argv[1:2] == ["mcp"]:  # before argparse: everything after `mcp` is for `relate serve`
        return mcp(sys.argv[2:])
    if sys.argv[1:2] == ["pairs"]:  # its own options (--branch repeats; check's takes one)
        from . import pairs
        return pairs.main(sys.argv[2:])
    ap = argparse.ArgumentParser(prog="premise", description=__doc__)
    ap.add_argument("command", nargs="?", default="check", choices=["check", "blame", "watch", "demo", "hook", "mcp", "team"])
    ap.add_argument("target", nargs="?", help="blame: <path>[:<line>]; team: URL of the shared graph (or PREMISE_TEAM)")
    ap.add_argument("--base", default="main", help="ref the branch will merge into (default: main)")
    ap.add_argument("--branch", help="branch to check (default: the one checked out here)")
    ap.add_argument("--json", action="store_true", help="check, blame: print the result as JSON")
    ap.add_argument("--history", action="store_true", help="blame: also list every recorded edit to the symbol")
    ap.add_argument("--from-git", action="store_true", help="check: first rebuild the record from the branch's diff (for CI, where no session was recorded)")
    ap.add_argument("--tests", metavar="COMMAND", default=os.environ.get("PREMISE_TESTS"),
                    help='check: a pytest command, e.g. "pytest"; the tests that reach both sides\' changes are run in '
                         "git's merged code (or PREMISE_TESTS)")
    ap.add_argument("--strict", action="store_true",
                    help="check: also fail when code rests on a function the other branch changed, even if the calls still fit")
    ap.add_argument("--watch", action="store_true", help="demo: open the live page and replay the example there")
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
        con.print(Rule("1. Agent b calls convert_weights(). Agent a changes it, and is told:", style="dim"), "")
        con.print(Panel(paths["warned"], border_style="yellow", padding=(0, 2)), "")
        con.print(Rule("2. Agent a's branch is merged into main. premise check on branch b:", style="dim"), "")
        con.print(report.render(check.check(cwd)), "")
        con.print(Rule("3. What Premise tells agent b when its turn ends", style="dim"), "")
        con.print(Panel(demo.resolve(paths), border_style="yellow", padding=(0, 2)), "")
        con.print(Rule("4. Agent b merges main and fixes its 3 callers. premise check again:", style="dim"), "")
        con.print(report.render(check.check(cwd)), "")
        con.print(Rule("5. If b's branch is merged into main first, Premise tells agent a:", style="dim"), "")
        other = demo.build(Path(tempfile.mkdtemp(prefix="premise-demo-")) / "run", first="b")
        os.environ["PREMISE_STORE"] = str(other["store"])
        con.print(Panel(demo.tell(other, "a"), border_style="yellow", padding=(0, 2)), "")
        os.environ["PREMISE_STORE"] = str(paths["store"])
        con.print("[dim]demo repos (sessions are replayed hook payloads, not live agents):[/dim]")
        for repo in (paths["repo"], other["repo"]):  # one per line and never broken, so a path can be copied
            con.print(f"[dim]  {repo}[/dim]", soft_wrap=True)
        con.print("[dim]modelled on vllm-project/vllm #65542 and #63711, which merged cleanly and broke main (fixed in #65810)[/dim]")
        if args.watch:
            args.command = "watch"
        else:
            return 0

    if args.command == "watch":
        from . import watch
        watch.serve(cwd, args.base, args.port, not args.no_open, autoplay=args.watch)
        return 0

    if args.command == "team":  # exit 0: nothing, or only body changes; 1: parameters changed or a function was removed; 2: error
        from . import recorder, team
        url = args.target or os.environ.get("PREMISE_TEAM")
        if not url:
            ap.error("team needs the URL of the shared graph, e.g. http://127.0.0.1:7474")
        _, root, here = recorder.git_context(cwd.resolve())
        branch = args.branch or here
        try:
            result = team.team(recorder.store_path(root), url, branch)
        except (RuntimeError, OSError) as e:
            print(f"premise team: {e}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2) if args.json else team.render(result, branch))
        return 1 if team.serious(result) else 0

    if args.command == "blame":  # exit 0: a recorded edit wrote it (any symbol, for a whole file); 1: none did; 2: error
        if not args.target:
            ap.error("blame needs <path>[:<line>]")
        path, _, line = args.target.rpartition(":")
        path, line = (path, int(line)) if path and line.isdigit() else (args.target, None)
        result = check.blame(path, line, args.base, args.history)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            con.print(report.render_blame(result))
        return 2 if result["error"] else 0 if any(e["edit"] for e in result["entries"]) else 1

    if args.command == "check":
        if args.from_git:
            from . import fromgit
            try:
                fromgit.record(cwd, args.base)
            except RuntimeError as e:
                print(f"premise check --from-git: {e}", file=sys.stderr)
                return 2
        result = check.check(cwd, args.branch, args.base, tests=args.tests)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            con.print(report.render(result))
        if result["error"]:
            return 2
        broken = result["breaking"] or any(f["verdict"] == "broken" for f in result["breaks"]) \
            or any(f["only_merged"] for f in (result["tests"] or {}).get("failed", ()))
        return 1 if broken or (args.strict and (result["findings"] or result["breaks"])) else 0


if __name__ == "__main__":
    sys.exit(main())
