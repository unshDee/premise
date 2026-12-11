# Pairs of open pull requests, run in GitHub Actions

Run on 11 December 2026, between 15:46 and 16:20 CET, by a Claude session. The 20 pairs of
[pairs.md](pairs.md) had only been read. Here each one was run on a GitHub-hosted runner: the job clones the
repository at the recorded commits, builds three trees with `git merge` (the tip merged with A, the tip merged with
B, the tip merged with A and then B), installs the project in each tree and runs one command in each. Nothing of the
scanned repositories was run on a local machine, and nothing was written to them or to their pull requests.

All 20 pairs were run. Every tree id matches the one recorded in `pairs.jsonl` (`tip_plus_A`, `tip_plus_B`,
`merged_tree`).

**Where the merged code did not raise, or raised somewhere else. These come first:**

- **Pairs 4 and 5** (vllm #70785 with #70491, and with #70499; one break, the same added line): B's own tests pass
  on the merged tree (pair 4: 10 passed, 1 xfailed, [run 48808561336](https://github.com/unshDee/premise/actions/runs/48808561336);
  pair 5: 15 passed, [run 48810924894](https://github.com/unshDee/premise/actions/runs/48810924894)). They never reach the line.
  The line runs only when a block in a reservation already holds a hash, and `get_new_blocks`, which hands out
  those blocks, clears their hashes. A driver the session wrote reaches it by publishing the same reservation twice; it then
  raises the expected AttributeError at the recorded line (below). The session found no other way to reach the line, so
  in normal use it may never run.
- **Pair 9** (litellm #57157 with #57252): the merged code raises a TypeError in B's new function
  `_handle_in_band_stream_refusal`, but at `litellm/proxy/utils.py:6410` and not at the recorded line 6416. A also
  turned `_refuse_unparked_stream` into an instance method, and B calls it on the class, so
  `_refuse_unparked_stream()` misses its `provider_stream` argument. That happens before the call to
  `_bill_refused_stream` at 6416. Both single merges pass the same test file (246 and 249 passed).
- **Pair 12** (litellm #54374 with #56102), could not isolate: the tip merged with B alone already fails 36 tests
  with `NameError: name '_routable_count_deployments' is not defined`. The tip renamed that function to
  `_routable_deployments` after B forked, and B's new `caller_tags_allow_deployment` still calls the old name.
  On the tree with both, the expected `NameError: name '_caller_routing_kwargs' is not defined` is raised at
  `litellm/proxy/proxy_server.py:17000`, the recorded line. Because B alone already fails,
  this is not counted as proof.

**Counts**

| | Pairs |
|---|---|
| Run | 20 of 20 |
| The tree with both raised the expected error at the recorded line, and neither single merge raised it, with the project's own tests | 16: 1, 2, 3, 6, 7, 8, 10, 11, 13 to 20 |
| The same, but only with a driver the session wrote, because B's own tests do not reach the line | 2: 4 and 5 (one break) |
| The tree with both raised a TypeError in B's function, at another line | 1: 9 |
| Could not isolate (B alone already fails) | 1: 12 |
| Not set up | 0 |

Where the base+A cell says "test file not in this tree", the test is one that B adds, so it is not in the tip merged
with A. Exit 4 is pytest's "file not found" and exit 5 is "no test selected". In pair 17 the test file is already in
the tip, and the tip merged with A passes it (12 passed).

## Per pair

Exit code of the command in each tree, then pytest's last summary line. "pytest" stands for
`python -m pytest -q -p no:cacheprovider --tb=short -rfE`. The location is the frame pytest or Python printed
for B's line in the tree with both.

| Pair | Repository | A | B | Command | base+A | base+B | base+A+B | Error in base+A+B, and where | Run |
|---|---|---|---|---|---|---|---|---|---|
| 1 | pydantic-ai | #16267 | #14712 | `pytest tests/models/test_claude_agent.py` | 4: test file not in this tree | 0: 81 passed | 1: 1 failed, 80 passed | `TypeError: _lookalike_note() missing 1 required keyword-only argument: 'system_prompts_before_user_turn'` at `pydantic_ai_slim/pydantic_ai/_framing.py:652` | [48806737488](https://github.com/unshDee/premise/actions/runs/48806737488) |
| 2 | vllm | #69488 | #66738 | `pytest tests/v1/kv_connector/unit/test_prefill_chunk_backoff.py` | 4: test file not in this tree | 0: 5 passed | 1: 2 failed, 3 passed | `AttributeError: 'Scheduler' object has no attribute '_reserve_prefill_lookahead'. Did you mean: 'num_prefill_lookahead'?` at `vllm/v1/core/sched/scheduler.py:4160` | [48810910226](https://github.com/unshDee/premise/actions/runs/48810910226) |
| 3 | vllm | #69488 | #70112 | `pytest tests/v1/core/test_scheduler.py -k no_mm_input_chunking` | 0: 5 passed, 368 deselected | 0: 16 passed, 370 deselected | 1: 10 failed, 6 passed, 370 deselected | `AttributeError: 'Scheduler' object has no attribute '_reserve_prefill_lookahead'. Did you mean: 'num_prefill_lookahead'?` at `vllm/v1/core/sched/scheduler.py:2638` | [48810918159](https://github.com/unshDee/premise/actions/runs/48810918159) |
| 4 | vllm | #70785 | #70491 | driver (see below) | 1: `AttributeError: 'BlockPool' object has no attribute 'pin_blocks_by_hash'` (B's method is not in this tree) | 0: second publish returned | 1 | `AttributeError: 'BlockPool' object has no attribute '_emit_block_removed_events'. Did you mean: '_build_block_stored_event'?` at `vllm/v1/core/block_pool.py:879` | [48809107936](https://github.com/unshDee/premise/actions/runs/48809107936) |
| 5 | vllm | #70785 | #70499 | driver (see below) | 1: `AttributeError: 'BlockPool' object has no attribute 'pin_blocks_by_hash'` (B's method is not in this tree) | 0: second publish returned | 1 | `AttributeError: 'BlockPool' object has no attribute '_emit_block_removed_events'. Did you mean: '_build_block_stored_event'?` at `vllm/v1/core/block_pool.py:867` | [48809534113](https://github.com/unshDee/premise/actions/runs/48809534113) |
| 6 | vllm | #71722 | #72139 | `pytest tests/v1/kv_connector/unit/test_mooncake_store_worker.py -k test_boundary_and_positional_save_emit_one_event_per_block` | 5: 290 deselected | 0: 1 passed, 293 deselected | 1: 1 failed, 294 deselected | `TypeError: ChunkedTokenDatabase.__init__() got an unexpected keyword argument 'hash_block_size'` at `tests/v1/kv_connector/unit/test_mooncake_store_worker.py:1692` | [48810138793](https://github.com/unshDee/premise/actions/runs/48810138793) |
| 7 | vllm | #71722 | #72111 | `pytest --collect-only tests/v1/kv_connector/unit/test_mooncake_store_worker.py` | 0: 290 tests collected | 0: 300 tests collected | 2: no tests collected, 1 error | `NameError: name 'LayerRangeStoreLayout' is not defined` at `tests/v1/kv_connector/unit/test_mooncake_store_worker.py:3768` | [48810146672](https://github.com/unshDee/premise/actions/runs/48810146672) |
| 8 | litellm | #54176 | #57243 | `pytest tests/unit/llms/github_copilot/messages/test_github_copilot_messages_transformation.py` | 0: 59 passed | 0: 61 passed | 1: 1 failed, 60 passed | `TypeError: _proxy_classifies() missing 1 required positional argument: 'kwargs'` at `tests/unit/llms/github_copilot/messages/test_github_copilot_messages_transformation.py:843` | [48806743912](https://github.com/unshDee/premise/actions/runs/48806743912) |
| 9 | litellm | #57157 | #57252 | `pytest tests/unit/proxy/guardrails/guardrail_hooks/test_model_armor.py` | 0: 246 passed | 0: 249 passed | 1: 3 failed, 246 passed | `TypeError: ProxyLogging._refuse_unparked_stream() missing 1 required positional argument: 'provider_stream'` at `litellm/proxy/utils.py:6410 (not the recorded 6416)` | [48807051077](https://github.com/unshDee/premise/actions/runs/48807051077) |
| 10 | litellm | #56127 | #57252 | `pytest tests/unit/proxy/guardrails/guardrail_hooks/test_model_armor.py` | 0: 246 passed | 0: 249 passed | 1: 2 failed, 247 passed | `TypeError: ProxyLogging._bill_refused_stream() takes 3 positional arguments but 4 were given` at `litellm/proxy/utils.py:6370` | [48807239632](https://github.com/unshDee/premise/actions/runs/48807239632) |
| 11 | litellm | #57912 | #55812 | `pytest tests/unit/llms/bedrock/chat/test_invoke_handler.py` | 0: 149 passed | 0: 158 passed | 1: 5 failed, 153 passed | `NameError: name '_converse_event_frame' is not defined` at `tests/unit/llms/bedrock/chat/test_invoke_handler.py:2878` | [48808102813](https://github.com/unshDee/premise/actions/runs/48808102813) |
| 12 | litellm | #54374 | #56102 | `pytest tests/unit/proxy/pass_through_endpoints/test_watsonx_proxy_route.py` | 0: 10 passed | 1: 36 failed, 63 passed | 1: 36 failed, 63 passed | `NameError: name '_caller_routing_kwargs' is not defined` at `litellm/proxy/proxy_server.py:17000` | [48808107956](https://github.com/unshDee/premise/actions/runs/48808107956) |
| 13 | hermes-agent | #167723 | #168036 | `pytest tests/agent/test_tool_call_id_sanitization.py` | 4: test file not in this tree | 0: 10 passed | 1: 1 failed, 9 passed | `TypeError: assemble_api_request() got an unexpected keyword argument 'moa_config'` at `tests/agent/test_tool_call_id_sanitization.py:302` | [48806708807](https://github.com/unshDee/premise/actions/runs/48806708807) |
| 14 | hermes-agent | #167723 | #139966 | `pytest tests/agent/test_fallback_context_capacity.py` | 4: test file not in this tree | 0: 2 passed | 1: 1 failed, 1 passed | `TypeError: assemble_api_request() got an unexpected keyword argument 'moa_config'` at `tests/agent/test_fallback_context_capacity.py:90` | [48806716549](https://github.com/unshDee/premise/actions/runs/48806716549) |
| 15 | hermes-agent | #167723 | #167999 | `pytest tests/agent/test_client_origin.py` | 4: test file not in this tree | 0: 16 passed | 1: 2 failed, 14 passed | `TypeError: build_api_messages() got an unexpected keyword argument 'moa_config'` at `tests/agent/test_client_origin.py:294` | [48806984623](https://github.com/unshDee/premise/actions/runs/48806984623) |
| 16 | hermes-agent | #167723 | #167475 | `pytest tests/agent/test_reasoning_replay_scope.py` | 4: test file not in this tree | 0: 7 passed | 1: 5 failed, 2 passed | `TypeError: build_api_messages() got an unexpected keyword argument 'moa_config'` at `tests/agent/test_reasoning_replay_scope.py:113` | [48806731282](https://github.com/unshDee/premise/actions/runs/48806731282) |
| 17 | hermes-agent | #167723 | #62508 | `pytest tests/gateway/test_timestamp_sidecar_replay.py` | 0: 12 passed | 0: 16 passed | 1: 1 failed, 15 passed | `TypeError: build_api_messages() got an unexpected keyword argument 'moa_config'` at `tests/gateway/test_timestamp_sidecar_replay.py:222` | [48807040061](https://github.com/unshDee/premise/actions/runs/48807040061) |
| 18 | hermes-agent | #88388 | #145827 | `pytest tests/agent/test_request_terminal_events.py tests/agent/test_response_terminal_preservation.py` | 4: test file not in this tree | 0: 9 passed | 1: 4 failed, 5 passed | `TypeError: check_api_response() missing 1 required keyword-only argument: '_preflight_blocked_at_tokens'` at `tests/agent/test_request_terminal_events.py:166` | [48808004166](https://github.com/unshDee/premise/actions/runs/48808004166) |
| 19 | litellm | #50719 | #45907 | `pytest tests/unit/proxy/hooks/test_budget_reservation_reconcile_logger.py` | 4: test file not in this tree | 0: 41 passed | 1: 1 failed, 40 passed | `TypeError: ResponsesWebSocketStreaming._start_turn() missing 1 required positional argument: 'request_body'` at `tests/unit/proxy/hooks/test_budget_reservation_reconcile_logger.py:499` | [48808113077](https://github.com/unshDee/premise/actions/runs/48808113077) |
| 20 | litellm | #50719 | #50223 | `pytest tests/unit/litellm_core_utils/test_litellm_logging.py` | 0: 1316 passed | 0: 1318 passed | 1: 1 failed, 1317 passed | `TypeError: Logging.copy_for_new_call() missing 1 required positional argument: 'request_body'` at `tests/unit/litellm_core_utils/test_litellm_logging.py:4934` | [48809581097](https://github.com/unshDee/premise/actions/runs/48809581097) |

Notes on single pairs:

- Pair 3: on the tree with both, 5 of the tip's own tests in the selection fail as well
  (`test_no_mm_input_chunking[False]` and others), because B routes every request with encoder inputs through the
  renamed method. The same 5 pass on the tip merged with A.
- Pair 9: of the 3 failures, 1 is the TypeError at 6410. The other 2
  (`test_streaming_block_triggers_failure_hook_and_refuses_success_logging[False]` and `[True]`) fail with
  `TypeError: a coroutine was expected, got <MagicMock ...>` at `litellm/proxy/utils.py:6396`, in
  `fire_deferred_stream_logging`; they were not read further.
- Pair 11: the NameError is raised inside an httpx mock transport, so 4 of the 5 failing tests report it wrapped as
  `litellm.APIConnectionError` or `litellm.ServiceUnavailableError` with the NameError text.
- Pair 16: B's line 70 is in a helper `_wire`; the location shown is the first test listed with a frame at one of
  B's lines (70, 113 or 145).

## One more pair, found by the check

NousResearch/hermes-agent #62508 (A) with #167484 (B) is not one of the 20. The first reading of the scan classed
this candidate as not a break, because it took `gateway/message_timestamps.py` to be still present in the merged tree.
A moves that file to `agent/message_timestamps.py`, B adds `from gateway.message_timestamps import ...`, and
`premise check` exits 1 on the pair. The run below, at the commits the scan recorded (both pull requests still open
with those heads at 17:07 CET), gives the ModuleNotFoundError when collecting B's test file. The base+A and base+A+B
tree ids match the recorded ones (`71fc62aebe6e`, `d7b0992ec7f2`); no base+B tree was recorded.

| Pair | Repository | A | B | Command | base+A | base+B | base+A+B | Error in base+A+B, and where | Run |
|---|---|---|---|---|---|---|---|---|---|
| (extra) | hermes-agent | #62508 | #167484 | `pytest tests/agent/test_compaction_persists_authored_user_text.py` | 4: test file not in this tree | 0: 3 passed | 2: 1 error (at collection) | `ModuleNotFoundError: No module named 'gateway.message_timestamps'` at `tests/agent/test_compaction_persists_authored_user_text.py:14` | [48821383929](https://github.com/unshDee/premise/actions/runs/48821383929) |

Base `8b29319bc5a6`, A head `0c998bbf295d`, B head `e7406d611bdb`, Python 3.14, setup `uv sync --frozen --group dev`.
B's other import of the module, in `agent/conversation_compression_archive.py:93` inside `durable_compaction_messages`,
was not reached by this run.

## An open pull request against the default branch

PrefectHQ/prefect #24160 is one open pull request, checked against its default branch rather than against another
pull request. Since the pull request forked, `main` removed `import orjson` from `tests/logging/test_logs_subscriber.py`
(the file now uses `json.dumps`), and the pull request adds two new tests that call `orjson.dumps`. Git merges the two
without a conflict, and `premise check --from-git` (commit `134660e`) exits 1 on it. The same workflow ran it with base
= the merge base `8efb12f69b0c`, A = the `main` tip `ecfab591d70a` and B = the pull request head `08aed2b6554f` (open
with that head at 18:06 CET), so base+A is the tip alone, base+B is the pull request alone and base+A+B is the tip
merged with the pull request. The three tree ids match those git gives for the tip, the head and their merge
(`a25520451d82`, `e20414282329`, `a524e618b0fd`). Python 3.12, setup `uv sync --frozen`.

| Tree | Command | Exit and summary |
|---|---|---|
| `main` tip alone | `pytest tests/logging/test_logs_subscriber.py` | 0: 35 passed |
| pull request head alone (merged onto its merge base) | same | 0: 37 passed |
| `main` tip merged with the pull request | same | 1: 2 failed, 35 passed |

Error in the merged tree: `NameError: name 'orjson' is not defined` at `tests/logging/test_logs_subscriber.py:697` (in
`test_subscriber_backs_off_when_reconnects_keep_dropping`) and `:726` (in
`test_subscriber_backoff_resets_on_new_log_not_on_replayed_log`). Run:
[48831949643](https://github.com/unshDee/premise/actions/runs/48831949643).

## The driver for pairs 4 and 5

A driver the session wrote, not a test of the project. It is the same for both pairs and runs as
`VLLM_TARGET_DEVICE=cpu PYTHONPATH=. python -X faulthandler -c "..."` in each tree:

```python
from vllm.v1.core.block_pool import BlockPool
from vllm.v1.core.kv_cache_utils import BlockHash
pool = BlockPool(num_gpu_blocks=32, enable_caching=True, hash_block_size=16, enable_kv_cache_events=False)
sets = pool.pin_blocks_by_hash([BlockHash(bytes([i]) * 32) for i in range(3)], [0], 16)
pool.publish_pinned_hashes(sets[0])
print('first publish: blocks hold hashes', [b.block_hash is not None for b in sets[0].blocks])
pool.publish_pinned_hashes(sets[0])
print('second publish returned')
```

The arguments are those of B's own test `test_publish_makes_blocks_hittable_and_release_keeps_them_readable`. The
first publish gives the blocks hashes (`[True, True, True]` in every tree that has the method), so the second
publish takes the branch with B's line. The tip merged with A has no `pin_blocks_by_hash` (B adds it), so the driver
stops there with an AttributeError on that name.

## Recipes

Each tree gets a fresh virtual environment made with `uv venv --python <version>`; `setup` and `run` run in the
tree's root with that environment active. The uv cache is shared between the three trees of a run.

| Repository | Python | Setup | Before the command |
|---|---|---|---|
| NousResearch/hermes-agent | 3.14 | `uv sync --frozen --group dev` | |
| BerriAI/litellm | 3.12 | `export CARGO_TARGET_DIR="$RUNNER_TEMP/cargo"; uv sync --frozen --group proxy-dev --extra proxy` (builds the project's Rust extension in each tree) | `LITELLM_LOCAL_MODEL_COST_MAP=True` |
| pydantic/pydantic-ai | 3.12 | `uv sync --frozen --all-extras --all-packages` | |
| vllm-project/vllm | 3.13 | see below | `VLLM_TARGET_DEVICE=cpu PYTHONPATH=.` |

vllm is not built or installed. Setup installs its locked CPU test requirements, the triton-cpu wheel that
`requirements/cpu.txt` names, and an empty package record with version `0.0.0+cpu`, because vllm's platform code
reads its own installed version to decide that Triton's CPU backend counts:

```sh
uv pip install -r requirements/test/cpu.txt --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match \
  && uv pip install --no-deps --reinstall "$(grep -o 'https://github.com/triton-lang/triton-cpu/[^ ]*cp312-abi3[^ ]*[.]whl' requirements/cpu.txt | head -1)" \
  && SP=$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])') \
  && mkdir -p "$SP/vllm-0.0.0+cpu.dist-info" \
  && printf 'Metadata-Version: 2.1\nName: vllm\nVersion: 0.0.0+cpu\n' > "$SP/vllm-0.0.0+cpu.dist-info/METADATA"
```

The runs of pairs 6 and 7 used this setup without the last three lines, and the driver runs of pairs 4 and 5, and
the test run of pair 4, used only the first line. Those tests and the driver do not touch the platform check; the
earlier runs of pairs 2, 3 and 5 did, and every test that ran in them failed with
`RuntimeError: vLLM on x86 CPUs requires Triton (triton-cpu).`, so they were run again with the full setup.
The exact setup and command of every run are in `pairs-run.jsonl`.

## The workflow

[`.github/workflows/pairs-run.yml`](../../.github/workflows/pairs-run.yml), dispatch only, `permissions: contents:
read`, no secrets, 30-minute timeout. It does not check out this repository. It fetches the tip and both pull
request heads (`refs/pull/N/head`) with the full history and without blobs, merges with a throwaway identity, and
fails the job if a commit cannot be fetched or a merge stops. The job ends green whatever the command returns; a
red job means the harness failed. The job summary holds the tree ids, both merge bases, the exit codes and the last
60 lines of each tree's output, and the logs are uploaded as an artifact. Each tree ends with a line
`RESULT tree=<name> setup=<n> exit=<n>`.

The runs of pairs 1, 8, 9, 10 and 13 to 17 used earlier versions of the workflow (commits `493ef79` and `34807b4`),
which fetched a shallow history and deepened it until a merge base was found. On the first run of pair 18 that gave
an older merge base than the real one and false conflicts, so the workflow now fetches the full history. Every
counted run, shallow or not, produced exactly the tree ids recorded in `pairs.jsonl`, so its merges are the
recorded ones.

To repeat a pair (pair 13 here):

    gh workflow run pairs-run.yml -R unshDee/premise -f repo=NousResearch/hermes-agent -f base=32db22ffe37c3bdbe88cf571ccbd68579cbb540d -f a=ed0a7b19056496680b2a5d30378d237d68d13bdb -f b=1c8bb2d94b502889b3f4d1e7a9b5b2aeba194f90 -f a_pr=167723 -f b_pr=168036 -f python=3.14 -f 'setup=uv sync --frozen --group dev' -f 'run=python -m pytest -q -p no:cacheprovider --tb=short -rfE tests/agent/test_tool_call_id_sanitization.py' -f 'label=pair 13 hermes-agent #167723 #168036'

## Limits

- One GitHub-hosted runner (ubuntu-latest, CPU only) and one Python version per repository: 3.14 for hermes-agent,
  3.12 for litellm and pydantic-ai, 3.13 for vllm (its locked CPU test requirements do not resolve on 3.12).
- vllm ran from its source tree with its CPU test requirements, not as a built package. The scheduler and block pool
  code these pairs touch is plain Python; no GPU code ran.
- Pairs 4 and 5 rest on a driver, not on the project's tests, and the line may not be reachable in normal use (above).
- Only the test files that hold B's line, or that B adds next to it, were run; the projects' full suites were not.
- The commits are those recorded in `pairs.jsonl` at 12:41 to 13:14 CET. Heads and tips move; each row holds for the
  commits it names.
- 34 runs were dispatched in all, about 113 minutes of runner time, including runs of earlier versions of the
  workflow and the vllm runs repeated after the setup was fixed. The runs in the table are the ones counted.
