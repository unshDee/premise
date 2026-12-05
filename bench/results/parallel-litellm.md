# Sixteen agents from one base commit

Written by `bench/parallel.py` from `bench/results/parallel.json`. The rule is in the
script's docstring, committed in 2792f4b before any agent ran; the agents ran
from 14c06a7.

Repository: [BerriAI/litellm](https://github.com/BerriAI/litellm), named with `--repo`, one of the five in `frequency.json`.
Base: [43daa2598e](https://github.com/BerriAI/litellm/commit/43daa2598e67a97253d7fcef2536aec6129030ea), the last commit on `main` before 2026-11-12T00:00:00Z.
Package: `litellm/`. PRs looked at in merge order: 75, kept 16.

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
| t1 | [#51165](https://github.com/BerriAI/litellm/pull/51165) fix(fips): hash MCP advisory-lock keys with SHA-256 in fips_mode and compute the OCI body digest as a security hash | 93 | $0.06 | 8 | changed code | 2 |
| t2 | [#49650](https://github.com/BerriAI/litellm/pull/49650) feat(azure_ai): support gpt-image edits on Azure AI Foundry | 263 | $0.14 | 14 | changed code | 2 |
| t3 | [#51273](https://github.com/BerriAI/litellm/pull/51273) fix(proxy): keep a cost settings update from being undone by an in-flight config reload | 117 | $0.15 | 17 | changed code | 1 |
| t4 | [#50749](https://github.com/BerriAI/litellm/pull/50749) perf(router): list a group's deployments once per registry change on the acompletion path | 92 | $0.30 | 30 | changed code | 6 |
| t5 | [#51338](https://github.com/BerriAI/litellm/pull/51338) fix(alerts): stop detecting traffic drops | 70 | $0.05 | 8 | no change | 0 |
| t6 | [#51348](https://github.com/BerriAI/litellm/pull/51348) fix(fal_ai): give MiniMax H3 Max video endpoints their own resolution profile | 61 | $0.08 | 10 | changed code | 1 |
| t7 | [#51337](https://github.com/BerriAI/litellm/pull/51337) fix(anthropic): close strict JSON schemas on the Messages to Responses bridge | 235 | $0.28 | 26 | changed code | 3 |
| t8 | [#51405](https://github.com/BerriAI/litellm/pull/51405) fix(auth): enforce customer budget rpm/tpm limits under JWT auth | 81 | $0.09 | 12 | changed code | 1 |
| t9 | [#51358](https://github.com/BerriAI/litellm/pull/51358) fix(messages): name the deployment on a rust stream's transport error | 58 | $0.14 | 14 | changed code | 1 |
| t10 | [#51369](https://github.com/BerriAI/litellm/pull/51369) fix(proxy): fetch blog posts without blocking the event loop | 237 | $0.13 | 13 | changed code | 2 |
| t11 | [#51430](https://github.com/BerriAI/litellm/pull/51430) fix(otel): report the provider model in experimental GenAI traces | 152 | $0.26 | 28 | changed code | 2 |
| t12 | [#51438](https://github.com/BerriAI/litellm/pull/51438) fix(azure): strip GPT-5 routing marker from Responses deployments | 31 | $0.07 | 11 | changed code | 2 |
| t13 | [#51355](https://github.com/BerriAI/litellm/pull/51355) fix(messages): hand rust only the anthropic metadata user_id | 51 | $0.30 | 28 | changed code | 1 |
| t14 | [#51441](https://github.com/BerriAI/litellm/pull/51441) fix(anthropic_messages): preserve first-round web search spend logs | 164 | $0.37 | 32 | changed code | 2 |
| t15 | [#51447](https://github.com/BerriAI/litellm/pull/51447) fix(token-counting): count mid-conversation tool changes | 217 | $0.17 | 19 | changed code | 1 |
| t16 | [#51428](https://github.com/BerriAI/litellm/pull/51428) fix(proxy): refuse blocked and over-limit keys before reading the request body | 286 | $0.34 | 35 | changed code | 2 |

Total cost: $2.94.

## Pairs

120 pairs: unrelated 120.
Premise's graph flagged 0.

"x on y" is `premise check` on branch x with branch y as its base. `touched` means x's recorded
edits rest on that function or class, y changed it, and its header (the parameters) did not change.

Pairs whose branches both changed the same function (`bench/parallel.py --overlaps`, `premise/overlap.py`): 0, .
Run after the agents, on a copy of the store they recorded into. The store kept at most 8,000 characters of a
function's text then, so a text that was cut is taken from the branch's committed file, only if it hashes to the
recorded version (`texts: files` below).


| Pair | Class | Premise flags it | Detail | What `premise check` reported |
| --- | --- | --- | --- | --- |
| t1 and t2 | unrelated | no | - | t1 on t2: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t3 | unrelated | no | - | t1 on t3: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t4 | unrelated | no | - | t1 on t4: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t5 | unrelated | no | - | t1 on t5: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t6 | unrelated | no | - | t1 on t6: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t7 | unrelated | no | - | t1 on t7: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t8 | unrelated | no | - | t1 on t8: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t9 | unrelated | no | - | t1 on t9: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t10 | unrelated | no | - | t1 on t10: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t11 | unrelated | no | - | t1 on t11: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t12 | unrelated | no | - | t1 on t12: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t13 | unrelated | no | - | t1 on t13: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t14 | unrelated | no | - | t1 on t14: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t15 | unrelated | no | - | t1 on t15: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t1 and t16 | unrelated | no | - | t1 on t16: `litellm/proxy/common_utils/encrypt_decrypt_utils.py#encrypt_value_helper (touched)` |
| t2 and t3 | unrelated | no | - | nothing |
| t2 and t4 | unrelated | no | - | nothing |
| t2 and t5 | unrelated | no | - | nothing |
| t2 and t6 | unrelated | no | - | nothing |
| t2 and t7 | unrelated | no | - | nothing |
| t2 and t8 | unrelated | no | - | nothing |
| t2 and t9 | unrelated | no | - | nothing |
| t2 and t10 | unrelated | no | - | nothing |
| t2 and t11 | unrelated | no | - | nothing |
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
| t3 and t11 | unrelated | no | - | nothing |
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
| t4 and t11 | unrelated | no | - | nothing |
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
| t5 and t11 | unrelated | no | - | nothing |
| t5 and t12 | unrelated | no | - | nothing |
| t5 and t13 | unrelated | no | - | nothing |
| t5 and t14 | unrelated | no | - | nothing |
| t5 and t15 | unrelated | no | - | nothing |
| t5 and t16 | unrelated | no | - | nothing |
| t6 and t7 | unrelated | no | - | nothing |
| t6 and t8 | unrelated | no | - | nothing |
| t6 and t9 | unrelated | no | - | nothing |
| t6 and t10 | unrelated | no | - | nothing |
| t6 and t11 | unrelated | no | - | nothing |
| t6 and t12 | unrelated | no | - | nothing |
| t6 and t13 | unrelated | no | - | nothing |
| t6 and t14 | unrelated | no | - | nothing |
| t6 and t15 | unrelated | no | - | nothing |
| t6 and t16 | unrelated | no | - | nothing |
| t7 and t8 | unrelated | no | - | nothing |
| t7 and t9 | unrelated | no | - | nothing |
| t7 and t10 | unrelated | no | - | nothing |
| t7 and t11 | unrelated | no | - | nothing |
| t7 and t12 | unrelated | no | - | nothing |
| t7 and t13 | unrelated | no | - | nothing |
| t7 and t14 | unrelated | no | - | nothing |
| t7 and t15 | unrelated | no | - | nothing |
| t7 and t16 | unrelated | no | - | nothing |
| t8 and t9 | unrelated | no | - | nothing |
| t8 and t10 | unrelated | no | - | nothing |
| t8 and t11 | unrelated | no | - | nothing |
| t8 and t12 | unrelated | no | - | nothing |
| t8 and t13 | unrelated | no | - | nothing |
| t8 and t14 | unrelated | no | - | nothing |
| t8 and t15 | unrelated | no | - | nothing |
| t8 and t16 | unrelated | no | - | nothing |
| t9 and t10 | unrelated | no | - | nothing |
| t9 and t11 | unrelated | no | - | nothing |
| t9 and t12 | unrelated | no | - | nothing |
| t9 and t13 | unrelated | no | - | nothing |
| t9 and t14 | unrelated | no | - | nothing |
| t9 and t15 | unrelated | no | - | nothing |
| t9 and t16 | unrelated | no | - | nothing |
| t10 and t11 | unrelated | no | - | nothing |
| t10 and t12 | unrelated | no | - | nothing |
| t10 and t13 | unrelated | no | - | nothing |
| t10 and t14 | unrelated | no | - | nothing |
| t10 and t15 | unrelated | no | - | nothing |
| t10 and t16 | unrelated | no | - | nothing |
| t11 and t12 | unrelated | no | - | nothing |
| t11 and t13 | unrelated | no | - | nothing |
| t11 and t14 | unrelated | no | - | nothing |
| t11 and t15 | unrelated | no | - | nothing |
| t11 and t16 | unrelated | no | - | nothing |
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
