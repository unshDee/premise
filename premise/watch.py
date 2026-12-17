"""`premise watch`: a local page that shows every branch with a broken premise
the way a desktop git client would: its recorded edits, the code each one wrote
as a diff, and what `premise check` says about it, live, with a replay of how
it got there.

The server is stdlib only. It turns check results into lanes, an ordered list
of events (each edit with the recorded text of the symbols it wrote and
replaced, as diff rows), the links between edits and one panel per checked
branch; the page (watch.html) only draws.
"""
import difflib
import json
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import check, recorder
from .contract import header
from .report import short

PAGE = Path(__file__).with_name("watch.html")
# Limit: the agent is guessed from the tool-call id each CLI uses; store it on the Session if this drifts.
AGENTS = {"toolu_": "Claude Code", "exec-": "Codex", "call_": "agy", "sess-": "demo agent"}
WHAT = {"signature": "changed its signature", "body": "changed its body", "removed": "was removed", "file": "changed"}
CODE = """
MATCH (t:ToolCall)-[r:WROTE|REPLACED]->(v:SymbolVersion) WHERE t.id IN $ids
RETURN t.id AS id, type(r) AS rel, v.name AS name, v.start AS start, v.text AS text, v.hash AS hash
"""


def code(cwd, ids):
    """{edit id: the symbols it touched}, each as diff rows [sign, old line, new line, text]
    built from the version the edit REPLACED and the one it WROTE. A symbol with
    no recorded text (a file that is not parseable Python) is left out."""
    touched = {}
    for r in check.read(cwd, CODE, {"ids": ids}):
        touched.setdefault(r["id"], {}).setdefault(r["name"], {})[r["rel"]] = r
    out = {}
    for edit, names in touched.items():
        blocks = []
        for name, v in names.items():
            if any(name.startswith(n + ".") for n in names):
                continue  # inside a class this edit also rewrote: the class's diff shows it
            old, new = v.get("REPLACED"), v.get("WROTE")
            # A text the recorder cut no longer hashes to its version.
            cut = [bool(x and x["text"]) and recorder.sha(x["text"].encode()) != x["hash"] for x in (old, new)]
            # A cut text ends mid-line, at a different place on each side: leave that line out of the diff.
            a, b = ((x["text"] or "").splitlines()[:-1 if c else None] if x else [] for x, c in zip((old, new), cut))
            if not a and not b:
                continue
            # Top-level statements are stored joined together, so their line numbers are not known.
            at = [x["start"] if x and name != "<module>" else None for x in (old, new)]
            def no(side, i):
                return at[side] + i if at[side] else None
            rows = []
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
                if tag == "equal":
                    rows += [[" ", no(0, i), no(1, j), a[i]] for i, j in zip(range(i1, i2), range(j1, j2))]
                else:
                    rows += [["-", no(0, i), None, a[i]] for i in range(i1, i2)]
                    rows += [["+", None, no(1, j), b[j]] for j in range(j1, j2)]
            blocks.append({"name": name, "start": (new or old)["start"], "rows": rows, "new": not old, "deleted": not new,
                           "truncated": any(cut)})
        out[edit] = sorted(blocks, key=lambda k: (k["name"] != "<module>", k["start"]))
    return out


