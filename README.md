# Premise

Git catches textual conflicts. Premise catches premise conflicts.

When one coding agent changes a function and another writes callers of the old
version in different files, git merges cleanly and the code is broken. Premise
records what an agent read before each edit and flags code that rests on
something that has since changed.

> **Status: pre-spike.** Nothing is built yet. This repo was started on
> 2026-11-12 for the [Relate by Neo4j Hackathon](https://relate.devpost.com/).
> The full build goes ahead only if the two-day spike in
> [`docs/SPIKE.md`](docs/SPIKE.md) passes.

## How it is meant to work

1. Claude Code hooks log every read, web fetch, prompt and edit into a
   [Relate](https://relatedb.ai/) store. Only deterministic code writes to the
   graph.
2. Each read is recorded at symbol level (function or span) with a content
   hash.
3. `premise check` runs before a merge or in CI. One Cypher traversal compares
   a branch's reads against what has landed on the base branch and lists every
   edit that rests on a changed symbol.
4. A reverse query answers "this source was wrong, what is downstream of it?"
5. A static browser viewer loads the store and highlights the stale path.

## How Relate is used

To be completed after the spike. The hackathon requires this section to state:

- the storage mode (in memory, directory or single file) and why
- what the graph models
- setup and run steps
- where the store lives in this repo

## Planned layout

```
premise/        recorder, symbol resolver, checker (Python)
hooks/          Claude Code hook configuration
viewer/         static page using the Relate WebAssembly build
bench/          seeded race scenarios and results
docs/           spike notes and design
```

## Prior art

Premise is a practical implementation of an established idea, not a new one.

- [STORM: Multi-agent Collaboration with State Management](https://www.alphaxiv.org/abs/2605.20563)
- [Claim Plane: Enforceable Change Intents and Dynamic Scope for Parallel Coding Agents](https://arxiv.org/pdf/2607.21909)
- [EA-Graph: Artifact-Anchored Verification Memory for Coding Agents](https://arxiv.org/html/2608.04278)

## AI use

This project is being built with Claude. A full disclosure of AI tools,
Relate capabilities and third-party libraries will be added before submission.

## License

Not chosen yet.
