"""Turn a check result into something a person or an agent can read.

`render()` draws each branch as a horizontal line with one node per edit,
then says in plain words what broke and what fixed it.
`agent_message()` is the text the Stop hook hands back to the agent.
"""
import difflib

from rich.console import Group
from rich.padding import Padding
from rich.syntax import Syntax
from rich.text import Text

from . import contract
from .check import BREAKING

LANES = ["bright_white", "cyan", "magenta", "blue", "yellow"]


def short(symbol):
    """'pricing.py#Cart.total' -> 'total()'; a whole-file symbol stays a path."""
    path, _, name = symbol.partition("#")
    return path if name.startswith("<") else name.split(".")[-1] + "()"


def plural(n, word):
    return f"{n} {word}{'s' * (n != 1)}"


def graph(result):
    """One horizontal line per branch, one node per edit, time running left to right."""
    base, branch = result["base"], result["branch"]
    findings, resolved = result["findings"], result["resolved"]
    everything = findings + resolved
    changes = {c["edit"]: c for f in everything for c in f["changed_by"]}
    changers = sorted({c["branch"] for c in changes.values()} - {base, branch})
    lanes = [base, *changers, branch]
    color = {b: LANES[i % len(LANES)] for i, b in enumerate(lanes)}
    stale = {f["edit"]: f for f in everything}
    is_open = {f["edit"] for f in findings}
    fixes = {x: f for f in resolved for x in f["fixes"]}
    built_on = {d["edit"]: d for d in result["indirect"]}

    # [ts, lane, marker, marker style, caption]; a caption is drawn under the first node of a run
    events = []
    for e in result["edits"]:
        if e["branch"] not in lanes:
            continue
        if e["id"] in changes:
            syms = sorted({short(f["symbol"]) for f in everything if e["id"] in [c["edit"] for c in f["changed_by"]]})
            events.append([e["ts"], e["branch"], "◆", "bold yellow", "changes " + ", ".join(syms)])
        elif e["id"] in fixes:
            events.append([e["ts"], e["branch"], "✓", "bold green", f"updated for the new {short(fixes[e['id']]['symbol'])}"])
        elif e["id"] in stale:
            events.append([e["ts"], e["branch"], "✗", "bold red" if e["id"] in is_open else "red",
                           f"uses the old {short(stale[e['id']]['symbol'])}"])
        elif e["id"] in built_on:
            events.append([e["ts"], e["branch"], "▲", "bold dark_orange",
                           f"built on {built_on[e['id']]['through'][0].split('.')[-1]}()"])
        else:
            events.append([e["ts"], e["branch"], "●", color[e["branch"]], None])
    for b in changers:  # where a changer's work reaches the base
        # base_ts is a commit time in whole seconds; keep the node after the edits it contains
        last = max(e["ts"] for e in result["edits"] if e["branch"] == b
                   and (e["id"] in changes or e["ts"] < result["base_ts"] + 10**9))
        events.append([max(result["base_ts"], last + 1), b, "┛", color[b], f"{b} lands on {base} · git: no conflict"])
    told = [f["told"] for f in everything if f["told"]]
    if told:
        events.append([min(told), branch, "!", "bold yellow", "agent told"])
    events.sort(key=lambda r: r[0])
    if len(events) > 24:  # long sessions: fold runs of unremarkable edits into one node showing a count
        folded = []
        for ev in events:
            if ev[2] == "●" and folded and folded[-1][1] == ev[1] and folded[-1][4] is None:
                n = folded[-1][5] + 1
                folded[-1][2:6] = [str(n) if n < 10 else "+", ev[3], None, n]
            else:
                folded.append(ev + [1])
        events = [ev[:5] for ev in folded]

    step, cells = 4, {}  # cells[(row, col)] = (char, style); lane i is row 2i, captions on the row below
    col = lambda i: 3 + step * i
    row = {b: 2 * i for i, b in enumerate(lanes)}
    end = {b: 3 for b in lanes}
    for i, ev in enumerate(events):
        end[ev[1]] = col(i)
    end[base] = end[branch] = col(len(events) - 1) + 2 if events else 3  # both are still live
    for b in lanes:  # the lane lines and the fork at column 0
        for x in range(end[b] + 1):
            cells[row[b], x] = ("━", color[b])
        cells[row[b], 0] = ("●" if b == base else "┗" if b == branch else "┣", color[base])
        if b != base:
            cells[row[b] - 1, 0] = ("┃", color[base])
    free, last_caption = {}, {}
    for i, (ts, b, mark, style, caption) in enumerate(events):
        x, y = col(i), row[b]
        cells[y, x] = (mark, style)
        if mark == "┛":  # the landing: a vertical from the changer's lane up to a node on the base
            for yy in range(1, y):
                cells[yy, x] = ("╋" if yy % 2 == 0 else "┃", style)
            cells[0, x] = ("●", color[base])
            y, x = 0, x + 2
        if caption and caption != last_caption.get(b) and x >= free.get(y + 1, 0):
            text = (caption if mark == "┛" else "└ " + caption)
            for k, ch in enumerate(text):
                cells[y + 1, x + k] = (ch, "dim" if mark == "┛" else style.replace("bold ", ""))
            free[y + 1] = x + len(text) + 2
        last_caption[b] = caption

    width, name = max(x for _, x in cells) + 1, max(map(len, lanes))
    out = []
    for y in range(2 * len(lanes)):
        b = lanes[y // 2]
        line = Text(f"{b:<{name}}  " if y % 2 == 0 else " " * (name + 2), style=f"bold {color[b]}")
        for x in range(width):
            line.append(*cells.get((y, x), (" ", "")))
        out.append(line)
    out.append(Text.assemble("\n", ("◆", "bold yellow"), (" breaking change   ", "dim"), ("✗", "bold red"),
                             (" written against the old version   ", "dim"), ("▲", "bold dark_orange"),
                             (" built on one of those   ", "dim"), ("!", "bold yellow"),
                             (" agent told   ", "dim"), ("✓", "bold green"), (" fixed   ", "dim"),
                             "●", (" other edit", "dim")))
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
    elif not result["recorded"]:
        return Text(f"No edits were recorded on {branch}, so there is nothing to check.", style="yellow")
    else:
        return Text(f"✓ Nothing on {branch} rests on code that changed on {base}.", style="bold green")
    parts = [head]
    if breaking and result["indirect"]:
        head.append(f", and {plural(len(result['indirect']), 'more edit')} "
                    f"{'is' if len(result['indirect']) == 1 else 'are'} built on them")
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
        if f.get("changes"):
            what = "changed: it " + "; ".join(f["changes"])
        parts += [Text(""), Text.assemble((short(symbol), "bold"), f" in {symbol.partition('#')[0]} {what} on {base}")]
        if f["now"] is not None:
            diff = list(difflib.unified_diff((f["rested_on"] or "").splitlines(), f["now"].splitlines(),
                                             lineterm="", n=0))[2:]
            diff = [line for line in diff if not line.startswith("@@")]
            parts.append(Padding(Syntax("\n".join(diff), "diff", background_color="default", word_wrap=True),
                                 (0, 0, 0, 2)))
        for c in f["changed_by"]:
            parts.append(Text.assemble(("  changed on ", "dim"), c["branch"],
                                       (f", asked: “{c['prompt'][:110]}{'…' * (len(c['prompt']) > 110)}”" if c["prompt"] else "", "dim italic")))
        parts.append(Text(f"  written against the old version on {branch}:", style="dim"))
        for g in group:
            where = ", ".join(c + "()" for c in g["callers"] or [] if not c.startswith("<"))
            parts.append(Text.assemble("    ", (g["file"], "bold"), (f"  {where}" if where else "", "")))
    if result["indirect"]:
        parts += [Text(""), Text("Built on those edits, so broken with them:", style="bold")]
        for d in result["indirect"]:
            parts.append(Text.assemble("    ", (d["file"], "bold"), f"  {short(d['wrote'])}", (
                " → " + " → ".join(n.split(".")[-1] + "()" for n in d["through"])
                + f" → old {short(d['symbol'])}", "dim")))
    if findings:
        parts += [Text(""), Text(f"  To fix: merge {base} into {branch}, then update the code listed above.",
                                 style="dim")]
    fixed_by_symbol = {}
    for f in resolved:
        fixed_by_symbol.setdefault(f["symbol"], []).append(f["file"])
    for symbol, files in fixed_by_symbol.items():
        parts += [Text(""), Text.assemble(("Fixed: ", "bold green"), ", ".join(dict.fromkeys(files)),
                                          f" updated for the new {short(symbol)}")]
    return Group(*parts)


def agent_message(result, findings):
    """Plain text for the agent at the end of its turn. Facts only; no stored prompt text."""
    base, branch = result["base"], result["branch"]
    lines = [f"Premise: {plural(len(findings), 'edit')} on branch {branch} "
             f"rest{'s' * (len(findings) == 1)} on code that has since changed on {base}."]
    if result["merges_cleanly"]:
        lines.append("Git merges the two branches without a conflict, so no other check reports this.")
    by_symbol = {}
    for f in findings:
        by_symbol.setdefault(f["symbol"], []).append(f)
    for symbol, group in by_symbol.items():
        f = group[0]
        lines += ["", f"{symbol} no longer exists on {base}" if f["now"] is None
                  else f"{symbol} on {base} {'; '.join(f['changes'])}" if f.get("changes")
                  else f"{symbol} on {base}: {f['severity']} changed"]
        if f["now"] is not None and f["severity"] == "signature":
            lines += [f"  when the edits were written: {contract.header(f['rested_on'] or '')}",
                      f"  on {base} now:                 {contract.header(f['now'])}"]
        lines.append("  edits written against the old version:")
        for g in group:
            where = ", ".join(c for c in g["callers"] or [] if not c.startswith("<"))
            lines.append(f"    {g['file']}" + (f" ({where})" if where else ""))
    downstream = [d for d in result["indirect"] if d["root"] in {f["edit"] for f in findings}]
    if downstream:
        lines += ["", "Code on this branch that calls the edits above, and so depends on the old version too:"]
        lines += [f"    {d['file']} ({d['wrote'].partition('#')[2]}, through "
                  f"{' -> '.join(d['through'])})" for d in downstream]
    sure = all(f.get("verdict", "broken") == "broken" for f in findings)
    lines += ["", (f"The code listed above will be wrong once {branch} merges into {base}." if sure else
                   f"Re-check the code listed above against the new version before {branch} merges into {base}.")
              + f" Bringing {base} into "
              f"{branch} (git merge {base}) and then updating those call sites resolves it."]
    return "\n".join(lines)
