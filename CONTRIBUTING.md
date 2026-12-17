# Contributing

Bug reports, false flags and missed breaks are the most useful contributions.

## Reporting a false flag or a missed break

Open an issue with the **False flag or missed break** form. Include the
command you ran, the two branches or pull requests, and the call. For public
repositories, links to both pull requests are enough to reproduce it.

## Development setup

You need git, [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.

```bash
git clone https://github.com/unshDee/premise && cd premise
uv sync
uv run premise demo
```

Run the tests and the linter before you open a pull request:

```bash
uv run pytest -q
uv run ruff check
```

CI runs both on Python 3.12 and 3.14, and runs the demo on Linux and macOS.

## Where things are

| Path | What it holds |
| --- | --- |
| `premise/recorder.py` | Hook entry point; records edits into the Relate store |
| `premise/check.py` | The Cypher queries and the report data for `premise check` |
| `premise/contract.py` | Whether a call still binds to a changed function |
| `premise/fromgit.py` | Rebuilds the record from a branch's diff, for CI |
| `premise/pairs.py` | `premise pairs`, local branches and GitHub pull requests |
| `premise/team.py` | `premise team`, the shared graph |
| `premise/*.cypher` | The queries, kept as files |
| `tests/` | The test suite |
| `bench/` | Measurement scripts and their recorded results |
| `site/` | The website and documentation (`site/docs.md`) |

## Pull requests

- One change per pull request, with a test that fails without it.
- A change to how a call is graded needs a test case named after the real
  code it came from, where there is one.
- Keep the commit subject under 72 characters and say what changed.
