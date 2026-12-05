# Sixteen agents from one base commit

Written by `bench/parallel.py` from `bench/results/parallel.json`. The rule is in the
script's docstring, committed in 2792f4b before any agent ran; the agents ran
from 14c06a7.

Repository: [unslothai/unsloth](https://github.com/unslothai/unsloth), named with `--repo`, one of the five in `frequency.json`.
Base: [2d3deb5f57](https://github.com/unslothai/unsloth/commit/2d3deb5f57dd3fbcf6f024148528e47b605842f1), the last commit on `main` before 2026-11-12T00:00:00Z.
Package: `studio/`. PRs looked at in merge order: 44, kept 16.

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
| t1 | [#17569](https://github.com/unslothai/unsloth/pull/17569) Studio: let the background diffusers import finish before MiniMax-H3-Image imports diffusers | 88 | $0.06 | 7 | changed code | 1 |
| t2 | [#17543](https://github.com/unslothai/unsloth/pull/17543) Studio: read large docs pages past their menus | 145 | $0.23 | 16 | changed code | 1 |
| t3 | [#17545](https://github.com/unslothai/unsloth/pull/17545) Studio: web fetch reads forum threads and docs that keep their text in noscript | 112 | $0.09 | 10 | changed code | 1 |
| t4 | [#17556](https://github.com/unslothai/unsloth/pull/17556) Studio: keep DeepSeek chats answering after a tool call | 13 | $0.15 | 12 | changed code | 2 |
| t5 | [#17566](https://github.com/unslothai/unsloth/pull/17566) Studio: show the context DiffusionGemma is really running with | 185 | $0.25 | 20 | changed code | 2 |
| t6 | [#17542](https://github.com/unslothai/unsloth/pull/17542) Studio: answer on Mistral reasoning models instead of an internal error | 127 | $0.12 | 15 | changed code | 2 |
| t7 | [#17561](https://github.com/unslothai/unsloth/pull/17561) Studio: stop tool images breaking chats on text-only connection models | 272 | $0.27 | 16 | changed code | 2 |
| t8 | [#17541](https://github.com/unslothai/unsloth/pull/17541) Studio: ask before Python deletes files through a passed function | 105 | $0.23 | 19 | changed code | 1 |
| t9 | [#17562](https://github.com/unslothai/unsloth/pull/17562) Studio: keep angle-bracket text in user turns on the safetensors fallback formatter | 43 | $0.03 | 4 | changed code | 1 |
| t10 | [#17555](https://github.com/unslothai/unsloth/pull/17555) Studio: keep a Python script's output when a terminal call times out | 26 | $0.05 | 6 | changed code | 1 |
| t11 | [#17544](https://github.com/unslothai/unsloth/pull/17544) Studio: keep formulas when the model reads a web page | 209 | $0.30 | 18 | changed code | 1 |
| t12 | [#17491](https://github.com/unslothai/unsloth/pull/17491) Studio: cache sd.cpp --help output per binary build | 147 | $0.05 | 4 | changed code | 1 |
| t13 | [#17494](https://github.com/unslothai/unsloth/pull/17494) Studio: memoize the RAG roster's cleaned document names | 68 | $0.09 | 11 | changed code | 2 |
| t14 | [#17559](https://github.com/unslothai/unsloth/pull/17559) Studio: Stop and eject interrupt a running image generation | 150 | $0.12 | 13 | changed code | 3 |
| t15 | [#17528](https://github.com/unslothai/unsloth/pull/17528) Honor the Vulkan opt-in for sd.cpp on Windows Intel GPUs | 55 | $0.09 | 12 | changed code | 1 |
| t16 | [#17567](https://github.com/unslothai/unsloth/pull/17567) Studio: preserve guidance for FLUX.1-dev single-file models | 132 | $0.13 | 20 | changed code | 2 |

Total cost: $2.25.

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
| t1 and t2 | unrelated | no | - | nothing |
| t1 and t3 | unrelated | no | - | nothing |
| t1 and t4 | unrelated | no | - | nothing |
| t1 and t5 | unrelated | no | - | nothing |
| t1 and t6 | unrelated | no | - | nothing |
| t1 and t7 | unrelated | no | - | nothing |
| t1 and t8 | unrelated | no | - | nothing |
| t1 and t9 | unrelated | no | - | nothing |
| t1 and t10 | unrelated | no | - | nothing |
| t1 and t11 | unrelated | no | - | nothing |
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
| t4 and t7 | unrelated | no | - | t7 on t4: `studio/backend/core/inference/external_tool_transport.py#OAICompatTransport (touched)` |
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
| t6 and t7 | unrelated | no | - | t7 on t6: `studio/backend/routes/inference.py#_monitor_openai_chunk (touched)` |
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
| t14 and t16 | unrelated | no | - | t14 on t16: `studio/backend/core/inference/diffusion.py#DiffusionBackend (touched)`; t16 on t14: `studio/backend/core/inference/diffusion.py#DiffusionBackend (touched)` |
| t15 and t16 | unrelated | no | - | nothing |
