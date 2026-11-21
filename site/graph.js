// The graph page. Each example (graph-data/<name>.json, written by examples/build.py from examples/<name>.rl) is told as a
// story, drawn as an SVG, walked through with real queries whose rows came from the store, and loaded into Relate
// compiled to WebAssembly (relate/, @relate/relate-wasm 1.0.1), which runs each step's query again and any Cypher typed here.
const $ = (id) => document.getElementById(id);
const SVGNS = 'http://www.w3.org/2000/svg';
const WASM_BYTES = 6932319;   // relate/relate_bg.wasm, unpacked; the progress total when the response is compressed
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)');
// The page loads graph.js?v=<hash of this script and the data> (site/graph_export.py stamps it). Ask for the data with
// the same version, so a browser never pairs this script with data it cached for another one.
const BUILD = '5eace3d49114';   // stamped by site/graph_export.py with the same version the page asks for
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
function el(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

// ---- what each kind of node and relationship is, in words (the schema in docs.md, "How Relate is used") ------
const KIND = {
  Session: ['ses', 'one agent session'], Prompt: ['prm', 'what the agent was asked'],
  ToolCall: ['', 'one tool call: a Read, or an edit (Edit, Write, Bash)'],
  SymbolVersion: ['', 'one version of a function, class or top-level code'],
  Symbol: ['sym', 'a function or class in a file, across its versions'],
  Ref: ['ref', 'a snapshot of main, taken by premise check: where a branch forked, or now'],
};
const REL = {
  ASKED: ['#7a7e85', 'the session was given this prompt'],
  MADE: ['#7a7e85', 'the session made this tool call'],
  READ: ['#6b6f76', 'the tool call read this version'],
  WROTE: ['#6aab73', 'the edit wrote this version'],
  REPLACED: ['#f75464', 'the edit replaced this version'],
  RESTS_ON: ['#f2c55c', 'the edit calls this version of a function'],
  CALLS: ['#56a8f5', 'this version of the code calls that one'],
  HAS_VERSION: ['#9da0a8', 'the function and each version of it'],
  HAS: ['#8a8e96', 'this snapshot of main holds this version'],
  FLAGGED: ['#f0705a', 'the edit rests on code main has changed since; it points at main\'s version'],
  BREAKS: ['#e0559b', 'the change in this edit breaks this caller on main'],
  WARNED: ['#c792ea', 'the edit\'s agent was told about this caller on another branch'],
};
const TOLD = new Set(['FLAGGED', 'BREAKS', 'WARNED']);   // drawn dashed: Premise told an agent
const HIDDEN = new Set(['READ', 'HAS']);                 // start hidden; shown when lit
const ORDER = Object.keys(REL);
const BRANCH = { a: '#56a8f5', b: '#b189f5', c: '#4fbfb0' };

// ---- state ------------------------------------------------------------------------------------------------------
let G = null;                // the current example: data, index, layout
let mod = null, db = null, trapped = false, isTrap = (e) => e instanceof WebAssembly.RuntimeError;
const cache = new Map();     // example name -> parsed data
let order = [];              // examples, in the order of graph-data/index.json
const state = { step: 0, mode: 'tour', rows: [], ctx: [], allowed: null, row: -1, sel: -1 };

// ---- data -------------------------------------------------------------------------------------------------------
function index(data) {
  const g = { data, story: data.story, reads: false, byWasm: new Map() };
  g.KEY = Object.fromEntries(data.constraints.map((c) => [c.label, c.property]));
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
  return g;
}
const other = (j, i) => (G.R[j].s === i ? G.R[j].e : G.R[j].s);
const nbrs = (i, type) => G.adj[i].filter((j) => G.R[j].type === type).map((j) => other(j, i));
const agentOf = (n) => {   // the agent a node belongs to: its session, or the session that made the tool call
  const sid = n.label === 'Session' ? n.key : n.label === 'ToolCall' ? nbrs(n.i, 'MADE').map((i) => G.N[i].key)[0] : n.label === 'Prompt' ? nbrs(n.i, 'ASKED').map((i) => G.N[i].key)[0] : null;
  return G.agent[sid] || (sid ? { name: sid, branch: '' } : null);
};
const isRead = (n) => n.label === 'ToolCall' && n.p.tool === 'Read';
const shown = (i) => !isRead(G.N[i]) || G.reads;

// ---- layout -----------------------------------------------------------------------------------------------------
const CH = 7.25, NH = 22, PITCH = 28, TOP = 46, VMAX = 21;
const tw = (s) => Math.ceil(s.length * CH) + 18;
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
// Labels for the versions of one function, oldest first. Short signatures are shown whole: v1 total(price),
// v2 total(price, tax). When they do not fit, each version says what differs from its neighbour: v1 with input_dtype,
// v2 −input_dtype, v3 new body. A label never hides the change between two versions behind an ellipsis.
function vlabels(vs) {
  const N = G.N;
  const params = (i) => {
    const m = (N[i].p.text || '').split('\n')[0].match(/^\s*(?:async\s+)?def\s+\w+\s*\(([^)]*)\)/);
    return m ? m[1].split(',').map((s) => s.trim().split(/[=:]/)[0].trim()).filter(Boolean) : null;
  };
  const whole = (i) => {
    const p = N[i].p, short = (p.name || '').split('.').pop();
    if (p.kind === 'file') return 'whole file';
    if (p.name === '<module>') return 'top-level code';
    const ps = params(i);
    return ps ? `${short}(${ps.join(', ')})` : /^\s*class\b/.test(p.text || '') ? `class ${short}` : `${short}()`;
  };
  const full = vs.map(whole);
  const minus = (a, b) => a.filter((x) => !b.includes(x));
  return vs.map((i, k) => {
    const v = `v${k + 1} `, ps = params(i), prev = k ? params(vs[k - 1]) : null, next = k + 1 < vs.length ? params(vs[k + 1]) : null;
    if (k && full[k] === full[k - 1]) return v + (ps ? 'new body' : 'changed');
    if (full.every((f) => f.length + 3 <= VMAX)) return v + full[k];
    if (ps && prev) {
      const d = [...minus(prev, ps).map((x) => '−' + x), ...minus(ps, prev).map((x) => '+' + x)].join(' ');
      if (d) return v + clip(d, VMAX - 3);
    }
    if (ps && next && minus(ps, next).length) return v + clip('with ' + minus(ps, next).join(', '), VMAX - 3);
    const sh = (N[i].p.name || '').split('.').pop() + '(…)';   // nothing differs in the signature: name it, and keep it short
    return v + (full[k].length + 3 <= VMAX ? full[k] : sh.length + 3 <= VMAX ? sh : clip(full[k], VMAX - 3));
  });
}
// Fixed and deterministic. Left: each agent's session, its prompt, and its tool calls in time order, then the snapshots
// of main. Middle: one row per function, grouped by file, its versions left to right in the order they were first
// recorded. Right: the function's name. Monospace text is measured as 7.25px a character, so the layout does not wait
// for fonts.
function layout() {
  const { N } = G, pos = [], labels = [];
  const tsOf = (i) => N[i].p.ts;
  const first = (i) => {   // when a version was first recorded: the edit that wrote it, or the first call that touched it
    const w = G.adj[i].find((j) => G.R[j].type === 'WROTE' && G.R[j].e === i);
    return w != null ? tsOf(G.R[w].s) : G.adj[i].map((j) => tsOf(other(j, i))).filter((t) => t != null).reduce((a, t) => (a == null || t < a ? t : a), null);
  };
  const after = (a, b) => (a == null ? (b == null ? 0 : 1) : b == null ? -1 : cmp(a, b));
  const sessions = N.filter((n) => n.label === 'Session').sort((a, b) => cmp(a.key, b.key));
  const calls = new Map(sessions.map((s) => [s.i, nbrs(s.i, 'MADE').filter(shown).sort((a, b) => cmp(tsOf(a), tsOf(b)))]));
  const tlabel = (n) => [n.key.replace(/^sess-/, ''), clip(n.p.path || '', 16)];   // the tool is in the tooltip and the Inspector
  const refs = N.filter((n) => n.label === 'Ref').sort((a, b) => cmp(a.key.split(':').pop(), b.key.split(':').pop()) || cmp(b.key, a.key));
  const TCW = Math.max(130, ...[...calls.values()].flat().map((i) => tw(tlabel(N[i]).join(' ')) + 14), ...refs.map((r) => tw(r.key)));
  const LW = 28 + TCW;
  let y = TOP;
  for (const s of sessions) {
    const name = (G.agent[s.key] || {}).name || s.key;
    pos[s.i] = { x: 12, y, w: tw(name) + 16, t: [name] };
    y += PITCH;   // the prompt on its own row, under the agent, as wide as the tool calls
    for (const p of nbrs(s.i, 'ASKED')) { pos[p] = { x: 28, y, w: TCW, t: ['“' + clip(N[p].p.text || '', Math.floor((TCW - 24) / 7.0)) + '”'] }; y += PITCH; }
    for (const t of calls.get(s.i)) { pos[t] = { x: 28, y, w: TCW, t: tlabel(N[t]) }; y += PITCH; }
    y += 12;
  }
  if (refs.length) {
    labels.push({ x: 12, y: y + 14, t: 'Snapshots of main', cls: 'colh' });
    y += 24;
    for (const r of refs) { pos[r.i] = { x: 28, y, w: TCW, t: [r.key] }; y += PITCH; }
  }
  const leftEnd = y;
  const syms = N.filter((n) => n.label === 'Symbol');
  const versions = new Map(syms.map((s) => [s.i, nbrs(s.i, 'HAS_VERSION').sort((a, b) => after(first(a), first(b)) || a - b)]));
  const vl = new Map();
  versions.forEach((vs) => vlabels(vs).forEach((l, k) => vl.set(vs[k], l)));
  const slots = Math.max(1, ...[...versions.values()].map((v) => v.length));
  const SW = [...Array(slots)].map((_, k) => Math.max(80, ...[...versions.values()].filter((v) => v[k] != null).map((v) => tw(vl.get(v[k])))));
  const VX = LW + 40, SX = SW.map((w, k) => VX + SW.slice(0, k).reduce((a, b) => a + b + 8, 0)), NX = SX[slots - 1] + SW[slots - 1] + 14;
  const slabel = (s) => clip(s.p.name === '<module>' ? 'top-level code' : s.p.name || s.key, 18);
  const NW = Math.max(60, ...syms.map((s) => tw(slabel(s))));
  const fileT = new Map();
  N.forEach((n) => { if (n.label === 'ToolCall' && n.p.path) fileT.set(n.p.path, after(fileT.get(n.p.path), n.p.ts) < 0 ? fileT.get(n.p.path) : n.p.ts); });
  const files = [...new Set(syms.map((s) => s.p.path))].sort((a, b) => after(fileT.get(a), fileT.get(b)) || cmp(a, b));
  const symT = (s) => versions.get(s.i).map(first).reduce((a, t) => (after(a, t) <= 0 ? a : t), null);
  y = TOP;
  for (const f of files) {
    labels.push({ x: VX, y: y + 12, t: f, cls: 'file' });
    y += 18;
    for (const s of syms.filter((n) => n.p.path === f).sort((a, b) => (a.p.name === '<module>') - (b.p.name === '<module>') || after(symT(a), symT(b)) || cmp(a.key, b.key))) {
      pos[s.i] = { x: NX, y, w: tw(slabel(s)), t: [slabel(s)] };
      versions.get(s.i).forEach((v, k) => { pos[v] = { x: SX[k], y, w: SW[k], t: [vl.get(v)] }; });
      y += PITCH;
    }
    y += 8;
  }
  const midEnd = y;
  let ox = 12; y = Math.max(leftEnd, midEnd) + 10;   // anything the schema above does not place, so nothing is dropped
  N.forEach((n) => { if (!pos[n.i] && shown(n.i)) { const t = clip(String(n.key), 24); pos[n.i] = { x: ox, y, w: tw(t), t: [t] }; ox += pos[n.i].w + 8; } });
  const W = Math.max(NX + NW + 12, ox);
  const H = (ox > 12 ? y + PITCH : Math.max(leftEnd, midEnd)) + 4;
  labels.push({ x: 12, y: 24, t: 'Agents, prompts and tool calls', cls: 'colh' }, { x: VX, y: 24, t: 'Versions of the code', cls: 'colh' },
    { x: NX, y: 24, t: 'Functions', cls: 'colh' });
  Object.assign(G, { pos, W, H, vl });
  return labels;
}

