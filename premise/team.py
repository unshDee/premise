"""premise team <url>: one graph for every machine working on a repository.

Each machine records into its own embedded store. `premise team` copies that
store, keeps each prompt's text out of the copy (unless PREMISE_TEAM_SEND_PROMPTS=1),
names each branch in it after the clone it was recorded in, and pushes the copy
into a shared graph with `relate push` (the merge keys are the uniqueness
constraints the recorder already declares; versions are keyed by a hash of their
text, so one function version seen on two machines is one node) and then asks
the shared graph, over the HTTP Query API, about this branch in both directions,
and which functions this branch and another both changed (overlap.py).

The shared graph is anything that speaks the Neo4j HTTP Query API v2, given by
its http(s) address: `relate serve -d <dir> --http <port>` on a machine everyone
can reach, or a Neo4j or Aura database (run once against Aura, see
bench/results/aura-team.md; a Bolt neo4j+s:// address is refused with the http(s)
one to use). Credentials come from NEO4J_USERNAME /
NEO4J_PASSWORD, the database name from NEO4J_DATABASE (default neo4j).

ponytail: no call-by-call grading here. A row says whether the function's
parameters changed or only its body, not whether this call breaks; the local
`premise check` stays the judge once the other branch is fetched. One shared graph per repository: symbol keys are paths.
"""
import base64
import functools
import json
import os
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from . import overlap

# Edits on $branch that rest on a function version an edit on another branch replaced.
# Skipped once the code that edit wrote has itself been rewritten. The change is judged against the
# newest version the changing branch wrote, not the first edit's half-finished one.
RELIES = """
MATCH (mine:ToolCall {branch: $branch})-[:RESTS_ON]->(old:SymbolVersion)<-[:REPLACED]-(other:ToolCall)
WHERE other.branch <> $branch
  AND NOT EXISTS { MATCH (mine)-[:WROTE]->(:SymbolVersion)<-[:REPLACED]-(:ToolCall) }
OPTIONAL MATCH (why:Prompt {id: other.prompt})
OPTIONAL MATCH (old)<-[:HAS_VERSION]-(:Symbol)-[:HAS_VERSION]->(v:SymbolVersion)<-[:WROTE]-(w:ToolCall {branch: other.branch})
WITH old, mine.path AS file, other.branch AS branch, why.text AS prompt, v, w ORDER BY w.ts DESC
WITH old, file, branch, prompt, collect(v.sig)[0] AS sig, collect(v.text)[0] AS text
RETURN DISTINCT old.name AS function, old.path AS defined_in, file, branch, prompt,
       CASE WHEN text IS NULL THEN 'removed' WHEN sig <> old.sig THEN 'signature' ELSE 'body' END AS change,
       split(old.text, '\n')[0] AS was, split(text, '\n')[0] AS now, text AS now_text
ORDER BY function, file
"""
# The other direction: edits on other branches that rest on a version $branch replaced.
RELIED_ON = """
MATCH (mine:ToolCall {branch: $branch})-[:REPLACED]->(old:SymbolVersion)<-[:RESTS_ON]-(other:ToolCall)
WHERE other.branch <> $branch
  AND NOT EXISTS { MATCH (other)-[:WROTE]->(:SymbolVersion)<-[:REPLACED]-(:ToolCall) }
OPTIONAL MATCH (why:Prompt {id: other.prompt})
OPTIONAL MATCH (old)<-[:HAS_VERSION]-(:Symbol)-[:HAS_VERSION]->(v:SymbolVersion)<-[:WROTE]-(w:ToolCall {branch: mine.branch})
WITH old, other.path AS file, other.branch AS branch, why.text AS prompt, v, w ORDER BY w.ts DESC
WITH old, file, branch, prompt, collect(v.sig)[0] AS sig, collect(v.text)[0] AS text
RETURN DISTINCT old.name AS function, old.path AS defined_in, file, branch, prompt,
       CASE WHEN text IS NULL THEN 'removed' WHEN sig <> old.sig THEN 'signature' ELSE 'body' END AS change,
       split(old.text, '\n')[0] AS was, split(text, '\n')[0] AS now, text AS now_text
ORDER BY function, file
"""
# Functions $branch and another branch both changed since both started from the
# same version; the merge is previewed here from the texts the shared graph returns.
OVERLAPS = overlap.BY_BRANCH + overlap.QUERY


# Run on a copy of the local store before it is pushed. Two clones can both have a branch called
# `feature`: on the shared graph a branch is its name plus the id of the clone it was recorded in.
# A prompt's text stays on this machine unless PREMISE_TEAM_SEND_PROMPTS=1; its node (id, ts) is pushed.
QUALIFY = "MATCH (t:ToolCall) WHERE t.branch IS NOT NULL SET t.branch = t.branch + '@' + $clone"
NO_PROMPT_TEXT = "MATCH (q:Prompt) REMOVE q.text"
# What the team queries read. Ref (check.py's snapshots of the base, named after this clone's branches) stays local.
LABELS = "Session,Prompt,ToolCall,Symbol,SymbolVersion"


