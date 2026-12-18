# Changelog

All notable changes to Premise are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.1]

- The package is now `premise-cli` on PyPI: `uv tool install premise-cli`.
  0.1.0 was published as `premise-merge`, a name that did not say what the
  package is. The command is still `premise`. No change to the code.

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
  For `owner/repo` what each pull request changes and calls is kept in a
  Relate file, `open-prs.rl`, and a pull request whose head has not moved is
  not read again; the Action keeps it in the Actions cache.
- Hooks for Claude Code, agy and Codex CLI that record each edit in a Relate
  graph and tell the agent when code its edits rest on changed.
- `premise team`, `premise blame`, `premise mcp`, `premise watch`, `premise demo`.
- GitHub Action that checks each pull request against the base branch and
  against the repository's other open pull requests, fails it when a call
  breaks against the base, and comments with the report (`open-prs`:
  `comment`, `fail` or `off`). `premise pairs owner/repo --pr N` runs the
  second check on its own.

Fixed before the first release, found by scanning open pull requests:

- `premise pairs owner/repo` read a pull request that moves a file as
  changing nothing on a new clone: `git diff -M` failed for lack of the file
  contents, and the failure was read as an empty diff. Git reads that fail now
  stop the run.
- One open pull request with no head ref on GitHub made the fetch of up to
  100 others fail, and the run reported no pair. Such pull requests are now
  left out and named.
- A submodule in a merged pull request made the fetch of the files the merge
  needs fail. Submodules are left out of the fetch.
- An unexpected error in `premise pairs` exited 1, which means a pair breaks.
  It now exits 2.
- A method moved, with its callers, to a new base class in the same file was
  graded as removed. `premise check` now looks for a method on the base
  classes the file defines.
- `premise pairs owner/repo --pr N` stopped when pull request N was into a
  branch other than the default one, so the Action compared nothing there. It
  now compares N with the open pull requests into N's own base branch, and a
  stored graph is reused only for the same base.
- Experimental: JavaScript, TypeScript, Go, Rust and Java with `PREMISE_LANGS=1`.

[0.1.1]: https://github.com/unshDee/premise/releases/tag/v0.1.1
[0.1.0]: https://github.com/unshDee/premise/releases/tag/v0.1.0
