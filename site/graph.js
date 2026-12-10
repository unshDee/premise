// The graph page. Each example (graph-data/<name>.json, written by examples/build.py from examples/<name>.rl) is told as
// a guided story: first the code the agents changed, then the graph Premise recorded, drawn one step at a time with the
// query behind each step, then what the agent was told. Relate compiled to WebAssembly (relate/, @relate/relate-wasm
// 1.4.0) loads the same graph, runs each step's query again and any Cypher typed here.
const $ = (id) => document.getElementById(id);
const SVGNS = 'http://www.w3.org/2000/svg';
const WASM_BYTES = 7166602;   // relate/relate_bg.wasm, unpacked; the progress total when the response is compressed
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)');
// The page loads graph.js?v=<hash of this script and the data> (site/graph_export.py stamps it). Ask for the data with
// the same version, so a browser never pairs this script with data it cached for another one.
const BUILD = 'dba0d6078519';   // stamped by site/graph_export.py with the same version the page asks for
const V = new URL(import.meta.url).searchParams.get('v');
// A page from one deploy and this script from another: say so instead of failing halfway.
const MISMATCH = Boolean(V && BUILD && V !== BUILD);
const versioned = (path) => (V ? `${path}?v=${V}` : path);

// Timestamps are nanoseconds, past 2^53. Parse integers of 16+ digits as BigInt, and write them back as plain digits.
const BIG = '__premise_big__';
const parse = (text) => JSON.parse(
  // No lookbehind here: Safari before 16.4 cannot parse one, and the whole module would fail to load.
  text.replace(/("(?:[^"\\]|\\.)*")|(^|[^\w.])(-?\d{16,})(?![\d.eE])/g, (m, s, pre, n) => s || `${pre}{"${BIG}":"${n}"}`),
  (k, v) => (v && typeof v === 'object' && typeof v[BIG] === 'string' && Object.keys(v).length === 1 ? BigInt(v[BIG]) : v));
const stringify = (v) => JSON.stringify(v, (k, x) => (typeof x === 'bigint' ? BIG + x : x)).replace(new RegExp(`"${BIG}(-?\\d+)"`, 'g'), '$1');
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const ident = (s) => '`' + String(s).replace(/`/g, '``') + '`';
function h(tag, attrs, kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) (k === 'text' ? (e.textContent = v) : k === 'class' ? (e.className = v) : e.setAttribute(k, v));
  for (const c of [].concat(kids || [])) if (c != null) e.append(c);
  return e;
}
// A scroll box with class cue fades the edge past which more is hidden (graph.html styles .more-l, -r, -t, -b).
function edges(b) {
  const c = b.classList, x = Math.abs(b.scrollLeft), y = b.scrollTop;
  c.toggle('more-l', x > 1); c.toggle('more-r', x + b.clientWidth < b.scrollWidth - 1);
  c.toggle('more-t', y > 1); c.toggle('more-b', y + b.clientHeight < b.scrollHeight - 1);
}
let cuing = 0;
const recue = () => { cancelAnimationFrame(cuing); cuing = requestAnimationFrame(() => document.querySelectorAll('.cue').forEach(edges)); };
document.addEventListener('scroll', (e) => { if (e.target.classList && e.target.classList.contains('cue')) edges(e.target); }, { capture: true, passive: true });
function el(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

// ---- what each kind of node and relationship is, in plain words (the schema in docs.md, "How Relate is used") ----
const KIND = {   // [what the key calls it, what it is, swatch class]
  Session: ['Agent', 'one agent session', 'ses'], Prompt: ['Prompt', 'what the agent was asked', 'prm'],
  ToolCall: ['Edit or read', 'one tool call an agent made', 'call'],
  SymbolVersion: ['Code version', 'one version of a function, or of the code outside functions', 'ver'],
  Symbol: ['Function', 'a function across all its versions', 'sym'],
  Ref: ['Snapshot of main', 'what main held when the check ran', 'ref'],
};
// Colours are CSS variables (graph.html), so they follow the light and dark theme without a redraw.
const REL = {
  ASKED: ['var(--rel-asked)', 'the session was given this prompt'],
  MADE: ['var(--rel-made)', 'the agent made this edit or read'],
  READ: ['var(--rel-read)', 'the read saw this version'],
  WROTE: ['var(--rel-wrote)', 'the edit wrote this version'],
  REPLACED: ['var(--rel-replaced)', 'the edit removed this version'],
  RESTS_ON: ['var(--rel-rests-on)', 'the edit relies on this version'],
  CALLS: ['var(--rel-calls)', 'this code calls that version'],
  HAS_VERSION: ['var(--rel-has-version)', 'the function and each of its versions'],
  HAS: ['var(--rel-has)', 'this snapshot of main holds this version'],
  FLAGGED: ['var(--rel-flagged)', 'the edit relies on code main has changed; it points at main\'s version'],
  BREAKS: ['var(--rel-breaks)', 'this edit\'s change breaks this caller on main'],
  WARNED: ['var(--rel-warned)', 'the agent was told about this caller on another branch'],
};
const TOLD = new Set(['FLAGGED', 'BREAKS', 'WARNED']);   // drawn dashed: Premise told an agent
// What Premise does in a step, shown with its mark: on the caption, in the steps list, above the drawing.
const ROLE = { records: 'Premise records', checks: 'Premise checks', tells: 'Premise tells the agent', shares: 'Premise shares the graph' };
const ACTS = new Set(['FLAGGED', 'BREAKS', 'WARNED', 'OVERLAPS']);   // relationships the check writes: their names carry the mark
function role(st) {   // from the relationships the step names; a step can say its own with "role"
  if (st.kind === 'situation') return '';
  if (st.kind === 'told') return 'tells';
  const s = G.data.steps[st.j], t = Object.keys(s.terms || {});
  if (s.role) return s.role;
  if (t.includes('WARNED')) return 'tells';
  if (t.some((x) => ACTS.has(x) || x === 'HAS')) return 'checks';   // HAS: the snapshots of main the check takes
  if (!t.length) return s.cmd ? 'shares' : 'checks';                // a command: premise team; else the hook asking the graph
  return 'records';
}
function pmTag(r, text, cls) {   // the leaf, then the words; the steps where Premise acts (not only records) are filled
  const e = h('span', { class: 'pmtag ' + (r === 'records' ? '' : 'acts ') + (cls || '') });
  e.innerHTML = '<svg viewBox="0 0 32 32" aria-hidden="true"><use href="#leaf"/></svg>';
  e.append(h('span', { text }));
  return e;
}
const CONTEXT = new Set(['MADE', 'ASKED']);              // drawn whenever both ends are: who made what
const ORDER = Object.keys(REL);
const BRANCH = { a: 'var(--br-a)', b: 'var(--br-b)', c: 'var(--br-c)' };
const GREY = 'var(--rel-other)';   // a type or branch with no colour of its own
const VERB = { Read: 'reads', Edit: 'edits', Write: 'writes', Bash: 'runs a command on', apply_patch: 'patches' };
const AGAIN = ['', ' again', ' a third time', ' a fourth time'];

// ---- state ------------------------------------------------------------------------------------------------------
let G = null;                // the current example: data, index, steps, layout
let mod = null, db = null, trapped = false, isTrap = (e) => e instanceof WebAssembly.RuntimeError;
const cache = new Map();     // example name -> parsed data
let order = [];              // examples, in the order of graph-data/index.json
// mode: 'tour' (a step of the story) or 'result' (the rows of a question asked in the console, on the whole graph)
const state = { step: 0, mode: 'tour', rows: [], ctx: [], allowed: null, row: -1, sel: -1 };

// ---- data -------------------------------------------------------------------------------------------------------
// The key of each label: the recorder's uniqueness constraints. A store that relate push filled has none of its own.
const KEYS = { Session: 'id', Prompt: 'id', ToolCall: 'id', SymbolVersion: 'key', Symbol: 'key', Ref: 'name' };
function index(data) {
  const g = { data, story: data.story, byWasm: new Map() };
  g.KEY = { ...KEYS, ...Object.fromEntries(data.constraints.map((c) => [c.label, c.property])) };
  g.N = data.nodes.map((n, i) => ({ i, labels: n.labels, label: n.labels[0], p: n.properties, key: n.properties[g.KEY[n.labels[0]]] }));
  g.R = data.relationships.map((r, j) => ({ j, type: r.type, s: r.start, e: r.end, p: r.properties }));
  g.adj = g.N.map(() => []);
  g.R.forEach((r) => { g.adj[r.s].push(r.j); g.adj[r.e].push(r.j); });
  g.byKey = new Map(g.N.map((n) => [n.label + '\0' + n.key, n.i]));
  // A string a query returns names a node when it is the node's key, or a prompt's text.
  g.named = new Map();
  const add = (s, i) => { if (typeof s === 'string') (g.named.get(s) || g.named.set(s, []).get(s)).push(i); };
  g.N.forEach((n) => { add(n.key, n.i); if (n.label === 'Prompt') add(n.p.text, n.i); });
  // Looser, for free queries: a version's hash or source text too.
  g.idx = new Map(g.named);
  g.N.forEach((n) => { if (n.label === 'SymbolVersion') for (const s of [n.p.hash, n.p.text]) if (typeof s === 'string' && s.length > 2) (g.idx.get(s) || g.idx.set(s, []).get(s)).push(n.i); });
  g.agent = Object.fromEntries(data.story.agents.map((a) => [a.session, a]));
  G = g;
  // The story: the code first, then one step per query, then what the agent was told.
  g.steps = [{ kind: 'situation', title: 'What the agents did' },
    ...data.steps.map((s, j) => ({ kind: 'graph', j, title: s.title })),
    { kind: 'told', title: `What ${short(data.story.told.to)} was told` }];
  // What each query step lights, and the step at which each node and relationship first appears.
  g.lit = data.steps.map(lightStep);
  g.firstN = new Map(); g.firstR = new Map();
  g.lit.forEach(({ lit, litR }, j) => {
    lit.forEach((i) => { if (!g.firstN.has(i)) g.firstN.set(i, j); });
    litR.forEach((r) => { if (!g.firstR.has(r)) g.firstR.set(r, j); });
  });
  names();
  return g;
}
const other = (j, i) => (G.R[j].s === i ? G.R[j].e : G.R[j].s);
const nbrs = (i, type) => G.adj[i].filter((j) => G.R[j].type === type).map((j) => other(j, i));
const short = (name) => String(name || '').replace(/^Agent /, '');
const sessionOf = (n) => (n.label === 'Session' ? n.key : n.label === 'ToolCall' ? nbrs(n.i, 'MADE').map((i) => G.N[i].key)[0] : n.label === 'Prompt' ? nbrs(n.i, 'ASKED').map((i) => G.N[i].key)[0] : null);
const agentOf = (n) => { const sid = sessionOf(n); return G.agent[sid] || (sid ? { name: sid, branch: '' } : null); };
const byBranch = (b) => Object.values(G.agent).find((a) => a.branch === b);
const isRead = (n) => n.label === 'ToolCall' && n.p.tool === 'Read';
// The branch as the graph names it: on a shared graph premise team adds the clone, as in a@machine-1.
const branchOf = (n) => (n.label === 'Session' ? nbrs(n.i, 'MADE').map((i) => G.N[i].p.branch).find(Boolean) || (G.agent[n.key] || {}).branch : n.p.branch);

// ---- names on the drawing: plain words, the same in every step --------------------------------------------------
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
function params(text) {
  const m = (text || '').split('\n')[0].match(/^\s*(?:async\s+)?def\s+\w+\s*\(([^)]*)\)/);
  return m ? m[1].split(',').map((s) => s.trim().split(/[=:]/)[0].trim()).filter(Boolean) : null;
}
// When each version was first recorded: the edit that wrote it, or the first call that touched it.
function first(i) {
  const tsOf = (k) => G.N[k].p.ts, w = G.adj[i].find((j) => G.R[j].type === 'WROTE' && G.R[j].e === i);
  return w != null ? tsOf(G.R[w].s) : G.adj[i].map((j) => tsOf(other(j, i))).filter((t) => t != null).reduce((a, t) => (a == null || t < a ? t : a), null);
}
const after = (a, b) => (a == null ? (b == null ? 0 : 1) : b == null ? -1 : cmp(a, b));
// Versions of one function, oldest first: total(price), version 1 and total(price, tax), version 2. When the signature
// is long, the name and what changed: convert_weights(), version 2: no input_dtype.
function vlabels(vs) {
  const N = G.N, minus = (a, b) => a.filter((x) => !b.includes(x));
  return vs.map((i, k) => {
    const p = N[i].p, name = clip((p.name || '').split('.').pop(), 40), ps = params(p.text);
    const ver = vs.length > 1 ? `, version ${k + 1}` : '';
    if (p.name === '<module>') return 'top-level code' + ver;
    if (p.kind === 'file') return 'whole file' + ver;
    if (!ps) return (/^\s*class\b/.test(p.text || '') ? `class ${name}` : `${name}()`) + ver;
    const sig = `${name}(${ps.join(', ')})`;
    if (sig.length <= 28) return sig + ver;
    if (!ver) return `${name}()`;
    const prev = k ? params(N[vs[k - 1]].p.text) : null, next = k + 1 < vs.length ? params(N[vs[k + 1]].p.text) : null;
    const note = prev && minus(prev, ps).length ? 'no ' + minus(prev, ps).join(', ') : prev && minus(ps, prev).length ? 'adds ' + minus(ps, prev).join(', ') :
      next && minus(ps, next).length ? 'has ' + minus(ps, next).join(', ') : prev ? 'new body' : '';
    return `${name}()${ver}` + (note ? `: ${note}` : '');
  });
}
function names() {
  const { N } = G;
  G.name = new Map(); G.versions = new Map();
  for (const s of N.filter((n) => n.label === 'Symbol')) {
    const vs = nbrs(s.i, 'HAS_VERSION').sort((a, b) => after(first(a), first(b)) || a - b);
    G.versions.set(s.i, vs);
    vlabels(vs).forEach((l, k) => G.name.set(vs[k], l));
  }
  const seen = new Map();   // agent, file and read or not -> how many tool calls so far
  N.filter((n) => n.label === 'ToolCall').sort((a, b) => cmp(a.p.ts, b.p.ts)).forEach((n) => {
    const a = agentOf(n), who = a ? short(a.name) : n.p.branch, k = [who, n.p.path, isRead(n)].join('\0'), c = seen.get(k) || 0;
    seen.set(k, c + 1);
    G.name.set(n.i, `${who} ${VERB[n.p.tool] || n.p.tool} ${n.p.path}${c < AGAIN.length ? AGAIN[c] : ` (${c + 1})`}`);
  });
  const nows = N.filter((n) => n.label === 'Ref' && String(n.key).startsWith('now:')).length;
  N.forEach((n) => {
    if (n.label === 'Session') { const a = G.agent[n.key] || {}; G.name.set(n.i, a.machine ? `${a.name}, ${a.machine}` : a.name || n.key); }
    else if (n.label === 'Prompt') G.name.set(n.i, n.p.text != null ? '“' + n.p.text + '”' : `prompt, text on ${(agentOf(n) || {}).machine || 'its machine'}`);
    else if (n.label === 'Symbol') G.name.set(n.i, n.p.name === '<module>' ? 'top-level code' : clip((n.p.name || n.key).split('.').pop(), 40) + '()');
    else if (n.label === 'Ref') {
      const [kind, , branch] = String(n.key).split(':'), who = byBranch(branch) ? short(byBranch(branch).name) : branch;
      G.name.set(n.i, kind === 'fork' ? `main when ${who} branched` : kind === 'now' ? (nows > 1 ? `main at ${who}'s check` : 'main now') : String(n.key));
    } else if (!G.name.has(n.i)) G.name.set(n.i, String(n.key));
  });
}
const nm = (i) => G.name.get(i) || String(G.N[i].key);

