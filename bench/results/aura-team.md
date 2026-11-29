# `premise team` against Neo4j Aura, one run

Run by hand on 2026-11-29, at commit e905aca, from macOS arm64 with the Relate
1.4.0 CLI and `relate-db` 1.4.0. Target: an Aura Free instance reporting
`Neo4j Kernel 5.27-aura`, reached at `https://<instance id>.databases.neo4j.io`
with `NEO4J_USERNAME`, `NEO4J_PASSWORD` and `NEO4J_DATABASE` set. No script in
the repository runs this, because it needs an account. Only the demo fixture
was pushed, and it was deleted from the instance afterwards.

Scenario, the one `same_name()` in `bench/team.py` runs on loopback: two clones
of the demo repository, each on a branch called `feature`, each with its own
store. Clone 1 removes the `input_dtype` parameter of `convert_weights()`.
Clone 2 writes `width_log.py`, which still passes it.

| Step | Result |
| --- | --- |
| `relate push --to <url> -d <clone 1 store> --dry-run` | exit 0, "13 entities, 34 rows planned; nothing was sent" |
| `premise team` from clone 1 | pushed, nothing to tell |
| `premise team` from clone 2 | told: "convert_weights() in kernels.py was changed on branch feature in another clone (its parameters changed); width_log.py here still uses the old version" |
| `premise team` from clone 2 again | `created` 0 for every entity, same row |
| `MATCH (t:ToolCall) RETURN DISTINCT t.branch` | `feature@8f01b69f72b5`, `feature@d50ee243f273` |
| `MATCH (q:Prompt) RETURN count(q), count(q.text)` | 2, 0 |
| Nodes | Prompt 2, Session 2, Symbol 7, SymbolVersion 8, ToolCall 4 |
| Relationships | ASKED 2, CALLS 2, HAS_VERSION 8, MADE 4, READ 10, REPLACED 1, RESTS_ON 3, WROTE 3 |
| `SHOW CONSTRAINTS` | uniqueness on Session.id, Prompt.id, ToolCall.id, Symbol.key, SymbolVersion.key, Ref.name |

Found on the way: Python on macOS could not verify Aura's certificate, because
the certificate file macOS gives Python lacks the root it chains to (SSL.com TLS
RSA Root CA 2022). `premise team` now adds the macOS system roots for https
addresses; verification stays on.

One round (constraints, copy, push, three questions) with nothing new to push
took 5.4 s from this machine. That is one measurement, not a benchmark.

Not run: this repository's own store, more than two clones, a self-hosted
Neo4j server, any Aura tier other than Free.
