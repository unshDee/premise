# Third scan: 29 more Python repositories, 18 December 2026

`premise pairs owner/repo --json` on 29 Python repositories that no earlier scan
([first](pairs.md), [second](heldout.md)) covered: the open pull requests into
each default branch, updated in the last 30 days. Read only: nothing was written
to GitHub, and no code from these repositories was installed or run. Each pair
Premise reported was checked by reading git's merge of the two pull requests in
both orders.

## Result

4,728 open pull requests read, 24 candidate pairs, **no real break**.

- 21 pairs conflict in git in at least one order, so git reports them itself.
- 2 pairs fit, and reading the merged code agrees: in sympy #31802 with #30127
  (`PIDController.doit` removed) and pytorch #209568 with #208588
  (`DequeIteratorVariable.python_type` removed), the call is on an object of
  another type.
- 1 pair is reported as "cannot tell", and it is a false flag (below).

This kind of break was rarer here than in the first scan, which was of
AI-infrastructure repositories with many open pull requests touching the same
code. Most candidate pairs already conflict in git.

| Repository | Pull requests read | Pairs checked | Breaks | Cannot tell | Conflicts | Fits | Seconds |
|---|---|---|---|---|---|---|---|
| crewAIInc/crewAI | 775 | 2 | 0 | 0 | 2 | 0 | 332 |
| odoo/odoo (`--limit 600`) | 411 | 0 | 0 | 0 | 0 | 0 | 659 |
| pytorch/pytorch (`--limit 400`) | 400 | 2 | 0 | 0 | 1 | 1 | 383 |
| sympy/sympy | 375 | 3 | 0 | 0 | 2 | 1 | 202 |
| google/adk-python | 273 | 0 | 0 | 0 | 0 | 0 | 123 |
| browser-use/browser-use | 258 | 0 | 0 | 0 | 0 | 0 | 81 |
| mem0ai/mem0 | 215 | 0 | 0 | 0 | 0 | 0 | 108 |
| stanfordnlp/dspy | 190 | 5 | 0 | 0 | 5 | 0 | 64 |
| scipy/scipy | 170 | 0 | 0 | 0 | 0 | 0 | 100 |
| agno-agi/agno | 159 | 0 | 0 | 0 | 0 | 0 | 148 |
| dagster-io/dagster | 124 | 0 | 0 | 0 | 0 | 0 | 59 |
| pydata/xarray | 120 | 3 | 0 | 0 | 3 | 0 | 72 |
| microsoft/agent-framework | 118 | 0 | 0 | 0 | 0 | 0 | 39 |
| numpy/numpy | 118 | 0 | 0 | 0 | 0 | 0 | 43 |
| huggingface/smolagents | 114 | 0 | 0 | 0 | 0 | 0 | 38 |
| Azure/azure-sdk-for-python | 112 | 0 | 0 | 0 | 0 | 0 | 90 |
| python-poetry/poetry | 87 | 0 | 0 | 0 | 0 | 0 | 19 |
| encode/httpx | 86 | 0 | 0 | 0 | 0 | 0 | 28 |
| frappe/frappe | 84 | 0 | 0 | 0 | 0 | 0 | 48 |
| Aider-AI/aider | 81 | 0 | 0 | 0 | 0 | 0 | 18 |
| reflex-dev/reflex | 81 | 8 | 0 | 0 | 8 | 0 | 137 |
| yt-dlp/yt-dlp | 77 | 1 | 0 | 1 | 0 | 0 | 35 |
| matplotlib/matplotlib | 72 | 0 | 0 | 0 | 0 | 0 | 29 |
| dask/dask | 70 | 0 | 0 | 0 | 0 | 0 | 22 |
| getmoto/moto | 66 | 0 | 0 | 0 | 0 | 0 | 24 |
| wandb/wandb | 47 | 0 | 0 | 0 | 0 | 0 | 21 |
| Significant-Gravitas/AutoGPT | 22 | 0 | 0 | 0 | 0 | 0 | 11 |
| langchain-ai/langchain | 21 | 0 | 0 | 0 | 0 | 0 | 13 |
| microsoft/autogen | 2 | 0 | 0 | 0 | 0 | 0 | 5 |

Seconds include the first clone. AutoGPT, langchain and autogen send most pull
requests to a branch other than the default. odoo calls most methods through
`self.env['model']`, which Premise does not resolve.

## The false flag

yt-dlp [#16303](https://github.com/yt-dlp/yt-dlp/pull/16303) moves
`TikTokUserIE._build_web_query(self, sec_uid, cursor)` into a new base class,
`TikTokUserBaseIE`, in the same file. [#17548](https://github.com/yt-dlp/yt-dlp/pull/17548)
adds the call `self._build_web_query(sec_uid, cursor)`. In the merged code the
call binds to the method on the base class. The independent check
(`inspect.Signature.bind`) read it as fitting; `premise check` graded it broken,
so the pair is reported as "cannot tell". Premise treats a method moved to a new
base class as removed. Not fixed yet.

## Bugs found by the scan, fixed

- **A pull request with no head ref dropped up to 100 others.** aider #6141 is
  listed as open but has no `refs/pull/6141/head` on GitHub. One such ref fails
  the whole `git fetch` batch it is in, and the scan then read all 81 pull
  requests as having no head, and reported no pair with exit 0. `premise pairs`
  now asks which heads exist first (`git ls-remote`), leaves the others out with
  a warning and lists them under `no_head` in `--json`, and stops if a fetch
  still fails. Rerun: 80 of 81 read, #6141 named as left out.
- **Warnings from the scanned code**, such as invalid escape sequences, were
  printed under Python 3.14 while parsing. They are now silenced.
