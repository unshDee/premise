"""premise team <url>: one graph for every machine working on a repository.

Each machine records into its own embedded store. `premise team` pushes that
store into a shared graph with `relate push` (the merge keys are the uniqueness
constraints the recorder already declares; versions are keyed by a hash of their
text, so one function version seen on two machines is one node) and then asks
the shared graph, over the HTTP Query API, about this branch in both directions.

The shared graph is anything that speaks the Neo4j HTTP Query API v2:
`relate serve -d <dir> --http <port>` on a machine everyone can reach, or a
Neo4j or Aura database. Credentials come from NEO4J_USERNAME / NEO4J_PASSWORD.

ponytail: no call-by-call grading here. A row says whether the function's
parameters changed or only its body, not whether this call breaks; the local
`premise check` stays the judge once the other branch is fetched. One shared graph per repository: symbol keys are paths.
"""
import base64
import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

# Edits on $branch that rest on a function version an edit on another branch replaced.
# Skipped once the code that edit wrote has itself been rewritten.
RELIES = """
MATCH (mine:ToolCall {branch: $branch})-[:RESTS_ON]->(old:SymbolVersion)<-[:REPLACED]-(other:ToolCall)
WHERE other.branch <> $branch
  AND NOT EXISTS { MATCH (mine)-[:WROTE]->(:SymbolVersion)<-[:REPLACED]-(:ToolCall) }
OPTIONAL MATCH (why:Prompt {id: other.prompt})
OPTIONAL MATCH (other)-[:WROTE]->(new:SymbolVersion)<-[:HAS_VERSION]-(:Symbol)-[:HAS_VERSION]->(old)
RETURN DISTINCT old.name AS function, old.path AS defined_in, mine.path AS file,
       other.branch AS branch, why.text AS prompt,
       CASE WHEN new IS NULL THEN 'removed' WHEN new.sig <> old.sig THEN 'signature' ELSE 'body' END AS change
ORDER BY function, file
"""
# The other direction: edits on other branches that rest on a version $branch replaced.
RELIED_ON = """
MATCH (mine:ToolCall {branch: $branch})-[:REPLACED]->(old:SymbolVersion)<-[:RESTS_ON]-(other:ToolCall)
WHERE other.branch <> $branch
  AND NOT EXISTS { MATCH (other)-[:WROTE]->(:SymbolVersion)<-[:REPLACED]-(:ToolCall) }
OPTIONAL MATCH (why:Prompt {id: other.prompt})
OPTIONAL MATCH (mine)-[:WROTE]->(new:SymbolVersion)<-[:HAS_VERSION]-(:Symbol)-[:HAS_VERSION]->(old)
RETURN DISTINCT old.name AS function, old.path AS defined_in, other.path AS file,
       other.branch AS branch, why.text AS prompt,
       CASE WHEN new IS NULL THEN 'removed' WHEN new.sig <> old.sig THEN 'signature' ELSE 'body' END AS change
ORDER BY function, file
"""


def push(store, url):
    """Merge the local store into the shared graph. Returns relate's JSON report."""
    cli = shutil.which("relate") or shutil.which("relate", path=Path.home() / ".local" / "bin")
    if not cli:
        raise RuntimeError("premise team needs the Relate CLI: curl -sSfL https://relatedb.ai/install.sh | bash")
    env = {"NEO4J_USERNAME": "none", "NEO4J_PASSWORD": "none", **os.environ}  # relate serve --auth none ignores them
    r = subprocess.run([cli, "push", "--to", url, "-d", str(store), "--json"], capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip())
    return json.loads(r.stdout)


def ask(url, statement, params):
    """One read on the shared graph over the HTTP Query API v2; rows as dicts."""
    req = urllib.request.Request(f"{url.rstrip('/')}/db/{os.environ.get('NEO4J_DATABASE', 'neo4j')}/query/v2",
                                 json.dumps({"statement": statement, "parameters": params}).encode(),
                                 {"Content-Type": "application/json", "Accept": "application/json"})
    if os.environ.get("NEO4J_USERNAME"):
        cred = f"{os.environ['NEO4J_USERNAME']}:{os.environ.get('NEO4J_PASSWORD', '')}"
        req.add_header("Authorization", "Basic " + base64.b64encode(cred.encode()).decode())
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)["data"]
    return [dict(zip(data["fields"], row)) for row in data["values"]]


def team(store, url, branch):
    """Push, then both questions. {"pushed", "relies", "relied_on"}."""
    return {"pushed": push(store, url),
            "relies": ask(url, RELIES, {"branch": branch}),
            "relied_on": ask(url, RELIED_ON, {"branch": branch})}


WHAT = {"signature": "its parameters changed", "removed": "it was removed", "body": "only its body changed"}


def serious(result):
    """True when a row is more than a change inside a function's body."""
    return any(r["change"] != "body" for r in result["relies"] + result["relied_on"])


def render(result, branch):
    out = []
    for key, head, line in (
            ("relies", f"Code on {branch} uses a function version that was changed on another machine or branch:",
             "{function}() in {defined_in} was changed on branch {branch} ({what}); {file} here still uses the old version"),
            ("relied_on", f"A change on {branch} replaced a function version that other branches still use:",
             "{function}() in {defined_in} was changed here ({what}); {file} on branch {branch} still uses the old version")):
        rows = sorted(result[key], key=lambda r: r["change"] == "body")
        if rows:
            out += [head, *("  " + line.format(what=WHAT[r["change"]], **r) for r in rows), ""]
    return "\n".join(out) or f"Nothing on {branch} uses a version another branch replaced, and nothing elsewhere uses one {branch} replaced."
