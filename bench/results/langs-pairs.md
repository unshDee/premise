# Pairs of open pull requests in Go, found with PREMISE_LANGS=1

Found and run on 12 December 2026, between 00:35 and 01:45 CET, by a Claude session. Six pairs (two in prometheus,
two in etcd, one in ollama, one in crush) and two more open pull requests that fail against their default branch
(one in crush, one in prometheus). The check reported eight pairs in all, and all eight fail on a GitHub runner:
six only with both pull requests merged, two already with one of them. The other-languages mode is
experimental and off by default ([docs](../../site/docs.md#other-languages-experimental)).

## prometheus: #20798 (A) and #20829 (B)

- Repository [prometheus/prometheus](https://github.com/prometheus/prometheus), default branch at
  `d1b193ef81573662daefb7d03f52f08eb9f25d11`.
- A, [#20798](https://github.com/prometheus/prometheus/pull/20798) at `ae3940b792d71154d8974290f8ce28246d6f7484`,
  removes the parameters `logger` and `filter` from `buildWriteRequest` in `storage/remote/queue_manager.go` (seven
  parameters become five) and updates every call that exists on its branch.
- B, [#20829](https://github.com/prometheus/prometheus/pull/20829) at `c022b1ddf94384e1f04c7cc16253c3aacd987af6`,
  adds two subtests to `TestRemoteWriteHandler_V1Message` in `storage/remote/write_handler_test.go`, each calling
  `buildWriteRequest` with the old seven arguments.
- Git merges the two into the default branch without a conflict, in either order, and both orders give the same
  tree. GitHub showed both as open and mergeable; A was updated on 9 December and B on 11 December.

What `premise check` printed for B against the default branch with A merged (exit 1; the lines for this call):

```text
buildWriteRequest() in storage/remote/queue_manager.go changed: it now takes 5 arguments where a call passes 7 on main-with-20798
  -func buildWriteRequest(logger *slog.Logger, timeSeries []prompb.TimeSeries, metadata []prompb.MetricMetadata, pBuf *proto.Buffer, filter func(prompb.TimeSeries) bool, buf compression.EncodeBuffer, compr compression.Type) (_ []byte, highest, lowest int64, _ error) {
  +func buildWriteRequest(timeSeries []prompb.TimeSeries, metadata []prompb.MetricMetadata, pBuf *proto.Buffer, buf compression.EncodeBuffer, compr compression.Type) (_ []byte, highest, lowest int64, _ error) {
  written against the old version on pr-20829-check:
    storage/remote/write_handler_test.go  TestRemoteWriteHandler_V1Message()
```

On a GitHub-hosted runner, `go test -count=1 -run '^$' ./storage/remote/` in each tree, which compiles the
package's tests and runs none ([run 48904348890](https://github.com/unshDee/premise/actions/runs/48904348890)):

| Tree | `go test -count=1 -run '^$' ./storage/remote/` |
|---|---|
| default branch + A | exit 0 |
| default branch + B | exit 0 |
| default branch + A + B | exit 1: `storage/remote/write_handler_test.go:409:22: too many arguments in call to buildWriteRequest` (and line 444) |

A first run used `go vet ./storage/remote/`
([run 48904086788](https://github.com/unshDee/premise/actions/runs/48904086788)). It exits 1 in all three trees,
because `go vet` reports two `Seek` methods in `storage/remote/codec.go` that the default branch already has; only
the tree with both pull requests also has the `too many arguments` error. The second run compiles without vet's
other checks.

```bash
gh workflow run pairs-run.yml -R unshDee/premise -f repo=prometheus/prometheus -f base=d1b193ef81573662daefb7d03f52f08eb9f25d11 -f a=ae3940b792d71154d8974290f8ce28246d6f7484 -f b=c022b1ddf94384e1f04c7cc16253c3aacd987af6 -f a_pr=20798 -f b_pr=20829 -f setup='go version && go mod download' -f run="go test -count=1 -run '^\$' ./storage/remote/"
```

## prometheus: #20783 (A) and #20552 (B)

- Default branch at `d1b193ef81573662daefb7d03f52f08eb9f25d11`.
- A, [#20783](https://github.com/prometheus/prometheus/pull/20783) at `4cbc48e688c3ff0871684b54fbc208757bae1a7b`,
  renames `mutateSampleLabels` in `scrape/scrape.go` to `MutateSampleLabels` and updates every call that exists on
  its branch.
- B, [#20552](https://github.com/prometheus/prometheus/pull/20552) at `515f3bb0ef41ce2c1d709728a7e6c6f16c3c7de6`,
  adds the test `TestScrapeLoopStalenessSliceEdgeCases` to `scrape/scrape_test.go`, which calls
  `mutateSampleLabels`.
- Git merges the two without a conflict, in either order, to the same tree. GitHub showed both as open and
  mergeable.

`premise check` on B against the default branch with A merged exits 1 and prints:

```text
mutateSampleLabels() in scrape/scrape.go was removed on main-with-20783
  written against the old version on pr-20552-check:
    scrape/scrape_test.go  TestScrapeLoopStalenessSliceEdgeCases()
```

On a GitHub-hosted runner, `go test -count=1 -run '^$' ./scrape/`
([run 48905113465](https://github.com/unshDee/premise/actions/runs/48905113465)): exit 0 with A alone, exit 0 with
B alone, exit 1 with both: `scrape/scrape_test.go:10952:12: undefined: mutateSampleLabels`.

## etcd: #22861 (A) with #22994 (B), and with #22896 (B)

- Repository [etcd-io/etcd](https://github.com/etcd-io/etcd), default branch at
  `aeea77fa00f5f4294c4415c0dd460ab1cb2f5159`.
- A, [#22861](https://github.com/etcd-io/etcd/pull/22861) at `beb27b1844863cf9505e590c541abef3349e42ad`, removes
  `newLessor` from `server/lease/lessor.go` (`NewLessor` now builds the lessor itself and returns an error) and
  updates every call that exists on its branch.
- B, [#22994](https://github.com/etcd-io/etcd/pull/22994) at `b8475dcfd8bf9e2176179e3d905fad160e45923a`, adds tests
  to `server/lease/lessor_test.go` that call `newLessor`.
- B, [#22896](https://github.com/etcd-io/etcd/pull/22896) at `9003764137ecb253cc9f19391b5430b9c2ffd87a`, adds the
  test `TestLessorRenewDoesNotRestoreOlderScheduledCheckpoint`, which calls `newLessor` twice.
- Git merges A with either B into the default branch without a conflict, in either order. GitHub showed all three
  as open and mergeable.

`premise check` on each B against the default branch with A merged exits 1 and reports `newLessor() in
server/lease/lessor.go was removed`, with the new tests as the callers.

On a GitHub-hosted runner, `go test -count=1 -run '^$' ./lease/` in the `server` module:

| Pair | default branch + A | default branch + B | default branch + A + B |
|---|---|---|---|
| #22861 with #22994 ([run 48907527117](https://github.com/unshDee/premise/actions/runs/48907527117)) | exit 0 | exit 0 | exit 1: `lease/lessor_test.go:315:8: undefined: newLessor` and more lines |
| #22861 with #22896 ([run 48907536945](https://github.com/unshDee/premise/actions/runs/48907536945)) | exit 0 | exit 0 | exit 1: `lease/lessor_test.go:316:8: undefined: newLessor` and line 410 |

```bash
gh workflow run pairs-run.yml -R unshDee/premise -f repo=etcd-io/etcd -f base=aeea77fa00f5f4294c4415c0dd460ab1cb2f5159 -f a=beb27b1844863cf9505e590c541abef3349e42ad -f b=b8475dcfd8bf9e2176179e3d905fad160e45923a -f a_pr=22861 -f b_pr=22994 -f setup='cd server && go version && go mod download' -f run="cd server && go test -count=1 -run '^\$' ./lease/"
```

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

## prometheus: #20770 against the default branch

[#20770](https://github.com/prometheus/prometheus/pull/20770) at `058c544d8d26de0d7d04cd46c282ed946be30040` turns
`checkConfig` in `cmd/promtool/main.go` into a method with a fourth parameter. The default branch has since added
tests that call `checkConfig(false, filename, true)`. Git merges #20770 into the default branch without a conflict,
and GitHub showed it as mergeable. The check reported it as the first pull request of a pair with #20809, whose new
tests also call the old function. On a runner, `go test -count=1 -run '^$' ./cmd/promtool/` exits 1 with #20770
merged alone: `cmd/promtool/main_test.go:402:17: undefined: checkConfig`; it exits 0 with #20809 merged alone
([run 48905125522](https://github.com/unshDee/premise/actions/runs/48905125522)). So it is listed here as one pull
request and not as a pair.

## How the pairs were found

[`bench/pairs_langs.py`](../pairs_langs.py) read each repository's open pull requests that target the default branch and
change fewer than 60 files, and listed the pairs where one pull request changes the first line of a function and
the other's added lines call that name. `PREMISE_LANGS=1 premise check --from-git` then ran on each pair that git
merges without a conflict.

- prometheus: 164 pull requests with such a change or call, 110 pairs listed, of which the script took the 80
  with the fewest shared names; git merges 68 without a conflict. The check reported three: the two pairs above,
  and #20770 with #20809, which the run showed to fail with #20770 alone.
- etcd: 160 pull requests, 146 pairs listed, of which the script took the 80 with the fewest shared names; git
  merges 74 without a conflict. The check reported the two pairs above.
- ollama: 131 pull requests with such a change or call, 15 pairs listed, git merges 6 without a conflict. The
  check reported the pair above as breaking and the other five as not breaking.
- crush: 183 pull requests, 214 pairs listed, of which the script took the 80 with the fewest shared names; git
  merges 2 of them without a conflict. The check reported both: #4614 with #4218 (above), and #4614 with #3905,
  which the run showed to fail with #3905 alone.

The same script ran on these repositories too, and the check reported no pair in them: gemini-cli (57 pairs
checked), typescript-sdk (52), ruff (31), containerd (19, stopped early), excalidraw (18), traefik (14), vercel/ai
(10, stopped early), goose (7), gin (4), nushell (4) and trpc (2). In hono, codex, cli and uv git merged none of the listed pairs without a conflict, and echo had no pair
listed.

In all: 368 pairs checked in fifteen repositories (Go, TypeScript and Rust), eight reported, and all eight fail on
a runner. Seven more checks did not finish in 150 seconds.

Nothing of the scanned repositories was run on a local machine, and nothing was written to them or to their pull
requests.
