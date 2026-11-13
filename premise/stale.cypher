// premise check: every edit on $branch that rests on a symbol version which
// the base has changed since the branch forked. $now and $fork name the two
// Ref snapshots `premise check` wrote for this (base, branch) pair.
//
//   old  = the version the edit rested on (recorded by the hook at edit time)
//   was  = the symbol at the fork point   (snapshot of `git merge-base`)
//   cur  = the symbol on the base now     (snapshot of the base commit)
//
// Stale means: base changed the symbol since the fork (cur <> was, or it is
// gone) and the edit did not rest on the new version (cur <> old).
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
OPTIONAL MATCH (by:ToolCall)-[:REPLACED]->(was) WHERE by.branch <> $branch
OPTIONAL MATCH (why:Prompt {id: by.prompt})
OPTIONAL MATCH (mine:Prompt {id: e.prompt})
RETURN e.id AS edit, e.tool AS tool, e.path AS file, e.ts AS ts,
       d.via AS via, d.callers AS callers, sym.key AS symbol,
       CASE WHEN cur IS NULL THEN 'removed'
            WHEN old.kind = 'file' THEN 'file'
            WHEN cur.sig <> old.sig THEN 'signature'
            ELSE 'body' END AS severity,
       old.text AS rested_on, cur.text AS now, old.hash AS rested_on_hash, cur.hash AS now_hash,
       mine.text AS prompt, CASE WHEN cur IS NULL THEN was.key ELSE cur.key END AS target,
       collect(DISTINCT {edit: by.id, branch: by.branch, prompt: why.text}) AS changed_by
ORDER BY ts, symbol
