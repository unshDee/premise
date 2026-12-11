# Seeded test: mechanical changes on real code

First run, before the four fixes: seed 20261204, run folder `bench/run/seeded/run2`. Its cases are not committed; `bench/results/seeded.json` holds the same cases run again after the fixes.

This is a seeded test. Every break below was made by `bench/seeded.py`, mechanically, on real code
at a pinned commit; none of them happened. It measures how much of real Python code the recorder and
`premise check --from-git` handle correctly, by kind of change. It does not measure how often such a
break happens. Design, truth rule and drop rules: the docstring of `bench/seeded.py`. Every case:
`bench/results/seeded.json`.

Seed 20261204, 60 sites per repository, 13 repositories, 4525 cases run.

Time per case (one direction, record + check): median 0.83 s, 90th percentile 1.33 s, run 8 at a time.

## By kind of change (branch B, with the new call, checked against a base that has A)

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| remove_param | 430 (99%) | 4 | 434 | 0 (-) | 0 |
| add_required_param | 595 (99%) | 4 | 599 | 0 (-) | 0 |
| rename_keyword_param | 98 (99%) | 1 | 99 | 0 (-) | 0 |
| remove_function | 701 (100%) | 2 | 703 | 0 (-) | 0 |
| rename_function | 701 (100%) | 2 | 703 | 0 (-) | 0 |
| add_default_param | 0 (-) | 0 | 0 | 71 (12%) | 599 |
| rename_positional_param | 0 (-) | 0 | 0 | 38 (9%) | 438 |
| body_noop | 0 (-) | 0 | 0 | 0 (0%) | 599 |
| docstring_only | 0 (-) | 0 | 0 | 0 (0%) | 351 |
| **all** | 2525 (99%) | 13 | 2538 | 109 (5%) | 1987 |

## By kind of change, other direction (branch A checked against a base that has B's call)

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| remove_param | 106 (99%) | 1 | 107 | 0 (-) | 0 |
| add_required_param | 135 (98%) | 3 | 138 | 0 (-) | 0 |
| rename_keyword_param | 35 (100%) | 0 | 35 | 0 (-) | 0 |
| remove_function | 176 (99%) | 2 | 178 | 0 (-) | 0 |
| rename_function | 174 (99%) | 1 | 175 | 0 (-) | 0 |
| add_default_param | 0 (-) | 0 | 0 | 18 (13%) | 138 |
| rename_positional_param | 0 (-) | 0 | 0 | 12 (11%) | 113 |
| body_noop | 0 (-) | 0 | 0 | 0 (0%) | 141 |
| docstring_only | 0 (-) | 0 | 0 | 0 (0%) | 92 |
| **all** | 626 (99%) | 7 | 633 | 30 (6%) | 484 |

## By repository

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| BerriAI/litellm | 218 (100%) | 0 | 218 | 2 (1%) | 151 |
| PrefectHQ/prefect | 160 (100%) | 0 | 160 | 3 (3%) | 109 |
| Textualize/textual | 189 (98%) | 4 | 193 | 9 (6%) | 154 |
| celery/celery | 183 (100%) | 0 | 183 | 5 (3%) | 176 |
| mitmproxy/mitmproxy | 190 (100%) | 0 | 190 | 21 (15%) | 138 |
| neo4j/neo4j-graphrag-python | 157 (100%) | 0 | 157 | 11 (10%) | 110 |
| pallets/flask | 196 (99%) | 2 | 198 | 12 (7%) | 178 |
| paperless-ngx/paperless-ngx | 204 (100%) | 0 | 204 | 5 (3%) | 145 |
| pydantic/pydantic | 188 (97%) | 5 | 193 | 13 (9%) | 139 |
| pydantic/pydantic-ai | 208 (99%) | 2 | 210 | 2 (1%) | 163 |
| pytest-dev/pytest | 206 (100%) | 0 | 206 | 0 (0%) | 184 |
| python/mypy | 222 (100%) | 0 | 222 | 13 (7%) | 186 |
| scikit-learn/scikit-learn | 204 (100%) | 0 | 204 | 13 (8%) | 154 |
| **all** | 2525 (99%) | 13 | 2538 | 109 (5%) | 1987 |

## By kind of target

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| class | 539 (100%) | 2 | 541 | 109 (58%) | 187 |
| function | 1135 (99%) | 11 | 1146 | 0 (0%) | 975 |
| method | 851 (100%) | 0 | 851 | 0 (0%) | 825 |
| **all** | 2525 (99%) | 13 | 2538 | 109 (5%) | 1987 |

## By how B makes the call

