"""`premise check --from-git`: the record rebuilt from git's diff, as a CI runner sees a pull request.

The table holds false reports found by a scan of open pull requests (2026-12-11), where only git's merge shows whether
a call still fits, and the same shapes where it really does not, which must stay flagged. A `want` that is an int
compares the exit code only."""
import json
import os
import sys

import pytest

from premise import demo, recorder

from helpers import premise, side, without_premise_env

TESTS = ("def helper(x):\n    return x\n\n\ndef test_helper():\n    assert helper(1) == 1\n\n\n"
         + "".join(f"def test_n{i}():\n    assert {i} + 1 == {i + 1}\n\n\n" for i in range(8)))
TWICE = "def test_helper_twice():\n    assert helper(helper(2)) == 2\n"
LIB = "def f(x):\n    return x\n\n\n" + "".join(f"def g{i}():\n    return {i}\n\n\n" for i in range(8))
PROTO = ("from typing import Protocol, overload\n\n\nclass SupportsGet(Protocol):\n    @overload\n"
         "    def get(self, key: str) -> object: ...\n\n    @overload\n    def get(self, key: str, default: object) -> object: ...\n")
STORE = ("from typing import overload\n\n\nclass Store:\n    @overload\n    def get(self, key: str) -> object: ...\n\n"
         "    @overload\n    def get(self, key: str, default: object) -> object: ...\n\n"
         "    def get(self, key, default=None):\n        return default\n")
CB = ("class Recording:\n    def __init__(self):\n        self.seen = []\n\n\nclass Mixin:\n    pass\n\n\n"
      "class Auto(Recording):\n    def on(self):\n        return 1\n")
IDX = "def _safe_indexing(x, i):\n    return x[i]\n"
USE_IDX = side(("use.py", "from idx import _safe_indexing\n\n\ndef first(x):\n    return _safe_indexing(x, 0)\n"))
LOAD = "def load(path, mode):\n    if not path:\n        raise ValueError(path)\n    return open(path, mode)\n"
HELP = "def gen(x):\n    return x\n\n\n" + "".join(f"def h{i}():\n    return {i}\n\n\n" for i in range(8))
USES = "from tests.rl.conftest import gen\n\n\n" + "".join(f"def test_n{i}():\n    assert gen({i}) == {i}\n\n\n" for i in range(8))
NOTE = "def note(source, *, tags, sealed):\n    \"\"\"A note.\"\"\"\n" + "".join(f"    v{i} = {i}\n" for i in range(6)) + "    return source\n"
LAYOUT = "class RangeLayout:\n    pass\n\n\nclass HeadLayout:\n    pass\n"
PARAM = ("import pytest\n\nfrom layout import HeadLayout, RangeLayout\n\n\n"
         "@pytest.mark.parametrize('cls', [RangeLayout, HeadLayout])\ndef test_a(cls):\n    assert cls\n\n\n"
         + "".join(f"def test_n{i}():\n    assert {i} + 1 == {i + 1}\n\n\n" for i in range(8)))
NEW_TEST = "@pytest.mark.parametrize('cls', [RangeLayout])\ndef test_b(cls):\n    assert cls\n"
DROP_RANGE = side(("layout.py", LAYOUT.split("\n\n\n")[1]),
                  ("test_l.py", PARAM.replace("HeadLayout, RangeLayout", "HeadLayout").replace("[RangeLayout, HeadLayout]", "[HeadLayout]")))
TRY = "\n\ntry:\n    from layout import RangeLayout\nexcept ImportError:\n    RangeLayout = None\n"
STAR = PARAM.replace("import pytest\n", "import pytest\n\nfrom helpers import *\n")
FUT = "from __future__ import annotations\n\n" + PARAM
STREAM = "class Streaming:\n    def start(self, raw):\n        return raw\n\n    def get(self, key):\n        return key\n"
NEW_START = side(("stream.py", STREAM.replace("start(self, raw)", "start(self, raw, body)")))
TURNS = ("class Turns:\n    def hook(self, exc, data):\n        return data\n\n\n"
         "def run(x):\n    t = Turns()\n" + "".join(f"    v{i} = {i}\n" for i in range(8)) + "    return t.hook(x, {})\n")