function edgePath(r, k, n) {
  const { pos, N } = G, a = pos[r.s], b = pos[r.e], off = (k - (n - 1) / 2) * 5, ay = a.y + NH / 2 + off, by = b.y + NH / 2 + off;
  if ((r.type === 'MADE' || r.type === 'ASKED') && N[r.s].label === 'Session') return `M${a.x + 11},${a.y + NH} V${by} H${b.x}`;
  if (r.type === 'ASKED' && Math.abs(a.y - b.y) < 2) return `M${a.x + a.w},${ay} H${b.x}`;
  const sameCol = N[r.s].label === 'SymbolVersion' && N[r.e].label === 'SymbolVersion' && Math.abs(a.x - b.x) < 2;
  if (!sameCol && b.x >= a.x + a.w) { const m = (a.x + a.w + b.x) / 2; return `M${a.x + a.w},${ay} C${m},${ay} ${m},${by} ${b.x},${by}`; }
  if (!sameCol && b.x + b.w <= a.x) { const m = (a.x + b.x + b.w) / 2; return `M${a.x},${ay} C${m},${ay} ${m},${by} ${b.x + b.w},${by}`; }
  const d = 22 + Math.abs(by - ay) * 0.1;
  return `M${a.x},${ay} C${a.x - d},${ay} ${b.x - d},${by} ${b.x},${by}`;
}