// ---- layout -----------------------------------------------------------------------------------------------------
// Fixed and deterministic for a set of nodes, so a step only shows or hides nodes and nothing moves. Left: each agent,
// its prompt and its tool calls in time order, then the snapshots of main. Middle: the versions of the code, grouped by
// file, each function's versions one under the other. Right, on the whole graph only: the functions. On a phone the
// code goes under the agents instead of beside them, so a step's boxes fit the screen's width.
const NH = 24, PITCH = 30, TOP = 40, GAP = 150;
const narrow = () => innerWidth < 700;
let measure = null;
function tw(s, mono) {
  if (!measure) measure = document.createElement('canvas').getContext('2d');
  measure.font = mono ? '12px "Geist Mono", ui-monospace, Menlo, monospace' : '500 12px Geist, system-ui, -apple-system, sans-serif';
  return Math.ceil(measure.measureText(s).width) + 20;
}
const mono = (n) => n.label === 'SymbolVersion' || n.label === 'Symbol';
const dotted = (n) => n.label === 'ToolCall' || n.label === 'Session';
function layout(S) {
  const { N } = G, pos = [], labels = [], has = (i) => S.has(i), stack = G.stacked = narrow();
  const col1 = [];
  for (const s of N.filter((n) => n.label === 'Session').sort((a, b) => cmp(a.key, b.key))) {
    const rows = [s.i, ...nbrs(s.i, 'ASKED'), ...nbrs(s.i, 'MADE').sort((a, b) => cmp(N[a].p.ts, N[b].p.ts))].filter(has);
    if (rows.length) col1.push(rows);
  }
  const refs = N.filter((n) => n.label === 'Ref' && has(n.i)).sort((a, b) => cmp(a.key.split(':').pop(), b.key.split(':').pop()) || cmp(b.key, a.key));
  const width = (i) => tw(nm(i), mono(N[i])) + (dotted(N[i]) ? 14 : 0);
  // the prompt sits on the agent's row, right of it; stacked, on its own row under the agent, cut to the column's width
  const lead = (rows) => (!stack && N[rows[0]].label === 'Session' ? width(rows[0]) + 10 : 0);
  const prompts = stack ? [] : col1.flatMap((rows) => rows.filter((i) => N[i].label === 'Prompt').map((i) => lead(rows) + Math.min(280, width(i))));
  const CW = Math.max(200, ...prompts, ...col1.flat().filter((i) => N[i].label === 'ToolCall').map((i) => width(i) + 16), ...refs.map((r) => width(r.i) + 16));
  let y = TOP;
  for (const rows of col1) {
    const x0 = 12 + lead(rows);
    let used = false;   // something already sits on row y
    for (const i of rows) {
      const n = N[i];
      let t = nm(i);
      if (n.label === 'Session') pos[i] = { x: 12, y, w: width(i), t };
      else if (n.label === 'Prompt' && !stack) {
        while (t.length > 8 && tw(t) > CW + 12 - x0) t = clip(t.slice(0, -2) + '”', t.length - 1);
        pos[i] = { x: x0, y, w: CW + 12 - x0, t };
      } else {
        if (used) y += PITCH;
        if (n.label === 'Prompt') while (t.length > 8 && tw(t) > CW - 16) t = clip(t.slice(0, -2) + '”', t.length - 1);
        pos[i] = { x: 28, y, w: CW - 16, t };
      }
      used = true;
    }
    y += PITCH + 10;
  }
  if (refs.length) {
    if (S.size > 40) { labels.push({ x: 12, y: y + 12, t: 'Snapshots of main', cls: 'colh' }); y += 20; }
    for (const r of refs) { pos[r.i] = { x: 28, y, w: CW - 16, t: nm(r.i) }; y += PITCH; }
  }
  const leftEnd = y;
  // the code: files in the order they were first touched, functions in the order their first version was recorded
  const syms = N.filter((n) => n.label === 'Symbol' && (has(n.i) || G.versions.get(n.i).some(has)));
  const fileT = new Map();
  N.forEach((n) => { if (n.label === 'ToolCall' && n.p.path) fileT.set(n.p.path, after(fileT.get(n.p.path), n.p.ts) < 0 ? fileT.get(n.p.path) : n.p.ts); });
  const files = [...new Set(syms.map((s) => s.p.path))].sort((a, b) => after(fileT.get(a), fileT.get(b)) || cmp(a, b));
  const symT = (s) => G.versions.get(s.i).map(first).reduce((a, t) => (after(a, t) <= 0 ? a : t), null);
  const VX = stack ? 12 : 12 + CW + GAP, vs = syms.flatMap((s) => G.versions.get(s.i).filter(has));
  const VW = Math.max(120, ...vs.map(width));
  const SX = VX + VW + 110, codeTop = stack ? leftEnd + 40 : TOP;
  y = codeTop;
  for (const f of files) {
    labels.push({ x: VX, y: y + 12, t: f, cls: 'file', vs: vs.filter((v) => N[v].p.path === f) });
    y += 20;
    for (const s of syms.filter((n) => n.p.path === f).sort((a, b) => (a.p.name === '<module>') - (b.p.name === '<module>') || after(symT(a), symT(b)) || cmp(a.key, b.key))) {
      const y0 = y;
      for (const v of G.versions.get(s.i).filter(has)) { pos[v] = { x: VX, y, w: width(v), t: nm(v) }; y += PITCH; }
      if (has(s.i)) { pos[s.i] = { x: SX, y: y0, w: width(s.i), t: nm(s.i) }; if (y === y0) y += PITCH; }
    }
    y += 8;
  }
  const midEnd = y;
  let ox = 12; y = Math.max(leftEnd, midEnd) + 10;   // anything the schema above does not place, so nothing is dropped
  N.forEach((n) => { if (!pos[n.i] && has(n.i)) { const t = clip(nm(n.i), 24); pos[n.i] = { x: ox, y, w: tw(t, true), t }; ox += pos[n.i].w + 8; } });
  const right = Math.max(...pos.filter(Boolean).map((p) => p.x + p.w));
  const W = Math.max(right + 100, ox);   // room on the right for the loops between versions and their names
  const H = (ox > 12 ? y + PITCH : Math.max(leftEnd, midEnd)) + 4;
  labels.push({ x: 12, y: 22, t: 'Agents and what they did', cls: 'colh' }, { x: VX, y: codeTop - 18, t: 'The code, version by version', cls: 'colh', vs });
  if (syms.some((s) => has(s.i))) labels.push({ x: SX, y: codeTop - 18, t: 'Functions', cls: 'colh' });
  Object.assign(G, { pos, W, H });
  return labels;
}

