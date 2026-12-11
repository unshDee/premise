// Does each recorded call still bind to the current version of the function it calls?
// Run by check.bound() when PREMISE_BIND=cypher.
//
//   w    = a caller version in $callers
//   c    = a call w MAKES to the version $old (the one it was written against), by one of the names $names
//   old  = that version; its TAKES say where each argument landed (PASSES)
//   cur  = the version $new the calls are graded against now
//
// A version whose first parameter is `self`/`cls` (first) has it filled by the receiver, unless the call
// fills it itself (c.fills_first: a call by bare name, or a module-level function); `s` is then 1 and
// positions shift down by one. The call is broken when any of:
//   gone      a keyword it PASSES is no longer TAKEN by cur, and cur has no **kwargs
//   missing   cur has a required parameter that no argument covers
//   too_many  it passes more positional arguments than cur takes, and cur has no *args
//   shifted   a positional argument now lands on another parameter, where that parameter or the one it
//             landed on before is positional in the other version (a rename in place is not a shift)
// A call with *x cannot tell (star): never broken. With **x (kwstar) only `shifted` applies.
// A positional-only parameter passed by keyword is not flagged (kind 'positional' is recorded, not used).
MATCH (w:SymbolVersion)-[:MAKES]->(c:Call)-[:TO]->(old:SymbolVersion {key: $old})
WHERE w.key IN $callers AND c.name IN $names
MATCH (cur:SymbolVersion {key: $new})
WITH w, c, old, cur,
     CASE WHEN cur.first AND NOT c.fills_first THEN 1 ELSE 0 END AS s,
     CASE WHEN old.first AND NOT c.fills_first THEN 1 ELSE 0 END AS so
WITH w, c, old, cur, s, so,
     [(cur)-[t:TAKES]->(p:Param) WHERE t.pos IS NULL OR t.pos >= s | {name: p.name, pos: t.pos - s, required: t.required}] AS now,
     [(old)-[t:TAKES]->(p:Param) WHERE t.pos >= so | p.name] AS was_positional,
     [(c)-[a:PASSES]->(p:Param) WHERE a.kw IS NOT NULL | p.name] AS given,
     [(c)-[a:PASSES]->(p:Param) WHERE a.pos IS NOT NULL | {name: p.name, pos: a.pos}] AS placed
WITH w, c, cur, now, was_positional, given, placed,
     [x IN now WHERE x.pos IS NOT NULL] AS positional
WITH w, c, cur,
     CASE WHEN cur.varkw THEN [] ELSE [k IN given WHERE NOT k IN [x IN now | x.name]] END AS gone,
     [x IN now WHERE x.required AND NOT x.name IN given AND (x.pos IS NULL OR x.pos >= c.npos) | x.name] AS missing,
     NOT cur.vararg AND c.npos > size(positional) AS too_many,
     [a IN placed WHERE any(b IN positional WHERE b.pos = a.pos AND b.name <> a.name
        AND (a.name IN [x IN positional | x.name] OR b.name IN was_positional)) | a.name] AS shifted
RETURN w.key AS caller, c.key AS call, c.text AS text, c.line AS line,
       CASE WHEN c.star OR cur.takes = 'unread' THEN 'cannot tell'
            WHEN size(shifted) > 0 OR NOT c.kwstar AND (too_many OR size(gone) > 0 OR size(missing) > 0) THEN 'broken'
            ELSE 'fits' END AS verdict,
       gone, missing, too_many, shifted
ORDER BY caller, line