function draw() {
  const labels = layout(), svg = $('svg'), { N, R, pos } = G;
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${G.W} ${G.H}`);
  applyZoom();
  const defs = el('defs', {}, svg);
  for (const [t, [c]] of Object.entries(REL)) {
    const m = el('marker', { id: 'm-' + t, viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 6, markerHeight: 6, orient: 'auto' }, defs);
    el('path', { d: 'M0,0 L8,4 L0,8 z', fill: c }, m);
  }
  for (const l of labels) el('text', { x: l.x, y: l.y, class: l.cls }, svg).textContent = l.t;
  const eg = el('g', {}, svg), ng = el('g', {}, svg);
  const par = new Map();
  R.forEach((r) => {
    r.el = null;
    if (!pos[r.s] || !pos[r.e]) return;
    const k = Math.min(r.s, r.e) + ',' + Math.max(r.s, r.e); (par.get(k) || par.set(k, []).get(k)).push(r.j);
  });
  for (const group of par.values()) group.forEach((j, k) => {
    const r = R[j], c = (REL[r.type] || ['#9da0a8'])[0];
    r.el = el('path', { d: edgePath(r, k, group.length), class: 'e', stroke: c, 'marker-end': REL[r.type] ? `url(#m-${r.type})` : '' }, eg);
    if (TOLD.has(r.type)) r.el.setAttribute('stroke-dasharray', r.type === 'WARNED' ? '2 3' : '6 3');
    if (G.off.has(r.type)) r.el.classList.add('off');
  });
  // Nodes go into the DOM in reading order (column, row, slot), which is also the Tab order.
  const col = (n) => ({ Session: 0, Prompt: 0, ToolCall: 0, SymbolVersion: 1, Symbol: 1, Ref: 0 }[n.label] ?? 3);
  N.forEach((n) => { n.el = null; });
  N.filter((n) => pos[n.i]).sort((a, b) => col(a) - col(b) || pos[a.i].y - pos[b.i].y || pos[a.i].x - pos[b.i].x).forEach((n) => {
    const p = pos[n.i];
    const g = n.el = el('g', { class: `n k-${n.label}` + (isRead(n) ? ' read' : ''), transform: `translate(${p.x},${p.y})`, tabindex: 0, role: 'button',
      'aria-label': plain(n) }, ng);
    el('title', {}, g).textContent = plain(n);
    el('rect', { width: p.w, height: NH, rx: n.label === 'Session' ? 11 : 6 }, g);
    let tx = 9;
    if (n.label === 'ToolCall' || n.label === 'Session') {
      const b = n.label === 'Session' ? (G.agent[n.key] || {}).branch : n.p.branch;
      el('circle', { cx: 11, cy: NH / 2, r: n.label === 'Session' ? 5 : 3.5, fill: BRANCH[b] || '#9da0a8' }, g);
      tx = 22;
    }
    const t = el('text', { x: tx, y: 15 }, g);
    if (p.t.length > 1) { el('tspan', { class: 'tool' }, t).textContent = p.t[0] + ' '; el('tspan', {}, t).textContent = p.t[1]; } else t.textContent = p.t[0];
    g.addEventListener('click', () => select(n.i === state.sel ? -1 : n.i));
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(n.i === state.sel ? -1 : n.i); } });
  });
  paint(false);
}

// ---- words ------------------------------------------------------------------------------------------------------
function vname(i) { return G.vl.get(i) || G.N[i].key; }
function plain(n) {   // one line, for the node's accessible name and tooltip
  const a = agentOf(n);
  switch (n.label) {
    case 'Session': return `${a ? a.name : n.key}'s session (${n.key})`;
    case 'Prompt': return `What ${a ? a.name : 'the agent'} was asked: “${n.p.text}”`;
    case 'ToolCall': return `${n.p.tool} by ${a ? a.name : n.p.branch} on branch ${n.p.branch}: ${n.p.path} (${n.key})`;
    case 'SymbolVersion': return `${vname(n.i)}, a version of ${n.p.name === '<module>' ? 'the top-level code' : n.p.name} in ${n.p.path}`;
    case 'Symbol': return n.p.name === '<module>' ? `The top-level code of ${n.p.path}` : `${n.p.name}, in ${n.p.path}`;
    case 'Ref': return refWords(n);
    default: return `${n.label} ${n.key}`;
  }
}
function refWords(n) {
  const [kind, base, branch] = String(n.key).split(':');
  return kind === 'now' ? `Main as it is now, snapshotted by premise check for branch ${branch}` :
    kind === 'fork' ? `Main at the commit where branch ${branch} forked, snapshotted by premise check` : `Snapshot ${n.key} of ${base}`;
}
function sentence(n) {   // what the node is, in words, for the details panel
  const a = agentOf(n), who = a ? a.name : 'an agent';
  const verb = { Read: 'read', Edit: 'edited', Write: 'wrote', Bash: 'changed through a shell command', apply_patch: 'patched' };
  switch (n.label) {
    case 'Session': return [`${who}'s session. `, `It was asked one thing and made ${nbrs(n.i, 'MADE').length} tool calls on branch ${a ? a.branch : '?'}.`];
    case 'Prompt': return [`What ${who} was asked: `, `“${n.p.text}”`];
    case 'ToolCall': {
      const wrote = nbrs(n.i, 'WROTE').map(vname), rests = G.adj[n.i].filter((j) => G.R[j].type === 'RESTS_ON' && G.R[j].s === n.i).map((j) => vname(G.R[j].e));
      return [`${n.p.tool === 'Read' ? 'A Read' : 'An edit'} by ${who} on branch ${n.p.branch}: `, `${verb[n.p.tool] || n.p.tool} ${n.p.path}.` +
        (wrote.length ? ` It wrote ${wrote.join(', ')}.` : '') + (rests.length ? ` It rests on ${rests.join(', ')}.` : '')];
    }
    case 'SymbolVersion': {
      const by = G.adj[n.i].filter((j) => G.R[j].type === 'WROTE').map((j) => G.N[G.R[j].s].key);
      const what = n.p.name === '<module>' ? `the top-level code of ${n.p.path} (imports and statements outside any function)` : `${n.p.name}() in ${n.p.path}`;
      return [`${vname(n.i).split(' ')[0]}: `, `a version of ${what}, lines ${n.p.start} to ${n.p.end}. ` + (by.length ? `Written by ${by.join(', ')}.` : 'Recorded from a read or a snapshot, not written by a recorded edit.')];
    }
    case 'Symbol': return [n.p.name === '<module>' ? 'Top-level code ' : `Function ${n.p.name}() `, `in ${n.p.path}, with ${nbrs(n.i, 'HAS_VERSION').length} recorded versions.`];
    case 'Ref': return [refWords(n) + '. ', `It holds ${nbrs(n.i, 'HAS').length} versions of the code in the files the check looked at.`];
    default: return [n.label + ' ', String(n.key)];
  }
}