function edgePath(r, k, n) {
  const { pos, N } = G, a = pos[r.s], b = pos[r.e], off = (k - (n - 1) / 2) * 5, ay = a.y + NH / 2 + off, by = b.y + NH / 2 + off;
  if (Math.abs(a.y - b.y) < 2 && b.x >= a.x + a.w) return `M${a.x + a.w},${ay} H${b.x}`;
  if (CONTEXT.has(r.type) && N[r.s].label === 'Session') return `M${a.x + 11},${a.y + NH} V${by} H${b.x}`;
  const sameCol = Math.abs(a.x - b.x) < 2;
  if (!sameCol && b.x >= a.x + a.w) { const m = (a.x + a.w + b.x) / 2; return `M${a.x + a.w},${ay} C${m},${ay} ${m},${by} ${b.x},${by}`; }
  if (!sameCol && b.x + b.w <= a.x) { const m = (a.x + b.x + b.w) / 2; return `M${a.x},${ay} C${m},${ay} ${m},${by} ${b.x + b.w},${by}`; }
  // two versions in the same column: a loop on the right, away from the edges that come in from the left
  const d = 46 + Math.abs(by - ay) * 0.15, ax = a.x + a.w, bx = b.x + b.w;
  return `M${ax},${ay} C${ax + d},${ay} ${bx + d},${by} ${bx},${by}`;
}

// The drawing holds every node that can appear: those the steps name, or all of them for the whole graph. paint()
// shows, hides and lights them per step.
function draw() {
  const S = G.whole ? new Set(G.N.map((n) => n.i)) : new Set(G.firstN.keys());
  const labels = layout(S), svg = $('svg'), { N, R, pos } = G;
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${G.W} ${G.H}`);
  svg.classList.toggle('whole', G.whole);
  applyZoom();
  const defs = el('defs', {}, svg);
  for (const [t, [c]] of Object.entries(REL)) {
    const m = el('marker', { id: 'm-' + t, viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 6, markerHeight: 6, orient: 'auto' }, defs);
    el('path', { d: 'M0,0 L8,4 L0,8 z', style: `fill:${c}` }, m);
  }
  G.heads = labels.filter((l) => l.vs);   // a heading over versions shows once one of them does
  for (const l of labels) (l.el = el('text', { x: l.x, y: l.y, class: l.cls }, svg)).textContent = l.t;
  const eg = el('g', {}, svg), ng = el('g', {}, svg);
  G.lg = el('g', { class: 'elabs', 'aria-hidden': 'true' }, svg);
  const par = new Map();
  R.forEach((r) => {
    r.el = null;
    if (!pos[r.s] || !pos[r.e]) return;
    const k = Math.min(r.s, r.e) + ',' + Math.max(r.s, r.e); (par.get(k) || par.set(k, []).get(k)).push(r.j);
  });
  for (const group of par.values()) group.forEach((j, k) => {
    const r = R[j], c = (REL[r.type] || [GREY])[0];
    r.el = el('path', { d: edgePath(r, k, group.length), pathLength: 1, class: 'e', style: `stroke:${c}`, 'marker-end': REL[r.type] ? `url(#m-${r.type})` : '' }, eg);
    if (TOLD.has(r.type)) r.el.setAttribute('stroke-dasharray', r.type === 'WARNED' ? '2 3' : '6 3');
  });
  // Nodes go into the DOM in reading order (column, row; row, column when the columns are stacked), which is also the Tab order.
  N.forEach((n) => { n.el = null; });
  const [p1, p2] = G.stacked ? ['y', 'x'] : ['x', 'y'];
  N.filter((n) => pos[n.i]).sort((a, b) => pos[a.i][p1] - pos[b.i][p1] || pos[a.i][p2] - pos[b.i][p2]).forEach((n) => {
    const p = pos[n.i];
    const g = n.el = el('g', { class: `n k-${n.label}`, transform: `translate(${p.x},${p.y})`, tabindex: 0, role: 'button', 'aria-label': plain(n) }, ng);
    el('title', {}, g).textContent = plain(n);
    el('rect', { width: p.w, height: NH, rx: n.label === 'Session' ? 12 : 2 }, g);
    let tx = 10;
    if (dotted(n)) {
      const b = String(branchOf(n)).split('@')[0];   // a@machine-1 takes branch a's colour
      el('circle', { cx: 12, cy: NH / 2, r: n.label === 'Session' ? 5 : 3.5, style: `fill:${BRANCH[b] || GREY}` }, g);
      tx = 24;
    }
    el('text', { x: tx, y: 16 }, g).textContent = p.t;
    g.addEventListener('click', () => select(n.i === state.sel ? -1 : n.i));
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(n.i === state.sel ? -1 : n.i); } });
  });
}

// ---- words ------------------------------------------------------------------------------------------------------
function plain(n) {   // one line, for the node's accessible name and tooltip
  const a = agentOf(n);
  switch (n.label) {
    case 'Session': return `${nm(n.i)}, on branch ${branchOf(n) || '?'}`;
    case 'Prompt': return n.p.text != null ? `What ${a ? a.name : 'the agent'} was asked: “${n.p.text}”` : `${a ? a.name : 'The agent'}'s prompt; its text stays on ${a && a.machine ? a.machine : 'its machine'}`;
    case 'ToolCall': return `${nm(n.i)}, on branch ${n.p.branch}`;
    case 'SymbolVersion': return `${nm(n.i)}, in ${n.p.path}`;
    case 'Symbol': return `${nm(n.i)}, in ${n.p.path}, across its versions`;
    case 'Ref': return nm(n.i) + ': a snapshot the check took';
    default: return `${n.label} ${n.key}`;
  }
}
function sentence(n) {   // what the node is, in words, for the details panel
  const a = agentOf(n), who = a ? a.name : 'an agent';
  switch (n.label) {
    case 'Session': return `${who}'s session, on branch ${branchOf(n) || '?'}${a && a.machine ? `, recorded on ${a.machine}` : ''}. It was asked one thing and made ${nbrs(n.i, 'MADE').length} tool calls, reads included.`;
    case 'Prompt': return n.p.text != null ? `What ${who} was asked: “${n.p.text}”` :
      `${who}'s prompt. The shared graph holds its id and time, not its text. The text stays on ${a && a.machine ? a.machine : 'its machine'}, where ${who} was asked: “${a ? a.asked : ''}”`;
    case 'ToolCall': {
      const wrote = nbrs(n.i, 'WROTE').map(nm), rests = G.adj[n.i].filter((j) => G.R[j].type === 'RESTS_ON' && G.R[j].s === n.i).map((j) => nm(G.R[j].e));
      return `${isRead(n) ? 'A read' : 'An edit'} by ${who} on branch ${n.p.branch}, in ${n.p.path}.` +
        (wrote.length ? ` It wrote ${wrote.join('; ')}.` : '') + (rests.length ? ` It relies on ${rests.join('; ')}.` : '');
    }
    case 'SymbolVersion': {
      const by = G.adj[n.i].filter((j) => G.R[j].type === 'WROTE').map((j) => nm(G.R[j].s));
      const what = n.p.name === '<module>' ? `the code outside any function in ${n.p.path}` : `${n.p.name}() in ${n.p.path}`;
      return `${nm(n.i)}: a version of ${what}, lines ${n.p.start} to ${n.p.end}. ` + (by.length ? `Written when ${by.join(', ')}.` : 'Recorded from a read or a snapshot, not written by a recorded edit.');
    }
    case 'Symbol': return `${nm(n.i)} in ${n.p.path}, with ${nbrs(n.i, 'HAS_VERSION').length} recorded versions.`;
    case 'Ref': return `${nm(n.i)}: a snapshot of main the check took. It holds ${nbrs(n.i, 'HAS').length} versions of the code in the files the check looked at.`;
    default: return `${n.label} ${n.key}`;
  }
}

function inspect() {
  const box = $('insp'), i = state.sel;
  box.replaceChildren();
  $('insp-close').hidden = i < 0;
  $('insp-h').textContent = i < 0 ? 'Key' : 'Details';
  if (i < 0) return box.append(key());
  const n = G.N[i];
  box.append(h('p', { class: 'say' }, sentence(n)));
  if (n.label === 'SymbolVersion' && n.p.text) box.append(h('pre', { tabindex: 0, 'aria-label': 'The code of this version', text: n.p.text }));
  box.append(h('h3', { class: 'sub', text: 'In the graph' }));
  const dl = h('dl', { class: 'props', 'aria-label': 'Type, id and properties' });
  dl.append(h('dt', { text: 'type' }), h('dd', { text: n.label }));
  for (const k of Object.keys(n.p).sort()) if (!(k === 'text' && n.label === 'SymbolVersion')) dl.append(h('dt', { text: k }), h('dd', { text: fmt(n.p[k]) }));
  box.append(dl, h('h3', { class: 'sub', text: 'Relationships' }));
  const ul = h('ul', { class: 'links', 'aria-label': 'Relationships' });
  for (const j of G.adj[i].slice().sort((a, b) => ORDER.indexOf(G.R[a].type) - ORDER.indexOf(G.R[b].type) || a - b)) {
    const r = G.R[j], m = G.N[other(j, i)], li = h('li');
    li.style.setProperty('--c', (REL[r.type] || [''])[0]);
    li.append(r.s === i ? '→ ' : '← ', h('b', { text: r.type }), ' ' + nm(m.i));
    ul.append(li);
  }
  box.append(ul);
  const q = h('button', { class: 'btn quiet', type: 'button', text: 'Query its relationships', title: 'Run a query for this node and its relationships' });
  q.addEventListener('click', () => {
    bottom('console', true); into($('bottom'));
    fill(`MATCH (n:${ident(n.label)} {${ident(G.KEY[n.label])}: $key})-[r]-(m)\nRETURN type(r) AS type, r, m\nORDER BY type, id(m)`, stringify({ key: n.key }), '');
    run();
  });
  box.append(q);
  recue();
}
function closeNode() { const was = state.sel; select(-1); const e = G.N[was] && G.N[was].el; if (e) e.focus(); }

