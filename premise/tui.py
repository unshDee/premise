"""Premise TUI: one transcript and one prompt, in the style of Claude Code.

Type a slash command, or any read-only Cypher query, at the prompt.
"""
import difflib
import time

from rich.console import Group
from rich.padding import Padding
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text
from textual.app import App
from textual.containers import Horizontal, VerticalScroll
from textual.suggester import SuggestFromList
from textual.widgets import Input, Static

from . import check, recorder

SEVERITY = {"signature": "bold red", "removed": "bold red", "file": "bold red", "body": "yellow"}
COMMANDS = {
    "/check": ("[branch] [base]", "edits on a branch that rest on code its base has changed"),
    "/timeline": ("[n]", "the last n recorded tool calls (default 15)"),
    "/symbols": ("", "symbols that recorded edits rest on"),
    "/impact": ("<symbol>", "every edit downstream of a symbol, up to four hops"),
    "/branches": ("", "branches with recorded tool calls"),
    "/cypher": ("<query>", "read-only Cypher against the graph; a bare query works too"),
    "/clear": ("", "clear the transcript"),
    "/help": ("", "this list"),
    "/quit": ("", "leave"),
}
EXAMPLE = "MATCH (t:ToolCall)-[r:RESTS_ON]->(v) RETURN t.branch, t.path, v.name, r.via LIMIT 20"


def clock(ns):
    return time.strftime("%H:%M:%S", time.localtime(ns / 1e9))


def grid(rows, columns=None):
    """Rows of dicts as a borderless table."""
    table = Table(box=None, padding=(0, 2, 0, 0), header_style="dim")
    for c in columns or rows[0]:
        table.add_column(c)
    for r in rows:
        table.add_row(*(v if isinstance(v, Text) else Text(str(v)[:90]) for v in r.values()))
    return table