function inspect() {
  const box = $('insp'), i = state.sel;
  box.replaceChildren();
  $('insp-close').hidden = i < 0;
  $('insp-h').textContent = i < 0 ? 'Inspector: how to read the drawing' : `Inspector: ${G.N[i].label}`;
  if (i < 0) return box.append(key());
  const n = G.N[i];
  const [lead, rest] = sentence(n);
  box.append(h('p', { class: 'say' }, [h('b', { text: lead }), rest]));
  if (n.label === 'SymbolVersion' && n.p.text) box.append(h('pre', { tabindex: 0, 'aria-label': 'The code of this version', text: n.p.text }));
  const dl = h('dl', { class: 'props', 'aria-label': 'Properties' });
  for (const k of Object.keys(n.p).sort()) if (!(k === 'text' && n.label === 'SymbolVersion')) dl.append(h('dt', { text: k }), h('dd', { text: fmt(n.p[k]) }));
  box.append(h('h3', { class: 'sub', text: 'Properties' }), dl, h('h3', { class: 'sub', text: 'Relationships' }));
  const ul = h('ul', { class: 'links', 'aria-label': 'Relationships' });
  for (const j of G.adj[i].slice().sort((a, b) => ORDER.indexOf(G.R[a].type) - ORDER.indexOf(G.R[b].type) || a - b)) {
    const r = G.R[j], m = G.N[other(j, i)], li = h('li');
    li.style.setProperty('--c', (REL[r.type] || [''])[0]);
    const props = Object.entries(r.p).filter(([k]) => k !== 'ts' && k !== 'told').map(([k, v]) => `${k}: ${fmt(v, false)}`);
    li.append(r.s === i ? '→ ' : '← ', h('b', { text: r.type }), ` ${G.pos[m.i] ? plain(m) : m.label + ' ' + m.key}` + (props.length ? `  {${props.join(', ')}}` : '') + (r.p.told ? '  (told)' : ''));
    ul.append(li);
  }
  box.append(ul);
  const q = h('button', { class: 'btn quiet', type: 'button', text: 'Query its relationships', title: 'Run a query for this node and its relationships in the Console' });
  q.addEventListener('click', () => {
    bottom('console', true);
    fill(`MATCH (n:${ident(n.label)} {${ident(G.KEY[n.label])}: $key})-[r]-(m)\nRETURN type(r) AS type, r, m\nORDER BY type, id(m)`, stringify({ key: n.key }), '');
    run();
  });
  box.append(q);
}
function closeNode() { const was = state.sel; select(-1); const e = G.N[was] && G.N[was].el; if (e) e.focus(); }

// The key: the node kinds and relationship types this example holds, each in a few words. A type is a button that
// shows or hides those relationships.
function key() {
  const frag = h('div', { class: 'key' });
  frag.append(h('p', { class: 'hint', text: 'Press a node, or Tab to it and press Enter, to see it here. Press a relationship type to show or hide it.' }),
    h('h3', { class: 'sub', text: 'Nodes' }));
  const labels = new Set(G.N.map((n) => n.label));
  frag.append(h('ul', { class: 'kinds', 'aria-label': 'Node kinds' }, Object.entries(KIND).filter(([l]) => labels.has(l)).map(([l, [cls, words]]) =>
    h('li', {}, [h('i', { class: cls }), h('span', {}, [h('b', { text: l }), ' ' + words])]))));
  const counts = {};
  G.R.forEach((r) => { counts[r.type] = (counts[r.type] || 0) + 1; });
  frag.append(h('h3', { class: 'sub', text: 'Relationships' }));
  frag.append(h('ul', { class: 'rels', 'aria-label': 'Relationship types' }, ORDER.filter((t) => counts[t]).map((t) => {
    const on = !G.off.has(t);
    const b = h('button', { type: 'button', 'aria-pressed': String(on), title: on ? 'Hide these' : 'Show these' },
      [h('i', { class: TOLD.has(t) ? 'dash' : '' }), h('span', {}, [h('b', { text: t }), ` ${REL[t][1]} `, h('small', { text: `(${counts[t]})` })])]);
    b.style.setProperty('--c', REL[t][0]);
    b.addEventListener('click', () => {
      G.off.has(t) ? G.off.delete(t) : G.off.add(t);
      b.setAttribute('aria-pressed', String(!G.off.has(t))); b.title = G.off.has(t) ? 'Show these' : 'Hide these';
      G.R.forEach((r) => { if (r.type === t && r.el) r.el.classList.toggle('off', G.off.has(t)); });
    });
    return h('li', {}, b);
  })));
  return frag;
}

