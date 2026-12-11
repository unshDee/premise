# Pairs of open pull requests in repositories not used to write the fixes

Run on 11 December 2026, between 17:26 and 20:10 CET, by a Claude session. `premise pairs` was run on 35 GitHub
repositories it had not been run on before. Every pair it flagged was read in the merged tree, and every flagged pair
but one was then run on a GitHub-hosted runner.

## Why these repositories

The fixes to Premise made earlier on 11 December were written after reading the 20 pairs of [pairs.md](pairs.md),
from vllm, litellm, hermes-agent and pydantic-ai, so Premise's result on those pairs proves little. The repositories
here were chosen after the fixes were written, and none of their code was read to write them. None of them is one of
the eight of [pairs.md](pairs.md) (vllm-project/vllm, BerriAI/litellm, NousResearch/hermes-agent, pydantic/pydantic-ai,
scikit-learn/scikit-learn, unslothai/unsloth, PrefectHQ/prefect, home-assistant/core) or one of the thirteen of
[seeded.md](seeded.md).

They were chosen for many open pull requests in Python and active refactoring. sgl-project/sglang came first because
it is the closest in kind to vllm, where the first scan found pairs; Comfy-Org/ComfyUI came first because its clone
is the smallest of the candidates, so it was the quickest. Then transformers, airflow, zulip and pandas from the
list of candidates, and then other repositories with many open pull requests updated in the last 30 days, while time
allowed. huggingface/peft and huggingface/trl came next because they have few open pull requests, so they were quick
to scan. In the last half hour before the 20:15 stop for new scans, twelve more were scanned that have between 67 and
775 open pull requests (datasets, pytorch-lightning, keras, pytorch/ao, lmdeploy, django, qiskit, cpython, ansible,
opentelemetry-python, erpnext, superset); none of them gave a flagged pair. vllm-project/vllm-ascend and
vllm-project/vllm-omni are separate repositories from vllm (plugins built on it).

## Premise as run

Commit `25a9a5e` of this repository, with uncommitted changes in the working tree (`git diff --stat`: 6 files,
268 insertions, 26 deletions). At 18:02 those changes were committed as `134660e` (6 files, 267 insertions, 25
deletions), and `premise/` did not change after that in the session. The scans that started before 18:02 (sglang,
ComfyUI, transformers, airflow, zulip) ran the uncommitted version; the others ran the code of `134660e`. Of the
early scans only sglang flagged a pair, and there both checks gave "does not fit". The changes:

- `premise/check.py`: reports a name that lines a branch adds read and that the merged file no longer binds (a
  NameError with no call); a function gone from its file is looked for again from the merged callers (a renamed class,
  a function moved to another file); module code longer than the recorder keeps is checked against the whole merged file.
- `premise/recorder.py`: `x: Final = Cls(...)` and `x: "Cls" = Cls(...)` bind `x` to the class.
- `premise/pairs.py`: `reached_from` per call (code the branch adds that calls the broken call) and the count
  `breaks_reached`.
- `premise/report.py`: the chain text shared with `pairs`; findings read from the files are left out of the graph evidence.
- `bench/checks.py`: cases 8 to 12 for the changes above.
- `bench/pairs_check.py`: asserts for `reached_from`.

Each repository was scanned with

    uv run premise pairs owner/repo --limit 300 --days 30 --json --out <dir>

under Python 3.12, one repository at a time. `--days 30` selects pull requests updated on or after 2026-11-11.

## Counts

"GitHub's count" is GitHub's search count of open, non-draft pull requests into the default branch updated since
2026-11-11, read once during the session. It varies between queries (for transformers it read 217 once and 361
twice; for verl the scan listed 271 and the count read 270). "Listed" is what the scan read, most recently updated
first, up to 300. "Change a function incompatibly" counts pull requests with at least one change a call can stop
binding to (step 2 of the selection rule in [pairs.md](pairs.md)). "Flagged" is the pairs the command reports as
breaking or as "cannot tell"; it reported 10 as breaking and 7 as "cannot tell" (all 7 in diffusers). "Real" counts
a flagged pair whose break was confirmed on a runner; "False flags" a flagged pair whose flagged call works in the
merged tree.

