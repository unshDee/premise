"""The scripted premise race, end to end. Run: .venv/bin/python bench/race.py

premise.demo.build() records three sessions by replaying synthesized hook
payloads through the real recorder (no live agent), and lands branch A on main.
This script then runs `premise check` for B and the control C, confirms git
merges both without a conflict, and shows the merged code is broken.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from premise import check, demo

BENCH = Path(__file__).resolve().parent
paths = demo.build(BENCH / "run" / "race")
os.environ["PREMISE_STORE"] = str(paths["store"])

EXPECTED = {"sess-b_03", "sess-b_04", "sess-b_05"}  # the three callers that still pass input_dtype
b, c = check.check(paths["b"]), check.check(paths["c"])
merges = {x: demo.git("merge", "--no-edit", x, cwd=paths["repo"]).returncode for x in ("b", "c")}
broken = subprocess.run([sys.executable, "-c", "import width_log; width_log.log_width({'weights': [1.0], 'scale': 0.5, 'bits': 8})"],
                        cwd=paths["repo"], capture_output=True, text=True)

flagged = {f["edit"] for f in b["findings"]}
slim = lambda fs: [{k: f[k] for k in ("edit", "tool", "file", "symbol", "severity", "via", "callers")}
                   | {"changed_by": [x["edit"] for x in f["changed_by"]]} for f in fs]
result = {
    "recording": "synthesized hook payloads replayed through premise.recorder (no live agent)",
    "git_merge_exit_codes": {"a": 0, **merges},
    "merged_code_runs": broken.returncode == 0,
    "merged_code_error": broken.stderr.strip().splitlines()[-1] if broken.stderr.strip() else None,
    "expected_stale": sorted(EXPECTED),
    "flagged_on_b": slim(b["findings"]),
    "missed": sorted(EXPECTED - flagged),
    "false_positives_on_b": sorted(flagged - EXPECTED),
    "flagged_on_control": slim(c["findings"]),
}
result["pass"] = (not any(merges.values()) and flagged == EXPECTED and not c["findings"]
                  and all(f["severity"] == "signature" for f in b["findings"]))
(BENCH / "results").mkdir(exist_ok=True)
(BENCH / "results" / "race.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
sys.exit(0 if result["pass"] else 1)