// ---- lighting ---------------------------------------------------------------------------------------------------
// A tour step lights exactly the nodes whose key (or a prompt's text) a row returns, and the relationships of the types
// its query names that join two lit nodes.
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

function paint(scroll = true) {
  let lit = new Set(), litR = new Set();
  if (state.sel >= 0) {
    lit.add(state.sel);
    for (const j of G.adj[state.sel]) { litR.add(j); lit.add(other(j, state.sel)); }
  } else if (state.mode === 'tour') ({ lit, litR } = lightStep(G.data.steps[state.step]));
  else if (state.mode === 'result') {
    const rows = state.row >= 0 ? [state.rows[state.row]] : state.rows;
    for (const row of rows) { const o = lightRow(row, state.ctx, state.allowed); o.lit.forEach((i) => lit.add(i)); o.litR.forEach((j) => litR.add(j)); }
  }
  if (!G.reads && [...lit].some((i) => !shown(i))) {   // a lit Read call is drawn, not left out
    G.reads = true; $('reads').setAttribute('aria-pressed', 'true'); return draw();
  }
  $('svg').classList.toggle('lit', lit.size > 0);
  G.N.forEach((n) => { if (n.el) { n.el.classList.toggle('on', lit.has(n.i)); n.el.classList.toggle('sel', n.i === state.sel); } });
  G.R.forEach((r) => { if (r.el) r.el.classList.toggle('on', litR.has(r.j)); });
  if (state.mode === 'result') resultNote(lit, litR);
  if (scroll && lit.size && state.sel < 0) reveal(lit);
}
function reveal(lit) {   // scroll the drawing so the lit nodes are in view
  const box = $('canvas'), ps = [...lit].map((i) => G.pos[i]).filter(Boolean), s = G.s || 1;
  if (!ps.length) return;
  const x0 = s * Math.min(...ps.map((p) => p.x)), x1 = s * Math.max(...ps.map((p) => p.x + p.w)), y0 = s * Math.min(...ps.map((p) => p.y)), y1 = s * Math.max(...ps.map((p) => p.y + NH));
  const br = box.getBoundingClientRect(), sr = $('svg').getBoundingClientRect();
  const ox = sr.left - br.left + box.scrollLeft, oy = sr.top - br.top + box.scrollTop;   // where the drawing sits in the scroll area
  const inX = x0 + ox >= box.scrollLeft && x1 + ox <= box.scrollLeft + box.clientWidth, inY = y0 + oy >= box.scrollTop && y1 + oy <= box.scrollTop + box.clientHeight;
  if (inX && inY) return;
  // Centre what is lit; when it does not fit, start from its top left corner.
  const at = (a, b, size, o) => Math.max(0, b - a + 40 > size ? a + o - 24 : (a + b) / 2 + o - size / 2);
  box.scrollTo({ left: inX ? box.scrollLeft : at(x0, x1, box.clientWidth, ox), top: inY ? box.scrollTop : at(y0, y1, box.clientHeight, oy), behavior: REDUCED.matches ? 'auto' : 'smooth' });
}

// ---- zoom: fit the editor by default, text between 11 and 15px; buttons, Ctrl or pinch with the wheel, drag to pan --
const FONT = 12, FIT_MIN = 11 / FONT, FIT_MAX = 15 / FONT;
function fitScale() {
  const c = $('canvas'), w = c.clientWidth - 16, h = c.clientHeight - 8;
  if (w <= 0) return 1;
  // Fit the width; fit the height too, but never below 100% for the height's sake: a tall graph scrolls down instead.
  const s = innerWidth < 900 ? w / G.W : Math.min(w / G.W, Math.max(h / G.H, 1));
  return Math.max(FIT_MIN, Math.min(FIT_MAX, s));
}
function applyZoom() {
  if (!G || !G.W) return;
  const s = G.s = G.zoom === 'fit' ? fitScale() : G.zoom, svg = $('svg');
  svg.setAttribute('width', Math.round(G.W * s)); svg.setAttribute('height', Math.round(G.H * s));
  $('zoom-l').textContent = Math.round(s * 100) + '%';
  $('zoom-fit').setAttribute('aria-pressed', String(G.zoom === 'fit'));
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
  $('zoom-100').addEventListener('click', () => zoomTo(1));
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
  if (window.ResizeObserver) new ResizeObserver(() => { if (G && G.zoom === 'fit') applyZoom(); }).observe(c);
  else window.addEventListener('resize', () => { if (G && G.zoom === 'fit') applyZoom(); });
}
function select(i) { state.sel = i; paint(false); inspect(); }   // paint first: it may draw the Read calls the panel names

