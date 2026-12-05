# Sixteen agents from one base commit

Written by `bench/parallel.py` from `bench/results/parallel.json`. The rule is in the
script's docstring, committed in 2792f4b before any agent ran; the agents ran
from 14c06a7.

Repository: [vllm-project/vllm](https://github.com/vllm-project/vllm), named with `--repo`, one of the five in `frequency.json`.
Base: [3bc0f43088](https://github.com/vllm-project/vllm/commit/3bc0f430883c575d4076280d8d10d77cd4bfc07c), the last commit on `main` before 2026-11-12T00:00:00Z.
Package: `vllm/`. PRs looked at in merge order: 29, kept 16.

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
| t1 | [#64560](https://github.com/vllm-project/vllm/pull/64560) [ROCm][Perf][MLA] Fuse the decode W_UK absorb, q concat + fp8 quant and head pad via AITER | 199 | $0.31 | 34 | changed code | 4 |
| t2 | [#66704](https://github.com/vllm-project/vllm/pull/66704) [Misc] Warn when gpu_memory_utilization withholds memory from the extensible KV cache | 129 | $0.24 | 26 | changed code | 2 |
| t3 | [#66274](https://github.com/vllm-project/vllm/pull/66274) [Bugfix] Broadcast scalar block scales in Triton fused MoE | 7 | $0.05 | 4 | changed code | 1 |
| t4 | [#66523](https://github.com/vllm-project/vllm/pull/66523) [Bugfix] Extensible KV cache: release warmup's blocks before CUDA graph capture | 160 | $0.07 | 5 | changed code | 1 |
| t5 | [#57796](https://github.com/vllm-project/vllm/pull/57796) [Frontend][Multimodal] Accept features together with content_parts in /generate | 203 | $0.18 | 17 | changed code | 3 |
| t6 | [#66197](https://github.com/vllm-project/vllm/pull/66197) [Bugfix] Exclude FlashInfer autotune peak from KV cache sizing | 66 | $0.13 | 10 | changed code | 2 |
| t7 | [#64883](https://github.com/vllm-project/vllm/pull/64883) [ROCm][Perf][DSv4.1] Mono: tuned K2 FFN seam at TP4 / TP8 | 57 | $0.17 | 20 | changed code | 3 |
| t8 | [#66495](https://github.com/vllm-project/vllm/pull/66495) [Bugfix][XPU] Remove CUDA-only dependencies from Unlimited-OCR-2 DASH attention | 36 | $0.09 | 10 | changed code | 2 |
| t9 | [#63392](https://github.com/vllm-project/vllm/pull/63392) [ROCm][Perf] AITER FA: trim the sliding-window decode table with fewer ops | 9 | $0.07 | 8 | changed code | 2 |
| t10 | [#67040](https://github.com/vllm-project/vllm/pull/67040) [Perf][GLM-5.3] DeepGEMM BF16 MegaMoE for unquantized checkpoints | 88 | $0.18 | 16 | changed code | 3 |
| t11 | [#66859](https://github.com/vllm-project/vllm/pull/66859) [MoE] Replace routed-scale bool flags with a RoutedScaleMode enum | 212 | $0.40 | 38 | changed code | 20 |
| t12 | [#66638](https://github.com/vllm-project/vllm/pull/66638) [Bugfix][Multimodal] Cache multi-page Unlimited-OCR-2 requests in the processor cache | 69 | $0.07 | 7 | changed code | 1 |
| t13 | [#67107](https://github.com/vllm-project/vllm/pull/67107) [ROCm][Bugfix] Route biased softmax/sigmoid top-k to AITER topk_gating | 60 | $0.11 | 10 | changed code | 2 |
| t14 | [#67081](https://github.com/vllm-project/vllm/pull/67081) [Bugfix] Remove compiled models' bytecode hooks at in-process shutdown | 58 | $0.10 | 18 | changed code | 3 |
| t15 | [#66325](https://github.com/vllm-project/vllm/pull/66325) [Perf][Frontend] Trim per-chunk and per-request work in the completions stream | 34 | $0.14 | 22 | changed code | 6 |
| t16 | [#65932](https://github.com/vllm-project/vllm/pull/65932) [Bugfix][Frontend] Pool HF fast tokenizers in BaseRenderer so concurrent truncation stays per request | 259 | $0.11 | 15 | changed code | 2 |

Total cost: $2.41.

## Pairs

120 pairs: unrelated 120.
Premise's graph flagged 0.

"x on y" is `premise check` on branch x with branch y as its base. `touched` means x's recorded
edits rest on that function or class, y changed it, and its header (the parameters) did not change.

Pairs whose branches both changed the same function (`bench/parallel.py --overlaps`, `premise/overlap.py`): 1, 1 function where git merges the two changes without a conflict.
Run after the agents, on a copy of the store they recorded into. The store kept at most 8,000 characters of a
function's text then, so a text that was cut is taken from the branch's committed file, only if it hashes to the
recorded version (`texts: files` below).

- t4 and t6: `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model`, git merges the two changes without a conflict (texts: graph)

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
| t1 and t11 | unrelated | no | - | t11 on t1: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t1 and t12 | unrelated | no | - | nothing |
| t1 and t13 | unrelated | no | - | t1 on t13: `vllm/_aiter_ops.py#rocm_aiter_ops (touched)`, `vllm/_aiter_ops.py#rocm_aiter_ops.topk_gating (touched)`; t13 on t1: `vllm/_aiter_ops.py#rocm_aiter_ops (touched)` |
| t1 and t14 | unrelated | no | - | nothing |
| t1 and t15 | unrelated | no | - | nothing |
| t1 and t16 | unrelated | no | - | t16 on t1: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t2 and t3 | unrelated | no | - | nothing |
| t2 and t4 | unrelated | no | - | t4 on t2: `vllm/v1/worker/extensible_kv_cache.py#measure_kv_cache_blocks (touched)` |
| t2 and t5 | unrelated | no | - | nothing |
| t2 and t6 | unrelated | no | - | t6 on t2: `vllm/v1/worker/extensible_kv_cache.py#measure_kv_cache_blocks (touched)` |
| t2 and t7 | unrelated | no | - | nothing |
| t2 and t8 | unrelated | no | - | nothing |
| t2 and t9 | unrelated | no | - | nothing |
| t2 and t10 | unrelated | no | - | nothing |
| t2 and t11 | unrelated | no | - | t11 on t2: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t2 and t12 | unrelated | no | - | nothing |
| t2 and t13 | unrelated | no | - | nothing |
| t2 and t14 | unrelated | no | - | nothing |
| t2 and t15 | unrelated | no | - | nothing |
| t2 and t16 | unrelated | no | - | t16 on t2: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t3 and t4 | unrelated | no | - | nothing |
| t3 and t5 | unrelated | no | - | nothing |
| t3 and t6 | unrelated | no | - | nothing |
| t3 and t7 | unrelated | no | - | nothing |
| t3 and t8 | unrelated | no | - | nothing |
| t3 and t9 | unrelated | no | - | nothing |
| t3 and t10 | unrelated | no | - | nothing |
| t3 and t11 | unrelated | no | - | t11 on t3: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t3 and t12 | unrelated | no | - | nothing |
| t3 and t13 | unrelated | no | - | nothing |
| t3 and t14 | unrelated | no | - | nothing |
| t3 and t15 | unrelated | no | - | nothing |
| t3 and t16 | unrelated | no | - | t16 on t3: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t4 and t5 | unrelated | no | - | nothing |
| t4 and t6 | unrelated | no | - | t4 on t6: `vllm/model_executor/warmup/kernel_warmup.py#kernel_warmup (touched)`, `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model (touched)`; t6 on t4: `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model (touched)` |
| t4 and t7 | unrelated | no | - | nothing |
| t4 and t8 | unrelated | no | - | nothing |
| t4 and t9 | unrelated | no | - | nothing |
| t4 and t10 | unrelated | no | - | nothing |
| t4 and t11 | unrelated | no | - | t11 on t4: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t4 and t12 | unrelated | no | - | nothing |
| t4 and t13 | unrelated | no | - | nothing |
| t4 and t14 | unrelated | no | - | nothing |
| t4 and t15 | unrelated | no | - | nothing |
| t4 and t16 | unrelated | no | - | t16 on t4: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t5 and t6 | unrelated | no | - | nothing |
| t5 and t7 | unrelated | no | - | nothing |
| t5 and t8 | unrelated | no | - | nothing |
| t5 and t9 | unrelated | no | - | nothing |
| t5 and t10 | unrelated | no | - | nothing |
| t5 and t11 | unrelated | no | - | t11 on t5: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t5 and t12 | unrelated | no | - | nothing |
| t5 and t13 | unrelated | no | - | nothing |
| t5 and t14 | unrelated | no | - | nothing |
| t5 and t15 | unrelated | no | - | nothing |
| t5 and t16 | unrelated | no | - | t16 on t5: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t6 and t7 | unrelated | no | - | nothing |
| t6 and t8 | unrelated | no | - | nothing |
| t6 and t9 | unrelated | no | - | nothing |
| t6 and t10 | unrelated | no | - | nothing |
| t6 and t11 | unrelated | no | - | t11 on t6: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t6 and t12 | unrelated | no | - | nothing |
| t6 and t13 | unrelated | no | - | nothing |
| t6 and t14 | unrelated | no | - | nothing |
| t6 and t15 | unrelated | no | - | nothing |
| t6 and t16 | unrelated | no | - | t16 on t6: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t7 and t8 | unrelated | no | - | nothing |
| t7 and t9 | unrelated | no | - | nothing |
| t7 and t10 | unrelated | no | - | nothing |
| t7 and t11 | unrelated | no | - | t11 on t7: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t7 and t12 | unrelated | no | - | nothing |
| t7 and t13 | unrelated | no | - | nothing |
| t7 and t14 | unrelated | no | - | nothing |
| t7 and t15 | unrelated | no | - | nothing |
| t7 and t16 | unrelated | no | - | t16 on t7: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t8 and t9 | unrelated | no | - | nothing |
| t8 and t10 | unrelated | no | - | nothing |
| t8 and t11 | unrelated | no | - | t11 on t8: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t8 and t12 | unrelated | no | - | nothing |
| t8 and t13 | unrelated | no | - | nothing |
| t8 and t14 | unrelated | no | - | nothing |
| t8 and t15 | unrelated | no | - | nothing |
| t8 and t16 | unrelated | no | - | t16 on t8: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t9 and t10 | unrelated | no | - | nothing |
| t9 and t11 | unrelated | no | - | t11 on t9: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t9 and t12 | unrelated | no | - | nothing |
| t9 and t13 | unrelated | no | - | nothing |
| t9 and t14 | unrelated | no | - | nothing |
| t9 and t15 | unrelated | no | - | nothing |
| t9 and t16 | unrelated | no | - | t16 on t9: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t10 and t11 | unrelated | no | - | t10 on t11: `vllm/model_executor/layers/fused_moe/layer.py#FusedMoEFactory (touched)`, `vllm/models/glm5next/common/model.py#Glm5NextMoE (touched)`, `vllm/models/glm5next/common/model.py#Glm5NextMoE.__init__ (touched)`; t11 on t10: `vllm/model_executor/utils.py#refill_derived (touched)`, `vllm/models/glm5next/common/model.py#Glm5NextMoE (touched)`, `vllm/models/glm5next/common/model.py#Glm5NextMoE._init_mega_moe_experts (touched)`, `vllm/models/glm5next/nvidia/mega_moe.py#Glm5NextMegaMoEExperts (touched)` |
| t10 and t12 | unrelated | no | - | nothing |
| t10 and t13 | unrelated | no | - | t10 on t13: `vllm/model_executor/layers/fused_moe/router/fused_topk_bias_router.py#fused_topk_bias (touched)` |
| t10 and t14 | unrelated | no | - | nothing |
| t10 and t15 | unrelated | no | - | nothing |
| t10 and t16 | unrelated | no | - | t16 on t10: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t11 and t12 | unrelated | no | - | t11 on t12: `vllm/model_executor/models/unlimited_ocr.py#<module> (touched)`, `vllm/model_executor/utils.py#refill_derived (touched)`; t12 on t11: `vllm/model_executor/models/unlimited_ocr.py#<module> (touched)` |
| t11 and t13 | unrelated | no | - | t11 on t13: `vllm/model_executor/layers/fused_moe/router/fused_topk_bias_router.py#fused_topk_bias (touched)`, `vllm/model_executor/utils.py#refill_derived (touched)` |
| t11 and t14 | unrelated | no | - | t11 on t14: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t11 and t15 | unrelated | no | - | t11 on t15: `vllm/model_executor/utils.py#refill_derived (touched)` |
| t11 and t16 | unrelated | no | - | t11 on t16: `vllm/model_executor/utils.py#refill_derived (touched)`; t16 on t11: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t12 and t13 | unrelated | no | - | nothing |
| t12 and t14 | unrelated | no | - | nothing |
| t12 and t15 | unrelated | no | - | nothing |
| t12 and t16 | unrelated | no | - | t16 on t12: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t13 and t14 | unrelated | no | - | nothing |
| t13 and t15 | unrelated | no | - | nothing |
| t13 and t16 | unrelated | no | - | t16 on t13: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t14 and t15 | unrelated | no | - | nothing |
| t14 and t16 | unrelated | no | - | t16 on t14: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
| t15 and t16 | unrelated | no | - | t16 on t15: `vllm/renderers/hf.py#safe_apply_chat_template (changed elsewhere)` |
