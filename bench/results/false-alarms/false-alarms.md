# False alarms on merged pull requests

Latest run (6 December 2026, last section): 1,950 PRs, 583 usable, 0 notices.
The table below is the first pair of runs, on 29 November, before findings
were graded again in git's merge; its one notice is gone in every run from
that change on.

Written by hand on 2026-11-29 from two runs of `bench/false_alarms.py` on the
same PR lists (`lists/`, 1,950 merged PRs from 13 repositories). "Before" is
the code at commit 12627ad; "after" is the code at 5093736, which adds the two
contract parts (arguments a function passes on, values it unpacks), inherited
method lookup and functions with nested defs as callers. The per-PR rows are
not committed (3 MB, regenerable with the script).

Every PR here was merged with its checks passing, so each notice counts as one
about code that worked.

| | Before (12627ad) | After (5093736) |
| --- | --- | --- |
| PRs looked at | 1,950 | 1,950 |
| Usable (Python added, base moved since last sync) | 576 | 583 |
| Replay errors | 7 (all BerriAI/litellm, a crash on a bare `await f()` statement) | 0 |
| Notices (`broken` or `changed`) | 0 | 1 |
| `changed` from the two new contract parts | n/a | 0 |
| Calls resolved to a function in the repository | 13,656 of 33,118 (41%) | 16,174 of 40,964 (39%) |

The one notice after: pydantic-ai #14700, `_process` "now requires
`launch_plugins`", against the PR's own `create_shell`. Git's merge resolved
it (the merged file passes `launch_plugins`). It appears because a function
that contains nested defs now counts as a caller, as the live recorder already
counted it.

Not separated: how much of the rise in resolved calls comes from inherited
methods and how much from functions with nested defs.

## Before

```
repositories: 13   PRs looked at: 1950
status: {'base-unmoved': 492, 'usable': 576, 'no-commits': 12, 'no-python': 863, 'error': 7}
usable PRs (Python added, base moved since last sync): 576
  base changed a function the PR calls (any verdict): 39 (6.8%)
  briefed (broken or changed):                        0 (0.0%)
  briefed, caller is not a test file:                 0 (0.0%)
  base had any nameable contract change in the window:  306 (53.1%)
  upper bound, briefed by bare-name match (any name match): 38 (6.6%)
  upper bound, briefed by bare-name match (unique name): 33 (5.7%)
  upper bound, briefed by bare-name match (unique name, not a test): 22 (3.8%)
findings by verdict: {'unknown': 36, 'touched': 49}
calls in new code (builtins excluded): 33118, resolved to a function in the repository: 13656 (41%)
control: format-only changes are never briefed by construction (contracts are read from the syntax tree)
```

## After

```
repositories: 13   PRs looked at: 1950
status: {'base-unmoved': 492, 'usable': 583, 'no-commits': 12, 'no-python': 863}
usable PRs (Python added, base moved since last sync): 583
  base changed a function the PR calls (any verdict): 49 (8.4%)
  briefed (broken or changed):                        1 (0.2%)
  briefed, caller is not a test file:                 1 (0.2%)
  base had any nameable contract change in the window:  313 (53.7%)
  upper bound, briefed by bare-name match (any name match): 42 (7.2%)
  upper bound, briefed by bare-name match (unique name): 34 (5.8%)
  upper bound, briefed by bare-name match (unique name, not a test): 21 (3.6%)
findings by verdict: {'unknown': 49, 'touched': 65, 'broken': 1}
calls in new code (builtins excluded): 40964, resolved to a function in the repository: 16174 (39%)
control: format-only changes are never briefed by construction (contracts are read from the syntax tree)
```

## 30 November 2026: a third contract part