MAIN_RUN = side(("turns.py", TURNS.replace("    return t.hook", "    v9 = 9\n    return t.hook")))
RENAMED = TURNS.replace("class Turns:", "class Failed:").replace("t = Turns()", "t = Failed()")
FNS = {n: f"def {n}(x):\n    \"\"\"{n} of x.\"\"\"\n    y = x * 2\n    return y + {i}\n" for i, n in enumerate(("price", "rate", "fee"))}
UTIL = "\n\n".join(FNS.values())
UTIL_SHOP = "from util import price\n\n\ndef total(x):\n    return price(x)\n"
APP = "from engine import Engine\n\nENGINE = Engine()\n" + "".join(f"VALUE_{i} = {i} * 2 + 1\n" for i in range(600))
ENGINE = "class Engine:\n    pass\n\n\nclass Other:\n    pass\n"
NO_ENGINE = side(("engine.py", "class Other:\n    pass\n"), ("app.py", APP.replace("from engine import Engine\n\nENGINE = Engine()\n", "")))


def split_util(price):
    """Main splits util.py into three files (no rename git can see) and changes the caller's import."""
    split = side(*[(f"{n}s.py", price if n == "price" else FNS[n]) for n in FNS],
                 ("shop.py", UTIL_SHOP.replace("from util import", "from prices import")))

    def run(at):
        split(at)
        (at / "util.py").unlink()
    return run


def final_test(body):
    return side(("test_s.py", f"from typing import Final\n\nfrom stream import Streaming\n\n\ndef test_s():\n{body}"))