// ---- the tour ---------------------------------------------------------------------------------------------------
function tint(q) {   // a little colour for a Cypher statement: keywords, labels, relationship types, strings
  const out = h('pre', { class: 'q', tabindex: 0 });
  const re = /('(?:[^'\\]|\\.)*')|(\[[a-z]*:[A-Z_|]+)|(\(\s*\w*:\w+)|\b(MATCH|OPTIONAL|WHERE|RETURN|ORDER BY|WITH|AS|IN|IS NOT NULL|IS NULL|NOT|AND|OR|DISTINCT|EXISTS|count|collect|type)\b/g;
  let at = 0;
  for (const m of q.matchAll(re)) {
    out.append(q.slice(at, m.index));
    const [cls, txt] = m[1] ? ['str', m[1]] : m[2] ? ['rel', m[2]] : m[3] ? ['lab', m[3]] : ['kw', m[4]];
    out.append(h('span', { class: cls, text: txt }));
    at = m.index + m[0].length;
  }
  out.append(q.slice(at));
  return out;
}
function table(cols, rows, label) {
  const box = h('div', { class: 'grid', tabindex: 0, role: 'region', 'aria-label': label });
  const t = h('table'), hr = t.createTHead().insertRow(), tb = t.createTBody();
  for (const c of cols) hr.append(h('th', { scope: 'col', text: c }));
  for (const row of rows) { const tr = tb.insertRow(); row.forEach((v) => { const d = h('div', { class: 'v' + (v == null ? ' null' : ''), text: fmt(v) }); tr.insertCell().append(d); }); }
  t.append(tb); box.append(t);
  return box;
}
// The walkthrough list, and the current step's query and rows in the bottom panel.
function tour(focus) {
  const steps = G.data.steps, ol = $('steps'), on = state.mode === 'tour';
  ol.replaceChildren();
  steps.forEach((s, k) => {
    const cur = on && k === state.step;
    const li = h('li', cur ? { 'aria-current': 'step' } : {});
    const b = h('button', { type: 'button', tabindex: cur || (!on && k === 0) ? 0 : -1 }, [h('span', { class: 'n', text: String(k + 1), 'aria-hidden': 'true' }), h('span', { text: s.say })]);
    b.setAttribute('aria-label', `Step ${k + 1} of ${steps.length}${cur ? ', current' : ''}: ${s.say}`);
    b.addEventListener('click', () => go(k, true));
    b.addEventListener('keydown', (e) => {   // up and down move between steps, as in a list
      const to = { ArrowDown: k + 1, ArrowUp: k - 1, Home: 0, End: steps.length - 1 }[e.key];
      if (to == null || to < 0 || to >= steps.length) return;
      e.preventDefault(); go(to, true);
    });
    li.append(b);
    ol.append(li);
  });
  $('walk-pos').textContent = on ? `${state.step + 1} / ${steps.length}` : `${steps.length} steps`;
  $('back').disabled = on && state.step === 0;
  $('next').disabled = on && state.step === steps.length - 1;
  $('leave').setAttribute('aria-pressed', String(!on));
  stepPanel(on ? state.step : 0, on);
  if (focus) { const c = ol.querySelector('[aria-current] button'); if (c) c.focus(); }
}
function stepPanel(k, on) {   // step k's query, rows and check in the bottom panel
  const steps = G.data.steps, s = steps[k], v = on && G.verified ? G.verified[k] : null;
  $('step-q').replaceChildren(tint(s.cypher));
  $('step-rows').replaceChildren(table(s.columns, s.rows, `Rows of step ${k + 1}`));
  const note = $('verified');
  note.className = 'note' + (v ? (v.same ? ' ok' : ' bad') : '');
  note.textContent = !on ? `Step 1 of ${steps.length}. The tour is off: the drawing shows the whole graph.` :
    `${s.rows.length} ${s.rows.length === 1 ? 'row' : 'rows'}. ` + (v ? v.text : 'These rows came from the store when this page was built; Relate in this tab runs the query again once it has started.');
  $('cmd-step').textContent = `relate --read-only -d ${G.story.source} "${s.cypher.replace(/\n/g, ' ').replace(/"/g, '\\"')}"`;
}
// The bottom panel is as tall as what it shows, within limits, and the drawing gets the rest. For the steps it is as
// tall as this example's tallest step, so the drawing does not change size from step to step. The Console gets more.
function fitBottom() {
  const b = $('bottom');
  if (!G || innerWidth < 900 || b.hidden) { b.style.flexBasis = ''; return; }
  const col = b.parentElement.clientHeight, tab = b.dataset.tab || 'step', panel = $('bp-' + tab);
  const content = () => { const last = panel.lastElementChild; return last.offsetTop + last.offsetHeight - panel.offsetTop + 10; };
  let want;
  if (tab === 'console') want = col * 0.55;
  else if (tab === 'step') {
    const on = state.mode === 'tour', cur = on ? state.step : 0;
    want = 0;
    G.data.steps.forEach((_, k) => { stepPanel(k, on); want = Math.max(want, content()); });
    stepPanel(cur, on);
  } else want = content();
  want += $('bottom').querySelector('.btabs').offsetHeight;
  b.style.flexBasis = Math.round(Math.max(120, Math.min(col * (tab === 'console' ? 0.6 : 0.45), want))) + 'px';
}
function go(k, focus) {   // focus: move focus to the step's own button (when it was pressed, and has been redrawn)
  const from = document.activeElement;
  state.mode = 'tour'; state.step = Math.max(0, Math.min(G.data.steps.length - 1, k)); state.sel = -1; state.row = -1;
  inspect(); tour(focus); paint(); bottom('step', false);
  $('tour-live').textContent = `Step ${state.step + 1} of ${G.data.steps.length}: ${G.data.steps[state.step].say}`;
  if (from && from.disabled) (from === $('next') ? $('back') : $('next')).focus();   // Next or Back just became disabled
}

// ---- the story --------------------------------------------------------------------------------------------------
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
function story() {
  const s = G.story, k = order.findIndex((e) => e.name === s.name);
  $('crumb-src').textContent = s.source;
  $('crumb-title').textContent = s.title;
  $('crumb-src').title = `Example ${k + 1} of ${order.length}, stored in ${s.source}`;
  $('adds').replaceChildren(h('strong', { text: k ? 'What this one adds: ' : 'Start here: ' }), s.adds);
  // Agents in the order they first edited, read from the recorded tool calls. Each row opens to its change.
  const firstEdit = (a) => G.N.filter((n) => n.label === 'ToolCall' && n.p.tool !== 'Read' && n.key.startsWith(a.session + '_')).reduce((m, n) => (m == null || n.p.ts < m ? n.p.ts : m), null);
  $('agents').replaceChildren(...s.agents.slice().sort((x, y) => cmp(firstEdit(x), firstEdit(y))).map((a, k) => {
    const d = h('div', { class: 'diff', role: 'group', tabindex: 0, 'aria-label': `${a.name}'s change to ${a.path}` }, [h('div', { class: 'f', text: `${a.path}${a.before ? '' : ', new code'}` })]);
    for (const [sg, t] of diff(a.before, a.after)) d.append(h('code', { class: 'r' + (sg === '+' ? ' add' : sg === '-' ? ' del' : ''), 'data-s': sg === ' ' ? '' : sg === '-' ? '−' : '+', text: t || ' ' }));
    const more = h('div', { class: 'more', id: `more-${a.session}`, hidden: '' }, [h('p', { text: a.did }), d]);
    const landed = a.branch === s.landed;
    const b = h('button', { type: 'button', 'aria-expanded': 'false', 'aria-controls': more.id }, [
      h('i', { class: 'c' }),
      h('span', { class: 'who' }, [h('b', { text: a.name }), branchTag(a.branch),
        h('span', { class: 'chip' + (landed ? ' landed' : ''), title: `${a.name} edits ${nth[k]}; ${landed ? 'its branch lands on main first' : 'its branch is not merged into main'}`,
          text: `${['1st', '2nd', '3rd'][k] || k + 1 + 'th'} · ${landed ? 'lands first' : 'not merged'}` })]),
      chev(),
      h('span', { class: 'asked' }, ['Asked: ', h('q', { text: a.asked })])]);
    b.addEventListener('click', () => { const open = b.getAttribute('aria-expanded') !== 'true'; b.setAttribute('aria-expanded', String(open)); more.hidden = !open; });
    const li = h('li', { class: 'agent' }, [b, more]);
    li.style.setProperty('--c', BRANCH[a.branch] || '#9da0a8');
    return li;
  }));
  $('happened').replaceChildren(...s.happened.map((t) => h('li', { text: t })));
  $('told-h').textContent = `The exact text Premise handed ${s.told.to}, ${s.told.when}:`;
  $('told').textContent = s.told.text;
  $('where').replaceChildren('a JSON copy of ', h('a', { href: `https://github.com/unshDee/premise/blob/main/${s.source}` }, h('code', { text: s.source })));
  $('cmd-serve').textContent = `relate serve -d ${s.source} --read-only --http 7474 --bolt 7687 --mcp 7688 --auth none`;
  $('counts').textContent = `${G.N.length} nodes · ${G.R.length} relationships`;
  const reads = G.N.filter(isRead).length;
  $('reads-l').textContent = `${reads} Read calls`; $('reads').setAttribute('aria-label', `Show the ${reads} Read calls`);
  $('reads').hidden = !reads;
}
const nth = ['first', 'second', 'third', 'fourth'];
function branchTag(b) {   // a small branch icon and the branch name, read as "branch b"
  const s = document.createElementNS(SVGNS, 'svg');
  s.setAttribute('class', 'i'); s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true');
  el('path', { d: 'M5 3v10 M5 9c0-3 6-2 6-5 M5 3.2a1.4 1.4 0 110 .1 M11 3.2a1.4 1.4 0 110 .1 M5 12.6a1.4 1.4 0 110 .1' }, s);
  return h('span', { class: 'br', title: 'branch ' + b }, [s, h('span', { class: 'sr', text: 'branch ' }), b]);
}
function chev() {
  const s = document.createElementNS(SVGNS, 'svg');
  s.setAttribute('class', 'i chev'); s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true');
  el('path', { d: 'M6 4l4 4-4 4' }, s);
  return s;
}