def model(cwd, base="main"):
    """Everything the page needs, for every branch that has (or had) a stale edit."""
    _, main_root, _ = recorder.git_context(Path(cwd).resolve())
    recorded = [r for r in check.read(cwd, check.BRANCHES) if r["branch"]]
    results = []
    for b in (r["branch"] for r in recorded if r["branch"] != base):
        r = check.check(cwd, b, base)
        if not r["error"] and any(r[x] for x in ("findings", "resolved", "breaks", "breaks_resolved")):
            results.append(r)
    edits = {e["id"]: e for r in results for e in r["edits"]}
    flagged = [dict(f, open=o, branch=r["branch"]) for r in results
               for o, fs in ((True, r["findings"]), (False, r["resolved"])) for f in fs]
    changes = {c["edit"]: c["branch"] for f in flagged for c in f["changed_by"]}
    checked = [r["branch"] for r in results]
    changers = sorted(set(changes.values()) - {base, *checked})
    lanes = [base, *changers, *checked]

    events = [{"ts": e["ts"], "type": "edit", "lane": e["branch"], "id": e["id"], "file": e["file"], "tool": e["tool"],
               "wrote": [n.split(".")[-1] + "()" for n in e["wrote"] if n and not n.startswith("<")]}
              for e in edits.values() if e["branch"] in lanes]
    # Limit: every poll carries every edit's text; send it per edit on demand if a store makes /state heavy.
    texts = code(cwd, [e["id"] for e in events])
    for e in events:
        e["code"] = texts.get(e["id"], [])
    base_ts = max((r["base_ts"] for r in results), default=0)
    for b in set(changes.values()) - {base}:  # where a changer's work reaches the base
        mine = [e["ts"] for e in edits.values() if e["branch"] == b and (e["id"] in changes or e["ts"] < base_ts + 10**9)]
        events.append({"ts": max(base_ts, max(mine) + 1), "type": "land", "lane": b})
    for r in results:
        told = [f["told"] for x in ("findings", "resolved", "breaks", "breaks_resolved") for f in r[x] if f["told"]]
        if told:
            events.append({"ts": min(told), "type": "told", "lane": r["branch"]})
    events.sort(key=lambda e: e["ts"])
    for e in events:
        del e["ts"]  # nanoseconds do not survive JSON numbers; the order is what matters

    fixes = {f["edit"]: f["fixes"] for f in flagged}
    def what(f, changes):
        return "; ".join(changes).replace("`", "") or WHAT[f["severity"]]
    links = [{"from": c["edit"], "to": f["edit"], "kind": "stale", "symbol": short(f["symbol"]), "fixed_by": f["fixes"],
              "what": what(f, f["changes"]), "callers": f["callers"] or []}
             # `from` is None when the base changed in a way nobody recorded (a commit made outside an agent session).
             for f in flagged for c in f["changed_by"] or [{"edit": None}]]
    links += [{"from": d["root"], "to": d["edit"], "kind": "built", "symbol": short(d["wrote"]),
               "through": [n.split(".")[-1] + "()" for n in d["through"]], "fixed_by": fixes.get(d["root"], []),
               "callers": [d["wrote"].partition("#")[2]]}
              for r in results for d in r["built_on"] if d["edit"] != d["root"]]
    panels = []
    for r in results:
        symbols = {}
        for f in (x for x in flagged if x["branch"] == r["branch"]):
            s = symbols.setdefault(f["symbol"], {
                "name": short(f["symbol"]), "file": f["symbol"].partition("#")[0], "severity": f["severity"],
                "was": header(f["rested_on"]), "now": header(f["now"]), "changes": [],
                "changed_by": [{"branch": c["branch"], "prompt": c["prompt"]} for c in f["changed_by"]], "edits": []})
            s["changes"] += [c for c in f["changes"] if c not in s["changes"]]
            s["what"] = what(f, s["changes"])
            s["edits"].append({"id": f["edit"], "file": f["file"], "fixed_by": f["fixes"], "verdict": f["verdict"],
                               "unread": f.get("unread") or False, "where": ", ".join(c + "()" for c in check.innermost(f["callers"] or []) if not c.startswith("<"))})
        # The other direction: functions this branch changed that callers now on the base still call the old way.
        cut = {}
        for o, fs in ((True, r["breaks"]), (False, r["breaks_resolved"])):
            for f in fs:
                s = cut.setdefault(f["symbol"], {"name": short(f["symbol"]), "file": f["symbol"].partition("#")[0],
                                                 "severity": f["severity"], "was": header(f["was"]), "now": header(f["new"]),
                                                 "changes": [], "callers": []})
                s["changes"] += [c for c in f["changes"] if c not in s["changes"]]
                s["what"] = f"was removed on {r['branch']}" if f["new"] is None else f"changed on {r['branch']}: it " + (
                    "; ".join(s["changes"]).replace("`", "") or f"has a new {f['severity']}")
                s["callers"].append({"file": f["caller_file"], "where": "" if f["caller"].startswith("<") else f["caller"] + "()",
                                     "open": o, "verdict": f["verdict"], "edit": f["edit"], "fixed_by": f["fixes"]})
        panels.append({"branch": r["branch"], "merges_cleanly": r["merges_cleanly"], "symbols": list(symbols.values()),
                       "breaks": list(cut.values()),
                       "built": [{"id": d["edit"], "root": d["root"], "file": d["file"],
                                  "path": " → ".join([short(d["wrote"]), *(n.split(".")[-1] + "()" for n in d["through"])])}
                                 for d in r["built_on"]]})

    def agent(lane):
        first = next((e["id"] for e in events if e["type"] == "edit" and e["lane"] == lane), "")
        return next((name for prefix, name in AGENTS.items() if first.startswith(prefix)), "")

    return {"repo": main_root.name, "base": base, "lanes": [{"name": b, "agent": agent(b)} for b in lanes],
            "events": events, "links": links, "panels": panels,
            "recorded": {"branches": len(recorded), "calls": sum(r["calls"] for r in recorded)}}


def serve(cwd, base="main", port=7373, open_browser=True, autoplay=False):
    cache = {"at": 0.0, "body": b"{}"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?")[0].split("#")[0]
            if path == "/state":
                if time.time() - cache["at"] > 1:  # the check takes the writer lock; do not run it per request
                    try:
                        body = dict(model(cwd, base), autoplay=autoplay)
                    except Exception as e:
                        body = {"error": f"{type(e).__name__}: {e}"}
                    cache.update(at=time.time(), body=json.dumps(body).encode())
                body, kind = cache["body"], "application/json"
            elif path in ("/", "/index.html"):
                body, kind = PAGE.read_bytes(), "text/html; charset=utf-8"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", port), Handler)  # local only
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"premise watch: {url}  (ctrl+c to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
