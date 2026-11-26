# Premise documentation

The full documentation. The [README](../README.md) has the short version. The
same text is in the repository as [`site/docs.md`](docs.md) and on the website
at [premise.anshdawda.me/docs](https://premise.anshdawda.me/docs).

Premise compares the code on two branches and tells the agent that has not
merged yet which calls will break after the merge.

When one agent changes a function and another writes callers of the old version
in different files, git merges cleanly and the code is broken. Premise records
what each agent's edits rest on, in a [Relate](https://relatedb.ai/) graph. When
a function an edit calls changes on the base branch, Premise tells the agent
that made the edit what changed and which of its call sites are affected, and
the agent fixes them before the merge. When the callers are merged first, Premise
tells the other agent, the one that changed the function, which callers on the
base its change breaks.

In a test with real agents on seven real cases from public repositories,
the merged code worked in 16 of 21 runs with Premise's briefing, 14 of 21 with
a plain "this function changed" notice, and 0 of 21 with no notice. No briefed
run left the code silently broken
([details](#does-it-help)).

![Three edits on branch b use a function whose signature changed on main](media/docs/report-stale.svg)

After the agent on `b` is told at the end of its turn, merges `main` and updates
its callers:

![The same branch after the agent fixed its three edits](media/docs/report-fixed.svg)

Built for the [Relate by Neo4j Hackathon](https://relate.devpost.com/). The
two-day feasibility spike and its measurements are in
[`docs/SPIKE.md`](../docs/SPIKE.md).

## Does it help?

Four measurements, all on real code. The third and fourth count how often this
happens.

**1. Real cases.** I searched merged pull requests for fixes that
describe a semantic merge conflict, and kept the twelve Python cases where the
fix names both colliding PRs ([`bench/cases.txt`](../bench/cases.txt)). In each,
two PRs passed their checks, git merged them cleanly, and main broke.
[`bench/replay.py`](../bench/replay.py) replays each PR against the base it merged
into and asks whether Premise's check names the call that broke.

| Outcome | Cases | Which |
| --- | --- | --- |
| Flagged the call that broke | 7 of 12 | [vllm #63711](https://github.com/vllm-project/vllm/pull/63711) (parameter removed), [vllm #61798](https://github.com/vllm-project/vllm/pull/61798) (three classes removed), [weave #7021](https://github.com/wandb/weave/pull/7021) (helper moved), [RekAI #16](https://github.com/shizukutanaka/RekAI/pull/16) (argument added to a method), [abicheck #1903](https://github.com/abicheck/abicheck/pull/1903) (function removed), [hermes-plugin-plow #135](https://github.com/plow-pbc/hermes-plugin-plow/pull/135) (argument added), [SkyRL #610](https://github.com/NovaSky-AI/SkyRL/pull/610) (class removed) |
| Missed | 5 of 12 | [NeMo RL #3391](https://github.com/NVIDIA-NeMo/RL/pull/3391) (a test asserts on a mock's keyword arguments), [LitServe #758](https://github.com/Lightning-AI/LitServe/pull/758) (the shape of a returned tuple), [cosmos-rl #709](https://github.com/nvidia-cosmos/cosmos-rl/pull/709) (a test stub), [inference-perf #629](https://github.com/kubernetes-sigs/inference-perf/pull/629) (a test's expected value), [jentic-one #1742](https://github.com/jentic/jentic-one/pull/1742) (cause not investigated) |

The seven it catches are changes to how a function is called or whether it
exists. The misses are changes in what a function returns or does, which
Premise's contract (parameters, returned literals, raised errors, defaults)
does not describe. In three of the seven, the PR that changed the function
merged last, so the check has to run in both directions. There is noise too: on
vllm #63711 the replay raises two further `broken` flags that git's merge
resolved on its own.

**2. Real agents, with and without.** [`bench/agents.py`](../bench/agents.py)
takes the seven caught cases. The agent's branch holds the PR as it really
merged and main holds the base it merged into, so in three cases (abicheck,
hermes, SkyRL) the agent is the function's author and gets the other
direction's briefing. The agent (Claude Sonnet, file tools only) gets one
closing turn, three ways, three runs each. Then main is merged into its
branch and a fixed judge scans the merged code for calls the function no longer
accepts and for names that are gone.

| What the agent is told | Works after the merge | Merge conflict | Merges cleanly, broken | Turns | Cost per run |
| --- | --- | --- | --- | --- | --- |
| Nothing | 0 of 21 | 0 | 21 | 2.9 | $0.02 |
| Only which name changed | 14 of 21 | 4 | 3 | 27.2 | $0.23 |
| Premise's briefing | 16 of 21 | 5 | 0 | 14.0 | $0.12 |

The plain notice is "`name` changed on main" or, where the agent is the
function's author, "main has gained code that calls `name`, which this branch
changed". Any notice beats none. With the briefing no run left the code
silently broken (the plain notice did three times), and agents took half the
turns and half the cost, changing 1.2 files on average against 2.0. Every
briefed failure was a merge conflict, which git reports. Three of the five are
SkyRL: the fix meant editing a test that exists only on main, and the agent,
which has no git, copied the test into its branch instead of merging main
first, so both sides added it. One is vllm #63711 and one is weave #7021, where
the agent also edited a file main had changed. Raw rows are in
[`bench/results/agents.jsonl`](../bench/results/agents.jsonl).

What this test does not show:

- The judge checks that calls bind and removed names are gone. It does not run
  tests or check behaviour.
- Three runs per cell, one model, seven cases: too few to rank the briefing
  against the plain notice by how often the code works (16 against 14).
- The agent has file tools only, no shell, so it cannot merge main or run
  tests. In SkyRL, merging main first is what the briefing asks for.
- An earlier run swapped roles in abicheck, hermes and SkyRL, so that every
  agent was the caller's side. It scored 19 of 21 with the briefing, 10 with a
  plain notice and 0 with none; its rows are in the git history of
  `bench/results/agents.jsonl`.
- The agent that is told nothing has no reason to look at main, so its zero is
  the baseline, not a finding.
- The agent's earlier work is replayed into the graph as one write per file,
  not recorded from a live session.

**3. How often.** [`bench/frequency.py`](../bench/frequency.py) counts it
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

In 8,146 merged PRs it found one pair. [vllm #61452](https://github.com/vllm-project/vllm/pull/61452)
removed `FullAttentionSpec`, `KVCacheGroupSpec` and `SlidingWindowSpec` from
`vllm/v1/kv_cache_interface.py`. [#61798](https://github.com/vllm-project/vllm/pull/61798),
forked before that, added a test that imports and builds all three. Git merged
it 2.6 hours later without a conflict. The test file then failed on import for 19
commits and 5.7 hours, until [#67420](https://github.com/vllm-project/vllm/pull/67420).
This pair is already one of the twelve cases above. The window turned up no
new case.

On the twelve cases above, it finds all seven that a changed parameter list or
a removed name explains, and none of the five that changed behaviour. Each
comes with the PR on the other side and the first commit after which the call
binds again:

| Repository | Merged first | Merged second | What does not bind | Fixed by | Broken for |
| --- | --- | --- | --- | --- | --- |
| vllm | [#61452](https://github.com/vllm-project/vllm/pull/61452) removed three classes | [#61798](https://github.com/vllm-project/vllm/pull/61798) calls them | `FullAttentionSpec(...)` and four more calls in a test | [#67420](https://github.com/vllm-project/vllm/pull/67420) | 19 commits, 5.7 h |
| vllm | [#65542](https://github.com/vllm-project/vllm/pull/65542) removed `input_dtype` | [#63711](https://github.com/vllm-project/vllm/pull/63711) passes it | `convert_to_wna16_moe_kernel_format(..., input_dtype=...)` | [#65810](https://github.com/vllm-project/vllm/pull/65810) | 7 commits, 0.5 h |
| weave | [#6991](https://github.com/wandb/weave/pull/6991) moved `timestamp_to_datetime_str` out of `utils.py` | [#7021](https://github.com/wandb/weave/pull/7021) calls it | `timestamp_to_datetime_str(timestamp)`, twice | [#7046](https://github.com/wandb/weave/pull/7046) | 1 commit, 1.4 h |
| RekAI | [#14](https://github.com/shizukutanaka/RekAI/pull/14) added a required `provider` | [#16](https://github.com/shizukutanaka/RekAI/pull/16) calls without it | `metrics.record_tokens(usage.total_tokens)` | [#17](https://github.com/shizukutanaka/RekAI/pull/17) | 1 commit, 168 h |
| abicheck | [#1902](https://github.com/abicheck/abicheck/pull/1902) calls `sectioned_document_for_write` | [#1903](https://github.com/abicheck/abicheck/pull/1903) removed it | `sectioned_document_for_write(snap)` | [#1906](https://github.com/abicheck/abicheck/pull/1906) | 3 commits, 0.5 h |
| hermes-plugin-plow | [#134](https://github.com/plow-pbc/hermes-plugin-plow/pull/134) calls `_channel_prompt` with four arguments | [#135](https://github.com/plow-pbc/hermes-plugin-plow/pull/135) added a required `authority` | `_channel_prompt(chat, ..., self._identity)` | [#144](https://github.com/plow-pbc/hermes-plugin-plow/pull/144) | 6 commits, 5.2 h |
| SkyRL | [#594](https://github.com/NovaSky-AI/SkyRL/pull/594) builds `FutureStub` in a new test | [#610](https://github.com/NovaSky-AI/SkyRL/pull/610) removed the class | `FutureStub(request_id)` | [#615](https://github.com/NovaSky-AI/SkyRL/pull/615) | 2 commits, 2.2 h |

File, line, signatures and merge commits for every case are in
[`bench/results/frequency.md`](../bench/results/frequency.md); the counts are
in [`bench/results/frequency.json`](../bench/results/frequency.json).

What this count does not include:

- Breaks that never reached the default branch. A PR whose CI caught the break,
  or whose author merged the base in first, is not counted. So this is the
  rate of breaks that got past review and CI, not the rate of the situation.
- Calls the recorder cannot resolve. Of 530,135 new calls, 177,528 resolved to
  a function in the repository. Method calls on an object whose class the code
  does not name, inherited methods and values returned from calls are not
  followed.
- Functions whose parameters cannot be read: dataclasses, pydantic models,
  classes without their own `__init__`, and functions with any decorator other
  than a short list (`staticmethod`, `classmethod`, `lru_cache`,
  `contextmanager` and a few more). These count only when the name was
  removed. In 114 of the 530 PRs, every changed function that the PR's own new
  calls reached was of this kind.
- A removed name that the caller's import could still find: a re-export, a
  module `__getattr__`, a star import, or a string holding the name.
- Changes in what a function returns or raises. The five misses above are of
  this kind.
- Anything but Python. Five repositories and two weeks is a small sample.

The five repositories are blobless clones. The Python files each PR needs are
fetched in one request per 100 PRs, which came to 1.8 GB on disk against about
7 GB for full clones. The five ran side by side in 15 to 42 minutes each.

**4. Eight agents from one base commit.** The count above is of PRs that people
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
[#66197](https://github.com/vllm-project/vllm/pull/66197)) edited
`vllm/v1/worker/gpu_worker.py`, two of them inside the same method, and git
merged each pair without a conflict. `premise check` reported those three pairs
as `touched`: the other branch changed a function this branch's edits rest on,
and not its parameters. It flagged nothing as broken, which agrees with the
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

To reproduce (the replay and the count need the `gh` CLI; the agent run needs
Claude Code signed in; the last full run came to $7.76 at Claude Code's list
prices):

```bash
xargs -L1 .venv/bin/python bench/replay.py < bench/cases.txt
```

```bash
xargs -L1 .venv/bin/python bench/frequency.py < bench/cases.txt
```

```bash
.venv/bin/python bench/frequency.py vllm-project/vllm --days 14 --until 2026-11-25
```

```bash
.venv/bin/python bench/frequency.py --check
```

```bash
.venv/bin/python bench/agents.py --dry
```

```bash
.venv/bin/python bench/parallel.py --dry
```

```bash
.venv/bin/python bench/agents.py
```

`--dry` runs everything but the agent: it sets up each case, prints the
briefing the product produces, and checks that the judge calls the real broken
main broken.

## Watch page

```bash
.venv/bin/premise demo --watch
```

![premise watch at the step where branch a is merged into main: branch b's edit list with three edits marked stale, the diff of cpu.py with the line that calls convert_weights() marked, and the Premise panel saying three edits will break](watch-page.png)

opens a local page and replays the example: a bar of branches at the top, then
three panels side by side (the branch's edits, the selected edit's code, and
what Premise reports), with the branches drawn as lines under the code.
Pick a branch in the bar at the top. The list on the left is that branch's
recorded edits in order, each marked if it is stale (✕, or ! when it is only to
re-check), built on a stale edit (▲), a fix (✓) or the change that broke others
(◆): edits on another branch, or callers already on the base. The middle shows the selected edit's code as a diff, from the text the
recorder stored for each function it wrote and replaced: in a stale edit the
line that calls the changed function is marked with what changed, and the
change that broke others shows its old and new signature. The panel on the
right is what `premise check` reports for that branch. Clicking a file there
jumps to that edit and its marked line. Under the code, the branches are drawn
as lines with a node per edit; click a node to select it. When agent A's branch
is merged into `main`, red arcs run from it to every edit it just broke, and an
orange one to the code built on those. When agent B is told and fixes its
callers, they turn green.

![premise watch at the last step: the fix to test_cpu.py as a diff, and the Premise panel saying branch b is safe to merge](media/docs/watch-fixed.png)

`premise watch` is the same page on your own repository, live: it reads the
store every second and a half, so edits appear as your agents make them.
**Replay** plays how the current state came about, following each edit as it
happens, with a one-sentence caption for each step and a longer pause on the
merge into `main` and the warning. Step with **Back** and **Forward** (or the arrow
keys), drag the slider, press space to pause, and pick a speed. Adding `#13` to
the address opens the page at step 13. The page is dark, with a **Light**
switch in the bar.

What it cannot show: the store keeps text for Python functions, classes and
top-level code, up to 8000 characters each, so an edit to any other file reads
"No recorded text for this edit", a longer function is cut and labelled
"truncated", and top-level code has no line numbers. The marked line is found
by looking for the function's name in that text, not by parsing it. Only
branches that have, or had, a stale edit are listed.

It is a local server on `127.0.0.1` with no dependencies beyond the standard
library, the page loads nothing from the network, and everything on it comes
from the same check that `premise` prints.

## Try it

Prerequisites: macOS or Linux, Python 3.12, [`uv`](https://docs.astral.sh/uv/),
git. To query the graph from a shell you also need the `relate` CLI, which the
`relate-db` Python package does not include.

```bash
git clone https://github.com/unshDee/premise && cd premise
```

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .
```

```bash
.venv/bin/premise demo
```

`premise demo` builds a throwaway git repo with three agent sessions in three
worktrees and prints what happens in five steps:

1. **The early warning.** Agent B, on its own branch, adds three callers of
   `convert_weights()` that pass `input_dtype`, in files A never touches, plus
   one function that calls one of those callers. Then agent A removes the
   `input_dtype` parameter. The exact text Premise hands A right after that
   edit: which files on branch `b`, not merged yet, call the old version.
2. **The merge.** A goes ahead and merges into `main`. Git merges B without a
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
The demo is a small stand-in, not vllm's code, and it leaves out one detail: in
the real case the second PR also edited the function the first one changed. The
sessions are synthesized hook payloads replayed through the real recorder, not
live agents.

To see the graph, install the Relate CLI to `~/.local/bin`
([docs](https://relatedb.ai/docs/get-started/install/)):

```bash
curl -sSfL https://relatedb.ai/install.sh | bash
```

[`examples/demo.rl`](../examples/demo.rl) is the graph the demo records, saved
as one file. Which edits on branch `b` rest on `convert_weights`:

```bash
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.id, e.path, d.via, d.callers"
```

Without the CLI, the Python package installed above runs the same query:

```bash
.venv/bin/python -c "import relate; c = relate.connect('examples/demo.rl', read_only=True); print([dict(r) for r in c.execute(\"MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.path, d.callers\")])"
```

More queries are in [How Relate is used](#how-relate-is-used).

## Using it on your own repo

1. Install as above, in the repo's main checkout.
2. Copy [`hooks/settings.example.json`](../hooks/settings.example.json) to
   `.claude/settings.json` (for agy and Codex CLI, see [Which agents](#which-agents)). It registers one command for `PostToolUse`
   (Read, Edit, Write, Bash), `PreToolUse` (Bash), `UserPromptSubmit` and `Stop`. The command finds the
   main checkout through git, so it also works from linked worktrees.
3. Work as usual, in as many worktrees and sessions as you like. When a
   session's turn ends and its branch has edits that rest on code `main` has
   since changed, the hook tells the agent once, with the old and new signature
   and the files to update. Set `PREMISE_BASE` if your base is not `main`, or
   `PREMISE_TELL=0` to only record.
4. Run `premise` in a worktree to see the report yourself.

| Command | What it does |
| --- | --- |
| `premise` | The report for the branch checked out here, against `main`. Exit 1 if a `broken` finding is open, in either direction, 2 if the branches cannot be compared |
| `premise --base develop --branch feature-x` | Same, for another base or branch |
| `premise check --json` | The same result for scripts and CI. `--strict` also fails on any open finding, not only `broken` ones |
| `premise watch` | The live page for this repository. `--port`, `--no-open` |
| `premise demo` | The example described above. `--watch` replays it in the live page |
| `premise blame path:line` | Which recorded edit wrote this code, the prompt behind it, and what it rested on. `--history`, `--json` |
| `premise mcp` | Serves the graph read-only to an MCP host over stdio, for an agent to query. Needs the Relate CLI. See [Graph queries for agents](#graph-queries-for-agents) |

How to read the report: each branch is a horizontal line and each node on it is
one edit, with time running left to right. `◆` is the change that broke
something, `✗` an edit written against the old version, `▲` an edit built on one of
those, `!` the moment the agent
was told, `✓` the edit that fixed it. The line that rises to the base is the
branch landing there.

### On pull requests

A pull request's runner never saw the agent work, so it has no recorded
sessions. `premise check --from-git` rebuilds the record from git instead:
every Python file the branch changed since it forked goes through the real
recorder as one edit, into a new Relate store, and the usual check runs on
it. It exits 1 when the branch calls a function the base branch has since
changed in a way that breaks the call.

[`action.yml`](../action.yml) wraps this as a GitHub Action. It fails the
pull request, writes the report to the run's summary, and uploads the Relate
store it built as the `premise-graph` artifact, which `relate -d` can query:

```yaml
name: premise
on: pull_request
jobs:
  premise:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
          fetch-depth: 0
      - uses: unshDee/premise@main
```

`bench/checks.py` runs the check on a clone with no recorded sessions: git
merges the demo's branch `b` without a conflict, and the check exits 1 naming
its three calls. The Action's own steps were run on this machine with a
runner's variables. It has not run on GitHub yet.

It sees less than the hooks do: one edit per file, no prompts, and no
warning while the agent is still working.

## Warned before either branch is merged

The end-of-turn check needs one branch to have been merged into the base. The graph
knows sooner: every worktree records into one store, so while agent A edits
`total()`, the store already holds agent B's edits on branch `b` that call the
version A is replacing, even though `b` has not merged.

Right after an Edit, Write or Bash edit that changes a function, the
`PostToolUse` hook asks the graph which recorded edits on other branches rest
on a version of that function this branch has replaced (`OTHERS` in
[`premise/check.py`](../premise/check.py)). Each caller they wrote is graded
with the same contract code as the check, between the version the caller was
written against and what the edit wrote. A `broken` or `changed` caller is
reported to the agent next to the edit's result, through
`hookSpecificOutput.additionalContext`. The edit is never blocked: Claude Code
places a `PreToolUse` hook's context next to the tool result too, so the only
way to speak before the edit is applied would be to refuse it.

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
session's agent. `premise blame` shows prompts to a person.

It stays silent when:

- the change is body-only, or the contract changed in a part no caller visibly uses
- nobody on another branch rests on the function
- the other branch has since rewritten its caller, or has been deleted
- the base already holds that caller: it has been merged, and `premise check` reports it from the base side
- the agent was already told about that caller for that version of the function (a `WARNED` edge records it)
- `PREMISE_TELL=0` is set, which also turns off the end-of-turn message

If the same caller is then merged into the base during the same turn, the `Stop`
hook does not repeat it, and `premise check` still reports it. On any error the
hook logs to `.premise/hook.log`, says nothing and lets the edit stand. A silent
check adds about 0.5 ms to the 41 ms hook. A warning costs about 30 ms more.

Supported in Claude Code (checked live on 2.1.322) and wired for Codex CLI,
whose hooks document the same `additionalContext` output for `apply_patch`
(not checked live). agy's `PostToolUse` hook cannot return context, so agy
agents are not warned.

What it cannot see: callers recorded after the edit (those are reported by the
end-of-turn check once one branch is merged), edits made outside a recorded session,
edits on a detached HEAD, and the agent on the other branch, which is not told
that the function it calls has been changed elsewhere.

## Blame for agents

`premise blame` is git blame for coding agents. For a line of code it shows
the recorded agent edit that wrote it, the prompt that edit belongs to, and
what the edit rested on: each function the code calls, and whether `main` still
holds the version the agent saw. It answers from the Relate graph with one
read-only Cypher query (`BLAME` in
[`premise/check.py`](../premise/check.py)), so it never blocks a recording
hook, and it calls no model.

```
premise blame pricing.py:42            the function, class or top-level code containing line 42
premise blame pricing.py               one row per symbol in the file
premise blame pricing.py:42 --history  also every recorded edit to that symbol, newest first
premise blame pricing.py:42 --json     the same for scripts
```

`--base` sets the branch to compare against (default `main`). Exit codes: 0
when a recorded edit wrote the code on disk (for a whole file, at least one
symbol), 1 when none did, 2 on an error such as a missing file or line.

```
$ premise blame test_cpu.py:6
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
{"branch": "b", "edit": "sess-b_03", "file": "cpu.py", "callers": ["serve_on_cpu"], "via": "import", "defined_in": "kernels.py", "version": "0ab0e847497032f9", "prompt": "Serve 8-bit weights on the CPU path and log the width each layer is served at.", "tool": "Edit", "ts": 1795300106134863000}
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

## One graph for a team

Each machine records into its own embedded store, so two people's agents
cannot see each other's edits until one branch is fetched. `premise team`
closes that gap with Relate's own tools and no sync code in this repo:

```bash
relate serve -d /srv/premise-shared --http 7474 --auth team:secret     # once, on a machine everyone can reach
premise team http://that-machine:7474                                   # on each developer's machine
```

`premise team` does two things:

1. **Pushes this machine's store into the shared graph** with `relate push`.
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

Run on the machine of the agent that wrote two callers, after another
machine's agent removed a parameter:

```
Code on b uses a function version that was changed on another machine or branch:
  convert_weights() in kernels.py was changed on branch a (its parameters changed); cpu.py here still uses the old version
  convert_weights() in kernels.py was changed on branch a (its parameters changed); width_log.py here still uses the old version
```

It exits 1 when a function's parameters changed or it was removed, 0 when
nothing was found or only bodies changed, 2 on an error. `--json` prints the
rows. `PREMISE_TEAM` can hold the URL; `NEO4J_USERNAME` and `NEO4J_PASSWORD`
hold the credentials.

**At the end of every turn.** Set `PREMISE_TEAM` to the URL where the hooks
run, and the end-of-turn hook does the same push and the same two questions.
The agent is told about a function whose parameters changed or that was
removed, with the old and new definition line, once:

```
Premise, from the graph shared by every machine on this repository:
Code on b uses a function version that was changed on another machine or branch:
  convert_weights() in kernels.py was changed on branch a (its parameters changed); cpu.py here still uses the old version
    was: def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):
    now: def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):

convert_weights() as the other branch now has it:
    def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):
        ...

The other branch may exist only on another machine, so it may not be possible to fetch it. Do not break code that works on this branch to match it. Tell the user which calls will need to change when the two branches are merged, and what the change is.
```

The message includes the whole changed function as the other branch now has
it (shortened to `...` here), so the agent can say what the change is without
seeing that branch.

What the local check already reports in the same turn is not said twice. If
the shared graph cannot be reached, the hook says so on stderr and the local
message is unaffected. On loopback the push and the two questions add about
30 ms to the end of a turn.

Who this is for: several people running agents on their own machines, or one
person running agents in separate sandboxes or cloud sessions. In both cases
the stores are apart, so without a shared graph nothing is known until one
branch is merged and the other is rebuilt.

[`bench/team.py`](../bench/team.py) runs this with two stores standing in for
two machines and a shared store served on loopback: the hook tells each agent
as above, tells neither twice, and a second push creates nothing.
The last example on the [graph page](https://premise.anshdawda.me/graph#team)
walks through the shared store such a run makes, step by step.

**Run with two real agents.** [`bench/live_team.py`](../bench/live_team.py)
runs two real agent sessions on two separate clones, each with its own store,
with nothing merged and neither branch fetched. In the run kept in
[`bench/results/live-team/`](../bench/results/live-team/), both agents were
told at the end of their turn. Neither changed code, as the message asks:
the other branch was not on its machine, and its own branch worked as it
was. Each told its user which two calls to change at merge time and how.
The second agent also noticed that its calls pass the removed parameter by
position, so the merged code would run and quietly pack with the wrong group
size instead of failing. The script then merged both branches without
applying that advice, and the merged code did exactly that. So this is a
warning for the people merging, earlier than any other check gives one. The
fix still happens when the branches meet, where `premise check` takes over.

Limits:

- It does not grade each call the way `premise check` does. It says whether a
  function's parameters or only its body changed; `premise check` stays the
  judge once the other branch is fetched.
- One shared graph per repository: functions are keyed by path.
- `relate push` targets anything that speaks the Neo4j HTTP Query API, so a
  Neo4j or Aura database should work as the shared graph. Only a shared
  Relate store has been run here.
- `relate serve` has no TLS. Use it on a trusted network.
- The push sends everything in the local store, including the text of each
  prompt. Everyone who can read the shared graph can read those.
- Branches are matched by name. Two people using the same branch name for
  different work are treated as one branch.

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
   the code binds to a class, and links the edit to the current version of each
   callee with a `RESTS_ON` edge. Reading the definition is not required.
3. **Check.** `premise check` snapshots the same symbols at two commits: the
   base ref now, and the fork point (`git merge-base`). One Cypher traversal
   ([`premise/stale.cypher`](../premise/stale.cypher)) returns every edit that
   rests on a version the base has changed since the fork.
4. **Grade.** For each stale edit, [`premise/contract.py`](../premise/contract.py)
   compares the function's contract before and after: its parameters, the
   literals it returns, the errors it raises and its defaults. `broken` means
   the function is gone or a recorded call no longer fits its parameters.
   `changed` means the contract changed in a part the caller visibly uses, such
   as an error it catches. Both are briefed; only `broken` fails the check.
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
   `broken` or `changed` one is recorded as a `BREAKS` edge from the branch's
   edit to the caller version. The `Stop` hook tells the author once, with
   both signatures and the callers; `premise check` exits 1 while a `broken`
   one is open. Every check grades it again against what the branch holds
   now, so it closes when the branch has merged the base and rewritten the
   caller so that it fits, or when the function takes the old calls again.
   Merging the base alone leaves it open. Run against the three real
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
([Measurements](#measurements)).

### What the graph models

```
(:Session)-[:ASKED]->(:Prompt)
(:Session)-[:MADE]->(:ToolCall {tool, path, branch, ts, prompt})
(:Symbol {key: "path#qualname"})-[:HAS_VERSION]->(:SymbolVersion {hash, sig, text, calls, kind})
(:ToolCall)-[:READ | :WROTE | :REPLACED]->(:SymbolVersion)
(:ToolCall)-[:RESTS_ON {via, callers}]->(:SymbolVersion)
(:Ref {name, commit})-[:HAS]->(:SymbolVersion)        snapshots written by `premise check`
(:ToolCall)-[:FLAGGED {severity, ts, told}]->(:SymbolVersion)   stale against this version
(:ToolCall)-[:BREAKS {callee, ts, told}]->(:SymbolVersion)      this edit's change to `callee` breaks this caller on the base
(:ToolCall)-[:WARNED {callee, told}]->(:SymbolVersion)          this edit's agent was told about this caller on another branch
(:SymbolVersion)-[:CALLS]->(:SymbolVersion)           which version of the code calls which
```

The relationships that matter:

- An edit `RESTS_ON` the version of each function it calls, when it is made.
- Versions replace each other: an edit `REPLACED` one version and `WROTE` the next.
- Code `CALLS` code, version to version.
- The base branch `HAS` a version of each function at the fork point and now.

### The check is a path query

"Which of my edits rest on a version the base has since replaced, and what is
built on them, through any number of calls" is a path query, not a join over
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

### Relate features relied on

- Cypher `MERGE` / `UNWIND` with parameters for idempotent writes, and
  uniqueness constraints on every key.
- The fsync'd write-ahead log: the recorder commits and exits without closing,
  which skips the checkpoint and halves hook latency. The `Stop` hook and
  `premise check` checkpoint instead.
- The single-writer lock, handled with jittered retry.
- Read-only opens beside a writer.
- Cypher 25 quantified path patterns: one finds edits built on a stale edit
  through any number of the branch's own functions (`DOWNSTREAM` in
  [`premise/check.py`](../premise/check.py)).

### Setup and run

`pip install relate-db` is pulled in by the package; no
server, no configuration. Inspect the store directly with the Relate CLI:

```bash
relate --read-only -d .premise/store "MATCH (t:ToolCall)-[:RESTS_ON]->(v) RETURN t.path, v.name LIMIT 10"
```

### Where the data lives

| Path | What it is |
| --- | --- |
| [`examples/demo.rl`](../examples/demo.rl) | The demo's graph as a single file, in the repo. No setup needed to inspect it |
| `examples/*.rl` | The graph page's other examples, built by [`examples/build.py`](../examples/build.py) |
| `.premise/store` | The live directory store, in the main checkout of a repository you use Premise on. Git-ignored, created on the first hook call. `PREMISE_STORE` overrides the path |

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

Everything on any branch that reaches `convert_weights` through a chain of
calls, with the path:

```bash
relate --read-only -d examples/demo.rl "MATCH (w:SymbolVersion) (()-[:CALLS]->(m)){1,6} (:SymbolVersion {name: 'convert_weights'}) RETURN w.path, w.name, [x IN m | x.name] AS through"
```

The staleness query itself, against the same file:

```bash
relate --read-only -d examples/demo.rl --param 'branch="b"' --param 'now="now:main:b"' --param 'fork="fork:main:b"' "$(grep -v '^//' premise/stale.cypher)"
```

### In the browser, nothing to install

[Explore the graph](https://premise.anshdawda.me/graph)
has six examples, from one function and one caller to this demo and its
fix, and last the first case again with the two agents on different machines.
Each starts with the code the agents changed, then draws the graph step by step; each step
lights part of the drawing and shows the Cypher query that finds it, with its
rows. The other five stores sit next to this one (`examples/*.rl`), recorded
the same way, by replaying hook payloads through the real recorder and hooks
([`examples/build.py`](../examples/build.py)). The sixth, `examples/team.rl`,
is the shared graph: each agent records into its own store, and the end-of-turn
hook pushes both into a store served by `relate serve` (see
[One graph for a team](#one-graph-for-a-team)). Relate compiled to WebAssembly
(`@relate/relate-wasm` 1.0.1) runs in the page. The browser build cannot open a
store file, so the page loads a JSON copy of each store, exported by
[`site/graph_export.py`](graph_export.py), and runs every step's query again on
it. `bench/checks.py` records each example again and fails if a store or its
copy drifts. Recording the sixth again needs the Relate CLI; without it the
check only compares the store with its JSON copy. The [saved questions](#graph-queries-for-agents) and the queries
above are one click each, and a result lights the nodes and relationships it
names on the drawing.

### Serving a store

With stock Relate 1.0.1 and no code from this repo, any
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
SQLite, asks both questions above in SQL, and checks that the rows are the
same as Relate's:

| Question | Cypher on Relate | SQL on SQLite |
| --- | --- | --- |
| Which edits on branch b rest on a version main has replaced | 6 lines | 17 lines, 9 joins |
| What reaches `convert_weights` through up to six calls, and through what | 2 lines | 15 lines, a recursive query |
| Schema to write first | none | 6 tables, 5 indexes |

Both answer in under a millisecond on a graph this small, so speed is not the
reason. The chain question shows the difference. In Cypher:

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

- **The check reads as the thing it checks.** Each `MATCH` line is one sentence
  of the rule: an edit rests on a version, the fork had one version of that
  function, main now has another.
- **New kinds of fact need no migration.** `FLAGGED`, `BREAKS` and `WARNED`
  were each added as a relationship type, with no change to stored data.
- **An agent can ask its own questions.** `relate serve` puts `get_schema` and
  `read_cypher` on any store over MCP with no code from this repo, and a path
  question an agent writes is a line or two.
- **The store speaks Bolt and the Neo4j HTTP API**, so Neo4j drivers and tools
  can read a Premise graph as it is.
- **Stores merge.** `relate push` merges one store into another on its
  constraints, which is all of [One graph for a team](#one-graph-for-a-team).

### Things found in Relate 1.0.1

Found along the way, all worked around in code and marked there:

- Two processes creating the same directory store at once: the loser fails with
  `ambiguous legacy storage role`. Store creation is serialized with a file lock.
- The Python package reports a locked store as `OperationalError` with
  `retryable = False`; the recorder matches on the message.
- Grouping by a node taken from a quantified-path group loses its properties.

## Measurements

From `bench/`, on macOS arm64, Python 3.12, Relate 1.0.1. Raw output is in
[`bench/results/`](../bench/results).

| Measure | Value |
| --- | --- |
| Hook latency per tool call | 40.4 ms median, 42.6 ms p95 (n=360); a bare Python process is 17.1 ms |
| Stop hook on the base branch (checkpoint only) | 85.7 ms median |
| Stop hook on a feature branch (checkpoint and check, both directions) | 0.20 s median on the demo repo; 0.39 to 0.81 s on five real PRs; 7.3 s and 8.0 s on two vllm PRs ([`bench/stop.py`](../bench/stop.py), 10 calls each) |
| Two sessions writing flat out, 360 calls | 13 lock conflicts, all retried, 0 writes lost |
| Four sessions writing flat out, 720 calls | 315 lock conflicts, all retried, 0 writes lost, worst call 3.8 s |
| Scripted example (`bench/race.py`) | 3 of 3 stale callers flagged, 0 false positives, control clean |

The two vllm PRs change many functions with common names (`__init__`, `apply`),
so the other direction reads about 190 files the base changed. The example hook
configurations give the Stop hook 60 s.

CI runs [`bench/checks.py`](../bench/checks.py) and [`bench/race.py`](../bench/race.py)
on every push ([workflow](../.github/workflows/ci.yml)). `bench/checks.py` covers the edge cases: a caller written without reading the
definition, docstring-only changes, reverted changes, a syntax error mid-edit,
same-named functions in different modules, removed symbols, class constructors,
CRLF files, branch switches mid-session and linked worktrees.

## Which agents

| Agent | Hook configuration | Checked live on |
| --- | --- | --- |
| Claude Code | [`hooks/settings.example.json`](../hooks/settings.example.json) to `.claude/settings.json` | 2.1.322 |
| agy (Antigravity CLI) | [`hooks/agy-hooks.example.json`](../hooks/agy-hooks.example.json) to `.agents/hooks.json` | 1.4.12 |
| Codex CLI | [`hooks/codex-hooks.example.json`](../hooks/codex-hooks.example.json) to `.codex/hooks.json`. Its file reads are shell commands and are not recorded | 0.169 |

- **Claude Code**: supported. Checked live on 2.1.322: a session on a branch was
  told at the end of its turn, fixed its caller, and the check went green.
- **agy (Antigravity CLI)**: supported through
  [`hooks/agy-hooks.example.json`](../hooks/agy-hooks.example.json), copied to
  `.agents/hooks.json`. Checked live on 1.4.12 with two real agents in two
  worktrees: the stale call and the function built on it were flagged, the
  agent was told, merged `main` and fixed the call. agy does not send a file's
  content before an edit, so the recorder rebuilds it (see `from_agy`).
- **Codex CLI**: supported through
  [`hooks/codex-hooks.example.json`](../hooks/codex-hooks.example.json), copied to
  `.codex/hooks.json`; Codex asks you to approve the hooks once per checkout.
  Checked live on 0.169 with two real agents: flagged, told ("Blocked by hook"),
  fixed. Codex edits through `apply_patch`, which the recorder splits into
  per-file edits (see `from_codex`); its file reads are shell commands and are
  not recorded.

The warning goes to whichever agent next ends a turn in that worktree, which may
not be the session that made the edits.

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
  - The first snapshot in a worktree hashes every file once, so the first Bash
    call in a large repository is slow. Snapshots leave unreachable objects
    behind until `git gc` removes them.
- Python only at symbol level. Other files are tracked as one whole-file hash,
  labelled `file` in the results.
- Calls are resolved through imports and same-file names. A method call is
  resolved when the code binds the object to a class by name: `x = Cls(...)`,
  `self.x = Cls(...)`, a parameter annotated `x: Cls`, or a module-level
  instance imported from another file. Other method calls fall back to a name
  match against methods the session read. Inherited methods, values returned
  from calls, dynamic dispatch and star imports are not followed.
- Modules are looked up in each directory from the importing file up to the
  repository root, and in `src/`. Installed packages are ignored.
- The contract covers how a function is called and the literals and errors
  visible in its own body. A change in what it computes, in the shape of what
  it returns, or in an error raised further down is not named.
- The check works in both directions: it tells the branch whose calls went
  stale, and the branch that changed a function the base has since gained
  callers of. The second direction has these limits:
  - It reports only while the base still holds the function as it was at the
    fork. If both sides changed it, nothing is reported; git usually reports
    that as a conflict.
  - Callers on the base are resolved the same way as an agent's own calls, so
    the same calls are missed: inherited methods, dynamic dispatch, star
    imports. There is no name-match fallback for methods here.
  - Callers are told to the author only. Whoever merged them into the base is
    not told.
  - It adds two `git show` calls per candidate file to the check. On the
    three real cases it took 0.25 to 0.8 s of a 0.5 to 2 s check.
  - Like the first direction, it only knows the changes a recorded session
    made. A function changed by hand, or by a command the Bash hook does not
    record, is not checked.
- Web fetches are not recorded.

## Layout

```
premise/        recorder (hook), check and queries, report, demo builder and its fixture repo
hooks/          hook configuration for each agent, and an MCP server configuration
bench/          real-case replay, agent test, scripted example, latency, concurrency and regression checks
examples/       a recorded store to inspect without running anything
docs/           spike notes
site/           the website, and this documentation (site/docs.md)
```

## Related work

Premise is a practical implementation of an established idea, not a new one.

- [STORM: Multi-agent Collaboration with State Management](https://www.alphaxiv.org/abs/2605.20563)
- [Claim Plane: Enforceable Change Intents and Dynamic Scope for Parallel Coding Agents](https://arxiv.org/pdf/2607.21909)
- [EA-Graph: Artifact-Anchored Verification Memory for Coding Agents](https://arxiv.org/html/2608.04278)

Among the Relate hackathon entries that were public on 2026-11-26, I found
none that checks code across branches.

## AI use

Co-written with Claude Code, directed and reviewed by [me](https://github.com/unshDee).
The agent test ([`bench/agents.py`](../bench/agents.py)) runs Claude Sonnet as
the agent under test; its judge is fixed code, not a model. Premise itself
calls no model: the recorder and the check are deterministic.

Third-party libraries: [Relate](https://relatedb.ai/) (`relate-db` 1.0.1),
[tree-sitter](https://tree-sitter.github.io/) with `tree-sitter-python`, and
[Rich](https://rich.readthedocs.io/) for the report.

## License

[MIT](../LICENSE).