| Repository | GitHub's count | Listed | Touch .py | Change a function incompatibly | Candidate pairs | Clean in both orders | Flagged | Real | False flags | Undecided |
|---|---|---|---|---|---|---|---|---|---|---|
| sgl-project/sglang | 4,223 | 300 | 290 | 59 | 3 | 1 | 1 | 1 | 0 | 0 |
| Comfy-Org/ComfyUI | 322 | 300 | 289 | 18 | 1 | 0 | 0 | 0 | 0 | 0 |
| huggingface/transformers | 361 | 300 | 289 | 39 | 40 | 0 | 0 | 0 | 0 | 0 |
| apache/airflow | 400 | 300 | 262 | 47 | 2 | 0 | 0 | 0 | 0 | 0 |
| zulip/zulip | 579 | 300 | 175 | 60 | 15 | 0 | 0 | 0 | 0 | 0 |
| ray-project/ray | 532 | 300 | 268 | 36 | 1 | 0 | 0 | 0 | 0 | 0 |
| run-llama/llama_index | 601 | 300 | 165 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| pandas-dev/pandas | 286 | 286 | 272 | 17 | 13 | 0 | 0 | 0 | 0 | 0 |
| vllm-project/vllm-ascend | 1,803 | 300 | 243 | 77 | 45 | 1 | 1 | 1 | 0 | 0 |
| getsentry/sentry | 308 | 300 | 162 | 25 | 1 | 0 | 0 | 0 | 0 | 0 |
| langgenius/dify | 416 | 300 | 238 | 60 | 7 | 0 | 0 | 0 | 0 | 0 |
| NVIDIA/Megatron-LM | 383 | 300 | 291 | 54 | 12 | 1 | 0 | 0 | 0 | 0 |
| OpenHands/OpenHands | 313 | 300 | 8 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| mlflow/mlflow | 237 | 237 | 172 | 19 | 40 | 16 | 0 | 0 | 0 | 0 |
| vllm-project/vllm-omni | 929 | 300 | 266 | 62 | 1 | 0 | 0 | 0 | 0 | 0 |
| NVIDIA/TensorRT-LLM | 626 | 300 | 260 | 90 | 19 | 3 | 2 | 1 | 1 | 0 |
| verl-project/verl | 270 | 271 | 246 | 20 | 5 | 0 | 0 | 0 | 0 | 0 |
| flashinfer-ai/flashinfer | 614 | 300 | 269 | 48 | 2 | 0 | 0 | 0 | 0 | 0 |
| huggingface/lerobot | 316 | 300 | 274 | 32 | 9 | 5 | 3 | 3 | 0 | 0 |
| huggingface/diffusers | 161 | 162 | 152 | 18 | 19 | 11 | 9 | 1 | 8 | 0 |
| deepspeedai/DeepSpeed | 206 | 207 | 105 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| huggingface/peft | 31 | 31 | 29 | 5 | 3 | 1 | 1 | 1 | 0 | 0 |
| huggingface/trl | 63 | 63 | 58 | 9 | 4 | 0 | 0 | 0 | 0 | 0 |
| huggingface/datasets | 268 | 268 | 156 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| Lightning-AI/pytorch-lightning | 194 | 194 | 162 | 9 | 2 | 0 | 0 | 0 | 0 | 0 |
| keras-team/keras | 118 | 118 | 116 | 8 | 0 | 0 | 0 | 0 | 0 | 0 |
| pytorch/ao | 77 | 77 | 73 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| InternLM/lmdeploy | 67 | 67 | 56 | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| django/django | 120 | 120 | 103 | 4 | 1 | 0 | 0 | 0 | 0 | 0 |
| Qiskit/qiskit | 115 | 115 | 80 | 9 | 4 | 4 | 0 | 0 | 0 | 0 |
| python/cpython | 775 | 300 | 238 | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| ansible/ansible | 88 | 88 | 88 | 9 | 0 | 0 | 0 | 0 | 0 | 0 |
| open-telemetry/opentelemetry-python | 98 | 98 | 81 | 12 | 3 | 0 | 0 | 0 | 0 | 0 |
| frappe/erpnext | 102 | 102 | 92 | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| apache/superset | 329 | 300 | 208 | 25 | 0 | 0 | 0 | 0 | 0 | 0 |
| **all** | | **7,904** | **6,236** | **909** | **252** | **43** | **17** | **8** | **9** | **0** |

