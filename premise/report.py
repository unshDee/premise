"""Turn a check result into something a person or an agent can read.

`render()` draws each branch as a horizontal line with one node per edit,
then says in plain words what broke and what fixed it.
`agent_message()` is the text the Stop hook hands back to the agent.
"""
import datetime
import difflib

from rich.console import Group
from rich.padding import Padding
from rich.syntax import Syntax
from rich.text import Text

from . import contract, overlap
from .check import BRIEFED, innermost

LANES = ["bright_white", "cyan", "magenta", "blue", "yellow"]


def short(symbol):
    """'pricing.py#Cart.total' -> 'total()'; a whole-file symbol stays a path."""
    path, _, name = symbol.partition("#")
    return path if name.startswith("<") else name.split(".")[-1] + "()"


def chain(d):
    """A row of check.DOWNSTREAM (out["indirect"]) as `a() → b() → old f()`: the function the branch wrote, the
    functions it calls through, and the version of f it was written against."""
    return " → ".join([short(d["wrote"]), *(n.split(".")[-1] + "()" for n in d["through"]), f"old {short(d['symbol'])}"])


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
            events.append([e["ts"], e["branch"], "▲", "bold #cf8e6d",
                           f"built on {built_on[e['id']]['through'][0].split('.')[-1]}()"])
        else:
            events.append([e["ts"], e["branch"], "●", color[e["branch"]], None])
    for b in changers:  # where a changer's work reaches the base
        # base_ts is a commit time in whole seconds; keep the node after the edits it contains
        last = max(e["ts"] for e in result["edits"] if e["branch"] == b
                   and (e["id"] in changes or e["ts"] < result["base_ts"] + 10**9))
        events.append([max(result["base_ts"], last + 1), b, "┛", color[b], f"{b} merged into {base}"])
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
    def col(i):
        return 3 + step * i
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
                             (" written against the old version   ", "dim"), ("▲", "bold #cf8e6d"),
                             (" built on one of those   ", "dim"), ("!", "bold yellow"),
                             (" agent told   ", "dim"), ("✓", "bold green"), (" fixed   ", "dim"),
                             "●", (" other edit", "dim")))
    return out


def diff_block(old, new):
    diff = list(difflib.unified_diff((old or "").splitlines(), new.splitlines(), lineterm="", n=0))[2:]
    diff = [line for line in diff if not line.startswith("@@")]
    return Padding(Syntax("\n".join(diff), "diff", theme="ansi_dark", background_color="default", word_wrap=True), (0, 0, 0, 2))


def by_symbol(findings):
    out = {}
    for f in findings:
        out.setdefault(f["symbol"], []).append(f)
    return out


def render_breaks(result):
    """The other direction: functions this branch changed that callers now on
    the base still call the old way. A list of renderables, empty if none."""
    base, branch = result["base"], result["branch"]
    parts, groups = [], by_symbol(result["breaks"])
    if groups:
        n, sure = len(result["breaks"]), any(f["verdict"] == "broken" for f in result["breaks"])
        parts.append(Text(f"{'✗' if sure else '!'} {branch} changed {', '.join(map(short, groups))}, and "
                          f"{plural(n, 'caller')} now on {base} still call{'s' * (n == 1)} the old version",
                          "bold red" if sure else "bold yellow"))
        if result["merges_cleanly"]:
            parts.append(Text("  Git sees no conflict, so nothing else will catch this.", style="dim"))
    for symbol, group in groups.items():
        f = group[0]
        what = f"was removed on {branch}" if f["new"] is None else f"changed on {branch}: it " + (
            "; ".join(f["changes"]) or f"has a new {f['severity']}")
        parts += [Text(""), Text.assemble((short(symbol), "bold"), f" in {symbol.partition('#')[0]} {what}")]
        if f["new"] is not None:
            parts.append(diff_block(f["was"], f["new"]))
        parts.append(Text(f"  callers on {base} written against the old version:", style="dim"))
        for g in group:
            parts.append(Text.assemble("    ", (g["caller_file"], "bold"),
                                       "" if g["caller"].startswith("<") else f"  {g['caller']}()"))
    if groups:
        parts += [Text(""), Text(f"  To fix: merge {base} into {branch}, then update the callers listed above.",
                                 style="dim")]
    for symbol, group in by_symbol(result["breaks_resolved"]).items():
        parts += [Text(""), Text.assemble(("Fixed: ", "bold green"), ", ".join(dict.fromkeys(g["caller_file"] for g in group)),
                                          f" no longer breaks with {branch}'s change to {short(symbol)}")]
    return parts[parts[:1] == [Text("")]:]


