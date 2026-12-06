<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/premise-mark-dark.svg">
    <img src="docs/premise-mark-light.svg" width="64" height="64" alt="">
  </picture>
</p>

<h1 align="center">Premise</h1>

<p align="center">
  Premise compares the code on two branches and tells the agent that has not merged yet which calls will break after the merge.<br>
  <a href="https://premise.anshdawda.me">Website</a> · <a href="https://premise.anshdawda.me/docs">Docs</a> · <a href="https://youtu.be/ViRytzQ2sSs">Video</a> · built for the <a href="https://relate.devpost.com/">Relate by Neo4j Hackathon</a>
</p>

I ran real agents on nine real cases from public repositories, ten runs
each. Told nothing, all 90 runs merged without a conflict and left the code
broken; that agent has no reason to look at the main branch, so this is the
starting point and not a result. Told by Premise which calls to fix, the
agent merged main and the code worked in 89 of 90. Told only which function
had changed, in a notice I wrote by hand for each case, it worked in 87 of 90,
in half again as many turns and at 1.8 times the cost per run
([details](#does-it-help)).

## Where to look first

1. Open the [examples page](https://premise.anshdawda.me/graph): nine examples, each
   drawn step by step, with each step's query run again by Relate in your browser.
2. Open the two example pull requests in this repository. On
   [#1](https://github.com/unshDee/premise/pull/1), git reports no conflict
   and the Premise GitHub Action fails the check, with a comment naming the
   three calls that break. On [#2](https://github.com/unshDee/premise/pull/2),
   the next commit fixes the calls and the check passes.
3. Query the demo's graph yourself. It is one file in this repository,
   [`examples/demo.rl`](examples/demo.rl), and the two queries are in
   [step 4 of Setup and run](#setup-and-run). This needs a clone and the
   Relate CLI.
4. Run `uv run premise demo` after steps 1 and 2 of
   [Setup and run](#setup-and-run). It replays one example in both merge
   orders and prints what each agent is told.
5. Where Relate does the work, in the docs:
   [the check is a path query](https://premise.anshdawda.me/docs#the-check-is-a-path-query);
   [stores from several machines merged with `relate push`](https://premise.anshdawda.me/docs#one-graph-for-a-team) (`premise team`);
   [read-only readers beside a recording writer](https://premise.anshdawda.me/docs#storage-mode-a-directory-store);
   [the same questions in SQL](https://premise.anshdawda.me/docs#the-same-questions-in-sql).

## Use case

Agent A changes a function. Agent B, on another branch, writes calls to the old
version in different files. Git merges both without a conflict, in either
order, and the code is broken. In eight known cases the main branch stayed
broken for between half an hour and a week, and Git reported nothing. Premise
records what each agent reads and edits in a [Relate](https://relatedb.ai/)
graph, and tells whichever agent has not merged yet, at the end of its turn:

- If A's branch is merged first, B is told what changed and which of its files
  still call the old version.
- If B's branch is merged first, A is told which callers on the base its change
  breaks.
- If A and B both change the same function, before either is merged, the agent
  is told right after its edit, with the function as git would merge the two
  changes, or that git will report a conflict there.

Each call is graded against the function's contract: its parameters, defaults,
raised errors and returned literals, the fields of a dataclass, whether it is
`async`, and how many values it returns. A change that no call visibly depends on
does not interrupt the agent. Agents on different machines are told too, before
either branch is merged: `premise team` merges each machine's graph into one.
Premise follows functions, methods and classes in Python code only. Every other file is
tracked as one whole-file hash.

The relationships that matter: an edit `RESTS_ON` the version of each function
it calls; an edit `REPLACED` one version and `WROTE` the next; code `CALLS`
code, version to version; the base branch `HAS` a version of each function at
the fork point and now.

![Three edits on branch b use a function whose signature changed on main](site/media/docs/report-stale.svg)

## How it uses Relate

- **Mode:** directory store, at `.premise/store` in the repository's main
  checkout. The demo's graph also ships as a single file,
  [`examples/demo.rl`](examples/demo.rl), to inspect without running anything.
- **Why this mode:** every hook call is a short-lived process, so the graph
  must be on disk and `:memory:` cannot work. A directory store can be opened
  read-only beside its writer, so queries never block a recording hook. All
  worktrees share the one store, which is how a check on branch B sees what a
  session on branch A did.
- **What the graph models:**

```
(:Session)-[:ASKED]->(:Prompt)
(:Session)-[:MADE]->(:ToolCall {tool, path, branch, ts})
(:Symbol)-[:HAS_VERSION]->(:SymbolVersion {hash, sig, text, calls})
(:ToolCall)-[:READ | :WROTE | :REPLACED]->(:SymbolVersion)
(:ToolCall)-[:RESTS_ON {via, callers}]->(:SymbolVersion)
(:SymbolVersion)-[:CALLS]->(:SymbolVersion)
(:Ref {name, commit})-[:HAS]->(:SymbolVersion)
(:ToolCall)-[:FLAGGED {severity, told}]->(:SymbolVersion)
(:ToolCall)-[:BREAKS {callee, told}]->(:SymbolVersion)
(:ToolCall)-[:WARNED {callee, told}]->(:SymbolVersion)
(:ToolCall)-[:OVERLAPS {branch, verdict, told}]->(:SymbolVersion)
```

This shows the main properties. The full list, with what each holds, is in
[What the graph models](https://premise.anshdawda.me/docs#what-the-graph-models).

The check is a graph traversal. This is the core of
[`premise/stale.cypher`](premise/stale.cypher): every edit on a branch that
rests on a version the base has changed since the fork.

```cypher
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
```

A second traversal, a Cypher 25 quantified path pattern, finds code built on a
flagged edit, up to six calls away.

Stores merge: `premise team` pushes a copy of each machine's store, without
prompt text and with each branch named after its clone, into one shared graph
with `relate push`, keyed on the recorder's uniqueness constraints. The shared
graph can be a store served by `relate serve` or a Neo4j or Aura database; I
ran it once against Aura Free. One query on the shared graph then returns
each caller on this machine together with the version it was written against
and the version another machine wrote in its place, and each call is graded
from those texts, without that machine's files. The graded query has been run
against `relate serve` only.

Agents in several worktrees write to one store at once. In
[`bench/concurrency.py`](bench/concurrency.py), four sessions ran 720 hook
processes flat out on Relate 1.4.0: 372 of them found the store locked by
another writer and retried, 892 retries in all, at most 14 in one process
(slowest process 1,909.51 ms), and every tool call, `READ` and `WROTE` edge was
stored. With two sessions, 24 of 360 processes retried, 27 retries in all.

Premise also relies on `MERGE` and `UNWIND`, the write-ahead log and read-only
opens beside a writer. Stock Relate 1.4.0 serves any store read-only over HTTP,
Bolt and MCP ([command](https://premise.anshdawda.me/docs#serving-a-store)).
Both traversals, every query, the same questions in SQL and two Relate issues
found: [How Relate is used](https://premise.anshdawda.me/docs#how-relate-is-used).

## Setup and run

Prerequisites: macOS or Linux, Python 3.12, [`uv`](https://docs.astral.sh/uv/),
git. To query the graph from a shell you also need the `relate` CLI (step 3),
which the `relate-db` Python package does not include.

1. Clone and install:
   ```bash
   git clone https://github.com/unshDee/premise && cd premise
   uv sync --python 3.12
   ```

2. Run the demo. It replays one example in both merge orders through the real recorder
   and prints what happened. `--watch` adds a local page that replays it.
   ```bash
   uv run premise demo
   ```

3. Install the Relate CLI to `~/.local/bin` ([docs](https://relatedb.ai/docs/get-started/install/)):
   ```bash
   curl -sSfL https://relatedb.ai/install.sh | bash
   ```

4. See the graph. Which edits on branch `b` of the demo rest on `convert_weights`,
   then everything that reaches it through a chain of up to six calls:
   ```bash
   relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.id, e.path, d.via, d.callers"
   relate --read-only -d examples/demo.rl "MATCH (w:SymbolVersion) (()-[:CALLS]->(m)){1,6} (:SymbolVersion {name: 'convert_weights'}) RETURN w.path, w.name, [x IN m | x.name] AS through"
   ```

The demo's sessions are replayed hook payloads, not live agents. For your own
repository, see [Using it on your own repo](https://premise.anshdawda.me/docs#using-it-on-your-own-repo).

## Where the data lives

| Path | What it is |
| --- | --- |
| [`examples/demo.rl`](examples/demo.rl) | The demo's graph as a single file, in the repo. No setup needed to inspect it |
| `examples/*.rl` | The examples page's other examples, built by [`examples/build.py`](examples/build.py) |
| `.premise/store` | The live directory store, in the main checkout of a repository you use Premise on. Git-ignored, created on the first hook call. `PREMISE_STORE` overrides the path |

## Does it help?

Nine real cases of this from public repositories, ten runs each (Claude
Sonnet, with file tools and git). The table shows whether the code worked
after the merge.

| What the agent is told | Works | Merge conflict | Merges cleanly, broken | Cost per run |
| --- | --- | --- | --- | --- |
| Nothing | 0 of 90 | 0 | 90 | $0.03 |
| To check the merge, not what changed | 58 of 90 | 0 | 32 | $0.10 |
| Only which name changed (written by hand) | 87 of 90 | 0 | 3 | $0.11 |
| Premise's briefing | 89 of 90 | 0 | 1 | $0.06 |

Nothing sends the plain notice today; it measures what the detail in
Premise's message adds, which here is fewer turns and lower cost, not a
measurably better outcome: 89 against 87 of 90 is too close to tell apart.
With a smaller model (Claude Haiku) the briefing worked in 85 of 90 runs and
the plain notice in 77.
In the same test with agents that could not run git, 63 of 90 briefed runs
worked (22 merge conflicts, 5 merged broken) against 50 of 90 with the plain
notice (31 conflicts, 9 merged broken).

Replaying twelve real cases, the check flagged the call that broke in 11 of 12.
Three of the eleven are caught by contract parts I wrote after reading those
cases, so this is not a blind test; on 1,950 other merged PRs the check raised no
notice at all. The agent test above used nine of the eleven. [Method, the nine cases and limits](https://premise.anshdawda.me/docs#does-it-help).

How often two branches end up like this: I counted from git history in five
busy Python repositories. Of 8,146 pull requests merged in two weeks, 530,
about 1 in 15, added a call to a function the other side had changed. One of
the 530 merged without a conflict and left the main branch broken: vllm #61798
used three classes that #61452 had removed, and main stayed broken for 5.7
hours. Every case is linked in the docs.

Counted earlier, inside those same pull requests: in 24 of them a call
stopped binding when the PR took in the default branch, 58 calls in all, and
every one was fixed before the PR merged. That is the moment Premise tells
the agent.

A seeded test makes 4,525 mechanical changes to real functions in 13
repositories and lets Python's own `Signature.bind()` say which ones break a
call. The first run found 2,525 of 2,538 breaking changes and wrongly
reported 109 of 1,987 harmless ones, which exposed four faults. After fixing
them, on a second seed: 2,519 of 2,519 found and 0 of 1,986 wrongly reported,
among calls the recorder can resolve
([`bench/results/seeded.md`](bench/results/seeded.md)).

Sixteen agents started from one commit on each of five repositories, each
with an unrelated task: in 600 pairs of branches, none conflicted, none left
a call that does not bind, and Premise reported nothing as broken
([`bench/results/parallel-total.md`](bench/results/parallel-total.md)).

`premise check --tests "uv run pytest"` also runs the tests the graph says
reach both sides' changes, in the code git's merge produces, for a change in
what a function does where every call still fits. On three real cases of
that kind, one of them the case the contract check misses, it reported the
test that broke main each time, after two fixes to the selection that I made
on seeing it miss
([docs](https://premise.anshdawda.me/docs#tests-in-the-merged-code)).

Two real Claude Code sessions, run through the hooks once in each merge order
([`bench/live.py`](bench/live.py)): both times the agent that had not merged was
told, and fixed its two stale calls ([`bench/results/`](bench/results)).

Two more live runs ([`bench/live_contract.py`](bench/live_contract.py)) cover
a change in a function's body that another agent's test depends on: a test
that asserts the old arguments on a mock, and a test that puts tuples of the
old length on a queue. Both times both agents were told, the agent that had
not merged fixed its test, and the tests on main pass.

When two branches change the same function, Git often merges them without a
conflict into a function neither agent has seen. Premise shows each agent that
merged function. In one live run ([`bench/live_overlap.py`](bench/live_overlap.py)),
one agent clamped values to the 8-bit range and another added a 4-bit path to
the same function. Both were told; the second read the merged function, saw
its 4-bit values would overflow, and fixed it before any merge.

## Documentation

At [premise.anshdawda.me/docs](https://premise.anshdawda.me/docs), and as [`site/docs.md`](site/docs.md) here.

- [How it works](https://premise.anshdawda.me/docs#how-it-works): record, link, check, grade, follow the chain, tell and track, the other direction
- [Warned before either branch is merged](https://premise.anshdawda.me/docs#warned-before-either-branch-is-merged): right after an edit changes a function, the agent is told which unmerged branches call the old version, and which have changed the same function, with git's merge of the two
- [On pull requests](https://premise.anshdawda.me/docs#on-pull-requests): `premise check --from-git` and a GitHub Action fail a pull request that git would merge without a conflict, and comment on it with the calls that break
- [One graph for a team](https://premise.anshdawda.me/docs#one-graph-for-a-team): `premise team <url>` pushes a copy of each machine's store (no prompt text unless `PREMISE_TEAM_SEND_PROMPTS=1`) into a shared graph with `relate push`, over the HTTP Query API (`relate serve`, or Neo4j or Aura at its https address), and tells a branch about edits made on other machines
- [Using it on your own repo](https://premise.anshdawda.me/docs#using-it-on-your-own-repo): hooks, commands, settings
- [Which agents](https://premise.anshdawda.me/docs#which-agents): Claude Code, agy, Codex CLI
- [Measurements](https://premise.anshdawda.me/docs#measurements): hook latency, lock conflicts, the scripted example
- [Blame for agents](https://premise.anshdawda.me/docs#blame-for-agents): `premise blame path:line` shows the edit that wrote a line and what it rested on
- [Graph queries for agents](https://premise.anshdawda.me/docs#graph-queries-for-agents): `premise mcp` serves the graph over MCP, with six saved questions
- [Examples](https://premise.anshdawda.me/graph): nine examples drawn step by step, run by Relate in your browser (WebAssembly)
- [Known limits](https://premise.anshdawda.me/docs#known-limits)
- [Related work](https://premise.anshdawda.me/docs#related-work)

## AI use

Co-written with Claude Code, directed and reviewed by [me](https://github.com/unshDee).
The agent test ([`bench/agents.py`](bench/agents.py)) runs Claude Sonnet as the
agent under test; its judge is fixed code, not a model. Premise itself calls no
model.

Libraries: [Relate](https://relatedb.ai/) (`relate-db` 1.4.0),
[tree-sitter](https://tree-sitter.github.io/) with `tree-sitter-python`, and
[Rich](https://rich.readthedocs.io/).

## License

[MIT](LICENSE).
