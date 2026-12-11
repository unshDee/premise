# A pair of open pull requests in Go, found with PREMISE_LANGS=1

Found and run on 12 December 2026, around 00:35 CET, by a Claude session. The other-languages mode is
experimental and off by default ([docs](../../site/docs.md#other-languages-experimental)).

## ollama: #20386 (A) and #20291 (B)

- Repository [ollama/ollama](https://github.com/ollama/ollama), default branch at
  `1d3e7b7cc6b70af7816cf832f30f6901d66a06bb`.
- A, [#20386](https://github.com/ollama/ollama/pull/20386) at `a6338979f4eb4b12a22cc995ad97e84d09004d8c`, changes
  the test helper `testRunnerCheckpoints(dir string)` in `mlxrunner/checkpoint_scheduler_test.go` to
  `testRunnerCheckpoints(m *manifest.Manifest, dir string)` and updates every call that exists on its branch.
- B, [#20291](https://github.com/ollama/ollama/pull/20291) at `f8235cb9eb617dfe8969f9ff7d52524612e7acb2`, adds the
  file `mlxrunner/gpu_failure_test.go`, whose line 226 calls `testRunnerCheckpoints(root)`.
- Git merges the two into the default branch without a conflict, in either order. GitHub showed both as open and
  mergeable.

What `premise check` printed for B against the default branch with A merged (exit 1; the lines for this call):

```text
testRunnerCheckpoints() in mlxrunner/checkpoint_scheduler_test.go changed: it now takes 2 arguments where a call passes 1 on main-with-20386
  -func testRunnerCheckpoints(dir string) *runnerCheckpoints {
  +func testRunnerCheckpoints(m *manifest.Manifest, dir string) *runnerCheckpoints {
  written against the old version on pr-20291-check:
    mlxrunner/gpu_failure_test.go  TestCommandBufferFailureAbortsCheckpointWrite()
```

The same three trees on a GitHub-hosted runner, with `go vet ./mlxrunner/` in each
([run 48899123951](https://github.com/unshDee/premise/actions/runs/48899123951), workflow
[`pairs-run.yml`](../../.github/workflows/pairs-run.yml)):

| Tree | `go vet ./mlxrunner/` |
|---|---|
| default branch + A | exit 0 |
| default branch + B | exit 0 |
| default branch + A + B | exit 1: `mlxrunner/gpu_failure_test.go:226:34: not enough arguments in call to testRunnerCheckpoints` |

So each pull request type-checks alone, and with both merged the test package of `mlxrunner` does not compile.

To repeat the run:

```bash
gh workflow run pairs-run.yml -R unshDee/premise -f repo=ollama/ollama -f base=1d3e7b7cc6b70af7816cf832f30f6901d66a06bb -f a=a6338979f4eb4b12a22cc995ad97e84d09004d8c -f b=f8235cb9eb617dfe8969f9ff7d52524612e7acb2 -f a_pr=20386 -f b_pr=20291 -f setup='go version && go mod download' -f run='go vet ./mlxrunner/'
```

## How the pair was found

[`bench/pairs_langs.py`](../pairs_langs.py) read ollama's open pull requests that target the default branch and
change fewer than 60 files (131 of them changed a JavaScript, TypeScript, Go, Rust or Java file). It listed 15
pairs where one pull request changes the first line of a function and the other's added lines call that name. Git
merges 6 of those pairs without a conflict, and `PREMISE_LANGS=1 premise check --from-git` ran on each of the 6.
It reported this one as breaking and the other five as not breaking.

Nothing of the scanned repository was run on a local machine, and nothing was written to it or to its pull
requests.