def render_overlaps(result):
    """Functions this branch and another unmerged branch both changed, with what
    git would do with the two changes. A list of renderables, empty if none."""
    parts = []
    for o in result.get("overlaps", []):
        what = {"merges": "git would merge the two changes without a conflict, into a function neither branch has run",
                "conflicts": "git will report a conflict in this function"}.get(o["verdict"]) or (
            "a version is too long to be kept whole in the graph, so the merge cannot be previewed" if o["shared"]
            else "the two branches started from different recorded versions, so the merge cannot be previewed")
        parts += [Text.assemble(("! ", "bold yellow"), (o["name"] + "()", "bold"),
                                f" in {o['file']} was changed on {result['branch']} and on branch {o['branch']}"),
                  Text(f"  {what}", style="dim")]
        if o["verdict"] == "merges":
            parts.append(Padding(Syntax("\n".join(overlap.shown(o["text"])), "python", theme="ansi_dark",
                                        background_color="default", word_wrap=True), (0, 0, 0, 4)))
    return parts


def render_tests(result):
    """What `premise check --tests` found (tests.py). A list of renderables, empty without --tests."""
    t, base, branch = result.get("tests"), result["base"], result["branch"]
    if not t:
        return []
    if t.get("skipped"):
        return [Text(f"! Tests were not run: {t['skipped']}", style="yellow")]
    found = [f for f in t["failed"] if f["only_merged"]]
    more = "; the search for tests was cut short" if t["cut"] else ""
    if not found:
        parts = [Text(f"✓ {plural(t['ran'], 'test')} that reach{'es' * (t['ran'] == 1)} both sides' changes "
                      f"pass{'es' * (t['ran'] == 1)} in git's merge of {base} into {branch}{more}." if t["ran"] else
                      f"No test reaches both a function {base} changed and code {branch} changed{more}.", style="dim")]
    else:
        parts = [Text(f"✗ {plural(len(found), 'test')} of the {t['ran']} that reach both sides' changes "
                      f"fail{'s' * (len(found) == 1)} only in git's merge of {base} into {branch}{more}", "bold red"),
                 Text("  Every call fits. What a function does changed.", style="dim")]
    for f in found:
        parts += [Text(""), Text.assemble((f["id"], "bold"), ("  " + f["message"], "dim"))]
        for x in f["reaches"]:
            who = base if x["side"] == ["base"] else branch if x["side"] == ["branch"] else f"{base} and {branch}"
            parts.append(Text.assemble("    reaches ", (short(x["symbol"]), "bold"), f" in {x['symbol'].partition('#')[0]}, changed on {who}",
                                       (" → ".join(["", *[n.split(".")[-1] + "()" for n in x["through"]]]), "dim")))
    for f in t["failed"]:
        if not f["only_merged"]:
            parts.append(Text(f"  {f['id']} also fails on {' and '.join(base if s == 'base' else branch for s in f['fails_on'])} "
                              "alone, so the merge is not what breaks it.", style="dim"))
    return parts


def render(result):
    """The whole report as one rich renderable."""
    if result["error"]:
        return Text(f"! {result['error']}", style="yellow")
    both, by_test = render_overlaps(result), render_tests(result)
    head = _render({**result, "findings": [f for f in result["findings"] if not f.get("overlap")]})
    extra = [x for part in (both, by_test, evidence(result)) if part for x in (Text(""), *part)]
    return Group(head, *extra) if extra else head


