"""`premise check --tests`: tests that pass on each side and fail only in the code git produces by merging them."""
import shlex
import sys

from premise import check, demo
from premise.tests import message


def git(repo, *steps):
    for a in steps:
        assert demo.git(*a, cwd=repo).returncode == 0, a


def test_body_only_change_found_only_by_a_test(tmp_path, monkeypatch):
    """A body-only change on main, a new caller and its test on the branch: found only by the test."""
    repo = tmp_path / "repo"
    (repo / "shop").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "shop" / "__init__.py").write_text("")
    (repo / "shop" / "price.py").write_text("def total(items):\n    return sum(items)\n")
    (repo / "tests" / "test_price.py").write_text("from shop.price import total\n\n\ndef test_total():\n    assert total([1, 2]) > 0\n")
    git(repo, ["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "start"], ["checkout", "-qb", "task"])
    (repo / "shop" / "cart.py").write_text("from shop.price import total\n\n\ndef receipt(items):\n    return f'{total(items):.2f}'\n")
    (repo / "tests" / "test_cart.py").write_text(
        "from shop.cart import receipt\n\n\ndef test_receipt():\n    assert receipt([1.5, 2]) == '3.50'\n\n\ndef test_other():\n    assert True\n")
    # A test method that a test class inherits from a suite in a file pytest does not collect.
    (repo / "tests" / "suite.py").write_text(
        "from shop.cart import receipt\n\n\nclass Suite:\n    def test_suite_receipt(self):\n        assert receipt([1.5, 2]) == '3.50'\n")
    (repo / "tests" / "test_suite.py").write_text("from suite import Suite\n\n\nclass TestSuite(Suite):\n    pass\n")
    git(repo, ["add", "-A"], ["commit", "-qm", "receipt"], ["checkout", "-q", "main"])
    # now in cents, through a nested def
    (repo / "shop" / "price.py").write_text("def total(items):\n    def cents(x):\n        return round(x * 100)\n    return cents(sum(items))\n")
    git(repo, ["commit", "-qam", "cents"], ["checkout", "-q", "task"])
    monkeypatch.setenv("PREMISE_STORE", str(tmp_path / "store"))
    command = f"{shlex.quote(sys.executable)} -m pytest"
    r = check.check(repo, tests=command, tell=True)
    assert not r["findings"] and not r["breaks"], "nothing here is visible without running a test"
    t = r["tests"]
    assert t["ran"] == 2 and [f["id"] for f in t["failed"]] == [
        "tests/test_cart.py::test_receipt", "tests/test_suite.py::TestSuite::test_suite_receipt"], t
    f = t["failed"][0]
    assert f["only_merged"] and {"symbol": "shop/price.py#total", "side": ["base"], "through": ["receipt"]}.items() <= f["reaches"][1].items(), f
    assert t["untold"] and "test_receipt" in message(r, t["untold"])
    assert not check.check(repo, tests=command, tell=True)["tests"]["untold"], "told once"
    (repo / "shop" / "cart.py").write_text("from shop.price import total\n\n\ndef receipt(items):\n    return f'{total(items) / 100:.2f}'\n")
    assert demo.git("merge", "-q", "--no-edit", "main", cwd=repo).returncode == 0
    assert not check.check(repo, tests=command)["tests"]["failed"], "fixed after merging main and updating receipt"
