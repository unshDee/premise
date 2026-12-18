<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/premise-mark-dark.svg">
    <img src="docs/premise-mark-light.svg" width="64" height="64" alt="">
  </picture>
</p>

<h1 align="center">Premise</h1>

<p align="center">
  Finds the calls that break when two branches merge without a git conflict.<br>
  <a href="https://premise.anshdawda.me">Website</a> · <a href="https://premise.anshdawda.me/docs">Docs</a> · <a href="https://premise.anshdawda.me/graph">Examples in the browser</a> · <a href="docs/design.md">How it works (write-up)</a>
</p>

<p align="center">
  <a href="https://github.com/unshDee/premise/actions/workflows/ci.yml"><img src="https://github.com/unshDee/premise/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-blue" alt="Python 3.12+">
</p>

## The problem

Branch A removes a parameter from a function. Branch B, in a different file, adds a call that still passes it. Git merges the two without a conflict, both branches passed CI on their own, and `main` is broken.

This happened in vllm: [#65542](https://github.com/vllm-project/vllm/pull/65542) removed `input_dtype`, [#63711](https://github.com/vllm-project/vllm/pull/63711) added a test that passed it, and the type check failed on `main` until [#65810](https://github.com/vllm-project/vllm/pull/65810). Coding agents working in parallel branches make this easier to hit, because each one works without seeing the others' changes. In a [2026 study](https://arxiv.org/abs/2609.25396), agents given concurrent tasks that share real Django helpers broke each other in 97% of runs, and a message describing the other change recovered 82% of them. The same study found such breaks rare among pull requests that were already reviewed and merged, so treat this as a cheap check for an uncommon but costly failure, not a frequent one.

Premise reads both sides, works out which calls no longer fit the function they call, and reports them before the merge:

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

The last line is a function that never calls `convert_weights()` itself but breaks through `log_width()`.

## Quick start

You need git and [`uv`](https://docs.astral.sh/uv/). Nothing calls a model and no API key is needed.

Check the branch you are on against `main`, in any Python repository:

```bash
uvx --from git+https://github.com/unshDee/premise premise check --from-git --base main
```

Find every pair of local branches that merges cleanly but leaves a broken call:

```bash
uvx --from git+https://github.com/unshDee/premise premise pairs
```

Or the same for a GitHub repository's open pull requests (needs the `gh` CLI signed in; nothing is written to GitHub):

```bash
uvx --from git+https://github.com/unshDee/premise premise pairs owner/repo
```

To install it as a command instead of running it through `uvx`:

```bash
uv tool install git+https://github.com/unshDee/premise
```

Both commands exit 1 when something breaks, so they work in scripts. Premise keeps its graph in `.premise/` at the top of the repository; `rm -rf .premise` removes it. If `main` is not in your local history, use `--base origin/main`.

To see the whole thing on a throwaway example first:

```bash
git clone https://github.com/unshDee/premise && cd premise
uv sync
uv run premise demo
```

## Ways to use it

| | What it does | When to use it |
| --- | --- | --- |
| `premise check --from-git` | Compares this branch with the base and lists calls that will not fit after the merge, plus code built on them. | Before you merge, by hand or in a script. |
| `premise pairs` | Checks every pair of unmerged branches, or of open PRs with `owner/repo`, against each other. | To find two PRs that each pass CI but break together. |
| [GitHub Action](#github-action) | On each pull request, checks it against the base branch and against every other open pull request, and comments with the calls that break. | CI. |
| [Agent hooks](#agent-hooks) | Records each edit a coding agent makes. At the end of its turn the agent is told which of its edits rest on code the base has changed. | Several agents working in parallel worktrees. |
| [`premise team <url>`](#a-shared-graph-for-a-team) | Merges each machine's graph into one shared graph, so an agent hears about a change on another developer's unpushed branch. | Several developers, each with their own agents. |
| `premise blame path:line` | Which recorded edit wrote a line, the prompt behind it, and what it relied on. | Reviewing agent-written code. |
| `premise mcp` | Serves the graph read-only over MCP so an agent can query it. | Letting an agent ask the graph directly. |

`premise check --tests "uv run pytest"` also runs the tests that reach both sides' changes in the merged code, for changes that keep every call valid but change behaviour.

### GitHub Action

```yaml
name: premise
on: pull_request
jobs:
  premise:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write   # for the comment
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
          fetch-depth: 0
      - uses: unshDee/premise@main
```

On each pull request the Action runs two checks:

1. **Against the base branch** (`premise check --from-git`). It fails the pull request when its calls no longer fit functions the base has changed since it forked.
2. **Against the other open pull requests** (`premise pairs owner/repo --pr N`, Python only). It finds another open pull request that git merges without a conflict, where one of the two changes a function and the other adds a call that no longer fits. Each pull request passes its own CI, so nothing else reports this before the second one merges. The comment names both pull requests and the call. By default this check only comments; set `open-prs: fail` to fail the check too.

The comment is updated in place on each push, and replaced with one line once nothing breaks.

Inputs: `open-prs` (`comment`, `fail` or `off`), `strict` (also fail when code rests on a changed function whose calls still fit), `tests` (a pytest command to run in the merged code), `comment` (`"false"` to post nothing), `other-languages` (experimental). The graph it builds is uploaded as the `premise-graph` artifact. Example: [#1](https://github.com/unshDee/premise/pull/1) fails and names three calls; [#2](https://github.com/unshDee/premise/pull/2) fixes them and passes.

### Agent hooks

| Agent | Hook file to copy | Copy it to |
| --- | --- | --- |
| Claude Code | [`hooks/settings.example.json`](hooks/settings.example.json) | `.claude/settings.json` |
| Codex CLI | [`hooks/codex-hooks.example.json`](hooks/codex-hooks.example.json) | `.codex/hooks.json` (Codex asks you to approve hooks once) |
| agy | [`hooks/agy-hooks.example.json`](hooks/agy-hooks.example.json) | `.agents/hooks.json` |

The hooks run on macOS and Linux. In the main checkout of your repository:

1. Install Premise into the repository's environment: `uv add --dev git+https://github.com/unshDee/premise` for a uv project, otherwise `uv venv` then `uv pip install git+https://github.com/unshDee/premise`. The hooks run the main checkout's `.venv`.
2. Copy the hook file for your agent from the table above.
3. Work in as many worktrees and sessions as you like. They all share one graph.

What the agent is told, and when:

- **At the end of its turn**, if the base has changed a function its edits call: the old and new signature, and which of its files to fix.
- **If its callers were merged first**: which callers on the base its own change breaks.
- **Right after it changes a function** (Claude Code): which other unmerged branches call the old version, and, if another branch changed the same function, what git's merge of the two looks like.

Settings: `PREMISE_BASE` if your base is not `main`, `PREMISE_TELL=0` to record without telling. Run `uv run premise` in a worktree to see the report yourself.

### A shared graph for a team

The hooks only see agents on one machine. `premise team <url>` pushes this machine's graph into a shared one (with `relate push`) and checks this branch against every machine's edits. The shared graph can be a `relate serve` instance, Neo4j or Aura. Prompt text is not sent unless `PREMISE_TEAM_SEND_PROMPTS=1`. Details: [One graph for a team](https://premise.anshdawda.me/docs#one-graph-for-a-team).

## How it works

Premise parses Python with tree-sitter and stores the result in an embedded [Relate](https://relatedb.ai/) graph database at `.premise/store`, shared by every worktree of the repository.

1. **Record.** Each edit (from a hook, or one per changed file with `--from-git`) becomes a `ToolCall` node. Each function it writes becomes a `SymbolVersion`, linked to the versions of the functions it calls.
2. **Compare.** The base branch's current versions are recorded too. A Cypher query finds edits that rest on a version the base has since replaced.
3. **Grade.** For each such call, Premise checks whether it still binds to the new version: parameters, defaults, `async`, dataclass fields, returned tuple length, raised errors. A change no caller depends on is not reported.
4. **Follow the chain.** A path query walks `CALLS` edges back from each broken call, up to six steps, to find code that breaks indirectly.

```cypher
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
```

The full query is [`premise/stale.cypher`](premise/stale.cypher); the graph model and every query are in [How Relate is used](https://premise.anshdawda.me/docs#how-relate-is-used). You can query the demo graph yourself with the [Relate CLI](https://relatedb.ai/docs/get-started/install/): `relate --read-only -d examples/demo.rl "MATCH ..."`, or in the browser on the [examples page](https://premise.anshdawda.me/graph).

## Does it find real breaks?

| What was checked | Result | Details |
| --- | --- | --- |
| Twelve pairs of merged PRs that git merged cleanly and that broke `main` | Names the breaking call in 11 of 12 | [Replay](https://premise.anshdawda.me/docs#does-it-help) |
| Open PRs of eight Python repositories | 20 pairs that merge cleanly and break together (found by reading, 16 confirmed by running the projects' own tests on GitHub runners). `premise check` reported 16 of the 20 on its first run, and all 20 after fixes written from the four it missed | [Pairs and runs](bench/results/pairs-run.md) |
| Open PRs of 35 more Python repositories, not used while building the check | `premise pairs` flagged 17 pairs: 8 real breaks and 9 false flags (8 of the 9 from one PR that renames test classes). It missed one real break | [Second scan](bench/results/heldout.md) |
| Open PRs of 29 more Python repositories (4,669 PRs) | No real break, no false flag. 228 candidate pairs: 225 conflict in git, 3 fit. The first run found five bugs in Premise, fixed since | [Third scan](bench/results/third-scan.md) |
| Open PRs of fifteen Go, TypeScript and Rust repositories (experimental) | Flagged 8 of 368 pairs; all 8 fail to build or vet on a GitHub runner, 6 only with both PRs merged (etcd, prometheus, crush, ollama) | [Other languages](bench/results/langs-pairs.md) |
| 1,950 merged PRs where nothing broke | No notice | [False alarms](https://premise.anshdawda.me/docs#does-it-help) |
| Claude Sonnet on nine of the real cases, ten runs each | The merged code worked in 0 of 90 runs with no notice, 58 of 90 when told to check the merge, 89 of 90 with Premise's message. The judge that decides whether a call fits uses the same contract code as the check | [Agent test](https://premise.anshdawda.me/docs#does-it-help) |

The second scan is the fairest estimate of precision on code Premise had not seen: about half of what it flags there is real. Every case is linked with its commits, and every limit of each measurement is in the docs.

## Limits

Premise is not a type checker or a test runner. It looks only at calls between the two sides of a merge, and it reads code without running it (unless you pass `--tests`).

- Python is checked in full. JavaScript, TypeScript, Go, Rust and Java are experimental (`PREMISE_LANGS=1`): removed functions in all five, changed argument counts in TypeScript, Go and Rust.
- It checks how functions are called, not what they compute. A behaviour change is only caught if you pass `--tests`.
- Calls are resolved through imports, same-file names and simple type bindings. Dynamic dispatch, star imports and values returned from calls are not followed.
- A renamed or moved function counts as a different function.

Full list: [Known limits](https://premise.anshdawda.me/docs#known-limits).

For how this relates to merge queues and to research on merge conflicts, see [Related work](https://premise.anshdawda.me/docs#related-work).

## Development

```bash
uv sync
uv run pytest -q
uv run ruff check
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to report a false flag or a missed break, and [CHANGELOG.md](CHANGELOG.md) for what changed.

The code is in [`premise/`](premise/): [`recorder.py`](premise/recorder.py) (hooks and recording), [`check.py`](premise/check.py) (the queries), [`contract.py`](premise/contract.py) (whether a call still binds), [`fromgit.py`](premise/fromgit.py), [`pairs.py`](premise/pairs.py), [`team.py`](premise/team.py). Measurement scripts are in [`bench/`](bench/).

Co-written with Claude Code, directed and reviewed by [me](https://github.com/unshDee). Premise itself calls no model. Built on [Relate](https://relatedb.ai/), [tree-sitter](https://tree-sitter.github.io/) and [Rich](https://rich.readthedocs.io/).

## License

[MIT](LICENSE).

---

<sub>Premise was first built for the <a href="https://relate.devpost.com/">Relate by Neo4j Hackathon</a>. The <a href="https://youtu.be/ci16maVVd_Q">video</a> from then walks through the demo.</sub>