| | Breaking: found | missed | total | Controls: reported broken | total |
| --- | --- | --- | --- | --- | --- |
| bound | 664 (100%) | 0 | 664 | 0 (0%) | 652 |
| import | 1785 (99%) | 13 | 1798 | 109 (9%) | 1262 |
| self | 76 (100%) | 0 | 76 | 0 (0%) | 73 |
| **all** | 2525 (99%) | 13 | 2538 | 109 (5%) | 1987 |

## What Premise said, by kind of change

Verdict on the finding for the target from B's file (`none`: no finding for it).

| Kind | broken | changed | changed elsewhere | touched | none |
| --- | --- | --- | --- | --- | --- |
| remove_param | 430 | 0 | 0 | 4 | 0 |
| add_required_param | 595 | 0 | 0 | 4 | 0 |
| rename_keyword_param | 98 | 0 | 0 | 1 | 0 |
| remove_function | 701 | 0 | 0 | 0 | 2 |
| rename_function | 701 | 0 | 0 | 0 | 2 |
| add_default_param | 71 | 0 | 0 | 528 | 0 |
| rename_positional_param | 38 | 0 | 0 | 400 | 0 |
| body_noop | 0 | 0 | 0 | 599 | 0 |
| docstring_only | 0 | 0 | 0 | 351 | 0 |

## Skipped and dropped

Skipped: the change cannot be applied to that site, or after it the call does not do what the kind
says (a breaking change after which the call still binds, a control after which it does not).
Dropped: the standard library cannot decide whether the call binds, or git's merge conflicts.

| Kind | Run | Skipped | Dropped | Error |
| --- | --- | --- | --- | --- |
| remove_param | 434 | 165 | 181 | 0 |
| add_required_param | 599 | 0 | 181 | 0 |
| rename_keyword_param | 99 | 500 | 181 | 0 |
| remove_function | 703 | 3 | 74 | 0 |
| rename_function | 703 | 3 | 74 | 0 |
| add_default_param | 599 | 0 | 181 | 0 |
| rename_positional_param | 438 | 161 | 181 | 0 |
| body_noop | 599 | 0 | 181 | 0 |
| docstring_only | 351 | 248 | 181 | 0 |

| Status | Reason | Cases | Kinds |
| --- | --- | --- | --- |
| dropped | class has no __init__ of its own | 658 | remove_param 94, add_required_param 94, rename_keyword_param 94, add_default_param 94, rename_positional_param 94, body_noop 94, docstring_only 94 |
| dropped | class has a decorator (dataclass) | 196 | remove_param 28, add_required_param 28, rename_keyword_param 28, add_default_param 28, rename_positional_param 28, body_noop 28, docstring_only 28 |
| dropped | a base or __getattr__ would still supply the name | 74 | remove_function 37, rename_function 37 |
| dropped | class has a base outside the repository and the standard library | 50 | remove_function 25, rename_function 25 |
| dropped | decorator setupmethod | 49 | remove_param 7, add_required_param 7, rename_keyword_param 7, add_default_param 7, rename_positional_param 7, body_noop 7, docstring_only 7 |
| dropped | class has a decorator (final) | 49 | remove_param 7, add_required_param 7, rename_keyword_param 7, add_default_param 7, rename_positional_param 7, body_noop 7, docstring_only 7 |
| dropped | decorator validate_params | 49 | remove_param 7, add_required_param 7, rename_keyword_param 7, add_default_param 7, rename_positional_param 7, body_noop 7, docstring_only 7 |
| dropped | *args or **kwargs at the call | 35 | remove_param 5, add_required_param 5, rename_keyword_param 5, add_default_param 5, rename_positional_param 5, body_noop 5, docstring_only 5 |
| dropped | class base changes how it is called | 28 | remove_param 4, add_required_param 4, rename_keyword_param 4, add_default_param 4, rename_positional_param 4, body_noop 4, docstring_only 4 |
| dropped | module defines __getattr__ | 24 | remove_function 12, rename_function 12 |
| dropped | decorator db_injector | 21 | remove_param 3, add_required_param 3, rename_keyword_param 3, add_default_param 3, rename_positional_param 3, body_noop 3, docstring_only 3 |
| dropped | class has a decorator (auto) | 21 | remove_param 3, add_required_param 3, rename_keyword_param 3, add_default_param 3, rename_positional_param 3, body_noop 3, docstring_only 3 |
| dropped | decorator _fit_context | 21 | remove_param 3, add_required_param 3, rename_keyword_param 3, add_default_param 3, rename_positional_param 3, body_noop 3, docstring_only 3 |
| dropped | decorator perpetual_service | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator command | 14 | remove_param 2, add_required_param 2, rename_keyword_param 2, add_default_param 2, rename_positional_param 2, body_noop 2, docstring_only 2 |
| dropped | decorator step | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator with_service_target | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator cleanup | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator async_dispatch | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator cacheable | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator startup | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator property | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator cached_property | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator connect_on_app_finalize | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | class has a metaclass | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator rate_limit_handler_decorator | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator validate_call | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator shared_task | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator register | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator deprecated | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| dropped | decorator ignore_warnings | 7 | remove_param 1, add_required_param 1, rename_keyword_param 1, add_default_param 1, rename_positional_param 1, body_noop 1, docstring_only 1 |
| skipped | the call passes no parameter by keyword | 498 | rename_keyword_param 498 |
| skipped | no docstring | 248 | docstring_only 248 |
| skipped | the call passes no parameter by position | 161 | rename_positional_param 161 |
| skipped | the call passes no named parameter | 112 | remove_param 112 |
| skipped | the call still binds after the change | 55 | remove_param 53, rename_keyword_param 2 |
| skipped | special method | 6 | remove_function 3, rename_function 3 |