def clone_id(store):
    """A random id for this store's clone of the repository, made once and kept beside the store."""
    f = Path(store).with_name(Path(store).name + ".team-id")
    if not f.exists():
        tmp = f.with_name(f"{f.name}.{os.getpid()}")
        tmp.write_text(secrets.token_hex(6))
        try:
            os.link(tmp, f)  # fails if another process made it first; then its id is used
        except FileExistsError:
            pass
        tmp.unlink()
    return f.read_text().strip()


def check_url(url):
    """The shared graph is reached over the HTTP Query API, never Bolt."""
    if not url.startswith(("http://", "https://")):
        raise RuntimeError(f"{url} is not an HTTP Query API address. premise team needs http:// or https://: "
                           "for Neo4j Aura, https://<instance id>.databases.neo4j.io (the host of the neo4j+s:// "
                           "connection URI); for a Neo4j server, http://<host>:7474 or https://<host>:7473; "
                           "for relate serve, http://<host>:<--http port>")


def push(store, url, timeout=120):
    """Merge a copy of the local store into the shared graph (see QUALIFY). Returns relate's JSON report."""
    cli = shutil.which("relate") or shutil.which("relate", path=Path.home() / ".local" / "bin")
    if not cli:
        raise RuntimeError("premise team needs the Relate CLI: curl -sSfL https://relatedb.ai/install.sh | bash")
    env = {"NEO4J_USERNAME": "none", "NEO4J_PASSWORD": "none", **os.environ}  # relate serve --auth none ignores them

    def relate(*args):
        r = subprocess.run([cli, *args], capture_output=True, text=True, env=env, timeout=timeout)
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout).strip())
        return r.stdout

    with tempfile.TemporaryDirectory() as d:
        copy = str(Path(d) / "store")
        relate("clone", str(store), copy)  # what the store holds now; the source is not written
        stmts = QUALIFY + ("" if os.environ.get("PREMISE_TEAM_SEND_PROMPTS") == "1" else "; " + NO_PROMPT_TEXT)
        relate("-d", copy, "--param", f"clone={json.dumps(clone_id(store))}", stmts)
        # relate push will not send a password over plain http to another machine unless told to.
        plain = ["--allow-plaintext"] if os.environ.get("PREMISE_TEAM_ALLOW_PLAINTEXT") == "1" else []
        try:
            return json.loads(relate("push", "--to", url, "-d", copy, "--labels", LABELS, "--json", *plain))
        except RuntimeError as e:
            if "--allow-plaintext" in str(e):
                raise RuntimeError(f"{url} is plain http on another machine, so the password would be sent unencrypted. "
                                   "Use an https:// address or an SSH tunnel to 127.0.0.1, or set "
                                   "PREMISE_TEAM_ALLOW_PLAINTEXT=1 to send it anyway.") from None
            raise


