# Two-day spike (go/no-go)

Commit to the full build only if both days pass.

## Day 1: can hooks write to Relate fast and safely?

- [ ] Install Relate and the Python package; record versions
- [ ] Hook script logs Read, Edit and Write calls into a directory store
- [ ] Measure added latency per hook call over 100 calls
- [ ] Run two Claude Code sessions writing to the same store at once

**Kill if:** hook calls add a delay you can feel while working, or parallel
writers corrupt or deadlock the store even with retries.

## Day 2: does symbol-level detection work on a real race?

- [ ] Small Python fixture repo with one function used across several files
- [ ] Script the race: agent A changes the function's signature; agent B, in
      another worktree, writes callers of the old signature
- [ ] Confirm git merges cleanly
- [ ] Run the staleness query and inspect what it flags

**Kill if:** the check cannot flag exactly the stale callers, or it also flags
unrelated edits that only shared a file.

## Results

| Measure | Value |
| --- | --- |
| Relate version | |
| Median hook latency | |
| Lock conflicts seen / retried successfully | |
| Stale callers flagged / expected | |
| False positives | |

**Decision:**