// The key: only the kinds of node and relationship drawn right now, in plain words.
function key() {
  const frag = h('div', { class: 'key' });
  if (!graphShown()) {
    frag.append(h('p', { class: 'hint', text: 'Use Next, or the right arrow key, to go through the example one step at a time. When the graph is drawn, press any box to see what it is here.' }));
    return frag;
  }
  const kinds = new Set(G.N.filter((n) => n.el && !n.el.classList.contains('hide')).map((n) => n.label));
  const types = new Set(G.R.filter((r) => r.el && !r.el.classList.contains('hide')).map((r) => r.type));
  frag.append(h('p', { class: 'hint', text: 'Press a box, or Tab to it and press Enter, to see what it is.' }), h('h3', { class: 'sub', text: 'Boxes' }));
  frag.append(h('ul', { class: 'kinds', 'aria-label': 'Kinds of node drawn' }, Object.entries(KIND).filter(([l]) => kinds.has(l)).map(([l, [what, words, cls]]) =>
    h('li', {}, [h('i', { class: cls }), h('span', {}, [h('b', { text: what }), ' ' + words + ' ', h('small', { text: l })])]))));
  if (types.size) {
    frag.append(h('h3', { class: 'sub', text: 'Arrows' }));
    frag.append(h('ul', { class: 'rels', 'aria-label': 'Kinds of relationship drawn' }, ORDER.filter((t) => types.has(t)).map((t) => {
      const li = h('li', {}, [h('i', { class: TOLD.has(t) ? 'dash' : '' }), h('span', {}, [h('b', { text: t }), ' ' + REL[t][1]])]);
      li.style.setProperty('--c', REL[t][0]);
      return li;
    })));
  }
  return frag;
}

// ---- lighting ---------------------------------------------------------------------------------------------------
// A step lights exactly the nodes whose key (or a prompt's text) a row returns, and the relationships of the types its
// query names that join two lit nodes.
const typesIn = (stmt) => new Set(G.R.map((r) => r.type).filter((t) => new RegExp(`[:|]\\s*\`?${t}\\b`).test(stripComments(stmt))));
function lightStep(s) {
  const lit = new Set(), litR = new Set(), allowed = typesIn(s.cypher);
  (function walk(v) { if (Array.isArray(v)) v.forEach(walk); else if (typeof v === 'string') (G.named.get(v) || []).forEach((i) => lit.add(i)); })(s.rows);
  G.R.forEach((r) => { if (allowed.has(r.type) && lit.has(r.s) && lit.has(r.e)) litR.add(r.j); });
  return { lit, litR };
}
// What a free query's row names: nodes and relationships it returns, strings that are a node's key, hash or text, a file
// and function name that together name a version, and the query's parameters and string literals. Then, repeatedly:
// nodes one relationship away whose name or path#name is among those strings. Only relationships of the types the
// query mentions count (all types if it names none).
function lightRow(row, ctx, allowed) {
  const { N, R, adj } = G, lit = new Set(), litR = new Set(), strs = [...ctx];
  (function walk(v) {
    if (v == null) return;
    if (Array.isArray(v)) return v.forEach(walk);
    if (typeof v === 'string') return void strs.push(v);
    if (typeof v !== 'object') return;
    if (v.kind === 'node') { const i = G.byWasm.get(Number(v.id)); if (i != null) lit.add(i); return; }
    if (v.kind === 'relationship') {
      const s = G.byWasm.get(Number(v.start_node)), e = G.byWasm.get(Number(v.end_node));
      const j = s == null ? undefined : adj[s].find((j) => R[j].s === s && R[j].e === e && R[j].type === v.type);
      if (j != null) { litR.add(j); lit.add(s); lit.add(e); }
      return;
    }
    Object.values(v).forEach(walk);
  })(row);
  const ok = (j) => !allowed || allowed.has(R[j].type);
  const set = new Set(strs), amb = [];
  for (const s of set) { const c = G.idx.get(s); if (c) (c.length === 1 ? lit.add(c[0]) : amb.push(c)); }
  const pairs = new Map();
  N.forEach((n) => { const k = n.p.path + '#' + n.p.name; if (n.label === 'SymbolVersion' && set.has(n.p.path) && set.has(n.p.name)) (pairs.get(k) || pairs.set(k, []).get(k)).push(n.i); });
  for (const c of pairs.values()) (c.length === 1 ? lit.add(c[0]) : amb.push(c));
  const near = (i) => adj[i].some((j) => ok(j) && lit.has(other(j, i)));
  for (const c of amb) { const k = c.filter(near); (k.length ? k : c).forEach((i) => lit.add(i)); }
  const named = (m, i) => (set.has(m.p.name) && m.p.name !== N[i].p.name) ||
    (m.p.path && set.has(m.p.path + '#' + m.p.name) && m.p.path + '#' + m.p.name !== N[i].key && m.p.name !== N[i].p.name);
  for (let grew = true, round = 0; grew && round < 8; round++) {
    grew = false;
    for (const i of [...lit]) for (const j of adj[i]) { const m = other(j, i); if (ok(j) && !lit.has(m) && named(N[m], i)) { lit.add(m); grew = true; } }
  }
  R.forEach((r) => { if (ok(r.j) && lit.has(r.s) && lit.has(r.e)) litR.add(r.j); });
  return { lit, litR };
}

const cur = () => G.steps[state.step];
const graphShown = () => state.mode === 'result' || cur().kind === 'graph';
// Show the nodes and relationships up to this step, light what this step adds or names, and name its relationships.
function paint(scroll = true) {
  if (!graphShown()) return;
  let lit = new Set(), litR = new Set();
  const j = cur().kind === 'graph' ? cur().j : G.lit.length - 1;
  if (state.mode === 'result') {
    const rows = state.row >= 0 ? [state.rows[state.row]] : state.rows;
    for (const row of rows) { const o = lightRow(row, state.ctx, state.allowed); o.lit.forEach((i) => lit.add(i)); o.litR.forEach((r) => litR.add(r)); }
    if (!G.whole && [...lit].some((i) => !G.firstN.has(i))) { setWhole(true); return; }   // what the rows name is drawn
  } else ({ lit, litR } = G.lit[j]);
  const all = G.whole || state.mode === 'result';
  const on = (i) => all || G.firstN.get(i) <= j;
  G.N.forEach((n) => {
    if (!n.el) return;
    const c = n.el.classList;
    c.toggle('hide', !on(n.i)); c.toggle('now', lit.has(n.i)); c.toggle('sel', n.i === state.sel);
  });
  G.R.forEach((r) => {
    if (!r.el) return;
    const shown = on(r.s) && on(r.e) && (all || CONTEXT.has(r.type) || G.firstR.get(r.j) <= j);
    r.el.classList.toggle('hide', !shown); r.el.classList.toggle('now', litR.has(r.j));
    r.shown = shown;
  });
  sequence(j, lit, litR, !all && state.mode === 'tour' && !REDUCED.matches);
  const r = all ? '' : role(cur());   // above the drawing: what Premise does in this step, and the step's name
  $('gbadge').hidden = !r;
  if (r) $('gbadge').replaceChildren(pmTag(r, ROLE[r]), h('span', { class: 'gb-t', text: cur().title }));
  $('svg').classList.toggle('still', state.mode !== 'tour' || G.painted === state.step);   // names fade in only when the step changes
  G.painted = state.step;
  for (const l of G.heads) l.el.classList.toggle('hide', !l.vs.some(on));
  $('svg').classList.toggle('lit', lit.size > 0);
  edgeLabels(litR);
  if (state.mode === 'result') resultNote(lit, litR);
  if (state.sel < 0) inspect();
  if (scroll && lit.size) reveal(lit);
}
// Within a step, what it adds appears one thing after another, in the order the graph reads: a new box, then each
// relationship leaving a box already there, then the box it reaches. Each gets its place in line as an animation delay.
function sequence(j, lit, litR, moving) {
  const fresh = new Set(), edges = [], placed = new Set(), seq = [];
  if (moving) {
    G.N.forEach((n) => { if (n.el && G.firstN.get(n.i) === j) fresh.add(n.i); });
    const before = (r) => G.firstN.get(r.s) < j && G.firstN.get(r.e) < j && (CONTEXT.has(r.type) || G.firstR.get(r.j) < j);
    G.R.forEach((r) => { if (r.el && r.shown && (litR.has(r.j) || !before(r))) edges.push(r); });
  }
  const into = new Set(edges.map((r) => r.e));
  const put = (i) => { if (fresh.has(i) && !placed.has(i)) { placed.add(i); seq.push(G.N[i]); } };
  const left = new Set(edges);
  const flow = () => {   // every relationship whose start is there, then the box it reaches, until nothing more follows
    for (let moved = true; moved && left.size;) {
      moved = false;
      for (const r of left) {
        if (fresh.has(r.s) && !placed.has(r.s)) continue;   // its start is not there yet
        left.delete(r); seq.push(r); put(r.e); moved = true;
      }
    }
  };
  flow();   // from the boxes already drawn
  [...fresh].filter((i) => !into.has(i)).forEach((i) => { put(i); flow(); });   // then each new box nothing leads to, and what follows from it
  fresh.forEach(put); left.forEach((r) => seq.push(r));
  const gap = Math.min(0.24, 2.2 / Math.max(seq.length, 1));   // a long step still ends in about two seconds
  const at = new Map(seq.map((x, k) => [x, k * gap]));
  G.N.forEach((n) => { if (!n.el) return; n.el.classList.toggle('fresh', at.has(n)); n.el.style.animationDelay = at.has(n) ? at.get(n) + 's' : ''; });
  G.R.forEach((r) => { if (!r.el) return; r.el.classList.toggle('draw', at.has(r)); r.el.style.animationDelay = at.has(r) ? at.get(r) + 's' : ''; r.at = at.get(r); });
}
// The type of each lit relationship, written at its middle; a name that would cover another one moves along its path,
// or is left out.
function edgeLabels(litR) {
  const g = G.lg, boxes = [];
  g.replaceChildren();
  const hit = (b) => boxes.some((o) => b.x < o.x + o.w && o.x < b.x + b.w && b.y < o.y + o.h && o.y < b.y + b.h);
  for (const j of [...litR].sort((a, b) => a - b)) {
    const r = G.R[j];
    if (!r.el || r.el.classList.contains('hide') || CONTEXT.has(r.type)) continue;
    let len = 0;
    try { len = r.el.getTotalLength(); } catch (e) { continue; }
    const pm = ACTS.has(r.type), w = tw(r.type, true) - 8 + (pm ? 15 : 0), hh = pm ? 18 : 16;
    for (const t of [0.5, 0.36, 0.64, 0.25, 0.75]) {
      const p = r.el.getPointAtLength(len * t), b = { x: p.x - w / 2, y: p.y - hh / 2, w, h: hh };
      if (hit(b)) continue;
      boxes.push(b);
      const lg = el('g', { class: 'elab', transform: `translate(${b.x},${b.y})` }, g);
      if (r.at != null) lg.style.animationDelay = (r.at + 0.35) + 's';   // the name follows its line
      const c = REL[r.type] ? REL[r.type][0] : GREY;
      if (pm) {   // written by Premise's check: a filled name with the mark
        lg.classList.add('pm');
        el('rect', { width: w, height: hh, rx: 0, style: `fill:${c}` }, lg);
        el('use', { href: '#leaf', x: 4, y: 2.5, width: 13, height: 13 }, lg);
        el('text', { x: 19 + (w - 23) / 2, y: 12.5, 'text-anchor': 'middle' }, lg).textContent = r.type;
      } else {
        el('rect', { width: w, height: hh, rx: 0, style: `stroke:${c}` }, lg);
        el('text', { x: w / 2, y: 11.5, 'text-anchor': 'middle', style: `fill:${c}` }, lg).textContent = r.type;
      }
      break;
    }
  }
}
function reveal(lit) {   // scroll the drawing so the lit nodes are in view
  const box = $('canvas'), ps = [...lit].map((i) => G.pos[i]).filter(Boolean), s = G.s || 1;
  if (!ps.length || !box.clientWidth) return;
  const x0 = s * Math.min(...ps.map((p) => p.x)), x1 = s * Math.max(...ps.map((p) => p.x + p.w)), y0 = s * Math.min(...ps.map((p) => p.y)), y1 = s * Math.max(...ps.map((p) => p.y + NH));
  const br = box.getBoundingClientRect(), sr = $('svg').getBoundingClientRect();
  const ox = sr.left - br.left + box.scrollLeft, oy = sr.top - br.top + box.scrollTop;   // where the drawing sits in the scroll area
  const inX = x0 + ox >= box.scrollLeft && x1 + ox <= box.scrollLeft + box.clientWidth, inY = y0 + oy >= box.scrollTop && y1 + oy <= box.scrollTop + box.clientHeight;
  if (inX && inY) return;
  // Centre what is lit; when it does not fit, start from its top left corner.
  const at = (a, b, size, o) => Math.max(0, b - a + 40 > size ? a + o - 24 : (a + b) / 2 + o - size / 2);
  box.scrollTo({ left: inX ? box.scrollLeft : at(x0, x1, box.clientWidth, ox), top: inY ? box.scrollTop : at(y0, y1, box.clientHeight, oy), behavior: REDUCED.matches ? 'auto' : 'smooth' });
}
function setWhole(on) {
  G.whole = on; $('whole').setAttribute('aria-pressed', String(on));
  G.zoom = 'fit'; draw(); paint(false);
}

