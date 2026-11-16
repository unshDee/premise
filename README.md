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

## The problem

Agent A changes a function. Agent B, on another branch, writes calls to the old
version in different files. Git merges both without a conflict, in either
order, and the code is broken.

Premise records what each agent's edits rest on, in a
[Relate](https://relatedb.ai/) graph, and tells whichever agent has not merged
yet, at the end of its turn:

- If A's change lands first, B is told what changed and which of its files
  still call the old version.
- If B's callers land first, A is told which callers on the base its change
  breaks.

![Three edits on branch b use a function whose signature changed on main](docs/report-stale.svg)

After the agent is told and updates its callers:

![The same branch after the agent fixed its three edits](docs/report-fixed.svg)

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
briefed failure was a merge conflict, which git reports; three of the five are
one case (SkyRL), where the fix meant editing a test that exists only on main
and the agents, which have no git, copied it over instead of merging.

**Real collisions.** Twelve merged pull-request pairs where both passed their
checks, git merged them cleanly, and main broke
([`bench/cases.txt`](bench/cases.txt)). Replayed against Premise's check:

| Outcome | Cases |
| --- | --- |
| Flagged the call that broke | 7 of 12 |
| Missed | 5 of 12 |

The seven are changes to how a function is called or whether it exists. The
five are changes in what a function returns or does, which the check does not
read yet.

Limits of these numbers:

- The judge checks that calls fit and removed names are gone. It does not run
  tests.
- One model, seven cases, three runs per cell: too few to rank the briefing
  against a plain notice by how often the code works (16 against 14).
- The agents have file tools only, no shell or git, so they cannot merge main
  before fixing.
- They show the problem happens and that telling the agent fixes most of it.
  They do not show how often it happens.

Each case, the method, the caveats in full and how to reproduce:
[docs/DETAILS.md](docs/DETAILS.md#does-it-help).

## Try it

```bash
git clone https://github.com/unshDee/premise && cd premise
```

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .
```

```bash
.venv/bin/premise demo --watch
```

The demo builds a throwaway repository and replays one race on a local page.
Agent A removes a parameter from `convert_weights()`. Agent B has added three
callers that still pass it. Git merges both, the code raises `TypeError`,
Premise tells B, and B fixes its callers. Drop `--watch` to print the same
story in the terminal, followed by the other order: B's callers land first and
Premise tells A.

![The watch page: branch b's edits with three marked stale, the diff with the stale call marked, and Premise's report](docs/watch-stale.png)

The race is modelled on a real one in vllm
([#65542](https://github.com/vllm-project/vllm/pull/65542) and
[#63711](https://github.com/vllm-project/vllm/pull/63711)). The demo's sessions
are replayed hook payloads, not live agents.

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

## How it works

1. **Record.** A hook runs after every Read, Edit, Write and Bash call. It
   parses the file with tree-sitter and stores each function or class with a
   content hash and a signature hash.
2. **Link.** For each function an edit wrote, the recorder resolves what it
   calls and links the edit to the current version of each callee with a
   `RESTS_ON` edge.
3. **Check.** `premise check` snapshots the base branch now and at the fork
   point. One Cypher traversal ([`premise/stale.cypher`](premise/stale.cypher))
   returns every edit that rests on a version the base has changed.
4. **Grade.** [`premise/contract.py`](premise/contract.py) compares the
   function's parameters, returned literals, raised errors and defaults before
   and after. `broken` means the function is gone or a recorded call no longer
   fits. `changed` means a part the caller uses changed.
5. **Follow the chain.** Calls are also stored as `CALLS` edges. A second
   traversal finds code on the branch that is built on a stale edit, up to six
   calls away.
6. **Tell and track.** The agent is told once, at the end of its turn. A
   finding closes when a later edit rewrites the call.
7. **The other direction.** The check also takes the functions this branch
   changed, resolves the calls in code `main` gained since the fork, and
   reports the callers that still call the old version. The function's author
   is told once, and the finding closes when the branch has merged `main` and
   updated those callers, or the function takes the old calls again.

Only deterministic code writes to the graph. Premise calls no model.

## How Relate is used

The graph is a directory store at `.premise/store` in the repository's main
checkout. Every hook call is a short-lived process, so the graph must be on
disk; all worktrees share the one store, which is how a check on branch B sees
what a session on branch A did.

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

Relate features it relies on:

- Cypher `MERGE` and `UNWIND` with parameters, and uniqueness constraints on
  every key, for idempotent writes.
- The write-ahead log: the recorder commits and exits without a checkpoint,
  which halves hook latency.
- The single-writer lock, with retries, and read-only opens beside a writer.
- Cypher 25 quantified path patterns, to find code built on a stale edit
  through any number of calls.

[`examples/demo.rl`](examples/demo.rl) is the demo's graph in one file. Which
edits on branch `b` rest on `convert_weights`:

```bash
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.id, e.path, d.via, d.callers"
```

More queries, and three Relate 1.0.1 issues found and worked around:
[docs/DETAILS.md](docs/DETAILS.md#how-relate-is-used).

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

## Which agents

- **Claude Code**: checked live on 2.1.322.
- **agy (Antigravity CLI)**: copy
  [`hooks/agy-hooks.example.json`](hooks/agy-hooks.example.json) to
  `.agents/hooks.json`. Checked live on 1.4.12.
- **Codex CLI**: copy
  [`hooks/codex-hooks.example.json`](hooks/codex-hooks.example.json) to
  `.codex/hooks.json`. Checked live on 0.169. Its file reads are shell commands
  and are not recorded.

The warning goes to whichever agent next ends a turn in that worktree.

## Known limits

- Python only at function level. Other files are tracked as one whole-file
  hash.
- Calls are followed through imports, same-file names, and methods on objects
  the code ties to a class by name. Inherited methods, dynamic dispatch and
  star imports are not.
- The check reads how a function is called and the literals and errors in its
  own body. A change in what it computes or returns is not named.
- Both sides of a race are told: the agent whose calls went stale, and the
  agent that changed a function `main` has since gained callers of. The second
  works only while `main` still holds the function as it was at the fork; if
  both sides changed it, Premise says nothing and leaves it to git's conflict.
- Edits made through Bash are recorded in Claude Code only, and reads through
  Bash are not.

The full list: [docs/DETAILS.md](docs/DETAILS.md#known-limits).

## Related work

Related research on coordinating parallel coding agents:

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