// ---- free questions ---------------------------------------------------------------------------------------------
function ent(v) {
  if (v.kind === 'node') { const l = (v.labels || [])[0]; return `(:${(v.labels || []).join(':')} ${fmt(v.properties?.[G.KEY[l]] ?? v.id, false)})`; }
  return `[:${v.type}]`;
}
function fmt(v, top = true) {
  if (v === null || v === undefined) return 'null';
  if (typeof v === 'string') return top ? v : JSON.stringify(v);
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
function pickRow(k) {
  state.mode = 'result'; state.row = k; state.sel = -1; inspect(); tour();
  document.querySelectorAll('#result tbody tr').forEach((tr, i) => tr.setAttribute('aria-selected', String(i === k)));
  paint();
}
function showError(text, where = 'The engine returned an error.') {
  $('meta').hidden = false; $('meta').textContent = where;
  $('result').replaceChildren(h('pre', { class: 'err', role: 'alert', text }));
  state.mode = 'result'; state.rows = []; state.row = -1; tour(); paint(); $('lit').hidden = true;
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
  const body = stripComments(stmt), types = typesIn(stmt);
  const lits = [...body.matchAll(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1] ?? m[2]);
  const pvals = [];
  (function walk(v) { if (typeof v === 'string') pvals.push(v); else if (v && typeof v === 'object') Object.values(v).forEach(walk); })(params);
  Object.assign(state, { mode: 'result', rows, ctx: [...lits, ...pvals], allowed: types.size ? types : null, row: -1, sel: -1 });
  inspect(); tour(); paint();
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
  for (const q of G.data.questions) mk('saved', q.name, 'When ' + q.ask, () => fill(body(q.statement), stringify(q.parameters), 'Ask this when ' + q.ask));
  if (G.data.start.length) $('start').append(h('h3', { text: 'Queries from the docs, for this store' }));
  for (const s of G.data.start) mk('start', s.title, '', () => fill(s.statement, '', ''));
  const q = G.data.questions.find((x) => x.name === 'rests_on') || G.data.questions[0];
  fill(body(q.statement), stringify(q.parameters), 'Ask this when ' + q.ask);
  $('saved').querySelector('button').setAttribute('aria-pressed', 'true');
  $('meta').hidden = true; $('lit').hidden = true; $('result').replaceChildren();
}

// ---- engine -----------------------------------------------------------------------------------------------------
const mb = (n) => (n / 1e6).toFixed(1);
function status(text, cls) {
  $('engine-text').textContent = text; $('engine').title = text;
  $('engine-dot').className = 'dot ' + (cls || 'busy'); $('engine-dot').title = text;
}
async function engine() {
  if (typeof WebAssembly !== 'object' || typeof WebAssembly.instantiate !== 'function') {
    status('This browser does not run WebAssembly, so the queries cannot run here. The story, the drawing and the tour work without it.', 'bad');
    return;
  }
  const t0 = performance.now(), bar = $('engine-bar');
  const res = await fetch('relate/relate_bg.wasm');
  if (!res.ok) throw new Error(`relate/relate_bg.wasm: HTTP ${res.status}`);
  const total = (!res.headers.get('content-encoding') && Number(res.headers.get('content-length'))) || WASM_BYTES;
  bar.hidden = false; bar.max = total;
  const say = (got) => status(`Loading Relate 1.0.1 in WebAssembly: ${mb(got)} of ${mb(total)} MB`);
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
  mod = await import('./relate/relate.js');
  ({ isWasmTrap: isTrap } = await import('./relate/trap.js'));
  await mod.default({ module_or_path: bytes });
  bar.hidden = true;
  window.premiseTiming = { engineMs: performance.now() - t0, wasmBytes: bytes.length };
  attach();
}
// A fresh in-memory database for the current example: the store's constraints, then nodes and relationships in store
// order, one UNWIND ... CREATE per run of the same label or the same type and end labels. Then every tour step runs again.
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
  status(`Relate 1.0.1 in WebAssembly: started in ${tStart < 1000 ? Math.round(tStart) + " ms" : (tStart / 1000).toFixed(1) + " s"}, loaded this graph in ${Math.round(tLoad)} ms` + (ok ? ', every step checked' : ', some steps differ'), ok ? 'ok' : 'bad');
  if (state.mode === 'tour') tour(!!(document.activeElement && document.activeElement.closest('#steps')));
  fitBottom();
}

