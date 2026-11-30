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

Each caller a row names is graded with the contract code the local check uses
(check.grade), from texts the shared graph returns: the version the caller was
written against, the newest version the changing branch wrote in its place,
and the caller's own text. Only callers graded `broken` or `changed` are told.
ponytail: not graded again in git's merge, as `premise check` grades its
findings: the other branch may exist only on another machine. One shared graph per repository: symbol keys are paths.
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

from . import check, overlap, report

# What grading a caller needs, for each pair the two queries below find: `e` the edit that wrote the
# calling code and RESTS_ON `old`, the version it was written against; `changer` the branch that
# changed it; `other` the edit on the other branch (its branch is shown, its prompt is the one
# returned). Returned: old's text, the newest version `changer` wrote in its place (`now`, null:
# removed), and each function the edit wrote that calls `old` (`caller`, from the RESTS_ON edge's
# caller names) with its text, and as `helpers` the texts of functions in its file that it calls (a
# test's helper that builds a stub; check.HELPERS) and of the class the edit wrote around it
# (`premise check` grades a method with its class, whose text holds the helpers the method calls
# through self). Each caller is graded on its own, so a caller that still fits is not told because
# another one in the same edit does not.
# A row with no caller is an edit whose RESTS_ON edge names none (it edited the function itself, or a
# method matched by name only); it is graded with no calling code, as `premise check` grades it.
GRADED = """
MATCH (e)-[d:RESTS_ON]->(old)
OPTIONAL MATCH (e)-[:WROTE]->(c:SymbolVersion) WHERE c.name IN d.callers
OPTIONAL MATCH (old)<-[:HAS_VERSION]-(:Symbol)-[:HAS_VERSION]->(v:SymbolVersion)<-[:WROTE]-(w:ToolCall) WHERE w.branch = changer
WITH old, e, c, other.branch AS branch, why.text AS prompt, v, w ORDER BY w.ts DESC
WITH old, e, c, branch, prompt, collect(v)[0] AS now
OPTIONAL MATCH (c)-[:CALLS]->(h:SymbolVersion) WHERE h.path = c.path
OPTIONAL MATCH (e)-[:WROTE]->(k:SymbolVersion) WHERE c.name STARTS WITH k.name + '.'
RETURN old.name AS function, old.path AS defined_in, e.path AS file, c.name AS caller, branch, prompt,
       old.text AS was, old.sig AS sig, now.text AS now, now.sig AS now_sig, c.text AS text,
       collect(DISTINCT h.text) + collect(DISTINCT k.text) AS helpers
ORDER BY function, file, caller
"""
# Edits on $branch that rest on a function version an edit on another branch replaced.
# Skipped once the code that edit wrote has itself been rewritten. The change is judged against the
# newest version the changing branch wrote, not the first edit's half-finished one.
# (examples/build.py shows the first four lines on the examples page.)
RELIES = """
MATCH (mine:ToolCall {branch: $branch})-[:RESTS_ON]->(old:SymbolVersion)<-[:REPLACED]-(other:ToolCall)
WHERE other.branch <> $branch
  AND NOT EXISTS { MATCH (mine)-[:WROTE]->(:SymbolVersion)<-[:REPLACED]-(:ToolCall) }
OPTIONAL MATCH (why:Prompt {id: other.prompt})
WITH DISTINCT old, other, why, mine AS e, other.branch AS changer""" + GRADED
# The other direction: edits on other branches that rest on a version $branch replaced.
RELIED_ON = """
MATCH (mine:ToolCall {branch: $branch})-[:REPLACED]->(old:SymbolVersion)<-[:RESTS_ON]-(other:ToolCall)
WHERE other.branch <> $branch
  AND NOT EXISTS { MATCH (other)-[:WROTE]->(:SymbolVersion)<-[:REPLACED]-(:ToolCall) }
OPTIONAL MATCH (why:Prompt {id: other.prompt})
WITH DISTINCT old, other, why, other AS e, mine.branch AS changer""" + GRADED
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
    for key in ("relies", "relied_on"):
        for r in out[key]:  # graded as `premise check` grades a finding: check.grade on the texts the graph returned
            r["symbol"], r["name"] = f"{r['defined_in']}#{r['function']}", r.pop("caller") or "<module>"
            r["change"] = "removed" if r["now"] is None else "signature" if r["now_sig"] != r["sig"] else "body"
            r["verdict"], r["changes"] = check.grade(r["change"], r["symbol"], r["was"], r["now"],
                                                     [r["text"]] if r["text"] else [], r["helpers"])
    # Both branches edited the function itself: that row is the overlap, so it is said once, as the overlap.
    # ponytail: matched by function, branch and file, so a caller in the same file is dropped with it.
    both = {(o["symbol"], o["branch"]) for o in out["overlaps"]}
    for key in ("relies", "relied_on"):
        out[key] = [r for r in out[key] if not (r["file"] == r["defined_in"] and (r["symbol"], r["branch"]) in both)]
    return out


