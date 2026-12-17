"""The committed example stores (examples/*.rl) and their JSON copies for the graph page (site/graph-data/).

Every example store, demo.rl included, matches its scenario replayed through the recorder again, times and commit ids
aside, and its JSON copy matches a re-export of the store, with what the fresh run told the agent."""
import json
import runpy

import pytest

from premise import recorder

from helpers import ROOT

EX = runpy.run_path(str(ROOT / "examples" / "build.py"))
EXPORTER = runpy.run_path(str(ROOT / "site" / "graph_export.py"))
REGEN = "run PYTHONPATH=$PWD uv run python examples/build.py"
RELATE_CLI = EX["relate_cli"]()


def without_binds(lines):
    """A store's canon() lines without what PREMISE_BIND=cypher adds (recorder.TAKES, recorder.MADE): the example stores
    are built with the flag off, and with it on the rest of a fresh build must still match them."""
    if not recorder.bind():
        return lines
    out = []
    for line in lines:
        x = json.loads(line)
        if x[0] == "node" and set(x[1]) & {"Param", "Call"} or x[0] == "rel" and x[1] in ("PARAM", "TAKES", "MAKES", "TO", "PASSES"):
            continue
        if x[0] == "node" and "SymbolVersion" in x[1]:
            x[2] = {k: v for k, v in x[2].items() if k not in ("takes", "first", "vararg", "varkw")}
        out.append(json.dumps(x, sort_keys=True))
    return sorted(out)


def test_graph_page_version_stamp():
    """The page loads graph.js?v=<hash of the script and the data>, so a browser never pairs new HTML with an old cached
    script or old data. Run site/graph_export.py after any change to them."""
    assert EXPORTER["stamped"]() == (EXPORTER["version"](),) * 2, \
        f"graph.html and graph.js carry version {EXPORTER['stamped']()}, the files are {EXPORTER['version']()}: " \
        "run uv run python site/graph_export.py"


def test_examples_index():
    assert EX["json_path"]("index").read_text() == EX["index"](), f"site/graph-data/index.json is out of date: {REGEN}"
    assert sorted(p.name for p in (ROOT / "examples").glob("*.rl")) == sorted(EX["store_path"](e["name"]).name for e in EX["EXAMPLES"])


@pytest.mark.parametrize("ex", EX["EXAMPLES"], ids=[e["name"] for e in EX["EXAMPLES"]])
def test_example_matches_a_fresh_build(ex, tmp_path, monkeypatch):
    # examples/build.py sets these itself; monkeypatch puts them back afterwards.
    monkeypatch.setenv("PREMISE_STORE", str(tmp_path / "store"))
    monkeypatch.delenv("PREMISE_TEAM", raising=False)
    store = EX["store_path"](ex["name"])
    if ex.get("cli") and not RELATE_CLI:  # CI has the relate-db package but not the CLI that serves and pushes
        # Only check that its JSON copy matches the store, with what the agent was told taken from that copy.
        told = EX["committed_told"](ex["name"])
    else:
        fresh, told = EX["record"](ex, tmp_path / f"example-{ex['name']}")
        assert without_binds(EX["canon"](fresh)) == EX["canon"](store), f"{store.relative_to(ROOT)} differs from a fresh build: {REGEN}"
    assert EX["json_path"](ex["name"]).read_text() == EXPORTER["export"](ex, store, told), \
        f"site/graph-data/{ex['name']}.json differs from {store.relative_to(ROOT)}: {REGEN}"
