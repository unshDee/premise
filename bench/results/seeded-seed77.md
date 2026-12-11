# Seeded test: mechanical changes on real code

Second seed, 77, drawn after the four fixes: run folder `bench/run/seeded/seed77`. Its cases are not committed; `bench/results/seeded.json` holds the first seed's cases.

This is a seeded test. Every break below was made by `bench/seeded.py`, mechanically, on real code
at a pinned commit; none of them happened. It measures how much of real Python code the recorder and
`premise check --from-git` handle correctly, by kind of change. It does not measure how often such a
break happens. Design, truth rule and drop rules: the docstring of `bench/seeded.py`. Every case:
`bench/results/seeded.json`.

Seed 77, 60 sites per repository, 13 repositories, 4505 cases run.

Time per case (one direction, record + check): median 0.31 s, 90th percentile 0.42 s, run 3 at a time.

## By kind of change (branch B, with the new call, checked against a base that has A)

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| remove_param | 424 (100%) | 0 | 424 | 0 (-) | 0 |
| add_required_param | 606 (100%) | 0 | 606 | 0 (-) | 0 |
| rename_keyword_param | 101 (100%) | 0 | 101 | 0 (-) | 0 |
| remove_function | 694 (100%) | 0 | 694 | 0 (-) | 0 |
| rename_function | 694 (100%) | 0 | 694 | 0 (-) | 0 |
| add_default_param | 0 (-) | 0 | 0 | 0 (0%) | 606 |
| rename_positional_param | 0 (-) | 0 | 0 | 0 (0%) | 425 |
| body_noop | 0 (-) | 0 | 0 | 0 (0%) | 604 |
| docstring_only | 0 (-) | 0 | 0 | 0 (0%) | 351 |
| **all** | 2519 (100%) | 0 | 2519 | 0 (0%) | 1986 |

## By kind of change, other direction (branch A checked against a base that has B's call)

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| remove_param | 119 (100%) | 0 | 119 | 0 (-) | 0 |
| add_required_param | 161 (100%) | 0 | 161 | 0 (-) | 0 |
| rename_keyword_param | 28 (100%) | 0 | 28 | 0 (-) | 0 |
| remove_function | 158 (100%) | 0 | 158 | 0 (-) | 0 |
| rename_function | 170 (100%) | 0 | 170 | 0 (-) | 0 |
| add_default_param | 0 (-) | 0 | 0 | 0 (0%) | 159 |
| rename_positional_param | 0 (-) | 0 | 0 | 0 (0%) | 115 |
| body_noop | 0 (-) | 0 | 0 | 0 (0%) | 153 |
| docstring_only | 0 (-) | 0 | 0 | 0 (0%) | 84 |
| **all** | 636 (100%) | 0 | 636 | 0 (0%) | 511 |

## By repository

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| BerriAI/litellm | 197 (100%) | 0 | 197 | 0 (0%) | 140 |
| PrefectHQ/prefect | 169 (100%) | 0 | 169 | 0 (0%) | 110 |
| Textualize/textual | 189 (100%) | 0 | 189 | 0 (0%) | 175 |
| celery/celery | 191 (100%) | 0 | 191 | 0 (0%) | 175 |
| mitmproxy/mitmproxy | 180 (100%) | 0 | 180 | 0 (0%) | 138 |
| neo4j/neo4j-graphrag-python | 181 (100%) | 0 | 181 | 0 (0%) | 119 |
| pallets/flask | 204 (100%) | 0 | 204 | 0 (0%) | 180 |
| paperless-ngx/paperless-ngx | 198 (100%) | 0 | 198 | 0 (0%) | 162 |
| pydantic/pydantic | 192 (100%) | 0 | 192 | 0 (0%) | 145 |
| pydantic/pydantic-ai | 197 (100%) | 0 | 197 | 0 (0%) | 136 |
| pytest-dev/pytest | 205 (100%) | 0 | 205 | 0 (0%) | 183 |
| python/mypy | 212 (100%) | 0 | 212 | 0 (0%) | 177 |
| scikit-learn/scikit-learn | 204 (100%) | 0 | 204 | 0 (0%) | 146 |
| **all** | 2519 (100%) | 0 | 2519 | 0 (0%) | 1986 |

## By kind of target

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| class | 535 (100%) | 0 | 535 | 0 (0%) | 189 |
| function | 1160 (100%) | 0 | 1160 | 0 (0%) | 991 |
| method | 824 (100%) | 0 | 824 | 0 (0%) | 806 |
| **all** | 2519 (100%) | 0 | 2519 | 0 (0%) | 1986 |