def briefed(rows, told=True):
    """The rows graded `broken` or `changed` (`told` False: the others), a class and its method
    named once, as the method."""
    return check.innermost([r for r in rows if (r["verdict"] in check.BRIEFED) == told],
                           lambda r: (r["name"], r["symbol"], r["branch"], r["file"]))


def untold(store, url, branch, known=()):
    """For the end-of-turn hook: push, ask, and return render()'s text for the callers graded
    `broken` or `changed` and overlap.message()'s for functions another branch also changed
    (git combines them or conflicts), that this machine has not said before. A caller that
    still fits is left out here (`premise team` lists it as not affected) and is not recorded
    as said, so it is told once a later change on either side stops it fitting.
    `known` holds symbols ("path#name") the local check is already reporting this turn.
    ponytail: what was said is a JSON list beside the store, not in the graph; the rows
    name edits from other machines, which the local graph does not hold."""
    result = team(store, url, branch, timeout=10)
    seen_file = Path(store).parent / "team-told.json"
    seen = set(json.loads(seen_file.read_text())) if seen_file.exists() else set()
    new = {}
    for key in ("relies", "relied_on"):
        said = lambda r: f"{key}|{branch}|{r['function']}|{r['file']}|{r['name']}|{r['branch']}"  # noqa: E731
        rows = [r for r in result[key] if r["verdict"] in check.BRIEFED and r["symbol"] not in known and said(r) not in seen]
        seen |= {said(r) for r in rows}  # a class and its method both, so the class is not told on its own later
        new[key] = briefed(rows)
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
        for fn, text in {r["function"]: r["now"] for r in new["relies"] if r["now"]}.items():
            lines = text.splitlines()   # the changed function as the other branch has it, so the agent need not guess
            out += ["", f"{fn}() as the other branch now has it:", *("    " + x for x in lines[:40]), *(["    ..."] if len(lines) > 40 else [])]
        out += ["", "The other branch may exist only on another machine, so it may not be possible to fetch it. "
                "Do not break code that works on this branch to match it. Tell the user which calls will need "
                "to change when the two branches are merged, and what the change is.", ""]
    out.append(overlap.message(both))
    return "\n".join(out).rstrip()


MERGE = {"merges": "git would merge the two changes without a conflict", "conflicts": "git will report a conflict",
         "unknown": "the merge cannot be previewed from the shared graph"}


def serious(result):
    """True when a caller no longer fits the version on the other side (graded `broken`), as `premise check` fails."""
    return any(r["verdict"] == "broken" for r in result["relies"] + result["relied_on"])


def notice(rows, key, branch):
    """report.callers_message's text for briefed rows of one direction (team()'s `key`)."""
    if key == "relied_on":
        return report.callers_message(rows, "this branch", "on this branch now")
    # The callers are on this branch; a row's `branch` is the one that changed the function.
    return "\n\n".join(report.callers_message([{**r, "branch": f"{branch} (this branch)"} for r in rows if r["branch"] == b],
                                              f"branch {b}", f"on branch {b} now")
                       for b in dict.fromkeys(r["branch"] for r in rows))


def render(result, branch):
    out, fits = [], []
    for key, line in (("relies", "  {file}{name} here calls {function}() in {defined_in}, changed on branch {branch}"),
                      ("relied_on", "  {file}{name} on branch {branch} calls {function}() in {defined_in}, changed here")):
        if briefed(result[key]):
            out += [notice(briefed(result[key]), key, branch), ""]
        fits += [line.format(**{**r, "name": "" if r["name"].startswith("<") else f" ({r['name']})"})
                 + ("" if r["text"] else " (the edit names no calling function, so no call was graded)")
                 for r in briefed(result[key], told=False)]
    if fits:  # graded with the same contract code, and the calls still fit: not told at the end of a turn
        out += ["Not affected: these calls still fit the version on the other side:", *dict.fromkeys(fits), ""]
    if result["overlaps"]:  # advice only: the exit code stays 0 for these, a conflict included (git reports it)
        out.append(f"Functions changed on {branch} and on another branch since both started from the same version:")
        for r in result["overlaps"]:
            out.append(f"  {r['name']}() in {r['file']} on branch {r['branch']}: " + MERGE[r["verdict"]])
        out.append("")
    return "\n".join(out) or f"Nothing on {branch} uses a version another branch replaced, nothing elsewhere uses one {branch} replaced, and no other branch changed a function {branch} changed."
