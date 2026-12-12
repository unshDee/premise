<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/premise-mark-dark.svg">
    <img src="docs/premise-mark-light.svg" width="64" height="64" alt="">
  </picture>
</p>

<h1 align="center">Premise</h1>

<p align="center">
  Premise compares the code on two branches and tells the agent that has not merged yet which calls will break after the merge.<br>
  <a href="https://premise.anshdawda.me">Website</a> · <a href="https://premise.anshdawda.me/graph">Examples in the browser</a> · <a href="https://premise.anshdawda.me/docs">Docs</a> · <a href="https://youtu.be/ci16maVVd_Q">Video</a> · built for the <a href="https://relate.devpost.com/">Relate by Neo4j Hackathon</a>
</p>

Agent A changes a function. Agent B, on another branch, adds a call to the old version in a different file. Git merges the two without a conflict, in either order, and the merged code fails. In vllm, [#65542](https://github.com/vllm-project/vllm/pull/65542) removed `input_dtype` and [#63711](https://github.com/vllm-project/vllm/pull/63711) added a test that still passed it; both passed their checks, and the type check failed on main until [#65810](https://github.com/vllm-project/vllm/pull/65810). Premise records which function versions each edit calls, in a [Relate](https://relatedb.ai/) graph, and tells the agent that has not merged yet which calls to fix.

Premise is for a repository several developers work on at once, each with their own agents. With `premise team`, one shared graph in Relate tells each agent when another developer's unmerged branch changed a function it relies on, before either branch is pushed or merged ([One graph for a team](https://premise.anshdawda.me/docs#one-graph-for-a-team)). Without hooks, the GitHub Action checks each pull request against the base branch, and `premise pairs` checks open pull requests against each other.

- `premise check --from-git --base main`: on one unmerged branch, which calls no longer fit the function as `main` has it now, and which names its new lines use that `main` no longer defines or imports.
- `premise pairs`: of all unmerged local branches, or with `owner/repo` a GitHub repository's open pull requests, which pairs git merges without a conflict in either order and leave a call that does not work.
- Hooks for Claude Code, agy and Codex CLI record each edit. When a turn ends, the agent is told which of its edits rest on code `main` has changed. In Claude Code it is also told, right after an edit changes a function, which unmerged branches call the old version.
- GitHub Action (`uses: unshDee/premise@main`): fails a pull request that git would merge cleanly and comments with the calls that break.
- Experimental, off by default: with `PREMISE_LANGS=1`, `check` and the hooks also read JavaScript, TypeScript, Go, Rust and Java, through the same Relate graph and the same Cypher check ([other languages](#other-languages-experimental)). In four Go projects it found six pairs of open pull requests that git merges without a conflict and that do not compile once both are merged: etcd [#22861](https://github.com/etcd-io/etcd/pull/22861) with [#22994](https://github.com/etcd-io/etcd/pull/22994) and with [#22896](https://github.com/etcd-io/etcd/pull/22896) (`undefined: newLessor`, [run](https://github.com/unshDee/premise/actions/runs/48907527117), [run](https://github.com/unshDee/premise/actions/runs/48907536945)), prometheus [#20798](https://github.com/prometheus/prometheus/pull/20798) with [#20829](https://github.com/prometheus/prometheus/pull/20829) (the tests of `storage/remote` do not compile, [run](https://github.com/unshDee/premise/actions/runs/48904348890)), prometheus [#20783](https://github.com/prometheus/prometheus/pull/20783) with [#20552](https://github.com/prometheus/prometheus/pull/20552) (`undefined: mutateSampleLabels`, [run](https://github.com/unshDee/premise/actions/runs/48905113465)), crush [#4614](https://github.com/charmbracelet/crush/pull/4614) with [#4218](https://github.com/charmbracelet/crush/pull/4218) (`go build` fails, [run](https://github.com/unshDee/premise/actions/runs/48901435288)) and ollama [#20386](https://github.com/ollama/ollama/pull/20386) with [#20291](https://github.com/ollama/ollama/pull/20291) (`go vet` fails, [run](https://github.com/unshDee/premise/actions/runs/48899123951)); [commits and method](bench/results/langs-pairs.md).

`premise check` on branch b of the demo, after branch a removed `input_dtype` and was merged into main (cut down from `uv run premise demo`):

```text
✗ 3 edits on b will break when it merges into main, and 1 more edit is built on them
  Git sees no conflict, so nothing else will catch this.

convert_weights() in kernels.py changed: it no longer takes `input_dtype` on main
  written against the old version on b:
    cpu.py  serve_on_cpu()
    width_log.py  log_width()
    test_cpu.py  test_cpu_conversion_keeps_every_weight()

Built on those edits, so broken with them:
    warmup.py  warm_up() → log_width() → old convert_weights()
```

**What was measured** ([method and limits](https://premise.anshdawda.me/docs#does-it-help)):

- Twelve real cases from merged pull requests, two PRs each that git merged cleanly and that broke main. Replaying them, the check names the breaking call in 11 ([method](https://premise.anshdawda.me/docs#does-it-help)). In the eight that a changed parameter list or a removed name explains, main stayed broken for between half an hour and a week.
- Nine of those eleven, Claude Sonnet, ten runs each: the merged code worked in 0 of 90 runs with no notice, 58 of 90 when told only to check the merge, 87 of 90 with a notice I wrote by hand and 89 of 90 with Premise's message. Premise's runs took 10.2 turns and $0.06 against 15.8 turns and $0.11. The judge decides whether each call fits with the same contract code as `premise check`; apart from that it reads every file of the merged code that names the function, checks that called and imported names still exist, and runs tests in one case only, LitServe.
- Open pull requests of eight Python repositories: 20 pairs merge without a conflict in either order and leave a call that does not work. Claude sessions found and read them, then ran them on GitHub runners: in 16 the merged code raises the expected error at the recorded line with the projects' own tests and with neither pull request alone ([runs](bench/results/pairs-run.md)). `premise check` reported 16 of the 20 when first run, and reports all 20 after fixes written from the four it missed, when the pull request that changes the function merges first. On 271 open pull requests checked against their default branch it found one more break, [prefect #24160](bench/results/pairs-run.md#an-open-pull-request-against-the-default-branch). In 35 more repositories `premise pairs` found 8 more pairs that fail in a run with both merged and with neither alone ([second scan](bench/results/heldout.md)). Every result and its limits are in the [docs](https://premise.anshdawda.me/docs#pairs-of-open-pull-requests).

**Try it locally** (Python 3.12, [`uv`](https://docs.astral.sh/uv/), git; no API key, no model is called). The demo is a small stand-in for vllm #63711:

```bash
git clone https://github.com/unshDee/premise && cd premise
uv sync --python 3.12
uv run premise demo
```

With nothing to install, the [examples page](https://premise.anshdawda.me/graph) runs real Relate queries in the browser (Relate compiled to WebAssembly) on nine graphs recorded by Premise's recorder; you can type your own Cypher, or change the graph and run the check again. Next: the [page for judges](https://premise.anshdawda.me/judges), the [docs](https://premise.anshdawda.me/docs), the [video](https://youtu.be/ci16maVVd_Q).

**On your own repository**, with no clone of Premise, on an unmerged branch of any Python git repository:

```bash
uvx --from git+https://github.com/unshDee/premise premise check --from-git --base main
uvx --from git+https://github.com/unshDee/premise premise pairs
```

`check` compares the branch's changed `.py` files with `main` and exits 1 when a call breaks. With `PREMISE_LANGS=1` in front of the command it also reads `.js`, `.ts`, `.go`, `.rs` and `.java` files (experimental). It writes its graph to `.premise/` at the top of the repository (`rm -rf .premise` deletes it). If `main` is not in the local history, use `--base origin/main`. `pairs` reads every local branch with commits `main` lacks (`--base`, `--branch NAME`), committed work only. It writes only git objects and a temporary worktree that it removes, does not change branches, the index or the working tree, and exits 1 when a pair breaks. [Details and limits](https://premise.anshdawda.me/docs#pairs-of-unmerged-branches)

![Branches remove a parameter and add callers of the old version; git merges cleanly and the type check fails](site/media/figures/1-the-failure.png)

## What Premise does

Premise records edits and the function versions they call in a [Relate](https://relatedb.ai/) graph. Before a merge, it tells the unmerged agent which calls to fix. It works in either merge order:

- If A's branch is merged first, B is told what changed and which of its files
  still call the old version.
- If B's branch is merged first, A is told which callers on the base its change
  breaks.
- If A and B both change the same function, before either is merged, the agent
  is told right after its edit, with the function as git would merge the two
  changes, or that git will report a conflict there.

The check reads parameters, defaults, errors, returned literals, dataclass fields, `async` status and return length. A change no caller visibly depends on does not interrupt the agent.

### `warm_up()` breaks through `log_width()`

In the demo, branch a removes `input_dtype` from `convert_weights()`. Branch b writes `log_width()`, which passes `input_dtype` to `convert_weights()`, and then `warm_up()`, which calls only `log_width()`. The edit that wrote `warm_up()` rests on `log_width()`, which main never changed, so a join on "edits that rest on a function main changed" does not return it. After the merge, calling `warm_up()` raises a `TypeError` from inside `log_width()`. Premise finds it with a Cypher 25 quantified path pattern that follows `CALLS` edges back from each flagged edit, up to six calls (`DOWNSTREAM` in [`premise/check.py`](premise/check.py)):

```cypher
MATCH (e1:ToolCall {branch: $branch})-[:FLAGGED]->(:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (e1)-[:WROTE]->(w0:SymbolVersion)-[:CALLS]->(:SymbolVersion)<-[:HAS_VERSION]-(sym)
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (w0)
MATCH (e:ToolCall {branch: $branch})-[:WROTE]->(w)
```

`premise demo` reports it as `warmup.py  warm_up() → log_width() → old convert_weights()`. Under "Evidence (graph path)" it also prints the graph path behind each finding; three of its lines:

```
  SymbolVersion 0ab0e847 of kernels.py#convert_weights <-RESTS_ON-
    ToolCall sess-b_04 (branch b, width_log.py log_width())
  ToolCall sess-b_07 (branch b, warmup.py) -WROTE-> warm_up() -CALLS-> log_width() -CALLS-> kernels.py#convert_weights, which ToolCall sess-b_04 RESTS_ON
```

SQL can answer these questions too. [`bench/sql_compare.py`](bench/sql_compare.py) copies the demo graph into SQLite and asks three questions both ways: which edits on branch b rest on a version main has replaced, what reaches `convert_weights` through up to six calls and through what, and which calls branch b wrote no longer bind to the version main has now (the rule of [`premise/binds.cypher`](premise/binds.cypher), on the demo recorded again with `PREMISE_BIND=cypher`). For each question SQLite returns the same rows as Relate. Cypher against SQL: 6 lines against 17, 2 against 15, and 18 against 36. The chain query in SQL is `WITH RECURSIVE` with a depth counter and a JSON array for the path, and on a call graph with cycles it needs one more condition that the path pattern does not. Before any query, the SQL needs 6 tables and 5 indexes for the first two questions, and 6 more tables and 3 more indexes for the third. Each query answers in under a millisecond either way on this small graph. Beyond the query, Relate gives Premise an embedded store that each short-lived hook opens in-process with no server, one directory store shared by every worktree (which is how the check on branch b sees branch a's edits), and `relate push` to merge stores from several machines.

Python is tracked by function, method and class. Other files are tracked by whole-file hash. Agents on different machines are told too, before either branch is merged: `premise team` merges each machine's graph into one.

![An agent edits a file, a hook records its dependencies, a query finds replaced versions, and the unmerged agent receives the calls to fix](site/media/figures/2-what-premise-does.png)

![Three edits on branch b use a function whose signature changed on main](site/media/docs/report-stale.svg)

## Does it help?

![Runs where merged code passed the judge, comparing no notice, a merge reminder, a hand-written notice and Premise's message](site/media/figures/4-agent-test.png)

I ran Claude Sonnet on nine of the eleven replayed cases the check flags, ten runs each, with file tools and git. The judge checks that calls bind and removed names are gone. It also runs repository tests in one case, LitServe. To decide whether each call fits the merged code, the judge uses the same contract code as `premise check`, and the same judge grades every run, whatever the agent was told.

The “Nothing” row is the starting point, not a result: that agent has no reason to inspect main.

| What the agent is told | Works | Merge conflict | Merges cleanly, broken | Cost per run |
| --- | --- | --- | --- | --- |
| Nothing | 0 of 90 | 0 | 90 | $0.03 |
| To check the merge, not what changed | 58 of 90 | 0 | 32 | $0.10 |
| Only which name changed (written by hand) | 87 of 90 | 0 | 3 | $0.11 |
| Premise's briefing | 89 of 90 | 0 | 1 | $0.06 |

![Hand-written notice versus Premise's message: 15.8 versus 10.2 turns per run, and $0.11 versus $0.06 per run](site/media/figures/5-turns-and-cost.png)

I wrote the plain notice by hand for each case; nothing sends it today, and to send one something would still have to detect the change. The measured difference is turns and cost: the hand-written notice took half again as many turns and 1.8 times the cost per run. [Method, cases and limits](https://premise.anshdawda.me/docs#does-it-help).

### Other measurements

| What was measured | Result | Where |
| --- | --- | --- |
| Claude Haiku | Premise: 85 of 90 worked; hand-written notice: 77 of 90. | [Agent tests](https://premise.anshdawda.me/docs#does-it-help) |
| Claude Sonnet without git | Premise: 63 of 90 worked, 22 conflicts, 5 merged broken. Hand-written notice: 50 of 90 worked, 31 conflicts, 9 merged broken. | [Agent tests](https://premise.anshdawda.me/docs#does-it-help) |
| Replay of twelve real cases | Flagged the broken call in 11 of 12. The agent test used nine of the eleven caught cases. | [Replay and method](https://premise.anshdawda.me/docs#does-it-help), [recorded output of each case](bench/results/replay-cases/) |
| Notices on other merged PRs | No notice across 1,950 PRs; 583 added Python and had a base that moved. Of those, 20 conflicted in git's merge and kept the first grading. | [False alarms](https://premise.anshdawda.me/docs#does-it-help) |
| How often this happened | Across 8,146 PRs in five Python repositories over two weeks, 530, about 1 in 15, added a call to a function the other side changed. One merged cleanly and broke main: vllm #61798 used three classes removed by #61452; main stayed broken for 5.7 hours. The count excludes unresolved calls and behaviour changes. Every case is linked in the docs. | [Count and limits](https://premise.anshdawda.me/docs#does-it-help) |
| Calls fixed inside PRs | In the same PRs, 24 calls stopped binding across 15 PRs when they took in the default branch and git merged it without a conflict. All were fixed before merging. Unavailable force-pushed commits are not counted. | [Count and limits](https://premise.anshdawda.me/docs#does-it-help) |
| Open pull requests | Among the open PRs of eight Python repositories, 20 pairs (19 distinct breaks, in four repositories) merge into the default branch without a conflict in either order and leave a call that does not work: in the merged code, a line one PR adds raises TypeError, AttributeError or NameError against a function the other PR changed, as read in the merged code by two separate Claude sessions, the second asked to disprove the first. 8 of the lines are in library code and 12 in tests. Run on GitHub runners, in 16 of the 20 the merged code raises the expected error at the recorded line with the projects' own tests and with neither PR alone. `premise check` reported 16 of the 20 when first run, and reports all 20 after fixes written from the four it missed, when the pull request that changes the function merges first. On 271 open pull requests checked against their default branch it found one more break, [prefect #24160](bench/results/pairs-run.md#an-open-pull-request-against-the-default-branch). In 35 more repositories `premise pairs` found 8 more pairs that fail in a run with both merged and with neither alone ([second scan](bench/results/heldout.md)). | [Pairs and limits](https://premise.anshdawda.me/docs#pairs-of-open-pull-requests), [every pair](bench/results/pairs.md), [runs](bench/results/pairs-run.md), [second scan](bench/results/heldout.md) |
| Other languages (experimental) | With `PREMISE_LANGS=1`, six pairs of open pull requests in four Go projects (prometheus, etcd, ollama, crush) that merge without a conflict in either order, each run on a GitHub runner. The check ran on 368 pairs in fifteen Go, TypeScript and Rust repositories and reported eight; all eight fail on a runner, six only with both merged. etcd #22861 with #22994 and with #22896: the tests of `server/lease` compile with any one merged alone and not with both (`undefined: newLessor`). prometheus #20783 and #20552: the tests of `scrape` compile with either merged alone and not with both (`undefined: mutateSampleLabels`). prometheus #20798 and #20829: the tests of `storage/remote` compile with either merged alone and not with both (`too many arguments in call to buildWriteRequest`). crush #4614 and #4218: `go build ./...` exits 0 with either merged alone and fails with both (`not enough arguments in call to mergeCallOptions`). ollama #20386 and #20291: `go vet ./mlxrunner/` exits 0 with either merged alone and fails with both (`not enough arguments in call to testRunnerCheckpoints`). Two more open pull requests, crush #3905 and prometheus #20770, merge without a conflict and do not compile against their default branch. On 157 open pull requests of six Go and TypeScript repositories, no run failed and one was reported. | [Pairs, commits and runs](bench/results/langs-pairs.md), [docs](https://premise.anshdawda.me/docs#other-languages-experimental) |
| Seeded changes | First seed: 4,525 mechanical changes in 13 repositories; 2,525 of 2,538 breaks found and 109 of 1,987 harmless changes wrongly reported. I fixed four faults. Second seed: 2,519 of 2,519 found, 0 of 1,986 wrongly reported, among calls the recorder can resolve. Python's `Signature.bind()` supplies the answer. | [First run](bench/results/seeded-first-run.md), [after the fixes](bench/results/seeded.md), [second seed](bench/results/seeded-seed77.md) |
| Sixteen agents on each of five repositories | Across 600 branch pairs with unrelated tasks: no conflicts, no non-binding calls, no broken findings after a grading fault was fixed. | [Results](bench/results/parallel-total.md) |
| Test selection with `--tests` | On three real cases, selected tests found the test that broke main each time, including a case where every call still fits. Test execution is off by default. | [Tests in merged code](https://premise.anshdawda.me/docs#tests-in-the-merged-code) |
| Live Claude Code sessions | In both demo merge orders, the unmerged agent fixed its two stale calls. Two body-contract fixture runs (a test that asserts the old arguments on a mock, and a test that puts tuples of the old length on a queue) also produced fixes, and the tests on main pass. | [Calls](bench/live.py), [body contracts](bench/live_contract.py), [results](bench/results), [details](https://premise.anshdawda.me/docs#does-it-help) |
| Same-function live run | One agent added an 8-bit clamp; another added a 4-bit path. Both were told. The second read the merged function and fixed the overflow before either merge. | [Script](bench/live_overlap.py) |

## How it uses Relate

![The branch b edit rests on the old function version, while branch a replaces it and main now holds the new version](site/media/figures/3-the-graph.png)

- **Mode:** a directory store at `.premise/store` in the main checkout. The demo also ships as [`examples/demo.rl`](examples/demo.rl).
- **Why this mode:** hooks are short-lived processes, so `:memory:` cannot retain the graph. Read-only queries can run beside a recording writer. All worktrees share the store, which is how a check on branch B sees what a session on branch A did.
- **Schema:** edits record what they read, wrote, replaced and depend on; refs record function versions at the fork and now.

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

The full properties are in [What the graph models](https://premise.anshdawda.me/docs#what-the-graph-models).

The core of [`premise/stale.cypher`](premise/stale.cypher) finds branch edits that depend on a version the base has replaced since the fork:

```cypher
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
```

A second traversal, the quantified path pattern shown [above](#warm_up-breaks-through-log_width), finds code built on a flagged edit, up to six calls away.

Whether a recorded call still binds to the current version of a function is decided in Python by default. With `PREMISE_BIND=cypher`, which is optional and off by default, one Cypher query decides it instead: [`premise/binds.cypher`](premise/binds.cypher). The recorder then also writes parameter and argument nodes (`(:SymbolVersion)-[:TAKES {pos, required, kind}]->(:Param)`, `(:SymbolVersion)-[:MAKES]->(:Call)-[:TO]->(:SymbolVersion)`, `(:Call)-[:PASSES {pos} | {kw}]->(:Param)`), and the query calls a call broken when a keyword it passes is gone, a required parameter is missing, it passes too many positional arguments, or a positional argument now lands on another parameter. On every finding compared, the query and the Python check gave the same verdict, 0 disagreements: seeded 3,930, replay 560, in-PR 29, unit 1,575, 271 open pull requests 557 ([`bench/results/binds-agree.md`](bench/results/binds-agree.md)). Grading again in the code git's merge produces stays in Python, because that code is not in the graph. To try it:

```bash
PREMISE_BIND=cypher uv run premise check --from-git --base main
```

`premise team` uses `relate push` to merge copies of machine stores into a shared graph, keyed by uniqueness constraints. Prompt text is omitted, and branch names identify their clone. The destination can be a store served by `relate serve`, Neo4j or Aura; I ran a push against Aura Free. Calls are graded from stored function texts without the other machine's files.

On Relate 1.4.0, [`bench/concurrency.py`](bench/concurrency.py) ran four sessions through 720 hook processes, with 372 processes retrying a locked store, 892 retries total, at most 14 per process and a slowest process of 1,909.51 ms; with two sessions, 24 of 360 processes retried, with 27 retries total, and both runs stored every tool call, `READ` edge and `WROTE` edge.

Premise also uses `MERGE`, `UNWIND`, the write-ahead log and read-only opens beside a writer. Stock Relate 1.4.0 serves stores read-only over HTTP, Bolt and MCP ([command](https://premise.anshdawda.me/docs#serving-a-store)). Both traversals, every query, the SQL comparison and two Relate issues found are in [How Relate is used](https://premise.anshdawda.me/docs#how-relate-is-used).

### Ask the graph yourself

From a clone, with the `relate` CLI from [step 3 of Setup and run](#setup-and-run) (`uv sync` does not install it):

```bash
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(:Symbol)-[:HAS_VERSION]->(cur:SymbolVersion)<-[:HAS]-(:Ref {name: 'now:main:b'}) WHERE old.hash <> cur.hash RETURN e.id AS edit, e.path AS file, d.callers AS callers, split(old.text, ':')[0] AS rested_on, split(cur.text, ':')[0] AS main_now ORDER BY edit"
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall)-[:WROTE]->(w:SymbolVersion {name: 'warm_up'}), p = (w)-[:CALLS*1..6]->(c:SymbolVersion {name: 'convert_weights'}), (:Ref {name: 'now:main:b'})-[:HAS]->(cur:SymbolVersion {name: 'convert_weights'}) RETURN e.id AS edit, [x IN nodes(p) | x.name] AS chain, split(c.text, ':')[0] AS calls, split(cur.text, ':')[0] AS main_now"
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[:RESTS_ON]->(v:SymbolVersion)<-[:REPLACED]-(by:ToolCall)<-[:MADE]-(:Session)-[:ASKED]->(q:Prompt) WHERE by.branch <> 'b' WITH v, by, q, e ORDER BY e.id RETURN v.path + '#' + v.name AS function, collect(e.id) AS edits_on_b, by.id AS replaced_by, by.branch AS branch, q.text AS prompt ORDER BY function"
```

They return the three edits on b that rest on the `convert_weights` version main replaced, with the old and new `def` lines; edit `sess-b_07` with the chain `[warm_up, log_width, convert_weights]`; and the edit, branch and prompt that replaced each function b rests on (`sess-a_02` on a, `sess-c_02` on c).

### Other languages (experimental)

Python is the language Premise grades in full. With `PREMISE_LANGS=1`, which is off by default, the same record and the same Cypher check also cover JavaScript, TypeScript, Go, Rust and Java. Each language's tree-sitter grammar ships a tags query that marks function definitions and call sites; Premise reads those, so the graph gets the same `SymbolVersion` nodes and `RESTS_ON` relationships and no query changes. A function the base branch removed is reported in all five languages. A function whose parameters changed is graded on argument count in TypeScript, Go and Rust.

```bash
PREMISE_LANGS=1 uvx --from git+https://github.com/unshDee/premise premise check --from-git --base main
```

[How names are resolved, what is reported per language, and the checks](https://premise.anshdawda.me/docs#other-languages-experimental). The code is [`premise/langs.py`](premise/langs.py).

## Setup and run

Prerequisites: macOS or Linux, Python 3.12, [`uv`](https://docs.astral.sh/uv/),
git. To query the graph from a shell you also need the `relate` CLI (step 3),
which the `relate-db` Python package does not include.

Premise reads Python with the interpreter it runs under. To check code that uses
Python 3.14 syntax (`except A, B:` without parentheses), install with
`uv sync --python 3.14`; CI runs the checks under 3.12 and 3.14, and the GitHub
Action runs under 3.14.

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

The demo replays hook payloads, not live agents. For another repository, see [Using it on your own repo](https://premise.anshdawda.me/docs#using-it-on-your-own-repo).

To list the pairs of unmerged branches in a git repository that merge without a conflict in either order and leave a call that does not work, run this in that repository, with `--project` pointing at the Premise clone ([details](https://premise.anshdawda.me/docs#pairs-of-unmerged-branches)):

```bash
uv run --project /path/to/premise premise pairs
```

The same for a GitHub repository's open pull requests (needs git 2.38 or newer and the `gh` CLI signed in; it keeps a clone in the system temp directory and writes nothing to GitHub; [method](https://premise.anshdawda.me/docs#pairs-of-open-pull-requests)):

```bash
uv run premise pairs owner/repo
```

## Where to look first

1. [Examples page](https://premise.anshdawda.me/graph): nine examples, drawn step by step, with queries run by Relate in the browser.
2. Example PRs: [#1](https://github.com/unshDee/premise/pull/1) merges cleanly in git but fails the Premise check, naming three broken calls; [#2](https://github.com/unshDee/premise/pull/2) fixes them and passes.
3. [`examples/demo.rl`](examples/demo.rl): inspect the graph with the two queries in [step 4 of Setup and run](#setup-and-run). This needs a clone and the Relate CLI.
4. `uv run premise demo`: after setup steps 1 and 2, replay both merge orders and read each agent's message.
5. Relate details: [path query](https://premise.anshdawda.me/docs#the-check-is-a-path-query), [shared team graph](https://premise.anshdawda.me/docs#one-graph-for-a-team), [readers beside a writer](https://premise.anshdawda.me/docs#storage-mode-a-directory-store), [SQL comparison](https://premise.anshdawda.me/docs#the-same-questions-in-sql).

## Where the data lives

| Path | What it is |
| --- | --- |
| [`examples/demo.rl`](examples/demo.rl) | The demo's graph as a single file, in the repo. No setup needed to inspect it |
| `examples/*.rl` | The examples page's other examples, built by [`examples/build.py`](examples/build.py) |
| `.premise/store` | The live directory store, in the main checkout of a repository you use Premise on. Git-ignored, created on the first hook call. `PREMISE_STORE` overrides the path |

## Documentation

At [premise.anshdawda.me/docs](https://premise.anshdawda.me/docs), also in [`site/docs.md`](site/docs.md).

- [How it works](https://premise.anshdawda.me/docs#how-it-works): record, link, check, grade, follow the chain, tell and track, the other direction
- [Warned before either branch is merged](https://premise.anshdawda.me/docs#warned-before-either-branch-is-merged): right after an edit changes a function, the agent is told which unmerged branches call the old version, and which have changed the same function, with git's merge of the two
- [On pull requests](https://premise.anshdawda.me/docs#on-pull-requests): `premise check --from-git` and a GitHub Action fail a pull request that git would merge without a conflict, and comment on it with the calls that break
- [Pairs of unmerged branches](https://premise.anshdawda.me/docs#pairs-of-unmerged-branches): `premise pairs` lists the pairs of local branches, or of a GitHub repository's open pull requests, that git merges without a conflict and that leave a call that does not work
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

Co-written with Claude Code, directed and reviewed by [me](https://github.com/unshDee). The agent test ([`bench/agents.py`](bench/agents.py)) runs Claude Sonnet; its judge is fixed code, not a model. The pairs of open pull requests were found, read and run (on GitHub runners) by Claude sessions. Premise itself calls no model.

Libraries: [Relate](https://relatedb.ai/) (`relate-db` 1.4.0), [tree-sitter](https://tree-sitter.github.io/) with `tree-sitter-python`, and [Rich](https://rich.readthedocs.io/).

## License

[MIT](LICENSE).