@functools.cache
def tls():
    """Python's own root certificates, plus on macOS the system's: the file macOS gives Python
    lacks newer roots (Neo4j Aura's, SSL.com 2022), which the system keychain has."""
    ctx = ssl.create_default_context()
    if sys.platform == "darwin":
        r = subprocess.run(["security", "find-certificate", "-a", "-p", "/System/Library/Keychains/SystemRootCertificates.keychain"],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout:
            ctx.load_verify_locations(cadata=r.stdout)
    return ctx


def ask(url, statement, params, timeout=30):
    """One read on the shared graph over the HTTP Query API v2; rows as dicts."""
    req = urllib.request.Request(f"{url.rstrip('/')}/db/{os.environ.get('NEO4J_DATABASE', 'neo4j')}/query/v2",
                                 json.dumps({"statement": statement, "parameters": params}).encode(),
                                 {"Content-Type": "application/json", "Accept": "application/json"})
    if os.environ.get("NEO4J_USERNAME"):
        cred = f"{os.environ['NEO4J_USERNAME']}:{os.environ.get('NEO4J_PASSWORD', '')}"
        req.add_header("Authorization", "Basic " + base64.b64encode(cred.encode()).decode())
    with urllib.request.urlopen(req, timeout=timeout, context=tls() if url.startswith("https://") else None) as resp:
        data = json.load(resp)["data"]
    return [dict(zip(data["fields"], row)) for row in data["values"]]


def team(store, url, branch, timeout=120):
    """Push, then the three questions. {"pushed", "relies", "relied_on", "overlaps"}."""
    # `relate push` copies data, not schema. Declare the recorder's uniqueness constraints on the
    # shared graph too, so two machines pushing at the same moment cannot create one node twice.
    from .recorder import SCHEMA
    check_url(url)
    for stmt in SCHEMA:
        ask(url, stmt.replace("CREATE CONSTRAINT FOR", "CREATE CONSTRAINT IF NOT EXISTS FOR"), {}, min(timeout, 30))
    out = {"pushed": push(store, url, timeout)}
    for key, q in (("relies", RELIES), ("relied_on", RELIED_ON), ("overlaps", OVERLAPS)):
        out[key] = ask(url, q, {"branch": f"{branch}@{clone_id(store)}"}, min(timeout, 30))
        for r in out[key]:  # "feature@<clone id>" is shown as "feature", or "feature in another clone" when it is this branch's name
            name = r["branch"].rsplit("@", 1)[0]
            r["branch"] = f"{name} in another clone" if name == branch else name
    out["overlaps"] = overlap.judge(out["overlaps"])
    # Both branches edited the function itself: that row is the overlap, so it is said once, as the overlap.
    # ponytail: matched by function, branch and file, so a caller in the same file is dropped with it.
    both = {(o["symbol"], o["branch"]) for o in out["overlaps"]}
    for key in ("relies", "relied_on"):
        out[key] = [r for r in out[key] if not (r["file"] == r["defined_in"] and (f"{r['defined_in']}#{r['function']}", r["branch"]) in both)]
    return out


def untold(store, url, branch, known=()):
    """For the end-of-turn hook: push, ask, and return render()'s text for the rows that
    matter (parameters changed, or removed) and overlap.message()'s for functions another
    branch also changed (git combines them or conflicts), that this machine has not said before.
    `known` holds symbols ("path#name") the local check is already reporting this turn.
    ponytail: what was said is a JSON list beside the store, not in the graph; the rows
    name edits from other machines, which the local graph does not hold."""
    result = team(store, url, branch, timeout=10)
    seen_file = Path(store).parent / "team-told.json"
    seen = set(json.loads(seen_file.read_text())) if seen_file.exists() else set()
    new = {}
    for key in ("relies", "relied_on"):
        new[key] = [r for r in result[key] if r["change"] != "body"
                    and f"{r['defined_in']}#{r['function']}" not in known
                    and f"{key}|{branch}|{r['function']}|{r['file']}|{r['branch']}" not in seen]
        seen |= {f"{key}|{branch}|{r['function']}|{r['file']}|{r['branch']}" for r in new[key]}
    # A function both branches changed: said again only once the other branch's version (`other`) changes.
    both = [r for r in result["overlaps"] if r["verdict"] != "unknown" and r["symbol"] not in known
            and f"overlaps|{branch}|{r['other']}" not in seen]
    seen |= {f"overlaps|{branch}|{r['other']}" for r in both}
    if not new["relies"] and not new["relied_on"] and not both:
        return ""
    seen_file.write_text(json.dumps(sorted(seen)))
    out = ["Premise, from the graph shared by every machine on this repository:"]
    if new["relies"] or new["relied_on"]:
        out.append(render({**new, "overlaps": []}, branch).rstrip())
        for fn, text in {r["function"]: r["now_text"] for r in new["relies"] if r["now_text"]}.items():
            lines = text.splitlines()   # the changed function as the other branch has it, so the agent need not guess
            out += ["", f"{fn}() as the other branch now has it:", *("    " + x for x in lines[:40]), *(["    ..."] if len(lines) > 40 else [])]
        out += ["", "The other branch may exist only on another machine, so it may not be possible to fetch it. "
                "Do not break code that works on this branch to match it. Tell the user which calls will need "
                "to change when the two branches are merged, and what the change is.", ""]
    out.append(overlap.message(both))
    return "\n".join(out).rstrip()


WHAT = {"signature": "its parameters changed", "removed": "it was removed", "body": "only its body changed"}
MERGE = {"merges": "git would merge the two changes without a conflict", "conflicts": "git will report a conflict",
         "unknown": "the merge cannot be previewed from the shared graph"}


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
            out.append(head)
            for r in rows:
                out.append("  " + line.format(what=WHAT[r["change"]], **r))
                if r["change"] == "signature":
                    out += [f"    was: {r['was']}", f"    now: {r['now']}"]
            out.append("")
            head = None
    if result["overlaps"]:  # advice only: the exit code stays 0 for these, a conflict included (git reports it)
        out.append(f"Functions changed on {branch} and on another branch since both started from the same version:")
        for r in result["overlaps"]:
            out.append(f"  {r['name']}() in {r['file']} on branch {r['branch']}: " + MERGE[r["verdict"]])
        out.append("")
    return "\n".join(out) or f"Nothing on {branch} uses a version another branch replaced, nothing elsewhere uses one {branch} replaced, and no other branch changed a function {branch} changed."