## By how B makes the call

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| bound | 651 (100%) | 0 | 651 | 0 (0%) | 622 |
| import | 1798 (100%) | 0 | 1798 | 0 (0%) | 1296 |
| self | 70 (100%) | 0 | 70 | 0 (0%) | 68 |
| **all** | 2519 (100%) | 0 | 2519 | 0 (0%) | 1986 |

## What Premise said, by kind of change

Verdict on the finding for the target from B's file (`none`: no finding for it).

| Kind | broken | changed | changed elsewhere | touched | none |
| --- | --- | --- | --- | --- | --- |
| remove_param | 424 | 0 | 0 | 0 | 0 |
| add_required_param | 606 | 0 | 0 | 0 | 0 |
| rename_keyword_param | 101 | 0 | 0 | 0 | 0 |
| remove_function | 694 | 0 | 0 | 0 | 0 |
| rename_function | 694 | 0 | 0 | 0 | 0 |
| add_default_param | 0 | 0 | 0 | 606 | 0 |
| rename_positional_param | 0 | 0 | 0 | 425 | 0 |
| body_noop | 0 | 0 | 0 | 604 | 0 |
| docstring_only | 0 | 0 | 0 | 351 | 0 |

## Skipped and dropped

Skipped: the change cannot be applied to that site, or after it the call does not do what the kind
says (a breaking change after which the call still binds, a control after which it does not).
Dropped: the standard library cannot decide whether the call binds, or git's merge conflicts.

| Kind | Run | Skipped | Dropped | Error |
| --- | --- | --- | --- | --- |
| remove_param | 424 | 182 | 174 | 0 |
| add_required_param | 606 | 0 | 174 | 0 |
| rename_keyword_param | 101 | 505 | 174 | 0 |
| remove_function | 694 | 3 | 83 | 0 |
| rename_function | 694 | 3 | 83 | 0 |
| add_default_param | 606 | 0 | 174 | 0 |
| rename_positional_param | 425 | 181 | 174 | 0 |
| body_noop | 604 | 2 | 174 | 0 |
| docstring_only | 351 | 255 | 174 | 0 |

| Status | Reason | Cases | Kinds |
| --- | --- | --- | --- |
| dropped | class has no __init__ of its own | 525 | remove_param 75, add_required_param 75, rename_keyword_param 75, add_default_param 75, rename_positional_param 75, body_noop 75, docstring_only 75 |
| dropped | class has a decorator (dataclass) | 245 | remove_param 35, add_required_param 35, rename_keyword_param 35, add_default_param 35, rename_positional_param 35, body_noop 35, docstring_only 35 |
| dropped | a base or __getattr__ would still supply the name | 100 | remove_function 50, rename_function 50 |
| dropped | decorator validate_params | 49 | remove_param 7, add_required_param 7, rename_keyword_param 7, add_default_param 7, rename_positional_param 7, body_noop 7, docstring_only 7 |
| dropped | class has a base outside the repository and the standard library | 48 | remove_function 24, rename_function 24 |
| dropped | decorator _fit_context | 42 | remove_param 6, add_required_param 6, rename_keyword_param 6, add_default_param 6, rename_positional_param 6, body_noop 6, docstring_only 6 |
| dropped | decorator setupmethod | 35 | remove_param 5, add_required_param 5, rename_keyword_param 5, add_default_param 5, rename_positional_param 5, body_noop 5, docstring_only 5 |
| dropped | class base changes how it is called | 28 | remove_param 4, add_required_param 4, rename_keyword_param 4, add_default_param 4, rename_positional_param 4, body_noop 4, docstring_only 4 |
| dropped | class has a decorator (auto) | 28 | remove_param 4, add_required_param 4, rename_keyword_param 4, add_default_param 4, rename_positional_param 4, body_noop 4, docstring_only 4 |
| dropped | *args or **kwargs at the call | 28 | remove_param 4, add_required_param 4, rename_keyword_param 4, add_default_param 4, rename_positional_param 4, body_noop 4, docstring_only 4 |
| dropped | class has a decorator (final) | 28 | remove_param 4, add_required_param 4, rename_keyword_param 4, add_default_param 4, rename_positional_param 4, body_noop 4, docstring_only 4 |
| dropped | decorator command | 21 | remove_param 3, add_required_param 3, rename_keyword_param 3, add_default_param 3, rename_positional_param 3, body_noop 3, docstring_only 3 |
| dropped | decorator db_injector | 21 | remove_param 3, add_required_param 3, rename_keyword_param 3, add_default_param 3, rename_positional_param 3, body_noop 3, docstring_only 3 |
| dropped | decorator deprecated | 21 | remove_param 3, add_required_param 3, rename_keyword_param 3, add_default_param 3, rename_positional_param 3, body_noop 3, docstring_only 3 |
| dropped | module defines __getattr__ | 18 | remove_function 9, rename_function 9 |
| dropped | decorator step | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator perpetual_service | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator inject_client | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator task | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator validate_call | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator available_if | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator patch | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator get | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator async_dispatch | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | class has a decorator (with_unique_field) | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator rate_limit_handler | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator shared_task | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator register | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | class has a decorator (deprecated) | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator hookimpl | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| skipped | the call passes no parameter by keyword | 501 | rename_keyword_param 501 |
| skipped | no docstring | 254 | docstring_only 254 |
| skipped | the call passes no parameter by position | 181 | rename_positional_param 181 |
| skipped | the call passes no named parameter | 129 | remove_param 129 |
| skipped | the call still binds after the change | 57 | remove_param 53, rename_keyword_param 4 |
| skipped | special method | 6 | remove_function 3, rename_function 3 |
| skipped | body on the header line | 2 | body_noop 1, docstring_only 1 |
| skipped | edit does not parse | 1 | body_noop 1 |

