// Saved questions for the Premise graph.
//
// How to use: each block below, from its `// ## name` line to the next one, is
// one read-only Cypher statement. Send it unchanged, comments included, as
// `statement` to the `read_cypher` tool of the server `premise mcp` starts
// (hooks/mcp.example.json registers it as `premise-graph`), with the
// parameters shown as `parameters`. `get_schema` lists every label and property.
//
// Names used below: a symbol key is "<path from the repo root>#<qualified
// name>", as in "kernels.py#convert_weights" or "models.py#Model.forward".
// `ts` values are nanoseconds since the epoch. An edit is a recorded tool call
// that changed a file; its id is "<session>_<n>".

// ## rests_on
// Ask this when: you are about to change a function and want to know which
//   recorded edits, on which branches, call it. Who will I break?
// Parameters: {"name": "convert_weights"}   the qualified name without the path
//   ("Model.forward" for a method)
// Returns: branch, edit, ts, tool, file, callers, via, defined_in, version, prompt
//   callers are the functions in `file` that call it; via is how the call was
//   resolved ('same-file', 'import', or 'name' for a method matched by name
//   only), or 'edit' when the edit changed the function itself; defined_in and
//   version say which recorded version of the function the edit rested on.
MATCH (e:ToolCall)-[d:RESTS_ON]->(v:SymbolVersion {name: $name})
OPTIONAL MATCH (q:Prompt {id: e.prompt})
RETURN e.branch AS branch, e.id AS edit, e.ts AS ts, e.tool AS tool, e.path AS file,
       d.callers AS callers, d.via AS via, v.path AS defined_in, v.hash AS version, q.text AS prompt
ORDER BY branch, ts

// ## reaches
// Ask this when: you want everything that reaches a function through a chain
//   of calls, not only its direct callers (up to six calls away).
// Parameters: {"name": "convert_weights"}   as in rests_on
// Returns: file, caller, through, edit, branch
//   through is the chain of calls from `caller`, ending with the function; edit and
//   branch name the recorded edit that wrote `caller` (null for code read from git).
MATCH (w:SymbolVersion) (()-[:CALLS]->(m:SymbolVersion)){1,6} (:SymbolVersion {name: $name})
OPTIONAL MATCH (e:ToolCall)-[:WROTE]->(w)
RETURN DISTINCT w.path AS file, w.name AS caller, [x IN m | x.name] AS through, e.id AS edit, e.branch AS branch
ORDER BY file, caller

// ## stale
// Ask this when: you want to know what your branch rests on that the base has
//   changed since the branch forked. This is the staleness check, read-only.
// Parameters: {"branch": "b", "now": "now:main:b", "fork": "fork:main:b"}
//   now and fork name the snapshots of the base that the last `premise check`
//   wrote for this base and branch ("now:<base>:<branch>", "fork:<base>:<branch>").
//   The Stop hook runs that check; run `premise check` first to refresh them.
// Returns: edit, file, callers, symbol, severity, rested_on, now, changed_by
//   severity is 'removed', 'file', 'signature' or 'body'; rested_on and now
//   are the function's source as the edit saw it and as the base holds it;
//   changed_by lists the other branches' edits that replaced it.
MATCH (e:ToolCall {branch: $branch})-[d:RESTS_ON]->(old:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol)
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
OPTIONAL MATCH (:Ref {name: $now})-[:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym)
WITH e, d, old, sym, was, cur
WHERE cur IS NULL OR (cur.hash <> was.hash AND cur.hash <> old.hash)
OPTIONAL MATCH (by:ToolCall)-[:REPLACED]->(was) WHERE by.branch <> $branch
RETURN e.id AS edit, e.path AS file, d.callers AS callers, sym.key AS symbol,
       CASE WHEN cur IS NULL THEN 'removed'
            WHEN old.kind = 'file' THEN 'file'
            WHEN cur.sig <> old.sig THEN 'signature'
            ELSE 'body' END AS severity,
       old.text AS rested_on, cur.text AS now,
       collect(DISTINCT {edit: by.id, branch: by.branch}) AS changed_by
ORDER BY edit, symbol

// ## who_wrote
// Ask this when: you want to know which edit wrote a version of a function,
//   in which session and under which prompt.
// Parameters: {"symbol": "kernels.py#convert_weights"}
// Returns: edit, tool, branch, ts, session, prompt, version, sig
//   newest first, so a branch's first row is its latest recorded version. For
//   the exact code on disk now, `premise blame <path>:<line>` hashes the file.
MATCH (:Symbol {key: $symbol})-[:HAS_VERSION]->(v:SymbolVersion)<-[:WROTE]-(e:ToolCall)
OPTIONAL MATCH (s:Session)-[:MADE]->(e)
OPTIONAL MATCH (q:Prompt {id: e.prompt})
RETURN e.id AS edit, e.tool AS tool, e.branch AS branch, e.ts AS ts, s.id AS session, q.text AS prompt,
       v.hash AS version, v.sig AS sig
ORDER BY ts DESC

// ## branch_edits
// Ask this when: you want to know what a branch has changed so far, edit by
//   edit, across every session that worked on it.
// Parameters: {"branch": "b"}
// Returns: edit, ts, tool, file, session, prompt, wrote
//   wrote lists the functions and classes the edit wrote. Keep the rows of one
//   session for "what has this session changed".
MATCH (s:Session)-[:MADE]->(t:ToolCall {branch: $branch}) WHERE t.tool <> 'Read'
OPTIONAL MATCH (t)-[:WROTE]->(v:SymbolVersion)
OPTIONAL MATCH (q:Prompt {id: t.prompt})
RETURN t.id AS edit, t.ts AS ts, t.tool AS tool, t.path AS file, s.id AS session, q.text AS prompt,
       collect(DISTINCT v.name) AS wrote
ORDER BY ts

// ## findings
// Ask this when: you want what Premise has recorded against a branch: the
//   findings of `premise check` and the warnings given right after an edit.
// Parameters: {"branch": "b"}
// Returns: kind, edit, file, target, detail, ts, told
//   kind FLAGGED: the edit rests on code the base changed; target is that
//   code's version on the base, detail the severity.
//   kind BREAKS: the branch's change breaks a caller on the base; target is
//   that caller, detail the function the branch changed.
//   kind WARNED: right after the edit, the agent was warned that its change
//   could break a caller on another branch, not merged yet; target is that
//   caller, detail the function the branch changed.
//   ts is when it was recorded, told when the agent was told (null if not
//   yet; a warning is told when it is recorded). Findings stay recorded
//   after a fix: `premise check` says which are still open.
MATCH (e:ToolCall {branch: $branch})-[g:FLAGGED]->(t:SymbolVersion)
RETURN 'FLAGGED' AS kind, e.id AS edit, e.path AS file, t.path + '#' + t.name AS target, g.severity AS detail,
       g.ts AS ts, g.told AS told
UNION ALL
MATCH (e:ToolCall {branch: $branch})-[g:BREAKS]->(c:SymbolVersion)
RETURN 'BREAKS' AS kind, e.id AS edit, e.path AS file, c.path + '#' + c.name AS target,
       split(g.callee, '@')[0] AS detail, g.ts AS ts, g.told AS told
UNION ALL
MATCH (e:ToolCall {branch: $branch})-[w:WARNED]->(c:SymbolVersion)
RETURN 'WARNED' AS kind, e.id AS edit, e.path AS file, c.path + '#' + c.name AS target,
       split(w.callee, '@')[0] AS detail, w.told AS ts, w.told AS told
