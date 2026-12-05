# Sixteen agents from one base commit

Written by `bench/parallel.py` from `bench/results/parallel.json`. The rule is in the
script's docstring, committed in 2792f4b before any agent ran; the agents ran
from 14c06a7.

Repository: [home-assistant/core](https://github.com/home-assistant/core), named with `--repo`, one of the five in `frequency.json`.
Base: [fd864375b0](https://github.com/home-assistant/core/commit/fd864375b04b2b4ed1d6c383a4bd8b0293d6e809), the last commit on `dev` before 2026-11-12T00:00:00Z.
Package: `homeassistant/`. PRs looked at in merge order: 18, kept 16.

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
| t1 | [#192151](https://github.com/home-assistant/core/pull/192151) Add action enums to netatmo | 238 | $0.32 | 31 | changed code | 6 |
| t2 | [#191951](https://github.com/home-assistant/core/pull/191951) Add action enums to LG webOS TV | 87 | $0.14 | 8 | changed code | 4 |
| t3 | [#191983](https://github.com/home-assistant/core/pull/191983) Add action enums to unifi_access | 93 | $0.11 | 11 | changed code | 4 |
| t4 | [#192138](https://github.com/home-assistant/core/pull/192138) Migrate Actions to enum for vesync | 32 | $0.09 | 17 | changed code | 3 |
| t5 | [#192159](https://github.com/home-assistant/core/pull/192159) Add action enums to rainbird | 34 | $0.06 | 8 | changed code | 3 |
| t6 | [#192161](https://github.com/home-assistant/core/pull/192161) Add action enums to rfxtrx | 24 | $0.06 | 8 | changed code | 2 |
| t7 | [#191847](https://github.com/home-assistant/core/pull/191847) Return not found for held LL-HLS requests after stream output cleanup | 56 | $0.09 | 12 | changed code | 2 |
| t8 | [#192100](https://github.com/home-assistant/core/pull/192100) Reject input_text.set_value values that violate the pattern | 39 | $0.08 | 10 | changed code | 2 |
| t9 | [#192169](https://github.com/home-assistant/core/pull/192169) Add action enums to roon | 18 | $0.06 | 11 | changed code | 2 |
| t10 | [#192168](https://github.com/home-assistant/core/pull/192168) Add action enums to roku | 25 | $0.06 | 10 | changed code | 2 |
| t11 | [#192167](https://github.com/home-assistant/core/pull/192167) Add action enums to risco | 57 | $0.13 | 20 | changed code | 3 |
| t12 | [#192166](https://github.com/home-assistant/core/pull/192166) Add action enums to homematic | 236 | $0.33 | 23 | changed code | 4 |
| t13 | [#192170](https://github.com/home-assistant/core/pull/192170) Register the RainMachine actions unconditionally | 2 | $0.02 | 4 | changed code | 1 |
| t14 | [#192160](https://github.com/home-assistant/core/pull/192160) Add action enums to renson | 62 | $0.08 | 9 | changed code | 2 |
| t15 | [#192158](https://github.com/home-assistant/core/pull/192158) Add action enums to rachio | 106 | $0.13 | 15 | changed code | 3 |
| t16 | [#192157](https://github.com/home-assistant/core/pull/192157) Add action enums to radarr | 75 | $0.08 | 9 | changed code | 3 |

Total cost: $1.85.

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
| t1 and t2 | unrelated | no | - | t1 on t2: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t3 | unrelated | no | - | t1 on t3: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)`; t3 on t1: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t1 and t4 | unrelated | no | - | t1 on t4: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t5 | unrelated | no | - | t1 on t5: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t6 | unrelated | no | - | t1 on t6: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t7 | unrelated | no | - | t1 on t7: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t8 | unrelated | no | - | t1 on t8: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t9 | unrelated | no | - | t1 on t9: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t10 | unrelated | no | - | t1 on t10: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t11 | unrelated | no | - | t1 on t11: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)`; t11 on t1: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t1 and t12 | unrelated | no | - | t1 on t12: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t13 | unrelated | no | - | t1 on t13: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t14 | unrelated | no | - | t1 on t14: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t15 | unrelated | no | - | t1 on t15: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)`; t15 on t1: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t1 and t16 | unrelated | no | - | t1 on t16: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t2 and t3 | unrelated | no | - | t3 on t2: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t2 and t4 | unrelated | no | - | nothing |
| t2 and t5 | unrelated | no | - | nothing |
| t2 and t6 | unrelated | no | - | nothing |
| t2 and t7 | unrelated | no | - | nothing |
| t2 and t8 | unrelated | no | - | nothing |
| t2 and t9 | unrelated | no | - | nothing |
| t2 and t10 | unrelated | no | - | nothing |
| t2 and t11 | unrelated | no | - | t11 on t2: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t2 and t12 | unrelated | no | - | nothing |
| t2 and t13 | unrelated | no | - | nothing |
| t2 and t14 | unrelated | no | - | nothing |
| t2 and t15 | unrelated | no | - | t15 on t2: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t2 and t16 | unrelated | no | - | nothing |
| t3 and t4 | unrelated | no | - | t3 on t4: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t5 | unrelated | no | - | t3 on t5: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t6 | unrelated | no | - | t3 on t6: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t7 | unrelated | no | - | t3 on t7: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t8 | unrelated | no | - | t3 on t8: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t9 | unrelated | no | - | t3 on t9: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t10 | unrelated | no | - | t3 on t10: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t11 | unrelated | no | - | t3 on t11: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)`; t11 on t3: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t3 and t12 | unrelated | no | - | t3 on t12: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t13 | unrelated | no | - | t3 on t13: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t14 | unrelated | no | - | t3 on t14: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t3 and t15 | unrelated | no | - | t3 on t15: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)`; t15 on t3: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t3 and t16 | unrelated | no | - | t3 on t16: `homeassistant/helpers/service.py#async_get_device_and_config_entry (changed elsewhere)` |
| t4 and t5 | unrelated | no | - | nothing |
| t4 and t6 | unrelated | no | - | nothing |
| t4 and t7 | unrelated | no | - | nothing |
| t4 and t8 | unrelated | no | - | nothing |
| t4 and t9 | unrelated | no | - | nothing |
| t4 and t10 | unrelated | no | - | nothing |
| t4 and t11 | unrelated | no | - | t11 on t4: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t4 and t12 | unrelated | no | - | nothing |
| t4 and t13 | unrelated | no | - | nothing |
| t4 and t14 | unrelated | no | - | nothing |
| t4 and t15 | unrelated | no | - | t15 on t4: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t4 and t16 | unrelated | no | - | nothing |
| t5 and t6 | unrelated | no | - | nothing |
| t5 and t7 | unrelated | no | - | nothing |
| t5 and t8 | unrelated | no | - | nothing |
| t5 and t9 | unrelated | no | - | nothing |
| t5 and t10 | unrelated | no | - | nothing |
| t5 and t11 | unrelated | no | - | t11 on t5: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t5 and t12 | unrelated | no | - | nothing |
| t5 and t13 | unrelated | no | - | nothing |
| t5 and t14 | unrelated | no | - | nothing |
| t5 and t15 | unrelated | no | - | t15 on t5: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t5 and t16 | unrelated | no | - | nothing |
| t6 and t7 | unrelated | no | - | nothing |
| t6 and t8 | unrelated | no | - | nothing |
| t6 and t9 | unrelated | no | - | nothing |
| t6 and t10 | unrelated | no | - | nothing |
| t6 and t11 | unrelated | no | - | t11 on t6: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t6 and t12 | unrelated | no | - | nothing |
| t6 and t13 | unrelated | no | - | nothing |
| t6 and t14 | unrelated | no | - | nothing |
| t6 and t15 | unrelated | no | - | t15 on t6: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t6 and t16 | unrelated | no | - | nothing |
| t7 and t8 | unrelated | no | - | nothing |
| t7 and t9 | unrelated | no | - | nothing |
| t7 and t10 | unrelated | no | - | nothing |
| t7 and t11 | unrelated | no | - | t11 on t7: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t7 and t12 | unrelated | no | - | nothing |
| t7 and t13 | unrelated | no | - | nothing |
| t7 and t14 | unrelated | no | - | nothing |
| t7 and t15 | unrelated | no | - | t15 on t7: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t7 and t16 | unrelated | no | - | nothing |
| t8 and t9 | unrelated | no | - | nothing |
| t8 and t10 | unrelated | no | - | nothing |
| t8 and t11 | unrelated | no | - | t11 on t8: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t8 and t12 | unrelated | no | - | nothing |
| t8 and t13 | unrelated | no | - | nothing |
| t8 and t14 | unrelated | no | - | nothing |
| t8 and t15 | unrelated | no | - | t15 on t8: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t8 and t16 | unrelated | no | - | nothing |
| t9 and t10 | unrelated | no | - | nothing |
| t9 and t11 | unrelated | no | - | t11 on t9: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t9 and t12 | unrelated | no | - | nothing |
| t9 and t13 | unrelated | no | - | nothing |
| t9 and t14 | unrelated | no | - | nothing |
| t9 and t15 | unrelated | no | - | t15 on t9: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t9 and t16 | unrelated | no | - | nothing |
| t10 and t11 | unrelated | no | - | t11 on t10: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t10 and t12 | unrelated | no | - | nothing |
| t10 and t13 | unrelated | no | - | nothing |
| t10 and t14 | unrelated | no | - | nothing |
| t10 and t15 | unrelated | no | - | t15 on t10: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t10 and t16 | unrelated | no | - | nothing |
| t11 and t12 | unrelated | no | - | t11 on t12: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t11 and t13 | unrelated | no | - | t11 on t13: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t11 and t14 | unrelated | no | - | t11 on t14: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t11 and t15 | unrelated | no | - | t11 on t15: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)`; t15 on t11: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t11 and t16 | unrelated | no | - | t11 on t16: `homeassistant/util/dt.py#parse_datetime (changed elsewhere)` |
| t12 and t13 | unrelated | no | - | nothing |
| t12 and t14 | unrelated | no | - | nothing |
| t12 and t15 | unrelated | no | - | t15 on t12: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t12 and t16 | unrelated | no | - | nothing |
| t13 and t14 | unrelated | no | - | nothing |
| t13 and t15 | unrelated | no | - | t15 on t13: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t13 and t16 | unrelated | no | - | nothing |
| t14 and t15 | unrelated | no | - | t15 on t14: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
| t14 and t16 | unrelated | no | - | nothing |
| t15 and t16 | unrelated | no | - | t15 on t16: `homeassistant/helpers/dispatcher.py#async_dispatcher_connect (touched)` |
