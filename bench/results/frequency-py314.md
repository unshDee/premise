# home-assistant/core counted again under Python 3.14

Premise reads Python with `ast` from the interpreter it runs under. The counts in
[`frequency.md`](frequency.md) and [`inside.md`](inside.md) were made under
Python 3.12. Python 3.12 cannot parse 426 of home-assistant/core's 20,454 Python
files on 12 November 2026 and 457 of 20,973 on 25 November (about 2%). Most of
them use `except A, B:` without parentheses, which Python 3.14 accepts. Calls in
those files were skipped. The other four repositories have no file that 3.12
cannot parse, on 12 November, on 25 November and at their tips on 11 December
2026, so their rows are not affected.

On 11 December 2026 I counted the home-assistant/core rows again, for the same
window (12 to 25 November 2026), under Python 3.14.8. To tell the effect of the
Python version from changes to the code since the published run, I also ran the
same code and PR list under Python 3.12.12.

| | Published (3.12, 26 Nov) | 3.12, today's code and PR list | 3.14, today's code and PR list |
| --- | --- | --- | --- |
| Merged PRs | 1,726 | 1,728 | 1,728 |
| Base had moved | 1,656 | 1,658 | 1,658 |
| Added a call to a function in another file | 901 | 908 | 916 |
| PRs with a new call that resolved | 1,004 | 1,009 | 1,023 |
| Calls added / resolved | 44,239 / 10,605 | 44,266 / 10,843 | 47,024 / 11,713 |
| A new call reaches a function the other side changed | 29 | 32 | 34 |
| Of those, every changed function reached has parameters that cannot be read | 10 | 13 | 13 |
| Merged cleanly, call does not bind | 0 | 0 | 0 |

The PR list fetched on 4 December has two more PRs than the list of 26 November.
The 3 extra PRs from the published row to the 3.12 row come from that list and
from changes to the contract code since 26 November. Python 3.14 alone adds 2 PRs
that reach a changed function. In both, the caller's file does not parse under
3.12 ("multiple exception types must be parenthesized"):

- [#193886](https://github.com/home-assistant/core/pull/193886) adds a call in `homeassistant/components/config/llm.py:1045` to `llm/flow.py#async_configure_step`, whose body [#194224](https://github.com/home-assistant/core/pull/194224) changed.
- [#184691](https://github.com/home-assistant/core/pull/184691) adds a call in `homeassistant/components/mcp/config_flow.py:82` to `_async_fetch_any`, whose body [#188784](https://github.com/home-assistant/core/pull/188784), [#190779](https://github.com/home-assistant/core/pull/190779) and [#191700](https://github.com/home-assistant/core/pull/191700) changed.

In both, the other side changed only the body and the call still binds. Neither
is a break.

Inside the PRs nothing counted changes: 8 calls in 6 PRs, all fixed before the
merge, and 6 calls at merges that conflict (not counted). Only the points where a new call reaches a
function the other side changed rise, from 194 points in 125 PRs to 202 in 129.
Running the 13 PRs whose points differ under 3.12 gives the old values, so the
rise comes from the Python version.

The published tables stay as they are. With the 3.14 rows for home-assistant/core,
the five-repository total would read 535 instead of 530 PRs that added a call to
a function the other side changed, of 8,148 instead of 8,146 merged PRs. Of the 5,
2 come from the Python version. The one clean merge with a call that does not
bind and the 24 calls in 15 PRs inside the PRs do not change.

To repeat it, use a separate clone: both scripts overwrite the home-assistant/core
entry in `bench/results/frequency.json` and `bench/results/inside.json`.
`bench/inside.py` skips PRs that already have a row, so move rows from a 3.12 run
out of `bench/run/frequency/inside/` first.

```bash
uv sync --python 3.14
mkdir -p bench/run/inside-py312
mv bench/run/frequency/inside/home-assistant__core*.jsonl bench/run/inside-py312/
uv run python bench/frequency.py home-assistant/core
uv run python bench/inside.py home-assistant/core
```

Without a saved list in `bench/run/frequency/`, the scripts fetch the merged PRs
from GitHub again, and the list can differ by a few PRs.
