# Pairs of open pull requests in Go, found with PREMISE_LANGS=1

Found and run on 12 December 2026, between 00:35 and 01:00 CET, by a Claude session. The other-languages mode is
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

## crush: #4614 (A) and #4218 (B)

- Repository [charmbracelet/crush](https://github.com/charmbracelet/crush), default branch at
  `566aef0689e6a0395a93372d53822a6248275d67`.
- A, [#4614](https://github.com/charmbracelet/crush/pull/4614) at `e55c5b98996a67bb23b072dc97a35177c742def3`, adds
  the parameter `noTools bool` to `mergeCallOptions` in `internal/agent/coordinator.go` and updates the one call
  that exists on its branch.
- B, [#4218](https://github.com/charmbracelet/crush/pull/4218) at `64e5de315a5ce669e7e922a8664c1a53c732dc6a`, adds a
  second call, `mergeCallOptions(model, providerCfg)`, in `subAgentCall` in the same file.
- Git merges the two into the default branch without a conflict, in either order, and both orders give the same
  tree. GitHub showed both as open and mergeable. This is not test code: the call is in the program itself.

What `premise check` printed for B against the default branch with A merged (exit 1; the lines for this call):

```text
mergeCallOptions() in internal/agent/coordinator.go changed: it now takes 3 arguments where a call passes 2 on main-with-4614
  -func mergeCallOptions(model Model, cfg config.ProviderConfig) (fantasy.ProviderOptions, *float64, *float64, *int64, *float64, *float64) {
  +func mergeCallOptions(model Model, cfg config.ProviderConfig, noTools bool) (fantasy.ProviderOptions, *float64, *float64, *int64, *float64, *float64) {
  written against the old version on pr-4218-check:
    internal/agent/coordinator.go  subAgentCall()
```

On a GitHub-hosted runner, `go build ./...` in each tree
([run 48901435288](https://github.com/unshDee/premise/actions/runs/48901435288)):

| Tree | `go build ./...` |
|---|---|
| default branch + A | exit 0 |
| default branch + B | exit 0 |
| default branch + A + B | exit 1: `internal/agent/coordinator.go:2415:78: not enough arguments in call to mergeCallOptions` |

So each pull request builds alone, and with both merged the program does not build.

```bash
gh workflow run pairs-run.yml -R unshDee/premise -f repo=charmbracelet/crush -f base=566aef0689e6a0395a93372d53822a6248275d67 -f a=e55c5b98996a67bb23b072dc97a35177c742def3 -f b=64e5de315a5ce669e7e922a8664c1a53c732dc6a -f a_pr=4614 -f b_pr=4218 -f setup='go version && go mod download' -f run='go build ./...'
```

## crush: #3905 against the default branch

[#3905](https://github.com/charmbracelet/crush/pull/3905) at `e3dab9776c5df62dc9e6b74a17e28e91422038c4` adds the test
`TestPreparePrompt_DropsReasoningOnlyAssistant`, which calls `agent.preparePrompt(msgs, false)`. The default branch
has since added the parameter `supportsAudio` to `preparePrompt`. Git merges #3905 into the default branch without
a conflict, and GitHub showed it as mergeable. `premise check` on #3905 against the default branch exits 1 and
names that test as written against the old `preparePrompt`. On a GitHub-hosted runner, with #3905 merged into the
default branch, `go vet ./internal/agent/` exits 1: `internal/agent/agent_test.go:699:47: not enough arguments in
call to agent.preparePrompt`; in the same run it exits 0 with #4614 merged instead
([run 48901800327](https://github.com/unshDee/premise/actions/runs/48901800327)). The check had reported #3905 as
the second pull request of a pair with #4614, which changes `preparePrompt` again; the run shows #3905 fails without
it, so it is listed here as one pull request and not as a pair.

## How the pairs were found

[`bench/pairs_langs.py`](../pairs_langs.py) read each repository's open pull requests that target the default branch and
change fewer than 60 files, and listed the pairs where one pull request changes the first line of a function and
the other's added lines call that name. `PREMISE_LANGS=1 premise check --from-git` then ran on each pair that git
merges without a conflict.

- ollama: 131 pull requests with such a change or call, 15 pairs listed, git merges 6 without a conflict. The
  check reported the pair above as breaking and the other five as not breaking.
- crush: 183 pull requests, 214 pairs listed, of which the script took the 80 with the fewest shared names; git
  merges 2 of them without a conflict. The check reported both: #4614 with #4218 (above), and #4614 with #3905,
  which the run showed to fail with #3905 alone.

Nothing of the scanned repositories was run on a local machine, and nothing was written to them or to their pull
requests.