// ---- zoom: fit the drawing by default, text between 11 and 15px; buttons, Ctrl or pinch with the wheel, drag to pan --
const FONT = 12, FIT_MIN = 10 / FONT, FIT_MAX = 15 / FONT;
function fitScale() {
  const c = $('canvas'), w = c.clientWidth - 16, hh = c.clientHeight - 16;   // inside the canvas's padding
  if (w <= 0) return 1;
  // Fit the width and the height; a graph too big for that at the smallest text size scrolls.
  const s = innerWidth < 900 ? w / G.W : Math.min(w / G.W, hh / G.H);
  return Math.max(FIT_MIN, Math.min(FIT_MAX, s));
}
function applyZoom() {
  if (!G || !G.W) return;
  const s = G.s = G.zoom === 'fit' ? fitScale() : G.zoom, svg = $('svg');
  svg.setAttribute('width', Math.round(G.W * s)); svg.setAttribute('height', Math.round(G.H * s));
  $('zoom-l').textContent = Math.round(s * 100) + '%';
  $('zoom-fit').setAttribute('aria-pressed', String(G.zoom === 'fit'));
  recue();
}
function zoomTo(s, cx, cy) {   // keep the point (cx, cy) of the window where it is
  const c = $('canvas'), r = c.getBoundingClientRect();
  if (cx == null) { cx = r.left + c.clientWidth / 2; cy = r.top + c.clientHeight / 2; }
  const before = $('svg').getBoundingClientRect(), old = G.s, gx = (cx - before.left) / old, gy = (cy - before.top) / old;
  G.zoom = Math.max(0.4, Math.min(2.5, s));
  applyZoom();
  const now = $('svg').getBoundingClientRect();
  c.scrollLeft += now.left + gx * G.s - cx; c.scrollTop += now.top + gy * G.s - cy;
}
function zoomable() {
  const c = $('canvas');
  $('zoom-fit').addEventListener('click', () => { G.zoom = 'fit'; applyZoom(); });
  $('zoom-in').addEventListener('click', () => zoomTo(G.s * 1.2));
  $('zoom-out').addEventListener('click', () => zoomTo(G.s / 1.2));
  c.addEventListener('wheel', (e) => {   // a trackpad pinch arrives as a wheel event with ctrlKey set
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    zoomTo(G.s * Math.exp(-e.deltaY * 0.01), e.clientX, e.clientY);
  }, { passive: false });
  let g0 = 1;   // Safari sends a trackpad pinch as gesture events instead
  c.addEventListener('gesturestart', (e) => { e.preventDefault(); g0 = G.s; });
  c.addEventListener('gesturechange', (e) => { e.preventDefault(); zoomTo(g0 * e.scale, e.clientX, e.clientY); });
  let drag = null;   // drag the background to pan; nodes keep their clicks
  c.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || e.target.closest('.n') || e.pointerType === 'touch') return;
    drag = { x: e.clientX, y: e.clientY, l: c.scrollLeft, t: c.scrollTop };
    c.setPointerCapture(e.pointerId); c.classList.add('panning');
  });
  c.addEventListener('pointermove', (e) => { if (drag) { c.scrollLeft = drag.l - (e.clientX - drag.x); c.scrollTop = drag.t - (e.clientY - drag.y); } });
  const end = () => { drag = null; c.classList.remove('panning'); };
  c.addEventListener('pointerup', end); c.addEventListener('pointercancel', end);
  const resized = () => {
    if (!G || !G.W) return;
    if (narrow() !== G.stacked) { draw(); paint(false); }   // turned between phone and wider: stack or unstack the columns
    else if (G.zoom === 'fit') applyZoom();
  };
  if (window.ResizeObserver) new ResizeObserver(resized).observe(c);
  else window.addEventListener('resize', resized);
}
function select(i) { state.sel = i; paint(false); inspect(); if (i >= 0) into($('inspector')); }
// On wide screens the right column scrolls by itself: bring one of its panels into view there, not by scrolling the page.
function into(e) {
  const col = $('side');
  requestAnimationFrame(() => {   // after the panel has its new content
    if (col.scrollHeight <= col.clientHeight + 1) return;   // not a scroll box: narrow screens stack the panels
    const r = e.getBoundingClientRect(), c = col.getBoundingClientRect();
    const d = r.top < c.top ? r.top - c.top : r.bottom > c.bottom ? Math.min(r.bottom - c.bottom, r.top - c.top) : 0;
    if (d) col.scrollBy({ top: d, behavior: REDUCED.matches ? 'auto' : 'smooth' });
  });
}

// ---- the story: the code first, then the graph, then what the agent was told -----------------------------------
function diff(before, after) {   // a line diff (longest common subsequence): rows of [sign, text]
  const a = before ? before.split('\n') : [], b = after.split('\n'), L = a.map(() => b.map(() => 0));
  const at = (i, j) => (i < a.length && j < b.length ? L[i][j] : 0);
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1));
  const out = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { out.push([' ', a[i]]); i++; j++; } else if (i < a.length && (j >= b.length || at(i + 1, j) >= at(i, j + 1))) out.push(['-', a[i++]]); else out.push(['+', b[j++]]);
  }
  return out;
}
function marked(line, callee) {   // a line of code with each call to `callee` marked (its definition is not a call)
  const out = [], re = new RegExp(`\\b${callee}\\(`, 'g');
  let at = 0;
  for (const m of line.matchAll(re)) {
    if (line.slice(Math.max(0, m.index - 4), m.index) === 'def ') continue;
    out.push(line.slice(at, m.index), h('mark', { text: callee }));
    at = m.index + callee.length;
  }
  out.push(line.slice(at) || (out.length ? '' : ' '));
  return out;
}
function code(a, callee) {
  const d = h('div', { class: 'diff', role: 'group', tabindex: 0, 'aria-label': `${a.name}'s change to ${a.path}` }, [h('div', { class: 'f', text: `${a.path}${a.before ? '' : ', new code'}` })]);
  for (const [sg, t] of diff(a.before, a.after)) {
    const r = h('code', { class: 'r' + (sg === '+' ? ' add' : sg === '-' ? ' del' : ''), 'data-s': sg === ' ' ? '' : sg === '-' ? '−' : '+' }, marked(t, callee));
    if (sg !== ' ') r.prepend(h('span', { class: 'sr', text: sg === '-' ? 'removed: ' : 'added: ' }));
    d.append(r);
  }
  return d;
}
function situation() {
  const s = G.story, box = $('situation');
  // Agents in the order of the edits shown, read from the recorded tool calls.
  const when = (a) => { const i = G.byKey.get('ToolCall\0' + a.edit); return i == null ? null : G.N[i].p.ts; };
  const agents = s.agents.slice().sort((x, y) => after(when(x), when(y)));
  const main = agents.filter((a) => !a.aside), aside = agents.filter((a) => a.aside);
  const card = (a, k) => {
    const c = h('article', { class: 'card', 'aria-label': `${a.name}, branch ${a.branch}` }, [
      h('header', {}, [h('i', { class: 'c' }), h('b', { text: a.machine ? `${a.name}, ${a.machine}` : a.name }), h('span', { class: 'br', text: 'branch ' + a.branch }),
        h('span', { class: 'chip', text: ['edits first', 'edits second', 'edits third'][k] || '' })]),
      h('p', { class: 'asked' }, [a.machine ? `Asked on ${a.machine}: ` : 'Asked: ', h('q', { text: a.asked })]),
      h('p', { class: 'did', text: a.did }), code(a, s.callee)]);
    c.style.setProperty('--c', BRANCH[a.branch] || GREY);
    return c;
  };
  const out = h('dl', { class: 'outcome', 'aria-label': 'What happens' });
  s.outcome.forEach(([t, d], k) => out.append(h('div', { class: k === s.outcome.length - 1 ? 'last' : '' }, [h('dt', { text: t }), h('dd', { text: d })])));
  box.replaceChildren(h('div', { class: 'cards' }, main.map(card)), ...aside.map((a) => {
    const d = h('details', { class: 'aside' }, [h('summary', {}, [h('b', { text: `Also, ${a.name}` }), ` on branch ${a.branch} was asked `, h('q', { text: a.asked }), ' ' + a.did]), code(a, s.callee)]);
    d.style.setProperty('--c', BRANCH[a.branch] || GREY);
    return d;
  }), out);
}
function told() {
  const t = G.story.told;
  $('payoff').replaceChildren(h('p', { class: 'toldh' }, ['Message to ', h('b', { text: t.to }), ', ' + t.when + ':']),
    h('pre', { class: 'told', tabindex: 0, 'aria-label': `The text Premise handed ${t.to}`, text: t.text }));
}

