# Premise

Git catches textual conflicts. Premise catches premise conflicts.

When one coding agent changes a function and another writes callers of the old
version in different files, git merges cleanly and the code is broken. Premise
records what each agent's edits rest on, in a [Relate](https://relatedb.ai/)
graph. When the code an edit depends on changes on the branch it will merge
into, Premise tells the agent that made the edit, and the agent fixes it.

![Three edits on branch b use a function whose signature changed on main](docs/report-stale.svg)

After the agent on `b` is told at the end of its turn, merges `main` and updates
its callers:

![The same branch after the agent fixed its three edits](docs/report-fixed.svg)

> Built for the [Relate by Neo4j Hackathon](https://relate.devpost.com/). The
> two-day feasibility spike and its measurements are in
> [`docs/SPIKE.md`](docs/SPIKE.md).

## Watch it happen

```bash
.venv/bin/premise demo --watch
```

![premise watch: three edits on branch b will break when merged](docs/watch-stale.png)

opens a local page and replays the race: each branch is a line, each edit a
node. When agent A's change lands on `main`, red arcs run from that change to
every edit it just broke, and an orange one to the code built on those. When
agent B is told and fixes its callers, they turn green.

`premise watch` is the same page on your own repository, live: it reads the
store every second and a half, so nodes appear as your agents edit. Click a
node for the edit behind it. **Replay** plays how the current state came about,
with a one-sentence caption for each step, pausing longer on the landing and
the warning. Step with **Back** and **Forward** (or the arrow keys), drag the
slider, press space to pause, and pick a speed. Adding `#13` to the address
opens the page at step 13. It is a local server on `127.0.0.1` with no dependencies beyond
the standard library, and everything on it comes from the same check that
`premise` prints.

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
worktrees and prints the story in three steps:

1. **The race.** Agent A removes the `input_dtype` parameter from
   `convert_weights()` and lands on `main`. Agent B, forked from the same base,
   has added three callers that still pass `input_dtype`, in files A never
   touched, plus one function that calls one of those callers. Git merges B
   without a conflict; the merged code raises `TypeError`. The report draws each
   branch as a line with one node per edit.
2. **The warning.** The exact text Premise hands agent B when its turn ends:
   `convert_weights` on main no longer takes `input_dtype`.
3. **The fix.** B merges `main` and updates its callers; the report turns green.

A third session, C, edits a different function in the same file as
`convert_weights` and is never flagged.

The race is modelled on a real one. In vllm, [#65542](https://github.com/vllm-project/vllm/pull/65542)
removed `input_dtype` from a weight-conversion function and
[#63711](https://github.com/vllm-project/vllm/pull/63711), merged seven hours
later, added a test that still passed it. Both were green, git merged them
cleanly, and the main branch broke until [#65810](https://github.com/vllm-project/vllm/pull/65810).
The demo is a small stand-in, not vllm's code, and it leaves out one detail: in
the real case the second PR also edited the function the first one changed. The
sessions are synthesized hook payloads replayed through the real recorder, not
live agents.

## Using it on your own repo

1. Install as above, in the repo's main checkout.
2. Copy [`hooks/settings.example.json`](hooks/settings.example.json) to
   `.claude/settings.json` (for agy, see [Which agents](#which-agents)). It registers one command for `PostToolUse`
   (Read, Edit, Write), `UserPromptSubmit` and `Stop`. The command finds the
   main checkout through git, so it also works from linked worktrees.
3. Work as usual, in as many worktrees and sessions as you like. When a
   session's turn ends and its branch has edits that rest on code `main` has
   since changed, the hook tells the agent once, with the old and new signature
   and the files to update. Set `PREMISE_BASE` if your base is not `main`, or
   `PREMISE_TELL=0` to only record.
4. Run `premise` in a worktree to see the report yourself.

| Command | What it does |
| --- | --- |
| `premise` | The report for the branch checked out here, against `main`. Exit 1 if a breaking stale edit is open, 2 if the branches cannot be compared |
| `premise --base develop --branch feature-x` | Same, for another base or branch |
| `premise check --json` | The same result for scripts and CI. `--strict` also fails on body-only changes |
| `premise watch` | The live page for this repository. `--port`, `--no-open` |
| `premise demo` | The seeded race described above. `--watch` replays it in the live page, `--explore` opens the explorer on it afterwards |
| `premise explore` | Browse the graph: timeline, impact of a symbol, any read-only Cypher query |

How to read the report: each branch is a horizontal line and each node on it is
one edit, with time running left to right. `◆` is the change that broke
something, `✗` an edit written against the old version, `▲` an edit built on one of
those, `!` the moment the agent
was told, `✓` the edit that fixed it. The line that rises to the base is the
branch landing there.

`premise explore` is one transcript and one prompt. Type `/timeline`,
`/impact <symbol>`, `/check [branch] [base]` or `/help`; anything else runs as a
read-only Cypher query.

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

Only deterministic code writes to the graph. No model output is stored as fact;
prompts are stored as the text the user typed.

## How Relate is used

**Storage mode: a directory store**, at `.premise/store` in the repository's
main checkout (git-ignored). The reasons:

- Each hook call is a separate short-lived process, so the graph has to be
  durable on disk; `:memory:` cannot work.
- A directory store can be opened read-only beside its writer. The explorer and the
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
(:ToolCall)-[:FLAGGED {severity, ts, told}]->(:SymbolVersion)   stale against this version
(:SymbolVersion)-[:CALLS]->(:SymbolVersion)           which version of the code calls which
```

**Relate features relied on:**

- Cypher `MERGE` / `UNWIND` with parameters for idempotent writes, and
  uniqueness constraints on every key.
- The fsync'd write-ahead log: the recorder commits and exits without closing,
  which skips the checkpoint and halves hook latency. The `Stop` hook and
  `premise check` checkpoint instead.
- The single-writer lock, handled with jittered retry.
- Read-only opens beside a writer.
- Cypher 25 quantified path patterns: one finds edits built on a stale edit
  through any number of the branch's own functions (`DOWNSTREAM` in
  [`premise/check.py`](premise/check.py)), one powers Impact in the explorer.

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
relate --read-only -d examples/demo.rl "MATCH (e:ToolCall {branch: 'b'})-[d:RESTS_ON]->(v:SymbolVersion {name: 'convert_weights'}) RETURN e.id, e.path, d.via, d.callers"
```

Everything on any branch that reaches `total` through a chain of calls, with
the path:

```bash
relate --read-only -d examples/demo.rl "MATCH (w:SymbolVersion) (()-[:CALLS]->(m)){1,6} (:SymbolVersion {name: 'convert_weights'}) RETURN w.path, w.name, [x IN m | x.name] AS through"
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
| Stop hook on the base branch (checkpoint only) | 85.7 ms median |
| Stop hook on a feature branch (checkpoint and check) | 245 ms median (n=12, demo repo) |
| Two sessions writing flat out, 360 calls | 13 lock conflicts, all retried, 0 writes lost |
| Four sessions writing flat out, 720 calls | 315 lock conflicts, all retried, 0 writes lost, worst call 3.8 s |
| Scripted race (`bench/race.py`) | 3 of 3 stale callers flagged, 0 false positives, control clean |

CI runs `bench/checks.py` and `bench/race.py` on every push
([workflow](.github/workflows/ci.yml)). `bench/checks.py` covers the edge cases: a caller written without reading the
definition, docstring-only changes, reverted changes, a syntax error mid-edit,
same-named functions in different modules, removed symbols, class constructors,
CRLF files, branch switches mid-session and linked worktrees.

## Which agents

- **Claude Code**: supported. Checked live on 2.1.322: a session on a branch was
  told at the end of its turn, fixed its caller, and the check went green.
- **agy (Antigravity CLI)**: supported through
  [`hooks/agy-hooks.example.json`](hooks/agy-hooks.example.json), copied to
  `.agents/hooks.json`. Checked live on 1.4.12 with two real agents in two
  worktrees: the stale call and the function built on it were flagged, the
  agent was told, merged `main` and fixed the call. agy does not send a file's
  content before an edit, so the recorder rebuilds it (see `from_agy`).
- **Codex CLI**: supported through
  [`hooks/codex-hooks.example.json`](hooks/codex-hooks.example.json), copied to
  `.codex/hooks.json`; Codex asks you to approve the hooks once per checkout.
  Checked live on 0.169 with two real agents: flagged, told ("Blocked by hook"),
  fixed. Codex edits through `apply_patch`, which the recorder splits into
  per-file edits (see `from_codex`); its file reads are shell commands and are
  not recorded.

The warning goes to whichever agent next ends a turn in that worktree, which may
not be the session that made the edits.

## Known limits

- Reads and edits made through Bash (`sed`, scripts, `cat`) are not recorded.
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
- Impact over-approximates beyond the first hop.
- Web fetches are not recorded.

## Layout

```
premise/        recorder (hook), check and queries, report, explorer, demo builder and its fixture repo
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
[Textual](https://textual.textualize.io/) for the explorer.

## License

[MIT](LICENSE).