class PremiseApp(App):
    CSS = """
    Screen { background: $background; }
    #log { height: 1fr; padding: 0 1; scrollbar-size-vertical: 1; }
    #log Static { margin-bottom: 1; }
    #prompt { height: 3; border: round $surface-lighten-3; margin: 0 1; }
    #prompt:focus-within { border: round $primary; }
    #caret { width: 2; color: $text-muted; }
    #input, #input:focus { border: none; height: 1; padding: 0; background: $background; }
    #status { height: 1; padding: 0 3; color: $text-muted; }
    """
    BINDINGS = [("ctrl+c", "quit"), ("ctrl+d", "quit"), ("ctrl+l", "clear"),
                ("up", "history(-1)"), ("down", "history(1)"),
                ("pageup", "page(-1)"), ("pagedown", "page(1)")]

    def __init__(self, cwd, branch=None, base="main"):
        super().__init__()
        self.cwd, self.base = cwd, base
        _, main_root, current = recorder.git_context(cwd.resolve())
        self.repo, self.branch = main_root.name, branch or current
        self.history, self.at = [], 0

    def compose(self):
        yield VerticalScroll(id="log")
        with Horizontal(id="prompt"):
            yield Static(">", id="caret")
            yield Input(placeholder='Try "/impact total", "/timeline" or a Cypher query', id="input",
                        suggester=SuggestFromList(list(COMMANDS), case_sensitive=False))
        yield Static(id="status")

    def on_mount(self):
        self.welcome()
        self.query_one("#input").focus()
        self.run_line("/check")

    # --- transcript ---------------------------------------------------------

    def say(self, *parts):
        log = self.query_one("#log")
        log.mount(Static(Group(*parts)))
        log.scroll_end(animate=False)

    def step(self, name, arg, summary, *detail, style="green"):
        """One entry: `⏺ Name(arg)`, a `⎿` summary line, then indented detail."""
        self.say(Text.assemble(("⏺ ", style), (name, "bold"), f"({arg})" if arg else ""),
                 Text.assemble(("  ⎿  ", "dim"), summary),
                 *(Padding(d, (0, 0, 0, 5)) for d in detail))

    def welcome(self):
        self.say(Panel.fit(Group(
            Text.assemble(("✻ ", "bold #d97757"), ("Premise", "bold"),
                          ("  what did this branch's edits rest on?", "dim")),
            Text(""),
            Text.assemble(("  /help", "bold"), (" for commands · ", "dim"), ("/check", "bold"),
                          (" to re-run · or type Cypher", "dim")),
            Text(f"  repo: {self.repo} · graph in Relate", style="dim"),
        ), border_style="#d97757", padding=(0, 2)))

    def status(self):
        self.query_one("#status", Static).update(
            f"{self.repo} · {self.branch} → {self.base} · / for commands · ctrl+c to quit")

    # --- input --------------------------------------------------------------

    def on_input_submitted(self, event):
        line = event.value.strip()
        event.input.value = ""
        if line:
            self.history.append(line)
            self.at = len(self.history)
            self.say(Text.assemble(("> ", "dim"), (line, "dim")))
            self.run_line(line)

    def run_line(self, line):
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if not line.startswith("/"):
            cmd, arg = "/cypher", line
        handler = getattr(self, "do_" + cmd[1:], None) if cmd in COMMANDS else None
        try:
            if handler:
                handler(arg)
            else:
                self.step("Unknown", cmd, "not a command; /help lists them", style="yellow")
        except Exception as e:  # a bad query or a locked store must not take the app down
            self.step(cmd[1:].title(), arg, Text(str(e), style="red"), style="red")
        self.status()

    def action_history(self, step):
        if self.history:
            self.at = max(0, min(len(self.history), self.at + step))
            box = self.query_one("#input", Input)
            box.value = self.history[self.at] if self.at < len(self.history) else ""
            box.cursor_position = len(box.value)

    def action_page(self, step):
        log = self.query_one("#log")
        log.scroll_page_up() if step < 0 else log.scroll_page_down()

    def action_clear(self):
        self.query_one("#log").remove_children()

    # --- commands -----------------------------------------------------------

    def do_check(self, arg):
        words = arg.split()
        self.branch = words[0] if words else self.branch
        self.base = words[1] if len(words) > 1 else self.base
        result = check.check(self.cwd, self.branch, self.base)
        target = f"{self.branch} → {self.base}"
        if result["error"]:
            return self.step("Check", target, Text(result["error"], style="yellow"), style="yellow")
        findings = result["findings"]
        if not findings:
            return self.step("Check", target, Text(
                f"Nothing on {self.branch} rests on code that changed on {self.base}.", style="green"))
        by_symbol = {}
        for f in findings:
            by_symbol.setdefault(f["symbol"], []).append(f)
        n, b = len(findings), result["breaking"]
        style = "red" if b else "yellow"
        detail = []
        for symbol, group in by_symbol.items():
            detail += self.finding(symbol, group)
        self.step("Check", target, Text(
            f"{n} edit{'s' * (n != 1)} on {self.branch} rest{'s' * (n == 1)} on code that changed on "
            f"{self.base} ({b} breaking)", style=f"bold {style}"), *detail, style=style)

    def finding(self, symbol, group):
        """One changed symbol: who changed it, the diff, and the edits resting on the old version."""
        f = group[0]
        out = [Text(""), Text.assemble((f["severity"].upper(), SEVERITY[f["severity"]]), "  ", (symbol, "bold"))]
        for c in f["changed_by"] or [{"edit": "an unrecorded change", "branch": self.base, "prompt": None}]:
            out.append(Text.assemble(("changed by ", "dim"), f"{c['edit']} on {c['branch']}",
                                     (f"  “{c['prompt']}”" if c["prompt"] else "", "italic dim")))
        if f["now"] is None:
            out.append(Text(f"The symbol no longer exists on {self.base}.", style="red"))
        else:
            diff = list(difflib.unified_diff((f["rested_on"] or "").splitlines(), f["now"].splitlines(),
                                             lineterm="", n=1))[2:]
            out.append(Syntax("\n".join(diff), "diff", word_wrap=True, background_color="default"))
        out.append(Text("resting on the old version:", style="dim"))
        for g in group:
            out.append(Text.assemble(
                "  ", (g["file"], "bold"), f"  {g['tool']} {g['edit']}",
                (f"  in {', '.join(g['callers'])}" if g["callers"] else "", "dim"),
                (f"  via {g['via']}" if g["via"] else "", "dim")))
        return out

    def do_timeline(self, arg):
        calls = check.read(self.cwd, check.TIMELINE)[:int(arg or 15)]
        rows = [{"time": clock(c["ts"]), "branch": c["branch"], "tool": c["tool"], "file": c["file"],
                 "touched": ", ".join(sorted(t.lower() for t in c["touched"] if t))} for c in calls]
        self.step("Timeline", arg, f"{len(rows)} tool calls, newest first", *([grid(rows)] if rows else []))

    def do_symbols(self, arg):
        rows = check.read(self.cwd, check.SYMBOLS)
        self.step("Symbols", "", f"{len(rows)} symbols have edits resting on them",
                  *([grid(rows, ["symbol", "versions", "dependent edits"])] if rows else []))

    def do_impact(self, arg):
        keys = [s["symbol"] for s in check.read(self.cwd, check.SYMBOLS)]
        match = [k for k in keys if k == arg] or [k for k in keys if arg and k.endswith(arg)]
        if len(match) != 1:
            hint = "which one? " + ", ".join(match) if match else "no such symbol; /symbols lists them"
            return self.step("Impact", arg, hint, style="yellow")
        rows = [{"hop": r["depth"], "branch": r["branch"], "edit": f"{r['tool']} {r['edit']}",
                 "file": r["file"], "wrote": ", ".join(r["wrote"])}
                for r in check.read(self.cwd, check.IMPACT, {"key": match[0]})]
        self.step("Impact", match[0], f"{len(rows)} edits downstream", *([grid(rows)] if rows else []))

    def do_branches(self, arg):
        rows = check.read(self.cwd, check.BRANCHES)
        self.step("Branches", "", f"{len(rows)} branches recorded", *([grid(rows)] if rows else []))

    def do_cypher(self, arg):
        rows = check.read(self.cwd, arg or EXAMPLE)
        self.step("Cypher", arg or EXAMPLE, f"{len(rows)} row{'s' * (len(rows) != 1)}",
                  *([grid(rows)] if rows else []))

    def do_help(self, arg):
        self.step("Help", "", "commands", grid(
            [{"command": Text(f"{c} {a}".strip(), style="bold"), "does": d} for c, (a, d) in COMMANDS.items()]))

    def do_clear(self, arg):
        self.action_clear()

    def do_quit(self, arg):
        self.exit()