// ---- the steps --------------------------------------------------------------------------------------------------
function tint(q) {   // a little colour for a Cypher statement: keywords, labels, relationship types, strings
  const out = h('pre', { class: 'q', tabindex: 0 });
  const re = /('(?:[^'\\]|\\.)*')|(\[[a-z]*:[A-Z_|]+)|(\(\s*\w*:\w+)|\b(MATCH|OPTIONAL|WHERE|RETURN|ORDER BY|WITH|AS|IN|IS NOT NULL|IS NULL|NOT|AND|OR|DISTINCT|EXISTS|DELETE|CREATE|count|collect|type)\b/g;
  let at = 0;
  for (const m of q.matchAll(re)) {
    out.append(q.slice(at, m.index));
    if (m[2]) {   // [r:WROTE|REPLACED: each type in its colour in the drawing and the key
      const [pre, types] = m[2].split(':');
      out.append(pre + ':');
      types.split('|').forEach((t, i) => { const e = h('span', { class: 'rel', text: t }); e.style.color = (REL[t] || [GREY])[0]; out.append(i ? '|' : '', e); });
    } else {
      const [cls, txt] = m[1] ? ['str', m[1]] : m[3] ? ['lab', m[3]] : ['kw', m[4]];
      out.append(h('span', { class: cls, text: txt }));
    }
    at = m.index + m[0].length;
  }
  out.append(q.slice(at));
  return out;
}
function table(cols, rows, label) {
  const box = h('div', { class: 'grid cue', tabindex: 0, role: 'region', 'aria-label': label });
  const t = h('table'), hr = t.createTHead().insertRow(), tb = t.createTBody();
  for (const c of cols) hr.append(h('th', { scope: 'col', text: c }));
  for (const row of rows) { const tr = tb.insertRow(); row.forEach((v, k) => { const d = h('div', { class: 'v' + (v == null ? ' null' : ''), text: fmt(v) }), td = tr.insertCell(); td.dataset.c = cols[k]; td.append(d); }); }
  t.append(tb); box.append(t);
  return box;
}
// The caption, the view (the code, the drawing or the message), the steps list and the step's query.
// Every caption of an example takes the height of its tallest one, so the drawing below keeps its size and place.
function captionHeight() {
  const cap = $('cap');
  cap.style.minHeight = '';
  G.capH = 0;
  if (innerWidth < 900) return;
  G.capH = 0;   // only the steps that draw the graph: the code and the message have no drawing to keep still
  G.steps.forEach((s, k) => { if (s.kind === 'graph') { caption(k, false); G.capH = Math.max(G.capH, cap.offsetHeight); } });
}
function caption(k, res) {
  const st = G.steps[k], n = G.steps.length;
  $('count').textContent = res ? 'Your own question' : `Step ${k + 1} of ${n}`;
  const r = res ? '' : role(st);
  if (r) $('count').append(pmTag(r, ROLE[r]));
  const terms = $('terms');
  terms.replaceChildren();
  let title, say, cmd = '';
  if (res) { title = 'Your question, on the whole graph'; say = 'The drawing lights what its rows name. Press Back or Next to return to the steps.'; }
  else if (st.kind === 'situation') { title = G.story.title; say = 'What each agent was asked and the code it changed, each on its own branch. The graph comes next.' +
    (G.story.agents.some((a) => a.machine) ? ' Each prompt\'s text stays on the machine where it was typed: the shared graph gets only its id.' : ''); }
  else if (st.kind === 'told') { const t = G.story.told; title = st.title; say = `The result: the exact text Premise handed ${t.to}, ${t.when}.` + (t.note ? ' ' + t.note : ''); }
  else {
    const s = G.data.steps[st.j];
    title = s.title; say = s.say; cmd = s.cmd || '';
    for (const [t, words] of Object.entries(s.terms || {})) {
      const d = h('div', {}, [h('dt', { text: t }), h('dd', { text: words })]);
      d.style.setProperty('--c', (REL[t] || [GREY])[0]);
      terms.append(d);
    }
  }
  terms.hidden = !terms.childElementCount;
  $('step-cmd').textContent = cmd; $('step-cmd').hidden = !cmd;
  $('step-title').textContent = title; $('say').textContent = say;
  $('next-l').textContent = k === 0 && !res ? 'Next: the graph' : 'Next';
}
function render(focus) {
  const st = cur(), n = G.steps.length, res = state.mode === 'result';
  caption(state.step, res);
  const view = res ? 'graph' : st.kind;
  $('cap').style.minHeight = view === 'graph' && G.capH ? G.capH + 'px' : '';
  $('situation').hidden = view !== 'situation'; $('payoff').hidden = view !== 'told'; $('graphview').hidden = view !== 'graph';
  $('back').disabled = !res && state.step === 0;
  $('next').disabled = !res && state.step === n - 1;
  const ol = $('steps');
  ol.replaceChildren(...G.steps.map((s, k) => {
    const on = !res && k === state.step;
    const b = h('button', { type: 'button', tabindex: k === state.step ? 0 : -1 }, [h('span', { class: 'n', text: String(k + 1), 'aria-hidden': 'true' }), h('span', { class: 'st', text: s.title }), role(s) ? pmTag(role(s), role(s), 'mini') : null]);
    b.setAttribute('aria-label', `Step ${k + 1} of ${n}${on ? ', current' : ''}: ${s.title}`);
    b.addEventListener('click', () => go(k, true));
    b.addEventListener('keydown', (e) => {   // up and down move between steps, as in a list
      const to = { ArrowDown: k + 1, ArrowUp: k - 1, Home: 0, End: n - 1 }[e.key];
      if (to == null || to < 0 || to >= n) return;
      e.preventDefault(); go(to, true);
    });
    return h('li', on ? { 'aria-current': 'step', class: 'k-' + s.kind } : { class: 'k-' + s.kind }, b);
  }));
  $('walk-pos').textContent = `${n} steps`;
  stepPanel(st.kind === 'graph' ? st.j : -1);
  if (focus) { const c = ol.querySelector('[aria-current] button'); if (c) c.focus(); }
  recue();
}
function stepPanel(j) {   // query step j's statement, rows and check in the bottom panel; j < 0: this step has no query
  $('noq').hidden = j >= 0; $('step-split').hidden = j < 0;
  const k = j < 0 ? 0 : j, s = G.data.steps[k], v = j >= 0 && G.verified ? G.verified[k] : null;
  $('step-q').replaceChildren(tint(s.cypher));
  $('step-rows').replaceChildren(table(s.columns, s.rows, `Rows of this step's query`));
  const note = $('verified');
  note.className = 'note' + (v ? (v.same ? ' ok' : ' bad') : '');
  note.textContent = `${s.rows.length} ${s.rows.length === 1 ? 'row' : 'rows'}. ` + (v ? v.text : 'These rows came from the store when this page was built; Relate in this tab runs the query again once it has started.');
  $('cmd-step').textContent = `relate --read-only -d ${G.story.source} "${s.cypher.replace(/\n/g, ' ').replace(/"/g, '\\"')}"`;
  recue();
}
function go(k, focus) {   // focus: move focus to the step's own button (when it was pressed, and has been redrawn)
  const from = document.activeElement;
  state.mode = 'tour'; state.step = Math.max(0, Math.min(G.steps.length - 1, k)); state.sel = -1; state.row = -1;
  render(focus); paint(); inspect();
  if ($('bottom').dataset.tab !== 'console') bottom('step', false);
  $('live').textContent = `Step ${state.step + 1} of ${G.steps.length}: ${$('step-title').textContent}. ${$('say').textContent}`;
  if (from && from.disabled) (from === $('next') ? $('back') : $('next')).focus();   // Next or Back just became disabled
}

