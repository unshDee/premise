# Premise

Git catches textual conflicts. Premise catches premise conflicts.

When one coding agent changes a function and another writes callers of the old
version in different files, git merges cleanly and the code is broken. Premise
records what each agent's edits rest on, in a [Relate](https://relatedb.ai/)
graph, and flags the edits whose premise has changed on the branch they are
about to merge into.

![Premise TUI: three edits on branch b rest on a function whose signature changed on main](docs/tui-check.svg)

> Built for the [Relate by Neo4j Hackathon](https://relate.devpost.com/). The
> two-day feasibility spike and its measurements are in
> [`docs/SPIKE.md`](docs/SPIKE.md).

## Try it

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
worktrees and opens the TUI on it:

- **A** changes `total(items, tax_rate)` to `total(items, *, tax_rate, discount=0.0)`
  and lands on `main`.
- **B**, forked from the same base, adds three callers of the old signature in
  files A never touched. Git merges B without a conflict; the merged code
  raises `TypeError`.
- **C** (control) edits a different function in the same file as `total`.

Premise flags B's three edits, shows the signature diff and the prompt that
caused the change, and leaves C alone. The sessions in the demo are synthesized
hook payloads replayed through the real recorder, not live agents.

## Using it on your own repo

1. Install as above, in the repo's main checkout.
2. Copy [`hooks/settings.example.json`](hooks/settings.example.json) to
   `.claude/settings.json`. It registers one command for `PostToolUse`
   (Read, Edit, Write), `UserPromptSubmit` and `Stop`. The command finds the
   main checkout through git, so it also works from linked worktrees.
3. Work as usual, in as many worktrees and sessions as you like.
4. Before merging a branch, run `premise` in its worktree.

| Command | What it does |
| --- | --- |
| `premise` | Opens the TUI for the branch checked out here, against `main` |
| `premise --base develop --branch feature-x` | Same, for another base or branch |
| `premise check` | Non-interactive check for CI. Exit 1 if a breaking stale edit exists, 2 if the branches cannot be compared. `--json` for machine output, `--strict` to fail on body-only changes too |
| `premise demo` | The seeded race described above |

The TUI is one transcript and one prompt. It runs the check when it opens;
after that, type a command or a Cypher query (`↑` recalls, `ctrl+c` quits):

- `/check [branch] [base]`: stale edits grouped by the symbol that changed, with
  the diff between what the edits rested on and what the base holds now, and
  who changed it with which prompt.
- `/timeline [n]`: recorded tool calls with the symbols each read, wrote,
  replaced and rested on.
- `/impact <symbol>`: every edit downstream of a symbol, up to four hops. This
  answers "this source was wrong, what was built on it?"
- Anything else is run as a read-only Cypher query against the graph.
- `/help` lists the rest.

## How it works

1. **Record.** A Claude Code hook runs `python -m premise.recorder` after every
   Read, Edit and Write. It parses the file with tree-sitter and records, per
   function or class: its span, a content hash and a separate signature hash.
   For an edit it compares the file before (`tool_response.originalFile`) and
   after, so it knows exactly which symbols the edit wrote and replaced.
2. **Link.** For each symbol an edit wrote, the recorder resolves what that code
   calls, through same-file names and `import` statements, and links the edit to
   the current version of each callee with a `RESTS_ON` edge. Reading the
   definition is not required.
3. **Check.** `premise check` snapshots the same symbols at two commits: the
   base ref now, and the fork point (`git merge-base`). One Cypher traversal
   ([`premise/stale.cypher`](premise/stale.cypher)) returns every edit that
   rests on a version the base has changed since the fork.
4. **Rank.** A changed signature, a removed symbol or a changed non-Python file
   is breaking. A change to the body only is reported as a warning.

Only deterministic code writes to the graph. No model output is stored as fact;
prompts are stored as the text the user typed.

## How Relate is used

**Storage mode: a directory store**, at `.premise/store` in the repository's
main checkout (git-ignored). The reasons:

- Each hook call is a separate short-lived process, so the graph has to be
  durable on disk; `:memory:` cannot work.
- A directory store can be opened read-only beside its writer. The TUI and the
  browse queries do that, so they never block a recording hook.
- All worktrees of a repository share the one store, which is what lets a check
  on branch B see what a session on branch A did.

**What the graph models:**

```
(:Session)-[:ASKED]->(:Prompt)
(:Session)-[:MADE]->(:ToolCall {tool, path, branch, ts, prompt})
(:Symbol {key: "path#qualname"})-[:HAS_VERSION]->(:SymbolVersion {hash, sig, text, calls, kind})
(:ToolCall)-[:READ | :WROTE | :REPLACED]->(:SymbolVersion)
(:ToolCall)-[:RESTS_ON {via, callers}]->(:SymbolVersion)
(:Ref {name, commit})-[:HAS]->(:SymbolVersion)        snapshots written by `premise check`
```

**Relate features relied on:**

- Cypher `MERGE` / `UNWIND` with parameters for idempotent writes, and
  uniqueness constraints on every key.
- The fsync'd write-ahead log: the recorder commits and exits without closing,
  which skips the checkpoint and halves hook latency. The `Stop` hook and
  `premise check` checkpoint instead.
- The single-writer lock, handled with jittered retry.
- Read-only opens beside a writer.
- A Cypher 25 quantified path pattern for the Impact traversal.

**Setup and run:** `pip install relate-db` is pulled in by the package; no
server, no configuration. Inspect the store directly with the Relate CLI:

```bash
relate --read-only -d .premise/store "MATCH (t:ToolCall)-[:RESTS_ON]->(v) RETURN t.path, v.name LIMIT 10"
```

**A store you can inspect without running anything:**
[`examples/demo.rl`](examples/demo.rl) is the graph recorded by the demo race,
exported to a single file with `relate clone`. Which edits on branch `b` rest
on `total`, and through what:

```bash
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'total'}) RETURN e.id, e.path, d.via, d.callers"
```

The staleness query itself, against the same file:

```bash
relate --read-only -d examples/demo.rl --param 'branch="b"' --param 'now="now:main:b"' --param 'fork="fork:main:b"' "$(grep -v '^//' premise/stale.cypher)"
```

Things found in Relate 1.0.1 along the way, all worked around in code and
marked there:

- Two processes creating the same directory store at once: the loser fails with
  `ambiguous legacy storage role`. Store creation is serialized with a file lock.
- The Python package reports a locked store as `OperationalError` with
  `retryable = False`; the recorder matches on the message.
- Grouping by a node taken from a quantified-path group loses its properties.

## Measurements

From `bench/`, on macOS arm64, Python 3.12, Relate 1.0.1. Raw output is in
[`bench/results/`](bench/results).

| Measure | Value |
| --- | --- |
| Hook latency per tool call | 40.4 ms median, 42.6 ms p95 (n=360); a bare Python process is 17.1 ms |
| Stop hook (checkpoint) | 85.7 ms median |
| Two sessions writing flat out, 360 calls | 13 lock conflicts, all retried, 0 writes lost |
| Four sessions writing flat out, 720 calls | 315 lock conflicts, all retried, 0 writes lost, worst call 3.8 s |
| Scripted race (`bench/race.py`) | 3 of 3 stale callers flagged, 0 false positives, control clean |

CI runs `bench/checks.py` and `bench/race.py` on every push
([workflow](.github/workflows/ci.yml)). `bench/checks.py` covers the edge cases: a caller written without reading the
definition, docstring-only changes, reverted changes, a syntax error mid-edit,
same-named functions in different modules, removed symbols, class constructors,
CRLF files, branch switches mid-session and linked worktrees.

## Known limits

- Reads and edits made through Bash (`sed`, scripts, `cat`) are not recorded.
- Python only at symbol level. Other files are tracked as one whole-file hash,
  labelled `file` in the results.
- Calls are resolved through imports and same-file names. Method calls on
  objects of unknown type fall back to a name match against methods the session
  read; dynamic dispatch, re-exports and star imports are not followed.
- Modules are looked up beside the importing file, at the repository root and in
  `src/`. Installed packages are ignored.
- Impact over-approximates beyond the first hop.
- Web fetches are not recorded.

## Layout

```
premise/        recorder (hook), check and queries, TUI, demo builder and its fixture repo
hooks/          Claude Code hook configuration
bench/          race, latency, concurrency and regression checks
examples/       a recorded store to inspect without running anything
docs/           spike notes and measurements
```

## Prior art

Premise is a practical implementation of an established idea, not a new one.

- [STORM: Multi-agent Collaboration with State Management](https://www.alphaxiv.org/abs/2605.20563)
- [Claim Plane: Enforceable Change Intents and Dynamic Scope for Parallel Coding Agents](https://arxiv.org/pdf/2607.21909)
- [EA-Graph: Artifact-Anchored Verification Memory for Coding Agents](https://arxiv.org/html/2608.04278)

## AI use and third-party software

The code, benchmarks and documentation in this repository were written with
Claude Code (Anthropic), directed and reviewed by the author. Premise itself
calls no model: the recorder and the check are deterministic.

Third-party libraries: [Relate](https://relatedb.ai/) (`relate-db` 1.0.1),
[tree-sitter](https://tree-sitter.github.io/) with `tree-sitter-python`, and
[Textual](https://textual.textualize.io/) for the TUI.

## License

[MIT](LICENSE).
