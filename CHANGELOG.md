# Changelog

All notable changes to Premise are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.0]

First release, as the `premise-merge` package (the `premise` name on PyPI
belongs to another project). The command is `premise`. Requires Python 3.12 or newer.

- `premise check`: the calls on a branch that will not fit the base branch
  after a merge git makes without a conflict, and the code built on them.
  `--from-git` rebuilds the record from the branch's diff; `--tests` runs the
  tests that reach both sides in the merged code.
- `premise pairs`: pairs of unmerged branches, or of a GitHub repository's
  open pull requests, that merge without a conflict and leave a call that
  does not work.
- Hooks for Claude Code, agy and Codex CLI that record each edit in a Relate
  graph and tell the agent when code its edits rest on changed.
- `premise team`, `premise blame`, `premise mcp`, `premise watch`, `premise demo`.
- GitHub Action that checks each pull request against the base branch and
  against the repository's other open pull requests, fails it when a call
  breaks against the base, and comments with the report (`open-prs`:
  `comment`, `fail` or `off`). `premise pairs owner/repo --pr N` runs the
  second check on its own.
- Experimental: JavaScript, TypeScript, Go, Rust and Java with `PREMISE_LANGS=1`.

[0.1.0]: https://github.com/unshDee/premise/releases/tag/v0.1.0
