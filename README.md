<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/premise-mark-dark.svg">
    <img src="docs/premise-mark-light.svg" width="64" height="64" alt="">
  </picture>
</p>

<h1 align="center">Premise</h1>

<p align="center">
  Tells a coding agent when code its edits rely on has changed.<br>
  <a href="https://premise.anshdawda.me">Website</a> · <a href="https://premise.anshdawda.me/docs">Docs</a> · <a href="https://youtu.be/ViRytzQ2sSs">Video</a> · built for the <a href="https://relate.devpost.com/">Relate by Neo4j Hackathon</a>
</p>

## Use case

Agent A changes a function. Agent B, on another branch, writes calls to the old
version in different files. Git merges both without a conflict, in either
order, and the code is broken. Premise records what each agent reads and edits
in a [Relate](https://relatedb.ai/) graph, and tells whichever agent has not
merged yet, at the end of its turn:

- If A's branch is merged first, B is told what changed and which of its files
  still call the old version.
- If B's branch is merged first, A is told which callers on the base its change
  breaks.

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

A second traversal, a Cypher 25 quantified path pattern, finds code built on a
flagged edit, up to six calls away. Premise also relies on `MERGE` and `UNWIND`
with uniqueness constraints, the write-ahead log, the single-writer lock and
read-only opens beside a writer. Stock Relate 1.0.1 serves any store read-only:

```bash
relate serve -d examples/demo.rl --read-only --http 7474 --bolt 7687 --mcp 7688 --auth none
```

Stores also merge: `premise team` pushes each machine's store into one shared
graph with `relate push`, keyed on those constraints, so an agent is told about
edits made on another machine.

Both traversals, every query, the same questions in SQL and three Relate issues found:
[How Relate is used](https://premise.anshdawda.me/docs#how-relate-is-used).

## Setup and run

Prerequisites: macOS or Linux, Python 3.12, [`uv`](https://docs.astral.sh/uv/),
git. To query the graph from a shell you also need the `relate` CLI (step 3),
which the `relate-db` Python package does not include.

1. Clone and install:
   ```bash
   git clone https://github.com/unshDee/premise && cd premise
   uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .
   ```

2. Run the demo. It replays one example in both merge orders through the real recorder
   and prints what happened. `--watch` adds a local page that replays it.
   ```bash
   .venv/bin/premise demo
   ```

3. Install the Relate CLI to `~/.local/bin` ([docs](https://relatedb.ai/docs/get-started/install/)):
   ```bash
   curl -sSfL https://relatedb.ai/install.sh | bash
   ```

4. See the graph. Which edits on branch `b` of the demo rest on `convert_weights`:
   ```bash
   relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.id, e.path, d.via, d.callers"
   ```

The demo's sessions are replayed hook payloads, not live agents. For your own
repository, see [Using it on your own repo](https://premise.anshdawda.me/docs#using-it-on-your-own-repo).

## Where the data lives

| Path | What it is |
| --- | --- |
| [`examples/demo.rl`](examples/demo.rl) | The demo's graph as a single file, in the repo. No setup needed to inspect it |
| `examples/*.rl` | The graph page's other examples, built by [`examples/build.py`](examples/build.py) |
| `.premise/store` | The live directory store, in the main checkout of a repository you use Premise on. Git-ignored, created on the first hook call. `PREMISE_STORE` overrides the path |

Everything that reaches `convert_weights` through a chain of calls:

```bash
relate --read-only -d examples/demo.rl "MATCH (w:SymbolVersion) (()-[:CALLS]->(m)){1,6} (:SymbolVersion {name: 'convert_weights'}) RETURN w.path, w.name, [x IN m | x.name] AS through"
```

## Does it help?

Seven real cases of this from public repositories, three runs each (Claude
Sonnet). After the merge, did the code work?

| What the agent is told | Works | Merge conflict | Merges cleanly, broken | Cost per run |
| --- | --- | --- | --- | --- |
| Nothing | 0 of 21 | 0 | 21 | $0.02 |
| Only which name changed | 14 of 21 | 4 | 3 | $0.23 |
| Premise's briefing | 16 of 21 | 5 | 0 | $0.12 |

With the briefing no run left the code silently broken. Replaying twelve real
cases, the check flagged the call that broke in 7 of 12. These numbers are
too few to rank the briefing against a plain notice, and say nothing about how
often this happens: [method and limits](https://premise.anshdawda.me/docs#does-it-help).

## Documentation

At [premise.anshdawda.me/docs](https://premise.anshdawda.me/docs), and as [`site/docs.md`](site/docs.md) here.

- [How it works](https://premise.anshdawda.me/docs#how-it-works): record, link, check, grade, follow the chain, tell and track, the other direction
- [Using it on your own repo](https://premise.anshdawda.me/docs#using-it-on-your-own-repo): hooks, commands, settings
- [Warned before either branch is merged](https://premise.anshdawda.me/docs#warned-before-either-branch-is-merged): right after an edit changes a function, the agent is told which unmerged branches call the old version
- [Blame for agents](https://premise.anshdawda.me/docs#blame-for-agents): `premise blame path:line` shows the edit that wrote a line, the prompt behind it and what it rested on
- [One graph for a team](https://premise.anshdawda.me/docs#one-graph-for-a-team): `premise team <url>` merges each machine's store into a shared Relate graph with `relate push`, and tells a branch about edits made on other machines
- [Graph queries for agents](https://premise.anshdawda.me/docs#graph-queries-for-agents): `premise mcp` serves the graph to an agent over MCP, with six saved questions
- [Explore the graph](https://premise.anshdawda.me/graph): six examples, from one function and one caller to the demo's three agents, and the first again with the two agents on different machines sharing one graph, each drawn and walked through step by step with the Cypher behind each step, run by Relate in your browser (WebAssembly), nothing to install
- [Which agents](https://premise.anshdawda.me/docs#which-agents): Claude Code, agy, Codex CLI
- [Measurements](https://premise.anshdawda.me/docs#measurements): hook latency, lock conflicts, the scripted example
- [Known limits](https://premise.anshdawda.me/docs#known-limits)
- [Related work](https://premise.anshdawda.me/docs#related-work)

## AI use

Co-written with Claude Code, directed and reviewed by [me](https://github.com/unshDee).
The agent test ([`bench/agents.py`](bench/agents.py)) runs Claude Sonnet as the
agent under test; its judge is fixed code, not a model. Premise itself calls no
model.

Libraries: [Relate](https://relatedb.ai/) (`relate-db` 1.0.1),
[tree-sitter](https://tree-sitter.github.io/) with `tree-sitter-python`, and
[Rich](https://rich.readthedocs.io/).

## License

[MIT](LICENSE).