def evidence(result):
    """Each open finding as the path in the graph it was read from (stale.cypher, check.DOWNSTREAM)."""
    base, branch = result["base"], result["branch"]
    groups, lines = {}, []  # findings on one function share the Ref and REPLACED lines; printed once
    for f in (f for f in result["findings"] if not f.get("overlap") and not f.get("unbound")):  # unbound: read from the files, no graph path
        by =tuple((c["edit"], c["branch"]) for c in f["changed_by"] if c["edit"])
        groups.setdefault((f["symbol"], f["rested_on_hash"], f["now_hash"], by), []).append(f)
    for (symbol, old_hash, now_hash, by), fs in groups.items():
        lines.append(f"  SymbolVersion {old_hash[:8]} of {symbol} <-RESTS_ON-")
        for f in fs:
            where = "".join(f" {c}()" for c in innermost(f["callers"] or []) if not c.startswith("<"))
            lines.append(f"    ToolCall {f['edit']} (branch {branch}, {f['file']}{where})")
        now = f"-HAS-> SymbolVersion {now_hash[:8]}" if now_hash else "has no version of it"
        lines.append(f"  Ref now:{base}:{branch} ({base} at {result['base_commit'][:7]}) {now}")
        lines += [f"  ToolCall {e} (branch {b}) -REPLACED-> SymbolVersion <-HAS- Ref fork:{base}:{branch}"
                  for e, b in by]
    lines += [f"  ToolCall {d['edit']} (branch {branch}, {d['file']}) -WROTE-> {short(d['wrote'])}"
              + "".join(f" -CALLS-> {n.split('.')[-1]}()" for n in d["through"])
              + f" -CALLS-> {d['symbol']}, which ToolCall {d['root']} RESTS_ON" for d in result["indirect"]]
    return [Text("Evidence (graph path):", style="bold"), *(Text(x, style="dim") for x in lines)] if lines else []