CASES = [
    # 1. Main moves the test file; b edits a test, adds an import and adds a test that calls helper(). Git's merge puts
    # b's edits in the moved file, next to helper(): nothing was removed (vllm #73292, #57336, #72699, #72273).
    pytest.param({"tests/t.py": TESTS}, side(("tests/t.py", "import os\n\n" + TESTS.replace("helper(1) == 1", "helper(3) == 3") + TWICE)),
                 side(("mv", "tests/t.py", "tests/unit/t.py")), (0, []), id="vllm-73292-renamed-file"),
    # Still flagged: main moves the file and removes helper() (b's new test calls it in the moved file), and main moves
    # a module that b's new file imports by its old name.
    pytest.param({"tests/t.py": TESTS}, side(("tests/t.py", TESTS + TWICE)),
                 side(("mv", "tests/t.py", "tests/unit/t.py"), ("tests/unit/t.py", TESTS.split("\n\n\n", 2)[2])),
                 (1, [("tests/t.py#helper", "broken")]), id="renamed-file-helper-removed"),
    pytest.param({"pkg/__init__.py": "", "pkg/lib.py": LIB}, side(("pkg/use.py", "from pkg.lib import f\n\n\ndef use():\n    return f(1)\n")),
                 side(("mv", "pkg/lib.py", "pkg/core.py")), (1, [("pkg/lib.py#f", "broken")]), id="renamed-module"),
    # 2. Two @overload stubs of one name in a Protocol, the file the same at the fork and on main: no finding (litellm
    # #51413, #55816). Still flagged: an overloaded method whose parameters main really changed.
    pytest.param({"proto.py": PROTO, "other.py": "def other():\n    return 1\n"},
                 side(("use.py", "from proto import SupportsGet\n\n\ndef read(m: SupportsGet):\n    return m.get('k', None)\n")),
                 side(("other.py", "def other():\n    return 2\n")), (0, []), id="litellm-51413-overloads"),
    pytest.param({"store.py": STORE}, side(("use.py", "from store import Store\n\n\ndef read(s: Store):\n    return s.get('k', 1)\n")),
                 side(("store.py", STORE.replace("key: str, default: object", "key: bytes").replace("key, default=None", "key")
                       .replace("return default", "return None"))), (1, [("store.py#Store.get", "broken")]), id="overloads-changed"),
    # 3. Still flagged: a class whose own __init__ lost a parameter b passes. (The class without an __init__ of its own
    # is test_class_bases_changed below.)
    pytest.param({"cart.py": "class Cart:\n    def __init__(self, items, owner):\n        self.items = items\n"},
                 side(("use.py", "from cart import Cart\n\n\ndef make():\n    return Cart([], owner=1)\n")),
                 side(("cart.py", "class Cart:\n    def __init__(self, items):\n        self.items = items\n")),
                 (1, [("cart.py#Cart", "broken")]), id="class-init-lost-param"),
    # 4. Main renames a function and keeps the old name bound to it (scikit-learn #35475): graded against the function
    # the name holds. Still flagged: the same rename without the old name, and with it when the function lost a parameter.
    pytest.param({"idx.py": IDX}, USE_IDX, side(("idx.py", "def safe_indexing(x, i):\n    return x[i]\n\n\n_safe_indexing = safe_indexing\n")),
                 (0, []), id="scikit-learn-35475-alias-kept"),
    pytest.param({"idx.py": IDX}, USE_IDX, side(("idx.py", "def safe_indexing(x, i):\n    return x[i]\n")),
                 (1, [("idx.py#_safe_indexing", "broken")]), id="alias-dropped"),
    pytest.param({"idx.py": IDX}, USE_IDX, side(("idx.py", "def safe_indexing(x):\n    return x[0]\n\n\n_safe_indexing = safe_indexing\n")),
                 (1, [("idx.py#_safe_indexing", "broken")]), id="alias-kept-param-lost"),
    # 6. Main moves a test directory and updates the test file's import of its conftest helpers; b adds a test that
    # calls one. Git's merge puts b's test in the moved file, which imports the helper from its new path: nothing was
    # removed (vllm #72465 with #68642). Still flagged above: a new file that imports a moved module by its old name.
    pytest.param({"tests/__init__.py": "", "tests/rl/__init__.py": "", "tests/rl/conftest.py": HELP, "tests/rl/test_a.py": USES},
                 side(("tests/rl/test_a.py", USES + "def test_more():\n    assert gen(9) == 9\n")),
                 side(("mv", "tests/rl", "tests/e2e/rl"), ("tests/e2e/rl/test_a.py", USES.replace("tests.rl.conftest", "tests.e2e.rl.conftest"))),
                 (0, []), id="vllm-72465-moved-conftest"),
    # 7. b adds a recursive call inside a function it edits; main adds a required keyword-only parameter to that
    # function in its header, far from b's lines. Git merges both; the recursive call lacks the parameter (pydantic-ai
    # #16267 with #14712). Still flagged after the merge, not graded as b's own edit that calls nothing.
    pytest.param({"framing.py": NOTE},
                 side(("framing.py", NOTE.replace("    return source\n", "    if tags:\n        return note(source, tags=[], sealed=sealed)\n    return source\n"))),
                 side(("framing.py", NOTE.replace("tags, sealed):", "tags, sealed, voiced):"))), (1, [("framing.py#note", "broken")]),
                 id="pydantic-ai-16267-recursive-call"),
    # 8. Not flagged: main keeps the name bound in that file under a try (a conditional import); the file has a star
    # import; b's new line names the class only in annotations, which `from __future__ import annotations` leaves
    # unevaluated. (Flagged: test_removed_class_named_as_a_value below.)
    pytest.param({"layout.py": LAYOUT, "test_l.py": PARAM}, side(("test_l.py", PARAM + NEW_TEST)),
                 side(("test_l.py", PARAM.replace("from layout import HeadLayout, RangeLayout", "from layout import HeadLayout" + TRY))),
                 (0, []), id="removed-class-bound-under-try"),
    pytest.param({"layout.py": LAYOUT, "test_l.py": STAR, "helpers.py": "X = 1\n"}, side(("test_l.py", STAR + NEW_TEST)),
                 side(("layout.py", LAYOUT.split("\n\n\n")[1]),
                      ("test_l.py", STAR.replace("HeadLayout, RangeLayout", "HeadLayout").replace("[RangeLayout, HeadLayout]", "[HeadLayout]"))),
                 (0, []), id="removed-class-star-import"),
    pytest.param({"layout.py": LAYOUT, "test_l.py": FUT}, side(("test_l.py", FUT + "def make(x: RangeLayout) -> RangeLayout:\n    return x\n")),
                 side(("layout.py", LAYOUT.split("\n\n\n")[1]),
                      ("test_l.py", FUT.replace("HeadLayout, RangeLayout", "HeadLayout").replace("[RangeLayout, HeadLayout]", "[HeadLayout]"))),
                 (0, []), id="removed-class-annotation-only"),
    # 9. Main adds a required parameter to a method; b adds a test that calls it on a local variable annotated `Final`
    # (or with the class in a string) and assigned from the class, in the test itself and in a function nested in it
    # (litellm #50719 with #45907 and #50223).
    *(pytest.param({"stream.py": STREAM}, final_test(body), NEW_START, (1, [("stream.py#Streaming.start", "broken")]), id=f"litellm-50719-{name}")
      for name, body in (("final-local", "    s: Final = Streaming()\n    s.start('x')\n"),
                         ("final-local-nested", "    s: Final = Streaming()\n\n    def turn():\n        return s.start('x')\n\n    turn()\n"),
                         ("string-annotation", "    s: 'Streaming' = Streaming()\n    s.start('x')\n"))),
    # Not flagged: `.get` on a dict and a method on what a function returns, both annotated `Final`, while main changes
    # Streaming.get; and a call that passes the new parameter.
    pytest.param({"stream.py": STREAM},
                 side(("test_s.py", "from typing import Final\n\nfrom stream import Streaming\n\n\ndef make():\n    return Streaming()\n\n\n"
                       "def test_s():\n    d: Final = dict()\n    m: Final = make()\n    return d.get('k'), m.get('k')\n")),
                 side(("stream.py", STREAM.replace("get(self, key)", "get(self, key, default)"))), (0, []), id="final-dict-and-returned"),
    pytest.param({"stream.py": STREAM}, final_test("    s: Final = Streaming()\n    s.start('x', body=None)\n"), NEW_START, (0, []),
                 id="final-call-fits"),
    # 10. b renames a class (its method keeps its parameters) and updates the line in run() that makes one; main changes
    # run() elsewhere, so main's run() still calls the method on the old class. Git's merge has b's line: the call
    # reaches the renamed class's method and fits (litellm #50719 renames _RefusedTurns; #45907 and #50223 edit the
    # caller). Still flagged: the same rename where the renamed class's method also lost the parameter the call passes.
    pytest.param({"turns.py": TURNS}, side(("turns.py", RENAMED)), MAIN_RUN, (0, []), id="litellm-50719-renamed-class"),
    pytest.param({"turns.py": TURNS}, side(("turns.py", RENAMED.replace("hook(self, exc, data)", "hook(self, data)"))), MAIN_RUN, 1,
                 id="renamed-class-method-changed"),
    # 11. Main splits util.py into three files and changes the caller's import; b adds a call to price() with the same
    # arguments. The merged call reaches prices.py#price and fits (litellm #57394 with #57961). Still flagged: the same
    # split where price() also gains a required parameter.
    *(pytest.param({"util.py": UTIL, "shop.py": UTIL_SHOP}, side(("shop.py", UTIL_SHOP + "\n\ndef tax(x):\n    return price(x) / 10\n")),
                   split_util(price), want, id=name)
      for name, price, want in (("litellm-57394-split-file", FNS["price"], 0),
                                ("split-file-changed", FNS["price"].replace("price(x)", "price(x, cur)"), 1))),
    # 12. Module code longer than the recorder keeps (TEXT_CAP) makes an Engine at its top; main removes the class and
    # that line; b adds a line at the end of the module. The merged module no longer calls Engine (litellm #50495 with
    # #46730). Still flagged: b's added line itself makes an Engine.
    *(pytest.param({"engine.py": ENGINE, "app.py": APP}, side(("app.py", APP + line)), NO_ENGINE, want, id=name)
      for name, line, want in (("litellm-50495-long-module", "LAST = 1\n", 0), ("long-module-call", "LAST = Engine()\n", 1))),
]


