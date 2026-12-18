# Third scan: 29 more Python repositories, 18 December 2026

`premise pairs owner/repo --json` on 29 Python repositories that no earlier scan
([first](pairs.md), [second](heldout.md)) covered: the open pull requests into
each default branch, updated in the last 30 days. Read only: nothing was written
to GitHub, and no code from these repositories was installed or run. Each pair
Premise reported was checked by reading git's merge of the two pull requests in
both orders.

The scan was run twice on the same day. The first run found five bugs in
Premise (below). The counts here are from the second run, with all of them
fixed. Some counts differ from the first run because pull requests were opened,
closed or pushed to in between.

## Result

4,669 open pull requests read, 228 candidate pairs, **no real break**.

- 225 pairs conflict in git in at least one order, so git reports them itself.
- 3 pairs fit, and reading the merged code agrees. In sympy #31802 with
  #30127 (`PIDController.doit` removed) and pytorch #209568 with #208588
  (`DequeIteratorVariable.python_type` removed), the call is on an object of
  another type. In yt-dlp #16303 with #17548, the method moved to a new base
  class; the first run reported this pair as "cannot tell".

This kind of break was rarer here than in the first scan, which was of
AI-infrastructure repositories with many open pull requests touching the same
code. Most candidate pairs already conflict in git.

| Repository | Pull requests read | Pairs checked | Breaks | Cannot tell | Conflicts | Fits |
|---|---|---|---|---|---|---|
| crewAIInc/crewAI | 767 | 2 | 0 | 0 | 2 | 0 |
| odoo/odoo (`--limit 600`) | 405 | 204 | 0 | 0 | 204 | 0 |
| pytorch/pytorch (`--limit 400`) | 400 | 2 | 0 | 0 | 1 | 1 |
| sympy/sympy | 374 | 3 | 0 | 0 | 2 | 1 |
| google/adk-python | 266 | 0 | 0 | 0 | 0 | 0 |
| browser-use/browser-use | 253 | 0 | 0 | 0 | 0 | 0 |
| mem0ai/mem0 | 214 | 0 | 0 | 0 | 0 | 0 |
| stanfordnlp/dspy | 186 | 5 | 0 | 0 | 5 | 0 |
| scipy/scipy | 167 | 0 | 0 | 0 | 0 | 0 |
| agno-agi/agno | 155 | 0 | 0 | 0 | 0 | 0 |
| dagster-io/dagster | 122 | 0 | 0 | 0 | 0 | 0 |
| microsoft/agent-framework | 118 | 0 | 0 | 0 | 0 | 0 |
| pydata/xarray | 118 | 3 | 0 | 0 | 3 | 0 |
| numpy/numpy | 117 | 0 | 0 | 0 | 0 | 0 |
| Azure/azure-sdk-for-python | 113 | 0 | 0 | 0 | 0 | 0 |
| huggingface/smolagents | 111 | 0 | 0 | 0 | 0 | 0 |
| python-poetry/poetry | 88 | 0 | 0 | 0 | 0 | 0 |
| reflex-dev/reflex | 83 | 8 | 0 | 0 | 8 | 0 |
| encode/httpx | 83 | 0 | 0 | 0 | 0 | 0 |
| Aider-AI/aider | 80 | 0 | 0 | 0 | 0 | 0 |
| frappe/frappe | 79 | 0 | 0 | 0 | 0 | 0 |
| yt-dlp/yt-dlp | 74 | 1 | 0 | 0 | 0 | 1 |
| matplotlib/matplotlib | 73 | 0 | 0 | 0 | 0 | 0 |
| dask/dask | 69 | 0 | 0 | 0 | 0 | 0 |
| getmoto/moto | 66 | 0 | 0 | 0 | 0 | 0 |
| wandb/wandb | 46 | 0 | 0 | 0 | 0 | 0 |
| Significant-Gravitas/AutoGPT | 21 | 0 | 0 | 0 | 0 | 0 |
| langchain-ai/langchain | 19 | 0 | 0 | 0 | 0 | 0 |
| microsoft/autogen | 2 | 0 | 0 | 0 | 0 | 0 |

AutoGPT, langchain and autogen send most pull requests to a branch other than
the default. In odoo, all 204 candidate pairs come from methods such as
`create` and `write`, which many pull requests both override and call, and all
204 conflict in git. For odoo the "changed on both branches" list was left
out: its 478 merges take over two hours.

## What the first run found wrong with Premise

The first run read 4,728 open pull requests and reported 24 candidate pairs: 21
conflicts, 2 that fit, and 1 "cannot tell" that was a false flag. Five bugs
came out of it, all fixed and each with a test in
[`tests/test_pairs.py`](../../tests/test_pairs.py):

- **A pull request that moves a file was read as changing nothing.** In the
  blobless clone `premise pairs` keeps, `git diff -M` needs the contents of
  both sides of a move to find it. Premise fetched the contents only after that
  diff, the diff failed, and the failure was read as an empty diff. On
  huggingface/lerobot this hid at least 7 of 327 open pull requests; read now,
  they add 47 candidate pairs, all of which conflict in git. The [first](pairs.md) and
  [second](heldout.md) scans ran with this bug, so they may have missed pairs
  where a pull request moves a file.
- **A pull request with no head ref dropped up to 100 others.** aider #6141 is
  listed as open but has no `refs/pull/6141/head` on GitHub. One such ref fails
  the whole `git fetch` batch it is in, and the run read all 81 pull requests
  as having no head and reported no pair, with exit 0. Such pull requests are
  now left out and named (`no_head` in `--json`).
- **A submodule failed the fetch of the files a merge needs.** pytorch's
  `third_party/ideep` is a commit of another repository, which GitHub refuses
  to send, and the batch it was in was dropped. Submodules are now left out of
  the fetch. Git reads and fetches that fail now stop the run instead of being
  read as empty; that is how this one showed up, on pytorch, scipy and mem0.
- **The false flag.** yt-dlp [#16303](https://github.com/yt-dlp/yt-dlp/pull/16303)
  moves `TikTokUserIE._build_web_query`, and `_entries`, which calls it, into a
  new base class, `TikTokUserBaseIE`, in the same file.
  [#17548](https://github.com/yt-dlp/yt-dlp/pull/17548) edits `_entries`, and
  git puts the edit in the base class. `premise check` looked for `_entries`
  under its old name, did not find it, and kept the verdict "removed". It now
  looks a method up on the base classes the file defines, in order, as Python
  does. The independent check had found the method on the base class, so the
  pair was "cannot tell", not "breaks".
- **Warnings from the scanned code**, such as invalid escape sequences, were
  printed under Python 3.14 while parsing. They are now silenced.

Running the second time with the [graph of open pull requests](../../site/docs.md#the-graph-of-open-pull-requests),
new in this release, odoo hit two limits of Relate 1.4.0, both worked around:
a pattern of two hops that walked every relationship of a busy name for each
row, and the 256 MB limit on one value. An error there exited 1, which means a
break was found; any unexpected error now exits 2.