def _render(result):
    base, branch = result["base"], result["branch"]
    mine = render_breaks(result)
    findings, resolved = result["findings"], result["resolved"]
    n, fixed, breaking = len(findings), len(resolved), result["breaking"]
    fit = not any(f["verdict"] in BRIEFED for f in findings)  # every call still fits: nothing to update
    unread = sum(bool(f.get("unread")) for f in findings)  # Premise could not read whether the calls fit
    if breaking:
        head = Text(f"✗ {plural(breaking, 'edit')} on {branch} will break when it merges into {base}", "bold red")
    elif n and fit:
        head = Text(f"! {plural(n, 'edit')} on {branch} rest{'s' * (n == 1)} on code that changed on {base}; " + (
            "the calls still fit" if not unread else "Premise could not read whether the calls fit" if unread == n
            else f"the calls of {n - unread} still fit, Premise could not read whether the other {unread} fit"),
            style="bold yellow")
    elif n:
        head = Text(f"! {plural(n, 'edit')} on {branch} rest{'s' * (n == 1)} on code whose body changed on "
                    f"{base}", style="bold yellow")
    elif fixed:
        head = Text(f"✓ {branch} is safe to merge into {base}: {plural(fixed, 'stale edit')} fixed", "bold green")
    elif mine:
        return Group(*mine)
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

    for symbol, group in by_symbol(findings).items():
        f = group[0]
        what = {"signature": "changed its signature", "body": "changed its body",
                "removed": "was removed", "file": "changed"}[f["severity"]]
        if f.get("changes"):
            what = "changed: it " + "; ".join(f["changes"])
        parts += [Text(""), Text.assemble((short(symbol), "bold"), f" in {symbol.partition('#')[0]} {what} on {base}")]
        if f["now"] is not None:
            parts.append(diff_block(f["rested_on"], f["now"]))
        for c in f["changed_by"]:
            parts.append(Text.assemble(("  changed on branch ", "dim"), c["branch"],
                                       (f", where the agent was asked: “{c['prompt'][:110]}{'…' * (len(c['prompt']) > 110)}”" if c["prompt"] else "", "dim italic")))
        parts.append(Text(f"  written against the old version on {branch}:", style="dim"))
        for g in group:
            where = ", ".join(c + "()" for c in innermost(g["callers"] or []) if not c.startswith("<"))
            parts.append(Text.assemble("    ", (g["file"], "bold"), (f"  {where}" if where else "", ""),
                                       (f"  (fits the new version in git's merge of {base} into {branch})"
                                        if g.get("fits_after_merge") else f"  (Premise could not read whether these "
                                        f"calls fit the new version: {g['unread']})" if g.get("unread")
                                        else "  (the calls still fit the new version)"
                                        if not fit and g["verdict"] not in BRIEFED else "", "dim")))
    if result["indirect"]:
        briefed = {(f["edit"], f["symbol"]) for f in findings if f["verdict"] in BRIEFED}  # built on a fitting one: not broken
        parts += [Text(""), Text("Built on those edits, so broken with them:" if all(
            (d["root"], d["symbol"]) in briefed for d in result["indirect"]) else "Built on those edits:", style="bold")]
        for d in result["indirect"]:
            head, _, rest = chain(d).partition(" → ")
            parts.append(Text.assemble("    ", (d["file"], "bold"), f"  {head}", (" → " + rest, "dim")))
    if not fit:
        parts += [Text(""), Text(f"  To fix: merge {base} into {branch}, then update the code listed above.",
                                 style="dim")]
    elif n and unread == n:
        parts += [Text(""), Text("  Check those calls by hand against the new version.", style="dim")]
    elif n:
        parts += [Text(""), Text("  Check by hand the calls Premise could not read; nothing else in the calls needs "
                                 "to change, but what the function does may have changed." if unread else
                                 "  Nothing in the calls needs to change, but what the function does may have changed.",
                                 style="dim")]
    fixed_by_symbol = {}
    for f in resolved:
        fixed_by_symbol.setdefault(f["symbol"], []).append(f["file"])
    for symbol, files in fixed_by_symbol.items():
        parts += [Text(""), Text.assemble(("Fixed: ", "bold green"), ", ".join(dict.fromkeys(files)),
                                          f" updated for the new {short(symbol)}")]
    return Group(*parts, *([Text(""), *mine] if mine else []))


def when(ts):
    return datetime.datetime.fromtimestamp(ts / 1e9).strftime("%Y-%m-%d %H:%M")


def quote(prompt, cut=None):
    if not prompt:
        return ""
    return f"“{prompt[:cut]}{'…' * (cut is not None and len(prompt) > cut)}”"


