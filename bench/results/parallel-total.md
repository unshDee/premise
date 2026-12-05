# Agents from one base commit, five repositories

Written by `bench/parallel.py --total` from the `parallel-<name>.json` files. One run of 16 agents on each.

| Repository | Agents that changed code | Pairs | Merge conflict | Merged cleanly, a call does not bind | Merged cleanly, a new call reaches a function the other side changed | Neither | Premise flagged | Pairs that changed the same function | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [home-assistant/core](https://github.com/home-assistant/core) | 16 of 16 | 120 | 0 | 0 | 0 | 120 | 0 | 0 | $1.85 |
| [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | 15 of 16 | 120 | 0 | 0 | 1 | 119 | 0 | 0 | $2.73 |
| [BerriAI/litellm](https://github.com/BerriAI/litellm) | 15 of 16 | 120 | 0 | 0 | 0 | 120 | 0 | 0 | $2.94 |
| [unslothai/unsloth](https://github.com/unslothai/unsloth) | 16 of 16 | 120 | 0 | 0 | 0 | 120 | 0 | 0 | $2.25 |
| [vllm-project/vllm](https://github.com/vllm-project/vllm) | 16 of 16 | 120 | 0 | 0 | 0 | 120 | 0 | 1 | $2.41 |
| Total | 78 | 600 | 0 | 0 | 1 | 599 | 0 | 1 | $12.19 |
