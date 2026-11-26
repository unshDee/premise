# Docs text for the same-function notice

Text for `site/docs.md`, kept here until the site restyle is done. Each part
names the section it belongs in and what it adds or replaces. The messages are
copied from real runs of the hooks (`bench/checks.py` scenarios).

## "Does it help?", subsection 4 (Eight agents from one base commit)

Replace the sentences from "Three agents (the tasks of" to "which agrees with
the detector." with:

> Three agents (the tasks of
> [#66704](https://github.com/vllm-project/vllm/pull/66704),
> [#66523](https://github.com/vllm-project/vllm/pull/66523) and
> [#66197](https://github.com/vllm-project/vllm/pull/66197)) each changed the
> same method, `Worker._compile_or_warm_up_model()` in
> `vllm/v1/worker/gpu_worker.py`, a few lines apart. Git merges each of the
> three pairs without a conflict, so each merged method is one that neither
> agent saw. That is 3 of 28 pairs, against 0 of 28 that left a call that does
> not bind. Premise was silent during the run, as the rule says. Run afterwards
> on a copy of the store the hooks recorded, the same-function check
> ([`bench/parallel.py --overlaps`](../bench/parallel.py)) finds exactly these
> three pairs and no others, and git's merge of each pair's two versions has no
> conflict. The store then kept at most 8,000 characters of a function's text
> and this method is about 10,000, so the three texts were taken from the
> branches' committed files, each checked against the hash the hook recorded.
> It flagged nothing as broken, which agrees with the detector. Every pair is in
> [`bench/results/parallel.md`](../bench/results/parallel.md).

## "Warned before either branch is merged"

Insert after the list "It stays silent when:" and its paragraph (before
"Supported in Claude Code"):

> **When both branches change the same function.** Right after an edit, the
> same hook also asks the graph whether another branch, not merged into this
> one, has changed a function this edit changed, since both branches started
> from the same version (`QUERY` in [`premise/overlap.py`](../premise/overlap.py)).
> Git merges two such changes without a conflict when they are a few lines
> apart, and the merged function is one neither agent has seen. The graph holds
> the text of all three versions: the one both started from, this branch's
> latest and the other branch's latest. Premise runs `git merge-file` on them,
> the same three-way text merge git runs, and tells the agent the result:
>
> ```
> Premise: branch b has also changed plan() in plan.py since you both started from the same version.
> Git would merge the two changes without a conflict. The merged function, which neither branch has run:
>     def plan(blocks):
>         free = blocks - 3
>         reserve = 1
>         pad = 0
>         left = free - reserve
>         return max(left, 0)
> Check that your change still makes sense in that combined function.
> ```
>
> When the two changes touch the same or adjacent lines, git will report a
> conflict, and the agent is shown the other branch's version so it can make
> its change fit now:
>
> ```
> Premise: branch b has also changed plan() in plan.py since you both started from the same version.
> Git will report a conflict in this function when the two branches are merged. plan() as branch b has it now:
>     def plan(blocks):
>         free = blocks - 3
>         reserve = 1
>         pad = 0
>         left = free - reserve
>         return left
> Make your change so that it also fits theirs, or tell the user the two changes need combining by hand.
> ```
>
> The function is shown up to 60 lines, then `...`.
>
> What counts: a function or method (its recorded text starts with `def`,
> after any decorators) that this edit replaced a version of, and that another
> branch has also written a version of. Each side's latest edit to it is used.
> It says nothing when:
>
> - the two latest versions are the same text
> - one branch already has the other's version: it forked after the other was
>   merged, or merged it, so it replaced that version itself
> - git's merge equals one side's own version (that agent has seen it)
> - one side's latest edit removed the function
> - it is a class or top-level code, which only contain the function; a method
>   changed on both sides is reported as the method
> - the other branch has been deleted
> - this branch was already told about that version of the other branch's
>   function (an `OVERLAPS` edge records it). When the other branch changes the
>   function again, the agent is told again.
>
> If the graph holds no version both started from, or a version was too long
> to keep whole, the result is `unknown`: `premise check` lists it and the
> agent is not told.
>
> The other agent, whose edit came first, is told at the end of its turn, once.
> A `Stop` hook cannot speak without keeping the agent working, so this is said
> only when git would combine the two changes into a function different from
> both, or report a conflict, never when the merge equals one side. In the
> `premise check` report the function is listed under its own heading with the
> merged text, and in `--json` under `overlaps`. The exit code does not change.
>
> A silent check adds about 2 ms to an edit's hook (one small query, then the
> full one only if another branch wrote the function). A notice costs about
> 20 ms more: the merge, one `git for-each-ref` and the write.

Also replace the last paragraph of the section ("What it cannot see: ... the
agent on the other branch, which is not told that the function it calls has
been changed elsewhere.") with:

> What it cannot see: callers recorded after the edit (those are reported by
> the end-of-turn check once one branch is merged), edits made outside a
> recorded session, edits on a detached HEAD, and the agent on the other
> branch, which is not told that the function it calls has been changed
> elsewhere. An agent whose own function was changed on another branch after
> its edit is told at the end of its turn.

## "One graph for a team"

After "2. **Asks the shared graph about this branch**, in both directions, over
the HTTP Query API:" and its Cypher block, add:

> It also asks a third question: which functions this branch and another
> branch, on any machine, both changed since both started from the same
> version. It is the same query the hook runs (`overlap.QUERY`), and the merge
> is previewed on this machine from the three texts the shared graph returns.
> `premise team` lists each one:
>
> ```
> Functions changed on b and on another branch since both started from the same version:
>   plan() in plan.py on branch a: git would merge the two changes without a conflict
> ```

After "It exits 1 when a function's parameters changed or it was removed, 0
when nothing was found or only bodies changed, 2 on an error." add:

> A function both branches changed does not change the exit code, a conflict
> included: it is advice, and git reports the conflict itself at the merge.

After the end-of-turn example message, add:

> A function both branches changed is told at the end of the turn with the
> same text as the hook's notice above, once per version of the other
> branch's function. The edit row that `RESTS_ON` the version it replaced is
> then left out of the two other questions, so the function is said once, as
> the overlap. The other session's prompt is never part of the message.

## "How it works"

Add to step 6, **Tell and track**, after "Merging the base without touching
the callers leaves it open.":

> A function this branch and another unmerged branch both changed is told
> once per version of the other branch's function, with git's merge of the two
> (`premise/overlap.py`), and recorded as an `OVERLAPS` edge.

## "What the graph models" (under "How Relate is used")

Add to the schema block, after the `WARNED` line:

```
(:ToolCall)-[:OVERLAPS {branch, verdict, told}]->(:SymbolVersion)  this edit's agent was told that `branch` holds this version of the same function
```

## "Known limits"

Replace the bullet under "The second direction has these limits":

> - It reports only while the base still holds the function as it was at the
>   fork. If both sides changed it, nothing is reported; git usually reports
>   that as a conflict.

with:

> - It reports only while the base still holds the function as it was at the
>   fork. If both sides changed it, that is the same-function notice instead
>   (see "Warned before either branch is merged").

Add these bullets at the end of the list:

> - The same-function notice is a text merge of one function, the way git
>   merges it, not a check that the combined code works. It does not say
>   whether the merged function is correct, only that neither agent saw it.
> - A renamed or moved function is a different function to it, so a change on
>   one side and a rename on the other is not reported.
> - Only Python functions and methods. A class body or top-level code changed
>   on both sides is not reported, and neither is a function removed on one
>   side.
> - A merge done through Bash (`git merge`) is not recorded, so the graph does
>   not know about it. Afterwards the branch's own version already holds the
>   other's change, git's merge equals it, and nothing is said.
> - The store keeps up to 64,000 characters of a function's text, and 8,000 of
>   a class or top-level code. A longer function's merge cannot be previewed
>   and is listed as `unknown`.

## "Measurements"

In the sentence listing what `bench/checks.py` covers, add "two branches
changing the same function (merging, conflicting, already merged, and two
different functions in one file)".

Measured with `bench/latency.py` (120 edits, two runs each, same machine),
an Edit hook went from 49.8 ms to 51.9 ms median with the silent check
(48.3/51.2 before, 50.5/53.3 after). The table's "Hook latency per tool
call" row is from an older fixture; `bench/latency.py` now edits the current
one, and was re-run only for this comparison, not committed.

## "Watch page"

In "What it cannot show", "up to 8000 characters each" becomes "up to 64,000
characters for a function and 8,000 for a class or top-level code".

## Does it help? (new subsection: run with two real agents)

[`bench/live_overlap.py`](../bench/live_overlap.py) gives two real agent
sessions two tasks that both change `convert_weights()`, a few lines apart, on
two branches with nothing merged. Agent A clamps every packed weight to the
signed 8-bit range. Agent B adds a 4-bit path that adds 8 to each value. Git
merges the two without a conflict. In the merged function the 4-bit path
receives values clamped for 8 bits, so it can produce numbers that do not fit
in 4 bits.

In the run kept in [`bench/results/live-overlap/`](../bench/results/live-overlap/),
the graph shows both agents were told. Agent A, told right after its edit,
wrote in its answer that the clamp is the 8-bit range and too wide for the
4-bit path, and left B's code to B. Agent B, told at the end of its next
turn, read the merged function, said its change "didn't hold up in the merged
function", and made `repack_int4()` clamp to the 4-bit range itself. After
both branches were merged, the 4-bit path returned values between 0 and 15.

One run, one pair of tasks that I wrote to interact. It shows the notice can
work, not how often it does.
