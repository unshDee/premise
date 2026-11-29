"""False alarms: replay a fixed list of merged pull requests and count the notices.

    python bench/false_alarms.py [out_dir] [--summary-only]

The lists are bench/results/false-alarms/lists/<owner>__<repo>.json, the 150
most recently merged PRs of 13 repositories as `gh pr list` gave them on
2026-11-29. Every PR in them was merged with its checks passing, so a notice
on one is a notice about code that worked. Rows go to out_dir (default
bench/run/fa), one JSON line per PR, then replay.py's summary is printed.
To compare two versions of Premise, run this file from each version's checkout
with the same lists. Clones 13 repositories (about 4 GB); needs `git`.
"""
import json
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent
sys.path.insert(0, str(BENCH))
import replay  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
out = Path(args[0]) if args else BENCH / "run" / "fa"
replay.OUT = out
if "--summary-only" not in sys.argv:
    for f in sorted((BENCH / "results" / "false-alarms" / "lists").glob("*.json")):
        repo, root, listed = f.stem.replace("__", "/", 1), out / "repos" / f.stem, json.loads(f.read_text())
        if not root.exists():
            root.parent.mkdir(parents=True, exist_ok=True)
            replay.sh("git", "clone", "--quiet", "--no-checkout", f"https://github.com/{repo}.git", str(root))
        replay.sh("git", "fetch", "-q", "origin", cwd=root, check=False)
        replay.sh("git", "fetch", "-q", "origin", *[f"+refs/pull/{p['number']}/head:refs/pr/{p['number']}" for p in listed],
                  cwd=root, check=False)
        with open(out / f"{f.stem}.jsonl", "w") as w:
            for p in listed:
                try:
                    row = replay.replay(repo, root, p)
                except Exception as e:
                    row = {"repo": repo, "pr": p["number"], "status": "error", "error": str(e)[:200], "findings": []}
                w.write(json.dumps(row) + "\n")
        print("done", repo, flush=True)
replay.summary()
