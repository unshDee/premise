# How Premise finds calls that break after a clean merge

Premise is a command-line tool and GitHub Action for Python repositories. It reads two branches, finds the calls that will no longer fit the function they call once git merges them, and reports those calls before the merge. This post covers how it works, why it uses a graph database, what I measured, and where it is wrong.

## The failure

In vllm, [#65542](https://github.com/vllm-project/vllm/pull/65542) removed the `input_dtype` parameter from `convert_to_wna16_moe_kernel_format`. [#63711](https://github.com/vllm-project/vllm/pull/63711), written against the old signature, added a test that still passed `input_dtype=...`. Each pull request passed its own CI, git merged the second without a conflict, and the type check failed on `main` until [#65810](https://github.com/vllm-project/vllm/pull/65810) fixed the call. Each change was correct on its own.

## Why the usual tools miss it before the merge

- **Each pull request's CI runs alone.** It never sees the other open pull request.
- **Type checkers and tests catch it on `main`, after the second merge**, or on the second pull request if CI runs again on the new base. That is where vllm caught it.
- **Merge queues catch it before `main` breaks**, by testing each pull request with the ones ahead of it. But only once a pull request is queued, and at one CI run per queue entry.

If you use a merge queue, or require branches to be up to date before merging, the break never reaches `main`. It shows up late, as a failed queue entry, and that is often fine.

It is also uncommon in reviewed work. In five busy Python repositories over two weeks (8,146 merged pull requests), 530 added a call to a function the other side had changed, and one of those merged cleanly and broke `main`. A [2026 study](https://arxiv.org/abs/2609.25396) found the same split: such breaks were rare among reviewed and merged Django pull request pairs (1 of 834 runs) but frequent when agents were given constructed tasks that share real helpers (97%), and a message describing the other change recovered 82% of them.

So Premise is a cheap check for an uncommon but costly failure. It helps most where many branches are open at once against code that keeps moving: coding agents in parallel worktrees, or a repository with hundreds of open pull requests.

## The approach

### Record edits and the versions they call

Premise parses Python with tree-sitter. Each version of a function or class becomes a `SymbolVersion` node, keyed by a hash of its text. Each edit becomes a `ToolCall` node, recorded by an agent hook or rebuilt from a branch's git diff. An edit `RESTS_ON` the version of every function its code calls, and code `CALLS` code, version to version. `premise check` snapshots the base at the fork point and now as two `Ref` nodes, and one query ([`premise/stale.cypher`](../premise/stale.cypher)) finds the stale edits:

```cypher
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
```

An edit is stale when the base changed or removed the function since the fork, and the edit was not written against the new version.

### Grade whether the call still binds

Most changes to a function break none of its callers. [`premise/contract.py`](../premise/contract.py) compares the function before and after and grades each call:

- `broken`: the function is gone, or the call no longer fits its parameters (a removed keyword, a new required parameter, a shifted positional argument, a dataclass field the call no longer fits).
- `changed`: the contract changed in a part the caller visibly uses, such as a function that became `async` called without `await`, or a different number of returned values unpacked into fixed names.
- `changed elsewhere` or `touched`: nothing the caller visibly depends on.

Only `broken` fails the check, and each finding is graded again in the tree git's merge produces.

`premise pairs` adds a second check that does not use Premise's grading. It finds the definition the call reaches in the merged tree and binds the arguments with `inspect.Signature.bind`. When the two checks disagree, the pair is reported as "cannot tell".

### Follow the call chain

Code built on a broken call breaks too. A quantified path pattern walks `CALLS` edges back from each flagged edit, up to six steps (`DOWNSTREAM` in [`premise/check.py`](../premise/check.py)):

```cypher
MATCH (e1:ToolCall {branch: $branch})-[:FLAGGED]->(:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (e1)-[:WROTE]->(w0:SymbolVersion)-[:CALLS]->(:SymbolVersion)<-[:HAS_VERSION]-(sym)
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (w0)
MATCH (e:ToolCall {branch: $branch})-[:WROTE]->(w)
```

In the demo, `warm_up()` never calls `convert_weights()`. It calls `log_width()`, which calls the old `convert_weights()`, and the report prints `warm_up() → log_width() → old convert_weights()`.

### Merge without touching the working tree

To check two open pull requests, Premise merges them with `git merge-tree --write-tree` in both orders. That writes git objects only: no checkout, no ref moved, no change to the index or working tree. A pair that merges cleanly both ways is checked in a temporary detached worktree, removed afterwards. The code is parsed, never imported or run.

```bash
uvx --from git+https://github.com/unshDee/premise premise pairs owner/repo
```

## Why a graph database

The graph lives in [Relate](https://relatedb.ai/), an embedded graph database, at `.premise/store`. The reasons are about how the store is used:

- **Hooks are short-lived processes.** Each agent tool call starts a process that records the edit and exits, so the graph has to be on disk. The median hook takes 40.4 ms.
- **One store for every worktree.** A check on branch B has to see what a session on branch A recorded. Readers open the store read-only beside the writer. With four sessions writing flat out, no write was lost.
- **Stores merge.** `relate push` merges one store into another on its uniqueness constraints, so the same function version recorded on two machines becomes one node. That is all of `premise team`, a shared graph for several developers.
- **The same store runs in the browser**, through Relate compiled to WebAssembly, on the [examples page](https://premise.anshdawda.me/graph).

The counterpoint: Premise could be built on SQLite. [`bench/sql_compare.py`](../bench/sql_compare.py) asks three of the same questions in SQL. The rows are the same for all three, and SQLite was faster on this small graph. The difference is length:

| Question | Cypher | SQL |
| --- | --- | --- |
| Which edits rest on a version the base has replaced | 6 lines | 17 lines |
| What reaches a function through up to six calls | 2 lines | 15 lines |
| Which calls no longer bind to the base's version | 18 lines | 36 lines |

Each `MATCH` line is one part of the rule, and new facts were added as new relationship types with no migration. That is a reason to prefer Cypher, not proof that SQL could not work.

## Results

| What was checked | Result |
| --- | --- |
| Twelve merged pull request pairs that merged cleanly and broke `main` | Names the breaking call in 11 of 12 |
| 1,950 merged pull requests where nothing broke | No notice |
| Open pull requests of eight repositories | 20 pairs merge cleanly and break; 16 confirmed with the projects' own tests on GitHub runners |
| Open pull requests of 35 more repositories, not used to write the fixes | 17 pairs flagged: 8 real, 9 false flags (8 of the 9 from one pull request); one real break missed |
| Claude Sonnet on nine real cases, ten runs each | Merged code worked in 0 of 90 runs told nothing, 58 of 90 told to check the merge, 89 of 90 with Premise's message |

The second scan is the fairest estimate on code I had not read: about half of what `premise pairs` flags there is real. The pairs in both scans were found, read and run on GitHub runners by Claude sessions I directed. Every pair is listed with its commits in [`bench/results/heldout.md`](../bench/results/heldout.md) and [`bench/results/pairs-run.md`](../bench/results/pairs-run.md).

What these numbers do not show:

- The agent test's judge decides whether a call fits with the same contract code as the check. A hand-written notice naming the function reached 87 of 90, too close to 89 to tell apart.
- Three contract parts behind the 11 of 12 were written after reading those cases, so that row is not a blind test.
- How often this happens in your repository.

## What went wrong and what I changed

**A class was graded by its `class` line.** A seeded test makes mechanical changes in 13 repositories and asks `inspect.Signature.bind()` which calls break. Its first run found four faults. One graded a class by its `class` line, not its `__init__`, and caused all 109 wrong reports. The same fault made one wrong report in a run of parallel agents on vllm. After the fixes, a second seed gave 2,519 of 2,519 breaks found and 0 of 1,986 others reported.

**Findings that the merge itself fixes.** The replay of real cases reported five calls as broken that fit in the merged code, and the false-alarm run raised one notice on [pydantic-ai #14700](https://github.com/pydantic/pydantic-ai/pull/14700), where the merged code passes the new argument. Grading each finding again in the tree from `git merge-tree --write-tree` removed all six.

**Four pairs missed on the first scan.** `premise check` reported 16 of the first 20 pairs. It missed a recursive call, a removed class used as a value, and two methods called on a variable annotated `Final`. I fixed each, and it now reports 20 of 20, which proves little since the fixes came after reading those pairs. With the other pull request merged first it reports 12. One fix, reporting a name the merged file no longer defines or imports, then found a break in a repository I had not read: in prefect [#24160](https://github.com/PrefectHQ/prefect/pull/24160), `main` removed `import orjson` and the pull request adds tests that call `orjson.dumps`. Merged on a runner, 2 tests fail with `NameError`.

**Renamed test classes.** Eight of the nine false flags in the second scan come from diffusers #15228, which renames scheduler test classes and keeps a method of the same name on the new ones. Premise graded the other pull request's `self.get_scheduler_config()` against the old class. In five of those pairs the merged code does fail, but at lines Premise did not report.

## Limits and what is next

Python is checked in full; Go, TypeScript, Rust, JavaScript and Java are experimental. Dynamic dispatch, star imports and values returned from calls are not followed, which is why the second scan missed the lerobot pair. A renamed or moved function counts as a different function. A change in behaviour with every call still fitting is found only with `--tests`.

Next:

- **The open pull request check in the Action.** On each push, the Action now also checks the pull request against every other open pull request and comments with the pair, the function and the line. What each open pull request changes and calls is kept in a Relate file between runs, so a run reads only the pull requests whose head moved: on huggingface/lerobot, with 328 open pull requests, 278 seconds without it and 41 seconds with it. The same file can be queried with `relate` and served to an agent over MCP.
- **Open pull requests in what agents are told.** The hooks tell an agent about the base and other branches in the same clone or team graph, not yet about an open pull request that changes a function it calls.

To try it on the branch you are on:

```bash
uvx --from git+https://github.com/unshDee/premise premise check --from-git --base main
```

Code: [github.com/unshDee/premise](https://github.com/unshDee/premise). Docs, with every measurement and its limits: [premise.anshdawda.me/docs](https://premise.anshdawda.me/docs). The graph and its queries in the browser: [premise.anshdawda.me/graph](https://premise.anshdawda.me/graph).
