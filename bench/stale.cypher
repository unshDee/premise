// Every edit on $branch that rests on a symbol version $landed has since replaced.
MATCH (a:ToolCall {branch: $landed})-[:REPLACED]->(old:SymbolVersion)
MATCH (e:ToolCall {branch: $branch})-[:RESTS_ON]->(old)
RETURN e.id AS edit, e.tool AS tool, e.path AS file,
       old.path + '#' + old.name AS stale_symbol, old.hash AS rested_on_hash,
       old.kind AS granularity, a.id AS replaced_by
ORDER BY e.ts