@pytest.mark.parametrize("files, on_b, on_main, want", CASES)
def test_open_pr_shapes(from_git, request, files, on_b, on_main, want):
    got = from_git(request.node.callspec.id, files, on_b, on_main)
    assert (got[0] if isinstance(want, int) else got) == want, got


def report_text(at):
    """The text report of `premise check --from-git --base main` in `at`."""
    return premise("check", "--from-git", "--base", "main", cwd=at, env={**os.environ, "COLUMNS": "200"}).stdout


def test_from_git_on_a_clone(built, tmp_path):
    """`premise check --from-git` on a clone with no recorded sessions, as a CI runner sees a pull request: git merges the
    branch without a conflict, the check rebuilds the record from the diff and exits 1."""
    paths = built("fromgit")
    runner = tmp_path / "fromgit" / "runner"
    for args, at in ((["clone", "-q", str(paths["repo"]), str(runner)], tmp_path), (["fetch", "-q", str(paths["repo"]), "b:b"], runner),
                     (["checkout", "-q", "b"], runner)):
        assert demo.git(*args, cwd=at).returncode == 0, args
    res = premise("check", "--from-git", "--base", "origin/main", "--json", cwd=runner, env=without_premise_env())
    found = json.loads(res.stdout)
    assert res.returncode == 1 and sorted(f["file"] for f in found["findings"]) == ["cpu.py", "test_cpu.py", "width_log.py"], res
    assert demo.git("merge", "--no-commit", "origin/main", cwd=runner).returncode == 0   # and git sees no conflict