// ---- free questions ---------------------------------------------------------------------------------------------
function ent(v) {
  if (v.kind === 'node') { const l = (v.labels || [])[0]; return `(:${(v.labels || []).join(':')} ${fmt(v.properties?.[G.KEY[l]] ?? v.id, false)})`; }
  return `[:${v.type}]`;
}
function fmt(v, outer = true) {
  if (v === null || v === undefined) return 'null';
  if (typeof v === 'string') return outer ? v : JSON.stringify(v);
  if (typeof v !== 'object') return String(v);
  if (Array.isArray(v)) {
    if (v.length && v.every((x) => x && (x.kind === 'node' || x.kind === 'relationship'))) {
      let out = '', prev = null;
      for (const x of v) { if (x.kind === 'node') { out += ent(x); prev = x.id; } else out += x.start_node === prev ? `-${ent(x)}->` : `<-${ent(x)}-`; }
      return out;
    }
    return '[' + v.map((x) => fmt(x, false)).join(', ') + ']';
  }
  if (v.kind === 'node' || v.kind === 'relationship') return ent(v);
  return '{' + Object.entries(v).map(([k, x]) => `${k}: ${fmt(x, false)}`).join(', ') + '}';
}
function resultNote(lit, litR) {
  const box = $('lit');
  box.replaceChildren();
  box.hidden = !state.rows.length;
  if (!state.rows.length) return;
  box.append(lit.size ? `Lit on the drawing${state.row >= 0 ? `, for row ${state.row + 1}` : ''}: ${lit.size} nodes, ${litR.size} relationships. ` : 'Nothing in this result names a node on the drawing. ');
  if (state.row >= 0) { const b = h('button', { class: 'linkish', type: 'button', text: 'Light every row' }); b.addEventListener('click', () => pickRow(-1)); box.append(b); }
  else if (state.rows.length > 1 && lit.size) box.append('Press a row to light only that row.');
}
function result() { state.sel = -1; render(); paint(); inspect(); }
function pickRow(k) {
  state.mode = 'result'; state.row = k;
  document.querySelectorAll('#result tbody tr').forEach((tr, i) => tr.setAttribute('aria-selected', String(i === k)));
  result();
}
function showError(text, where = 'The engine returned an error.') {
  $('meta').hidden = false; $('meta').textContent = where;
  $('result').replaceChildren(h('pre', { class: 'err', role: 'alert', text }));
  state.rows = []; state.row = -1; $('lit').hidden = true;
  recue(); into($('out'));
}
function stripComments(q) { return q.replace(/("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|\/\/[^\n]*|\/\*[\s\S]*?\*\//g, (m, s) => s || ' '); }
function exec(stmt, ptext) {   // the raw envelope, parsed
  return parse(db.execute(stmt, ptext || null));
}
function run() {
  if (!db || trapped) return;
  bottom('console', true);
  const stmt = $('q').value, ptext = $('p').value.trim();
  let params = {};
  if (ptext) {
    try { params = parse(ptext); if (!params || typeof params !== 'object' || Array.isArray(params)) throw new Error('expected an object, such as {"name": "total"}'); } catch (e) { return showError(e.message, 'The parameters are not a JSON object, so nothing was sent to the engine.'); }
  }
  let env;
  try { env = exec(stmt, ptext); } catch (e) {
    if (isTrap(e)) { trapped = true; $('run').disabled = true; return showError(String(e && e.message || e), 'The engine stopped (a WebAssembly trap). Reload the page to start it again.'); }
    return showError(String(e && e.message || e), 'The engine threw an error.');
  }
  window.premiseLast = env;   // the parsed envelope, for anyone comparing with the CLI from the console
  if (env.error) return showError(env.error);
  const rows = env.rows || [], cols = env.columns || [], ms = env.elapsed_ms, meta = $('meta');
  meta.hidden = false; meta.replaceChildren(h('b', { text: `${rows.length} ${rows.length === 1 ? 'row' : 'rows'}` }), typeof ms === 'number' ? `, ${ms < 1 ? ms.toFixed(2) : ms.toFixed(1)} ms in the engine.` : '.');
  const out = [], st = env.stats || {};
  const wrote = Object.entries(st).filter(([k, v]) => !/^(labels|indexes|constraints)_/.test(k) && Number(v) > 0);
  if (wrote.length || Number(st.constraints_added) || Number(st.labels_added)) {
    out.push(h('p', { class: 'note', text: `This changed the copy in this tab (${Object.entries(st).filter(([, v]) => Number(v) > 0).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(', ')}). The drawing still shows the recorded graph. Pick the example again to start over.` }));
  }
  if (cols.length) {
    const box = table(cols, rows.slice(0, 1000).map((r) => cols.map((c) => r[c])), 'Result rows');
    box.querySelectorAll('tbody tr').forEach((tr, k) => {
      tr.tabIndex = 0; tr.setAttribute('aria-selected', 'false'); tr.setAttribute('aria-label', `Row ${k + 1}: light it on the drawing`);
      tr.addEventListener('click', () => pickRow(state.row === k ? -1 : k));
      tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickRow(state.row === k ? -1 : k); } });
    });
    out.push(box);
    if (rows.length > 1000) out.push(h('p', { class: 'hint', text: `Showing the first 1000 of ${rows.length} rows.` }));
  }
  $('result').replaceChildren(...out);
  recue();
  const body = stripComments(stmt), types = typesIn(stmt);
  const lits = [...body.matchAll(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1] ?? m[2]);
  const pvals = [];
  (function walk(v) { if (typeof v === 'string') pvals.push(v); else if (v && typeof v === 'object') Object.values(v).forEach(walk); })(params);
  Object.assign(state, { mode: 'result', rows, ctx: [...lits, ...pvals], allowed: types.size ? types : null, row: -1 });
  result(); into($('out'));
}
function fill(stmt, params, about) { $('q').value = stmt; $('p').value = params; $('about').textContent = about; }
const body = (statement) => statement.replace(/^(\s*\/\/[^\n]*\n)+/, '');   // the statement without its comment header
function questions() {
  const mk = (box, title, words, go) => {
    const b = h('button', { type: 'button', 'aria-pressed': 'false', title: words || title }, [h('b', { text: title }), words ? h('span', { text: words }) : null]);
    b.addEventListener('click', () => { document.querySelectorAll('.qs button').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); go(); run(); });
    $(box).append(h('li', {}, b));
    return b;
  };
  $('saved').replaceChildren(h('h3', { text: 'Saved questions an agent can ask' })); $('start').replaceChildren();
  const about = (q) => 'Ask this when ' + q.ask + (q.note ? ' ' + q.note : '');   // note: why it reads what this graph lacks
  for (const q of G.data.questions) mk('saved', q.name, 'When ' + q.ask, () => fill(body(q.statement), stringify(q.parameters), about(q)));
  if (G.data.start.length) $('start').append(h('h3', { text: 'Queries from the docs, for this store' }));
  for (const s of G.data.start) mk('start', s.title, '', () => fill(s.statement, '', ''));
  const q = G.data.questions.find((x) => x.name === 'rests_on') || G.data.questions[0];
  fill(body(q.statement), stringify(q.parameters), about(q));
  $('saved').querySelector('button').setAttribute('aria-pressed', 'true');
  $('meta').hidden = true; $('lit').hidden = true; $('result').replaceChildren();
  $('whatif').hidden = true;   // until Relate has loaded this example and run the stale query on it
}

// ---- engine -----------------------------------------------------------------------------------------------------
const mb = (n) => (n / 1e6).toFixed(1);
function status(text, cls) {
  $('engine-text').textContent = text; $('engine').title = text;
  $('engine-dot').className = 'dot ' + (cls || 'busy'); $('engine-dot').title = text;
}
async function engine() {
  if (typeof WebAssembly !== 'object' || typeof WebAssembly.instantiate !== 'function') {
    status('This browser does not run WebAssembly, so the queries cannot run here. The steps and the drawing work without it.', 'bad');
    return;
  }
  const t0 = performance.now(), bar = $('engine-bar');
  const res = await fetch('relate/relate_bg.wasm?v=1.4.0');
  if (!res.ok) throw new Error(`relate/relate_bg.wasm: HTTP ${res.status}`);
  const total = (!res.headers.get('content-encoding') && Number(res.headers.get('content-length'))) || WASM_BYTES;
  bar.hidden = false; bar.max = total;
  const say = (got) => status(`Loading Relate 1.4.0 in WebAssembly: ${mb(got)} of ${mb(total)} MB`);
  say(0);
  let bytes;
  if (res.body && res.body.getReader) {
    const reader = res.body.getReader(), chunks = [];
    let got = 0;
    for (;;) { const { done, value } = await reader.read(); if (done) break; chunks.push(value); got += value.length; bar.value = got; say(got); }
    bytes = new Uint8Array(got);
    let o = 0;
    for (const c of chunks) { bytes.set(c, o); o += c.length; }
  } else bytes = new Uint8Array(await res.arrayBuffer());
  status('Starting Relate.');
  mod = await import('./relate/relate.js?v=1.4.0');
  ({ isWasmTrap: isTrap } = await import('./relate/trap.js?v=1.4.0'));
  await mod.default({ module_or_path: bytes });
  bar.hidden = true;
  window.premiseTiming = { engineMs: performance.now() - t0, wasmBytes: bytes.length };
  attach();
}
// A fresh in-memory database for the current example: the store's constraints, then nodes and relationships in store
// order, one UNWIND ... CREATE per run of the same label or the same type and end labels. Then every step's query runs again.
function attach() {
  if (!mod || trapped) return;
  const t = performance.now(), g = G;
  try { if (db && db.free) db.free(); } catch (e) { /* already gone */ }
  db = new mod.RelateDb();
  const ex = (q, p) => { const env = exec(q, p === undefined ? null : stringify(p)); if (env.error) throw new Error(env.error + '\nin: ' + q); return env; };
  const runs = (list, key, f) => { for (let a = 0; a < list.length;) { let b = a; while (b < list.length && key(list[b]) === key(list[a])) b++; f(list.slice(a, b)); a = b; } };
  const { N, R, KEY } = g;
  for (const c of g.data.constraints) ex(`CREATE CONSTRAINT ${ident(c.name)} FOR (n:${ident(c.label)}) REQUIRE n.${ident(c.property)} IS UNIQUE`);
  runs(N, (n) => n.labels.join('\0'), (grp) => ex(`UNWIND $rows AS p CREATE (n:${grp[0].labels.map(ident).join(':')}) SET n = p`, { rows: grp.map((n) => n.p) }));
  runs(R, (r) => [r.type, N[r.s].label, N[r.e].label].join('\0'), (grp) => {
    const a = N[grp[0].s].label, b = N[grp[0].e].label;
    ex(`UNWIND $rows AS r MATCH (a:${ident(a)} {${ident(KEY[a])}: r.a}) MATCH (b:${ident(b)} {${ident(KEY[b])}: r.b}) CREATE (a)-[x:${ident(grp[0].type)}]->(b) SET x = r.p`,
      { rows: grp.map((r) => ({ a: N[r.s].key, b: N[r.e].key, p: r.p })) });
  });
  const nn = ex('MATCH (n) RETURN count(n) AS n').rows[0].n, nr = ex('MATCH ()-[r]->() RETURN count(r) AS n').rows[0].n;
  if (Number(nn) !== N.length || Number(nr) !== R.length) throw new Error(`loaded ${nn} nodes and ${nr} relationships, expected ${N.length} and ${R.length}`);
  g.byWasm.clear();
  for (const row of ex('MATCH (n) RETURN id(n) AS i, labels(n)[0] AS l, properties(n) AS p').rows) g.byWasm.set(Number(row.i), g.byKey.get(row.l + '\0' + row.p[KEY[row.l]]));
  const tLoad = performance.now() - t;
  // Each step's query, run here: the same rows as the store gave, in any order?
  const canon = (rows) => rows.map((r) => stringify(r)).sort();
  g.verified = g.data.steps.map((s) => {
    const env = exec(s.cypher);
    if (env.error) return { same: false, text: 'Relate in this tab returned an error for this query: ' + env.error };
    const mine = (env.rows || []).map((r) => s.columns.map((c) => r[c]));
    const same = stringify(canon(mine)) === stringify(canon(s.rows));
    return { same, rows: mine, text: same ? `Ran again in this tab by Relate in WebAssembly: the same ${mine.length} ${mine.length === 1 ? 'row' : 'rows'}.` : `Ran again in this tab: ${mine.length} rows, different from the store's. Please report this.` };
  });
  window.premiseVerified = { name: g.story.name, steps: g.verified };
  if (G !== g) return;
  $('run').disabled = false;
  const ok = g.verified.every((v) => v.same);
  const tStart = window.premiseTiming ? window.premiseTiming.engineMs : 0;
  status(`Relate 1.4.0 in WebAssembly: started in ${tStart < 1000 ? Math.round(tStart) + " ms" : (tStart / 1000).toFixed(1) + " s"}, loaded this graph in ${Math.round(tLoad)} ms` + (ok ? ', every step checked' : ', some steps differ'), ok ? 'ok' : 'bad');
  const st = cur();
  stepPanel(st.kind === 'graph' ? st.j : -1);
  whatIf(g);
}

