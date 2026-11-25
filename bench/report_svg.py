"""Regenerate site/media/docs/report-stale.svg and report-fixed.svg: the `premise check`
report on branch b of the demo, before and after agent b fixes its callers (scenes 2 and 4
of `premise demo`), exported by Rich at 124 columns, the width of the earlier images with the site's colours.
Run from the repo root: PYTHONPATH=$PWD .venv/bin/python <this file>"""
import io
import os
import re
import sys
import tempfile
from pathlib import Path

from rich.console import Console
from rich.terminal_theme import TerminalTheme

from premise import check, demo, report

# ANSI colours mapped to the graph page's palette (frame #191a1c, ok/bad/warn, lanes).
THEME = TerminalTheme(
    (0x19, 0x1a, 0x1c), (0xbc, 0xbe, 0xc4),
    [(0x19, 0x1a, 0x1c), (0xf5, 0x7e, 0x84), (0x6d, 0xb0, 0x83), (0xd5, 0x96, 0x37),
     (0x56, 0xa8, 0xf5), (0xc7, 0x7d, 0xbb), (0x56, 0xa8, 0xf5), (0xbc, 0xbe, 0xc4)],
    [(0x73, 0x76, 0x7c), (0xf5, 0x7e, 0x84), (0x6d, 0xb0, 0x83), (0xd5, 0x96, 0x37),
     (0x56, 0xa8, 0xf5), (0xc7, 0x7d, 0xbb), (0x56, 0xa8, 0xf5), (0xdf, 0xe1, 0xe5)],
)


def svg(result, out):
    con = Console(record=True, width=124, file=io.StringIO(), force_terminal=True, color_system="truecolor")
    con.print(report.render(result))
    text = con.export_svg(title="premise", theme=THEME)
    # no fake window buttons: drop Rich's three coloured circles
    text, n = re.subn(r'\s*<g transform="translate\(26,22\)">\s*(<circle [^>]*/>\s*){3}</g>', "", text)
    assert n == 1
    Path(out).write_text(text)


paths = demo.build(Path(tempfile.mkdtemp(prefix="premise-demo-")) / "run")
os.environ["PREMISE_STORE"] = str(paths["store"])
docs = Path(sys.argv[1] if len(sys.argv) > 1 else "site/media/docs")
svg(check.check(paths["b"]), docs / "report-stale.svg")
demo.resolve(paths)
svg(check.check(paths["b"]), docs / "report-fixed.svg")
