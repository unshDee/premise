"""Turn a check result into something a person or an agent can read.

`render()` draws the branches as lanes with one dot per edit, like
`git log --graph`, then says in plain words what broke and what fixed it.
`agent_message()` is the text the Stop hook hands back to the agent.
"""
import difflib

from rich.console import Group
from rich.padding import Padding
from rich.syntax import Syntax
from rich.text import Text

from .check import BREAKING

LANES = ["bright_white", "cyan", "magenta", "blue", "yellow"]


def short(symbol):
    """'pricing.py#Cart.total' -> 'total()'; a whole-file symbol stays a path."""
    path, _, name = symbol.partition("#")
    return path if name.startswith("<") else name.split(".")[-1] + "()"


def plural(n, word):
    return f"{n} {word}{'s' * (n != 1)}"


def wrote(edit):
    names = [n.split(".")[-1] + "()" for n in edit["wrote"] if n and not n.startswith("<")]
    return f"{edit['file']}  {'wrote' if edit['tool'] == 'Write' else 'edited'} {', '.join(names) or 'top-level code'}"


def graph(result):
    """Lanes per branch, a row per edit, oldest first."""
    base, branch = result["base"], result["branch"]
    findings, resolved = result["findings"], result["resolved"]
    everything = findings + resolved
    changes = {c["edit"]: c for f in everything for c in f["changed_by"]}
    changers = sorted({c["branch"] for c in changes.values()} - {base, branch})
    lanes = [base, *changers, branch]
    color = {b: LANES[i % len(LANES)] for i, b in enumerate(lanes)}
    width = max(map(len, lanes))
    stale = {f["edit"]: f for f in everything}
    is_open = {f["edit"] for f in findings}
    fixes = {x: f for f in resolved for x in f["fixes"]}

    # (ts, lane, marker, marker style, label)
    rows = []
    for e in result["edits"]:
        if e["branch"] not in lanes:
            continue
        label = Text(wrote(e), style="dim")
        if e["id"] in changes:
            syms = sorted({short(f["symbol"]) for f in everything if e["id"] in [c["edit"] for c in f["changed_by"]]})
            mark, style = "◆", "bold yellow"
            label = Text.assemble((e["file"], "bold"), ("  changes " + ", ".join(syms), "bold yellow"))
        elif e["id"] in fixes:
            mark, style = "✓", "bold green"
            label = Text.assemble((wrote(e), "bold"), (f"  now uses the new {short(fixes[e['id']]['symbol'])}", "green"))
        elif e["id"] in stale:
            mark, style = "✗", "bold red" if e["id"] in is_open else "red"
            label = Text.assemble((wrote(e), "bold"), (f"  uses the old {short(stale[e['id']]['symbol'])}", style))
        else:
            mark, style = "●", color[e["branch"]]
        rows.append((e["ts"], e["branch"], mark, style,
                     Text.assemble((f"{e['branch']:<{width}}  ", color[e["branch"]]), label)))
    landed = {}
    for b in changers:  # the row where a changer's work reaches the base
        # base_ts is a commit time in whole seconds; keep the row after the edits it contains
        last = max(e["ts"] for e in result["edits"] if e["branch"] == b
                   and (e["id"] in changes or e["ts"] < result["base_ts"] + 10**9))
        landed[b] = max(result["base_ts"], last + 1)
        rows.append((landed[b], b, "╯", color[b], Text.assemble(
            (f"{b:<{width}}  ", color[b]), (f"lands on {base}", "bold"), ("  git: no conflict", "dim"))))
    told = [f["told"] for f in everything if f["told"]]
    if told:
        n = sum(bool(f["told"]) for f in everything)
        rows.append((min(told), branch, "!", "bold yellow", Text.assemble(
            (f"{branch:<{width}}  ", color[branch]),
            (f"Premise tells the agent: {plural(n, 'edit')} rest{'s' * (n == 1)} on old code", "bold yellow"))))
    rows.sort(key=lambda r: r[0])

    def gutter(active, at=None, mark=None, style=None, join=None):
        """Lane lines for one row; `join` draws a horizontal from lane 0 to lane `at`."""
        t = Text()
        for i, b in enumerate(lanes):
            cell, s = ("│" if b in active else " "), color[b]
            if join and i < at:
                cell = join[0] if i == 0 else "┼" if b in active else "─"
            if i == at:
                cell, s = mark, style
            t.append(cell, s)
            t.append("─" if join and i < at else " ", color[lanes[at]] if join and i < at else "")
        return t

    out, active = [], set()
    for i, b in enumerate(lanes):  # header: one row per lane as it forks off the base
        note = "" if b == base else f"  forked from {base}"
        if i == 0:
            out.append(Text.assemble(gutter(set(), 0, "●", color[b]), " ", (f"{b:<{width}}", f"bold {color[b]}")))
        else:
            out.append(Text.assemble(gutter(active, i, "╮", color[b], join="├"), " ",
                                     (f"{b:<{width}}", f"bold {color[b]}"), (note, "dim")))
        active.add(b)
    for ts, b, mark, style, label in rows:
        at = lanes.index(b)
        if mark == "╯":
            out.append(Text.assemble(gutter(active - {b}, at, mark, style, join="●"), " ", label))
            active.discard(b)
        else:
            out.append(Text.assemble(gutter(active | {b}, at, mark, style), " ", label))
    return out


