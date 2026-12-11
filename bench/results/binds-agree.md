# Whether a call still binds: decided in the graph and in Python, compared

Run on 11 December 2026 with the working-tree changes that add `PREMISE_BIND=cypher` (`premise/binds.cypher`,
and the writes in `premise/recorder.py`), on top of commit aad6b8b (seeded test, in-PR cases, unit) and
f69b848 (replay, open pull requests); `premise/` is the same at both. Script: `bench/binds_agree.py`.

**Result: on every finding compared, the graph and Python gave the same verdict and the same list of
changes. 0 disagreements.** The flag is off by default; nothing here changes what Premise does without it.

## What was compared

Premise decides whether a recorded call still fits the current version of the function it calls. Without
the flag that decision is made in Python (`contract.verdict()`). With `PREMISE_BIND=cypher` it is made by a
Cypher query over the Relate graph, `premise/binds.cypher`. The recorder then also writes what the query
reads:

- `(:Symbol)-[:PARAM]->(:Param {key, name})`: one node per parameter name of a function.
- `(:SymbolVersion)-[:TAKES {pos, required, kind}]->(:Param)`: how a version takes each parameter. `pos`
  counts a first `self` or `cls`; `kind` is `positional` (positional-only), `keyword` (keyword-only) or
  `either`. On the version: `takes` (`read` or `unread`), `first` (it starts with `self` or `cls`),
  `vararg`, `varkw`.
- `(:SymbolVersion)-[:MAKES]->(:Call {key, name, npos, star, kwstar, fills_first, text, line})-[:TO]->(:SymbolVersion)`:
  each call a version makes, bound to the version of the function it was written against.
- `(:Call)-[:PASSES {pos}]->(:Param)` or `[:PASSES {kw}]->(:Param)`: which parameter each argument landed on
  in that version.

Python only parses source into these rows (`contract.takes()`, `contract.made()`); it makes no verdict there.
The query calls a call broken when any of these holds for the current version: a keyword the call passes
is no longer taken (and there is no `**kwargs`); a required parameter is not covered by any argument; the
call passes more positional arguments than are taken (and there is no `*args`); a positional argument now
lands on another parameter, where that parameter or the one it landed on before is positional in the
other version (so a parameter renamed in place is not a break). A call with `*x` is "cannot tell"; for a
call with `**x` only the last rule applies. These are the rules of `contract.fits()` and
`contract.shifted()`.

A finding is "graded both ways" when grading gets as far as asking whether the calls bind (both versions
are readable and they differ). It is then graded twice, in the same process and on the same sources: with
the graph answering that question, and with Python answering it. The two results compared are the verdict
and the list of changes (for a broken call, the text derived from the two signatures, such as "no longer
takes `input_dtype`").

| Source | Findings graded both ways | Call sites the query graded | Agree | Disagree |
| --- | ---: | --- | ---: | ---: |
| Seeded test, first seed (20261204): 4,525 cases, 1,117 also in the other direction | 3,930 | 3,930: 1,692 broken, 2,238 fit | 3,930 | 0 |
| In-PR cases, `bench/results/inside.json` (61 cases, clean and conflicted) | 29 | 29: 29 broken | 29 | 0 |
| Replay cases, `bench/cases.txt` (17 pull requests, both directions) | 560 | 402: 18 broken, 384 fit | 560 | 0 |
| Open pull requests at their recorded commits (271) | 557 | 281: 18 broken, 262 fit, 1 cannot tell | 557 | 0 |
| `contract.py`'s own cases and 1,500 random signature pairs with random calls | 1,575 | 901: 357 broken, 303 fit, 241 cannot tell | 1,575 | 0 |

The other cases were not graded both ways because the query has nothing to decide there: 32 of the 61
in-PR cases are removals of the function (no current version); the seeded cases that remove or rename a
function are removals too. A seeded case counts once per direction that reached the binding question.

Whole runs, compared with the published results made with the flag off:

- Seeded test: all 4,525 case rows (verdict, changes, whether reported, exit code, and the other direction
  where it ran) are identical to `bench/results/seeded.json`.
- Replay: the findings of all 17 pull requests (both directions; function, caller file, verdict, changes)
  are identical to the rows in `bench/run/replay/cases/`.
- Open pull requests: all 271 exit 0 with the flag on, as with it off; none exits 1.
- `PREMISE_BIND=cypher uv run python bench/checks.py`: all checks passed, under Python 3.12 and 3.14. The
  example stores are compared with a fresh build without the nodes and relationships the flag adds
  (`without_binds()` in `bench/checks.py`); everything else in them matches.
- `COLUMNS=110 uv run premise demo` with the flag on: the same output as with it off, except the commit id
  and temporary paths.

The seeded rows were made before two fixes to `check.regrade()` and `check.check()` (a recursive call
inside the changed function; a test directory the base moved) were applied; neither can change a seeded
case, since branch B there only adds one new file and nothing is renamed. Replay, the open pull requests and
the checks ran on the final code.

## What the query does not decide

- The `changed`, `changed elsewhere` and `touched` classes (returned values, raised errors, async, how many
  values are returned or unpacked, attributes read): Python, as without the flag.
- A removed function (no current version): `check.grade()` calls it broken, as without the flag.
- A function Premise cannot read (a class without its own `__init__`, a span that does not parse): the
  verdict stays `unknown`, as without the flag; the query answers "cannot tell" for such a version.
- A call with `*x`: "cannot tell", never broken, the same rule as Python's.
- A caller whose source does not parse: it has no recorded calls, and `contract.verdict()` says `unknown`
  ("could not read"), never that the calls fit.
- A positional-only parameter passed by keyword: recorded (`kind: 'positional'`) but not flagged, the same
  as in Python, which does not flag it either.
- The grading again in the code git's merge produces (`check.confirm()`, `check.regrade()`): Python only.
  That code is not in the graph.
- `premise blame`: Python only; it opens the store read-only.
- The text of a broken finding ("no longer takes `x`", "now requires `y`"): Python, from the two signatures.

## Commands

```
uv run python bench/binds_agree.py unit
uv run python bench/binds_agree.py inside --out DIR
uv run python bench/binds_agree.py replay --out DIR
uv run python bench/binds_agree.py seeded --out DIR
uv run python bench/binds_agree.py report DIR [DIR ...]
PREMISE_BIND=cypher uv run python bench/checks.py
```

The open pull requests were re-run with a script outside the repository (it reads a local scan of their
commits); it runs `fromgit.record()` and `check.check()` in one process with the flag on, grading each
finding both ways as `bench/binds_agree.py seeded` does.

## Note, 11 December 2026, after commit 134660e

The counts in this file were measured with Premise as in 8b83fcf. Commit 134660e added a check for a name the
merged file no longer defines or imports. With it, one of the 271 open pull requests exits 1: PrefectHQ/prefect
#24160, on `orjson`, which `main` no longer imports in `tests/logging/test_logs_subscriber.py`
([pairs-run.md](pairs-run.md#an-open-pull-request-against-the-default-branch)). That re-run was made with the flag
off. The comparison with the flag on was not repeated after 134660e.
