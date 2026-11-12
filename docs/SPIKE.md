# Two-day spike (go/no-go)

Commit to the full build only if both days pass.

## Day 1: can hooks write to Relate fast and safely?

- [x] Install Relate and the Python package; record versions
- [x] Hook script logs Read, Edit and Write calls into a directory store
- [x] Measure added latency per hook call over 100 calls
- [x] Run two Claude Code sessions writing to the same store at once
      (simulated: two processes replaying hook payloads flat out, not live sessions)

**Kill if:** hook calls add a delay you can feel while working, or parallel
writers corrupt or deadlock the store even with retries.

## Day 2: does symbol-level detection work on a real race?

- [x] Small Python fixture repo with one function used across several files
- [x] Script the race: agent A changes the function's signature; agent B, in
      another worktree, writes callers of the old signature
- [x] Confirm git merges cleanly
- [x] Run the staleness query and inspect what it flags

**Kill if:** the check cannot flag exactly the stale callers, or it also flags
unrelated edits that only shared a file.

## Results

Run on 2026-11-12, macOS arm64, Python 3.12. Reproduce with
`.venv/bin/python bench/latency.py`, `bench/concurrency.py 2` and `bench/race.py`;
raw output is in `bench/results/`. All hook input was synthesized payloads
(shapes from the Claude Code hooks reference) replayed through
`hooks/premise_hook.py`. No live agent session was recorded.

| Measure | Value |
| --- | --- |
| Relate version | CLI v1.0.1, `relate-db` 1.0.1 (tree-sitter 0.26.1, tree-sitter-python 0.25.0) |
| Median hook latency | 85.9 ms per hook call, p95 93.7 ms, max 150.6 ms (n=360). Bare Python process floor: 14.5 ms. An Edit is one hook call: 86.5 ms median |
| Median hook latency, no checkpoint on exit | 43.1 ms, p95 48.8 ms (n=360) with `PREMISE_FAST_EXIT=1`; `close()` alone costs about 46 ms |
| Lock conflicts seen / retried successfully | 2 writers, 360 hook calls: 618 / 618, 0 writes lost, no deadlock, worst call 186 ms. With fast exit: 9 / 9, worst call 72 ms. 4 writers, 720 calls: 1829 / 1829, 0 lost, worst call 4.7 s |
| Stale callers flagged / expected | 3 / 3, all at symbol granularity (`pricing.py#total`), git merged A, B and control with exit 0 and the merged code raises `TypeError` |
| False positives | 0. Control (edits `format_money` in the same file) not flagged; B's unrelated edit not flagged |

Things the numbers do not show:

- Two processes creating the same store at once is not safe in Relate 1.0.1.
  The loser failed with `ambiguous legacy storage role ... explicit offline
  migration required` and its event did not reach the graph (1 of 360). The
  hook now creates the store once under an OS file lock; no loss in any run since.
- The lock conflict surfaces in Python as `relate.OperationalError`
  (`storage locked`, `retryable` is `False`), not an exit code. The CLI does
  exit 5. The hook matches on the message text.
- A query that only asks "did this session read the replaced version before
  editing" flags the control and B's unrelated edit, because a Read covers the
  whole file. The passing query needs `RESTS_ON`, which links an edit to the
  read symbols that the written code calls, matched by bare name.
- Contention is flat out with no think time, which is far harsher than two
  real sessions. The default mode holds the lock about 55 ms per call.

Live validation (one Claude Code 2.1.322 session, this repo, hook enabled via
`.claude/settings.json`): 2 Reads, 1 Write and 1 Edit produced 6 hook calls,
0 errors, and the expected READ / PRE / WROTE / REPLACED / RESTS_ON edges.

- Every field the hook reads is present with the documented name and type.
- Read's `tool_response.file` carries `startLine`, `numLines` and `totalLines`;
  the hook now uses them for the span instead of the requested offset and limit.
- Edit's and Write's `tool_response` carry `originalFile`. The hook now derives
  the before state from it, so the PreToolUse hook and the `PRE` edge are gone
  and an edit costs one hook call. Rechecked with a live Write and Edit: the
  edit recorded only the changed function. The numbers in the table are from
  this version. A payload without `originalFile` is kept in `dropped.jsonl`
  and the hook exits 1.
- A span Read is still recorded as a read of `<module>`, because that
  pseudo-symbol spans the whole file.
- The headless `claude -p` route could not be used (CLI login expired), so the
  live session was the interactive one that ran the spike.

**Decision:** Go. Both parts pass on the stated criteria. Conditions for the
build: skip the checkpoint on hook exit and checkpoint from the Stop hook
instead, and keep store creation serialized.