Of 252 candidate pairs, 209 conflict in git in at least one order, so git already reports them; Premise reads
only the 43 that merge cleanly in both orders. It flagged 17 of those. 8 are real and 9 are false flags. 8 of
the 9 false flags come from one pull request, diffusers #15228, which renames the scheduler test classes. Of the 26
clean pairs it did not flag, one is a real break it missed (lerobot #5163 with #5700, below).

| Flagged pair | Reading | Run |
|---|---|---|
| sglang #55218 with #49283 | real | error with both merged and not with either alone, with a driver that imports the project's module ([48828140312](https://github.com/unshDee/premise/actions/runs/48828140312)) |
| vllm-ascend #25584 with #25028 | real | error with both merged and not with either alone, with a driver that runs only the function's parameter list ([48836308521](https://github.com/unshDee/premise/actions/runs/48836308521)) |
| TensorRT-LLM #23048 with #22820 | real | error with both merged and not with either alone, with a driver that runs only the dataclass's fields ([48844879529](https://github.com/unshDee/premise/actions/runs/48844879529)) |
| TensorRT-LLM #21803 with #22507 | false flag: the methods moved to a base class A adds, and three of the four calls are on other objects | not run |
| lerobot #4778 with #5648 | real | ImportError with both merged, at test collection, and not with either alone, with the project's own test file ([48848086745](https://github.com/unshDee/premise/actions/runs/48848086745)) |
| lerobot #5359 with #5648 | real | the same ([48848094296](https://github.com/unshDee/premise/actions/runs/48848094296)) |
| lerobot #5494 with #5068 | real | TypeError with both merged and not with either alone, with the project's own tests ([48848100435](https://github.com/unshDee/premise/actions/runs/48848100435)) |
| diffusers #15228 with #7737 | real | ImportError with both merged and not with either alone, with the project's own test file ([48848487917](https://github.com/unshDee/premise/actions/runs/48848487917)) |
| diffusers #15228 with #15491, #15431, #15301, #15296, #14574 | false flag: the flagged call works; the pair breaks at other lines, which Premise did not report | the project's own tests fail with both merged on `self.assertEqual` and similar (runs below) |
| diffusers #15228 with #15416, #15003, #15300 | false flag: the flagged call works and the pair does not break | the project's own tests pass with both merged (runs below) |
| peft #4250 with #4064 | real | AttributeError with both merged and not with either alone, with the project's own tests ([48849277960](https://github.com/unshDee/premise/actions/runs/48849277960)) |

The first three real pairs were not run with the project's own tests. B's line needs an AMD GPU (sglang), an Ascend
NPU (vllm-ascend) or the CUDA build of the project to import (TensorRT-LLM), and the runner is a CPU-only Linux
machine. The sglang driver runs the project's own code on the path to the call; the other two run only the definition
as merged, so they show what reading already shows (the call does not bind), not that the line is reached in use. The
lerobot, diffusers and peft pairs were run with the project's own tests, installed from the merged tree on CPU.

## The flagged pairs

Commits and tree ids are in [heldout.jsonl](heldout.jsonl). Both pull requests of the sglang, vllm-ascend,
TensorRT-LLM and lerobot pairs were open, not drafts, with the recorded heads, when they were read (sglang 17:33,
vllm-ascend 18:26, TensorRT-LLM 19:16, lerobot 19:30 CET; two lerobot heads moved later, noted below). The diffusers and
peft pairs were run on the commits recorded by the scan, within minutes of it, and not looked up again. Both merge
orders gave the same tree for every pair except peft (noted below). "Reached from" is given where the report shows
it.

### 1. sgl-project/sglang #55218 (A) with #49283 (B): real

- A: [#55218](https://github.com/sgl-project/sglang/pull/55218) "[Feat] [NVIDIA] deepseek-v4.1-flash: Enable MegaMHC
  for CP prefill and decode on SM90". B: [#49283](https://github.com/sgl-project/sglang/pull/49283) "[Perf] [AMD]
  deepseek-v4.1: Run the closed mHC seams through Mega-mHC in prefill".
- Tip `13e05b54003749cfd2763d612cc52fd68e82f0ff`, A `eae6630c5728`, B `d5a289024eb9`, merged tree `73e65112babf`.
- `python/sglang/srt/models/deepseek_v4_mhc.py#_can_use_mega_mhc`. A adds a required parameter:

      before: def _can_use_mega_mhc(cfg: HcConfig) -> bool:
      on A:   def _can_use_mega_mhc(cfg: HcConfig, is_decode: Optional[bool]) -> bool:

- B adds `can_use_mega_closed_seam`, which calls `_can_use_mega_mhc(hc.cfg)` (line 853 on B, 908 in the merged tree).
- `premise check`: does not fit, "now requires `is_decode`" (exit 1). Independent check: does not fit, "missing a
  required argument: 'is_decode'".
- Reached from: `python/sglang/srt/models/deepseek_v4_platform_stage.py`
  `NonCudaDecoderMixin._mega_closed_seam() → can_use_mega_closed_seam() → old _can_use_mega_mhc()`.
- Reading: `is_decode` has no default and nothing else in reach makes the call fit. The call is written
  `_is_hip and _can_use_mega_mhc(hc.cfg) and ...`, so it runs only on ROCm (AMD GPUs). There the decoder layer's
  `_mega_closed_seam` property raises the TypeError, and so does B's own test
  `test_closed_seam_gate_needs_the_switch_and_a_fusable_norm`, which is skipped unless the machine is ROCm gfx950.

| Tree | Exit | Output |
|---|---|---|
| base+A | 1 | `AttributeError: module 'sglang.srt.models.deepseek_v4_mhc' has no attribute 'can_use_mega_closed_seam'` (B's function is not in this tree) |
| base+B | 0 | `can_use_mega_closed_seam: False` |
| base+A+B | 1 | `TypeError: _can_use_mega_mhc() missing 1 required positional argument: 'is_decode'` at `python/sglang/srt/models/deepseek_v4_mhc.py:908` |

[Run 48828140312](https://github.com/unshDee/premise/actions/runs/48828140312), Python 3.12, setup
`cd python && cp pyproject_cpu.toml pyproject.toml && uv pip install -e . --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match`
(sglang's own CPU package description). The driver, written by the session and not a test of the project, runs as
`python -X faulthandler -c "..."`:

```python
import importlib, os, sys, traceback, types
from unittest import mock
from types import SimpleNamespace

def stub(name):  # a GPU kernel package not installed on the CPU runner: a module whose every attribute is a mock
    m = types.ModuleType(name); m.__path__ = []; m.__getattr__ = lambda attr: mock.MagicMock(name=f"{name}.{attr}")
    sys.modules[name] = m

stubbed = []
for _ in range(40):
    try:
        mhc = importlib.import_module("sglang.srt.models.deepseek_v4_mhc"); break
    except ModuleNotFoundError as e:
        if e.name is None or e.name.split(".")[0] == "sglang": raise
        for k in [k for k in sys.modules if k == "sglang" or k.startswith("sglang.")]: del sys.modules[k]
        stub(e.name); stubbed.append(e.name)
print("stubbed:", stubbed)
print("has can_use_mega_closed_seam:", hasattr(mhc, "can_use_mega_closed_seam"))
mhc._is_hip = True  # the line B adds runs only on ROCm; set the module flag to reach it on a CPU runner
cfg = mhc.HcConfig(mult=4, sinkhorn_iters=20, eps=1e-6, rms_eps=1e-6, hidden=5120, pre_from_prev=True, cp_prefill=False)
try:
    print("can_use_mega_closed_seam:", mhc.can_use_mega_closed_seam(SimpleNamespace(cfg=cfg, norm=None)), flush=True)
except Exception:
    traceback.print_exc(file=sys.stdout); sys.stdout.flush(); os._exit(1)
sys.stdout.flush(); os._exit(0)
```

Two things in it are not as in real use. `sgl_kernel` (sglang's CUDA kernel package) is not installed on a CPU runner
and is imported when the module loads, so the driver puts a stand-in module in its place; neither function on the path
uses it. And the line runs only on ROCm, so the driver sets the module's `_is_hip` flag. Earlier runs of this pair are
not counted: [48826517129](https://github.com/unshDee/premise/actions/runs/48826517129) stopped at
`ModuleNotFoundError: No module named 'sgl_kernel'` in all three trees; in
[48826960249](https://github.com/unshDee/premise/actions/runs/48826960249) and
[48827450943](https://github.com/unshDee/premise/actions/runs/48827450943) an apostrophe in a comment of the driver ended
the shell quoting, so the driver stopped before the call and every tree exited 0; 48828066272 was cancelled for the
same reason.

### 2. vllm-project/vllm-ascend #25584 (A) with #25028 (B): real

- A: [#25584](https://github.com/vllm-project/vllm-ascend/pull/25584) "[Refactor][V2] Restore upstream
  prepare_dummy_attn contract and remove skip_ring_state_update ContextVar". B:
  [#25028](https://github.com/vllm-project/vllm-ascend/pull/25028) "[Performance][Qwen4Exp] Fuse QSA indexer metadata
  construction on Ascend".
- Tip `5516c27786888e394d14fe1d837a8d48a0941045`, A `fdc333c54b9d`, B `c81723b5d02c`, merged tree `9796bf677420`.
- `vllm_ascend/worker/v2/attn_utils.py#build_attn_metadata`, keyword-only parameters: A removes
  `skip_ring_state_update`, and the function has no `**kwargs`.
- B adds the test `test_finalize_shared_work_before_step_preparation` in
  `tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_qsa_indexer_metadata.py`, which imports
  `build_attn_metadata` at module level and calls it at line 265 with `skip_ring_state_update=False`.
- `premise check`: does not fit, "no longer takes `skip_ring_state_update`" (exit 1). Independent check: does not fit,
  "got an unexpected keyword argument 'skip_ring_state_update'". No "Reached from" (the call is in a test).
- Reading: the test raises `TypeError: build_attn_metadata() got an unexpected keyword argument
  'skip_ring_state_update'` on both of its parametrized runs. It is a nightly end-to-end test on an Ascend NPU.

| Tree | Exit | Output |
|---|---|---|
| base+A | 4 | test file not in this tree (B adds it) |
| base+B | 0 | the call at line 265 binds |
| base+A+B | 1 | `TypeError: build_attn_metadata() got an unexpected keyword argument 'skip_ring_state_update'` |

[Run 48836308521](https://github.com/unshDee/premise/actions/runs/48836308521), Python 3.12, setup `true`. The test
imports `vllm_ascend`, which needs `torch_npu` and the vllm build vllm-ascend pins, so the project was not installed.
The driver, written by the session, takes the definition as merged in each tree, keeps its parameter list (names,
order, which have defaults, `*`), drops annotations, default values and body, and calls it with the arguments of B's
call as written:

```python
import ast, pathlib, sys
test = pathlib.Path("tests/e2e/nightly/single_node/ops/singlecard_ops/triton/test_qsa_indexer_metadata.py")
if not test.exists():
    print("test file not in this tree"); sys.exit(4)
path = "vllm_ascend/worker/v2/attn_utils.py"
fn = next(n for n in ast.parse(pathlib.Path(path).read_text()).body
          if isinstance(n, ast.FunctionDef) and n.name == "build_attn_metadata")
a = fn.args  # keep the parameter list as written; drop annotations, defaults values, decorators and body
for p in a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]:
    p.annotation = None
a.defaults = [ast.Constant(None) for _ in a.defaults]
a.kw_defaults = [None if d is None else ast.Constant(None) for d in a.kw_defaults]
fn.returns, fn.decorator_list, fn.body = None, [], [ast.Return(ast.Constant(None))]
ns = {}
exec(compile(ast.fix_missing_locations(ast.Module([fn], [])), path, "exec"), ns)
for c in ast.walk(ast.parse(test.read_text())):
    if isinstance(c, ast.Call) and getattr(c.func, "id", None) == "build_attn_metadata":
        print("call at", test, "line", c.lineno, flush=True)
        ns["build_attn_metadata"](*[None] * len(c.args), **{k.arg: None for k in c.keywords})
        print("binds", flush=True)
```

### 3. NVIDIA/TensorRT-LLM #23048 (A) with #22820 (B): real

- A: [#23048](https://github.com/NVIDIA/TensorRT-LLM/pull/23048) "[None][fix] Keep GEN preemption with multimodal item
  scheduling and size mRoPE state for every request slot". B:
  [#22820](https://github.com/NVIDIA/TensorRT-LLM/pull/22820) "[https://nvbugs/6858814][fix] Populate compiled HELIX
  attention outputs".
- Tip `586034bace60c3a2657413424a94bf3444fa132c`, A `d13d383400f6`, B `b19b8304310d`, merged tree `11fb912a2fe5`.
- `tensorrt_llm/_torch/pyexecutor/cuda_graph_runner.py#CUDAGraphRunnerConfig`, a `@dataclass`. A adds the field
  `num_seq_slots: int`, with no default, before `spec_config`.
- B adds two calls that pass every other required field by keyword and not `num_seq_slots`:
  `tests/unittest/_torch/pyexecutor/engine/runners/decoder/test_graphs.py:53` (in a helper used by tests marked
  `cpu_only`) and `tests/unittest/_torch/attention/test_flashinfer_attention.py:1164`.
- `premise check`: does not fit, "now requires `num_seq_slots`" (exit 1). Independent check: cannot tell,
  "CUDAGraphRunnerConfig has no readable __init__" (it does not read dataclass fields). One check said it does not
  fit and the other could not tell, so the pair was reported as breaking.
- Reading: both calls raise `TypeError: CUDAGraphRunnerConfig.__init__() missing 1 required positional argument:
  'num_seq_slots'`. No `__post_init__`, base class or other definition changes that.

| Tree | Exit | Output |
|---|---|---|
| base+A | 0 | no call to `CUDAGraphRunnerConfig` in the two files (B adds them) |
| base+B | 0 | both calls bind |
| base+A+B | 1 | `TypeError: CUDAGraphRunnerConfig.__init__() missing 1 required positional argument: 'num_seq_slots'`, at both calls |

[Run 48844879529](https://github.com/unshDee/premise/actions/runs/48844879529), Python 3.12, setup `true`. TensorRT-LLM
needs its CUDA build to import, so the project was not installed. The driver, written by the session, makes a
dataclass with the class's fields as merged (names, order, which have defaults) and calls it with the arguments of
every `CUDAGraphRunnerConfig` call in the two files:

```python
import ast, dataclasses, pathlib, sys
path = "tensorrt_llm/_torch/pyexecutor/cuda_graph_runner.py"
cls = next(n for n in ast.parse(pathlib.Path(path).read_text()).body
           if isinstance(n, ast.ClassDef) and n.name == "CUDAGraphRunnerConfig")
fields = [ast.AnnAssign(target=s.target, annotation=ast.Constant("object"),
                        value=None if s.value is None else ast.Constant(None), simple=1)
          for s in cls.body if isinstance(s, ast.AnnAssign)]
cls.body, cls.decorator_list, cls.bases, cls.keywords = fields, [], [], []
ns = {}  # the dataclass fields in their order, with every default kept as a default
exec(compile(ast.fix_missing_locations(ast.Module([cls], [])), path, "exec"), ns)
Config = dataclasses.dataclass(ns["CUDAGraphRunnerConfig"])
failed = 0
for test in ("tests/unittest/_torch/pyexecutor/engine/runners/decoder/test_graphs.py",
             "tests/unittest/_torch/attention/test_flashinfer_attention.py"):
    for c in ast.walk(ast.parse(pathlib.Path(test).read_text())):
        if isinstance(c, ast.Call) and getattr(c.func, "id", None) == "CUDAGraphRunnerConfig":
            try:
                Config(*[None] * len(c.args), **{k.arg: None for k in c.keywords if k.arg})
                print(test, "line", c.lineno, "binds")
            except TypeError as e:
                failed += 1
                print(test, "line", c.lineno, "TypeError:", e)
sys.exit(1 if failed else 0)
```

### 4. NVIDIA/TensorRT-LLM #21803 (A) with #22507 (B): false flag

- A: [#21803](https://github.com/NVIDIA/TensorRT-LLM/pull/21803) "[None][feat] serve: shared and durable sharded JSONL
  record writers". B: [#22507](https://github.com/NVIDIA/TensorRT-LLM/pull/22507) "[None][fix] Runtime and serving
  fixes: recompute replay, stream errors, frontend drain, VMM unmap".
- Tip `586034bace60`, A `584761fb4469`, B `7227d4c34e01`, merged tree `b36b47dfacdc`.
- Reported: A removes `start()` and `close()` of `PerfMetricsJsonlWriter` (`tensorrt_llm/serve/perf_metrics.py`), and
  B adds four calls in `tensorrt_llm/serve/openai_server.py`: `self._perf_metrics_writer.close()`,
  `self._launcher_socket_server.start()`, `self._launcher_forwarder.close()` and `self.resource_governor.close()`.
- `premise check`: does not fit, "graded broken", on all four (exit 1). Independent check: cannot tell, "call through
  an expression", on all four.
- Reading: A does not remove the methods. It moves them into a new base class, `JsonlRecordWriter` in
  `tensorrt_llm/serve/_base/jsonl_writer.py` (`async def start` at line 102, `async def close` at 142), and
  `PerfMetricsJsonlWriter` inherits from it in the merged tree, so `self._perf_metrics_writer.close()` works. The other
  three calls are on other objects (`_LauncherSocketServer`, `LauncherForwarder`, `ResourceGovernor`) and never reach
  `PerfMetricsJsonlWriter`.

### 5. huggingface/lerobot #4778 and #5359 (A), each with #5648 (B): real

- A: [#4778](https://github.com/huggingface/lerobot/pull/4778) "feat(policies): load GR00T fine-tunes without NVIDIA's
  base model" and [#5359](https://github.com/huggingface/lerobot/pull/5359) "feat(policies): load and run chosen parts
  of pi0.5 and GR00T N1.7". B: [#5648](https://github.com/huggingface/lerobot/pull/5648) "feat(inference): add optional
  DuoRT inference backend".
- Tip `09227cf4ec76287a2a3858645b532418b799cdf1`. #4778 `3ea12270db1d` with B `1361afb834ad`, merged tree
  `e7738eb8bab6`; #5359 `c11a6bc6b0ea` with B, merged tree `191cf22f080c`. #5359's head moved to `a8259040` after the
  scan; the run used the recorded commit.
- `src/lerobot/policies/groot/configuration_groot.py#infer_groot_n1_7_embodiment_tag`: both A's remove it.
- B adds `src/lerobot/inference/duort.py`, which imports the function at module level (line 34) and calls it at
  line 195; B's `src/lerobot/inference/__init__.py` imports `.duort`.
- `premise check`: does not fit, "graded broken" (exit 1). Independent check: cannot tell.
- Reached from: `src/lerobot/rollout/context.py` `build_rollout_context → DuoRTInferenceEngine →
  infer_groot_n1_7_embodiment_tag`, and from two of B's tests in `tests/inference/test_duort_inference.py`.
- Reading: the function is gone from the merged tree and nothing else defines it. The first error is at the import
  (line 34), before the reported call (line 195) can run, so importing `lerobot.inference` fails.

| Tree | Exit | Output |
|---|---|---|
| base+A | 4 | test file not in this tree (B adds it) |
| base+B | 0 | 4 tests collected |
| base+A+B | 2 | `ImportError: cannot import name 'infer_groot_n1_7_embodiment_tag' from 'lerobot.policies.groot.configuration_groot'`, at collection |

Runs [48848086745](https://github.com/unshDee/premise/actions/runs/48848086745) (#4778) and
[48848094296](https://github.com/unshDee/premise/actions/runs/48848094296) (#5359), same result. Python 3.12, setup
`uv pip install -e ".[test]" --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match`,
command `python -m pytest -q -p no:cacheprovider --collect-only tests/inference/test_duort_inference.py`.

### 6. huggingface/lerobot #5494 (A) with #5068 (B): real

- A: [#5494](https://github.com/huggingface/lerobot/pull/5494) "feat(configs): declare training and inference deltas
  per feature type and load past commands as observation.ac...". B:
  [#5068](https://github.com/huggingface/lerobot/pull/5068) "feat(train): opt-in DataLoader worker recycling to bound
  host memory".
- Tip `09227cf4ec76`, A `a32b113472ee`, B `4ff6426cb11f`, merged tree `b05bf5786576`.
- `src/lerobot/datasets/sampler.py#EpisodeAwareSampler`: A replaces the constructor's parameters with
  `(sample_counts, shuffle=None, seed=None)`.
- B adds `tests/training/test_worker_recycle.py`, which calls `EpisodeAwareSampler([0, 10], [10, NUM_FRAMES],
  shuffle=True, seed=7)` at line 44.
- `premise check`: does not fit, "now requires `sample_counts`" and six "no longer takes" (exit 1). Independent check:
  does not fit, "multiple values for argument 'shuffle'".
- Reached from: `test_recycle_preserves_sample_order → _make_dataloader → EpisodeAwareSampler` and
  `test_train_resume_preserves_sampler_epoch → _make_dataloader → EpisodeAwareSampler`, in B's test file.

| Tree | Exit | Output |
|---|---|---|
| base+A | 4 | test file not in this tree (B adds it) |
| base+B | 0 | 21 passed |
| base+A+B | 1 | 21 failed: 9 with `TypeError: EpisodeAwareSampler.__init__() got multiple values for argument 'shuffle'` at line 44, 12 with other errors from the same change in A (`AttributeError: 'list' object has no attribute 'items'`, `'WorkerIdentityDataset' object has no attribute 'sample_counts'`) |

[Run 48848100435](https://github.com/unshDee/premise/actions/runs/48848100435), Python 3.12, setup as above with
`.[training,test]`, command `python -m pytest -q -p no:cacheprovider --tb=short -rfE tests/training/test_worker_recycle.py`.

### 7. huggingface/diffusers #15228 (A) with nine pull requests (B): 1 real, 8 false flags

- A: [#15228](https://github.com/huggingface/diffusers/pull/15228) "[tests] move scheduler tests to use pytest", head
  `a1d50eb22aa1`. Tip `c09288269fc9aa6902686dc29c38ef6af77c8d65`. A renames each scheduler test class (for example
  `KDPM2DiscreteSchedulerTest` to `TestKDPM2DiscreteScheduler`), makes it a plain class with the mixin
  `SchedulerTesterMixin` instead of a `unittest.TestCase` subclass of `SchedulerCommonTest`, and removes
  `SchedulerCommonTest` from `tests/schedulers/test_schedulers.py`.
- Each B adds test methods to one scheduler test file. For each, the report names a method of the old class (or of
  `SchedulerCommonTest`) as removed and B's `self.get_scheduler_config(...)`, `self.check_over_configs(...)` or
  `self.dummy_model()` as the call. Commits and trees per pair are in [heldout.jsonl](heldout.jsonl).
- Every pair was run with B's test file in the three trees, Python 3.12, setup
  `uv pip install -e ".[test]" --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match`,
  command `python -m pytest -q -p no:cacheprovider --tb=short -rfE <B's test file>`.

| B | Verdict | Reading | base+A | base+B | base+A+B | Run |
|---|---|---|---|---|---|---|
| [#7737](https://github.com/huggingface/diffusers/pull/7737) | breaks | real: B's new `test_scheduler_vdm.py` subclasses `SchedulerCommonTest`, which A removes; the flagged methods come from it | 4 (no file) | 0, 28 passed | 2, `ImportError: cannot import name 'SchedulerCommonTest'` | [48848487917](https://github.com/unshDee/premise/actions/runs/48848487917) |
| [#15491](https://github.com/huggingface/diffusers/pull/15491) | cannot tell | false flag; breaks elsewhere: B's methods use `self.subTest` and `self.assertEqual` | 0, 26 passed | 0, 39 passed | 1, 3 failed, `AttributeError: 'TestEulerDiscreteScheduler' object has no attribute 'subTest'` | [48848501023](https://github.com/unshDee/premise/actions/runs/48848501023) |
| [#15431](https://github.com/huggingface/diffusers/pull/15431) | cannot tell | false flag; breaks elsewhere: `self.assertTrue`, `self.assertEqual` (B alone already fails one of its tests) | 0 | 1, 1 failed (`AssertionError` in B's own test) | 1, 2 failed, `AttributeError: ... 'assertTrue'` | [48848527058](https://github.com/unshDee/premise/actions/runs/48848527058) |
| [#15301](https://github.com/huggingface/diffusers/pull/15301) | cannot tell | false flag; breaks elsewhere: `self.assertEqual` | 0, 24 passed | 0, 35 passed | 1, 1 failed, `AttributeError: ... 'assertEqual'` | [48848553043](https://github.com/unshDee/premise/actions/runs/48848553043) |
| [#15296](https://github.com/huggingface/diffusers/pull/15296) | cannot tell | false flag; breaks elsewhere: `self.assertTrue` | 0, 13 passed | 0, 24 passed | 1, 1 failed, `AttributeError: ... 'assertTrue'` | [48848564673](https://github.com/unshDee/premise/actions/runs/48848564673) |
| [#14574](https://github.com/huggingface/diffusers/pull/14574) | cannot tell | false flag; breaks elsewhere: `self.assertRaises` | 0, 18 passed | 0, 29 passed | 1, 1 failed, `AttributeError: ... 'assertRaises'` | [48848578022](https://github.com/unshDee/premise/actions/runs/48848578022) |
| [#15416](https://github.com/huggingface/diffusers/pull/15416) | breaks | false flag; no break | 0, 52 passed | 0, 64 passed | 0, 54 passed | [48848539534](https://github.com/unshDee/premise/actions/runs/48848539534) |
| [#15003](https://github.com/huggingface/diffusers/pull/15003) | cannot tell | false flag; no break | 0, 20 passed | 0, 31 passed | 0, 21 passed | [48848513581](https://github.com/unshDee/premise/actions/runs/48848513581) |
| [#15300](https://github.com/huggingface/diffusers/pull/15300) | cannot tell | false flag; no break | 0, 53 passed | 0, 76 passed | 0, 56 passed | [48848591415](https://github.com/unshDee/premise/actions/runs/48848591415) |

- Reading for the eight false flags: in the merged tree B's methods sit in A's renamed class, which defines
  `get_scheduler_config(self, **kwargs)` itself (for example `tests/schedulers/test_scheduler_kdpm2_discrete.py:13`), so
  B's calls bind. The independent check found that definition ("other definition") on seven of them; on #15416 it could
  not tell because the call passes `**extra_config`. `premise check` graded the call against the old class's method,
  which is gone.
- In five of the eight the pair does break, at other lines: B's new methods call `unittest.TestCase` methods
  (`assertEqual`, `assertTrue`, `assertRaises`, `subTest`) that A's class no longer inherits. Premise did not report
  that cause, because those methods come from the standard library, not from the repository. They are counted as false
  flags because the line Premise names is not where the merged code fails.
- In #7737 the error is at the import of `SchedulerCommonTest` (line 5), not at the reported calls.

### 8. huggingface/peft #4250 (A) with #4064 (B): real

- A: [#4250](https://github.com/huggingface/peft/pull/4250) "FIX Delete adapter bug and redundant method". B:
  [#4064](https://github.com/huggingface/peft/pull/4064) "FEAT Add Cortex-Structural adapters for dense and MoE models".
- Tip `4461435226634ddd12b788d5a28cad6cb0f9c412`, A `7e1355915a46`, B `8f29ff12436b`, merged tree (A first)
  `eb701b4e3c52`. The two merge orders give different trees, which differ in 3 lines of `tests/test_parallelism.py`;
  the files of the call are the same in both.
- `src/peft/tuners/tuners_utils.py#BaseTunerLayer._get_available_adapters`: A removes it.
- B adds `CortexLayer.merge` in `src/peft/tuners/cortex/layer.py`, which calls `self._get_available_adapters()` at
  line 383. `CortexLayer` subclasses `BaseTunerLayer`.
- `premise check`: does not fit, "graded broken" (exit 1). Independent check: cannot tell, "not found on the class or
  its bases in reach". No "Reached from".
- Reading: no class in `CortexLayer`'s bases defines the method in the merged tree, so every merge of a Cortex adapter
  raises AttributeError.

| Tree | Exit | Output |
|---|---|---|
| base+A | 4 | test file not in this tree (B adds it) |
| base+B | 0 | 20 passed |
| base+A+B | 1 | 20 failed, all `AttributeError: 'CortexMLP' object has no attribute '_get_available_adapters'` (or `'CortexExperts'`) |

[Run 48849277960](https://github.com/unshDee/premise/actions/runs/48849277960), Python 3.12, setup as for lerobot,
command `python -m pytest -q -p no:cacheprovider --tb=short -rfE tests/test_cortex.py -k merge`.

## False flags

9 of the 17 flagged pairs. Three causes:

- TensorRT-LLM #21803 with #22507 (pair 4). `premise check` graded a method that A moved into a base class in a new
  file as removed. Its re-resolution of a function gone from its file (one of the uncommitted fixes) looks for the name
  from the merged callers; it did not follow the class's new base. It also counted `.start()` and `.close()` on three
  other attributes of the server as calls to the changed method: the receivers are attributes of `self` whose class
  the recorder does not know, and the method names are common.
- diffusers #15228 with #15491, #15431, #15301, #15296, #14574, #15003 and #15300 (pair 7). A renames each test class
  in the same file and keeps a method of the same name on the new class. `premise check` graded B's
  `self.get_scheduler_config(...)` against the old class's method, which is gone; the re-resolution did not find the
  renamed class that holds B's method in the merged file. The independent check found the definition and said it
  fits, and the command reports one "does not fit" with one "other definition" as "cannot tell".
- diffusers #15228 with #15416 (pair 7). The same, and the independent check could not tell because the call passes
  `**extra_config`; one "does not fit" with one "cannot tell" is reported as breaking.

Five of the eight diffusers false flags are pairs that do break with both merged, on `unittest.TestCase` methods A's
classes no longer inherit. A reader sent to those pairs would find a break, but not at the line named.

The rule that turns "does not fit" plus "cannot tell" into "breaks" produced 5 of the 8 real pairs (TensorRT-LLM pair 3,
the two lerobot GR00T pairs, diffusers #7737, peft) and 2 of the false flags (TensorRT-LLM pair 4, diffusers #15416).

## Pairs that merged cleanly and were not flagged

26 of the 43 clean pairs were not flagged. All were read. One is a real break that Premise missed:

- lerobot #5163 (A) with #5700 (B): **missed**. A ([#5163](https://github.com/huggingface/lerobot/pull/5163), head
  `809314531170` at the scan, since moved to `196007869cfa`) changes `VLAJEPAModel._encode_qwen(self, images,
  instructions, ...)` to `_encode_qwen(self, qwen_inputs, *, need_action_tokens, vision_grid=None)` in
  `src/lerobot/policies/vla_jepa/modeling_vla_jepa.py`. B ([#5700](https://github.com/huggingface/lerobot/pull/5700),
  `9ed499bb5564`) adds the test `test_world_model_loss_ignores_frames_past_the_episode_end`, which calls
  `policy.model._encode_qwen(inputs["images"], inputs["instructions"], need_action_tokens=True)` (lines 830 and 842 on
  B), where `policy` is a `VLAJEPAPolicy` and `VLAJEPAPolicy.__init__` sets `self.model = VLAJEPAModel(config)`.
  `premise check` had no finding on the call and the independent check said "call through an expression", so the
  command reported the pair as fitting. The receiver is an attribute of a local variable, which neither check
  resolves. [Run 48848225985](https://github.com/unshDee/premise/actions/runs/48848225985), the project's own test
  (setup `.[vla_jepa,test]`, `-k test_world_model_loss_ignores_frames_past_the_episode_end`): base+A exit 5 (no such
  test), base+B exit 0 (1 passed), base+A+B exit 1 with `TypeError: VLAJEPAModel._encode_qwen() takes 2 positional
  arguments but 3 positional arguments (and 1 keyword-only argument) were given`. Merged tree `23db905ee68e`.
- lerobot #5494 with #5628: A removes `DatasetReader.get_item`, and B calls `dataset.reader.get_item(idx)` in a test.
  A moves the method into a base class, `BaseDatasetReader` (`src/lerobot/datasets/dataset_reader.py:90`), which the
  reader still inherits. Correctly not flagged.
- diffusers #15527 with #14725 and with #14868: A removes `TestMiniMaxH3TransformerComfy.get_init_dict`; B's calls
  `self.get_init_dict()` and `super().get_init_dict()` reach `MiniMaxH3TransformerTesterConfig.get_init_dict` in the
  same file. `premise check`: fits. Correctly not flagged.
- qiskit #15857 with #17281, #17701, #16482 and #17603: A moves `Target` into Rust and removes its Python `items`,
  `keys` and `values`; every call in B's lines is `.items()`, `.keys()` or `.values()` on a dict (`runs`,
  `operations = {name: ... for name in target.operation_names}`, `pm.property_set['node_start_time']`). `premise
  check`: no finding; independent: cannot tell. Correctly not flagged.
- mlflow, 16 pairs among #28580, #28581, #28582, #28583 and #28540. The first four are a stack (each is built on the
  one before: #28581's head is an ancestor of #28582's), and each moves `SqlAlchemyStore._get_decrypted_secret` into a
  mixin, `mlflow/store/tracking/secrets/sqlalchemy_mixin.py`, that `SqlAlchemyStore` still inherits (read in the
  merged tree of #28582 with #28581; all four heads contain the commit that moves it), so the calls
  `store._get_decrypted_secret(...)` work. In the pairs with #28540 the reported method is
  `GatewaySecretInfo.to_proto`, which the stack moves out of `mlflow/entities/gateway_secrets.py`, and the call is
  `trace_info.to_proto()` on a `TraceInfo`. `premise check` said "fits" on every call and the independent check "cannot tell" (receiver
  `store` or `trace_info`). Correctly not flagged.
- Megatron-LM #8265 with #9442: A changes `Attention.forward`, and B's calls are `model.forward(input_ids=...)` on a
  `GPTModel`. `premise check`: fits; independent: cannot tell. Correctly not flagged.
- TensorRT-LLM #23391 with #23665: A removes `TestNoBatching.new_request` and `TestNoBatching.Request` from a test
  file; the independent check found B's calls reach another definition (`_NoBatchingWorkload.new_request`) or could not
  find the method, and `premise check` said fits. A moves both into a new base class, `_NoBatchingWorkload`, in the
  same file, and the merged classes that hold B's calls inherit from it. Correctly not flagged.

Pairs that conflict in git were not read, so a break among them, missed or not, would not show here.

## Limits

- At most 300 pull requests per repository, the most recently updated among those updated since 2026-11-11
  (`--limit 300 --days 30`). In sglang that is 300 of about 4,200, in vllm-ascend 300 of about 1,800, in vllm-omni
  300 of about 930, in cpython 300 of 775; in the others it is most or all of them.
- Only pairs that merge cleanly in both orders are checked. 209 of the 252 candidate pairs conflict and were not read.
- Python only, parsed and never run by the scan; a removed class used as a value, and a method called on a variable
  that is not assigned from the class or annotated with it, are not seen.
- One GitHub-hosted runner (ubuntu-latest, CPU only, Python 3.12). The sglang, vllm-ascend and TensorRT-LLM real pairs could not
  be run with the project's own tests on it (above). The sglang driver runs the project's code with one GPU package stood in for and
  the platform flag set; the vllm-ascend and TensorRT-LLM drivers run only the merged definition's parameters.
- The scan of `comfyanonymous/ComfyUI` gave 0 pull requests: GitHub's search does not follow a renamed repository.
  The scan was run again as `Comfy-Org/ComfyUI`.
- OpenHands is now mostly TypeScript: 8 of its 300 pull requests touch Python.
- Nothing of the scanned repositories was imported, installed, built or run on the local machine; the scan clones
  without blobs and fetches the blobs it reads. Nothing was written to the scanned repositories or their pull
  requests. Heads and tips move; each row holds for the commits it names.
- The last scan started at 19:56 and ended at 20:03 CET. A repository whose name has changed can fail the search: the scan of
  `comfyanonymous/ComfyUI` listed 0 pull requests with no warning, and GitHub's search refused `NVIDIA/NeMo`, which
  was then left out.
- Each flagged pair was classified by one reading and one run. The runs show the error with both merged and not with
  either alone; for the lerobot, diffusers and peft pairs they run the project's tests, for the others a driver.
- The missed pair was found by reading the clean pairs of lerobot. The clean pairs of the other repositories were read
  the same way; the pairs that conflict were not.