def test_class_bases_changed(from_git, tmp_path):
    """3. A class without an __init__ of its own whose bases main changed: Premise cannot read how it is called, so it
    does not fail (scikit-learn #35466), and the report says so, not that the calls fit."""
    assert from_git("open-pr-class-bases", {"cb.py": CB},
                    side(("test_cb.py", "from cb import Auto\n\n\ndef test_auto():\n    assert Auto().on() == 1\n")),
                    side(("cb.py", CB.replace("class Auto(Recording):", "class Auto(Mixin, Recording):")))) == (0, [])
    text = report_text(tmp_path / "open-pr-class-bases" / "wt-b")
    assert "Premise could not read whether the calls fit" in text and "the class has no __init__ of its own" in text \
        and "Check those calls by hand" in text and "still fit" not in text and "Nothing in the calls" not in text, text


def test_caller_that_does_not_parse(from_git, tmp_path):
    """5. A caller whose stored source does not parse (here: cut at the stored-text limit inside a string, so it fails
    under every Python version): its calls were not read, so the report says Premise could not read them, never that
    they fit. Main removes a parameter, and what it returns and raises changes (contract.verdict names that part)."""
    long = "from lib import load\n\n\ndef run():\n    note = \"" + "x" * (recorder.FUNCTION_CAP + 100) + "\"\n    return load('x.txt', 'r')\n"
    assert from_git("open-pr-caller-unread", {"lib.py": LOAD}, side(("app.py", long)),
                    side(("lib.py", LOAD.replace("path, mode", "path").replace(", mode)", ")").replace("raise ValueError(path)", "return None")))) \
        == (0, [])
    text = report_text(tmp_path / "open-pr-caller-unread" / "wt-b")
    assert "Premise could not read whether the calls fit" in text and "the code that calls it does not parse under Python " \
        f"{sys.version_info[0]}.{sys.version_info[1]}" in text and "still fit" not in text, text


def test_removed_class_named_as_a_value(from_git, tmp_path):
    """8. Main deletes a class and its import in a test file; b adds a test whose parametrize list names the class, a
    value and not a call. Git merges both; the merged test file names something it neither defines nor imports:
    NameError when pytest imports it (vllm #71722 with #72111)."""
    assert from_git("open-pr-removed-class-value", {"layout.py": LAYOUT, "test_l.py": PARAM}, side(("test_l.py", PARAM + NEW_TEST)),
                    DROP_RANGE) == (1, [("test_l.py#RangeLayout", "broken")])
    text = report_text(tmp_path / "open-pr-removed-class-value" / "wt-b")
    assert "RangeLayout() in test_l.py was removed on main" in text and "test_b()" in text, text
