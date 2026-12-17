"""Shared source texts and helpers for the tests. Fixtures that touch the environment are in conftest.py."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from premise import demo

ROOT = Path(__file__).resolve().parent.parent
PRICING = "def total(items, tax_rate):\n    \"\"\"Sum with tax.\"\"\"\n    return sum(items) * (1 + tax_rate)\n\n\ndef fmt(x):\n    return str(x)\n"
CALLER = "from pricing import total\n\n\ndef refund(items):\n    return -total(items, 0.2)\n"
BASE = {"pricing.py": PRICING}
SIG = ("def total(items, tax_rate):", "def total(items, *, tax_rate):")
NEW = ("def total(items, tax_rate):", "def total(items, tax_rate, currency):")
CLASSIFY = "class LowConfidence(Exception):\n    pass\n\n\ndef classify(doc):\n    if doc < 0.6:\n        raise LowConfidence(doc)\n    return 'ok'\n"
# checkout() calls total() a few lines below its docstring, so two branches can edit it without a conflict.
SHOP = ("from pricing import total\n\n\ndef checkout(items):\n    \"\"\"Charge for items.\"\"\"\n    count = len(items)\n"
        "    log = [count]\n    due = total(items, 0.2)\n    return due\n")
ONCE = ('"""Charge for items."""', '"""Charge for items, once."""')
ADDS_CALL = ('"""Charge for items."""', '"""Charge for items."""\n    fee = total([1], 0.1)')
SAME_LINE = ("total(items, 0.2)", "total(items, 0.25)")


def sessions(repo, store, names="ba"):
    """One recorded session per name, each in its own worktree on a branch of that name, in that order."""
    return tuple(demo.Session(demo.worktree(repo, x), f"s-{x}", store) for x in names)


def b_writes_caller(b):
    b.read("pricing.py")
    b.write("refunds.py", CALLER)


def edits(*pairs):
    """A session step that reads pricing.py and makes each (old, new) edit to it."""
    def run(a):
        a.read("pricing.py")
        for old, new in pairs:
            a.edit("pricing.py", old, new)
    return run


def warned(res):
    """What the PostToolUse hook told the agent right after an edit ("" when nothing)."""
    out = res[1].stdout
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out.strip() else ""


def side(*ops):
    """A change to one checkout: ("mv", old, new) renames a file with git; (path, text) writes one."""
    def run(at):
        for op in ops:
            dest = at / (op[2] if op[0] == "mv" else op[0])
            dest.parent.mkdir(parents=True, exist_ok=True)
            if op[0] == "mv":
                assert demo.git("mv", op[1], op[2], cwd=at).returncode == 0
            else:
                dest.write_text(op[1])
    return run


def premise(*args, cwd, env=None, **kw):
    """`python -m premise <args>` in `cwd`, with this checkout's package first on the path."""
    env = {**(os.environ if env is None else env), "PYTHONPATH": str(ROOT)}
    return subprocess.run([sys.executable, "-m", "premise", *args], cwd=cwd, env=env, capture_output=True, text=True, **kw)


def without_premise_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("PREMISE_")}


def questions():
    """The saved questions of premise/questions.cypher: {name: (query, the parameters it documents)}."""
    out = {}
    for block in re.split(r"(?m)^// ## ", (ROOT / "premise" / "questions.cypher").read_text())[1:]:
        out[block.split("\n", 1)[0]] = ("// ## " + block, json.loads(re.search(r"(?m)^// Parameters: (\{.*?\})", block)[1]))
    return out