def render(result):
    """The whole report as one rich renderable."""
    base, branch = result["base"], result["branch"]
    if result["error"]:
        return Text(f"! {result['error']}", style="yellow")
    findings, resolved = result["findings"], result["resolved"]
    n, fixed, breaking = len(findings), len(resolved), result["breaking"]
    if breaking:
        head = Text(f"✗ {plural(breaking, 'edit')} on {branch} will break when it merges into {base}", "bold red")
    elif n:
        head = Text(f"! {plural(n, 'edit')} on {branch} rest{'s' * (n == 1)} on code whose body changed on "
                    f"{base}", style="bold yellow")
    elif fixed:
        head = Text(f"✓ {branch} is safe to merge into {base}: {plural(fixed, 'stale edit')} fixed", "bold green")
    else:
        return Text(f"✓ Nothing on {branch} rests on code that changed on {base}.", style="bold green")
    parts = [head]
    if breaking and result["merges_cleanly"]:
        parts.append(Text("  Git sees no conflict, so nothing else will catch this.", style="dim"))
    parts += [Text(""), *graph(result)]

    by_symbol = {}
    for f in findings:
        by_symbol.setdefault(f["symbol"], []).append(f)
    for symbol, group in by_symbol.items():
        f = group[0]
        what = {"signature": "changed its signature", "body": "changed its body",
                "removed": "was removed", "file": "changed"}[f["severity"]]
        parts += [Text(""), Text.assemble((short(symbol), "bold"), f" in {symbol.partition('#')[0]} {what} on {base}")]
        if f["now"] is not None:
            diff = list(difflib.unified_diff((f["rested_on"] or "").splitlines(), f["now"].splitlines(),
                                             lineterm="", n=0))[2:]
            diff = [line for line in diff if not line.startswith("@@")]
            parts.append(Padding(Syntax("\n".join(diff), "diff", background_color="default", word_wrap=True),
                                 (0, 0, 0, 2)))
        for c in f["changed_by"]:
            parts.append(Text.assemble(("  changed on ", "dim"), c["branch"],
                                       (f", asked: “{c['prompt']}”" if c["prompt"] else "", "dim italic")))
        parts.append(Text(f"  written against the old version on {branch}:", style="dim"))
        for g in group:
            where = ", ".join(c + "()" for c in g["callers"] or [] if not c.startswith("<"))
            parts.append(Text.assemble("    ", (g["file"], "bold"), (f"  {where}" if where else "", "")))
    if findings:
        parts += [Text(""), Text(f"  To fix: merge {base} into {branch}, then update the code listed above.",
                                 style="dim")]
    return Group(*parts)


def agent_message(result, findings):
    """Plain text for the agent at the end of its turn. Facts only; no stored prompt text."""
    base, branch = result["base"], result["branch"]
    lines = [f"Premise: {plural(len(findings), 'edit')} made in this session on branch {branch} "
             f"rest{'s' * (len(findings) == 1)} on code that has since changed on {base}."]
    if result["merges_cleanly"]:
        lines.append("Git merges the two branches without a conflict, so no other check reports this.")
    by_symbol = {}
    for f in findings:
        by_symbol.setdefault(f["symbol"], []).append(f)
    for symbol, group in by_symbol.items():
        f = group[0]
        lines += ["", f"{symbol} on {base}: {f['severity']} changed" if f["now"] is not None
                  else f"{symbol} no longer exists on {base}"]
        if f["now"] is not None and f["severity"] == "signature":
            first = lambda text: next((x.strip() for x in text.splitlines() if x.strip().startswith(("def ", "class ", "async "))), "")
            lines += [f"  when the edits were written: {first(f['rested_on'] or '')}",
                      f"  on {base} now:                 {first(f['now'])}"]
        lines.append("  edits written against the old version:")
        for g in group:
            where = ", ".join(c for c in g["callers"] or [] if not c.startswith("<"))
            lines.append(f"    {g['file']}" + (f" ({where})" if where else ""))
    lines += ["", f"The code listed above will be wrong once {branch} merges into {base}. Bringing {base} into "
              f"{branch} (git merge {base}) and then updating those call sites resolves it."]
    return "\n".join(lines)