def render_blame(result):
    """`premise blame`: one block for a line, one row per symbol for a whole file."""
    if result["error"]:
        return Text(f"! {result['error']}", style="yellow")
    base, parts, one = result["base"], [], result["line"] is not None
    for e in result["entries"]:
        name = {"<module>": "top-level code", "<file>": "whole file"}.get(e["name"], e["name"] + "()")
        lines = "" if e["name"].startswith("<") else f"lines {e['lines'][0]}-{e['lines'][1]}"
        ed = e["edit"]
        # What `premise check` recorded about this code; FLAGGED and BREAKS edges are kept after a fix.
        flags = (["this edit rests on code that changed"] if any(c["flagged"] for c in e["rests_on"]) else []) \
            + ([f"{ed['branch']}'s change to it breaks {plural(len(e['breaks']), 'caller')} on {base}"] if e["breaks"] else []) \
            + [f"{b['branch']}'s change to {short(b['symbol'])} breaks it" for b in e["broken_by"]]
        if not one:  # compact: one row per symbol
            parts.append(Text.assemble(f"  {lines:<14}", (f"{name:<28}", "bold"), *(
                [f"{ed['tool']} {ed['id']} · {ed['branch']} · {when(ed['ts'])}  ", (quote(ed["prompt"], 60), "dim italic"),
                 ("  ✗ flagged" if flags else "", "bold red")]
                if ed else [("no recorded edit wrote this version", "yellow")])))
            continue
        parts.append(Text.assemble((f"{result['file']}:{result['line']}", "bold"), f"  {name}  ", (lines, "dim")))
        if not ed:
            parts.append(Text("  ! no recorded edit wrote this version", style="bold yellow"))
            la = e["latest"]
            parts.append(Text(f"    the latest recorded version, written by {la['tool']} {la['id']} on {la['branch']} "
                              f"at {when(la['ts'])}, differs from the code on disk" if la else
                              "    no version of it was ever recorded", style="dim"))
        else:
            parts.append(Text(f"  written by {ed['tool']} {ed['id']} · {when(ed['ts'])} · branch {ed['branch']} · "
                              f"session {ed['session']}"))
            if ed["prompt"]:
                parts.append(Text(f"  asked: {quote(ed['prompt'])}", style="italic"))
            if e["also"]:
                parts.append(Text(f"  the same version was also written by {', '.join(e['also'])}", style="dim"))
            if e["rests_on"]:
                parts.append(Text("  rests on:", style="dim"))
            for c in e["rests_on"]:
                state = {None: ("cannot compare with " + base, "dim"), "same": (f"{base} still holds this version", "green"),
                         "unchanged": (f"{base} has not changed it since the fork", "green"),
                         "absent": (f"not on {base}", "dim"),
                         "added": (f"{base} added another version of it since the fork", "yellow"),
                         "removed": (f"removed on {base}", "bold red")}.get(c["base"])
                if not state:  # changed on the base since the fork: say how, as the check does
                    why = "; ".join(c["changes"]) or ("only formatting or comments" if c["verdict"] is None
                                                      else f"its {c['base']}")
                    state = (f"changed on {base} since: {why}" + (f" ({c['verdict']})" if c["verdict"] else ""),
                             "bold red" if c["verdict"] == "broken" else "yellow")
                parts.append(Text.assemble("    ", (c["path"], "bold"), f"  {short(c['symbol'])}  ", state))
            if flags:
                parts.append(Text(f"  ✗ premise check flagged this: {'; '.join(flags)}. Run `premise check` for what "
                                  "is still open.", style="bold red"))
        if e.get("history"):
            parts.append(Text("    history, newest first:" if one else "      history, newest first:", style="dim"))
        for h in e.get("history", []):
            how = "removed it" if not h["wrote"] else "wrote this version" if h["wrote"] == e["hash"] else \
                f"wrote {h['wrote']}"
            parts.append(Text.assemble("      " if one else "        ", (f"{when(h['ts'])}  {h['tool']} {h['edit']} on "
                                       f"{h['branch']}: {how}  ", "dim"), (quote(h["prompt"], 60), "dim italic")))
    if not one:
        parts.insert(0, Text(result["file"], style="bold"))
    return Group(*parts)


def agent_message(result, findings, breaks=(), overlaps=(), failed=()):
    """Plain text for the agent at the end of its turn. Facts only; no stored prompt text.
    `findings` are this branch's edits that rest on code the base changed;
    `breaks` are functions this branch changed that the base's new code calls;
    `overlaps` are functions another branch has also changed (overlap.find);
    `failed` are tests that fail only in the merged code (tests.run)."""
    from . import tests
    return "\n\n".join(filter(None, [findings and stale_message(result, findings),
                                      breaks and breaks_message(result, breaks),
                                      overlaps and overlap.message(overlaps),
                                      failed and tests.message(result, failed)]))


def warn_message(rows):
    """Plain text for the agent right after an edit that changed a function
    which recorded edits on other branches still call the old way (check.warn).
    Like the end-of-turn message it leaves out the other session's prompt:
    text typed in one session should not be handed to another session's agent
    as if Premise said it. `premise blame` shows prompts to a person."""
    lines = [callers_message(rows), ""]
    sure = all(g["verdict"] == "broken" for g in rows)
    lines.append(("These callers will not work with the new version" if sure else
                  "These callers may need re-checking against the new version")
                 + " once their branches and this one meet. Keep the old way of calling it working, "
                 "or go ahead knowing they will need updating.")
    return "\n".join(lines)


