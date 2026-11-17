<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/premise-mark-dark.svg">
    <img src="docs/premise-mark-light.svg" width="64" height="64" alt="">
  </picture>
</p>

<h1 align="center">Premise</h1>

<p align="center">
  Tells a coding agent when code its edits rely on has changed.<br>
  <a href="https://premise.anshdawda.me">Website</a> · <a href="https://youtu.be/ViRytzQ2sSs">64-second video</a> · built for the <a href="https://relate.devpost.com/">Relate by Neo4j Hackathon</a>
</p>

## Use case

Agent A changes a function. Agent B, on another branch, writes calls to the old
version in different files. Git merges both without a conflict, in either
order, and the code is broken. Premise records what each agent reads and edits
in a [Relate](https://relatedb.ai/) graph, and tells whichever agent has not
merged yet, at the end of its turn:

- If A's change lands first, B is told what changed and which of its files
  still call the old version.
- If B's callers land first, A is told which callers on the base its change
  breaks.

The relationships that matter:

- An edit `RESTS_ON` the version of each function it calls, when it is made.
- Versions replace each other: an edit `REPLACED` one version and `WROTE` the next.
- Code `CALLS` code, version to version.
- The base branch `HAS` a version of each function at the fork point and now.

"Which of my edits rest on a version the base has since replaced, and what is
built on them, through any number of calls" is a path query, not a join over
tables. The check answers it with two Cypher traversals, shown below.

![Three edits on branch b use a function whose signature changed on main](docs/report-stale.svg)

After the agent is told and updates its callers:

![The same branch after the agent fixed its three edits](docs/report-fixed.svg)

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
```

The check is graph traversal. This is the core of
[`premise/stale.cypher`](premise/stale.cypher): every edit on a branch that
rests on a version the base has changed since the fork.

```cypher
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
```

A quantified path pattern then finds code on the branch built on a flagged
edit, up to six calls away (`DOWNSTREAM` in
[`premise/check.py`](premise/check.py)):

```cypher
MATCH (e1:ToolCall {branch: $branch})-[:FLAGGED]->(:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (e1)-[:WROTE]->(w0:SymbolVersion)-[:CALLS]->(:SymbolVersion)<-[:HAS_VERSION]-(sym)
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (w0)
MATCH (e:ToolCall {branch: $branch})-[:WROTE]->(w)
```

The other direction (`BREAKS` in the same file) matches a caller the base
gained since the fork that `CALLS` a version this branch `REPLACED`.

Relate features it relies on: Cypher `MERGE` and `UNWIND` with parameters and
uniqueness constraints on every key, for idempotent writes; the write-ahead log
(the recorder commits and exits without a checkpoint, which halves hook
latency); the single-writer lock, with retries; read-only opens beside a
writer; Cypher 25 quantified path patterns.

With stock Relate 1.0.1 and no code from this repo, any store can be served
read-only on loopback to an MCP client, over HTTP, or over Bolt:

```bash
relate serve -d examples/demo.rl --read-only --http 7474 --bolt 7687 --mcp 7688 --auth none
```

The MCP surface offers `read_cypher` and `get_schema`. Neo4j Browser should
connect to `bolt://127.0.0.1:7687`. For a live store that a recorder is
writing, `--read-only=live` follows it.

## Setup and run

Prerequisites: macOS or Linux, Python 3.12, [`uv`](https://docs.astral.sh/uv/),
git. To query the graph from a shell you also need the `relate` CLI, which the
`relate-db` Python package does not include.

1. Clone and install:

   ```bash
   git clone https://github.com/unshDee/premise && cd premise
   uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .
   ```

2. Run the demo. It builds a throwaway repository, replays one race in both
   orders through the real recorder and prints the story. `--watch` adds a
   local page that replays it.

   ```bash
   .venv/bin/premise demo
   ```

3. Install the Relate CLI to `~/.local/bin` ([docs](https://relatedb.ai/docs/get-started/install/)):

   ```bash
   curl -sSfL https://relatedb.ai/install.sh | bash
   ```

4. See the graph. [`examples/demo.rl`](examples/demo.rl) is the graph the demo
   records, saved as one file. Which edits on branch `b` rest on
   `convert_weights`:

   ```bash
   relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.id, e.path, d.via, d.callers"
   ```

   Without the CLI, the Python package installed in step 1 runs the same query:

   ```bash
   .venv/bin/python -c "import relate; c = relate.connect('examples/demo.rl', read_only=True); print([dict(r) for r in c.execute(\"MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.path, d.callers\")])"
   ```

![The watch page: branch b's edits with three marked stale, the diff with the stale call marked, and Premise's report](docs/watch-stale.png)

The race is modelled on vllm [#65542](https://github.com/vllm-project/vllm/pull/65542)
and [#63711](https://github.com/vllm-project/vllm/pull/63711). The sessions are
replayed hook payloads, not live agents.

## Where the data lives

| Path | What it is |
| --- | --- |
| [`examples/demo.rl`](examples/demo.rl) | The demo race's graph as a single file, in the repo. No setup needed to inspect it |
| `.premise/store` | The live directory store, in the main checkout of a repository you use Premise on. Git-ignored, created on the first hook call. `PREMISE_STORE` overrides the path |

Queries to paste, from the repository root. What the graph holds:

```bash
relate --read-only -d examples/demo.rl "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY n DESC"
```

Everything that reaches `convert_weights` through a chain of calls:

```bash
relate --read-only -d examples/demo.rl "MATCH (w:SymbolVersion) (()-[:CALLS]->(m)){1,6} (:SymbolVersion {name: 'convert_weights'}) RETURN w.path, w.name, [x IN m | x.name] AS through"
```

The staleness query itself:

```bash
relate --read-only -d examples/demo.rl --param 'branch="b"' --param 'now="now:main:b"' --param 'fork="fork:main:b"' "$(grep -v '^//' premise/stale.cypher)"
```

More queries, and three Relate 1.0.1 issues found and worked around:
[docs/DETAILS.md](docs/DETAILS.md#how-relate-is-used).

## Does it help?

Two measurements on real code.

**Real agents.** Seven real collisions from public repositories, three runs
each (Claude Sonnet). After the merge, did the code work?

| What the agent is told | Works | Merge conflict | Merges cleanly, broken | Cost per run |
| --- | --- | --- | --- | --- |
| Nothing | 0 of 21 | 0 | 21 | $0.02 |
| Only which name changed | 14 of 21 | 4 | 3 | $0.23 |
| Premise's briefing | 16 of 21 | 5 | 0 | $0.12 |

Any notice beats none. With the briefing no run left the code silently broken,
and agents took half the turns and half the cost of a plain notice. Every
briefed failure was a merge conflict, which git reports.

**Real collisions.** Twelve merged pull-request pairs where both passed their
checks, git merged them cleanly, and main broke
([`bench/cases.txt`](bench/cases.txt)). Premise's check flagged the call that
broke in 7 of 12. The five it missed are changes in what a function returns or
does, which the check does not read yet.

Limits of these numbers: the judge checks that calls fit and removed names are
gone, and does not run tests. One model, seven cases and three runs per cell are
too few to rank the briefing against a plain notice (16 against 14). They show
the problem happens and that telling the agent fixes most of it, not how often
it happens. Each case, the method and how to reproduce:
[docs/DETAILS.md](docs/DETAILS.md#does-it-help).

## How it works

1. **Record.** A hook runs after every Read, Edit, Write and Bash call. It
   parses the file with tree-sitter and stores each function or class with a
   content hash and a signature hash.
2. **Link.** For each function an edit wrote, the recorder resolves what it
   calls and links the edit to the current version of each callee with
   `RESTS_ON`, and the versions with `CALLS`.
3. **Check.** `premise check` snapshots the base branch now and at the fork
   point, then runs the traversals above.
4. **Grade.** [`premise/contract.py`](premise/contract.py) compares parameters,
   returned literals, raised errors and defaults before and after. `broken`
   means the function is gone or a recorded call no longer fits. `changed`
   means a part the caller uses changed.
5. **Tell and track.** The agent is told once, at the end of its turn. A
   finding closes when a later edit rewrites the call, or, in the other
   direction, when the branch has merged `main` and updated those callers.

Only deterministic code writes to the graph. Premise calls no model.

## Using it on your own repo

1. Install as above, in the repository's main checkout.
2. Copy [`hooks/settings.example.json`](hooks/settings.example.json) to
   `.claude/settings.json`. For other agents see [Which agents](#which-agents).
3. Work as usual, in as many worktrees and sessions as you like. When a turn
   ends and the branch has edits that rest on code `main` has since changed,
   the agent is told once, with the old and new signature and the files to
   update.
4. Run `premise` in a worktree to see the report yourself.

| Command | What it does |
| --- | --- |
| `premise` | Report for this branch against `main`. Exits 1 if a breaking finding is open, in either direction |
| `premise --base develop --branch feature-x` | The same for another base or branch |
| `premise check --json` | The same result for scripts and CI. `--strict` fails on any open finding |
| `premise watch` | The live page for this repository |
| `premise demo` | The demo race. `--watch` replays it on the page |

Set `PREMISE_BASE` if your base is not `main`, or `PREMISE_TELL=0` to record
without telling the agent.

## Which agents

| Agent | Hook configuration | Checked live on |
| --- | --- | --- |
| Claude Code | [`hooks/settings.example.json`](hooks/settings.example.json) to `.claude/settings.json` | 2.1.322 |
| agy (Antigravity CLI) | [`hooks/agy-hooks.example.json`](hooks/agy-hooks.example.json) to `.agents/hooks.json` | 1.4.12 |
| Codex CLI | [`hooks/codex-hooks.example.json`](hooks/codex-hooks.example.json) to `.codex/hooks.json`. Its file reads are shell commands and are not recorded | 0.169 |

The warning goes to whichever agent next ends a turn in that worktree.

## Measurements

macOS arm64, Python 3.12, Relate 1.0.1. Raw output is in
[`bench/results/`](bench/results).

| Measure | Value |
| --- | --- |
| Hook latency per tool call | 40.4 ms median, 42.6 ms p95 (a bare Python process is 17.1 ms) |
| Stop hook at the end of a turn (runs the check) | 0.2 s on the demo repo, 0.4 to 0.8 s on five real PRs, 7 to 8 s on two large vllm PRs |
| Two sessions writing flat out, 360 calls | 13 lock conflicts, all retried, 0 writes lost |
| Four sessions writing flat out, 720 calls | 315 lock conflicts, all retried, 0 writes lost |
| Scripted race | 3 of 3 stale callers flagged, 0 false positives |

CI runs [`bench/checks.py`](bench/checks.py) and
[`bench/race.py`](bench/race.py) on every push.

## Known limits

- Python only at function level. Other files are tracked as one whole-file hash.
- Calls are followed through imports, same-file names, and methods on objects
  the code ties to a class by name. Not through inherited methods, dynamic
  dispatch or star imports.
- A change in what a function computes or returns is not named.
- The other direction works only while `main` still holds the function as it
  was at the fork; if both sides changed it, Premise leaves it to git.
- Edits made through Bash are recorded in Claude Code only; reads through Bash
  are not.

The full list: [docs/DETAILS.md](docs/DETAILS.md#known-limits).

## Related work

- [STORM: Multi-agent Collaboration with State Management](https://www.alphaxiv.org/abs/2605.20563)
- [Claim Plane: Enforceable Change Intents and Dynamic Scope for Parallel Coding Agents](https://arxiv.org/pdf/2607.21909)
- [EA-Graph: Artifact-Anchored Verification Memory for Coding Agents](https://arxiv.org/html/2608.04278)

## AI use and third-party software

The code, benchmarks and documentation were written with Claude Code
(Anthropic), directed and reviewed by me.

Libraries: [Relate](https://relatedb.ai/) (`relate-db` 1.0.1),
[tree-sitter](https://tree-sitter.github.io/) with `tree-sitter-python`, and
[Rich](https://rich.readthedocs.io/).

## License

[MIT](LICENSE).