Two more runs of `bench/false_alarms.py` on the same lists, from fresh clones,
side by side: at e8fcca3, and at f3304ab, which adds a third contract part (an
attribute a function now reads from a parameter, named when a caller passes a
`SimpleNamespace` that lacks it) and reads same-file helpers that build such a
stub. Both runs print the same summary: 1,950 PRs, 583 usable, 1 notice
(`broken`, pydantic-ai #14700, as above), and no row holds a "now reads"
notice. So the third part named nothing on these PRs.

```
repositories: 13   PRs looked at: 1950
status: {'base-unmoved': 499, 'usable': 583, 'no-python': 867, 'no-commits': 1}
usable PRs (Python added, base moved since last sync): 583
  base changed a function the PR calls (any verdict): 49 (8.4%)
  briefed (broken or changed):                        1 (0.2%)
findings by verdict: {'unknown': 49, 'touched': 65, 'broken': 1}
calls in new code (builtins excluded): 40964, resolved to a function in the repository: 16174 (39%)
```

## 30 November 2026: findings graded again in git's merge

One more run of `bench/false_alarms.py` on the same lists, from fresh clones,
at d33b7c4. The replay now grades every `broken` or `changed` finding again
in the tree `git merge-tree --write-tree` builds from the PR's head and the
base, as `premise check` does (check.confirm). Of the 583 usable PRs, 563
merge without a conflict there and 20 conflict (those keep the first
grading). The one notice of the earlier runs, pydantic-ai #14700 (`_process`
"now requires `launch_plugins`", against the PR's own `create_shell`), is
`touched` in the merged code, which passes `launch_plugins`. No notice is
left.

```
repositories: 13   PRs looked at: 1950
status: {'base-unmoved': 499, 'usable': 583, 'no-python': 867, 'no-commits': 1}
usable PRs (Python added, base moved since last sync): 583
  base changed a function the PR calls (any verdict): 49 (8.4%)
  briefed (broken or changed):                        0 (0.0%)
  briefed, caller is not a test file:                 0 (0.0%)
  base had any nameable contract change in the window:  313 (53.7%)
  upper bound, briefed by bare-name match (any name match): 42 (7.2%)
  upper bound, briefed by bare-name match (unique name): 34 (5.8%)
  upper bound, briefed by bare-name match (unique name, not a test): 21 (3.6%)
findings by verdict: {'unknown': 49, 'touched': 66}
calls in new code (builtins excluded): 40964, resolved to a function in the repository: 16174 (39%)
control: format-only changes are never briefed by construction (contracts are read from the syntax tree)
```

## 1 December 2026: tuples put on a queue through a helper

Two more runs of `bench/false_alarms.py` on the same lists, side by side: at
8ba5530, and at 26c753f, which lets the `unpacks` part follow a call to a
function in the caller's own file that puts its arguments into what it
returns (`q = make_queue((1, "a"), (2, "b"))`, where `make_queue(*items)`
puts each item on a new `queue.Queue` and returns it). Each run used its own
local clones of the 13 repositories, made from the replay's clones and then
fetched from GitHub. Both print the same summary below: 1,950 PRs, 583
usable, 0 notices. All 1,950 rows hold the same findings in both runs (the
same verdict, function, caller and named changes, in both directions), so
the new rule named nothing on these PRs.

```
repositories: 13   PRs looked at: 1950
status: {'base-unmoved': 499, 'usable': 583, 'no-python': 867, 'no-commits': 1}
usable PRs (Python added, base moved since last sync): 583
  base changed a function the PR calls (any verdict): 49 (8.4%)
  briefed (broken or changed):                        0 (0.0%)
  briefed, caller is not a test file:                 0 (0.0%)
  base had any nameable contract change in the window:  313 (53.7%)
  upper bound, briefed by bare-name match (any name match): 42 (7.2%)
  upper bound, briefed by bare-name match (unique name): 34 (5.8%)
  upper bound, briefed by bare-name match (unique name, not a test): 21 (3.6%)
findings by verdict: {'unknown': 49, 'touched': 66}
calls in new code (builtins excluded): 40964, resolved to a function in the repository: 16174 (39%)
control: format-only changes are never briefed by construction (contracts are read from the syntax tree)
```

## 6 December 2026: dataclass fields, async, number of returned values

One more run of `bench/false_alarms.py` on the same lists, with the three
contract parts added on 6 December 2026: the fields of a `@dataclass` or
`NamedTuple` class read as its `__init__`, whether a function is `async def`,
and how many values it returns. 1,950 PRs, 583 usable, 0 notices, and no row
names one of the three new parts. Compared row by row with the run of 5
December (same lists, the code before these parts), every PR has the same
status.

The split of the findings that are not told moved: 96 `touched` and 19
`unknown`, against 84 and 31 on 5 December and 66 and 49 on 1 December. Not
separated: which change between those runs moved them.

```
repositories: 13   PRs looked at: 1950
status: {'base-unmoved': 499, 'usable': 583, 'no-python': 867, 'no-commits': 1}
usable PRs (Python added, base moved since last sync): 583
  base changed a function the PR calls (any verdict): 49 (8.4%)
  briefed (broken or changed):                        0 (0.0%)
  briefed, caller is not a test file:                 0 (0.0%)
  base had any nameable contract change in the window:  315 (54.0%)
  upper bound, briefed by bare-name match (any name match): 42 (7.2%)
  upper bound, briefed by bare-name match (unique name): 33 (5.7%)
  upper bound, briefed by bare-name match (unique name, not a test): 21 (3.6%)
findings by verdict: {'touched': 96, 'unknown': 19}
calls in new code (builtins excluded): 40964, resolved to a function in the repository: 16174 (39%)
control: format-only changes are never briefed by construction (contracts are read from the syntax tree)
```
