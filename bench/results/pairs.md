# Pairs of open pull requests that merge without a conflict and leave a call that does not work

Measured on 11 December 2026, between 11:25 and 13:40 CET. Premise as scanned: commit `aad6b8b` of this
repository, run under Python 3.14. Run again the same day with the fixes in commit `134660e`; see
[What Premise missed, and what the fixes changed](#what-premise-missed-and-what-the-fixes-changed).

## The question

Take two open pull requests into the same default branch. Pull request A changes a function so that an existing
call may stop binding: it removes or renames a parameter, adds a required one, or removes or renames the
function. Pull request B adds a new call written the old way. Git merges A and B in either order without a
conflict. Does the merged code then hold a call that does not fit?

If it does, each pull request can pass review and CI on its own, and the call fails only in code that has both.
This file counts how often that happens among the open pull requests of eight busy Python repositories. It
also checks what `premise check --from-git` reports for each pair.

## Selection rule

For each repository:

1. List the open, non-draft pull requests into the default branch that were updated on or after
   2026-11-11, most recently updated first, up to 1,000.
2. For each pull request A, compare every function and method it changes between its fork point and its head,
   using `premise.contract.of`. Keep the changes a call can stop binding to: a parameter removed or renamed, a
   new required parameter, a default removed, positional order changed, a parameter made keyword-only,
   `*args` or `**kwargs` removed, or the function removed with no name left bound to it.
3. For each other pull request B, list the calls on lines B adds. A pair (A, B) is a candidate when all three
   hold:
   - a call has the same name as a function A changed;
   - its shape binds to A's old parameters and not to A's new ones, or A removed the function;
   - B's file is A's file, or B's file imports the name, its class or its module from A's module or from a
     package that contains it.
4. Merge in both orders, with `git merge-tree --write-tree` and without `--quiet`: the tip with A and then B,
   and the tip with B and then A. Keep the pairs where both orders are clean.
5. Independent check, which does not use Premise:
   - In the merged tree, resolve B's call by name: the enclosing scopes, imports and aliases, `self` and `cls`
     with the class bases, and module attributes.
   - Bind its arguments to the definition it reaches with `inspect.Signature.bind`.
6. Read the merged code for everything flagged in step 5, every "cannot tell", and every pair Premise flagged.
   A Claude session did this reading; see [Second reading](#second-reading).

The scan imported, installed, built and ran no scanned code. Git ran with hooks off and without submodules. Nothing
was written to GitHub; `gh` was used only to list pull requests and read their state. The pairs were run later, on
GitHub-hosted runners; see [Run in GitHub Actions](#run-in-github-actions).

## A pair counts as real when

- both pull requests are open;
- both merge orders into the current tip are clean;
- in the merged tree, B's added line calls or names the function A changed, and that function, as merged,
  makes the line raise when it runs: TypeError, AttributeError or NameError, established by reading the merged code.

## Per repository

| Repository | Open PRs listed (GitHub's count) | Touch .py | Change a function incompatibly | Candidate pairs | Clean in both orders | Real | False, with reason |
|---|---|---|---|---|---|---|---|
| vllm-project/vllm | 1,000 (4,655) | 940 | 226 | 96 | 12 | 6 | 6: the method is still on the class the call reaches, or on a base class (3); the call reaches another definition of that name (2); the base moved the test directory and the call still resolves (1) |
| BerriAI/litellm | 1,000 (2,092) | 932 | 231 | 152 | 57 | 7 | 50: A changes a method named `get` and B calls `.get` on a dict (28); A changes `BedrockConverseLLM.completion` and B calls `litellm.completion` (21); the call reaches another definition of that name (1) |
| NousResearch/hermes-agent | 1,000 (6,925) | 658 | 130 | 24 | 8 | 6 | 2: the name is imported inside the calling function from another module (1); the module A seemed to remove is still in the merged tree (1) |
| pydantic/pydantic-ai | 448 | 342 | 107 | 24 | 1 | 1 | 0 |
| scikit-learn/scikit-learn | 128 | 117 | 17 | 2 | 0 | 0 | 0 |
| unslothai/unsloth | 337 | 268 | 41 | 1 | 0 | 0 | 0 |
| PrefectHQ/prefect | 60 | 52 | 5 | 0 | 0 | 0 | 0 |
| home-assistant/core | 525, of which 410 read | 388 | 84 | 0 | 0 | 0 | 0 |

That makes 20 real pairs in four repositories. 23 of the 24 pydantic-ai candidates conflict in at least one
order, and 84 of the 96 vllm candidates do: git already reports most of these pairs.

Two of the 20 pairs share one added line: vllm #70499 is stacked on #70491 (same author; #70499's description
says so), and both add the same call. That makes 19 distinct breaks. In 12 of the 20 pairs, B's line is in a
test file that B adds or changes, so what breaks after both merge is that test, not the library code. In the
other 8, B's line is in library code.

## Run in GitHub Actions

The scan and the two readings below did not run the code. Afterwards, on 11 December between 15:46 and 16:20 CET,
a Claude session ran every pair on a GitHub-hosted runner. From the recorded commits the job built three trees
with `git merge` (the tip merged with A, the tip merged with B, the tip merged with both), installed the project in
each and ran one command in each: the test file that holds B's line or that B adds, or for pairs 4 and 5 a driver.
Every tree id matched the one recorded here. Commands, exit codes and every run:
[pairs-run.md](pairs-run.md).

| | Pairs |
|---|---|
| Run | 20 of 20 |
| The tree with both raised the expected error at the recorded line with the project's own tests, and neither single merge raised it | 16 |
| The same, but only with a driver the session wrote, because B's own tests do not reach the line | 2: 4 and 5 (one break) |
| The tree with both raised a TypeError in B's new function, at another line | 1: 9 |
| Could not isolate: the tip merged with B alone already fails | 1: 12 |

No run showed a pair to be false. In pairs 4 and 5 the line may never run in normal use; see pair 4. Each pair
below has a "Run" line with the result and a link to the run.

## Second reading

Each of the 20 rows was read twice, by two separate Claude sessions that I started with different instructions.
The first session ran the scan, found the pairs and classified each one. The second session was given only the
recorded commits in `pairs.jsonl` and asked to try to disprove each row; it did not take the first session's
conclusions as given. Both read the code in the merged tree; neither ran the code or its tests (the run in GitHub Actions came later). I directed both
sessions and did not read all 20 rows myself. For each row the second session:

- redid both merges with `git merge-tree --write-tree` (without `--quiet`): both exit 0 and give the recorded
  tree;
- checked that neither head is an ancestor of the other (`git merge-base --is-ancestor`);
- read the definition and B's line in the merged tree, and B's diff against its fork point, to confirm that B adds
  the line and that the tip does not have it;
- looked for a reason the line still works: another definition, alias, re-export, `__getattr__`, base class,
  `*args`/`**kwargs`, a default, a decorator, a mock or `patch` of that function, a skip marker, `TYPE_CHECKING`;
  none was found;
- read both pull requests again with `gh pr view` at 13:43 CET: all 31 are open, none is a draft, and every head
  is still the recorded commit;
- redid both merges at the default branch tips of 13:50 CET (pydantic-ai `39066b9fe7e9`, vllm `81444e56e051`,
  litellm `4210b86e44f2`, hermes-agent `9c5b38599cd1`): all 20 pairs are still clean in both orders with the same
  tree, and B's line and A's definition are unchanged in the merged tree.

Verdicts: 5 rows hold with no caveat (3, 4, 9, 10, 12). 15 hold with a caveat, given under each row below:
B's line is in a test file (12 rows), A and B are by the same author (rows 1 and 11), the line runs only on an
opt-in setting (row 2), and B is stacked on another B (row 5). No row was found false.

## The real pairs

Each was re-checked at the end:

- The current tip and the current heads were fetched.
- Both pull requests were read with `gh api` (all open).
- Both merge orders were clean and gave the same tree.
- The call still does not fit.

The error given for each row is the message Python raises when the line runs, as read; where the run raised it,
the text is the one the run printed. The "Run" line gives what the run showed. Commits and the merged tree are
also in `pairs.jsonl`; its `second_reading` field holds the second session's verdict (`CONFIRMED`: holds with no
caveat; `WEAKER`: holds, with the caveats listed) and caveats, and its `run_url` and `run_result` fields give
the run in GitHub Actions and its result in a few words. The Premise lines give the exit code of
`premise check --from-git`:

- **A→B**: base = the tip merged with A, checking B's head.
- **B→A**: base = the tip merged with B, checking A's head.

Exit 1 means it reports a call that will break.

| | A→B exit 1 | B→A exit 1 |
|---|---|---|
| Premise as scanned (aad6b8b) | 16 of 20 | 11 of 20 |
| With the fixes of 11 December (134660e) | 20 of 20 | 12 of 20 |

The fixes were written after reading these 20 pairs. So the second row shows that the fixes work on the cases they
were written for; it is not a test on unseen cases. With the fixes, all 20 pairs were run again in both orders.
The false flag of the scan (vllm #72465 with #68642) exits 0 in both orders. See
[What Premise missed, and what the fixes changed](#what-premise-missed-and-what-the-fixes-changed).

"Reached from" lines below are what `premise pairs` prints under a broken call: code B adds that reaches the
broken call through other functions of B's, from the graph's path query (each chain ends at the old version of
A's function). With A merged first, 6 of the 20 pairs
have such code: 10 chains, the longest of four functions, 5 of them in library code and 5 in tests.

Every report with exit 1 on these pairs names A's function and lists B's file or function as written against the
old version. Some of these reports also list other edits of B's that rest on changed code; those were not read
here. For a rename (pairs 2 to 5 and 12), Premise says the old name "was removed".

1. **pydantic/pydantic-ai**: A [#16267](https://github.com/pydantic/pydantic-ai/pull/16267) "Send mid-conversation system prompts to Gemini 4 as `system_input` steps on `GoogleInteractionsModel`"; B [#14712](https://github.com/pydantic/pydantic-ai/pull/14712) "Add `ClaudeAgentModel` to run agents on the user's logged-in Claude account, on any Claude subscription that includes Claude Code"
   - A adds the required keyword-only parameter `system_prompts_before_user_turn` to `_lookalike_note` in pydantic_ai_slim/pydantic_ai/_framing.py.
   - B adds the call at `pydantic_ai_slim/pydantic_ai/_framing.py:652` (line in the merged tree). When the line runs it raises TypeError: _lookalike_note() missing 1 required keyword-only argument: 'system_prompts_before_user_turn'.
   - Caveats: A and B are by the same author, and neither mentions the other. The line is a recursive call that runs only in B's new `ClaudeAgentModel`, when one message part holds a Claude Code tag and a system or data tag. B's own test `test_a_copied_system_reminder_next_to_a_system_tag_gets_one_note` (tests/models/test_claude_agent.py:1507) does that.
   - Run: B's test file fails 1 test with this error at this line. The tip merged with B passes it (81 passed); the tip merged with A does not have the file. [Run 48806737488](https://github.com/unshDee/premise/actions/runs/48806737488).
   - Tip `7ef8b2286a96`, A head `25531449b3ee`, B head `4fc51c3b59e2`, merged tree `53b9cf69266d` (both orders), checked 2026-12-11T12:41:48+0100.
   - Premise as scanned (aad6b8b): A→B exit 0, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.
2. **vllm-project/vllm**: A [#69488](https://github.com/vllm-project/vllm/pull/69488) "(Feature) Batch invariance for the Qwen GatedDeltaNet (GDN_ATTN) layers"; B [#66738](https://github.com/vllm-project/vllm/pull/66738) "(Core)(Scheduler) Add opt-in prefill chunk backoff for steps that would idle"
   - A renames `Scheduler._reserve_prefill_lookahead` to `_clip_prefill_chunk_end` in vllm/v1/core/sched/scheduler.py.
   - B adds the call at `vllm/v1/core/sched/scheduler.py:4160` (line in the merged tree). When the line runs it raises AttributeError: 'Scheduler' object has no attribute '_reserve_prefill_lookahead'. Did you mean: 'num_prefill_lookahead'?
   - Caveat: the line is in `_allocate_with_chunk_backoff`, which runs only with B's opt-in `SchedulerConfig.prefill_chunk_backoff` on, on a step that would schedule nothing, and without async KV loading.
   - Run: B's test file `test_prefill_chunk_backoff.py` fails 2 tests with this error at this line. The tip merged with B passes it (5 passed); the tip merged with A does not have the file. [Run 48810910226](https://github.com/unshDee/premise/actions/runs/48810910226).
   - Tip `9facbe4a4f29`, A head `786bbf044e91`, B head `94f74930a2d1`, merged tree `167fbf56f8e4` (both orders), checked 2026-12-11T12:41:58+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
   - Reached from (A→B, from the graph): `vllm/v1/core/sched/scheduler.py` schedule() → _allocate_with_chunk_backoff() → old _reserve_prefill_lookahead().
3. **vllm-project/vllm**: A [#69488](https://github.com/vllm-project/vllm/pull/69488) "(Feature) Batch invariance for the Qwen GatedDeltaNet (GDN_ATTN) layers"; B [#70112](https://github.com/vllm-project/vllm/pull/70112) "(Core/Scheduler) Fix infinite stall when unchunked MM placeholder span exceeds batch budget (#70029)"
   - A renames `Scheduler._reserve_prefill_lookahead` to `_clip_prefill_chunk_end` in vllm/v1/core/sched/scheduler.py.
   - B adds the call at `vllm/v1/core/sched/scheduler.py:2638`, `vllm/v1/core/sched/scheduler.py:2736`, `vllm/v1/core/sched/scheduler.py:2879`, `vllm/v1/core/sched/scheduler.py:2896` (line in the merged tree). When the line runs it raises AttributeError: 'Scheduler' object has no attribute '_reserve_prefill_lookahead'. Did you mean: 'num_prefill_lookahead'?
   - The line at 2638 is in `_try_schedule_encoder_inputs`, which runs for every request with encoder inputs.
   - Run: `test_scheduler.py -k no_mm_input_chunking` fails 10 tests with this error at line 2638, 5 of them tests the tip already had. The tip merged with A passes 5 and the tip merged with B passes 16. [Run 48810918159](https://github.com/unshDee/premise/actions/runs/48810918159).
   - Tip `9facbe4a4f29`, A head `786bbf044e91`, B head `07404026749c`, merged tree `e37be09c7491` (both orders), checked 2026-12-11T12:42:03+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
4. **vllm-project/vllm**: A [#70785](https://github.com/vllm-project/vllm/pull/70785) "(Bugfix)(Core) Refresh PP prefill estimates after prefix-cache invalidation"; B [#70491](https://github.com/vllm-project/vllm/pull/70491) "(KV Offload) Reserve pool blocks for KV that arrives ahead of its request"
   - A renames `BlockPool._emit_block_removed_events` to `_on_block_hashes_removed` in vllm/v1/core/block_pool.py and updates its three callers.
   - B adds the call at `vllm/v1/core/block_pool.py:879` (line in the merged tree). When the line runs it raises AttributeError: 'BlockPool' object has no attribute '_emit_block_removed_events'. Did you mean: '_build_block_stored_event'?
   - The line is in `BlockPool.publish_pinned_hashes`, which B adds; it runs when a reserved block still holds a cached hash.
   - Run: B's own tests pass on the merged tree (10 passed, 1 xfailed) and do not reach the line. `get_new_blocks`, which hands out the reserved blocks, clears their hashes, and the session found no other way to reach the line, so in normal use it may never run. A driver written for the run publishes the same reservation twice; on the merged tree it raises this error at this line, and on the tip merged with B the second publish returns. [Run 48809107936](https://github.com/unshDee/premise/actions/runs/48809107936).
   - Tip `9facbe4a4f29`, A head `841eec8b6e4a`, B head `44defbe92118`, merged tree `f49c0808e9c9` (both orders), checked 2026-12-11T12:42:07+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
5. **vllm-project/vllm**: A [#70785](https://github.com/vllm-project/vllm/pull/70785) "(Bugfix)(Core) Refresh PP prefill estimates after prefix-cache invalidation"; B [#70499](https://github.com/vllm-project/vllm/pull/70499) "(KV Offload) Act on prefetch hints instead of waiting for the request"
   - A renames `BlockPool._emit_block_removed_events` to `_on_block_hashes_removed` in vllm/v1/core/block_pool.py and updates its three callers.
   - B adds the call at `vllm/v1/core/block_pool.py:867` (line in the merged tree). When the line runs it raises AttributeError: 'BlockPool' object has no attribute '_emit_block_removed_events'. Did you mean: '_build_block_stored_event'?
   - Caveat: #70499 is stacked on #70491, by the same author. Its description says so, and it carries a rebased copy of #70491's first commit, which is why `git merge-base --is-ancestor` is false. The added line is the one from pair 4, so pairs 4 and 5 are one break.
   - Run: as in pair 4. B's own tests pass on the merged tree (15 passed) and do not reach the line; the same driver raises this error at line 867, and on the tip merged with B it returns. [Run 48809534113](https://github.com/unshDee/premise/actions/runs/48809534113).
   - Tip `9facbe4a4f29`, A head `841eec8b6e4a`, B head `67cbe78e29a3`, merged tree `f7978a307f08` (both orders), checked 2026-12-11T12:42:11+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
6. **vllm-project/vllm**: A [#71722](https://github.com/vllm-project/vllm/pull/71722) "(Refactor)(KV Connector)(Mooncake) Unify RankLocalStoreLayout and LayerRangeStoreLayout"; B [#72139](https://github.com/vllm-project/vllm/pull/72139) "(Bugfix)(KV Connector)(Mooncake) Announce residency for boundary Store writes"
   - A replaces `hash_block_size` with the required `store_layout` in `ChunkedTokenDatabase(metadata, chunk_size, store_layout)` (mooncake_store/data.py).
   - B adds the call at `tests/v1/kv_connector/unit/test_mooncake_store_worker.py:1692` (line in the merged tree). When the line runs it raises TypeError: ChunkedTokenDatabase.__init__() got an unexpected keyword argument 'hash_block_size'.
   - Caveat: B's line is in a test. A also removes `set_kv_caches_base_addr` and `set_block_len`, which the same test calls next.
   - Run: the test fails with this error at this line. It passes on the tip merged with B and is not in the tip merged with A. [Run 48810138793](https://github.com/unshDee/premise/actions/runs/48810138793).
   - Tip `9facbe4a4f29`, A head `e27d17f959ff`, B head `a16ec0614b43`, merged tree `6953e3d25fe2` (both orders), checked 2026-12-11T12:42:15+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
7. **vllm-project/vllm**: A [#71722](https://github.com/vllm-project/vllm/pull/71722) "(Refactor)(KV Connector)(Mooncake) Unify RankLocalStoreLayout and LayerRangeStoreLayout"; B [#72111](https://github.com/vllm-project/vllm/pull/72111) "(Bugfix)(KV Connector)(Mooncake) Handle 0-layer PP stages in layer range resolution"
   - A deletes the class `LayerRangeStoreLayout` from vllm/distributed/kv_transfer/kv_connector/v1/mooncake_store/layout.py.
   - B adds the call at `tests/v1/kv_connector/unit/test_mooncake_store_worker.py:3768`, `tests/v1/kv_connector/unit/test_mooncake_store_worker.py:3769` (line in the merged tree). When the line runs it raises NameError: name 'LayerRangeStoreLayout' is not defined (B uses it as a value in a parametrize list, not a call).
   - Caveat: B's line is in a test. The list is evaluated when the module is imported, so pytest cannot collect any test in that file.
   - Run: collecting the file fails with this error at line 3768. The tip merged with A collects 290 tests and the tip merged with B 300. [Run 48810146672](https://github.com/unshDee/premise/actions/runs/48810146672).
   - Tip `9facbe4a4f29`, A head `e27d17f959ff`, B head `d7ef1b4bb644`, merged tree `0f471259e840` (both orders), checked 2026-12-11T12:42:20+0100.
   - Premise as scanned (aad6b8b): A→B exit 0, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.
8. **BerriAI/litellm**: A [#54176](https://github.com/BerriAI/litellm/pull/54176) "fix(bedrock): drop safeguards under drop_params where Bedrock rejects them"; B [#57243](https://github.com/BerriAI/litellm/pull/57243) "fix(github_copilot): return False from supports_safeguards so proxy classifies"
   - A adds the required parameter `kwargs` to `_proxy_classifies` in litellm/llms/anthropic/messages/native/handler.py.
   - B adds the call at `tests/unit/llms/github_copilot/messages/test_github_copilot_messages_transformation.py:843` (line in the merged tree). When the line runs it raises TypeError: _proxy_classifies() missing 1 required positional argument: 'kwargs'.
   - Caveat: B's line is in a test.
   - Run: 1 test fails with this error at this line. Both single merges pass the file (59 and 61 passed). [Run 48806743912](https://github.com/unshDee/premise/actions/runs/48806743912).
   - Tip `9dd5f0470259`, A head `16a7ed9c62ed`, B head `390dd574cc10`, merged tree `3aab05e872f7` (both orders), checked 2026-12-11T12:42:24+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
9. **BerriAI/litellm**: A [#57157](https://github.com/BerriAI/litellm/pull/57157) "fix(proxy): answer a mid-stream refusal of a Bedrock /v1/messages stream at once and keep a retried fallback's partial in budgets"; B [#57252](https://github.com/BerriAI/litellm/pull/57252) "fix(guardrails): trigger failure callbacks and spend logging when Model Armor blocks a streamed response"
   - A makes `ProxyLogging._bill_refused_stream` take (request_data, served_chunks, unlogged_billing) and not async (litellm/proxy/utils.py).
   - B adds the call at `litellm/proxy/utils.py:6416` (line in the merged tree). As read, when the line runs it raises TypeError: ProxyLogging._bill_refused_stream() takes 3 positional arguments but 4 were given. The run did not reach this line; see "Run" below.
   - The line is in B's new `ProxyLogging._handle_in_band_stream_refusal`, which runs when a post-call guardrail refuses a stream in band.
   - Run: 3 tests fail. One raises TypeError: ProxyLogging._refuse_unparked_stream() missing 1 required positional argument: 'provider_stream' at `litellm/proxy/utils.py:6410`, in the same new function, before line 6416 is reached: A also turned `_refuse_unparked_stream` into an instance method, and B calls it on the class. The other 2 fail with another TypeError at line 6396 and were not read further. Both single merges pass the file (246 and 249 passed). Line 6416 did not run, so the error given for it above is as read [Run 48807051077](https://github.com/unshDee/premise/actions/runs/48807051077).
   - Tip `9dd5f0470259`, A head `356ce1aea2ee`, B head `f11604031e40`, merged tree `c9c1489deb28` (both orders), checked 2026-12-11T12:42:30+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
   - Reached from (A→B, from the graph): `litellm/proxy/utils.py` async_post_call_streaming_iterator_hook() → _handle_in_band_stream_refusal() → old _bill_refused_stream().
10. **BerriAI/litellm**: A [#56127](https://github.com/BerriAI/litellm/pull/56127) "fix(proxy): bill the provider usage on a stream a post_call guardrail blocks mid-stream"; B [#57252](https://github.com/BerriAI/litellm/pull/57252) "fix(guardrails): trigger failure callbacks and spend logging when Model Armor blocks a streamed response"
   - A makes `ProxyLogging._bill_refused_stream` take (request_data, bill, fail_request) (litellm/proxy/utils.py).
   - B adds the call at `litellm/proxy/utils.py:6370` (line in the merged tree). When the line runs it raises TypeError: ProxyLogging._bill_refused_stream() takes 3 positional arguments but 4 were given.
   - The line is in B's new `ProxyLogging._handle_in_band_stream_refusal`, as in pair 9.
   - Run: 2 tests fail with this error at this line. Both single merges pass the file (246 and 249 passed). [Run 48807239632](https://github.com/unshDee/premise/actions/runs/48807239632).
   - Tip `9dd5f0470259`, A head `159a12e6c1f0`, B head `f11604031e40`, merged tree `768fbfc84ff7` (both orders), checked 2026-12-11T12:42:35+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
   - Reached from (A→B, from the graph): `litellm/proxy/utils.py` async_post_call_streaming_iterator_hook() → _handle_in_band_stream_refusal() → old _bill_refused_stream().
11. **BerriAI/litellm**: A [#57912](https://github.com/BerriAI/litellm/pull/57912) "fix(bedrock): call the model path region for a plain model_id on chat and embeddings"; B [#55812](https://github.com/BerriAI/litellm/pull/55812) "fix(bedrock): scope converse tool name mapping to each request"
   - A deletes the test helper `_converse_event_frame` from tests/unit/llms/bedrock/chat/test_invoke_handler.py.
   - B adds the call at `tests/unit/llms/bedrock/chat/test_invoke_handler.py:2878` (line in the merged tree). When the line runs it raises NameError: name '_converse_event_frame' is not defined.
   - Caveats: A and B are by the same author, and neither mentions the other. B's line is in a test helper; the NameError is raised inside an httpx mock transport for the `converse` route, so the test fails with whatever error litellm wraps it in.
   - Run: 5 tests fail. The NameError is raised at this line, inside the mock transport, so 4 of them report it wrapped in a litellm error. Both single merges pass the file (149 and 158 passed). [Run 48808102813](https://github.com/unshDee/premise/actions/runs/48808102813).
   - Tip `9dd5f0470259`, A head `57f4bcbfd96d`, B head `3b67753d6133`, merged tree `705899008b7e` (both orders), checked 2026-12-11T12:42:43+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
12. **BerriAI/litellm**: A [#54374](https://github.com/BerriAI/litellm/pull/54374) "fix(proxy)!: list videos with the caller's deployment key for its provider"; B [#56102](https://github.com/BerriAI/litellm/pull/56102) "fix(watsonx)!: route pass-through to the deployment matching the request and enforce key models and tags"
   - A renames `_caller_routing_kwargs` to `caller_routing_kwargs` in litellm/proxy/proxy_server.py.
   - B adds the call at `litellm/proxy/proxy_server.py:17000` (line in the merged tree). When the line runs it raises NameError: name '_caller_routing_kwargs' is not defined.
   - The line is in B's new `caller_tags_allow_deployment`, which runs for every watsonx pass-through request that matches a deployment.
   - Run: could not isolate. The tree with both raises this error at this line in 36 tests, but the tip merged with B alone already fails 36 tests with another NameError: the tip renamed `_routable_count_deployments` after B forked, and B's new function still calls the old name. The tip merged with A passes (10 passed). Not counted as proof. [Run 48808107956](https://github.com/unshDee/premise/actions/runs/48808107956).
   - Tip `9dd5f0470259`, A head `1921bb091a9a`, B head `2ef3c216b786`, merged tree `a8d9b55d20ca` (both orders), checked 2026-12-11T12:42:48+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
   - Reached from (A→B, from the graph): `litellm/proxy/pass_through_endpoints/llm_passthrough_endpoints.py` _watsonx_pass_through_auth() → caller_tags_allow_deployment() → old _caller_routing_kwargs(); `litellm/proxy/pass_through_endpoints/llm_passthrough_endpoints.py` watsonx_proxy_route() → _watsonx_pass_through_auth() → caller_tags_allow_deployment() → old _caller_routing_kwargs().
13. **NousResearch/hermes-agent**: A [#167723](https://github.com/NousResearch/hermes-agent/pull/167723) "fix(agent): fix 5 live dead-probe bugs and add blindfold-wiring AST ratchets (BW-0)"; B [#168036](https://github.com/NousResearch/hermes-agent/pull/168036) "fix(agent): sanitize non-conforming tool-call ids in replayed history"
   - A removes the keyword parameters `moa_config` and `original_user_message` from `assemble_api_request` (agent/turn_request_assembly.py), and `moa_config` from `build_api_messages` (agent/turn_context.py).
   - B adds the call at `tests/agent/test_tool_call_id_sanitization.py:302` (line in the merged tree). When the line runs it raises TypeError: assemble_api_request() got an unexpected keyword argument 'moa_config'.
   - Caveat: B's line is in a test.
   - Run: 1 test fails with this error at this line. The tip merged with B passes it (10 passed); the tip merged with A does not have the file. [Run 48806708807](https://github.com/unshDee/premise/actions/runs/48806708807).
   - Tip `32db22ffe37c`, A head `ed0a7b190564`, B head `1c8bb2d94b50`, merged tree `df13ca641946` (both orders), checked 2026-12-11T12:42:55+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 1; with the fixes (134660e): A→B exit 1, B→A exit 1.
14. **NousResearch/hermes-agent**: A [#167723](https://github.com/NousResearch/hermes-agent/pull/167723) "fix(agent): fix 5 live dead-probe bugs and add blindfold-wiring AST ratchets (BW-0)"; B [#139966](https://github.com/NousResearch/hermes-agent/pull/139966) "fix(fallback): skip fallbacks too small for the assembled request"
   - A removes the keyword parameters `moa_config` and `original_user_message` from `assemble_api_request` (agent/turn_request_assembly.py), and `moa_config` from `build_api_messages` (agent/turn_context.py).
   - B adds the call at `tests/agent/test_fallback_context_capacity.py:90` (line in the merged tree). When the line runs it raises TypeError: assemble_api_request() got an unexpected keyword argument 'moa_config'.
   - Caveat: B's line is in a test.
   - Run: 1 test fails with this error at this line. The tip merged with B passes it (2 passed); the tip merged with A does not have the file. [Run 48806716549](https://github.com/unshDee/premise/actions/runs/48806716549).
   - Tip `32db22ffe37c`, A head `ed0a7b190564`, B head `a9a64b939582`, merged tree `8f4644148da2` (both orders), checked 2026-12-11T12:43:00+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.
15. **NousResearch/hermes-agent**: A [#167723](https://github.com/NousResearch/hermes-agent/pull/167723) "fix(agent): fix 5 live dead-probe bugs and add blindfold-wiring AST ratchets (BW-0)"; B [#167999](https://github.com/NousResearch/hermes-agent/pull/167999) "feat(gateway): per-message client_origin so the agent knows which surface sent each message"
   - A removes the keyword parameters `moa_config` and `original_user_message` from `assemble_api_request` (agent/turn_request_assembly.py), and `moa_config` from `build_api_messages` (agent/turn_context.py).
   - B adds the call at `tests/agent/test_client_origin.py:294`, `tests/agent/test_client_origin.py:334` (line in the merged tree). When the line runs it raises TypeError: build_api_messages() got an unexpected keyword argument 'moa_config'.
   - Caveat: B's line is in a test.
   - Run: 2 tests fail with this error, at line 294 for the first. The tip merged with B passes the file (16 passed); the tip merged with A does not have the file. [Run 48806984623](https://github.com/unshDee/premise/actions/runs/48806984623).
   - Tip `32db22ffe37c`, A head `ed0a7b190564`, B head `1e68da0c6930`, merged tree `56125651152b` (both orders), checked 2026-12-11T12:43:04+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.
16. **NousResearch/hermes-agent**: A [#167723](https://github.com/NousResearch/hermes-agent/pull/167723) "fix(agent): fix 5 live dead-probe bugs and add blindfold-wiring AST ratchets (BW-0)"; B [#167475](https://github.com/NousResearch/hermes-agent/pull/167475) "fix(agent): opt-in current-turn scope for reasoning replay (#166205)"
   - A removes the keyword parameters `moa_config` and `original_user_message` from `assemble_api_request` (agent/turn_request_assembly.py), and `moa_config` from `build_api_messages` (agent/turn_context.py).
   - B adds the call at `tests/agent/test_reasoning_replay_scope.py:70`, `tests/agent/test_reasoning_replay_scope.py:113`, `tests/agent/test_reasoning_replay_scope.py:145` (line in the merged tree). When the line runs it raises TypeError: build_api_messages() got an unexpected keyword argument 'moa_config'.
   - Caveat: B's line is in a test.
   - Run: 5 tests fail with this error, at line 113 for the first listed. The tip merged with B passes the file (7 passed); the tip merged with A does not have the file. [Run 48806731282](https://github.com/unshDee/premise/actions/runs/48806731282).
   - Tip `32db22ffe37c`, A head `ed0a7b190564`, B head `1e147db36684`, merged tree `ecdd0f1b8cbc` (both orders), checked 2026-12-11T12:43:09+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.
   - Reached from (A→B, from the graph): `tests/agent/test_reasoning_replay_scope.py` test_default_scope_all_replays_every_turn() → _wire() → old build_api_messages(); `tests/agent/test_reasoning_replay_scope.py` test_current_turn_scope_strips_prior_turns_only() → _wire() → old build_api_messages(); `tests/agent/test_reasoning_replay_scope.py` test_current_turn_scope_never_mutates_history() → _wire() → old build_api_messages().
17. **NousResearch/hermes-agent**: A [#167723](https://github.com/NousResearch/hermes-agent/pull/167723) "fix(agent): fix 5 live dead-probe bugs and add blindfold-wiring AST ratchets (BW-0)"; B [#62508](https://github.com/NousResearch/hermes-agent/pull/62508) "feat(agent): add cross-surface message timestamps"
   - A removes the keyword parameters `moa_config` and `original_user_message` from `assemble_api_request` (agent/turn_request_assembly.py), and `moa_config` from `build_api_messages` (agent/turn_context.py).
   - B adds the call at `tests/gateway/test_timestamp_sidecar_replay.py:222` (line in the merged tree). When the line runs it raises TypeError: build_api_messages() got an unexpected keyword argument 'moa_config'.
   - Caveat: B's line is in a test.
   - Run: 1 test fails with this error at this line. Both single merges pass the file (12 and 16 passed). [Run 48807040061](https://github.com/unshDee/premise/actions/runs/48807040061).
   - Tip `32db22ffe37c`, A head `ed0a7b190564`, B head `0c998bbf295d`, merged tree `d69dc090ab82` (both orders), checked 2026-12-11T12:43:15+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.
18. **NousResearch/hermes-agent**: A [#88388](https://github.com/NousResearch/hermes-agent/pull/88388) "fix(compaction): prune-before-noop, re-arm preflight on growth, summarizer sees pruned bodies"; B [#145827](https://github.com/NousResearch/hermes-agent/pull/145827) "feat(hooks): observe HTTP attempts and auxiliary stream terminals"
   - A adds the required keyword-only parameter `_preflight_blocked_at_tokens` to `check_api_response` in agent/turn_response_check.py.
   - B adds the call at `tests/agent/test_request_terminal_events.py:166`, `tests/agent/test_response_terminal_preservation.py:14` (line in the merged tree). When the line runs it raises TypeError: check_api_response() missing 1 required keyword-only argument: '_preflight_blocked_at_tokens'.
   - Caveat: B's lines are in two test files that B adds.
   - Run: 4 tests fail with this error, at `tests/agent/test_request_terminal_events.py:166` for the first. The tip merged with B passes both files (9 passed); the tip merged with A does not have them. [Run 48808004166](https://github.com/unshDee/premise/actions/runs/48808004166).
   - Tip `32db22ffe37c`, A head `c815649a80df`, B head `3a400d7dfa71`, merged tree `bc3324dffa94` (both orders), checked 2026-12-11T12:43:20+0100.
   - Premise as scanned (aad6b8b): A→B exit 1, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.
   - Reached from (A→B, from the graph): `tests/agent/test_response_terminal_preservation.py` test_length_response_is_observed_before_recovery() → _check() → old check_api_response(); `tests/agent/test_response_terminal_preservation.py` test_length_hook_defers_payload_work_until_subscribed() → _check() → old check_api_response().
19. **BerriAI/litellm**: A [#50719](https://github.com/BerriAI/litellm/pull/50719) "fix(responses): store each WebSocket turn's own request on its spend row"; B [#45907](https://github.com/BerriAI/litellm/pull/45907) "fix(proxy): reconcile budget reservations when no database logger"
   - A adds the required parameter `request_body` to `ResponsesWebSocketStreaming._start_turn` (litellm/responses/streaming_iterator.py).
   - B adds the call at `tests/unit/proxy/hooks/test_budget_reservation_reconcile_logger.py:499` (line in the merged tree). When the line runs it raises TypeError: ResponsesWebSocketStreaming._start_turn() missing 1 required positional argument: 'request_body'.
   - Caveat: B's line is in a test.
   - Run: 1 test fails with this error at this line. The tip merged with B passes the file (41 passed); the tip merged with A does not have the file. [Run 48808113077](https://github.com/unshDee/premise/actions/runs/48808113077).
   - Tip `4210b86e44f2`, A head `8d2e63c68317`, B head `8e2452cd334a`, merged tree `4256879b2604` (both orders), checked 2026-12-11T13:13:47+0100.
   - Premise as scanned (aad6b8b): A→B exit 0, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 1.
20. **BerriAI/litellm**: A [#50719](https://github.com/BerriAI/litellm/pull/50719) "fix(responses): store each WebSocket turn's own request on its spend row"; B [#50223](https://github.com/BerriAI/litellm/pull/50223) "fix(guardrails): run one deployment per request for load-balanced guardrails"
   - A adds the required parameter `request_body` to `Logging.copy_for_new_call` (litellm/litellm_core_utils/litellm_logging.py).
   - B adds the call at `tests/unit/litellm_core_utils/test_litellm_logging.py:4934` (line in the merged tree). When the line runs it raises TypeError: Logging.copy_for_new_call() missing 1 required positional argument: 'request_body'.
   - Caveat: B's line is in a test.
   - Run: 1 test fails with this error at this line. Both single merges pass the file (1316 and 1318 passed). [Run 48809581097](https://github.com/unshDee/premise/actions/runs/48809581097).
   - Tip `4210b86e44f2`, A head `8d2e63c68317`, B head `e47b2ee7a169`, merged tree `4484d7f40d49` (both orders), checked 2026-12-11T13:13:53+0100.
   - Premise as scanned (aad6b8b): A→B exit 0, B→A exit 0; with the fixes (134660e): A→B exit 1, B→A exit 0.

Notes on single pairs:

- vllm #70785 with #70491 and with #70499: #70499 is stacked on #70491 by the same author, and both add the same
  call to `_emit_block_removed_events` (merged block_pool.py:879 and :867). The branches are not ancestors of each
  other because #70499 carries a rebased copy of #70491's commit. They are listed as two pairs and count as one
  break.
- litellm #57157 and #56127 with #57252: the two A branches are not ancestors of each other. Each changes
  `_bill_refused_stream` in a different way, and the 4-argument call from #57252 fits neither. In the run of pair 9,
  B's function raised a TypeError at an earlier line before reaching that call.
- hermes-agent #167723: five other open pull requests add tests that pass `moa_config=None` to the functions it
  changes.

## What Premise missed, and what the fixes changed

As scanned (Premise at aad6b8b, Python 3.14), it missed four pairs in both orders and five more with B merged
first, and it raised one false flag:

1. **pydantic-ai #16267 with #14712, exit 0 in both directions.** B adds a recursive call inside the function A
   changes. Premise saw the change, then graded the merge as "fits the new version in git's merge". The
   grading of the branch's own edit to a function assumed that edit calls nothing, so the recursive call was
   never graded. Fixed in 8b83fcf (fix 1 below).
2. **vllm #71722 with #72111, exit 0 in both directions.** B uses the removed class `LayerRangeStoreLayout` as a
   value in a `pytest.mark.parametrize` list, not as a call. Premise links code only through calls, so the
   removal is never matched to B's line. The independent check misses it for the same reason. Fixed in 134660e
   with A merged first (fix 3).
3. **litellm #50719 with #45907 and with #50223, exit 0 in both directions.** B calls the changed method on a
   local variable (`streaming: Final = ResponsesWebSocketStreaming(...)`, then `streaming._start_turn(...)`; the
   same for `connection: Final = LitellmLogging(...)` and `connection.copy_for_new_call(...)`). The recorder
   bound the variable to the annotation `Final`, not to the class, so the method was not resolved. Fixed in
   134660e (fix 4).
4. **B→A only: hermes-agent #167723 with #139966, #167999, #167475 and #62508, and #88388 with #145827, exit 0.**
   In each of these, the base (the tip merged with B) also changed the same function's body since A's fork, in
   lines that do not conflict (`assemble_api_request`, `build_api_messages`, `check_api_response`). Premise's
   search for callers the base gained skips a function both sides changed (a documented limit in
   `check.breaks`). It reports instead that A's edits rest on a function the base changed and that "the calls
   still fit". A→B finds every one of these pairs. Not fixed.

False flag: **vllm #72465 with #68642, exit 1.** Since B's fork, main moved `tests/entrypoints/rl/` to
`tests/entrypoints/e2e/rl/` and updated the test file's import of its conftest helpers. Git's merge puts B's
edits in the moved file, where the helpers resolve. Premise read every function of a moved file called from
another file as removed, so it reported `gen`, `server`, `ok` and `health` as removed. Fixed in 8b83fcf (fix 2).
With the fixes it exits 0 in both orders.

With the fixes of 134660e, `premise check` exits 1 on 20 of 20 with A merged first and on 12 of 20 with B merged
first. These fixes were written after reading these pairs, so the counts show that the fixes work on the cases
they were written for, not how the check does on unseen cases. Still missed with B merged first (8):

- the five hermes-agent pairs of item 4 (both sides changed the function);
- vllm #71722 with #72111: in that order the line that uses the removed class is on the base, and the check of
  fix 3 reads only the lines the checked branch adds;
- pydantic-ai #16267 with #14712 (the base also changed that function, see fix 1) and litellm #50719 with
  #50223 (not analysed).

## Fixes

Each fix comes with a case in `bench/checks.py` that fails before the fix and passes after it.

In 8b83fcf:

1. **Recursive call (pydantic-ai #16267 with #14712).** A finding whose edit is to the function itself now
   counts the edit's own new version as a caller when it calls itself. `regrade()` grades those calls in git's
   merge instead of returning "touched". The case "recursive-call": main adds a required
   keyword-only parameter, and b adds a recursive call without it.
   - Before: exit 0, no finding. After: exit 1, `framing.py#note` broken.
   - On the pair: A→B goes from exit 0 to exit 1. The report then says `_lookalike_note() ... now requires
     system_prompts_before_user_turn`, names `_framing.py`, and says to merge the base and update the code
     listed. B→A stays 0: the base (the tip merged with B) also changed that function, the same limit as
     item 4 above.
2. **Moved directory (vllm #72465 with #68642).** When the base moved the file that defines the function, and
   the merged caller file imports from the new module path, `regrade()` reads the function at its new path.
   Before, it counted it as removed. A new file that still imports the old path stays flagged (the
   case "renamed-module" in `bench/checks.py`). The case "moved-conftest": main moves `tests/rl` to `tests/e2e/rl`
   and updates the import, and b adds a test calling a conftest helper.
   - Before: exit 1, `tests/rl/conftest.py#gen` broken. After: exit 0.

In 134660e:

3. **A name the merged file no longer defines or imports (vllm #71722 with #72111).** A module-level name that
   the branch's added lines read, that the branch's version of the file defines or imports at its top level, and
   that the merged file no longer defines or imports anywhere, is reported as broken: the line raises NameError
   when it runs. This is read from the files, not from the graph, and only when the base changed that file. A
   file with a star import, a module `__getattr__`, or a call to `globals()` or `exec()` is skipped.
   - On the pair: A→B goes from exit 0 to exit 1 (`LayerRangeStoreLayout` is no longer defined or imported in
     `tests/v1/kv_connector/unit/test_mooncake_store_worker.py`). It also reports `_converse_event_frame` on
     litellm #57912 with #55812, which already exited 1.
4. **`x: Final = Cls(...)` (litellm #50719 with #45907 and with #50223).** The recorder now binds `x` to the class
   the call names when the annotation is `Final` or a string, so a method called on `x` is resolved and graded.
   - On the pairs: A→B goes from exit 0 to exit 1 on both; B→A goes from 0 to 1 with #45907 and stays 0 with
     #50223.
5. **A function gone from the merged file is looked for again.** Before calling a function or method removed,
   `regrade()` resolves the merged callers' calls again, from their own imports, the way the recorder does (a
   renamed class; a file split into several with the import changed). When they reach exactly one function of
   that name, the calls are graded against it. Fix 4 had raised a flag in B→A of both #50719 pairs:
   `_RefusedTurns.failure_hook_data` reported removed, where A renamed the class to `_FailedTurns` and the merged
   caller reaches `_FailedTurns.failure_hook_data`, which fits. With this fix it is not reported.
6. **Module code longer than the recorder keeps.** The recorder keeps 8,000 characters of a class or of top-level
   code. A removed name is now graded broken only when the merged caller file still calls it, so module code cut
   at that length no longer leaves a removed name broken when the merged module does not use it.

With all six, `uv run python bench/checks.py` passes, and `bench/pairs_check.py` has a case for "Reached from".

## Candidate pairs read as not real

The 58 candidate pairs that are clean in both orders and that the first reading classed as not real (the "False"
column above) were run again with A merged first. With the fixes (134660e), 56 exit 0 and 2 exit 1:

- **hermes-agent #167723 with #82578**: B imports a function A deletes, inside a `try/except Exception` that
  catches the ImportError, so nothing fails. A false flag.
- **hermes-agent #62508 with #167484**: a real break the first reading missed. A moves
  `gateway/message_timestamps.py` to `agent/message_timestamps.py`, and B adds an import from the old path. The
  table above counts it as false ("the module A seemed to remove is still in the merged tree"); a run on a GitHub
  runner gives the ModuleNotFoundError with both merged and passes with each alone
  ([pairs-run.md](pairs-run.md#one-more-pair-found-by-the-check)). It is not added to the 20, which stay as
  selected.

Before these fixes Premise flagged 7 of the 58: the vllm #72465 flag the scan found, and 6 rows that exit 1 at
bf185b0, the commit before 134660e (the two above, litellm #50495 with #46730, #57395 and #51413, and litellm
#57394 with #57961).

## One open pull request against its default branch

With the fixes, `premise check --from-git` was also run on 271 open pull requests of these repositories, each
against its default branch at the recorded commits (the same 271 as in [binds-agree.md](binds-agree.md)): 270
exit 0 and 1 exits 1. That one is a real break. In PrefectHQ/prefect
[#24160](https://github.com/PrefectHQ/prefect/pull/24160), still open with the same head, `main` removed
`import orjson` from `tests/logging/test_logs_subscriber.py`, and the pull request adds two tests that call
`orjson.dumps`. Git merges them without a conflict, and the merged file uses `orjson` with no import. On a GitHub
runner, `main` alone passes the file (35 passed), the pull request alone passes (37 passed), and merged, 2 tests
fail with `NameError: name 'orjson' is not defined` at `tests/logging/test_logs_subscriber.py:697` and `:726`
([pairs-run.md](pairs-run.md#an-open-pull-request-against-the-default-branch)). This is fix 3 finding a break in a
repository whose pull requests were not used to write it.

## Limits

- Only the first 1,000 open pull requests by last update were read in vllm (of 4,655), litellm (of 2,092) and
  hermes-agent (of 6,925).
- home-assistant: 410 of the 525 listed pull requests were read. Rows 411 to 525 were not.
- Under Python 3.12, `ast` cannot parse 468 of home-assistant's 21,178 files, which use 3.14 syntax. The scan
  ran under 3.14.
- Candidates need a call whose shape binds to A's old parameters. A use as a value (vllm #71722 with #72111) is found
  only when A removes the name. A call through `*args` or `**kwargs` is not judged.
- Resolution is by name and import, not by type. A method called on a local variable or on a returned object
  is "cannot tell" and was read in the merged code: two of the 7 litellm pairs (#50719) were found that way. The 50 false
  litellm rows were sorted by what the call is (`.get` on a dict, `litellm.completion`). Each call text was read;
  not every receiver was traced.
- Heads and tips move. Each row is true for the commits it names. The re-check of the earlier pairs ran
  between 12:41 and 12:43 CET; the litellm #50719 pairs and the vllm false flag were re-checked at 13:14. The
  second session read the state of all 31 pull requests at 13:43; no head had moved.
- The scan and the readings did not run the merged trees. They were run afterwards in GitHub Actions, one command
  per tree, on one CPU-only runner and one Python version per repository; pairs 4 and 5 rest on a driver. See
  [Run in GitHub Actions](#run-in-github-actions) and the limits in [pairs-run.md](pairs-run.md#limits).
- The fixes of 134660e were written after reading these pairs, so 20 of 20 and 12 of 20 are not a test on unseen
  cases. With B merged first, a function both sides changed is still skipped, and a name the merged file no longer
  defines is found only when the branch checked adds the line that uses it (with A merged first here). An import of a removed name inside `try/except` is still flagged
  (hermes-agent #167723 with #82578).
- CI status at re-check time is in `pairs.jsonl` (`A_checks`, `B_checks`). It was not used to select pairs.

## Re-run

[`bench/pairs.py`](../pairs.py) runs the selection, both merges, the independent check and `premise check` in the
A→B direction on one repository. It needs git 2.38 or newer, the `gh` CLI signed in and network access. It
writes only under `bench/run/pairs/` (git-ignored), never runs the scanned code and never writes to GitHub.
From the root of a clone, after `uv sync --python 3.14` (under 3.12, files with 3.14 syntax are skipped and
counted in the output):

    uv run python bench/pairs.py pydantic/pydantic-ai --days 30 --limit 1000

To scan another repository:

    uv run premise pairs owner/repo [--days 30] [--limit 1000] [--out DIR] [--json]

It prints the pairs and keeps its clone in the system temp directory. `bench/pairs.py` wraps the same scan, and
`uv run python bench/pairs.py owner/repo [--days 30] [--limit 1000] [--out DIR] [--no-premise]` still works and
writes the same files as before. The script writes `pairs.md` and `rows.jsonl` with every candidate pair, both merge results, the independent
check and Premise's exit code. Read the merged code for each "does not fit" and each "cannot tell" before counting it.
The B→A runs, the second reading and the re-checks above were run one command at a time by the two Claude
sessions, with the same commands. Heads move, so a
later run lists other pairs.