Sites dropped while drawing the sample (no case made for them):

| Reason | Sites |
| --- | --- |
| name bound more than once in its scope | 9 |
| B's copied call does not resolve to the same function | 1 |

## Cross-file calls the recorder resolves

| Repository | Commit | Files | Call nodes | Resolved to another file | Bare-name proxy | resolved | Attribute proxy | resolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BerriAI/litellm | f21a4559f | 9920 | 1172198 | 233930 | 206449 | 183534 (89%) | 222307 | 47170 (21%) |
| PrefectHQ/prefect | 69156debf | 1961 | 178927 | 41768 | 26928 | 25680 (95%) | 43374 | 15172 (35%) |
| Textualize/textual | 06dbeef4b | 987 | 32396 | 10898 | 7563 | 7270 (96%) | 9456 | 3438 (36%) |
| celery/celery | 3546e947c | 459 | 47924 | 7701 | 4663 | 4433 (95%) | 12292 | 2728 (22%) |
| mitmproxy/mitmproxy | 046618526 | 584 | 29242 | 10462 | 3285 | 3042 (93%) | 10366 | 7086 (68%) |
| neo4j/neo4j-graphrag-python | 16dac4ccc | 361 | 13543 | 4400 | 3147 | 3146 (100%) | 1996 | 1218 (61%) |
| pallets/flask | 49943b5a9 | 83 | 3961 | 779 | 197 | 192 (97%) | 1214 | 547 (45%) |
| paperless-ngx/paperless-ngx | 5cea56183 | 432 | 41218 | 6046 | 4238 | 4237 (100%) | 8043 | 1751 (22%) |
| pydantic/pydantic-ai | e8cc4381a | 2895 | 507584 | 29688 | 149349 | 21504 (14%) | 83103 | 7423 (9%) |
| pydantic/pydantic | 4811627cd | 462 | 49044 | 6629 | 5417 | 4952 (91%) | 12935 | 1655 (13%) |
| pytest-dev/pytest | b032b920e | 274 | 28010 | 8710 | 1801 | 1793 (100%) | 12055 | 6772 (56%) |
| python/mypy | 8824606ac | 450 | 53684 | 14342 | 10050 | 10039 (100%) | 7419 | 3564 (48%) |
| scikit-learn/scikit-learn | 8fb0da7ea | 1040 | 116136 | 31754 | 24778 | 24152 (97%) | 26533 | 6125 (23%) |
| **all** | | 19908 | 2273867 | 407107 | 447865 | 293974 (66%) | 451093 | 104649 (23%) |

Bare-name proxy: `f()` where `f` is imported into the file, not defined at its top level, and defined
at the top level of another file. Attribute proxy: `x.f()` where `f` is defined in another file, nowhere
in the calling file, and is not a method of a builtin type. Both are proxies: which function a call reaches
at run time cannot be read from the text. The sites above are drawn only from calls the recorder resolves.

## What this test does not show

- How often such a break happens. Every break here was made by the script.
- Calls the recorder does not resolve. The sites are drawn from resolved calls only; the table above gives
  the share of two proxies it resolves (pydantic-ai is low because its package sits in
  `pydantic_ai_slim/`, a directory the module lookup does not search).
- Real callers. B's call sits alone in a new file with one import, so a caller's other code (a local
  name that shadows an import, a helper, a second call to the same function) is not exercised.
- Changes that combine several edits, or change what a function does with the same parameters.
- Whether the call reaches the target at run time: that, and whether a receiver is the class or an
  instance, are taken from the recorder's resolution. Only the binding itself is decided by `inspect`.
- The other direction ran on a quarter of the cases (random, fixed seed).