// ---- change the graph, not the code: point main's snapshot back at the version the branch forked from ------------
// The saved stale query returns an edit when main's snapshot (Ref now:...) holds a version of the function other than
// the one the branch forked from (Ref fork:...) and the one the edit rests on. This write points the snapshot back at
// the fork's version, so the same query, run again, returns no rows. Loading the example again undoes it.
const POINT_BACK = `MATCH (now:Ref {name: $now})-[h:HAS]->(cur:SymbolVersion)<-[:HAS_VERSION]-(sym:Symbol {key: $symbol})
MATCH (:Ref {name: $fork})-[:HAS]->(was:SymbolVersion)<-[:HAS_VERSION]-(sym)
DELETE h
CREATE (now)-[:HAS]->(was)`;
function whatIf(g) {   // offered when the stale query returns rows for exactly one function
  const q = g.data.questions.find((x) => x.name === 'stale'), env = q && exec(body(q.statement), stringify(q.parameters));
  const syms = env && !env.error ? [...new Set((env.rows || []).map((r) => r.symbol))] : [];
  g.what = syms.length === 1 ? { q, symbol: syms[0], n: env.rows.length, changed: false } : null;
  $('whatif').hidden = !g.what;
  if (!g.what) return;
  const i = g.byKey.get('Symbol\0' + syms[0]), vs = g.versions.get(i) || [];
  g.what.fn = /^(\s*@.*\n)*\s*class\b/.test((vs.length && g.N[vs[0]].p.text) || '') ? 'class ' + g.N[i].p.name : nm(i);
  whatIfLabel();
}
function whatIfLabel() {
  const w = G.what;
  $('whatif-go').textContent = w.changed ? 'Load the recorded graph again and run the check again' : `Point main back at the old version of ${w.fn} and run the check again`;
}
function whatIfRun() {
  const w = G.what;
  if (!w || !db || trapped) return;
  const p = w.q.parameters;
  let wrote = null;
  if (w.changed) attach();   // a fresh copy of the recorded graph; G.what is set again, unchanged
  else {
    const env = exec(POINT_BACK, stringify({ now: p.now, fork: p.fork, symbol: w.symbol }));
    if (env.error) return showError(env.error);
    wrote = env.stats || {};
  }
  G.what.changed = !w.changed;
  whatIfLabel();
  fill(body(w.q.statement), stringify(p), 'The saved stale query, run again on the graph in this tab.');
  document.querySelectorAll('.qs button').forEach((b) => b.setAttribute('aria-pressed', String(b.closest('#saved') && b.querySelector('b').textContent === 'stale')));
  run();
  const n = state.rows.length, was = `${w.n} ${w.n === 1 ? 'row' : 'rows'}`;
  $('result').prepend(...(wrote ? [
    h('p', { class: 'note', text: `First, this write ran on the graph in this tab. It changes the graph, not the code: the snapshot of main ${p.now} gets the version of ${w.fn} that main held when the branch forked (${p.fork}). The drawing still shows the recorded graph.` }),
    tint(POINT_BACK),
    h('p', { class: 'note', text: `Parameters: ${stringify({ now: p.now, fork: p.fork, symbol: w.symbol })}. ${Object.entries(wrote).filter(([, v]) => Number(v) > 0).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(', ')}. Then the stale query above: ${n} ${n === 1 ? 'row' : 'rows'}, was ${was}.` }),
  ] : [h('p', { class: 'note', text: `The graph in this tab was loaded again from the recorded example, so ${p.now} holds main's newer version of ${w.fn} again. Then the stale query above: ${n} ${n === 1 ? 'row' : 'rows'}.` })]));
}

// ---- the frame: the bottom panel's tabs, the status bar's popover -
const BT = ['step', 'console'];
function bottom(name) {   // select a bottom tab
  $('bottom').dataset.tab = name;
  BT.forEach((b) => { const on = b === name; $('bt-' + b).setAttribute('aria-selected', String(on)); $('bt-' + b).tabIndex = on ? 0 : -1; $('bp-' + b).hidden = !on; });
  recue();
}
function frame() {
  BT.forEach((b, k) => {
    $('bt-' + b).addEventListener('click', () => bottom(b));
    $('bt-' + b).addEventListener('keydown', (e) => {
      const to = { ArrowRight: k + 1, ArrowLeft: k - 1 }[e.key];
      if (to == null) return;
      e.preventDefault();
      const n = BT[(to + BT.length) % BT.length]; bottom(n); $('bt-' + n).focus();
    });
  });
  $('how').addEventListener('click', () => { const p = $('how-pop'); p.hidden = !p.hidden; $('how').setAttribute('aria-expanded', String(!p.hidden)); });
}

// ---- examples ---------------------------------------------------------------------------------------------------
async function load(name) {
  if (!cache.has(name)) {
    const r = await fetch(versioned(`graph-data/${name}.json`));
    if (!r.ok) throw new Error(`graph-data/${name}.json: HTTP ${r.status}`);
    cache.set(name, parse(await r.text()));
  }
  return cache.get(name);
}
async function show(name, focusTab) {
  document.querySelectorAll('.tab').forEach((t) => {
    const on = t.dataset.name === name;
    t.setAttribute('aria-selected', String(on)); t.tabIndex = on ? 0 : -1;
    if (!on) return;
    const box = t.closest('.tabs');   // keep the chosen tab in view in its scrolling strip
    if (t.offsetLeft < box.scrollLeft || t.offsetLeft + t.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollLeft = t.offsetLeft - 8;
    if (focusTab) t.focus({ preventScroll: true });
    $('stage').setAttribute('aria-labelledby', t.id);
  });
  const data = await load(name);
  index(data);
  G.whole = false; G.zoom = 'fit';
  $('whole').setAttribute('aria-pressed', 'false');
  Object.assign(state, { step: 0, mode: 'tour', rows: [], row: -1, sel: -1 });
  $('where').replaceChildren('a JSON copy of ', h('a', { href: `https://github.com/unshDee/premise/blob/main/${G.story.source}` }, h('code', { text: G.story.source })));
  $('cmd-serve').textContent = `relate serve -d ${G.story.source} --read-only --http 7474 --bolt 7687 --mcp 7688 --auth none`;
  $('counts').textContent = `${G.N.length} nodes · ${G.R.length} relationships`;
  situation(); told(); questions(); captionHeight();
  bottom('step');
  draw(); go(0);
  $('canvas').scrollTo(0, 0);
  const hash = name === order[0].name ? '' : '#' + name;   // the first example is the page itself: no #name in the address
  if (location.hash !== hash) history.replaceState(null, '', location.pathname + location.search + hash);
  if (mod) { $('run').disabled = true; try { attach(); } catch (e) { status('Relate did not load this example: ' + (e && e.message || e), 'bad'); } }
}

// ---- start ------------------------------------------------------------------------------------------------------
(async () => {
  if (MISMATCH) {   // reload once, from the server; if that does not help, say what to do
    let tried = false;
    try { tried = sessionStorage.getItem('premise-reload') === BUILD; sessionStorage.setItem('premise-reload', BUILD); } catch (e) { tried = true; }
    if (!tried) { location.reload(); return; }
    $('step-title').textContent = 'This page and its script come from different versions of the site. Reload the page to get both from the same one.';
    return;
  }
  try {
    const r = await fetch(versioned('graph-data/index.json'));
    if (!r.ok) throw new Error(`graph-data/index.json: HTTP ${r.status}`);
    order = await r.json();
  } catch (e) { $('step-title').textContent = 'The examples did not load: ' + e.message; return; }
  const tabs = $('tabs');
  order.forEach((e, k) => {
    const t = h('button', { class: 'tab', type: 'button', role: 'tab', id: 'tab-' + e.name, 'aria-controls': 'stage', 'aria-selected': 'false', tabindex: -1, title: e.title },
      [h('span', { class: 'h' }, [h('span', { class: 'no', text: String(k + 1).padStart(2, '0') }), h('span', { class: 't', text: e.tab })]), h('span', { class: 's', text: e.sub })]);
    t.dataset.name = e.name;
    t.addEventListener('click', () => show(e.name));
    tabs.append(t);
  });
  tabs.addEventListener('keydown', (ev) => {   // arrow keys move between examples, as in any tab list
    const k = order.findIndex((e) => e.name === G.story.name), last = order.length - 1;
    const to = { ArrowRight: k + 1, ArrowLeft: k - 1, Home: 0, End: last }[ev.key];
    if (to == null) return;
    ev.preventDefault();
    show(order[(to + order.length) % order.length].name, true);
  });
  $('back').addEventListener('click', () => go(state.mode === 'tour' ? state.step - 1 : state.step));
  $('next').addEventListener('click', () => go(state.mode === 'tour' ? state.step + 1 : state.step));
  $('whole').addEventListener('click', () => setWhole(!G.whole));
  $('run').addEventListener('click', run);
  $('whatif-go').addEventListener('click', whatIfRun);
  for (const id of ['q', 'p']) $(id).addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey || id === 'p')) { e.preventDefault(); run(); } });
  $('insp-close').addEventListener('click', closeNode);
  frame(); zoomable();
  let pending = 0;
  window.addEventListener('resize', () => { cancelAnimationFrame(pending); pending = requestAnimationFrame(() => { if (G) { captionHeight(); render(); } recue(); }); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (!$('how-pop').hidden) { $('how-pop').hidden = true; $('how').setAttribute('aria-expanded', 'false'); $('how').focus(); }
      else if (state.sel >= 0) closeNode();
      return;
    }
    // Left and right arrows step through the story, except where they already mean something.
    if ((e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || !G) return;
    if (e.target.closest && e.target.closest('input, textarea, select, [role="tab"], .grid, pre, .diff, details')) return;
    e.preventDefault();
    (e.key === 'ArrowRight' ? $('next') : $('back')).click();
  });
  const want = location.hash.slice(1);
  try { await show(order.some((e) => e.name === want) ? want : order[0].name); } catch (e) { $('step-title').textContent = 'The example did not load: ' + e.message; return; }
  window.addEventListener('hashchange', () => { const n = location.hash.slice(1); if (order.some((e) => e.name === n) && n !== G.story.name) show(n); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { if (G) { measure = null; draw(); paint(false); } });
  try { await engine(); } catch (e) { status('Relate did not start: ' + (e && e.message || e), 'bad'); }
})();
