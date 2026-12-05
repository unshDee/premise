# Sixteen agents from one base commit

Written by `bench/parallel.py` from `bench/results/parallel.json`. The rule is in the
script's docstring, committed in 2792f4b before any agent ran; the agents ran
from 14c06a7.

Repository: [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent), named with `--repo`, one of the five in `frequency.json`.
Base: [73e6ddea81](https://github.com/NousResearch/hermes-agent/commit/73e6ddea81f8cda6f1dc6fd1cafb88bdce27836b), the last commit on `main` before 2026-11-12T00:00:00Z.
Package: `hermes_cli/`. PRs looked at in merge order: 445, kept 16.

| Repository | Checkout at its base (MB) | Files |
| --- | --- | --- |
| vllm-project/vllm | 151 | 9201 |
| unslothai/unsloth | 189 | 10689 |
| home-assistant/core | 228 | 30483 |
| NousResearch/hermes-agent | 251 | 24576 |
| BerriAI/litellm | 267 | 15672 |

## Agents

| Branch | Task | Lines in the real PR | Cost | Turns | Result | Files changed |
| --- | --- | --- | --- | --- | --- | --- |
| t1 | [#154131](https://github.com/NousResearch/hermes-agent/pull/154131) fix(cli): a lost terminal detaches the gateway session instead of stopping its subagents | 115 | $0.12 | 15 | changed code | 3 |
| t2 | [#149873](https://github.com/NousResearch/hermes-agent/pull/149873) fix(local-models): tolerate missing GGUF files and broken symlinks | 154 | $0.08 | 7 | changed code | 2 |
| t3 | [#153447](https://github.com/NousResearch/hermes-agent/pull/153447) fix(cron): satellite cron output reaches a user_id-routed Telegram DM and ${VAR} .env targets resolve (#146336, #137080) | 214 | $0.13 | 11 | changed code | 2 |
| t4 | [#153575](https://github.com/NousResearch/hermes-agent/pull/153575) fix(gateway): the restart watcher's respawn sheds the systemd unit's markers | 177 | $0.21 | 22 | changed code | 5 |
| t5 | [#154374](https://github.com/NousResearch/hermes-agent/pull/154374) fix(profiles): verify gateway create outcomes and local wrapper ownership | 144 | $0.19 | 18 | changed code | 1 |
| t6 | [#154137](https://github.com/NousResearch/hermes-agent/pull/154137) fix(dashboard): reduce /api/status diagnostics to codes for unverified callers | 191 | $0.18 | 15 | changed code | 1 |
| t7 | [#154136](https://github.com/NousResearch/hermes-agent/pull/154136) fix(dashboard): refuse managed-file writes to credential files | 129 | $0.21 | 26 | changed code | 3 |
| t8 | [#148155](https://github.com/NousResearch/hermes-agent/pull/148155) fix(local-runtime): fall back to f16 KV cache when head dims block q8_0 | 105 | $0.09 | 11 | changed code | 2 |
| t9 | [#154523](https://github.com/NousResearch/hermes-agent/pull/154523) fix(update): retain all owed reasons and report partial sibling migrations accurately | 109 | $0.09 | 7 | no change | 0 |
| t10 | [#154531](https://github.com/NousResearch/hermes-agent/pull/154531) fix(config): warn once when flattening discards nested model settings | 233 | $0.20 | 23 | changed code | 2 |
| t11 | [#152653](https://github.com/NousResearch/hermes-agent/pull/152653) fix(cli): align foreground and delegation budgets with shared defaults | 208 | $0.23 | 31 | changed code | 8 |
| t12 | [#154366](https://github.com/NousResearch/hermes-agent/pull/154366) fix(profiles): --clone-all keeps relatively symlinked config files | 87 | $0.06 | 6 | changed code | 1 |
| t13 | [#154632](https://github.com/NousResearch/hermes-agent/pull/154632) feat(gemini): Gemini 4 Hydrogen with xhigh thinking, and fix unsigned tool-call replay on Interactions | 108 | $0.18 | 14 | changed code | 6 |
| t14 | [#154640](https://github.com/NousResearch/hermes-agent/pull/154640) fix(local-models): send Qwen3.8 a reasoning effort its template accepts | 160 | $0.37 | 30 | changed code | 7 |
| t15 | [#154325](https://github.com/NousResearch/hermes-agent/pull/154325) fix(bundles): ship and serve a prebuilt Webapp in every desktop bundle | 215 | $0.23 | 14 | changed code | 6 |
| t16 | [#151972](https://github.com/NousResearch/hermes-agent/pull/151972) fix(webapp): a browser is shown a page, not raw JSON, when the bundle cannot be served | 95 | $0.13 | 14 | changed code | 2 |

Total cost: $2.73.

## Pairs

120 pairs: clean, calls a changed function 1, unrelated 119.
Premise's graph flagged 0.

"x on y" is `premise check` on branch x with branch y as its base. `touched` means x's recorded
edits rest on that function or class, y changed it, and its header (the parameters) did not change.

Pairs whose branches both changed the same function (`bench/parallel.py --overlaps`, `premise/overlap.py`): 0, .
Run after the agents, on a copy of the store they recorded into. The store kept at most 8,000 characters of a
function's text then, so a text that was cut is taken from the branch's committed file, only if it hashes to the
recorded version (`texts: files` below).


| Pair | Class | Premise flags it | Detail | What `premise check` reported |
| --- | --- | --- | --- | --- |
| t1 and t2 | unrelated | no | - | nothing |
| t1 and t3 | unrelated | no | - | nothing |
| t1 and t4 | unrelated | no | - | nothing |
| t1 and t5 | unrelated | no | - | nothing |
| t1 and t6 | unrelated | no | - | nothing |
| t1 and t7 | unrelated | no | - | nothing |
| t1 and t8 | unrelated | no | - | nothing |
| t1 and t9 | unrelated | no | - | nothing |
| t1 and t10 | unrelated | no | - | nothing |
| t1 and t11 | clean, calls a changed function | no | `tests/hermes_cli/test_cli_hangup_detach.py:14` `cli_mod.HermesCLI()` calls `cli.py#HermesCLI` | t1 on t11: `cli.py#HermesCLI (touched)`; t11 on t1: `tui_gateway/methods_tools.py#_ (touched)` |
| t1 and t12 | unrelated | no | - | nothing |
| t1 and t13 | unrelated | no | - | nothing |
| t1 and t14 | unrelated | no | - | nothing |
| t1 and t15 | unrelated | no | - | nothing |
| t1 and t16 | unrelated | no | - | nothing |
| t2 and t3 | unrelated | no | - | nothing |
| t2 and t4 | unrelated | no | - | nothing |
| t2 and t5 | unrelated | no | - | nothing |
| t2 and t6 | unrelated | no | - | nothing |
| t2 and t7 | unrelated | no | - | nothing |
| t2 and t8 | unrelated | no | - | nothing |
| t2 and t9 | unrelated | no | - | nothing |
| t2 and t10 | unrelated | no | - | nothing |
| t2 and t11 | unrelated | no | - | t11 on t2: `tui_gateway/methods_tools.py#_ (touched)` |
| t2 and t12 | unrelated | no | - | nothing |
| t2 and t13 | unrelated | no | - | nothing |
| t2 and t14 | unrelated | no | - | nothing |
| t2 and t15 | unrelated | no | - | nothing |
| t2 and t16 | unrelated | no | - | nothing |
| t3 and t4 | unrelated | no | - | nothing |
| t3 and t5 | unrelated | no | - | nothing |
| t3 and t6 | unrelated | no | - | nothing |
| t3 and t7 | unrelated | no | - | nothing |
| t3 and t8 | unrelated | no | - | nothing |
| t3 and t9 | unrelated | no | - | nothing |
| t3 and t10 | unrelated | no | - | nothing |
| t3 and t11 | unrelated | no | - | t11 on t3: `tui_gateway/methods_tools.py#_ (touched)` |
| t3 and t12 | unrelated | no | - | nothing |
| t3 and t13 | unrelated | no | - | nothing |
| t3 and t14 | unrelated | no | - | nothing |
| t3 and t15 | unrelated | no | - | nothing |
| t3 and t16 | unrelated | no | - | nothing |
| t4 and t5 | unrelated | no | - | nothing |
| t4 and t6 | unrelated | no | - | nothing |
| t4 and t7 | unrelated | no | - | nothing |
| t4 and t8 | unrelated | no | - | nothing |
| t4 and t9 | unrelated | no | - | nothing |
| t4 and t10 | unrelated | no | - | nothing |
| t4 and t11 | unrelated | no | - | t11 on t4: `tui_gateway/methods_tools.py#_ (touched)` |
| t4 and t12 | unrelated | no | - | nothing |
| t4 and t13 | unrelated | no | - | nothing |
| t4 and t14 | unrelated | no | - | nothing |
| t4 and t15 | unrelated | no | - | nothing |
| t4 and t16 | unrelated | no | - | nothing |
| t5 and t6 | unrelated | no | - | nothing |
| t5 and t7 | unrelated | no | - | nothing |
| t5 and t8 | unrelated | no | - | nothing |
| t5 and t9 | unrelated | no | - | nothing |
| t5 and t10 | unrelated | no | - | nothing |
| t5 and t11 | unrelated | no | - | t11 on t5: `tui_gateway/methods_tools.py#_ (touched)` |
| t5 and t12 | unrelated | no | - | nothing |
| t5 and t13 | unrelated | no | - | nothing |
| t5 and t14 | unrelated | no | - | nothing |
| t5 and t15 | unrelated | no | - | nothing |
| t5 and t16 | unrelated | no | - | nothing |
| t6 and t7 | unrelated | no | - | nothing |
| t6 and t8 | unrelated | no | - | nothing |
| t6 and t9 | unrelated | no | - | nothing |
| t6 and t10 | unrelated | no | - | nothing |
| t6 and t11 | unrelated | no | - | t11 on t6: `tui_gateway/methods_tools.py#_ (touched)` |
| t6 and t12 | unrelated | no | - | nothing |
| t6 and t13 | unrelated | no | - | nothing |
| t6 and t14 | unrelated | no | - | nothing |
| t6 and t15 | unrelated | no | - | nothing |
| t6 and t16 | unrelated | no | - | nothing |
| t7 and t8 | unrelated | no | - | nothing |
| t7 and t9 | unrelated | no | - | nothing |
| t7 and t10 | unrelated | no | - | nothing |
| t7 and t11 | unrelated | no | - | t11 on t7: `tui_gateway/methods_tools.py#_ (touched)` |
| t7 and t12 | unrelated | no | - | nothing |
| t7 and t13 | unrelated | no | - | nothing |
| t7 and t14 | unrelated | no | - | nothing |
| t7 and t15 | unrelated | no | - | nothing |
| t7 and t16 | unrelated | no | - | nothing |
| t8 and t9 | unrelated | no | - | nothing |
| t8 and t10 | unrelated | no | - | nothing |
| t8 and t11 | unrelated | no | - | t11 on t8: `tui_gateway/methods_tools.py#_ (touched)` |
| t8 and t12 | unrelated | no | - | nothing |
| t8 and t13 | unrelated | no | - | nothing |
| t8 and t14 | unrelated | no | - | t14 on t8: `hermes_cli/local_runtime/estimator.py#ModelProfile (touched)` |
| t8 and t15 | unrelated | no | - | nothing |
| t8 and t16 | unrelated | no | - | nothing |
| t9 and t10 | unrelated | no | - | nothing |
| t9 and t11 | unrelated | no | - | t11 on t9: `tui_gateway/methods_tools.py#_ (touched)` |
| t9 and t12 | unrelated | no | - | nothing |
| t9 and t13 | unrelated | no | - | nothing |
| t9 and t14 | unrelated | no | - | nothing |
| t9 and t15 | unrelated | no | - | nothing |
| t9 and t16 | unrelated | no | - | nothing |
| t10 and t11 | unrelated | no | - | t11 on t10: `tui_gateway/methods_tools.py#_ (touched)` |
| t10 and t12 | unrelated | no | - | nothing |
| t10 and t13 | unrelated | no | - | nothing |
| t10 and t14 | unrelated | no | - | nothing |
| t10 and t15 | unrelated | no | - | nothing |
| t10 and t16 | unrelated | no | - | nothing |
| t11 and t12 | unrelated | no | - | t11 on t12: `tui_gateway/methods_tools.py#_ (touched)` |
| t11 and t13 | unrelated | no | - | t11 on t13: `tui_gateway/methods_tools.py#_ (touched)` |
| t11 and t14 | unrelated | no | - | t11 on t14: `tui_gateway/methods_tools.py#_ (touched)` |
| t11 and t15 | unrelated | no | - | t11 on t15: `tui_gateway/methods_tools.py#_ (touched)` |
| t11 and t16 | unrelated | no | - | t11 on t16: `tui_gateway/methods_tools.py#_ (touched)` |
| t12 and t13 | unrelated | no | - | nothing |
| t12 and t14 | unrelated | no | - | nothing |
| t12 and t15 | unrelated | no | - | nothing |
| t12 and t16 | unrelated | no | - | nothing |
| t13 and t14 | unrelated | no | - | nothing |
| t13 and t15 | unrelated | no | - | nothing |
| t13 and t16 | unrelated | no | - | nothing |
| t14 and t15 | unrelated | no | - | nothing |
| t14 and t16 | unrelated | no | - | nothing |
| t15 and t16 | unrelated | no | - | nothing |
