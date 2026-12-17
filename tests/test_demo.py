"""The demo's race (premise.demo.build, modelled on vllm #65542 and #63711): what each agent is told, and the fix."""
import json
import subprocess
import sys

from premise import check, demo, report, watch

STALE = {"sess-b_03", "sess-b_04", "sess-b_05"}  # the three callers that still pass input_dtype


def test_scripted_race(built):
    """bench/race.py's pass condition: git merges B and the control C without a conflict, the merged code is broken,
    the three stale callers on B are flagged as signature changes, and C is clean."""
    paths = built("race")
    b, c = check.check(paths["b"]), check.check(paths["c"])
    merges = {x: demo.git("merge", "--no-edit", x, cwd=paths["repo"]).returncode for x in ("b", "c")}
    assert merges == {"b": 0, "c": 0}
    broken = subprocess.run([sys.executable, "-c", "import width_log; width_log.log_width({'weights': [1.0], 'scale': 0.5, 'bits': 8})"],
                            cwd=paths["repo"], capture_output=True, text=True)
    assert broken.returncode != 0 and "input_dtype" in broken.stderr, broken.stderr
    assert {f["edit"] for f in b["findings"]} == STALE
    assert all(f["severity"] == "signature" for f in b["findings"])
    assert not c["findings"]


def test_told_once_and_merge_is_not_a_fix(built):
    """Told once, and a merge alone is not a fix: after B merges main without touching its callers, the three edits stay
    open. Then B rewrites one caller in place without merging: that edit is the fix, and is not itself flagged."""
    paths = built("tell")
    # The demo's first scene: A was warned at its edit, before anything landed, about B's three callers.
    assert all(f"{f} (" in paths["warned"] for f in ("cpu.py", "width_log.py", "test_cpu.py")), paths["warned"]
    b = demo.Session(paths["b"], "sess-b", paths["store"])
    reason = json.loads(b.stop()[1].stdout)["reason"]
    assert "kernels.py#convert_weights on main no longer takes `input_dtype`" in reason, reason
    assert "warmup.py (warm_up, through log_width)" in reason, reason
    assert b.stop()[1].stdout == ""                                   # not repeated
    assert demo.git("merge", "--no-edit", "main", cwd=paths["b"]).returncode == 0
    r = check.check(paths["b"])
    assert len(r["findings"]) == 3 and r["breaking"] == 3, r["findings"]
    ev = report.evidence(r)
    assert ev[1].plain.endswith(" of kernels.py#convert_weights <-RESTS_ON-"), ev
    assert ev[2].plain == "    ToolCall sess-b_03 (branch b, cpu.py serve_on_cpu())", ev

    b.n = 7  # continue the recorded session's tool-call numbering
    b.edit("width_log.py", ', input_dtype="bf16")', ")")
    r = check.check(paths["b"])
    assert sorted(f["file"] for f in r["findings"]) == ["cpu.py", "test_cpu.py"], r["findings"]
    assert [f["file"] for f in r["resolved"]] == ["width_log.py"] and not r["indirect"], (r["resolved"], r["indirect"])


def test_author_told_when_callers_land_first(built):
    """The demo's other order: B's callers land first, and A, the function's author, is told about them."""
    paths = built("author", first="b")
    said = demo.tell(paths, "a")
    assert all(f"{f} (" in said for f in ("cpu.py", "width_log.py", "test_cpu.py")) and "warmup.py" not in said, said


def test_resolve(built):
    paths = built("resolve")
    assert demo.resolve(paths).startswith("Premise: 3 edits")
    r = check.check(paths["b"])
    assert not r["findings"] and len(r["resolved"]) == 3 and all(f["fixes"] for f in r["resolved"]), r


def test_watch_model(built):
    """The watch page's model: lanes, ordered events and links, before and after the fix."""
    paths = built("watch")
    m = watch.model(paths["b"])
    assert [lane["name"] for lane in m["lanes"]] == ["main", "a", "b"], m["lanes"]
    assert sorted(link["kind"] for link in m["links"]) == ["built", "stale", "stale", "stale"], m["links"]
    assert [e["type"] for e in m["events"]].count("land") == 1 and not any(link["fixed_by"] for link in m["links"])
    # Each edit carries the recorded text of what it wrote and replaced, as diff rows [sign, old line, new line, text].
    code = {e["id"]: {b["name"]: b for b in e["code"]} for e in m["events"] if e["type"] == "edit"}
    assert code["sess-b_03"]["serve_on_cpu"]["new"] and all(r[0] == "+" for r in code["sess-b_03"]["serve_on_cpu"]["rows"])
    assert [r[:3] for r in code["sess-a_02"]["convert_weights"]["rows"][:3]] == [["-", 6, None], ["+", None, 6], [" ", 7, 7]], code["sess-a_02"]
    assert not any(b["truncated"] for blocks in code.values() for b in blocks.values())
    demo.resolve(paths)
    m = watch.model(paths["b"])
    assert "told" in [e["type"] for e in m["events"]] and all(link["fixed_by"] for link in m["links"]), m["links"]
    json.dumps(m)
