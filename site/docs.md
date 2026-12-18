# Premise documentation

Premise finds the calls that break when two git branches merge without a
conflict. One branch changes a function. Another branch, in a different file,
adds a call written against the old version. Git merges the two cleanly, each
branch passed CI on its own, and the merged code fails.

Premise records what each edit rests on in an embedded
[Relate](https://relatedb.ai/) graph, compares the two sides of the merge, and
reports the calls that no longer fit before the merge happens. It reports in
a terminal, in CI, and to coding agents through hooks, so the agent that has
not merged yet fixes its call sites. It calls no model and needs no API key.

![Three edits on branch b use a function whose signature changed on main](media/docs/report-stale.svg)

After the agent on `b` is told at the end of its turn, merges `main` and updates
its callers:

![The same branch after the agent fixed its three edits](media/docs/report-fixed.svg)

This page is also in the repository as [`site/docs.md`](docs.md). The
[README](../README.md) is the short version.

## Installation

Requirements:

- macOS or Linux
- git
- [`uv`](https://docs.astral.sh/uv/)
- Python 3.12 or newer. `uv` installs it if it is missing.
- Optional: the [Relate CLI](https://relatedb.ai/docs/get-started/install/), to
  query the graph from a shell and for `premise mcp` and `premise team`. The
  `relate-db` Python package that Premise depends on does not include it.
- Optional: the [`gh`](https://cli.github.com/) CLI, signed in, and git 2.38 or
  newer, for `premise pairs owner/repo`.

Run Premise without installing it:

```bash
uvx --from git+https://github.com/unshDee/premise premise check --from-git --base main
```

Install it as a command:

```bash
uv tool install git+https://github.com/unshDee/premise
```

Or work from a clone:

```bash
git clone https://github.com/unshDee/premise && cd premise
```

```bash
uv sync --python 3.12
```

`uv sync` creates `.venv` in the checkout and installs Premise into it, with
the `premise` command, `relate-db` 1.4.0 and everything the `bench/` scripts
import. There are no extras to choose, no server and no configuration. In a
clone, run each command as `uv run premise …`.

Premise reads Python with the interpreter it runs under. To check code that
uses Python 3.14 syntax (`except A, B:` without parentheses), install with
`uv sync --python 3.14`. CI runs the checks under 3.12 and 3.14. The
measurements on this page were made under 3.12 unless stated.

The agent hooks need Premise installed into the repository's own environment;
see [Agent hooks](#agent-hooks).

To install the Relate CLI to `~/.local/bin`:

```bash
curl -sSfL https://relatedb.ai/install.sh | bash
```

## Quick start

### Check a branch

On an unmerged branch of any Python git repository, run:

```bash
uvx --from git+https://github.com/unshDee/premise premise check --from-git --base main
```

It compares the branch's changed `.py` files with `main` and lists the calls
that will not fit after the merge, and the code built on them. It writes its
graph to `.premise/` (`rm -rf .premise` deletes it). Use `--base origin/main`
if `main` is not in the local history. See [Checking a branch](#checking-a-branch).

### Check pairs of branches

To find every pair of local branches that git merges cleanly but that leaves
a call that does not work:

```bash
uvx --from git+https://github.com/unshDee/premise premise pairs
```

The same for a GitHub repository's open pull requests:

```bash
uvx --from git+https://github.com/unshDee/premise premise pairs owner/repo
```

See [Checking pairs of branches](#checking-pairs-of-branches).

### Run the demo

From a clone, one command shows the whole thing in a few seconds:

```bash
uv run premise demo
```

It needs no API key and calls no model: the three agent sessions are replayed
hook payloads in a throwaway git repository. It prints five steps. These are
the lines to look for, cut down from the full output:

```text
2. Agent a's branch is merged into main. premise check on branch b:

✗ 3 edits on b will break when it merges into main, and 1 more edit is built on them
  Git sees no conflict, so nothing else will catch this.

convert_weights() in kernels.py changed: it no longer takes `input_dtype` on main
  written against the old version on b:
    cpu.py  serve_on_cpu()
    width_log.py  log_width()
    test_cpu.py  test_cpu_conversion_keeps_every_weight()

4. Agent b merges main and fixes its 3 callers. premise check again:

✓ b is safe to merge into main: 3 stale edits fixed
```

The five steps:

1. **The early warning.** Agent B, on its own branch, adds three callers of
   `convert_weights()` that pass `input_dtype`, in files A never touches, plus
   one function that calls one of those callers. Then agent A removes the
   `input_dtype` parameter. The exact text Premise hands A right after that
   edit: which files on branch `b`, not merged yet, call the old version.
2. **The merge.** A merges into `main`. Git merges B without a
   conflict; the merged code raises `TypeError`. The report draws each branch
   as a line with one node per edit.
3. **The end-of-turn message.** The exact text Premise hands agent B when its
   turn ends: `convert_weights` on main no longer takes `input_dtype`.
4. **The fix.** B merges `main` and updates its callers; the report turns green.
5. **The other merge order.** The same example in a second repo, where B's branch is
   merged into `main` first. Now A, the agent that changed `convert_weights()`, is told
   which callers on `main` its change breaks.

A third session, C, edits a different function in the same file as
`convert_weights` and is never flagged.

The example is modelled on a real case. In vllm, [#65542](https://github.com/vllm-project/vllm/pull/65542)
removed `input_dtype` from a weight-conversion function and
[#63711](https://github.com/vllm-project/vllm/pull/63711), merged seven hours
later, added a test that still passed it. Both were green, git merged them
cleanly, and the main branch broke until [#65810](https://github.com/vllm-project/vllm/pull/65810).
The demo is a small stand-in, not vllm's code. It leaves out one detail: in
the real case the second PR also edited the function the first one changed. The
sessions are synthesized hook payloads replayed through the real recorder, not
live agents.

`uv run premise demo --watch` replays the same example in the
[Watch page](#watch-page). To see it without installing anything, the
[Examples](graph.html) page runs the same case in the browser, with Relate
compiled to WebAssembly answering each query. To query the demo's graph from a
shell, see [A store you can inspect without running anything](#a-store-you-can-inspect-without-running-anything).

## Checking a branch

`premise check` (the default command, so `premise` alone runs it) compares
the branch checked out here with the base, `main` by default, and reports:

- calls on this branch written against a function the base has since changed,
  graded `broken` when the call no longer fits, or `changed` when the function
  changed in a part the caller visibly uses
- code on this branch built on those calls, through a chain of up to six calls
- in the other direction, callers the base has gained since the fork that this
  branch's change to a function breaks
- functions this branch and another unmerged branch both changed, with git's
  merge of the two

```bash
uv run premise check --from-git --base main
```

There are two ways to get the record it checks:

- **From git** (`--from-git`). Every Python file the branch changed since it
  forked goes through the real recorder as one edit, into a new Relate store,
  and the usual check runs on it. Use this in CI and on any branch no hook
  recorded. It sees less than the hooks do: one edit per file, no prompts,
  and no warning while the agent is still working.
- **From the hooks.** With [Agent hooks](#agent-hooks) on, every agent edit is
  already recorded, and `premise check` (or `uv run premise`) reads that.
  In a linked worktree, which has no `.venv` of its own, run
  `uv run --python /path/to/main-checkout/.venv premise`.

Options:

| Option | What it does |
| --- | --- |
| `--base REF` | The ref the branch will merge into. Default `main` |
| `--branch NAME` | The branch to check. Default: the one checked out here |
| `--from-git` | First rebuild the record from the branch's diff |
| `--strict` | Also fail on any open finding, not only `broken` ones: code that rests on a function the other branch changed, even if the calls still fit |
| `--tests COMMAND` | Also run the tests that reach both sides' changes, in the code git's merge produces. See [Tests in the merged code](#tests-in-the-merged-code) |
| `--json` | Print the result as JSON, for scripts and CI |

Exit codes: 0 when nothing breaks; 1 when a `broken` finding is open, in
either direction, or a selected test fails only in the merged code (with
`--strict`, any open finding); 2 when the branches cannot be compared.

### Reading the report

The report draws each branch as a horizontal line, and each node on it is one
edit, with time running left to right. `◆` is the change that broke
something, `✗` an edit written against the old version, `▲` an edit built on
one of those, `!` the moment the agent was told, `✓` the edit that fixed it. The line that rises to the base is the
branch landing there.

### Tests in the merged code

The contract names a change in how a function is called. It does not name
most changes in what a function does. `premise check --tests COMMAND` covers
part of that gap by running tests, and it uses the graph to pick which ones.

```bash
uv run premise check --from-git --tests "uv run pytest"
```

1. From git it takes the functions the base changed since the fork and the
   functions the branch changed.
2. It records the files of git's merged tree that mention those functions,
   and asks the graph which test functions reach a changed function on each
   side through at most four calls. This is one Cypher 25 quantified path
   pattern over `CALLS`, `(t) (()-[:CALLS]->(m)){1,4} (c)`.
3. Only tests that reach a change on both sides are kept: a test that reaches
   one side only was already run by that side.
4. It runs those tests with your command in a checkout of the merged tree.
   Each one that fails is run again on the base alone and on the branch alone.
5. A test that fails in the merged code and passes on both sides is a finding:
   `premise check` exits 1 and names it, and the agent is told once. Each such
   test gets a `FAILS` edge in the graph to the versions it reaches.

`COMMAND` is a pytest command, such as `pytest` or `uv run pytest`; Premise
adds the test ids and reads pytest's summary lines. `PREMISE_TESTS` sets it
for the hooks, and the Action takes it as `tests: "uv run pytest"`. Without
it no test is run and nothing else changes.

`uv run python -m premise.tests` builds a small repository where one branch
changes `total()` to return cents and the other adds `receipt()` and a test
that expects a decimal amount. Every call still binds, so the contract check
reports nothing; the selected test fails in the merged code only, and the
check exits 1.

Limits: pytest only. At most 200 tests and 300 files are taken, and a run is
stopped after 30 minutes. The tests run in a plain copy of each tree, in the
environment your command gives them; a package that has to be built or
installed before it imports is not handled. A test is picked only when the
graph has a chain of calls from it to both changes: a call the recorder
cannot resolve breaks the chain, and a test that reaches the function only
through a fixture or a callback is not picked. A test method that a test
class inherits from a suite class is run under each test class that lists the
suite as a direct base.

How the selection did on four real cases is in
[Tests in the merged code, on real cases](#tests-in-the-merged-code-on-real-cases).

## Checking pairs of branches

When several agents each work on their own branch or worktree in one
repository, nothing has merged yet and there is no base change to check
against. `premise pairs` takes every pair of those branches and asks: does git
merge the two without a conflict, in either order, and does the merged code
then have a call that does not work?

```bash
uvx --from git+https://github.com/unshDee/premise premise pairs
```

Run it anywhere in the repository. It reads every local branch that has
commits the base lacks (`--base`, default `main`), or the branches named with
`--branch NAME`, repeated. With a clone of Premise,
`uv run --project /path/to/premise premise pairs` does the same. For a GitHub
repository's open
pull requests, name the repository; this needs git 2.38 or newer and the `gh`
CLI signed in:

```bash
uv run premise pairs owner/repo
```

For each pair it looks for one branch that changes a function so that a call
may stop binding (a parameter removed or renamed, a new required one, a
default removed, a parameter moved or made keyword-only, `*args` or `**kwargs`
removed, or the function removed) and another branch that adds a call that binds
to the old version and not the new one. It merges such a pair both ways with
`git merge-tree`. When both merges are clean, two checks read the merged code:
`premise check --from-git`, and a separate one that finds the definition the
call reaches and binds the arguments with `inspect.Signature`. When they
disagree, the pair is reported as "cannot tell".

In a small repository where branch `a` removes `x` from `def f(a, x)`, branch
`b` adds `report.py` with `total()`, which calls `f(n, x=2)`, and `summary()`,
which calls `total()`, and branch `c` adds an unrelated function
(from [`tests/test_pairs.py`](../tests/test_pairs.py)):

```text
✗ a and b merge without a conflict, in either order, and then a call b adds does not work
  f() in mod.py changed on a: parameter `x` removed or renamed
    before: def f(a, x):
    on a:   def f(a):
  b adds, in report.py line 5:  f(n, x=2)
  Reached from:
    report.py  summary() → total() → old f()
  To fix: whichever of a and b merges second, update the call to fit def f(a):

3 branches ahead of main; 1 pair where one changes a function the other calls the old way:
  1 merges without a conflict and leaves a call that does not work; in 1 of them, other code is built on the broken call
  0 conflict in git, which reports them itself
  0 cannot tell
  0 where neither check reads a call that does not fit
Changed on both branches of a pair: 0 functions.
Not read: 0 Python files this Python could not parse. Python only; the code is parsed, never run.
```

What it writes: in a local repository, git objects only (the merged trees and
one unreferenced merge commit per merge), plus, for each pair that merges
cleanly, a detached worktree and a store in the system temp directory, removed
when that pair's check ends. It does not create, move or delete a branch, and
does not touch the index or the working tree. For `owner/repo` it keeps a
blobless clone in the system temp directory (`--out` to choose), reused by the
next run, and writes nothing to GitHub. It never imports or runs the code it
reads.

### The graph of open pull requests

What each branch or pull request changes and calls is put in a Relate graph,
and the candidate pairs are one Cypher join on the function's name:

```
(:PullRequest {id, head, fork})-[:CHANGES {path, q, why, was, now}]->(:Name {leaf})
(:PullRequest)-[:ADDS_CALL {path, line, nargs, kw, text}]->(:Name {leaf})
(:PullRequest)-[:EDITS]->(:Function {key: "path#qualname"})
(:PullRequest)-[:MERGES {clean}]->(:PullRequest)
```

`CHANGES` is a definition the pull request changed so that a call may stop
binding, `ADDS_CALL` a call on a line it added, `EDITS` every function it
changed or removed, and `MERGES` whether git merges two pull requests that
edit the same function. For `owner/repo` the graph is kept in the clone's
folder as `open-prs.rl` (`--out`), so the next run reads only the pull
requests whose head moved: a moved one is deleted with its relationships and
read again. Local branches are read into an in-memory graph each time.

On huggingface/lerobot, with 328 open pull requests, the first run took 278
seconds on a laptop and a second run with no head moved took 41 seconds, with
the same result.

The file opens in the `relate` CLI as it is. Which functions do the most pairs
of open pull requests both edit?

```bash
uv run relate -d open-prs.rl --read-only -c '
  MATCH (a:PullRequest)-[:EDITS]->(f:Function)<-[:EDITS]-(b:PullRequest)
  WHERE a.id < b.id
  RETURN f.key AS function, count(*) AS pairs ORDER BY pairs DESC LIMIT 5'
```

On lerobot the top one was `src/lerobot/scripts/lerobot_train.py#train`, with
45 pairs. `relate serve --database open-prs.rl --mcp stdio --read-only` serves
the same graph to an agent over MCP (`read_cypher`, `get_schema`), so it can ask
which open pull requests change a function before it calls it.

"Reached from" lists, for each broken call, up to five chains of code the
other branch adds that reaches the broken call through that branch's own
functions (up to six of them), code before tests, from the same path query
that `premise check` uses for code built on a stale edit (step 5 of
[How it works](#how-it-works)). On the litellm pair #54374 with #56102 it
prints `_watsonx_pass_through_auth() → caller_tags_allow_deployment() → old
_caller_routing_kwargs()`. On the 20 pairs of open pull requests, with A merged
first, 6 have such chains: 10 in all, the longest of four functions, 5 in
library code and 5 in tests.

It exits 0 when no pair breaks, 1 when at least one does, and 2 on a usage or
environment error. `--json` prints the same result as one JSON object; its
fields are listed in `pydoc premise.pairs`. Each call has `reached_from`:
`[{"file", "chain": [path#name, ..., the function a changed]}]`, and `counts`
has `breaks_reached`, the breaking pairs with such code.

Options: `--base` (default `main`) and `--branch NAME`, repeated, for local
branches; `--days` (default 30), `--limit` (default 1000 pull requests) and
`--out` and `--pr` for `owner/repo`; `--json` for both. See the [CLI reference](#cli-reference).

Limits: Python only. The code is parsed, never run, so a break is a call that
does not bind, not a failing test. Only committed work is read: uncommitted
edits in a worktree are not seen. It sees calls by name. A name used as a
value, not called, is seen only when the merged file no longer defines or
imports it and the branch checked adds the line that uses it. A method called
on a variable is seen only when the variable is assigned from the class or
annotated with it. It does not find every break: on 20 real pairs of open
pull requests it reports 20 when the branch that changes the function is
merged first, and 12 in the other order, where it skips a function both sides
changed ([Pairs of open pull requests](#pairs-of-open-pull-requests)).
The "Changed on both branches" list takes one `git merge-tree` per pair of
pull requests that edit the same function: on odoo/odoo, 478 such pairs at 10
to 20 seconds each, over two hours on a laptop. The graph keeps each result
for later runs, and `--pr N` (as the Action runs it) merges only the pairs that
include `N`.

## GitHub Action

[`action.yml`](../action.yml) runs two checks on each pull request:
`premise check --from-git` against the base branch, and
[`premise pairs --pr`](#against-other-open-pull-requests) against the
repository's other open pull requests. The first fails the pull request, posts the report as a comment on it,
writes the report to the run's summary, and uploads the Relate store it built
as the `premise-graph` artifact, which `relate -d` can query. The Action
installs Premise under Python 3.14, so it can read code that uses 3.14 syntax.

Add a workflow such as `.github/workflows/premise.yml`:

```yaml
name: premise
on: pull_request
jobs:
  premise:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
          fetch-depth: 0
      - uses: unshDee/premise@main
```

The checkout must be the pull request's head with full history
(`fetch-depth: 0`), so the Action can find where the branch forked from the
base.

| Input | Default | What it does |
| --- | --- | --- |
| `strict` | `"false"` | Also fail when code rests on a function the other branch changed, even if the calls still fit |
| `tests` | `""` | A pytest command, such as `"uv run pytest"`. The tests the graph says reach both the base's changes and the pull request's are run in the code git's merge produces, and one that fails only there fails the check. See [Tests in the merged code](#tests-in-the-merged-code) |
| `open-prs` | `"comment"` | Also compare the pull request with the other open pull requests into the same base branch. `"comment"` reports a pair that breaks in the comment, `"fail"` also fails the check, `"off"` skips it. See [Against other open pull requests](#against-other-open-pull-requests) |
| `comment` | `"true"` | Post the report as a comment on the pull request when the check fails. `"false"` posts nothing |
| `other-languages` | `"false"` | Experimental. `"true"` also checks JavaScript, TypeScript, Go, Rust and Java files (sets `PREMISE_LANGS=1`). See [Other languages](#other-languages-experimental) |

Permissions: `pull-requests: write` is for the comment. Without it the check
still runs and the comment step prints a warning. When a later push fixes the
calls, the Action replaces its comment with one line saying nothing breaks
now.

Forks: a pull request from a fork has a read-only token, so there the comment
is skipped with a warning; that case was not run.

Example: `tests/test_fromgit.py` runs the check on a clone with no recorded sessions: git
merges the demo's branch `b` without a conflict, and the check exits 1 naming
its three calls. On GitHub, the Action ran on two example pull requests in
this repository on 29 November 2026, both holding the demo's branch `b`
against a base that removed `input_dtype`:
[#1](https://github.com/unshDee/premise/pull/1) fails, with the report as a
comment naming the three calls and `warm_up()`, which is built on one of them.
[#2](https://github.com/unshDee/premise/pull/2) starts the same way; its next
commit merges the base and removes the argument, the run passes, and the
comment is replaced. I downloaded the `premise-graph` artifact of the first
run and queried it with `relate -d`: it returned the three edits that rest on
`convert_weights`.

### Against other open pull requests

Two pull requests can each pass their own checks and still break `main`
once both are merged: one removes a parameter, the other adds a call that
passes it. Neither pull request's CI sees the other, and a merge queue only
finds it after the first one has merged. The Action's second step looks for
this while both are still open:

```bash
premise pairs owner/repo --pr N
```

It lists the repository's open, non-draft pull requests into the base branch
of pull request `N` (and `N` itself even if it is a draft), and checks only the
pairs that include `N`, in both directions: `N` changes a function another
open pull request calls the old way, or `N` adds a call to a function another
open pull request changes. Each candidate pair is merged with
`git merge-tree` in both orders, and a pair is reported only when both merges
are clean and the call does not fit, as decided by `premise check` on the
merged code and by a separate check with `inspect.Signature.bind`. The method
and its limits are in [Checking pairs of branches](#checking-pairs-of-branches).

By default this step only comments. The comment names both pull requests,
the function, and the line of the call; whichever pull request merges second
has to change the call. Set `open-prs: fail` to fail the check too, or
`open-prs: off` to skip the step. It needs no extra permission: the job's
token lists pull requests and clones the repository (`gh auth setup-git`), and
nothing is written to GitHub except the comment.

When it runs: on each push to a pull request. A pair is reported on
whichever of the two pull requests was pushed last, since that run sees the
other one's current head.

Cost: the Action keeps the [graph of open pull requests](#the-graph-of-open-pull-requests)
in the Actions cache (`actions/cache`), so a run reads only the pull requests
whose head moved since the last run on that pull request. On
huggingface/lerobot, with 328 open pull requests, a run with no graph took
278 seconds on a laptop and a run with one took 41 seconds. A pull request's
first run can start from the graph of an earlier run on the base branch only;
GitHub keeps caches of other pull requests apart. Python only.

## Agent hooks

The hooks record each edit a coding agent makes, as it makes it, into one
store that every worktree of the repository shares. The agent is then told,
in its own session, when its edits rest on code another branch has changed.

### Which agents

| Agent | Hook file to copy | Copy it to | Checked live on |
| --- | --- | --- | --- |
| Claude Code | [`hooks/settings.example.json`](../hooks/settings.example.json) | `.claude/settings.json` | 2.1.322 |
| agy (Antigravity CLI) | [`hooks/agy-hooks.example.json`](../hooks/agy-hooks.example.json) | `.agents/hooks.json` | 1.4.12 |
| Codex CLI | [`hooks/codex-hooks.example.json`](../hooks/codex-hooks.example.json) | `.codex/hooks.json` | 0.169 |

- **Claude Code**: supported. In the live check, a session on a branch was told
  at the end of its turn, fixed its caller, and the check went green.
- **agy (Antigravity CLI)**: supported. Checked live with two real agents in two
  worktrees: the stale call and the function built on it were flagged, the
  agent was told, merged `main` and fixed the call. agy does not send a file's
  content before an edit, so the recorder rebuilds it (see `from_agy`).
- **Codex CLI**: supported. Codex asks you to approve the hooks once per
  checkout. Checked live with two real agents: flagged, told ("Blocked by
  hook"), fixed. Codex edits through `apply_patch`, which the recorder splits
  into per-file edits (see `from_codex`).

### Setup

Install Premise into a `.venv` in the repository's main checkout. The hooks
run `<main checkout>/.venv/bin/python`, so the environment has to be there.
In a uv project, add it as a dev dependency, because `uv sync` removes
packages its lock file does not list:

```bash
uv add --dev git+https://github.com/unshDee/premise
```

In any other repository:

```bash
uv venv --python 3.12
```

```bash
uv pip install git+https://github.com/unshDee/premise
```

A path to a clone of Premise works in place of the git URL.

Copy the hook file for your agent from the table above. The Claude Code file
registers one command for `PostToolUse` (Read, Edit, Write, Bash),
`PreToolUse` (Bash), `UserPromptSubmit` and `Stop`. The command finds the
main checkout through git, so it also works from linked worktrees.

Work in as many worktrees and sessions as you like. They all share one graph,
at `.premise/store` in the main checkout. Run `uv run premise` in a worktree
to see the report yourself ([Checking a branch](#checking-a-branch)).

Set `PREMISE_BASE` if your base is not `main`, or `PREMISE_TELL=0` to only
record. Other settings are in [Configuration](#configuration).

### What the agent is told, and when

- **At the end of its turn**, if its branch has edits that rest on code the
  base has since changed: the old and new signature, and which of its files
  to update. The `Stop` hook tells it once.
- **If its callers were merged first**: which callers on the base its own
  change breaks, with both signatures.
- **Right after it changes a function** (Claude Code): which other unmerged
  branches call the old version, and, if another branch changed the same
  function, what git's merge of the two looks like. See the next two
  sections.

The warning goes to whichever agent next ends a turn in that worktree, which may
not be the session that made the edits.

### Warned before either branch is merged

The end-of-turn check needs one branch to have been merged into the base. The
graph has what it needs earlier. Every worktree records into one store, so
while agent A edits `total()`, the store already holds agent B's edits on
branch `b` that call the version A is replacing, though `b` has not merged.

Right after an Edit, Write or Bash edit that changes a function, the
`PostToolUse` hook asks the graph which recorded edits on other branches rest
on a version of that function this branch has replaced (`OTHERS` in
[`premise/check.py`](../premise/check.py)). Each caller they wrote is graded
with the same contract code as the check, between the version the caller was
written against and what the edit wrote. A `broken` or `changed` caller is
reported to the agent next to the edit's result, through
`hookSpecificOutput.additionalContext`. The edit is never blocked. Claude Code
places a `PreToolUse` hook's context next to the tool result too, so the only
way to tell the agent before the edit is applied would be to refuse the edit.

```
Premise: this edit changed pricing.py#total. Recorded edits on 1 other branch, not merged yet, call the version it replaced.
  when those edits were written: def total(items, tax_rate):
  after this edit:               def total(items, tax_rate, currency):
  total() now requires `currency`
  on branch b:
    refunds.py (refund)

These callers will not work with the new version once their branches and this one meet. Keep the old way of calling it working, or go ahead knowing they will need updating.
```

The message names the other branch, file and caller. It leaves out the other
session's prompt, so text typed in one session is not handed to another
session's agent. `premise blame` shows prompts to a person. When a class and
one of its methods are both recorded as calling the function, only the method
is named.

A caller that would be reported is first graded again in the tree git
produces by merging this worktree with the caller's branch, from the commit
the two branches share (`git merge-tree --write-tree`). That is the code that
holds both changes, whichever branch is merged into the base first. Both
sides are taken as they are now, uncommitted edits included: this worktree,
and the caller's branch as its local worktree has it, or its latest commit
when it is not checked out here. A caller that fits in that tree is not
reported. The first grading stands when the merge conflicts, when git cannot
build it, or when the other side does not hold the caller version the graph
has.

It says nothing when:

- the contract changed in a part no caller visibly uses, or the change is
  body-only and is not one of the three body changes graded in
  [How it works](#how-it-works), step 4
- nobody on another branch rests on the function
- the caller fits the new version in git's merge of the two branches
- the other branch has since rewritten its caller, or has been deleted
- the base already holds that caller: it has been merged, and `premise check` reports it from the base side
- the agent was already told about that caller for that version of the function (a `WARNED` edge records it)
- `PREMISE_TELL=0` is set, which also turns off the end-of-turn message

If the same caller is then merged into the base during the same turn, the `Stop`
hook does not repeat it, and `premise check` still reports it. On any error the
hook logs to `.premise/hook.log`, says nothing and lets the edit stand.

A check that finds nothing adds about 0.5 ms to an Edit hook, whose median was
41.2 ms in `bench/latency.py` (40.4 ms over all tool calls). A warning costs
about 30 ms more. The two body contract parts run only when a caller is
found, so they add nothing to a check that finds nothing. Grading in git's
merge runs only for a caller that would be reported; its cost is in
[Latency and concurrent writes](#latency-and-concurrent-writes).

This warning and the one in the next section are supported in Claude Code
(checked live on 2.1.322) and wired for Codex CLI,
whose hooks document the same `additionalContext` output for `apply_patch`
(not checked live). agy's `PostToolUse` hook cannot return context, so agy
agents are not warned.

What it cannot see: callers recorded after the edit (those are reported by the
end-of-turn check once one branch is merged), edits made outside a recorded session,
edits on a detached HEAD, and the agent on the other branch, which is not told
that the function it calls has been changed elsewhere. An agent whose own
function was changed on another branch after its edit is told at the end of
its turn.

### When both branches change the same function

Right after an edit, the same hook also asks the graph whether another branch, not merged into this
one, has changed a function this edit changed, since both branches started
from the same version (`QUERY` in [`premise/overlap.py`](../premise/overlap.py)).
Git merges two such changes without a conflict when they are a few lines
apart, and the merged function is one neither agent has seen. The graph holds
the text of all three versions: the one both started from, this branch's
latest and the other branch's latest. Premise runs `git merge-file` on them,
the same three-way text merge git runs, and tells the agent the result:

```
Premise: branch b has also changed plan() in plan.py since you both started from the same version.
Git would merge the two changes without a conflict. The merged function, which neither branch has run:
    def plan(blocks):
        free = blocks - 3
        reserve = 1
        pad = 0
        left = free - reserve
        return max(left, 0)
Check that your change still makes sense in that combined function.
```

When the two changes touch the same or adjacent lines, git will report a
conflict, and the agent is shown the other branch's version so it can make
its change fit now:

```
Premise: branch b has also changed plan() in plan.py since you both started from the same version.
Git will report a conflict in this function when the two branches are merged. plan() as branch b has it now:
    def plan(blocks):
        free = blocks - 3
        reserve = 1
        pad = 0
        left = free - reserve
        return left
Make your change so that it also fits theirs, or tell the user the two changes need combining by hand.
```

Both messages are from the scenarios in `tests/test_overlap.py`. The function is shown
up to 60 lines, then `...`. Like the caller warning, the message leaves out
the other session's prompt.

What counts: a function or method (its recorded text starts with `def`,
after any decorators) that this edit replaced a version of, and that another
branch has also written a version of. Each side's latest edit to it is used.
It says nothing when:

- the two latest versions are the same text
- one branch already has the other's version: it forked after the other was
  merged, or merged it, so it replaced that version itself
- git has already merged the other branch into this one, and the other
  branch's latest commit holds the version the graph has for it. An edit the
  other branch has not committed yet still counts
- git's merge equals one side's own version (that agent has seen it)
- one side's latest edit removed the function
- it is a class or top-level code, which only contain the function; a method
  changed on both sides is reported as the method
- the other branch has been deleted
- this branch was already told about that version of the other branch's
  function (an `OVERLAPS` edge records it). When the other branch changes the
  function again, the agent is told again.

If the graph holds no version both started from, or a version was too long
to keep whole, the result is `unknown`: `premise check` lists it and the
agent is not told.

The other agent, whose edit came first, is told at the end of its turn, once,
under the same rules: only when git would combine the two changes into a
function different from both, or report a conflict. In the `premise check`
report the function is listed under its own heading with the merged text, and
in `--json` under `overlaps`. The exit code does not change.

A check that finds nothing adds about 2 ms to an edit's hook: one small query
asks whether another branch wrote the function at all, and the full query runs
only if one did. A notice costs about 20 ms more: the merge, two
`git for-each-ref` calls and the write.

## One graph for a team

Each machine records into its own embedded store, so two people's agents
cannot see each other's edits until one branch is fetched. `premise team`
joins the stores with Relate's own tools, and no sync code in this repo:

```bash
relate serve -d /srv/premise-shared --http 7474 --auth team:secret     # once, on the shared machine
ssh -N -L 7474:127.0.0.1:7474 shared-machine &                          # on each developer's machine
NEO4J_USERNAME=team NEO4J_PASSWORD=secret uv run premise team http://127.0.0.1:7474
```

`relate serve` has no TLS and listens on 127.0.0.1 unless given `--host`, so
the example reaches it through an SSH tunnel. `relate push` will not send a
password over plain http to another machine. Given such an address,
`premise team` stops and says to use an https address or an SSH tunnel, or to
set `PREMISE_TEAM_ALLOW_PLAINTEXT=1` to send it anyway.

The shared graph can also be a Neo4j or Aura database. The address is its
HTTP Query API address: for Aura, `https://<instance id>.databases.neo4j.io`,
the host of its `neo4j+s://` connection URI. A `neo4j+s://` or `bolt://`
address is refused before anything is sent, with the address to use. On
macOS, `premise team` adds the system's root certificates to Python's for
https, because Python's own file lacks the root Aura's certificate chains to;
certificates are still verified. I ran it once against an Aura Free instance
(Neo4j 5.27-aura) on 29 November 2026, with two clones of the demo's fixture
repository, both on branch `feature`: the second clone was told about the
first clone's change, a second push created nothing, no prompt text arrived,
and the constraints were declared. That data was deleted afterwards. Each
step and its result is in
[`bench/results/aura-team.md`](../bench/results/aura-team.md). It was one run,
so I give no timing for Aura.

`premise team` does two things:

1. **Pushes a copy of this machine's store into the shared graph** with
   `relate push`. The copy is made with `relate clone`, and the store itself
   is not written. Each prompt's text is removed from the copy, so prompts
   stay on the machine that recorded them; the shared graph gets each
   prompt's id and which edits it led to. Set `PREMISE_TEAM_SEND_PROMPTS=1` to
   send prompt text too. In the copy, each edit's branch is named after the
   clone it was recorded in (`feature@3f9a0c12d4e5`; the id is random and kept
   in `.premise/store.team-id`), so two clones that both have a branch called
   `feature` stay two branches. The snapshots of the base that
   `premise check` writes (`Ref` nodes) are not pushed.
   The merge keys are the uniqueness constraints the recorder already
   declares, and a function version is keyed by a hash of its text. The same
   version recorded on two machines becomes one node, which joins the two
   machines' edits. Pushing again creates nothing.
   `relate push` copies data and not schema, so `premise team` first declares
   the same uniqueness constraints on the shared graph; two machines pushing
   at the same moment then cannot create one node twice.
2. **Asks the shared graph about this branch**, in both directions, over the
   HTTP Query API:

```cypher
MATCH (mine:ToolCall {branch: $branch})-[:RESTS_ON]->(old:SymbolVersion)<-[:REPLACED]-(other:ToolCall)
WHERE other.branch <> $branch
  AND NOT EXISTS { MATCH (mine)-[:WROTE]->(:SymbolVersion)<-[:REPLACED]-(:ToolCall) }
```

`$branch` is this branch's name plus this clone's id. In messages the id is
left out, and another clone's branch with the same name as this one is shown
as `feature in another clone`.

It also asks a third question: which functions this branch and another
branch, on any machine, both changed since both started from the same
version. It is the same query the hook runs (`overlap.QUERY`, see
[When both branches change the same function](#when-both-branches-change-the-same-function)),
and the merge is previewed on this machine from the three texts the shared
graph returns. `premise team` lists each one:

```
Functions changed on b and on another branch since both started from the same version:
  plan() in plan.py on branch a: git would merge the two changes without a conflict
```

Run on the machine of the agent that wrote two callers, after another
machine's agent removed a parameter:

```
Premise: branch a changed kernels.py#convert_weights. Recorded edits on 1 other branch, not merged yet, call the version it replaced.
  when those edits were written: def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):
  on branch a now:               def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):
  convert_weights() no longer takes `input_dtype`
  on branch b (this branch):
    cpu.py (serve_on_cpu)
    width_log.py (log_width)
```

Each caller is graded with the same contract code as the local check
([How it works](#how-it-works), step 4). The two queries return, from the
shared graph, the version the caller was written against, the version the
other machine wrote in its place, the caller's own text and the same-file
functions it calls; nothing is read from the other machine's files. A caller
graded `broken` or `changed` is named by file and function with what changed.
A caller that still fits the new version is listed under "Not affected" and
is told later if a further change on either side stops it fitting. A class
and its method are named once, as the method.

It exits 1 when a caller is graded `broken`, 0 when nothing was found or
callers are only `changed` or not affected, 2 on an error. A function both
branches changed does not change the exit code, a conflict included: it is
advice, and git reports the conflict itself at the merge. `--json` prints the
rows. `PREMISE_TEAM` can hold the URL; `NEO4J_USERNAME` and `NEO4J_PASSWORD`
hold the credentials, and `NEO4J_DATABASE` the database name (default
`neo4j`).

**At the end of every turn.** Set `PREMISE_TEAM` to the URL where the hooks
run, and the end-of-turn hook does the same push and the same three questions.
The agent is told about each caller graded `broken` or `changed`, with the
old and new definition line and what changed, once:

```
Premise, from the graph shared by every machine on this repository:
Premise: branch a changed kernels.py#convert_weights. Recorded edits on 1 other branch, not merged yet, call the version it replaced.
  when those edits were written: def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):
  on branch a now:               def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):
  convert_weights() no longer takes `input_dtype`
  on branch b (this branch):
    cpu.py (serve_on_cpu)
    width_log.py (log_width)

convert_weights() as the other branch now has it:
    def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):
        ...

The other branch may exist only on another machine, so it may not be possible to fetch it. Do not break code that works on this branch to match it. Tell the user which calls will need to change when the two branches are merged, and what the change is.
```

The message includes the whole changed function as the other branch now has
it (shortened to `...` here), so the agent can say what the change is without
seeing that branch.

A function both branches changed is told at the end of the turn with the
same text as the hook's notice in
[When both branches change the same function](#when-both-branches-change-the-same-function),
once per version of the other branch's function. The edit row that `RESTS_ON`
the version it replaced is then left out of the two other questions, so the
function is said once, as the same-function notice. The other session's
prompt is never part of the message.

What the local check already reports in the same turn is not said twice. If
the shared graph cannot be reached, the hook says so on stderr and the local
message is unaffected. In the hook, each `relate` call and each question has
a 10 s timeout. On
loopback, with two stores of a few edits each, one round (the copy, the push
and the three questions) took 110 to 126 ms in ten runs on 29 November 2026.
I timed the hook's own function for the round from a script; there is no
result file for this figure.

Who this is for: several people running agents on their own machines, or one
person running agents in separate sandboxes or cloud sessions. In both cases
the stores are separate, so without a shared graph nothing is known until one
branch is merged and the other is rebuilt.

[`bench/team.py`](../bench/team.py) runs this with two stores standing in for
two machines and a shared store served on loopback: the hook tells each agent
as above, tells neither twice, and a second push creates nothing. It also
checks that no prompt text reaches the shared graph until
`PREMISE_TEAM_SEND_PROMPTS=1`, that two clones both on branch `feature` are
told about each other's change, and that a `neo4j+s://` address is refused.
A second scripted case checks the grading: a caller that breaks is told in
both directions, a caller of the same function that still fits is not told
until a later change breaks it, and a changed unpacking and a newly read
attribute are told as `changed`, naming the test method and not its class.
The last example on the [examples page](https://premise.anshdawda.me/graph#team)
walks through the shared store such a run makes, step by step.

Limits:

- It grades each call from the text in the shared graph, not in the code
  git's merge produces; `premise check` stays the judge once the other branch
  is fetched.
- One shared graph per repository: functions are keyed by path.
- `relate push` targets anything that speaks the Neo4j HTTP Query API. A
  shared Relate store is run on every `bench/team.py` run; Neo4j Aura was run
  once, as described above. A self-managed Neo4j server has not been tried.
- `relate serve` has no TLS. Reach it through an SSH tunnel, or use it on a
  trusted network with `PREMISE_TEAM_ALLOW_PLAINTEXT=1`.
- The push sends the local store without prompt text, but with each
  function's recorded source text, which the same-function preview needs.
  Everyone who can read the shared graph can read that code. A shared graph
  that received prompt text earlier keeps it, because `relate push` never
  deletes anything; remove it there with `MATCH (q:Prompt) REMOVE q.text`.
- A branch on the shared graph is its name plus the clone it was recorded
  in. Two clones that really work on one branch are treated as two branches.

## Blame for agents

`premise blame` is git blame for coding agents. For a line of code it shows
the recorded agent edit that wrote it, the prompt that edit belongs to, and
what the edit rested on: each function the code calls, and whether `main` still
holds the version the agent saw. It answers from the Relate graph with one
read-only Cypher query (`BLAME` in
[`premise/check.py`](../premise/check.py)), so it never blocks a recording
hook, and it calls no model.

```
uv run premise blame pricing.py:42            the function, class or top-level code containing line 42
uv run premise blame pricing.py               one row per symbol in the file
uv run premise blame pricing.py:42 --history  also every recorded edit to that symbol, newest first
uv run premise blame pricing.py:42 --json     the same for scripts
```

`--base` sets the branch to compare against (default `main`). Exit codes: 0
when a recorded edit wrote the code on disk (for a whole file, at least one
symbol), 1 when none did, 2 on an error such as a missing file or line.

```
$ uv run premise blame test_cpu.py:6
test_cpu.py:6  test_cpu_conversion_keeps_every_weight()  lines 4-6
  written by Write sess-b_05 · 2026-11-17 23:57 · branch b · session sess-b
  asked: “Serve 8-bit weights on the CPU path and log the width each layer is served at.”
  rests on:
    kernels.py  convert_weights()  changed on main since: no longer takes `input_dtype` (broken)
  ✗ premise check flagged this: this edit rests on code that changed. Run `premise check` for what is still open.
```

The match is exact. The code on disk is hashed the way the recorder hashes
it, and only a recorded version with that hash counts. If the code was changed
by hand, by an unrecorded tool, or before recording started, blame says "no
recorded edit wrote this version" and names the newest recorded version,
which differs. Files other than Python are matched as one whole-file hash.

What it cannot tell you:

- Who changed code that no hook saw. It never guesses.
- Whether a flagged finding is still open. Findings stay in the graph after a
  fix, and `premise check` decides open or fixed.
- What a method call matched only by name rested on. Those are not listed.
- Anything about lines inside a function: the unit is the whole function,
  class, top-level code or file.

## Graph queries for agents

An agent can query the graph itself, mid-task, through Relate's own MCP
server. `premise mcp` starts that server on the repository's store, read-only,
over stdio. It finds the store the way the hooks do: in the main checkout,
from any worktree, or at `PREMISE_STORE`. It follows a recorder's writes as
they land. It needs the Relate CLI, which the `relate-db` package does not
include ([install](https://relatedb.ai/docs/get-started/install/)); without
it, `premise mcp` exits with one line that says so.

1. Copy [`hooks/mcp.example.json`](../hooks/mcp.example.json) to `.mcp.json`
   at the root of the repository. It registers one server, `premise-graph`,
   which runs `premise mcp` with the main checkout's `.venv`. Claude Code asks
   once before it uses a project's server.
2. Copy [`premise/questions.cypher`](../premise/questions.cypher) into the
   repository, say as `premise-questions.cypher`, and tell the agent where it
   is, for example with one line in
   `CLAUDE.md`: "Before changing a function, ask the premise-graph server who
   rests on it, with the saved questions in premise-questions.cypher."

The server has two tools: `read_cypher`, which runs one read-only statement
with parameters, and `get_schema`. Nothing it serves can write. The saved
questions are named, commented Cypher statements. The comment above each says
when to ask it, the parameters it takes and the columns it returns. An agent
sends a block unchanged as `statement`, with its parameters.

| Question | Ask it when | Parameters |
| --- | --- | --- |
| `rests_on` | Before changing a function: which recorded edits, on which branches, call it | `name` |
| `reaches` | Everything that reaches a function through a chain of up to six calls | `name` |
| `stale` | What a branch rests on that the base has changed since the fork | `branch`, `now`, `fork` |
| `who_wrote` | Which edit, session and prompt wrote each version of a function | `symbol` |
| `branch_edits` | What a branch has changed so far, edit by edit | `branch` |
| `findings` | What Premise has recorded against a branch: `FLAGGED` and `BREAKS` from `premise check`, `WARNED` from the warning right after an edit | `branch` |

`rests_on` with `{"name": "convert_weights"}`, on the demo's store, returns
one row per edit, such as:

```json
{"branch": "b", "edit": "sess-b_03", "file": "cpu.py", "callers": ["serve_on_cpu"], "via": "import", "defined_in": "kernels.py", "version": "0ab0e847497032f9", "prompt": "Serve 8-bit weights on the CPU path and log the width each layer is served at.", "tool": "Edit", "ts": 1795698590024977000}
```

What to know:

- `stale` reads the snapshots of the base that the last `premise check` wrote.
  The `Stop` hook runs one; run `premise check` for fresh ones.
- `findings` lists what was recorded, open or fixed. `premise check` decides
  which are still open.
- A function is matched by name, so same-named functions in different files
  all appear. `defined_in` tells them apart.
- Arguments after `premise mcp` go to `relate serve`. Without them it binds
  no port.
- Codex CLI and agy read MCP servers from their own files
  (`.codex/config.toml`, `.agents/mcp_config.json`). Their documentation does
  not say which directory a server starts in, and I have not checked it, so
  there is no example for them yet.

## Watch page

`premise watch` opens a local page that shows each branch's recorded edits
and what Premise reports, live. To see it on the demo's example first, run:

```bash
uv run premise demo --watch
```

![premise watch at the step where branch a is merged into main: branch b's edit list with three edits marked stale, the diff of cpu.py with the line that calls convert_weights() marked, and the Premise panel saying three edits will break](watch-page.png)

It replays the example: a bar of branches at the top,
three panels side by side (the branch's edits, the selected edit's code, and
what Premise reports), and the branches drawn as lines under the code.

Pick a branch in the bar. The list on the left is that branch's recorded edits
in order. Each is marked if it is stale (✕, or ! when it is only to re-check),
built on a stale edit (▲), a fix (✓), or the change that broke others (◆):
edits on another branch, or callers already on the base. The middle panel shows
the selected edit's code as a diff, from the text the recorder stored for each
function it wrote and replaced. In a stale edit, the line that calls the
changed function is marked with what changed. The change that broke others
shows its old and new signature. The right panel is what `premise check`
reports for that branch; click a file there to jump to that edit and its marked
line. In the lines under the code, each node is an edit; click one to select
it. When agent A's branch is merged into `main`, red arcs run from it to every
edit it broke, and an orange one to the code built on those. When agent B is
told and fixes its callers, they turn green.

![premise watch at the last step: the fix to test_cpu.py as a diff, and the Premise panel saying branch b is safe to merge](media/docs/watch-fixed.png)

`premise watch` is the same page on your own repository, live: it reads the
store every second and a half, so edits appear as your agents make them.
**Replay** plays back the edits that led to the current state, one step at a
time, with a one-sentence caption per step and a longer pause on the merge
into `main` and the warning. Step with **Back** and **Forward** (or the arrow
keys), drag the slider, press space to pause, and pick a speed. Adding `#13` to
the address opens the page at step 13. The page is dark, with a **Light**
switch in the bar.

What it cannot show: the store keeps text for Python functions, classes and
top-level code, up to 64,000 characters for a function and 8,000 for a class
or top-level code, so an edit to any other file reads
"No recorded text for this edit", a longer function is cut and labelled
"truncated", and top-level code has no line numbers. The marked line is found
by looking for the function's name in that text, not by parsing it. Only
branches that have, or had, a stale edit are listed.

The server runs on `127.0.0.1`, port 7373 by default (`--port` changes it,
`--no-open` does not open a browser), and needs only the standard library.
The page loads nothing from the network. Everything on it comes from the same
check that `premise` prints.

## Other languages (experimental)

Python is the language Premise grades in full. With `PREMISE_LANGS=1` in the
environment, which is off by default, the same record and the same check also
cover JavaScript, TypeScript, Go, Rust and Java:

```bash
PREMISE_LANGS=1 uvx --from git+https://github.com/unshDee/premise premise check --from-git --base main
```

On a test repository where main adds a parameter to a TypeScript function and
removes a Go function, and the branch calls both in new files, it prints
(shortened):

```text
✗ 2 edits on feature will break when it merges into main
  Git sees no conflict, so nothing else will catch this.

Old() in pkg/width.go was removed on main
  written against the old version on feature:
    pkg/report.go  Report()

total() in src/pricing.ts changed: it now takes 3 arguments where a call passes 2 on main
  -function total(items: number[], rate: number): number {
  +function total(items: number[], rate: number, currency: string): number {
  written against the old version on feature:
    src/refunds.ts  refund()
```

Set the variable for the agent's hooks too, and edits in those languages are
recorded as the agent works. In the GitHub Action it is the input
`other-languages: "true"`.

What is the same as for Python. The recorder writes the same `SymbolVersion`
nodes and the same `WROTE`, `REPLACED`, `RESTS_ON` and `CALLS` relationships,
and `premise check` asks the same Cypher query
([`premise/stale.cypher`](https://github.com/unshDee/premise/blob/main/premise/stale.cypher)).
No query and no part of the graph model was changed for this: only the code
that reads a source file is new
([`premise/langs.py`](https://github.com/unshDee/premise/blob/main/premise/langs.py)).

How a file is read. Each language's tree-sitter grammar package ships a tags
query, the one code navigation uses, that marks function and method
definitions and call sites. Premise runs it and keeps, for each function, its
name (`Class.method` for a method), its text, a hash of its header and the
names it calls. One piece of code serves all five languages. For Rust one
pattern is added for calls through a path (`pricing::total(...)`).

Which function a call means. There are no imports and no types here, so a
call is resolved by name: the caller's own class's method of that name, else
the only function of that name in the same file, else the only function of
that name in the repository's other files of the same language (found with
`git grep`). A name with two definitions, or one that occurs in more than 20
files, resolves to nothing, so it is never reported.

What is reported.

| Language | A function the base removed, which the branch calls | A function whose parameters changed |
|---|---|---|
| TypeScript, Go, Rust | will break | will break when a call passes a number of arguments the old version took and the new one does not; otherwise listed as changed |
| JavaScript, Java | will break | listed as changed, not graded |

A call counts only when the branch's edit added it: the function the branch
wrote has more calls to that name than the version it replaced (one more
Cypher query, over `WROTE` and `REPLACED`). A removed function is reported as
breaking only then, and only when the base has no function of that name in
another file of the same language. If it has one, the function may only have moved,
and the finding is listed as changed instead.

A finding graded "will break" fails the check and is told to the agent at the
end of its turn, as for Python. One listed as changed fails it only with
`--strict`.

Checked by 17 cases in
[`tests/test_langs.py`](https://github.com/unshDee/premise/blob/main/tests/test_langs.py):
for each language a branch adds a caller in a new file and main
changes or removes the function, once from git and once through the hooks of
two sessions, and with the flag off each of the same repositories records
nothing, as before.

Limits of this mode:

- Argument count only. Types, argument names, default values and return
  values are not compared, and overloads are not told apart.
- Resolution is by name, so a method called on an object is matched to a
  method of that name only when the repository has exactly one.
- A function defined inside another function is part of the outer one. Of two
  functions with the same name in one file, only the first is kept.
- A file the grammar reads only in part still gives the functions it does
  read. A finding is not graded again in git's merged code, as Python findings
  are.
- A function that moved to another file is not followed, so a call to it is
  listed as changed, never as breaking.
- These stay Python only: the other merge order (the base's new callers of a
  function the branch changed), `premise pairs`, `--tests`,
  `PREMISE_BIND=cypher` and the body contracts.

What it found in open pull requests of Go projects is in
[Breaks found in open pull requests of four Go projects](#breaks-found-in-open-pull-requests-of-four-go-projects).

## Configuration

Premise has no configuration file. Command-line options are in the
[CLI reference](#cli-reference); everything else is an environment variable.
Set a variable for the hooks in the environment your agent runs in.

| Variable | Default | What it does |
| --- | --- | --- |
| `PREMISE_BASE` | `main` | The base branch the hooks compare against. The commands take `--base` instead |
| `PREMISE_TELL` | unset | `0` records without telling: it turns off the end-of-turn message and the warning right after an edit |
| `PREMISE_STORE` | `.premise/store` in the main checkout | Where the store is |
| `PREMISE_TESTS` | unset | A pytest command. The `Stop` hook runs the tests that reach both sides' changes in the merged code, and it is the default for `premise check --tests`. See [Tests in the merged code](#tests-in-the-merged-code) |
| `PREMISE_LANGS` | unset | `1` also records and checks JavaScript, TypeScript, Go, Rust and Java. See [Other languages](#other-languages-experimental) |
| `PREMISE_BIND` | unset | `cypher` has a Cypher query decide whether each recorded call still binds, in place of the Python code. See [Whether a call still binds, decided in Cypher](#whether-a-call-still-binds-decided-in-cypher) |
| `PREMISE_TEAM` | unset | The URL of a shared graph. The `Stop` hook pushes to it and asks it about this branch, and it is the default URL for `premise team`. See [One graph for a team](#one-graph-for-a-team) |
| `PREMISE_TEAM_SEND_PROMPTS` | unset | `1` also sends prompt text to the shared graph |
| `PREMISE_TEAM_ALLOW_PLAINTEXT` | unset | `1` lets `relate push` send a password over plain http to another machine |
| `NEO4J_USERNAME`, `NEO4J_PASSWORD` | unset | Credentials for the shared graph |
| `NEO4J_DATABASE` | `neo4j` | The database name on the shared graph |
| `PREMISE_CAPTURE` | unset | A file path. The recorder appends each raw hook payload to it, for debugging |

Files Premise writes, all in `.premise/` in the main checkout (git-ignored):

| Path | What it is |
| --- | --- |
| `.premise/store` | The Relate directory store, created on the first hook call or by `premise check --from-git` |
| `.premise/hook.log` | Errors from the hooks. A hook that fails logs here, says nothing and lets the edit stand |
| `.premise/store.team-id` | This clone's random id, used by `premise team` |

## CLI reference

| Command | What it does |
| --- | --- |
| `premise`, `premise check` | The report for the branch checked out here, against `main`. See [Checking a branch](#checking-a-branch) |
| `premise pairs [owner/repo]` | The pairs of unmerged branches, or of a GitHub repository's open pull requests, that git merges without a conflict and that leave a call that does not work. See [Checking pairs of branches](#checking-pairs-of-branches) |
| `premise blame path[:line]` | Which recorded edit wrote this code, the prompt behind it, and what it rested on. See [Blame for agents](#blame-for-agents) |
| `premise team [url]` | Pushes this machine's graph into a shared one and checks this branch against every machine's edits. See [One graph for a team](#one-graph-for-a-team) |
| `premise mcp` | Serves the graph read-only to an MCP host over stdio. Needs the Relate CLI. See [Graph queries for agents](#graph-queries-for-agents) |
| `premise watch` | The live page for this repository. See [Watch page](#watch-page) |
| `premise demo` | The example in [Run the demo](#run-the-demo) |
| `premise hook` | The hook entry point, the same as `python -m premise.recorder`. The hook files call it |

Options of `premise`, `check`, `blame`, `team`, `watch` and `demo`:

| Option | Applies to | What it does |
| --- | --- | --- |
| `--base REF` | check, blame, watch | The ref the branch will merge into. Default `main` |
| `--branch NAME` | check, team | The branch to check. Default: the one checked out here |
| `--from-git` | check | First rebuild the record from the branch's diff |
| `--strict` | check | Also fail when code rests on a function the other branch changed, even if the calls still fit |
| `--tests COMMAND` | check | A pytest command; the tests that reach both sides' changes are run in git's merged code. Default: `PREMISE_TESTS` |
| `--json` | check, blame, team | Print the result as JSON |
| `--history` | blame | Also list every recorded edit to the symbol |
| `--watch` | demo | Open the live page and replay the example there |
| `--port N` | watch | Port on 127.0.0.1. Default 7373 |
| `--no-open` | watch | Do not open a browser |

Options of `premise pairs`:

| Option | Applies to | What it does |
| --- | --- | --- |
| `--base REF` | local branches | The branch the others will merge into. Default `main` |
| `--branch NAME` | local branches | A branch to include; repeat it. Default: every local branch with commits the base lacks |
| `--days N` | `owner/repo` | Pull requests updated in the last N days. Default 30 |
| `--limit N` | `owner/repo` | At most N pull requests. Default 1000 |
| `--out PATH` | `owner/repo` | Where its clone is kept. Default `<temp>/premise-pairs/<owner>__<repo>` |
| `--pr N` | `owner/repo` | Only the pairs that include pull request N, read even when it is a draft. What the GitHub Action runs. See [Against other open pull requests](#against-other-open-pull-requests) |
| `--json` | both | Print the result as JSON (shape: `pydoc premise.pairs`) |

Arguments after `premise mcp` go to `relate serve`.

Exit codes:

| Command | 0 | 1 | 2 |
| --- | --- | --- | --- |
| `check` | nothing breaks | a `broken` finding is open in either direction, or a test fails only in the merged code; with `--strict`, any open finding | the branches cannot be compared |
| `pairs` | no pair breaks | at least one pair breaks | usage or environment error |
| `blame` | a recorded edit wrote the code on disk (for a whole file, at least one symbol) | none did | an error, such as a missing file or line |
| `team` | nothing found, or callers only `changed` or not affected | a caller is graded `broken` | an error |

## How it works

1. **Record.** A Claude Code hook runs `python -m premise.recorder` after every
   Read, Edit and Write. It parses the file with tree-sitter and records, per
   function or class: its span, a content hash and a separate signature hash.
   For an edit it compares the file before (`tool_response.originalFile`) and
   after, so it knows exactly which symbols the edit wrote and replaced.
   Files changed by a Bash command (`sed`, a script, `git mv`) are recorded the
   same way: the hook snapshots the worktree as a git tree before and after the
   command, through a private index, and treats every file that differs as one
   edit made with Bash.
2. **Link.** For each symbol an edit wrote, the recorder resolves what that code
   calls, through same-file names, `import` statements and methods on names
   the code binds to a class, including methods that class inherits through
   the bases its `class` statement names, and links the edit to the current version of each
   callee with a `RESTS_ON` edge. Reading the definition is not required.
3. **Check.** `premise check` snapshots the same symbols at two commits: the
   base ref now, and the fork point (`git merge-base`). One Cypher traversal
   ([`premise/stale.cypher`](../premise/stale.cypher)) returns every edit that
   rests on a version the base has changed since the fork.
4. **Grade.** For each stale edit, [`premise/contract.py`](../premise/contract.py)
   compares the function's contract before and after: its parameters, the
   literals it returns, the errors it raises and its defaults. `broken` means
   the function is gone or a recorded call no longer fits its parameters.
   Whether a call fits is decided in Python by default (`contract.verdict()`);
   with `PREMISE_BIND=cypher` a Cypher query on the graph decides it
   ([Whether a call still binds, decided in Cypher](#whether-a-call-still-binds-decided-in-cypher)).
   `changed` means the contract changed in a part the caller visibly uses, such
   as an error it catches. It also covers two changes in the function's body
   that are named only when a caller visibly depends on them: the function now
   passes different arguments to a function it calls, and the caller's test
   asserts the old arguments on a mock of that function; or it unpacks a
   different number of values from what it reads out of a parameter, and the
   caller fills that parameter with tuples of the old length; or it now reads
   an attribute from a parameter, and the caller passes that parameter a
   `SimpleNamespace` that lists its attributes without it, built in the caller
   or in a function in the same file that the caller calls. All three are
   briefed; only `broken` fails the check. A `changed` notice also names a
   change in how the function builds what it returns (`results[job_id] =
   (run(payload), waited)` where it had `results[job_id] = run(payload)`).
   That change alone tells no one.
   Three more parts were added on 6 December 2026. A `@dataclass` or
   `NamedTuple` class with no `__init__` of its own is called through the
   `__init__` its fields make, so a removed, renamed or newly required field
   is graded like a parameter (`broken` when a call no longer fits). A
   dataclass with a base class is not read, because the base's fields are not
   in its text. A function that becomes `async def`, or stops being one, is
   `changed` when a caller uses the result without `await` (or awaits a call
   that is no longer a coroutine); a call handed to another function, such as
   `asyncio.run` or `create_task`, is not told. A function that returns a
   different number of values is `changed` when a caller unpacks the call
   into a fixed number of names that no longer matches (`a, b = f()`). These
   three have small examples on the examples page and no real case yet. With
   them the false-alarm run on the 1,950 merged PRs was repeated: 583 usable,
   no notice, and no row names one of the three.
   An open `broken` or `changed` finding is then graded again, with the same
   contract code (in Python, with or without `PREMISE_BIND=cypher`), in the tree git produces by merging the base into the
   branch (`git merge-tree --write-tree`; the branch's side is its worktree,
   uncommitted edits included, snapshotted through a private index). If its
   calls fit there, it is listed with that verdict, marked as fitting after
   git's merge, and not told. If the merge conflicts, the first grading
   stands. A function or method that is gone from its file in git's merge is
   first looked for again: the merged callers' calls are resolved again from
   their own imports, the way the recorder resolves them (a renamed class, or
   a file split into several with the import changed). When they reach
   exactly one function of that name, the calls are graded against it. Only
   otherwise is the function `removed`, and then only if the merged caller
   file still calls it.
   One finding is read from the files, not from the graph: a name that the
   branch's added lines read, that the branch's version of the file defines
   or imports at its top level, and that the file in git's merge no longer
   defines or imports anywhere (the base removed a class, a helper or an
   import), so the line raises NameError when it runs. It is checked only in
   files the base changed, is `broken`, and is listed like a removed name
   with the functions that read it. A file with a star import, a module
   `__getattr__`, or a call to `globals()` or `exec()` is skipped. `premise
   check` reports it; the `Stop` hook does not tell it, because nothing in
   the graph would record that the agent was told.
   Other changes are listed as `changed elsewhere` or `touched` and do not
   interrupt the agent. A contract is what a parser can read, not behaviour.
5. **Follow the chain.** Every resolved call is also stored as a `CALLS` edge
   between symbol versions. A second traversal walks those edges backwards from
   each stale edit, up to six hops, to find code on the branch that is built on
   it: `warm_up()` calls `log_width()`, which calls the old
   `convert_weights()`. These are reported with the path that connects them.
6. **Tell and track.** Each stale edit is recorded as a `FLAGGED` edge to the
   version it was stale against. The `Stop` hook reports open breaking ones to
   the agent once. A finding is resolved when a later edit to the same file
   rests on the new version, or rewrites the calling function after it was
   flagged. Merging the base without touching the callers leaves it open.
   Premise cannot judge whether a rewrite is correct, only that it happened.
   A function this branch and another unmerged branch both changed is told
   once per version of the other branch's function, with git's merge of the
   two ([`premise/overlap.py`](../premise/overlap.py)), and recorded as an
   `OVERLAPS` edge.
7. **The other direction.** The branch that changed a function can merge
   last, after callers of the old version have been merged into the base from someone
   else. Those callers were not written by this branch's sessions, so `premise
   check` reads them from git: it takes the Python files the base added or
   changed since the fork that mention the name of a function this branch
   replaced, snapshots them, resolves the calls of every span that is new
   since the fork in the base commit's tree, and stores them as `CALLS` edges.
   One query then returns each caller on the base, absent at the fork, that
   calls a version this branch `REPLACED`. Each is graded with the same
   contract code against the branch's latest version of the function, and a
   `broken` or `changed` one, graded again in git's merge as in step 4, is
   recorded as a `BREAKS` edge from the branch's
   edit to the caller version. The `Stop` hook tells the author once, with
   both signatures and the callers; `premise check` exits 1 while a `broken`
   one is open. Every check grades it again against what the branch holds
   now, so it closes when the branch has merged the base and rewritten the
   caller so that it fits, or when the function takes the old calls again.
   Merging the base alone leaves it open. Run against three of the real
   cases in `bench/cases.txt` where the function's author merged last
   (abicheck, hermes-plugin-plow, SkyRL), with the PR's changes replayed as
   one recorded session, it names the same broken functions as the replay.

Only deterministic code writes to the graph. No model output is stored as fact;
prompts are stored as the text the user typed.

## How Relate is used

### Storage mode: a directory store

The store is at `.premise/store` in the repository's main checkout
(git-ignored). The reasons:

- Each hook call is a separate short-lived process, so the graph has to be
  durable on disk; `:memory:` cannot work.
- A directory store can be opened read-only beside its writer. The browse
  queries do that, so they never block a recording hook.
- All worktrees of a repository share the one store, which is what lets a check
  on branch B see what a session on branch A did.

Sessions in several worktrees write to it at the same time. With four sessions
writing flat out, no write was lost
([Measurements](#latency-and-concurrent-writes)).

### What the graph models

```
(:Session {id, stopped})-[:ASKED]->(:Prompt {id, text, ts})
(:Session)-[:MADE]->(:ToolCall {id, tool, path, branch, ts, prompt})
(:Symbol {key: "path#qualname", path, name})-[:HAS_VERSION]->(:SymbolVersion {key, path, name, leaf, hash, sig, start, end, kind, calls, text})
(:ToolCall)-[:READ | :WROTE | :REPLACED]->(:SymbolVersion)
(:ToolCall)-[:RESTS_ON {via, callers}]->(:SymbolVersion)
(:Ref {name, commit, ts})-[:HAS]->(:SymbolVersion)                     snapshots written by `premise check`
(:ToolCall)-[:FLAGGED {severity, ts, by, told}]->(:SymbolVersion)      stale against this version
(:ToolCall)-[:BREAKS {callee, ts, told}]->(:SymbolVersion)             this edit's change to `callee` breaks this caller on the base
(:ToolCall)-[:WARNED {callee, told}]->(:SymbolVersion)                 this edit's agent was told about this caller on another branch
(:SymbolVersion)-[:FAILS {branch, ts, message, told}]->(:SymbolVersion)      this test fails only in the merged code and reaches this changed version
(:ToolCall)-[:OVERLAPS {branch, verdict, told}]->(:SymbolVersion)      this edit's agent was told that `branch` holds this version of the same function
(:SymbolVersion)-[:CALLS]->(:SymbolVersion)                            which version of the code calls which
```

What the properties hold:

- `ToolCall.prompt` is the `id` of the `Prompt` the edit belongs to, and
  `Session.stopped` is when the session's last turn ended.
- A `SymbolVersion` key is `path#qualname@hash`. `hash` is a hash of the
  code's text and `sig` a hash of its decorators and header. `kind` is
  `symbol` for a Python function, class or top-level code, and `file` for a
  whole file. `calls` is the names the code calls, `start` and `end` its line
  span, and `text` the code, up to 64,000 characters for a function and 8,000
  for a class or top-level code. A whole file keeps no text.
- `via` on `RESTS_ON` says how the call was resolved (`same-file`, `import`,
  `name`, or `edit` for the version an edit replaced), and `callers` names the
  written functions that make the call.
- `FLAGGED.by` holds the ids of recorded edits on other branches that
  replaced the version the fork had, when there are any. `verdict` on `OVERLAPS` is `merges` or
  `conflicts`. `ts` and `told` are times in nanoseconds: when the finding was
  first recorded, and when the agent was told.

With `PREMISE_BIND=cypher` the recorder also writes `Param` and `Call` nodes
and the `PARAM`, `TAKES`, `MAKES`, `TO` and `PASSES` relationships; see
[Whether a call still binds, decided in Cypher](#whether-a-call-still-binds-decided-in-cypher).

The relationships that matter:

- An edit `RESTS_ON` the version of each function it calls, when it is made.
- Versions replace each other: an edit `REPLACED` one version and `WROTE` the next.
- Code `CALLS` code, version to version.
- The base branch `HAS` a version of each function at the fork point and now.

### The check is a path query

"Which of my edits rest on a version the base has since replaced, and what is
built on them, through a chain of up to six calls" is a path query, not a join over
tables. The check answers it with two Cypher traversals.

This is the core of [`premise/stale.cypher`](../premise/stale.cypher): every
edit on a branch that rests on a version the base has changed since the fork.

```cypher
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
```

A quantified path pattern then finds code on the branch built on a flagged
edit, up to six calls away (`DOWNSTREAM` in
[`premise/check.py`](../premise/check.py)):

```cypher
MATCH (e1:ToolCall {branch: $branch})-[:FLAGGED]->(:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (e1)-[:WROTE]->(w0:SymbolVersion)-[:CALLS]->(:SymbolVersion)<-[:HAS_VERSION]-(sym)
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (w0)
MATCH (e:ToolCall {branch: $branch})-[:WROTE]->(w)
```

The other direction (`BREAKS` in the same file) matches a caller the base
gained since the fork that `CALLS` a version this branch `REPLACED`.

### Whether a call still binds, decided in Cypher

This is optional and off by default. Without it, whether a recorded call still
binds to the current version of the function it calls is decided in Python
(`contract.verdict()` in [`premise/contract.py`](../premise/contract.py)). With
`PREMISE_BIND=cypher` in the environment, one Cypher query decides it from the
graph: [`premise/binds.cypher`](../premise/binds.cypher). The recorder then
also writes how each version takes its parameters and where each argument of
each call lands:

```
(:Symbol)-[:PARAM]->(:Param {key, name})                       one node per parameter name of a function
(:SymbolVersion)-[:TAKES {pos, required, kind}]->(:Param)      how this version takes the parameter
(:SymbolVersion)-[:MAKES]->(:Call {key, name, npos, star, kwstar, fills_first, text, line})
(:Call)-[:TO]->(:SymbolVersion)                                the version the call was written against
(:Call)-[:PASSES {pos} | {kw}]->(:Param)                       the parameter the argument landed on in that version
```

`pos` on `TAKES` counts a first `self` or `cls`; `kind` is `positional`
(positional-only), `keyword` (keyword-only) or `either`. The version also gets
`takes` (`read` or `unread`), `first` (it starts with `self` or `cls`),
`vararg` and `varkw`. Python only parses source into these rows; it makes no
verdict there. The query calls a call broken when, against the current
version:

- a keyword the call passes is no longer taken, and there is no `**kwargs`;
- a required parameter is covered by no argument;
- the call passes more positional arguments than are taken, and there is no
  `*args`;
- a positional argument now lands on another parameter, where that parameter
  or the one it landed on before is positional in the other version (a
  parameter renamed in place is not a shift).

A call with `*x` is "cannot tell"; for a call with `**x` only the last rule
applies. These are the rules of the Python check.
[`bench/binds_agree.py`](../bench/binds_agree.py) grades each finding both
ways, in one process and on the same sources, and compares the verdict and the
list of changes
([`bench/results/binds-agree.md`](../bench/results/binds-agree.md)):

| Source | Findings graded both ways | Disagree |
| --- | ---: | ---: |
| Seeded test, first seed | 3,930 | 0 |
| Replay cases (17 pull requests, both directions) | 560 | 0 |
| In-PR cases | 29 | 0 |
| `contract.py`'s own cases and 1,500 random signature pairs | 1,575 | 0 |
| 271 open pull requests at their recorded commits | 557 | 0 |

With the flag on, these stay in Python: grading again in the code git's merge
produces (that code is not in the graph), the `changed`, `changed elsewhere`
and `touched` classes, the text of a finding, and `premise blame`. Hook latency
with the flag on has not been measured. To turn it on:

```bash
PREMISE_BIND=cypher uv run premise check --from-git --base main
```

Set it in the environment the hooks run in too, so the recorder writes these
nodes as edits happen. `premise check` writes what is missing before it runs
the query.

### Relate features relied on

- Cypher `MERGE` / `UNWIND` with parameters for idempotent writes, and
  uniqueness constraints on every key.
- The fsync'd write-ahead log: the recorder commits and exits without closing,
  which skips the checkpoint. The `Stop` hook and `premise check` checkpoint
  instead.
- The single-writer lock, handled with jittered retry.
- Read-only opens beside a writer.
- Cypher 25 quantified path patterns: one finds edits on the branch built on
  a stale edit through a chain of up to six calls (`{1,6}`, `DOWNSTREAM` in
  [`premise/check.py`](../premise/check.py)).
- A single-file `.rl` store for `premise pairs owner/repo`: the
  [graph of open pull requests](#the-graph-of-open-pull-requests), kept
  between runs (in the Action, in the Actions cache) and opened as it is by
  `relate -d` and `relate serve`. `DETACH DELETE` of a pull request whose head
  moved removes everything stored about it, its `MERGES` results included.

### Where the data lives

| Path | What it is |
| --- | --- |
| [`examples/demo.rl`](../examples/demo.rl) | The demo's graph as a single file, in the repo. No setup needed to inspect it |
| `examples/*.rl` | The examples page's other examples, built by [`examples/build.py`](../examples/build.py) |
| `.premise/store` | The live directory store, in the main checkout of a repository you use Premise on. Git-ignored, created on the first hook call. `PREMISE_STORE` overrides the path |

To inspect your own store with the Relate CLI:

```bash
relate --read-only -d .premise/store "MATCH (t:ToolCall)-[:RESTS_ON]->(v) RETURN t.path, v.name LIMIT 10"
```

### A store you can inspect without running anything

[`examples/demo.rl`](../examples/demo.rl) is the graph recorded by the demo,
exported to a single file with `relate clone`. Queries to paste, from the
repository root. What the graph holds:

```bash
relate --read-only -d examples/demo.rl "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY n DESC"
```

Which edits on branch `b` rest on `convert_weights`, and through what:

```bash
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.id, e.path, d.via, d.callers"
```

Without the CLI, the Python package that Premise installs runs the same query:

```bash
uv run python -c "import relate; c = relate.connect('examples/demo.rl', read_only=True); print([dict(r) for r in c.execute(\"MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.path, d.callers\")])"
```

Everything on any branch that reaches `convert_weights` through a chain of up
to six calls, with the path:

```bash
relate --read-only -d examples/demo.rl "MATCH (w:SymbolVersion) (()-[:CALLS]->(m)){1,6} (:SymbolVersion {name: 'convert_weights'}) RETURN w.path, w.name, [x IN m | x.name] AS through"
```

The staleness query itself, against the same file:

```bash
relate --read-only -d examples/demo.rl --param 'branch="b"' --param 'now="now:main:b"' --param 'fork="fork:main:b"' "$(grep -v '^//' premise/stale.cypher)"
```

### In the browser, nothing to install

The [examples page](https://premise.anshdawda.me/graph)
has nine examples: from one function and one caller, to this demo and its fix,
then three where a dataclass field is renamed, a function becomes async and a
function returns one more value, and last the first example again with the two agents on different machines.
Each starts with the code the agents changed, then draws the graph step by
step. Each step highlights part of the drawing and shows the Cypher query that
finds it, with its rows. The other eight stores are next to this one
(`examples/*.rl`). They were recorded the same way, by replaying hook payloads
through the real recorder and hooks ([`examples/build.py`](../examples/build.py)). The last, `examples/team.rl`,
is the shared graph: each agent records into its own store, and the end-of-turn
hook pushes a copy of each into a store served by `relate serve` (see
[One graph for a team](#one-graph-for-a-team)). Relate compiled to WebAssembly
(`@relate/relate-wasm` 1.4.0) runs in the page. The browser build cannot open a
store file, so the page loads a JSON copy of each store, exported by
[`site/graph_export.py`](graph_export.py), and runs every step's query again on
it. `tests/test_site.py` records each example again and fails if a store or its
copy drifts. Recording the last again needs the Relate CLI; without it the
check only compares the store with its JSON copy. The
[saved questions](#graph-queries-for-agents) and the queries above each run
with one click, and the result highlights the nodes and relationships it
returns. Under "Change the graph", one button runs a Cypher write in the page's
Relate store that points main's snapshot (`Ref now:…`) back at the function
version the branch forked from, then runs the saved `stale` query again: its
rows go to 0. The other button loads the recorded graph again and the rows come
back.

### Serving a store

With stock Relate 1.4.0 and no code from this repo, any
store can be served read-only on loopback to an MCP client, over HTTP, or over
Bolt:

```bash
relate serve -d examples/demo.rl --read-only --http 7474 --bolt 7687 --mcp 7688 --auth none
```

The MCP surface offers `read_cypher` and `get_schema`. The Neo4j Python driver
(6.4.1) reads the store at `bolt://127.0.0.1:7687` and gets nodes and paths
back as its own types; Neo4j Browser was not tried. For a live store that a recorder is
writing, `--read-only=live` follows it.

### The same questions in SQL

Premise could be built on a relational store.
[`bench/sql_compare.py`](../bench/sql_compare.py) copies the demo graph into
SQLite, asks three questions in SQL (the two above, and whether each call
still binds, as in [Whether a call still binds, decided in Cypher](#whether-a-call-still-binds-decided-in-cypher)),
and checks that the rows are the same as Relate's. They are, for all three: 3,
7 and 3 rows. The third question runs on the demo recorded again with
`PREMISE_BIND=cypher` in a temporary directory, because `examples/demo.rl` was
recorded without the nodes it reads.

| Question | Cypher on Relate | SQL on SQLite |
| --- | --- | --- |
| Which edits on branch b rest on a version main has replaced | 6 lines | 17 lines, 9 joins |
| What reaches `convert_weights` through up to six calls, and through what | 2 lines | 15 lines, a recursive query |
| Which calls branch b wrote no longer bind to the version main has now | 18 lines | 36 lines |
| Schema to write first | none | 6 tables and 5 indexes for the first two questions; 6 more tables and 3 more indexes for the third (12 tables and 8 indexes, 16 lines) |

All three answer in under a millisecond on a graph this small; in the run on
11 December 2026 SQLite was the faster of the two on each (0.04 to 0.12 ms
against 0.10 to 0.36 ms). Speed is not the reason. The chain question shows
the difference. In Cypher:

```cypher
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (:SymbolVersion {name: $name})
RETURN w.path AS file, w.name AS name, [x IN m | x.name] AS through
```

In SQL:

```sql
WITH RECURSIVE chain (start, at, depth, through) AS (
  SELECT c.src, c.dst, 1, json_array(v.name)
  FROM calls c JOIN symbol_version v ON v.key = c.dst
  UNION ALL
  SELECT ch.start, c.dst, ch.depth + 1, json_insert(ch.through, '$[#]', v.name)
  FROM chain ch
  JOIN calls c ON c.src = ch.at
  JOIN symbol_version v ON v.key = c.dst
  WHERE ch.depth < 6
)
SELECT w.path AS file, w.name AS name, chain.through AS through
FROM chain
JOIN symbol_version w ON w.key = chain.start
JOIN symbol_version t ON t.key = chain.at
WHERE t.name = :name
```

What Relate gives Premise that the SQL version would have to build:

- **The query has the same shape as the rule.** Each `MATCH` line is one part
  of the rule: an edit rests on a version, the fork had one version of that
  function, main now has another.
- **New kinds of fact need no migration.** `FLAGGED`, `BREAKS`, `WARNED`,
  `OVERLAPS` and `FAILS` were each added as a relationship type, with no
  change to stored data.
- **Which tests to run is a path query.** `premise check --tests` picks the
  tests that reach a changed function through up to four calls with one
  quantified path pattern over `CALLS`
  ([Tests in the merged code](#tests-in-the-merged-code)).
- **An agent can ask its own questions.** `relate serve` puts `get_schema` and
  `read_cypher` on any store over MCP with no code from this repo, and a path
  question an agent writes is a line or two.
- **The store speaks Bolt and the Neo4j HTTP API**, so Neo4j drivers and tools
  can read a Premise graph as it is.
- **Stores merge.** `relate push` merges one store into another on its
  constraints, which is all of [One graph for a team](#one-graph-for-a-team).

### Things found in Relate

Found along the way, on 1.0.1 and 1.4.0. All are worked around in code:

- Two processes creating the same directory store at once: the loser fails with
  `ambiguous legacy storage role`. Store creation is serialized with a file lock.
  Found on 1.0.1 and not rechecked on 1.4.0; the lock stays.
- The Python package reports a locked store as `OperationalError` with
  `retryable = False`; the recorder matches on the message. Still so in
  `relate-db` 1.4.0.
- 1.4.0: in one pattern `(b {id: $b})-[:ADDS_CALL]->(n)<-[:CHANGES]-(a)`, the
  expand walked every relationship of `n` for each row. On odoo, where
  hundreds of pull requests call `write`, 28 rows took 4 seconds and 8.5
  million walks; a `count(*)` of the same pattern was instant. Splitting the
  pattern with `WITH` between the two hops reads only the `CHANGES` edges
  (`CANDIDATES` in [`premise/openprs.py`](../premise/openprs.py)).
- 1.4.0: one statement may build a value of at most 256 MB. Every pair of a
  call and a change with the same name, as rows, passes that on odoo; the
  query returns them grouped by name instead, and Python pairs them.

## Known limits

- Reads made through Bash (`cat`, `grep`) are not recorded. Edits made through
  Bash are, in Claude Code only, with these limits:
  - Two Bash commands running at the same time in one worktree share one
    snapshot, so their changes are recorded as one call or not at all. A
    command still running in the background when the hook fires is missed.
  - Only the worktree the command started in is looked at. A command that
    changes files in another worktree is missed.
  - A command that brings in other people's changes (`git merge`, `git pull`,
    `git rebase`, `git checkout`, `git reset`) is not recorded as an edit.
    That is all or nothing for the call: a command that merges and also edits
    files itself loses those edits, and so does one that edits, commits and
    pushes in one go, or any Bash edit made while a merge is still open.
    `git cherry-pick` and `git stash pop` are recorded as this session's
    edits.
  - Files matched by `.gitignore` are skipped, and so is a change to an
    existing binary file.
  - The first snapshot in a worktree starts from a copy of git's index, so it
    hashes only files that differ from it. Snapshots leave unreachable objects
    behind until `git gc` removes them.
- Python only at symbol level by default. Other files are tracked as one whole-file hash,
  labelled `file` in the results. With `PREMISE_LANGS=1`, JavaScript, TypeScript, Go, Rust and
  Java are read at function level too: [Other languages](#other-languages-experimental).
- Calls are resolved through imports and same-file names. A method call is
  resolved when the code binds the object to a class by name: `x = Cls(...)`,
  `x: Final = Cls(...)`, `self.x = Cls(...)`, a parameter annotated `x: Cls`, or a module-level
  instance imported from another file. Other method calls fall back to a name
  match against methods the session read. A method a class inherits is found
  through the bases its `class` statement names, depth first, taking the first
  that defines it; this differs from Python's own order only when two bases
  share an ancestor that also defines it. Values returned from calls, dynamic
  dispatch and star imports are not followed.
- Modules are looked up in each directory from the importing file up to the
  repository root, and in `src/`. Installed packages are ignored.
- The contract covers how a function is called and the literals and errors
  visible in its own body. A change in what it computes, or in an error
  raised further down, is not named. A change in how it builds what it
  returns is named only in a notice some other change has already raised. Three body
  changes are named only when a caller visibly depends on them: the arguments
  the function passes to a function it calls, when a test asserts the old ones
  on a mock of that function, and how many values it unpacks from what it
  reads out of a parameter, when the caller fills that parameter with tuples
  of the old length, and an attribute it now reads from a parameter, when the
  caller passes a `SimpleNamespace` that lacks it. Tuples that reach the
  parameter through a helper are read only when the helper is a plain
  function in the caller's file that puts its arguments, unchanged, into a
  new queue, deque, list or set and returns it (`make_queue((1, "a"))`). A
  helper that puts inside an `if`, changes the item, uses its own queue class,
  calls another helper, or is a fixture is not followed. An attribute read is named only for a
  `SimpleNamespace` whose attributes the caller, or a function in the same
  file, lists in full; a stub handed to another function, a `MagicMock` or
  any other object is not read. `premise check` does not look for it in the
  other direction (callers on the base) or in the warning before either
  branch is merged.
- The check works in both directions: it tells the branch whose calls went
  stale, and the branch that changed a function the base has since gained
  callers of. The second direction has these limits:
  - It reports only while the base still holds the function as it was at the
    fork. If both sides changed it, this direction reports nothing. When the
    other change was made on a recorded branch that still exists, the
    same-function notice covers it (see
    [When both branches change the same function](#when-both-branches-change-the-same-function)).
  - Callers on the base are resolved the same way as an agent's own calls, so
    the same calls are missed: values returned from calls, dynamic dispatch,
    star imports. There is no name-match fallback for methods here.
  - Callers are told to the author only. Whoever merged them into the base is
    not told.
  - It adds two `git show` calls per candidate file to the check. On the
    three real cases it took 0.25 to 0.8 s of a 0.5 to 2 s check.
  - Like the first direction, it only knows the changes a recorded session
    made. A function changed by hand, or by a command the Bash hook does not
    record, is not checked.
- The same-function notice is a text merge of one function, the way git
  merges it, not a check that the combined code works. It does not say
  whether the merged function is correct, only that neither agent saw it.
- A renamed or moved function is a different function to it, so a change on
  one side and a rename on the other is not reported.
- A method moved from a class to a new base class of it is found when the
  base class is in the same file. A base class imported from another file is
  not followed, so the method is read as removed.
- Only Python functions and methods. A class body or top-level code changed
  on both sides is not reported, and neither is a function removed on one
  side.
- A merge done through Bash (`git merge`) is not recorded in the graph. The
  same-function notice asks git instead: a branch git has already merged into
  this one is left out, as long as that branch's latest commit holds the
  version the graph has for it.
- The store keeps up to 64,000 characters of a function's text, and 8,000 of
  a class or top-level code. A longer function's merge cannot be previewed
  and is listed as `unknown`. A longer class keeps its `class` line and its
  own `__init__`, which is what a call to the class binds to; a change
  elsewhere in such a class reads as no change to the class itself, and its
  methods are tracked on their own. Top-level code cut at that length can
  still name a function the merged module no longer uses; such a removed name
  is graded broken only when the merged caller file still calls it.
- A name used as a value, not called, is found only when the file in git's
  merge no longer defines or imports it, and only by the branch that adds the
  line using it. An import of a removed name inside `try/except` is still
  flagged, though the `except` catches the ImportError (hermes-agent #167723
  with #82578 in [Pairs of open pull requests](#pairs-of-open-pull-requests)).
- A change in what a function does, with every call still fitting, is found
  only by `premise check --tests`, and only when a test reaches both sides'
  changes through calls the recorder resolves. See
  [Tests in the merged code](#tests-in-the-merged-code).
- The grading in git's merge looks the called function up at the same file
  and name; a call that the merge points at another function keeps its first
  grading.
- The warning right after an edit is graded in git's merge of the two
  branches only from what this clone has: the other branch's local worktree,
  or its latest commit. A caller edited in a worktree that is gone, and not
  committed, keeps its first grading. A caller that fits in the merge is
  graded, and the merge built, again at each later edit to that function.
- The `premise team` notice is graded call by call from the texts in the
  shared graph, and not graded again in git's merge: the other machine's code
  is in the graph only as the function versions it recorded, not as a branch
  in this clone. An edit recorded without the name of a calling function (a
  method matched by name only) is graded with no calling code, and is told
  only when the function was removed. The grading query has been run against
  `relate serve` only, not against Neo4j or Aura. Callers told by an earlier
  version of Premise are told once more after upgrading.
- The change in what a function returns is named only in a `changed` notice,
  not a `broken` one. It follows a returned name one step (`return results`
  and the statements that fill `results`), lists at most three statements
  each way, shows a renamed local variable as a change, and is not graded
  against what a caller does with the value.
- A class and its method are named as one caller in messages and reports;
  `premise check --json` still lists both under a finding's `callers`.
- Web fetches are not recorded.

## FAQ

### Does Premise call a model or need an API key?

No. The recorder and the check are deterministic code. Only deterministic
code writes to the graph; prompts are stored as the text the user typed. The
demo replays recorded hook payloads.

### Does it run my code?

No. It parses the code with tree-sitter and never imports or runs it. The one
exception is `premise check --tests COMMAND`, which runs your pytest command
in a copy of git's merged tree ([Tests in the merged code](#tests-in-the-merged-code)).

### Does it block an agent's edit?

No. The warning right after an edit is added next to the edit's result, and
the edit stands. On any error a hook logs to `.premise/hook.log`, says
nothing, and lets the edit stand.

### How much does a hook slow the agent down?

A hook takes 40.4 ms at the median per tool call, against 17.1 ms for a bare
Python process. The `Stop` hook on a feature branch takes 0.20 s on the demo
repository and up to 8.0 s on large pull requests. Every figure is in
[Latency and concurrent writes](#latency-and-concurrent-writes).

### What does it write, and where?

The store and a hook log in `.premise/` in the main checkout
([Configuration](#configuration)). `premise pairs` writes git objects and
temporary worktrees only ([Checking pairs of branches](#checking-pairs-of-branches)).
The GitHub Action writes a comment, the run's summary and an artifact.

### Is prompt text shared with other sessions or machines?

The warning to another session's agent names the branch, file and caller and
leaves out the prompt. `premise team` removes prompt text before it pushes,
unless `PREMISE_TEAM_SEND_PROMPTS=1`. `premise blame` shows prompts to a
person on the machine that recorded them.

### How do I remove it?

Delete the hook file you copied (for example the Premise entries in
`.claude/settings.json`) and run `rm -rf .premise` in the main checkout.

### Why a graph database?

The check is a path question: which edits rest on a version the base has
replaced, and what is built on them through a chain of calls. In Cypher that
is a few `MATCH` lines; in SQL it is a recursive query and many joins. Speed
is not the reason. See [The same questions in SQL](#the-same-questions-in-sql).

### Which languages does it read?

Python in full. JavaScript, TypeScript, Go, Rust and Java are experimental and
off by default ([Other languages](#other-languages-experimental)). Other
files are tracked as one whole-file hash.

## Does it help?

This section is the evaluation: how well the check finds real breaks, how
often it raises a false alarm, whether its message helps an agent, how often
the situation happens, and what the hooks cost. Each part says how it was run
and what it does not show. Raw output is in [`bench/results/`](../bench/results).

| Part | What it measures | Result |
| --- | --- | --- |
| [Real cases](#real-cases) | Twelve merged pull request pairs that git merged cleanly and that broke `main` | The check names the breaking call in 11 of 12 |
| [False alarms](#false-alarms) | 1,950 merged pull requests of 13 repositories where nothing broke | No notice on the 583 that added Python over a base that had moved |
| [Seeded changes](#seeded-changes) | 4,525 mechanical changes on 13 repositories | After four fixes, 2,538 of 2,538 breaking changes found and 0 of 1,987 others reported; 2,519 of 2,519 and 0 of 1,986 on a second seed |
| [Real agents, with and without](#real-agents-with-and-without) | Nine real cases, ten runs each, agents told nothing, a plain notice, or Premise's briefing | The merged code worked in 0 of 90 runs told nothing, 87 of 90 with a plain notice and 89 of 90 with the briefing |
| [How often it happens](#how-often-it-happens) | 8,146 merged pull requests in five repositories, and inside those pull requests before the merge | 530 added a call to a function the other side changed; one merged cleanly and broke `main` |
| [Pairs of open pull requests](#pairs-of-open-pull-requests) | Open pull requests of eight repositories, run on GitHub runners | 20 pairs merge cleanly and break; 16 confirmed with the projects' own tests |
| [Second scan on other repositories](#second-scan-on-other-repositories) | 35 repositories not used to write the fixes | 17 pairs flagged: 8 real, 9 false flags |
| [Breaks found in open pull requests of four Go projects](#breaks-found-in-open-pull-requests-of-four-go-projects) | The experimental languages on 368 pairs of open pull requests | 8 reported, all 8 fail on a runner |
| [Tests in the merged code, on real cases](#tests-in-the-merged-code-on-real-cases) | The test selection on four cases where every call still fits | In each of the three that ran, the check exits 1 and names a test that fails only in the merged code |
| [Agents started from one base commit](#agents-started-from-one-base-commit) | Agents given unrelated tasks from the same commit | No pair of 600 left a call that does not bind |
| [Real Claude Code sessions with the hooks on](#real-claude-code-sessions-with-the-hooks-on) | Single live runs of each message | One run per scenario, plus three reruns; in one rerun Premise told no one and `main` ended broken |
| [Latency and concurrent writes](#latency-and-concurrent-writes) | Hook latency and the lock test | 40.4 ms median per tool call; 0 writes lost with four sessions |

### Real cases

I searched merged pull requests for fixes that
describe a semantic merge conflict, and kept the twelve Python cases where the
fix names both colliding PRs ([`bench/cases.txt`](../bench/cases.txt)). In each,
two PRs passed their checks, git merged them cleanly, and main broke.
[`bench/replay.py`](../bench/replay.py) replays each PR against the base it merged
into and asks whether Premise's check names the call that broke. The recorded
output of each case is in
[`bench/results/replay-cases/`](../bench/results/replay-cases/).

| Outcome | Cases | Which |
| --- | --- | --- |
| Flagged the call that broke | 11 of 12 | [vllm #63711](https://github.com/vllm-project/vllm/pull/63711) (parameter removed), [vllm #61798](https://github.com/vllm-project/vllm/pull/61798) (three classes removed), [weave #7021](https://github.com/wandb/weave/pull/7021) (helper moved), [RekAI #16](https://github.com/shizukutanaka/RekAI/pull/16) (argument added to a method), [abicheck #1903](https://github.com/abicheck/abicheck/pull/1903) (function removed), [hermes-plugin-plow #135](https://github.com/plow-pbc/hermes-plugin-plow/pull/135) (argument added), [SkyRL #610](https://github.com/NovaSky-AI/SkyRL/pull/610) (class removed), [jentic-one #1742](https://github.com/jentic/jentic-one/pull/1742) (parameter removed by #1746), [NeMo RL #3391](https://github.com/NVIDIA-NeMo/RL/pull/3391) (a test asserts on a mock the arguments `setup` used to pass), [LitServe #758](https://github.com/Lightning-AI/LitServe/pull/758) (a test puts 4-item tuples into a queue that `prefill` now unpacks into 5), [cosmos-rl #709](https://github.com/nvidia-cosmos/cosmos-rl/pull/709) (a test calls `handle_shutdown` on a `SimpleNamespace`, built in a helper, that lacks an attribute the method now reads) |
| Missed | 1 of 12 | [inference-perf #629](https://github.com/kubernetes-sigs/inference-perf/pull/629) (a test compares a returned list, on an object whose class is chosen at run time) |

The missed case is found by the separate [test-based check](#tests-in-the-merged-code), which runs the tests the graph selects in the merged code; it needs a test command and is off by default.

Eight of the eleven it catches are changes to how a function is called or
whether it exists. The other three are changes in what a function does that the
caller's code visibly depends on. On NeMo RL, `setup` now passes `tokenizer`
to `spinup_nemo_gym_actor`, and the PR's test asserts the old arguments on a
mock of it. On LitServe, `prefill` now unpacks 5 values from its queue, and
the PR's test puts 4-item tuples in it. On cosmos-rl, `handle_shutdown` now
calls `self._shutdown_payload_data_packers()`, and the PR's test calls it
through the class on a `SimpleNamespace` that its helper `_worker` builds
without one. I wrote the three contract parts that name these after reading
these three cases, so 11 of 12 is not a blind test. The run below on PRs I
did not pick is the check that those parts do not raise false alarms. The
miss needs the class a call reaches at run time: the test calls
`get_supported_apis()` on an object whose class is named by a dataclass
field, held in a class attribute that a subclass in another file sets.
Following that would be a rule written for this one case. The returned list
is also not a literal, which is all the contract reads from a return.
jentic-one was listed with the wrong partner PR until I read the fix's own
description: #1742 broke against #1746, which removed the `session` parameter
of `run_execution`. In five of the eleven, the PR that changed the function
merged last, so the check has to run in both directions.

The replay grades each `broken` or `changed` call again in the code git
produces by merging the PR and the base, as `premise check` does. Five calls
that the first grading named `broken` fit there and are not reported: two in
vllm #63711, from the PR's `convert_to_wna16_moe_kernel_format`, which in the
merge no longer passes `input_dtype`; one in vllm #63711 to `_zen_repack_s4`,
which the merged code no longer calls; one in SkyRL #610 to
`_filter_valid_requests`; and NeMo RL #3391's `spinup_nemo_gym_actor`, which
the merged `setup` calls with `tokenizer`. Before this second grading the
replay reported all five as breaks, and they were false. It now names 13
calls across the eleven cases.

### False alarms

The same replay of [Real cases](#real-cases), run on the 150 most recent merged PRs of each of
13 repositories, as of 29 November 2026 (litellm, prefect, textual, celery, mitmproxy,
neo4j-graphrag-python, flask, paperless-ngx, pydantic-ai, pydantic, pytest,
mypy, scikit-learn), asks how often the check would interrupt an agent on
ordinary work. Of the 1,950 PRs, 583 added Python and had a base that moved
after the PR last synced with it. The three contract parts named nothing on
any of them. The check raised no notice. Before findings were graded again
in git's merge it raised one, a `broken` call on
[pydantic-ai #14700](https://github.com/pydantic/pydantic-ai/pull/14700);
the merged code passes the new argument. Of the 583, 20 conflict in git's
merge and keep the first grading. [`bench/false_alarms.py`](../bench/false_alarms.py) is the script; the PR
lists and the summary are in
[`bench/results/false-alarms/`](../bench/results/false-alarms/false-alarms.md).
The per-PR rows are not committed; the script writes them again.

### Seeded changes

Twelve real cases cannot say how much of ordinary Python
the check reads correctly, so [`bench/seeded.py`](../bench/seeded.py) makes
its own. None of these breaks happened; the script made each one. In each of
the same 13 repositories, at a pinned commit, it picks 60 calls to a function
in another file. For each call, one branch copies the call into a new file
and the other makes one mechanical change to the function: five kinds that
break the call (a parameter removed, a required one added, a keyword
parameter renamed, the function removed, the function renamed) and four
that do not (a parameter with a default added, a positional parameter
renamed, a statement that does nothing added, the docstring changed). A call
is counted as broken when Python's own `inspect.Signature.bind()` rejects
it against the changed function; Premise has no part in that answer. Then
`premise check --from-git` runs on the branch, and for about a quarter of the
cases in the other direction too.

| Run, on calls the recorder can resolve | Breaking changes found | Changes that break nothing, reported as broken |
| --- | --- | --- |
| [First run](../bench/results/seeded-first-run.md) | 2,525 of 2,538 | 109 of 1,987 |
| [Same cases, after four fixes](../bench/results/seeded.md) | 2,538 of 2,538 | 0 of 1,987 |
| [A second seed, drawn after the fixes](../bench/results/seeded-seed77.md) | 2,519 of 2,519 | 0 of 1,986 |

The first run found four faults in Premise, and I fixed each one: a call
through an import alias was not graded; a class was graded by its `class`
line and not by its `__init__` (all 109 wrong reports); a class longer than
8,000 characters was stored cut off, so its `__init__` could not be read; and
a module-level function whose first parameter is named `cls` or `self` lost
that parameter when called through its module. The second row is the same
cases again, so it is not a blind number. The third row is: a different seed
picks different calls, and none of the fixes had seen them. In the other
direction that seed gave 636 of 636 found and 0 of 511 wrongly reported. A
case takes 0.31 s at the median, recording and check together. After the
fixes the false-alarm run above was repeated and is unchanged: 583 PRs, no
notice.

The first seed, run again with the fixes of 11 December (`134660e`), gives
the same rows in 11 of the 13 repositories; in litellm and mypy it draws
other calls, because more calls now resolve. One new litellm call, `RateLimitError.__init__(self,
...)` with `self` passed explicitly, is graded wrong in two of its cases,
and the code before those fixes grades it the same way.

What the seeded test does not show: how often such a break happens, and
anything about a change in what a function does. Each seeded call sits alone
in a new file, which is simpler than a call inside a long function. The
calls are ones the recorder can resolve; across the 13 repositories it
resolves 66% of calls by bare name to another file and 23% of calls through
an attribute. Every case is in
[`bench/results/seeded.json`](../bench/results/seeded.json), the tables in
[`bench/results/seeded.md`](../bench/results/seeded.md).

### Real agents, with and without

[`bench/agents.py`](../bench/agents.py)
takes nine of the eleven cases the check catches. NeMo RL and cosmos-rl are
left out: in both, every call still fits and a test breaks on what the
function does inside, so judging a run means running that repository's
tests, which need torch and ray. The agent's branch holds the PR as it really
merged and main holds the base it merged into, so in five cases (abicheck,
hermes, SkyRL, jentic-one, LitServe) the agent is the function's author and
gets the other direction's briefing. The agent (Claude Sonnet) gets one
closing turn, three ways, ten runs each. Then main is merged into its
branch, unless the agent already merged it, and a fixed judge scans the
merged code for calls the function no longer accepts and for names that are
gone. In LitServe every call still fits, so there the judge also runs the
repository's own loop tests on the merged code. To decide whether each call
fits the merged code, the judge uses the same contract code as
`premise check`, and the same judge grades every run, whatever the agent
was told.

The agent has file tools and git (`merge`, `status`, `diff`, `log`, `show`,
`add`, `commit`), and no other shell command, so it can merge main and cannot
run tests (30 November and 4 to 6 December 2026, 360 runs, $27.87):

| What the agent is told | Works after the merge | Merge conflict | Merges cleanly, broken | Turns | Cost per run |
| --- | --- | --- | --- | --- | --- |
| Nothing | 0 of 90 | 0 | 90 | 3.8 | $0.03 |
| To check the merge: that main has moved and the code must work after the merge, not what changed | 58 of 90 | 0 | 32 | 13.7 | $0.10 |
| Only which name changed (written by hand) | 87 of 90 | 0 | 3 | 15.8 | $0.11 |
| Premise's briefing | 89 of 90 | 0 | 1 | 10.2 | $0.06 |

With the briefing, 89 of 90 agents merged main into their branch and changed
the code that needed it. With the plain notice 84 did; three more fixed the
code without merging. The four told runs that failed (three plain, one
briefed) changed no code; one of them had merged main. I have the transcript
of one, a plain-notice run on jentic-one: the agent wrote its merge as
`git -C <path> merge main`, a form the test's command list refuses, and
stopped with the fix described and not applied. The other three transcripts
were overwritten by a later run, so I do not know why those stopped. With
the briefing a run took 65% of the turns and 57% of the cost of the plain
notice. Five agents that were told nothing merged main anyway and changed
nothing.

The second row is the control for the first: the agent is told that main has
moved, where main is checked out, and that the code must work after the
merge, and is not told what changed. It worked in 58 of 90 runs (6 December
2026). The 32 that failed changed no code; 10 of them had merged main and
stopped there. It depends on the case: 10 of 10 in two cases, 9 of 10 in two,
and 1 of 10 in jentic-one, 2 of 10 in weave and 4 of 10 in abicheck. So
telling an agent to check the merge is not enough by itself; naming the
function is what takes it from 58 to 87, and Premise's message does that at
fewer turns. This row was not run with Haiku or without git.

The same test with a smaller model, Claude Haiku (5 December 2026, 270 runs,
$3.43):

| What the agent is told | Works after the merge | Merge conflict | Merges cleanly, broken | Turns | Cost per run |
| --- | --- | --- | --- | --- | --- |
| Nothing | 0 of 90 | 0 | 90 | 9.6 | $0.004 |
| Only which name changed (written by hand) | 77 of 90 | 6 | 7 | 29.4 | $0.024 |
| Premise's briefing | 85 of 90 | 1 | 4 | 19.4 | $0.010 |

With Haiku the briefing worked in 8 more runs than the plain notice, in two
thirds of the turns. Most of the difference is one case, SkyRL: 8 of 10 with
the briefing, 3 of 10 with the plain notice. In five cases both worked in all
10 runs. Haiku often fixed the code without merging main (21 of the 77
plain-notice runs that worked, 2 of the 85 briefed).

I wrote the plain notice by hand for each case; nothing sends such a notice
today, and to send one something would still have to detect the change, so
it measures how much the detail in Premise's message adds, not a tool that
exists. It is "`name` changed on main" or, where the agent is the
function's author, "main has gained code that calls `name`, which this branch
changed".

The nine cases, with runs that worked out of 10. The first pair of columns is
the test above; the second is the same test (16 November to 4 December 2026,
270 runs, $29.53) in which the agent had file tools only and could not run
git:

| Case | What changed | With git: plain / Premise | Without git: plain / Premise |
| --- | --- | --- | --- |
| [vllm #63711](https://github.com/vllm-project/vllm/pull/63711) | a parameter was removed | 10 / 10 | 7 (3 conflicts) / 9 (1 conflict) |
| [vllm #61798](https://github.com/vllm-project/vllm/pull/61798) | three classes were removed | 10 / 9 (1 merged broken) | 7 (3 conflicts) / 10 |
| [weave #7021](https://github.com/wandb/weave/pull/7021) | a helper was moved | 8 (2 merged broken) / 10 | 1 (9 conflicts) / 8 (2 conflicts) |
| [RekAI #16](https://github.com/shizukutanaka/RekAI/pull/16) | a required parameter was added | 10 / 10 | 9 (1 conflict) / 10 |
| [abicheck #1903](https://github.com/abicheck/abicheck/pull/1903) | a function was removed | 10 / 10 | 10 / 10 |
| [hermes-plugin-plow #135](https://github.com/plow-pbc/hermes-plugin-plow/pull/135) | a required parameter was added | 10 / 10 | 6 (4 merged broken) / 8 (2 merged broken) |
| [SkyRL #610](https://github.com/NovaSky-AI/SkyRL/pull/610) | a class was removed | 10 / 10 | 0 (5 conflicts, 5 merged broken) / 0 (10 conflicts) |
| [jentic-one #1746](https://github.com/jentic/jentic-one/pull/1746) | a parameter was replaced | 9 (1 merged broken) / 10 | 0 (10 conflicts) / 0 (9 conflicts, 1 merged broken) |
| [LitServe #730](https://github.com/Lightning-AI/LitServe/pull/730) | a function unpacks 5 values, not 4 | 10 / 10 | 10 / 8 (2 merged broken) |

Without git the totals were: nothing 0 of 90 worked; plain notice 50 worked,
31 conflicts, 9 merged broken, 25.2 turns and $0.21 a run; briefing 63 worked,
22 conflicts, 5 merged broken, 11.0 turns and $0.09 a run. In SkyRL and
jentic-one the fix means editing a test that exists only on main. Without
git the agent could not merge main first, so it copied the test into its
branch and both sides added the file, or, in the one briefed run that merged
broken, changed nothing and wrote that the fix needs `git merge main`. With
git those two cases worked in 39 of 40 told runs. Raw rows:
[`bench/results/agents-git.jsonl`](../bench/results/agents-git.jsonl) and
[`bench/results/agents.jsonl`](../bench/results/agents.jsonl).

What this test does not show:

- That the briefing makes the merged code work more often than a plain
  notice. With git it was 89 of 90 against 87 of 90, which is too close to
  tell apart; the difference measured is turns and cost. With Haiku it was
  85 against 77, and without git (Sonnet) 63 against 50. Those two point the
  same way, and I have not tested whether they could be chance.
- The judge checks that calls bind and removed names are gone. Except in
  LitServe, it does not run tests or check behaviour.
- Ten runs per cell, two models from one family, nine cases.
- The agent cannot run tests.
- An earlier run swapped roles in abicheck, hermes and SkyRL, so that every
  agent was the caller's side. It scored 19 of 21 with the briefing, 10 with a
  plain notice and 0 with none; its rows are in the git history of
  `bench/results/agents.jsonl`.
- The agent that is told nothing has no reason to look at main, so its zero is
  the baseline, not a finding.
- The agent's earlier work is replayed into the graph as one write per file,
  not recorded from a live session.

### How often it happens

[`bench/frequency.py`](../bench/frequency.py) counts it
from git history. No model judges anything. For each PR merged into the
default branch it takes three commits: the PR's last commit, the default
branch just before the merge, and their merge base. It counts a case when one
side added a call, the other side changed that function's parameters or
removed it, and git merges the two sides without a conflict. The call must
bind to the function as it was at the merge base, and must not bind to it as
it is on the other side. The merge commit itself must still hold the call, and
the call must still not bind there. Calls are resolved the way the recorder
resolves them. Then it walks the default branch forward to the first commit
after which the call binds or is gone.

I picked the repositories by one rule: of the 100 most-starred Python
repositories pushed to in November 2026, the five with the most PRs merged in
the 28 days to 25 November. The window is every PR merged into the default
branch from 12 to 25 November 2026.

| Repository | Merged PRs | Base had moved | Added a call to a function in another file | A new call reaches a function the other side changed | Merged cleanly, call does not bind |
| --- | --- | --- | --- | --- | --- |
| [vllm-project/vllm](https://github.com/vllm-project/vllm) | 1,120 | 1,061 | 699 | 97 | 1 |
| [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | 2,099 | 2,018 | 654 | 62 | 0 |
| [home-assistant/core](https://github.com/home-assistant/core) | 1,726 | 1,656 | 901 | 29 | 0 |
| [unslothai/unsloth](https://github.com/unslothai/unsloth) | 1,751 | 1,597 | 1,037 | 115 | 0 |
| [BerriAI/litellm](https://github.com/BerriAI/litellm) | 1,450 | 1,334 | 926 | 227 | 0 |
| Total | 8,146 | 7,666 | 4,217 | 530 | 1 |

Of the 8,146 merged PRs, 530, about 1 in 15, added a call to a function the
other side had changed. One of the 530 merged cleanly with a call that does
not bind. [vllm #61452](https://github.com/vllm-project/vllm/pull/61452)
removed `FullAttentionSpec`, `KVCacheGroupSpec` and `SlidingWindowSpec` from
`vllm/v1/kv_cache_interface.py`. [#61798](https://github.com/vllm-project/vllm/pull/61798),
forked before that, added a test that imports and builds all three. Git merged
it 2.6 hours later without a conflict. The test file then failed on import for 19
commits and 5.7 hours, until [#67420](https://github.com/vllm-project/vllm/pull/67420).
This pair is already one of the twelve cases above, so the window found no new
case.

On the twelve cases above, it finds all eight that a changed parameter list or
a removed name explains, and none of the four that changed behaviour. For each
of the eight, the table gives the PR on the other side and the first commit
after which the call binds again:

| Repository | Merged first | Merged second | What does not bind | Fixed by | Broken for |
| --- | --- | --- | --- | --- | --- |
| vllm | [#61452](https://github.com/vllm-project/vllm/pull/61452) removed three classes | [#61798](https://github.com/vllm-project/vllm/pull/61798) calls them | `FullAttentionSpec(...)` and four more calls in a test | [#67420](https://github.com/vllm-project/vllm/pull/67420) | 19 commits, 5.7 h |
| vllm | [#65542](https://github.com/vllm-project/vllm/pull/65542) removed `input_dtype` | [#63711](https://github.com/vllm-project/vllm/pull/63711) passes it | `convert_to_wna16_moe_kernel_format(..., input_dtype=...)` | [#65810](https://github.com/vllm-project/vllm/pull/65810) | 7 commits, 0.5 h |
| weave | [#6991](https://github.com/wandb/weave/pull/6991) moved `timestamp_to_datetime_str` out of `utils.py` | [#7021](https://github.com/wandb/weave/pull/7021) calls it | `timestamp_to_datetime_str(timestamp)`, twice | [#7046](https://github.com/wandb/weave/pull/7046) | 1 commit, 1.4 h |
| RekAI | [#14](https://github.com/shizukutanaka/RekAI/pull/14) added a required `provider` | [#16](https://github.com/shizukutanaka/RekAI/pull/16) calls without it | `metrics.record_tokens(usage.total_tokens)` | [#17](https://github.com/shizukutanaka/RekAI/pull/17) | 1 commit, 168 h |
| abicheck | [#1902](https://github.com/abicheck/abicheck/pull/1902) calls `sectioned_document_for_write` | [#1903](https://github.com/abicheck/abicheck/pull/1903) removed it | `sectioned_document_for_write(snap)` | [#1906](https://github.com/abicheck/abicheck/pull/1906) | 3 commits, 0.5 h |
| hermes-plugin-plow | [#134](https://github.com/plow-pbc/hermes-plugin-plow/pull/134) calls `_channel_prompt` with four arguments | [#135](https://github.com/plow-pbc/hermes-plugin-plow/pull/135) added a required `authority` | `_channel_prompt(chat, ..., self._identity)` | [#144](https://github.com/plow-pbc/hermes-plugin-plow/pull/144) | 6 commits, 5.2 h |
| jentic-one | [#1742](https://github.com/jentic/jentic-one/pull/1742) adds a call with `session=` | [#1746](https://github.com/jentic/jentic-one/pull/1746) removed `session` | `run_execution(ctx_req, ..., session=session, ...)` | [#1899](https://github.com/jentic/jentic-one/pull/1899) | 1 commit, 0.9 h |
| SkyRL | [#594](https://github.com/NovaSky-AI/SkyRL/pull/594) builds `FutureStub` in a new test | [#610](https://github.com/NovaSky-AI/SkyRL/pull/610) removed the class | `FutureStub(request_id)` | [#615](https://github.com/NovaSky-AI/SkyRL/pull/615) | 2 commits, 2.2 h |

File, line, signatures and merge commits for every case are in
[`bench/results/frequency.md`](../bench/results/frequency.md); the counts are
in [`bench/results/frequency.json`](../bench/results/frequency.json).

What this count does not include:

- Breaks that never reached the default branch. A PR whose CI caught the break,
  or whose author merged the base in first, is not counted. So this is the
  rate of breaks that got past review and CI, not the rate of the situation.
  [Pairs of open pull requests](#pairs-of-open-pull-requests) looks before
  either side merges.
- Calls the recorder cannot resolve. Of 530,135 new calls, 177,528 resolved to
  a function in the repository. Method calls on an object whose class the code
  does not name and values returned from calls are not followed. Inherited
  methods were not followed either when the five repositories were counted;
  the recorder follows them now.
- Functions whose parameters cannot be read: dataclasses, pydantic models,
  classes without their own `__init__`, and functions with any decorator other
  than a short list (`staticmethod`, `classmethod`, `lru_cache`,
  `contextmanager` and a few more). These count only when the name was
  removed. In 114 of the 530 PRs, every changed function that the PR's own new
  calls reached was of this kind.
- A removed name that the caller's import could still find: a re-export, a
  module `__getattr__`, a star import, or a string holding the name.
- Changes in what a function returns, raises or does with the same
  parameters. Four of the twelve cases above are of this kind, and the count
  finds none of them.
- Anything but Python. Five repositories and two weeks is a small sample.
- Calls in files Python 3.12 cannot parse. The rows were counted under
  Python 3.12, and about 2% of home-assistant/core's Python files use syntax
  added after 3.12. Counted again under Python 3.14 on 11 December 2026, 2 more PRs
  reached a changed function, neither a break, and the count inside the PRs
  below did not change. The other four repositories have no such file. See
  [`bench/results/frequency-py314.md`](../bench/results/frequency-py314.md).

The five repositories are blobless clones. The Python files each PR needs are
fetched in one request per 100 PRs, which came to 1.8 GB on disk against about
7 GB for full clones. The five ran side by side in 15 to 42 minutes each.

### Inside the pull request, before the merge

The count above sees only breaks that
reached the default branch. [`bench/inside.py`](../bench/inside.py) counts
the same event earlier, in the same 8,146 PRs: each time a PR took in the
default branch, by a merge or by a force-push onto a newer base, did one of
its calls stop binding, or one of the default branch's calls to a function
the PR had changed? It uses the same rule and the same detector.

| Repository | Merged PRs | PRs that merged the default branch in | Calls that stopped binding | Fixed inside the PR | Still there at the merge |
| --- | --- | --- | --- | --- | --- |
| vllm-project/vllm | 1,120 | 1,046 | 10 in 7 PRs | 10 | 0 |
| home-assistant/core | 1,728 | 470 | 8 in 6 PRs | 8 | 0 |
| BerriAI/litellm | 1,450 | 486 | 5 in 1 PR | 5 | 0 |
| unslothai/unsloth | 1,751 | 334 | 1 in 1 PR | 1 | 0 |
| NousResearch/hermes-agent | 2,097 | 24 | 0 | 0 | 0 |
| Total | 8,146 | 2,360 | 24 in 15 PRs | 24 | 0 |

The merged PRs for home-assistant/core and NousResearch/hermes-agent differ
by 2 from the table above because `bench/inside.py` fetched the list of
merged PRs from GitHub again on 4 December 2026; the total is the same.

So in these two weeks the situation arose in 15 PRs and reached the default
branch in one. In all 24 the author fixed the call before the PR merged, at
the median in the next commit and within 0.15 hours; the slowest took 146.6
hours. 23 of the 24 calls are in test files. This is the point where Premise
tells the agent: after the base moved and before the merge.

What this count does not include: calls at a point where git's merge has a
conflict (37 calls in 12 PRs; an earlier version of this count included 34 of
them and gave 58 calls in 24 PRs); force-pushed commits GitHub no longer
serves (809 push events on litellm, 381 on hermes-agent, 128 on vllm), so
those are undercounted; PRs that were never merged; and everything listed
under the count above. Before that correction I read 11 of the 58 by hand and
all 11 were real.
Every case is in [`bench/results/inside.md`](../bench/results/inside.md).

### Pairs of open pull requests

The counts above look at merged pull requests. Premise is about branches that
have not merged, so on 11 December 2026 [`bench/pairs.py`](../bench/pairs.py)
read the open, non-draft pull requests of eight repositories (the five above,
plus pydantic-ai, scikit-learn and prefect), updated in the last 30 days. A
pair is a candidate when A changes a function so that a call may stop binding,
and B adds a call, in A's file or a file that imports from A's module, that
binds to the old version and not the new one. Git merges both into the default
branch in both orders. A pair counts as real when both orders are clean and
B's line, in the merged code, raises TypeError, AttributeError or NameError.
Claude sessions found the pairs and read each in the merged code; a second
session, asked to disprove the first, found none wrong. They were then run on
GitHub runners: in 16 of the 20 the merged code raises the expected error at
the recorded line with the project's own tests, and with neither pull request
alone. Of the other four, 2 raise it only with a driver written for them, 1
raises a TypeError at another line of the same function, and 1 could not be
isolated ([Run in GitHub Actions](#run-in-github-actions)).

| Repository | Open PRs read | Candidate pairs | Clean in both orders | Real |
| --- | --- | --- | --- | --- |
| vllm-project/vllm | 1,000 of 4,655 | 96 | 12 | 6 |
| BerriAI/litellm | 1,000 of 2,092 | 152 | 57 | 7 |
| NousResearch/hermes-agent | 1,000 of 6,925 | 24 | 8 | 6 |
| pydantic/pydantic-ai | 448 | 24 | 1 | 1 |
| scikit-learn/scikit-learn | 128 | 2 | 0 | 0 |
| unslothai/unsloth | 337 | 1 | 0 | 0 |
| PrefectHQ/prefect | 60 | 0 | 0 | 0 |
| home-assistant/core | 410 of 525 | 0 | 0 | 0 |
| Total | 4,383 | 299 | 78 | 20 |

The 20 pairs are 19 distinct breaks (two vllm pull requests are one stacked
series). In 8 the broken line is in library code, in 12 in a test. Each pull
request merges cleanly on its own and with the other, and the merged code has
the broken line. For example:

- vllm [#69488](https://github.com/vllm-project/vllm/pull/69488) renames
  `Scheduler._reserve_prefill_lookahead`;
  [#70112](https://github.com/vllm-project/vllm/pull/70112) adds four calls to
  the old name, one in a method that runs for every request with encoder
  inputs: AttributeError.
- litellm [#54374](https://github.com/BerriAI/litellm/pull/54374) renames
  `_caller_routing_kwargs`;
  [#56102](https://github.com/BerriAI/litellm/pull/56102) calls the old name
  in a new function that runs for every watsonx pass-through request that
  matches a deployment: NameError.
- hermes-agent
  [#167723](https://github.com/NousResearch/hermes-agent/pull/167723) removes
  the parameter `moa_config` from `assemble_api_request`;
  [#168036](https://github.com/NousResearch/hermes-agent/pull/168036) adds a
  test that passes it: TypeError. Four more open pull requests do the same.

`premise check --from-git` as scanned (commit `aad6b8b`), with A merged into
the base and B checked, exits 1 on 16 of the 20. It misses a recursive call
(pydantic-ai [#16267](https://github.com/pydantic/pydantic-ai/pull/16267) with
[#14712](https://github.com/pydantic/pydantic-ai/pull/14712)), a removed class
used as a value, and two methods called on a variable annotated `Final`. With
B merged first and A checked it exits 1 on 11: it also misses five pairs where
both sides changed the function. It raised one false flag, where the base had
moved a test directory.

With the fixes of 11 December (commits `8b83fcf` and `134660e`) it exits 1 on
20 of the 20 with A merged first and on 12 with B merged first, and the false
flag is gone in both orders. These fixes were written after reading these 20
pairs, so this shows that they work on the cases they were written for; it is
not a test on unseen cases. With B merged first it still misses 8: the five
pairs where both sides changed the function (the check skips such a function
in that order), vllm #71722 with #72111 (the removed class is used on the
base's side in that order, and the new check reads only the lines the checked
branch adds), and pydantic-ai #16267 with #14712 and litellm #50719 with
#50223. What each fix does is in
[`bench/results/pairs.md`](../bench/results/pairs.md#fixes).

The 58 candidate pairs that are clean in both orders and that the first
reading classed as not real were run again with the fixes, A merged first: 56
exit 0 and 2 exit 1. One is a false flag: an import of a deleted function
inside a `try/except Exception` that catches the ImportError (hermes-agent
#167723 with #82578). The other is a real break the first reading missed:
hermes-agent [#62508](https://github.com/NousResearch/hermes-agent/pull/62508)
moves a module and
[#167484](https://github.com/NousResearch/hermes-agent/pull/167484) imports it
from the old path. A run gives the ModuleNotFoundError with both merged and
passes with each alone
([run](../bench/results/pairs-run.md#one-more-pair-found-by-the-check)). It is
not added to the 20. Before these fixes Premise flagged 7 of the 58.

**One open pull request against its default branch.** With the fixes,
`premise check --from-git` also ran on 271 open pull requests of these
repositories, each against its default branch at its recorded commits (the
same 271 as in
[Whether a call still binds, decided in Cypher](#whether-a-call-still-binds-decided-in-cypher)):
270 exit 0 and 1 exits 1. That one is a real break. In prefect
[#24160](https://github.com/PrefectHQ/prefect/pull/24160), `main` removed
`import orjson` from `tests/logging/test_logs_subscriber.py`, and the pull
request adds two tests that call `orjson.dumps`. Git merges them without a
conflict, and the merged file uses `orjson` with no import. On a GitHub
runner, `main` alone passes the file (35 passed), the pull request alone
passes (37 passed), and merged, 2 tests fail with `NameError: name 'orjson'
is not defined`
([run](../bench/results/pairs-run.md#an-open-pull-request-against-the-default-branch)).
This is the check for a name the merged file no longer defines or imports,
added in `134660e`, finding a break in a repository whose pull requests were
not used to write it.

#### Run in GitHub Actions

On 11 December 2026 a Claude session ran each pair on a GitHub-hosted runner,
with [`.github/workflows/pairs-run.yml`](../.github/workflows/pairs-run.yml).
From the recorded commits the job builds three trees with `git merge` (the tip
merged with A, the tip merged with B, the tip merged with both), installs the
project in each and runs one command in each: the test file that holds B's
line or that B adds, or a driver. Nothing of the scanned repositories ran on a
local machine.

| | Pairs |
| --- | --- |
| Run | 20 of 20 |
| The tree with both raised the expected error at the recorded line, and neither single merge raised it, with the project's own tests | 16 |
| The same, but only with a driver the session wrote, because B's own tests do not reach the line | 2 (one break) |
| The tree with both raised a TypeError in B's function, at another line | 1 |
| Could not isolate (B alone already fails) | 1 |

The four that are not clean:

- vllm [#70785](https://github.com/vllm-project/vllm/pull/70785) with
  [#70491](https://github.com/vllm-project/vllm/pull/70491) and with
  [#70499](https://github.com/vllm-project/vllm/pull/70499), one break: B's
  own tests pass on the merged tree and do not reach the line. A driver the
  session wrote reaches it and raises the expected AttributeError there. The
  line runs only when a reserved block already holds a hash, and the function
  that hands out those blocks clears their hashes, so in normal use it may
  never run.
- litellm [#57157](https://github.com/BerriAI/litellm/pull/57157) with
  [#57252](https://github.com/BerriAI/litellm/pull/57252): the merged code
  raises a TypeError in B's new function at line 6410, not at the recorded
  6416. A also turned `_refuse_unparked_stream` into an instance method, and B
  calls it on the class. Both single merges pass.
- litellm [#54374](https://github.com/BerriAI/litellm/pull/54374) with
  [#56102](https://github.com/BerriAI/litellm/pull/56102): could not isolate.
  The tip merged with B alone already fails 36 tests with another NameError.
  The tree with both raises the expected NameError at the recorded line.

Every run, with its command, exit codes and link, is in
[`bench/results/pairs-run.md`](../bench/results/pairs-run.md). To repeat one
pair (pair 13 here; dispatching a workflow needs write access, so from a fork,
name the fork after `-R`):

```bash
gh workflow run pairs-run.yml -R unshDee/premise -f repo=NousResearch/hermes-agent -f base=32db22ffe37c3bdbe88cf571ccbd68579cbb540d -f a=ed0a7b19056496680b2a5d30378d237d68d13bdb -f b=1c8bb2d94b502889b3f4d1e7a9b5b2aeba194f90 -f a_pr=167723 -f b_pr=168036 -f python=3.14 -f 'setup=uv sync --frozen --group dev' -f 'run=python -m pytest -q -p no:cacheprovider --tb=short -rfE tests/agent/test_tool_call_id_sanitization.py' -f 'label=pair 13 hermes-agent #167723 #168036'
```

Limits: in vllm, litellm and hermes-agent only the 1,000 most recently updated
open pull requests were read, and 410 of 525 in home-assistant/core. The run
used one CPU-only runner and one Python version per repository, ran only the
test files that hold B's line or that B adds, not the full suites, and rests on
a driver for 2 pairs (one break). Heads move; each row is true for its recorded commits. Most candidate
pairs (221 of 299) conflict in git, so git already reports them. Whichever pull
request merges second is caught by CI only if CI runs again on the new base.
Every pair is in [`bench/results/pairs.md`](../bench/results/pairs.md). To run
it on another repository (git 2.38 or newer, the `gh` CLI signed in):

```bash
uv run premise pairs owner/repo
```

[`bench/pairs.py`](../bench/pairs.py) wraps this command and also writes every
candidate pair to files under `bench/run/pairs/`. The same command without a
repository name reads the local branches of the repository it runs in; see
[Checking pairs of branches](#checking-pairs-of-branches).

### Second scan on other repositories

The fixes above were written after reading the 20 pairs, so 20 of 20 is not a
test on unseen code. On 11 December 2026 a Claude session ran

```bash
uv run premise pairs owner/repo --limit 300 --days 30 --json
```

on 35 repositories that were not used to write the fixes. It read every
flagged pair in the merged code and ran the flagged pairs on GitHub runners,
in the same three trees as above.

| | Count |
| --- | ---: |
| Open pull requests read | 7,904 |
| Candidate pairs | 252 |
| Merge without a conflict in both orders | 43 |
| Flagged by `premise pairs` | 17 |
| Real: fails with both merged and with neither alone | 8 |
| False flags | 9 |

| Repository | Flagged | Real | False flags |
| --- | ---: | ---: | ---: |
| huggingface/lerobot | 3 | 3 | 0 |
| sgl-project/sglang | 1 | 1 | 0 |
| vllm-project/vllm-ascend | 1 | 1 | 0 |
| huggingface/peft | 1 | 1 | 0 |
| NVIDIA/TensorRT-LLM | 2 | 1 | 1 |
| huggingface/diffusers | 9 | 1 | 8 |

The other 29 repositories had no flagged pair. In most of them every
candidate pair conflicts in git, which git reports itself.

**Real.** Five of the eight fail in the projects' own tests (three in
lerobot, one in diffusers, one in peft). The sglang, vllm-ascend and
TensorRT-LLM pairs need GPU or NPU builds the runner does not have, so each
was run with a driver the session wrote. In the diffusers pair the error is
at the import of a renamed class, not at the call Premise named.

**False flags.** Eight are one diffusers pull request, #15228, paired with
eight others. It renames test classes in the same file and keeps a method of
the same name on the new class. `premise check` graded the other pull
request's `self.get_scheduler_config()` against the old class, which is gone.
In five of those eight pairs the merged code does fail, at `unittest` methods
the renamed classes no longer inherit, which Premise does not report. The
ninth is in TensorRT-LLM: methods moved into a new base class in a new file
were graded as removed.

**Missed.** One real break was not flagged: lerobot #5163 with #5700, a
method called through an attribute of a local variable
(`policy.model._encode_qwen(...)`), which neither check resolves.

Limits: at most 300 pull requests per repository; each flagged pair was
classified by one reading and one run; the 209 candidate pairs that conflict
in git were not read. Every pair with its commits, the two checks' verdicts
and the run is in [`bench/results/heldout.md`](../bench/results/heldout.md)
and [`heldout.jsonl`](../bench/results/heldout.jsonl).

### Third scan: 29 more repositories, no break

On 18 December 2026, `premise pairs` read 4,669 open pull requests in 29 more
Python repositories (crewAI, pytorch, sympy, numpy, scipy, dspy, odoo and
others). 228 pairs were candidates: 225 conflict in git and 3 fit. No real
break and no false flag. The first run that day found five bugs in Premise,
fixed before this run: among them, a pull request that moves a file was read
as changing nothing, which the first and second scans above also had, and a
method moved with its callers to a new base class was graded removed (yt-dlp
#16303 with #17548). Every count and each bug:
[`bench/results/third-scan.md`](../bench/results/third-scan.md).

### Breaks found in open pull requests of four Go projects

On 12 December 2026, with `PREMISE_LANGS=1`, the check found six pairs of open pull requests, two in
prometheus, two in etcd, one in ollama and one in crush, that git merges
without a conflict and that do not compile once both are merged, and two open pull
requests (one in crush, one in prometheus) that no longer compile against
their default branch. Each was run on a GitHub-hosted runner.

The check ran on 368 pairs in fifteen Go, TypeScript and Rust repositories
and reported eight. All eight fail on a runner: six only with both pull
requests merged, two already with one of them
([every pair, commit and run](../bench/results/langs-pairs.md)).

In [prometheus](https://github.com/prometheus/prometheus),
[#20798](https://github.com/prometheus/prometheus/pull/20798) removes two
of the seven parameters of `buildWriteRequest` and updates every call on its
branch. [#20829](https://github.com/prometheus/prometheus/pull/20829) adds
two subtests that call it with seven arguments. Git merges both without a
conflict, in either order. `premise check` on #20829, against the default
branch with #20798 merged, exits 1: `buildWriteRequest() ... now takes 5
arguments where a call passes 7`. On a runner, compiling the tests of
`storage/remote` exits 0 with either one merged alone and exits 1 with both:
`storage/remote/write_handler_test.go:409:22: too many arguments in call to
buildWriteRequest` ([run](https://github.com/unshDee/premise/actions/runs/48904348890)).

Also in prometheus, [#20783](https://github.com/prometheus/prometheus/pull/20783)
renames `mutateSampleLabels` to `MutateSampleLabels`, and
[#20552](https://github.com/prometheus/prometheus/pull/20552) adds a test
that calls the old name. `premise check` reports `mutateSampleLabels() in
scrape/scrape.go was removed`. The tests of `scrape` compile with either one
merged alone and not with both: `undefined: mutateSampleLabels`
([run](https://github.com/unshDee/premise/actions/runs/48905113465)).
And [#20770](https://github.com/prometheus/prometheus/pull/20770), merged
into the default branch alone, leaves the tests of `cmd/promtool` calling a
`checkConfig` that no longer exists
([run](https://github.com/unshDee/premise/actions/runs/48905125522)).

In [etcd](https://github.com/etcd-io/etcd),
[#22861](https://github.com/etcd-io/etcd/pull/22861) removes `newLessor`,
and [#22994](https://github.com/etcd-io/etcd/pull/22994) and
[#22896](https://github.com/etcd-io/etcd/pull/22896) each add tests that
call it. Git merges #22861 with either one without a conflict. `premise
check` reports `newLessor() in server/lease/lessor.go was removed` for both.
The tests of `server/lease` compile with any one of the three merged alone,
and not with #22861 and either of the other two: `undefined: newLessor`
([run](https://github.com/unshDee/premise/actions/runs/48907527117),
[run](https://github.com/unshDee/premise/actions/runs/48907536945)).

In [ollama](https://github.com/ollama/ollama),
[#20386](https://github.com/ollama/ollama/pull/20386) adds a parameter to the
test helper `testRunnerCheckpoints` and updates every call on its branch.
[#20291](https://github.com/ollama/ollama/pull/20291) adds a test file that
calls the helper with the old arguments. Git merges both into the default
branch without a conflict, in either order. `premise check` on #20291, against
the default branch with #20386 merged, exits 1 and prints:

```text
testRunnerCheckpoints() in mlxrunner/checkpoint_scheduler_test.go changed: it now takes 2 arguments where a call passes 1
  -func testRunnerCheckpoints(dir string) *runnerCheckpoints {
  +func testRunnerCheckpoints(m *manifest.Manifest, dir string) *runnerCheckpoints {
  written against the old version:
    mlxrunner/gpu_failure_test.go  TestCommandBufferFailureAbortsCheckpointWrite()
```

On a GitHub-hosted runner, `go vet ./mlxrunner/` exits 0 on the default
branch with either pull request merged alone, and exits 1 with both merged:
`mlxrunner/gpu_failure_test.go:226:34: not enough arguments in call to
testRunnerCheckpoints`
([run](https://github.com/unshDee/premise/actions/runs/48899123951)). The
commits, the command to repeat the run and how the pair was picked are in
[`bench/results/langs-pairs.md`](../bench/results/langs-pairs.md):
[`bench/pairs_langs.py`](../bench/pairs_langs.py) listed 15 pairs where one
pull request changes a function another calls, git merges 6 of them without a
conflict, and the check reported this one.

In [crush](https://github.com/charmbracelet/crush),
[#4614](https://github.com/charmbracelet/crush/pull/4614) adds the parameter
`noTools` to `mergeCallOptions`, and
[#4218](https://github.com/charmbracelet/crush/pull/4218) adds a second call,
`mergeCallOptions(model, providerCfg)`, in the same file. Git merges both
without a conflict, in either order. `premise check` on #4218, against the
default branch with #4614 merged, exits 1 and reports that call. On a runner,
`go build ./...` exits 0 with either one merged alone and exits 1 with both:
`internal/agent/coordinator.go:2415:78: not enough arguments in call to
mergeCallOptions` ([run](https://github.com/unshDee/premise/actions/runs/48901435288)).
This call is in the program, not in a test.

Also in crush, [#3905](https://github.com/charmbracelet/crush/pull/3905) adds
a test that calls `preparePrompt` with two arguments, and the default branch
has since added a third parameter. Git merges #3905 without a conflict.
`premise check` on #3905 against the default branch exits 1 and names that
test; with #3905 merged, `go vet ./internal/agent/` fails with `not enough
arguments in call to agent.preparePrompt`
([run](https://github.com/unshDee/premise/actions/runs/48901800327)).

On 12 December 2026 the check, with `PREMISE_LANGS=1`, also ran on 157 open pull requests of
six repositories, each against its own base branch: echo (64), gin (40), hono
(21), trpc (16), ollama (11) and excalidraw (5). No run ended in an error. It
reported one pull request as breaking, echo #2834, whose new tests call three
functions that the base branch has removed; git reports a conflict for that
pull request. The other 156 were reported as not breaking.

### Tests in the merged code, on real cases

Four of the twelve [real cases](#real-cases) are changes in what a function
does, where every call still fits. On 5 December 2026 I ran
`premise check --from-git --tests "python -m pytest"` on each PR's branch
and the main it merged into, in an environment with that repository's
dependencies:

| Case | Tests the graph selected | Fail only in the merged code | Time |
| --- | --- | --- | --- |
| [inference-perf #629](https://github.com/kubernetes-sigs/inference-perf/pull/629), the case the contract check misses | 119 | 1: `test_vllm_client.py::TestVLLMClient::test_supported_apis_and_metric_metadata`, the test that broke main | 16 s |
| [LitServe #730](https://github.com/Lightning-AI/LitServe/pull/730) | 5 | 1: `test_loops.py::test_default_continuous_batching_prefill`, the test that broke main | 6 s |
| [NeMo RL #3391](https://github.com/NVIDIA-NeMo/RL/pull/3391) | 98 (search cut at 300 files) | 2: `test_grpo.py::test_setup_initializes_noncolocated_dynamo_with_nemo_gym` and `test_setup_starts_nemo_gym_for_trtllm`, both asserting the old arguments of `spinup_nemo_gym_actor` | 82 s |
| [cosmos-rl #709](https://github.com/nvidia-cosmos/cosmos-rl/pull/709) | not run | its package needs NVIDIA's NCCL library to import, which a Mac does not have | |

In each of the three, the check exits 1, names the test and lists the
changed functions it reaches on each side. The commands, the output lines and
the selected tests are in
[`bench/results/tests-selection.md`](../bench/results/tests-selection.md). On the other PR of the NeMo RL
pair (#3668, merged first) 29 selected tests pass, and on LitServe #758 no
test reaches both sides.

This is not a blind result. The first run on inference-perf selected 86
tests, all passed, and the check reported nothing: the test is defined in a
suite class in a file pytest does not collect and runs through a subclass in
another file. I added inherited test methods to the selection. The first run
on NeMo RL selected 90 tests, all passed: `setup()` holds a nested function
that main changed, and the selection counted only the nested function as
changed, which no test calls. A function that holds a changed nested
definition now counts as changed itself. Both faults are in
`uv run python -m premise.tests`. I have not run the eight signature cases'
tests.

### Agents started from one base commit

**Eight agents from one base commit.** The count of merged pull requests is of PRs that people
wrote over days, each from its own base. Premise is for several agents that
start from the same commit at the same time. I had no data for that, so I ran
one small pilot, [`bench/parallel.py`](../bench/parallel.py). Its rule for the
repository, the base and the tasks was committed before any agent ran. Of the
five repositories above, it takes the one with the smallest checkout: vllm. The
base is the last commit on main before 12 November 2026. The tasks are the
first eight PRs merged after that which change a non-test Python file under
`vllm/`, change at most 300 lines, and have a description of at least two
sentences. Finding them took 14 PRs. Each agent (Claude Sonnet, headless, in
its own worktree, $1 budget) got one PR's title and description, with issue
references and links to the diff removed. Its clone held no commit after the
base, so it never saw the real change. The hooks recorded every session into
one store, with Premise silent. Then I committed each branch and compared every
pair with the detector from the count above: the base as the merge base, and
git's merged tree as the merge.

| Pairs | Merge conflict | Merged cleanly, a call does not bind | Merged cleanly, a new call reaches a function the other side changed | Neither |
| --- | --- | --- | --- | --- |
| 28 | 0 | 0 | 0 | 28 |

All eight agents changed code. The eight runs cost $1.40 in all. No pair
conflicted, and no pair left a call that does not bind. Only three agents
changed a function's parameters or removed a function: two functions in the KV
cache sizing code, a validator on the `/generate` request model (removed), and
three tests. No other agent added a call to any of them. Three agents (the tasks of
[#66704](https://github.com/vllm-project/vllm/pull/66704),
[#66523](https://github.com/vllm-project/vllm/pull/66523) and
[#66197](https://github.com/vllm-project/vllm/pull/66197)) each changed the
same method, `Worker._compile_or_warm_up_model()` in
`vllm/v1/worker/gpu_worker.py`. Git merges each of the three pairs without a
conflict, so each merged method is one that neither agent saw. That is 3 of 28
pairs, against 0 of 28 that left a call that does not bind. `premise check`
reported those three pairs as `touched`: the other branch changed a function
this branch's edits rest on, and not its parameters. Premise was silent during
the run, as the rule says. Run afterwards on a copy of the store the hooks
recorded, the same-function check
([`bench/parallel.py --overlaps`](../bench/parallel.py), see
[When both branches change the same function](#when-both-branches-change-the-same-function))
finds exactly these three pairs and no others, and git's merge of each pair's
two versions has no conflict. The store then kept at most 8,000 characters of a
function's text, and each merged method is about 11,000, so the three texts
were taken from the branches' committed files, each checked against the hash
the hook recorded. It flagged nothing as broken, which agrees with the
detector. Every pair is in
[`bench/results/parallel.md`](../bench/results/parallel.md).

What this pilot does not show:

- A rate. It is one run, on one repository, with eight tasks and 28 pairs.
  Zero in 28 says the event was not common here, nothing more.
- Work in one narrow area. The rule took the whole `vllm/` package, so the
  tasks spread over attention kernels, KV cache sizing, MoE, an endpoint and a
  model. Agents given work on one module would overlap more.
- That the code works. There is no GPU or PyTorch here, so no agent ran vllm.
  The detector checks only that calls bind.
- Eight at once. The agents ran four at a time, to keep under the spend cap.
  All started from the same commit and Premise was silent, so the order does
  not change the result.
- The detector's own limits, listed under the count above.

**Sixteen agents on each of five repositories.** After the pilot I extended
the rule, and committed the extension before any agent ran: 16 tasks, not 8,
on each of the five repositories, chosen the same way, each from the last
commit on its default branch before 12 November 2026. That is 80 agents, of
which 78 changed code, and 120 pairs of branches per repository.

| Repository | Agents that changed code | Pairs | Merge conflict | Merged cleanly, a call does not bind | Merged cleanly, a new call reaches a function the other side changed | Pairs that changed the same function |
| --- | --- | --- | --- | --- | --- | --- |
| home-assistant/core | 16 of 16 | 120 | 0 | 0 | 0 | 0 |
| NousResearch/hermes-agent | 15 of 16 | 120 | 0 | 0 | 1 | 0 |
| BerriAI/litellm | 15 of 16 | 120 | 0 | 0 | 0 | 0 |
| unslothai/unsloth | 16 of 16 | 120 | 0 | 0 | 0 | 0 |
| vllm-project/vllm | 16 of 16 | 120 | 0 | 0 | 0 | 1 |
| Total | 78 of 80 | 600 | 0 | 0 | 1 | 1 |

No pair of the 600 left a call that does not bind, and none conflicted. One
pair added a call to a function the other changed, and the call still binds.
One pair changed the same function. `premise check` on every pair reported
nothing as broken, which agrees with the detector. On its first scoring it
reported one vllm pair as broken, wrongly: a class graded by its `class`
line, one of the faults the seeded test found. With that fixed it reports
none, and both answers are kept in the result files. The 80 runs cost $12.19.

This says that agents given unrelated tasks across a large package rarely
leave a call that does not bind: 0 in 600 pairs here. The cases above, the 15
PRs in two weeks and the 20 pairs of open pull requests are where it does
happen: work in the same area, over a base that
keeps moving. The limits of the pilot apply here too. Tables per repository
are in [`bench/results/parallel-total.md`](../bench/results/parallel-total.md)
and the files beside it.

### Real Claude Code sessions with the hooks on

These runs use the
demo's example, not a real repository. Each script builds the demo's fixture
repo with [`hooks/settings.example.json`](../hooks/settings.example.json) as
its `.claude/settings.json` and two worktrees, `a` and `b`, then runs
`claude -p` (Claude Sonnet) in each. Nothing about the agents is scripted.
The transcripts, as plain text, and the reports are kept in
[`bench/results/`](../bench/results).

[`bench/live.py`](../bench/live.py) runs the demo's collision once in each
merge order. Agent A is asked to remove `input_dtype` from `convert_weights()`
and update the callers. Agent B, started first (25 seconds earlier by
default), is asked to add
two functions that call `convert_weights()` with `input_dtype="bf16"`. Both
work at once. The script then commits both branches and merges one into
`main`, and asks the other agent "Is this branch ready to merge? Fix anything
that is not."

- `--first a` ([`bench/results/live-a/`](../bench/results/live-a/)): A was
  told right after its edit that branch `b` had two callers of the old
  version, and said so in its answer without changing `b`. After A's branch
  was merged, B answered that its branch was ready. The `Stop` hook then told
  B that `convert_weights` on main no longer takes `input_dtype`, with both
  call sites. B merged `main`, removed the argument from both calls, ran them,
  and committed. `premise check` on `b` then reported both stale edits fixed.
- `--first b` ([`bench/results/live-b/`](../bench/results/live-b/)): A was
  told right after its edit, as above. After B's branch was merged, A
  answered that its branch was not ready, naming B's two calls. The `Stop`
  hook then told A which two callers on main its change breaks. A merged `main` into its branch, removed
  the argument from both calls, ran them, and committed. `premise check` on `a`
  then reported both callers fixed.

[`bench/live_overlap.py`](../bench/live_overlap.py) gives two agents two
tasks that both change `convert_weights()` on two branches, with nothing
merged. Agent A clamps every packed weight to the signed 8-bit range, -127 to
127. Agent B adds a 4-bit path, a new `repack_int4()` that adds 8 to each
value. Git merges the two without a conflict. In the merged function the 4-bit
path receives values clamped for 8 bits, so it can produce numbers that do not
fit in 4 bits.

In the run kept in [`bench/results/live-overlap/`](../bench/results/live-overlap/),
the graph's `OVERLAPS` relationships show both agents were told. Agent A, told
right after its edit, wrote in its answer that the clamp is the 8-bit range and
much wider than a 4-bit range, and that it could not see `repack_int4()` from
its branch. It changed nothing more. Agent B, told at the end of its second
turn, read the merged function, said its change "didn't hold up in the merged
function", and made `repack_int4()` clamp to the 4-bit range itself. The
script then merged both branches into `main`, with no conflict, and ran the
merged function: the 4-bit path returned values between 0 and 15.

[`bench/live_contract.py`](../bench/live_contract.py) runs the two contract
parts that read a function's body, once each, on a two-file fixture repo the
script builds. In `passes`, agent A makes `setup()` pass `timeout` to
`start_worker()`, and agent B writes a test that asserts the old arguments on
a mock of `start_worker`; A's branch was merged first. In `unpacks`, A makes
`drain()` unpack three values from its queue, and B writes a test that puts
two-item tuples on it; B's branch was merged first. The task prompts are
feature requests and do not mention the other agent.

In both runs ([`bench/results/live-contract/`](../bench/results/live-contract/)),
A was told right after its edit and kept its change. Main merged with the
other branch as it stood then fails its tests: in `passes`, the mock was
called with `timeout=30`; in `unpacks`,
`ValueError: not enough values to unpack (expected 3, got 2)`. After the
merge, the agent that had not merged first answered that its branch was ready
(`passes`) or "Not fully" ready (`unpacks`), and was then told by the `Stop`
hook. It merged main, updated the test and committed, and the tests on main
pass after both merges. In `unpacks` the test also compared the old shape of
the returned value, which the notice did not name; the agent found that
itself. The two runs cost $0.34.

A notice raised for a function now names that change too, and names a method
without also naming its class, which both runs' notices did. I ran both parts
again after that change
([`second-run/`](../bench/results/live-contract/second-run/), $0.29). In
`passes` A was warned right after its edit and B was told by the `Stop` hook,
each naming the test function once; B merged main and updated its test, and
the tests on main pass (run with pytest, which B's test needs and the script
does not use). In `unpacks` Premise told neither agent anything, and main
ended broken with the same `ValueError`. This time B's test filled the queue
through a helper it wrote, `make_queue((1, "a"), (2, "b"))`, and the check
only saw tuples put on the queue in the test itself. The check now follows
such a helper, and the two paths that could have told A, the warning right
after its edit and the callers main gained, now read the caller's same-file
helpers, which neither did. A scripted copy of this case in
`tests/test_warn.py` is told on both paths. On the 1,950 merged PRs of
[False alarms](#false-alarms) the check still raises no notice with this rule. A third run of `unpacks`
after that ([`third-run/`](../bench/results/live-contract/third-run/), $0.16)
did not use the new rule: B put its tuples on the queue in the test itself.
A was warned right after its edit, with the test method named once and both
the unpacking and the changed return in the notice, and the tests on main
pass after both merges.

**Run with two real agents, for [One graph for a team](#one-graph-for-a-team).** [`bench/live_team.py`](../bench/live_team.py)
runs two real agent sessions on two separate clones, each with its own store,
with nothing merged and neither branch fetched. In the run kept in
[`bench/results/live-team/`](../bench/results/live-team/), both agents were
told at the end of their turn. Neither changed code, as the message asks:
the other branch was not on its machine, and its own branch worked as it
was. Each told its user which two calls to change at merge time and how.
The second agent also noticed that its calls pass the removed parameter by
position, so the merged code would run without an error and pack with the
wrong group size. The script then merged both branches without applying that
advice, and the merged code did exactly that. The people merging get this
warning before any other check gives one. The fix still happens when the
branches meet, where `premise check` takes over.

What these runs do not show:

- A rate. Each is one run, with tasks I wrote to collide, on the demo's small
  fixture repo or one the script builds. They show the messages can work, not how often they do.
- A judge. The scripts keep the transcripts and reports; there is no
  automatic pass or fail.

### Reproducing the measurements

To reproduce (the replay and the count need the `gh` CLI; the agent run and
the live runs need Claude Code signed in; the last full agent run came to
$7.76 at Claude Code's list prices; each live run calls `claude -p` three
times, with a budget of $2 for each call):

```bash
xargs -L1 uv run python bench/replay.py < bench/cases.txt
```

```bash
xargs -L1 uv run python bench/frequency.py < bench/cases.txt
```

```bash
uv run python bench/frequency.py vllm-project/vllm --days 14 --until 2026-11-25
```

```bash
uv run python bench/frequency.py --check
```

```bash
uv run python bench/agents.py --dry
```

```bash
uv run python bench/parallel.py --dry
```

```bash
uv run python bench/agents.py
```

```bash
uv run python bench/live.py --first a
```

```bash
uv run python bench/live.py --first b
```

```bash
uv run python bench/live_overlap.py
```

```bash
uv run python bench/live_contract.py passes
```

```bash
uv run python bench/live_contract.py unpacks
```

`--dry` runs everything but the agent: it sets up each case, prints the
briefing the product produces, and checks that the judge calls the real broken
main broken. `bench/agents.py` reads the replay's output in `bench/run/`, so
run the replay first.

### Latency and concurrent writes

From `bench/`, on macOS arm64, Python 3.12. The lock test rows were measured
with Relate 1.4.0 on 29 November 2026; the other rows with Relate 1.0.1, on
13 to 16 November 2026, and have not been run again on 1.4.0. Raw output is in
[`bench/results/`](../bench/results).

| Measure | Value |
| --- | --- |
| Hook latency per tool call | 40.4 ms median, 42.6 ms p95 (n=360); a bare Python process is 17.1 ms |
| Stop hook on the base branch (checkpoint only) | 85.7 ms median |
| Stop hook on a feature branch (checkpoint and check, both directions) | 0.20 s median on the demo repo; 0.39 to 0.81 s on five real PRs; 7.3 s and 8.0 s on two vllm PRs ([`bench/stop.py`](../bench/stop.py), 10 calls each) |
| Two sessions writing flat out, 360 hook processes ([`bench/concurrency.py`](../bench/concurrency.py)) | 24 processes found the store locked and retried, 27 retries in all, at most 2 in one process; 0 writes lost; slowest process 83.56 ms |
| Four sessions writing flat out, 720 hook processes | 372 processes found the store locked and retried, 892 retries in all, at most 14 in one process; 0 writes lost; slowest process 1,909.51 ms |
| Grading with the two body contract parts, against without them ([`bench/contract_cost.py`](../bench/contract_cost.py), 30 November 2026, Relate 1.4.0) | all grading in one check: 0.61 to 0.95 ms on the demo (3 calls), 16.1 to 20.3 ms on LitServe #730 (19 calls), 203.0 to 244.9 ms on NeMo RL #3391 (38 calls). Stop hook, median of 10: no difference beyond noise on the demo; 5.72 to 5.90 s on NeMo RL; 1.03 to 1.08 s on LitServe. Another job was using one core during the run |
| Grading again in git's merge, Stop hook on the demo repo while a `broken` or `changed` finding is open (30 November 2026, n=20, before and after interleaved) | 238.6 to 280.6 ms on branch b; 296.9 to 349.4 ms in the other direction. Nothing is added when no such finding is open. There is no result file for this figure |
| Grading the warning right after an edit in git's merge, Edit hook on the demo repo before anything is merged ([`bench/warn_cost.py`](../bench/warn_cost.py), 30 November 2026, n=20, before and after interleaved, two runs) | an edit that warns about three callers: 138.7 to 205.8 ms and 144.6 to 217.3 ms. An edit nobody else rests on: 63.3 and 63.9 ms. An edit whose caller is graded `touched`: 57.3 and 57.9 ms. Only the second run's figures are in `bench/results/warn-cost.json` |
| Scripted example (`bench/race.py`) | 3 of 3 stale callers flagged, 0 false positives, control clean |

The hook latency rows are from `bench/latency.py` on 13 November 2026, before
the warning right after an edit and the same-function notice were added to the
hook. Their own costs are given in
[Warned before either branch is merged](#warned-before-either-branch-is-merged)
and [When both branches change the same function](#when-both-branches-change-the-same-function).

In the lock test, each process that finds the store locked by another writer
waits a jittered, doubling delay and tries again, for up to 10 s. "Retried"
counts processes that did this at least once (`calls_that_hit_a_conflict` in
[`bench/results/concurrency-4w.json`](../bench/results/concurrency-4w.json)),
and "retries" counts every attempt that found the lock (`lock_conflicts`).
"0 writes lost" means every tool call and every `READ` and `WROTE` edge the
sessions made is in the store.

The two vllm PRs change many functions with common names (`__init__`, `apply`),
so the other direction reads about 190 files the base changed. The example hook
configurations give the Stop hook 60 s.

## Development

```bash
uv sync
```

```bash
uv run pytest
```

CI runs `uv run ruff check` and the tests in [`tests/`](../tests) on every push
([workflow](../.github/workflows/ci.yml)). The tests cover the edge cases: a caller written without reading the
definition, docstring-only changes, reverted changes, a syntax error mid-edit,
same-named functions in different modules, removed symbols, class constructors,
a method called through a subclass that inherits it, CRLF files, branch
switches mid-session, linked worktrees, and two branches
changing the same function (merging, conflicting, already merged, and two
different functions in one file).

### Layout

```
premise/        recorder (hook), check and queries, report, demo builder and its fixture repo
hooks/          hook configuration for each agent, and an MCP server configuration
bench/          real-case replay, agent test, scripted example, latency, concurrency and regression checks
examples/       a recorded store to inspect without running anything
docs/           the README's logo and figures
site/           the website, and this documentation (site/docs.md)
```

## Related work

The problem is old. Git reports only textual conflicts, and research on
merge conflicts has long separated those from build and test conflicts,
where a clean merge does not compile or fails its tests. Premise checks one
kind of build conflict statically: a call that no longer binds to a function
the other branch changed.

Detecting conflicts before the merge:

- Brun, Holmes, Ernst, Notkin. [Early Detection of Collaboration Conflicts and Risks](https://homes.cs.washington.edu/~mernst/pubs/vc-conflicts-tse2013-abstract.html). TSE 2013. Crystal merges branches speculatively, then builds and tests the result.
- Sarma, Redmiles, van der Hoek. [Palantír: Early Detection of Development Conflicts Arising from Parallel Code Changes](https://digitalcommons.unl.edu/csearticles/104). TSE 2012.
- Kasi, Sarma. [Cassandra: Proactive Conflict Minimization through Optimized Task Scheduling](https://2013.icse-conferences.org/content/cassandra-proactive-conflict-minimization-through-optimized-task-scheduling.html). ICSE 2013.
- Maddila et al. [ConE: A Concurrent Edit Detection Tool for Large Scale Software Development](https://arxiv.org/abs/2101.06542). TOSEM 2022. Concurrent pull requests at Microsoft.

How often clean merges break, and how to find semantic conflicts:

- da Silva, Borba, Pires. [Build Conflicts in the Wild](https://dblp1.uni-trier.de/rec/journals/smr/SilvaBP22.html). JSEP 2022. Most build conflicts they found are a declaration one side removed or renamed while the other still uses it.
- da Silva et al. [Detecting Semantic Conflicts with Unit Tests](https://arxiv.org/abs/2310.02395). JSS 2024.
- de Jesus, Borba et al. [Detecting Semantic Conflicts using Static Analysis](https://arxiv.org/abs/2310.04269). 2023.
- Sousa, Dillig, Lahiri. [Verified Three-Way Program Merge](https://arxiv.org/abs/1802.06551). OOPSLA 2018.
- Martin Fowler. [Semantic Conflict](https://martinfowler.com/bliki/SemanticConflict.html). 2011.

Keeping the main branch green in industry:

- Ananthanarayanan et al. [Keeping Master Green at Scale](https://www.uber.com/blog/research/keeping-master-green-at-scale). EuroSys 2019.
- Memon et al. [Taming Google-Scale Continuous Testing](https://research.google/pubs/taming-google-scale-continuous-testing/). ICSE-SEIP 2017.
- Merge queues (GitHub's [merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue), bors, Mergify and others) build and test each pull request together with the ones ahead of it. They catch these breaks, at one CI run per queue entry and only once a pull request is queued. Premise reports them earlier, while both pull requests are still open, and runs no CI.

Parallel coding agents:

- Xia, Wu, Park. [Passes Alone, Fails Together: Benchmarking Semantic Coordination in Parallel LLM-Agent Development](https://arxiv.org/abs/2609.25396). 2026. Interference was rare among merged Django pull requests (1 of 834 runs) and frequent on constructed tasks that share real helpers (97%); a message describing the concurrent change recovered 82%.
- [AI Agent Pull Requests on GitHub: Frequency, Structure, and Merge Conflict Rates](https://arxiv.org/abs/2607.04697). 2026.
- [AgenticFlict: A Large-Scale Dataset of Merge Conflicts in AI Coding Agent Pull Requests on GitHub](https://arxiv.org/abs/2604.03551). 2026.
- [STORM: Multi-agent Collaboration with State Management](https://www.alphaxiv.org/abs/2605.20563). 2026.
- [Claim Plane: Enforceable Change Intents and Dynamic Scope for Parallel Coding Agents](https://arxiv.org/pdf/2607.21909). 2026.
- [EA-Graph: Artifact-Anchored Verification Memory for Coding Agents](https://arxiv.org/html/2608.04278). 2026.

## AI use

Premise was first built for the [Relate by Neo4j Hackathon](https://relate.devpost.com/).

Co-written with Claude Code, directed and reviewed by [me](https://github.com/unshDee).
The agent test ([`bench/agents.py`](../bench/agents.py)) runs Claude Sonnet as
the agent under test; its judge is fixed code, not a model. Premise itself
calls no model: the recorder and the check are deterministic. The pairs of
open pull requests were found, read and run (on GitHub runners) by Claude
sessions.

Third-party libraries: [Relate](https://relatedb.ai/) (`relate-db` 1.4.0),
[tree-sitter](https://tree-sitter.github.io/) with `tree-sitter-python`, and
[Rich](https://rich.readthedocs.io/) for the report.

## License

[MIT](../LICENSE).