// ---- the frame: tool windows shown and hidden from the stripes, the bottom panel's tabs, the status bar's popover -
const BT = ['step', 'console', 'told'];
function bottom(name, open) {   // select a bottom tab; open: also show the bottom panel if it is hidden
  if (open) $('bottom').hidden = false;
  $('bottom').dataset.tab = name;
  BT.forEach((b) => { const on = b === name; $('bt-' + b).setAttribute('aria-selected', String(on)); $('bt-' + b).tabIndex = on ? 0 : -1; $('bp-' + b).hidden = !on; });
  stripes();
}
function stripes() {
  $('left').hidden = $('story').hidden && $('walk').hidden;
  document.querySelectorAll('.stripe [data-tw]').forEach((b) => b.setAttribute('aria-pressed', String(!$(b.dataset.tw).hidden)));
  const cur = BT.find((b) => $('bt-' + b).getAttribute('aria-selected') === 'true');
  document.querySelectorAll('.stripe [data-bt]').forEach((b) => b.setAttribute('aria-pressed', String(!$('bottom').hidden && b.dataset.bt === cur)));
  fitBottom();
}
function frame() {
  document.querySelectorAll('.stripe [data-tw]').forEach((b) => b.addEventListener('click', () => { const e = $(b.dataset.tw); e.hidden = !e.hidden; stripes(); }));
  document.querySelectorAll('.stripe [data-bt]').forEach((b) => b.addEventListener('click', () => {
    if (b.getAttribute('aria-pressed') === 'true') { $('bottom').hidden = true; stripes(); } else bottom(b.dataset.bt, true);
  }));
  $('bottom-hide').addEventListener('click', () => { $('bottom').hidden = true; stripes(); });
  BT.forEach((b, k) => {
    $('bt-' + b).addEventListener('click', () => bottom(b, true));
    $('bt-' + b).addEventListener('keydown', (e) => {
      const to = { ArrowRight: k + 1, ArrowLeft: k - 1 }[e.key];
      if (to == null) return;
      e.preventDefault();
      const n = BT[(to + BT.length) % BT.length]; bottom(n, true); $('bt-' + n).focus();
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
    $('canvas').setAttribute('aria-labelledby', t.id);
  });
  const data = await load(name);
  G = index(data);
  G.off = new Set(HIDDEN);
  $('reads').setAttribute('aria-pressed', 'false');
  Object.assign(state, { step: 0, mode: 'tour', rows: [], row: -1, sel: -1 });
  G.zoom = 'fit';
  story(); tour(); questions(); fitBottom(); draw(); inspect(); paint(false);
  $('canvas').scrollTo(0, 0);
  if (location.hash.slice(1) !== name) history.replaceState(null, '', '#' + name);
  if (mod) { $('run').disabled = true; try { attach(); } catch (e) { status('Relate did not load this example: ' + (e && e.message || e), 'bad'); } }
}

// ---- start ------------------------------------------------------------------------------------------------------
(async () => {
  if (MISMATCH) {   // reload once, from the server; if that does not help, say what to do
    let tried = false;
    try { tried = sessionStorage.getItem('premise-reload') === BUILD; sessionStorage.setItem('premise-reload', BUILD); } catch (e) { tried = true; }
    if (!tried) { location.reload(); return; }
    $('crumb-title').textContent = 'This page and its script come from different versions of the site. Reload the page to get both from the same one.';
    return;
  }
  try {
    const r = await fetch(versioned('graph-data/index.json'));
    if (!r.ok) throw new Error(`graph-data/index.json: HTTP ${r.status}`);
    order = await r.json();
  } catch (e) { $('crumb-title').textContent = 'The examples did not load: ' + e.message; return; }
  const tabs = $('tabs');
  order.forEach((e, k) => {   // named like files: "1 · change lands first"
    const icon = document.createElementNS(SVGNS, 'svg');
    icon.setAttribute('class', 'i'); icon.setAttribute('viewBox', '0 0 16 16'); icon.setAttribute('aria-hidden', 'true');
    el('path', { d: 'M4.5 4.5L11.5 8 4.5 11.5 M4.5 4.5v7' }, icon);
    for (const [cx, cy] of [[4.5, 4.5], [11.5, 8], [4.5, 11.5]]) el('circle', { cx, cy, r: 1.8, fill: 'var(--island)' }, icon);
    const t = h('button', { class: 'tab', type: 'button', role: 'tab', id: 'tab-' + e.name, 'aria-controls': 'canvas', 'aria-selected': 'false', tabindex: -1, title: e.title },
      [icon, `${k + 1} · ${e.tab.toLowerCase()}`]);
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
  $('back').addEventListener('click', () => go(state.mode === 'tour' ? state.step - 1 : 0));
  $('next').addEventListener('click', () => go(state.mode === 'tour' ? state.step + 1 : 0));
  $('leave').addEventListener('click', () => {   // pressed: the whole graph; pressed again: back to the current step
    if (state.mode === 'tour') { state.mode = 'none'; state.sel = -1; inspect(); tour(); paint(); } else go(state.step);
  });
  $('reads').addEventListener('click', () => {
    G.reads = !G.reads; $('reads').setAttribute('aria-pressed', String(G.reads));
    if (state.sel >= 0 && !shown(state.sel)) state.sel = -1;
    draw(); inspect();
  });
  $('run').addEventListener('click', run);
  for (const id of ['q', 'p']) $(id).addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey || id === 'p')) { e.preventDefault(); run(); } });
  $('insp-close').addEventListener('click', closeNode);
  frame(); zoomable();
  let pending = 0;
  window.addEventListener('resize', () => { cancelAnimationFrame(pending); pending = requestAnimationFrame(fitBottom); });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (!$('how-pop').hidden) { $('how-pop').hidden = true; $('how').setAttribute('aria-expanded', 'false'); $('how').focus(); }
    else if (state.sel >= 0) closeNode();
  });
  const want = location.hash.slice(1);
  try { await show(order.some((e) => e.name === want) ? want : order[0].name); } catch (e) { $('crumb-title').textContent = 'The example did not load: ' + e.message; return; }
  window.addEventListener('hashchange', () => { const n = location.hash.slice(1); if (order.some((e) => e.name === n) && n !== G.story.name) show(n); });
  try { await engine(); } catch (e) { status('Relate did not start: ' + (e && e.message || e), 'bad'); }
})();
