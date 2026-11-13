"""Premise TUI: check a branch, browse the timeline, trace impact, query the graph."""
import difflib
import time

from rich.console import Group
from rich.syntax import Syntax
from rich.text import Text
from textual import on
from textual.app import App
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import DataTable, Footer, Header, Input, Select, Static, TabbedContent, TabPane

from . import check, recorder

SEVERITY = {"signature": "bold red", "removed": "bold red", "file": "bold red", "body": "yellow"}
EXAMPLE = ("MATCH (t:ToolCall)-[r:RESTS_ON]->(v:SymbolVersion) "
           "RETURN t.branch AS branch, t.path AS file, v.name AS rests_on, r.via AS via LIMIT 50")


def clock(ns):
    return time.strftime("%H:%M:%S", time.localtime(ns / 1e9))


class PremiseApp(App):
    TITLE = "Premise"
    CSS = """
    #controls { height: 3; }
    #branch { width: 28; }
    #base { width: 24; }
    #verdict { width: 1fr; height: 3; content-align: left middle; padding: 0 2; }
    .split { height: 1fr; }
    DataTable { width: 1fr; height: 1fr; }
    .detail { width: 1fr; height: 1fr; border-left: solid $primary; padding: 0 1; }
    #qerror { color: $error; height: auto; }
    """
    BINDINGS = [("q", "quit", "Quit"), ("r", "reload", "Re-check"),
                ("1", "tab('check')", "Check"), ("2", "tab('timeline')", "Timeline"),
                ("3", "tab('impact')", "Impact"), ("4", "tab('cypher')", "Cypher")]

    def __init__(self, cwd, branch=None, base="main"):
        super().__init__()
        self.cwd, self.base = cwd, base
        root, main_root, current = recorder.git_context(cwd.resolve())
        self.branch = branch or current
        self.sub_title = f"{main_root.name} · graph in Relate"
        self.findings, self.calls = [], []

    def compose(self):
        yield Header()
        with TabbedContent(id="tabs"):
            with TabPane("Check", id="check"):
                with Horizontal(id="controls"):
                    yield Select([(self.branch, self.branch)], value=self.branch, allow_blank=False, id="branch")
                    yield Input(self.base, placeholder="base ref", id="base")
                    yield Static(id="verdict")
                with Horizontal(classes="split"):
                    yield DataTable(id="findings", cursor_type="row")
                    yield VerticalScroll(Static(id="finding"), classes="detail")
            with TabPane("Timeline", id="timeline"):
                with Horizontal(classes="split"):
                    yield DataTable(id="calls", cursor_type="row")
                    yield VerticalScroll(Static(id="call"), classes="detail")
            with TabPane("Impact", id="impact"):
                with Horizontal(classes="split"):
                    yield DataTable(id="symbols", cursor_type="row")
                    yield DataTable(id="downstream", cursor_type="row")
            with TabPane("Cypher", id="cypher"):
                yield Input(EXAMPLE, placeholder="read-only Cypher, Enter to run", id="query")
                yield Static(id="qerror")
                yield DataTable(id="result")
        yield Footer()

    def on_mount(self):
        self.query_one("#findings").add_columns("severity", "edit", "file", "rests on", "via")
        self.query_one("#calls").add_columns("time", "branch", "session", "tool", "file")
        self.query_one("#symbols").add_columns("symbol", "versions", "dependent edits")
        self.query_one("#downstream").add_columns("hop", "branch", "edit", "file", "wrote")
        self.action_reload()

    # --- data ---------------------------------------------------------------

    def action_reload(self):
        branches = sorted({r["branch"] for r in self.safe(check.BRANCHES)} | {self.branch})
        select = self.query_one("#branch", Select)
        with select.prevent(Select.Changed):
            select.set_options([(b, b) for b in branches])
            select.value = self.branch
        self.run_check()
        self.calls = self.safe(check.TIMELINE)
        table = self.query_one("#calls")
        table.clear()
        for i, c in enumerate(self.calls):
            table.add_row(clock(c["ts"]), c["branch"], c["session"][:12], c["tool"], c["file"], key=str(i))
        table = self.query_one("#symbols")
        table.clear()
        for s in self.safe(check.SYMBOLS):
            table.add_row(s["symbol"], s["versions"], s["dependents"], key=s["symbol"])

    def safe(self, query, params=None):
        try:
            return check.read(self.cwd, query, params)
        except Exception as e:  # a bad ad-hoc query must not take the app down
            self.notify(str(e), severity="error")
            return []

    def run_check(self):
        verdict, table = self.query_one("#verdict", Static), self.query_one("#findings")
        table.clear()
        self.query_one("#finding", Static).update("")
        try:
            result = check.check(self.cwd, self.branch, self.base)
        except Exception as e:
            result = {"error": str(e), "findings": []}
        self.findings = result["findings"]
        if result["error"]:
            verdict.update(Text(result["error"], style="yellow"))
        elif not self.findings:
            verdict.update(Text(f"✓ Nothing on {self.branch} rests on code that changed on {self.base}.",
                                style="bold green"))
        else:
            n, b = len(self.findings), result["breaking"]
            verdict.update(Text(f"✗ {n} edit{'s' * (n != 1)} on {self.branch} rest on code that changed on "
                                f"{self.base} ({b} breaking)", style="bold red" if b else "yellow"))
        for i, f in enumerate(self.findings):
            table.add_row(Text(f["severity"], style=SEVERITY[f["severity"]]), f"{f['tool']} {f['edit']}",
                          f["file"], f["symbol"], f["via"] or "", key=str(i))

    # --- events -------------------------------------------------------------

    def action_tab(self, tab):
        self.query_one("#tabs", TabbedContent).active = tab

    @on(Select.Changed, "#branch")
    def branch_changed(self, event):
        self.branch = event.value
        self.run_check()

    @on(Input.Submitted, "#base")
    def base_changed(self, event):
        self.base = event.value.strip() or "main"
        self.run_check()

    @on(DataTable.RowHighlighted, "#findings")
    def show_finding(self, event):
        f = self.findings[int(event.row_key.value)]
        parts = [Text.assemble((f["severity"].upper(), SEVERITY[f["severity"]]), "  ", (f["symbol"], "bold")),
                 Text(f"{f['tool']} {f['edit']} in {f['file']}"
                      + (f", in {', '.join(f['callers'])}" if f["callers"] else "")
                      + (f" (resolved via {f['via']})" if f["via"] else ""))]
        if f["prompt"]:
            parts.append(Text.assemble(("prompt for this edit: ", "dim"), f["prompt"]))
        for c in f["changed_by"] or [{"edit": "an unrecorded change", "branch": self.base, "prompt": None}]:
            parts.append(Text.assemble(("changed by: ", "dim"), f"{c['edit']} on {c['branch']}",
                                       (f" · “{c['prompt']}”" if c["prompt"] else "", "italic")))
        if f["now"] is None:
            parts.append(Text(f"The symbol no longer exists on {self.base}.", style="red"))
        else:
            diff = "\n".join(difflib.unified_diff(
                (f["rested_on"] or "").splitlines(), f["now"].splitlines(),
                f"what the edit rested on ({f['rested_on_hash']})", f"{self.base} now ({f['now_hash']})",
                lineterm=""))
            parts += [Text(""), Syntax(diff, "diff", word_wrap=True)]
        self.query_one("#finding", Static).update(Group(*parts))

    @on(DataTable.RowHighlighted, "#calls")
    def show_call(self, event):
        c = self.calls[int(event.row_key.value)]
        lines = [Text(f"{c['tool']} {c['id']}", style="bold"), Text(f"{c['file']} on {c['branch']}")]
        if c["prompt"]:
            lines.append(Text.assemble(("prompt: ", "dim"), c["prompt"]))
        lines += [Text("")] + [Text(t) for t in sorted(t for t in c["touched"] if t)]
        self.query_one("#call", Static).update(Group(*lines))

    @on(DataTable.RowHighlighted, "#symbols")
    def show_impact(self, event):
        table = self.query_one("#downstream")
        table.clear()
        for r in self.safe(check.IMPACT, {"key": event.row_key.value}):
            table.add_row(r["depth"], r["branch"], f"{r['tool']} {r['edit']}", r["file"], ", ".join(r["wrote"]))

    @on(Input.Submitted, "#query")
    def run_query(self, event):
        table, error = self.query_one("#result"), self.query_one("#qerror", Static)
        table.clear(columns=True)
        error.update("")
        try:
            rows = check.read(self.cwd, event.value)
        except Exception as e:
            return error.update(str(e))
        if rows:
            table.add_columns(*rows[0])
            for r in rows:
                table.add_row(*(str(v)[:80] for v in r.values()))
        else:
            error.update("no rows")