Sites dropped while drawing the sample (no case made for them):

| Reason | Sites |
| --- | --- |
| name bound more than once in its scope | 13 |
| B's copied call does not resolve to the same function | 5 |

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

## Why Premise missed a break or reported a control, read by hand

Every miss was read (13 in the first table, 7 in the other direction), and 35 of the 109 controls reported
broken. All 139 wrong reports, in both directions, are on a class, with verdict `broken`, no named change,
and the same grading in git's merged code. No miss or wrong report in this run was a fault in the seeded
case or the truth rule; run 1's were (see the docstring), and the script was fixed and run again.

| Cause | Kind of cause | Misses | Wrong reports |
| --- | --- | --- | --- |
| The call goes through an import alias | bug in Premise | 6 (+5 other direction) | 0 |
| A plain function's first parameter is named `cls` or `self` | bug in Premise | 7 (+2 other direction) | 0 |
| A class is graded by its header, which includes its `__init__` header | limit of Premise | 0 | 109 (+30 other direction) |

**Import alias.** `from textual._binary_encode import dump as binary_dump`, then `binary_dump(data)`. The
recorder resolves the alias and records the call as resting on `dump`, but the grading
(`contract.verdict`, `contract.calls`) looks for calls by the function's own name, `dump`, and finds none.
A changed parameter list is graded `touched`; a removed or renamed function is dropped as "this caller
no longer calls it" in git's merged code, so there is no finding at all. Cases: textual `dump` (remove_param,
add_required_param, remove_function, rename_function); flask `FlaskCliRunner`, imported as
`from .testing import FlaskCliRunner as cls` and called `cls(self, **kwargs)` (remove_function,
rename_function).

**First parameter named `cls` or `self` on a plain function.** `contract.of` drops a first parameter with
either name whatever the def is, so a module-level `def is_stdlib_dataclass(cls, /)` looks as if it takes
nothing, the call `is_stdlib_dataclass(cls)` does not fit even the old version, and it is not graded.
Cases: pydantic `is_stdlib_dataclass` (remove_param, add_required_param), pydantic
`copy_internals._copy_and_set_values(self, values, fields_set, ...)` (remove_param, add_required_param,
rename_keyword_param), pydantic-ai `_utils.prepend_class_annotations(cls, injected)` (remove_param,
add_required_param).

**Class graded by its header.** `contract.of` reads only functions, so for a class `check.grade` falls
back to the signature hash, which for a class includes its `__init__` header: any change to `__init__`'s
parameters is `broken`, including ones every call still binds to. All 71 add_default_param and 38
rename_positional_param cases on a class were reported; none of the 528 and 400 on functions and methods
were. Examples: textual `Button('9', id='number-9', classes='number')` after `label` was renamed to
`label_seeded`; scikit-learn `NearestNeighbors(n_neighbors=1)` after `seeded_opt=None` was added;
mypy `RaiseStmt(exc, from_expr)` after `expr` was renamed. The same rule is why every breaking change to
a class is found.

A third bug in Premise was found while building the test and does not show in the sample: in git's merged
code a method is re-read from whole lines (`check.regrade`); when any line of it, such as a string that
continues at column 0, is indented less than the `def`, it does not parse, no call is found, and the
finding is treated as fitting the merged code and dropped. The trial run hit it only because B's call was
written at column 0, which the script no longer does.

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