def callers_message(rows, by="this edit", now="after this edit"):
    """Per function in `rows` (graded callers on other branches, as check.warn
    returns them): that `by` changed it, its definition line when the callers
    were written and `now`, what changed, and the callers by branch. The body
    of warn_message; premise team's notice uses it too (team.notice)."""
    lines = []
    for symbol, group in by_symbol(rows).items():
        f, branches = group[0], dict.fromkeys(g["branch"] for g in group)
        lines += [f"Premise: {by} changed {symbol}. Recorded edits on {len(branches)} other "
                  f"branch{'es' * (len(branches) != 1)}, not merged yet, call the version it replaced.",
                  f"  when those edits were written: {contract.header(f['was'] or '')}",
                  f"  {now + ':':<31}" + (contract.header(f["now"]) if f["now"] is not None else "(removed)")]
        changes = dict.fromkeys(c for g in group for c in g["changes"])
        if changes:
            lines.append(f"  {short(symbol)} {'; '.join(changes)}")
        for b in branches:
            mine = [g for g in group if g["branch"] == b]
            lines.append(f"  on branch {b}:")
            lines += [f"    {g['file']}" + ("" if g["name"].startswith("<") else f" ({g['name']})")
                      for g in {(g["file"], g["name"]): g for g in mine}.values()]
        lines.append("")
    return "\n".join(lines).rstrip()


def breaks_message(result, breaks):
    base, branch = result["base"], result["branch"]
    groups = by_symbol(breaks)
    lines = [f"Premise: {plural(len(groups), 'function')} changed on branch {branch} "
             f"{'is' if len(groups) == 1 else 'are'} called the old way by code that has since been merged into {base}."]
    if result["merges_cleanly"]:
        lines.append("Git merges the two branches without a conflict, so no other check reports this.")
    for symbol, group in groups.items():
        f = group[0]
        lines += ["", f"{symbol} no longer exists on {branch}" if f["new"] is None
                  else f"{symbol} on {branch} {'; '.join(f['changes'])}" if f["changes"]
                  else f"{symbol} on {branch}: {f['severity']} changed"]
        if f["new"] is not None and f["severity"] == "signature":
            lines += [f"  on {base}, as its callers were written: {contract.header(f['was'] or '')}",
                      f"  on {branch} now: {contract.header(f['new'])}"]
        lines.append(f"  callers on {base} written against the old version:")
        lines += [f"    {g['caller_file']}" + ("" if g["caller"].startswith("<") else f" ({g['caller']})") for g in group]
    sure = all(f["verdict"] == "broken" for f in breaks)
    lines += ["", (f"The callers listed above will be wrong once {branch} merges into {base}." if sure else
                   f"Re-check the callers listed above against the new version before {branch} merges into {base}.")
              + f" Bringing {base} into {branch} (git merge {base}) and then updating those callers, "
              "or keeping the old way of calling it working, resolves it."]
    return "\n".join(lines)


def stale_message(result, findings):
    base, branch = result["base"], result["branch"]
    lines = [f"Premise: {plural(len(findings), 'edit')} on branch {branch} "
             f"rest{'s' * (len(findings) == 1)} on code that has since changed on {base}."]
    if result["merges_cleanly"]:
        lines.append("Git merges the two branches without a conflict, so no other check reports this.")
    for symbol, group in by_symbol(findings).items():
        f = group[0]
        lines += ["", f"{symbol} no longer exists on {base}" if f["now"] is None
                  else f"{symbol} on {base} {'; '.join(f['changes'])}" if f.get("changes")
                  else f"{symbol} on {base}: {f['severity']} changed"]
        if f["now"] is not None and f["severity"] == "signature":
            lines += [f"  when the edits were written: {contract.header(f['rested_on'] or '')}",
                      f"  on {base} now:                 {contract.header(f['now'])}"]
        lines.append("  edits written against the old version:")
        for g in group:
            where = ", ".join(c for c in innermost(g["callers"] or []) if not c.startswith("<"))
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
