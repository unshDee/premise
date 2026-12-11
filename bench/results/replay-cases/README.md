# Replay of the twelve cases

One file per repository, one JSON line per PR: the output of `bench/replay.py`
for each line of `bench/cases.txt` (the PR that broke main and the PR it
collided with). Produced by:

```bash
xargs -L1 uv run python bench/replay.py < bench/cases.txt
```

which writes them to `bench/run/replay/cases/`. The files here were copied from there.
