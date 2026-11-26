# Eight agents from one base commit

Written by `bench/parallel.py` from `bench/results/parallel.json`. The rule is in the
script's docstring, committed in 6831076 before any agent ran; the agents ran
from 52ebffc.

Repository: [vllm-project/vllm](https://github.com/vllm-project/vllm), the smallest checkout of the five in `frequency.json`.
Base: [3bc0f43088](https://github.com/vllm-project/vllm/commit/3bc0f430883c575d4076280d8d10d77cd4bfc07c), the last commit on `main` before 2026-11-12T00:00:00Z.
Package: `vllm/`. PRs looked at in merge order: 14, kept 8.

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
| t1 | [#64560](https://github.com/vllm-project/vllm/pull/64560) [ROCm][Perf][MLA] Fuse the decode W_UK absorb, q concat + fp8 quant and head pad via AITER | 199 | $0.35 | 36 | changed code | 4 |
| t2 | [#66704](https://github.com/vllm-project/vllm/pull/66704) [Misc] Warn when gpu_memory_utilization withholds memory from the extensible KV cache | 129 | $0.25 | 22 | changed code | 4 |
| t3 | [#66274](https://github.com/vllm-project/vllm/pull/66274) [Bugfix] Broadcast scalar block scales in Triton fused MoE | 7 | $0.05 | 4 | changed code | 1 |
| t4 | [#66523](https://github.com/vllm-project/vllm/pull/66523) [Bugfix] Extensible KV cache: release warmup's blocks before CUDA graph capture | 160 | $0.05 | 5 | changed code | 1 |
| t5 | [#57796](https://github.com/vllm-project/vllm/pull/57796) [Frontend][Multimodal] Accept features together with content_parts in /generate | 203 | $0.26 | 28 | changed code | 3 |
| t6 | [#66197](https://github.com/vllm-project/vllm/pull/66197) [Bugfix] Exclude FlashInfer autotune peak from KV cache sizing | 66 | $0.14 | 12 | changed code | 2 |
| t7 | [#64883](https://github.com/vllm-project/vllm/pull/64883) [ROCm][Perf][DSv4.1] Mono: tuned K2 FFN seam at TP4 / TP8 | 57 | $0.20 | 15 | changed code | 3 |
| t8 | [#66495](https://github.com/vllm-project/vllm/pull/66495) [Bugfix][XPU] Remove CUDA-only dependencies from Unlimited-OCR-2 DASH attention | 36 | $0.11 | 11 | changed code | 2 |

Total cost: $1.40.

## Pairs

28 pairs: unrelated 28.
Premise's graph flagged 0.

"x on y" is `premise check` on branch x with branch y as its base. `touched` means x's recorded
edits rest on that function or class, y changed it, and its header (the parameters) did not change.

Pairs whose branches both changed the same function (`bench/parallel.py --overlaps`, `premise/overlap.py`): 3, 3 functions where git merges the two changes without a conflict.
Run after the agents, on a copy of the store they recorded into. The store kept at most 8,000 characters of a
function's text then, so a text that was cut is taken from the branch's committed file, only if it hashes to the
recorded version (`texts: files` below).

- t2 and t4: `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model`, git merges the two changes without a conflict (texts: files)
- t2 and t6: `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model`, git merges the two changes without a conflict (texts: files)
- t4 and t6: `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model`, git merges the two changes without a conflict (texts: files)

| Pair | Class | Premise flags it | Detail | What `premise check` reported |
| --- | --- | --- | --- | --- |
| t1 and t2 | unrelated | no | - | nothing |
| t1 and t3 | unrelated | no | - | nothing |
| t1 and t4 | unrelated | no | - | nothing |
| t1 and t5 | unrelated | no | - | nothing |
| t1 and t6 | unrelated | no | - | nothing |
| t1 and t7 | unrelated | no | - | nothing |
| t1 and t8 | unrelated | no | - | nothing |
| t2 and t3 | unrelated | no | - | nothing |
| t2 and t4 | unrelated | no | - | t2 on t4: `vllm/v1/worker/gpu_worker.py#Worker (touched)`, `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model (touched)`; t4 on t2: `vllm/v1/worker/extensible_kv_cache.py#measure_kv_cache_blocks (touched)`, `vllm/v1/worker/gpu_worker.py#Worker (touched)` |
| t2 and t5 | unrelated | no | - | nothing |
| t2 and t6 | unrelated | no | - | t2 on t6: `vllm/model_executor/warmup/kernel_warmup.py#kernel_warmup (touched)`, `vllm/v1/worker/gpu_worker.py#Worker (touched)`, `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model (touched)`; t6 on t2: `vllm/v1/worker/extensible_kv_cache.py#measure_kv_cache_blocks (touched)`, `vllm/v1/worker/gpu_worker.py#Worker (touched)` |
| t2 and t7 | unrelated | no | - | nothing |
| t2 and t8 | unrelated | no | - | nothing |
| t3 and t4 | unrelated | no | - | nothing |
| t3 and t5 | unrelated | no | - | nothing |
| t3 and t6 | unrelated | no | - | nothing |
| t3 and t7 | unrelated | no | - | nothing |
| t3 and t8 | unrelated | no | - | nothing |
| t4 and t5 | unrelated | no | - | nothing |
| t4 and t6 | unrelated | no | - | t4 on t6: `vllm/model_executor/warmup/kernel_warmup.py#kernel_warmup (touched)`, `vllm/v1/worker/gpu_worker.py#Worker (touched)`, `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model (touched)`; t6 on t4: `vllm/v1/worker/gpu_worker.py#Worker (touched)`, `vllm/v1/worker/gpu_worker.py#Worker._compile_or_warm_up_model (touched)` |
| t4 and t7 | unrelated | no | - | nothing |
| t4 and t8 | unrelated | no | - | nothing |
| t5 and t6 | unrelated | no | - | nothing |
| t5 and t7 | unrelated | no | - | nothing |
| t5 and t8 | unrelated | no | - | nothing |
| t6 and t7 | unrelated | no | - | nothing |
| t6 and t8 | unrelated | no | - | nothing |
| t7 and t8 | unrelated | no | - | nothing |
