"""Experimental, PREMISE_LANGS: languages other than Python.

b adds a caller in a new file; main changes the function. A removed function is reported in every language; a changed
one is graded on argument count in TypeScript, Go and Rust only, and a call that still fits (an optional parameter) is
not reported as breaking, nor is a call to a function that only moved to another file."""
import pytest

from helpers import side

TS = "export function total(items: number[], rate: number): number {\n  return items.length * rate;\n}\n"
TS_CALL = 'import { total } from "./pricing";\n\nexport function refund(items: number[]): number {\n  return total(items, 0.2);\n}\n'
GO = "package pkg\n\nfunc Width(n int) int {\n\treturn n * 2\n}\n\nfunc Old(n int) int {\n\treturn n\n}\n"
GO_CALL = "package pkg\n\nfunc Report(n int) int {\n\treturn Width(n) + Old(n)\n}\n"
RS = "pub fn total(items: &[i32]) -> f64 {\n    items.len() as f64\n}\n"
JS = "export function total(items, rate) {\n  return items.length * rate;\n}\n"
JS_CALL = 'import { total } from "./pricing.js";\n\nexport function refund(items) {\n  return total(items, 0.2);\n}\n'
JAVA = "class Pricing {\n  static int total(int a) {\n    return a;\n  }\n\n  static int keep(int a) {\n    return a;\n  }\n}\n"

OTHER = [  # files, what b adds, what main writes, findings graded broken with the flag on
    pytest.param({"src/pricing.ts": TS}, [("src/refunds.ts", TS_CALL)],
                 [("src/pricing.ts", TS.replace("rate: number)", "rate: number, currency: string)"))], [("src/pricing.ts#total", "broken")], id="ts"),
    pytest.param({"src/pricing.ts": TS}, [("src/refunds.ts", TS_CALL)],
                 [("src/pricing.ts", TS.replace("rate: number)", "rate: number, currency?: string)"))], [], id="ts-optional"),
    pytest.param({"pkg/width.go": GO}, [("pkg/report.go", GO_CALL)], [("pkg/width.go", GO.split("func Old")[0].replace("(n int)", "(n, m int)"))],
                 [("pkg/width.go#Old", "broken"), ("pkg/width.go#Width", "broken")], id="go"),
    pytest.param({"src/pricing.rs": RS}, [("src/refunds.rs", "pub fn refund(items: &[i32]) -> f64 {\n    pricing::total(items)\n}\n")],
                 [("src/pricing.rs", RS.replace("items: &[i32])", "items: &[i32], rate: f64)"))], [("src/pricing.rs#total", "broken")], id="rust"),
    pytest.param({"pkg/width.go": GO}, [("pkg/report.go", GO_CALL)],  # Old moves to another file of the package: still there
                 [("pkg/width.go", GO.split("func Old")[0]), ("pkg/old.go", "package pkg\n\nfunc Old(n int) int {\n\treturn n\n}\n")], [], id="go-moved"),
    pytest.param({"pricing.js": JS}, [("refunds.js", JS_CALL)], [("pricing.js", JS.replace("(items, rate)", "(items, rate, currency)"))], [],
                 id="js-changed"),
    pytest.param({"pricing.js": JS + "\nexport function keep() {\n  return 1;\n}\n"}, [("refunds.js", JS_CALL)],
                 [("pricing.js", "export function keep() {\n  return 1;\n}\n")], [("pricing.js#total", "broken")], id="js-removed"),
    pytest.param({"Pricing.java": JAVA}, [("Refunds.java", "class Refunds {\n  int refund(int a) {\n    return Pricing.total(a);\n  }\n}\n")],
                 [("Pricing.java", JAVA.split("  static int total")[0] + "  static int keep" + JAVA.split("  static int keep")[1])],
                 [("Pricing.java#Pricing.total", "broken")], id="java-removed"),
]


@pytest.mark.parametrize("files, adds, writes, want", OTHER)
def test_flag_off_records_nothing(from_git, monkeypatch, request, files, adds, writes, want):
    monkeypatch.delenv("PREMISE_LANGS", raising=False)
    assert from_git("off-" + request.node.callspec.id, files, side(*adds), side(*writes)) == (0, [])


@pytest.mark.parametrize("files, adds, writes, want", OTHER)
def test_flag_on(from_git, monkeypatch, request, files, adds, writes, want):
    monkeypatch.setenv("PREMISE_LANGS", "1")
    assert from_git("on-" + request.node.callspec.id, files, side(*adds), side(*writes)) == (1 if want else 0, want)


def test_through_live_sessions(race, monkeypatch):
    """The same through the hooks of two live sessions (b writes the caller, a edits the function), not from git."""
    monkeypatch.setenv("PREMISE_LANGS", "1")
    got = race("langs-live", {"src/pricing.ts": TS}, lambda b: b.write("src/refunds.ts", TS_CALL),
               lambda a: a.edit("src/pricing.ts", "rate: number)", "rate: number, currency: string)"), full=True)
    assert got == [("src/pricing.ts#total", "broken", ["now takes 3 arguments where a call passes 2"])], got
