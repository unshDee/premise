"""`premise watch`: a local page that draws every branch, its edits and the
broken premises between them, live, with a replay of how it got there.

The server is stdlib only. It turns check results into lanes, an ordered list
of events and the links between edits; the page (watch.html) only draws.
"""
import json
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import check, recorder
from .report import short

PAGE = Path(__file__).with_name("watch.html")
# ponytail: the agent is guessed from the tool-call id each CLI uses; store it on the Session if this drifts.
AGENTS = {"toolu_": "Claude Code", "exec-": "Codex", "call_": "agy", "sess-": "demo agent"}


def signature(text):
    return next((x.strip() for x in (text or "").splitlines() if x.strip().startswith(("def ", "class ", "async "))), "")


def model(cwd, base="main"):
    """Everything the page needs, for every branch that has (or had) a stale edit."""
    _, main_root, _ = recorder.git_context(Path(cwd).resolve())
    recorded = [r for r in check.read(cwd, check.BRANCHES) if r["branch"]]
    results = []
    for b in (r["branch"] for r in recorded if r["branch"] != base):
        r = check.check(cwd, b, base)
        if not r["error"] and (r["findings"] or r["resolved"]):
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
    base_ts = max((r["base_ts"] for r in results), default=0)
    for b in set(changes.values()) - {base}:  # where a changer's work reaches the base
        mine = [e["ts"] for e in edits.values() if e["branch"] == b and (e["id"] in changes or e["ts"] < base_ts + 10**9)]
        events.append({"ts": max(base_ts, max(mine) + 1), "type": "land", "lane": b})
    for b in checked:
        told = [f["told"] for f in flagged if f["branch"] == b and f["told"]]
        if told:
            events.append({"ts": min(told), "type": "told", "lane": b})
    events.sort(key=lambda e: e["ts"])
    for e in events:
        del e["ts"]  # nanoseconds do not survive JSON numbers; the order is what matters

    fixes = {f["edit"]: f["fixes"] for f in flagged}
    links = [{"from": c["edit"], "to": f["edit"], "kind": "stale", "symbol": short(f["symbol"]), "fixed_by": f["fixes"]}
             for f in flagged for c in f["changed_by"]]
    links += [{"from": d["root"], "to": d["edit"], "kind": "built", "symbol": short(d["wrote"]),
               "through": [n.split(".")[-1] + "()" for n in d["through"]], "fixed_by": fixes.get(d["root"], [])}
              for r in results for d in r["built_on"] if d["edit"] != d["root"]]
    panels = []
    for r in results:
        symbols = {}
        for f in (x for x in flagged if x["branch"] == r["branch"]):
            s = symbols.setdefault(f["symbol"], {
                "name": short(f["symbol"]), "file": f["symbol"].partition("#")[0], "severity": f["severity"],
                "was": signature(f["rested_on"]), "now": signature(f["now"]),
                "changed_by": [{"branch": c["branch"], "prompt": c["prompt"]} for c in f["changed_by"]], "edits": []})
            s["edits"].append({"id": f["edit"], "file": f["file"], "fixed_by": f["fixes"],
                               "where": ", ".join(c + "()" for c in f["callers"] or [] if not c.startswith("<"))})
        panels.append({"branch": r["branch"], "merges_cleanly": r["merges_cleanly"], "symbols": list(symbols.values()),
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
