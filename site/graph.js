// The graph page. Each example (graph-data/<name>.json, written by examples/build.py from examples/<name>.rl) is told as a
// story, drawn as an SVG, walked through with real queries whose rows came from the store, and loaded into Relate
// compiled to WebAssembly (relate/, @relate/relate-wasm 1.0.1), which runs each step's query again and any Cypher typed here.
const $ = (id) => document.getElementById(id);
const SVGNS = 'http://www.w3.org/2000/svg';
const WASM_BYTES = 6932319;   // relate/relate_bg.wasm, unpacked; the progress total when the response is compressed
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)');

// Timestamps are nanoseconds, past 2^53. Parse integers of 16+ digits as BigInt, and write them back as plain digits.
const BIG = '__premise_big__';
const parse = (text) => JSON.parse(
  text.replace(/("(?:[^"\\]|\\.)*")|(?<![\w.])(-?\d{16,})(?![\d.eE])/g, (m, s, n) => s || `{"${BIG}":"${n}"}`),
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
// Fixed and deterministic. Left: each agent's session, its prompt, and its tool calls in time order. Middle: one row per
// function, grouped by file, its versions left to right in the order they were first recorded, then its name. Right: the
// snapshots of main. Monospace text is measured as 7.25px a character, so the layout does not wait for fonts.
const CH = 7.25, NH = 22, PITCH = 30, TOP = 46;
const tw = (s) => Math.ceil(s.length * CH) + 18;
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
function vlabel(n, k) {
  const p = n.p, v = 'v' + (k + 1) + ' ';
  if (p.kind === 'file') return v + 'whole file';
  if (p.name === '<module>') return v + 'top-level code';
  const m = (p.text || '').split('\n')[0].match(/^\s*(?:async\s+)?(def|class)\s+\w+\s*(\([^)]*\))?/);
  const short = (p.name || '').split('.').pop();
  const sig = m && m[1] === 'def' ? m[2] || '()' : m ? '' : '()';
  const s = short + sig;
  return v + (s.length <= 22 ? s : short.length <= 17 ? short + '(…)' : clip(short, 21));
}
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
  const tlabel = (n) => [n.key.replace(/^sess-/, ''), `${n.p.tool} ${clip(n.p.path || '', 18)}`];
  const TCW = Math.max(150, ...[...calls.values()].flat().map((i) => tw(tlabel(N[i]).join(' ')) + 14));
  const LW = 28 + TCW;
  let y = TOP;
  for (const s of sessions) {
    const name = (G.agent[s.key] || {}).name || s.key;
    pos[s.i] = { x: 12, y, w: tw(name) + 16, t: [name] };
    const px = 12 + pos[s.i].w + 6;
    nbrs(s.i, 'ASKED').forEach((p, k) => { pos[p] = { x: px, y: y + k * PITCH, w: LW - px, t: ['“' + clip(N[p].p.text || '', Math.floor((LW - px - 22) / 7.0)) + '”'] }; });
    y += PITCH * Math.max(1, nbrs(s.i, 'ASKED').length);
    for (const t of calls.get(s.i)) { pos[t] = { x: 28, y, w: TCW, t: tlabel(N[t]) }; y += PITCH; }
    y += 14;
  }
  const leftEnd = y;
  const syms = N.filter((n) => n.label === 'Symbol');
  const versions = new Map(syms.map((s) => [s.i, nbrs(s.i, 'HAS_VERSION').sort((a, b) => after(first(a), first(b)) || a - b)]));
  const vl = new Map();
  versions.forEach((vs) => vs.forEach((v, k) => vl.set(v, vlabel(N[v], k))));
  const slots = Math.max(1, ...[...versions.values()].map((v) => v.length));
  const VW = Math.max(90, ...[...vl.values()].map(tw)), VX = LW + 60, NX = VX + slots * (VW + 10) + 16;
  const slabel = (s) => clip(s.p.name === '<module>' ? 'top-level code' : s.p.name || s.key, 22);
  const NW = Math.max(60, ...syms.map((s) => tw(slabel(s))));
  const RX = NX + NW + 40;
  const fileT = new Map();
  N.forEach((n) => { if (n.label === 'ToolCall' && n.p.path) fileT.set(n.p.path, after(fileT.get(n.p.path), n.p.ts) < 0 ? fileT.get(n.p.path) : n.p.ts); });
  const files = [...new Set(syms.map((s) => s.p.path))].sort((a, b) => after(fileT.get(a), fileT.get(b)) || cmp(a, b));
  const symT = (s) => versions.get(s.i).map(first).reduce((a, t) => (after(a, t) <= 0 ? a : t), null);
  y = TOP;
  for (const f of files) {
    labels.push({ x: VX, y: y + 13, t: f, cls: 'file' });
    y += 20;
    for (const s of syms.filter((n) => n.p.path === f).sort((a, b) => (a.p.name === '<module>') - (b.p.name === '<module>') || after(symT(a), symT(b)) || cmp(a.key, b.key))) {
      pos[s.i] = { x: NX, y, w: tw(slabel(s)), t: [slabel(s)] };
      versions.get(s.i).forEach((v, k) => { pos[v] = { x: VX + k * (VW + 10), y, w: VW, t: [vl.get(v)] }; });
      y += PITCH;
    }
    y += 10;
  }
  const midEnd = y;
  const refs = N.filter((n) => n.label === 'Ref').sort((a, b) => cmp(a.key.split(':').pop(), b.key.split(':').pop()) || cmp(b.key, a.key));
  let ry = Math.max(TOP, TOP + (midEnd - TOP - refs.length * 36) / 2);
  for (const r of refs) { pos[r.i] = { x: RX, y: ry, w: tw(r.key), t: [r.key] }; ry += 36; }
  let ox = 12; y = Math.max(leftEnd, midEnd, ry) + 10;   // anything the schema above does not place, so nothing is dropped
  N.forEach((n) => { if (!pos[n.i] && shown(n.i)) { const t = clip(String(n.key), 24); pos[n.i] = { x: ox, y, w: tw(t), t: [t] }; ox += pos[n.i].w + 8; } });
  const W = Math.max(RX + Math.max(0, ...refs.map((r) => pos[r.i].w)) + 14, ox, refs.length ? 0 : NX + NW + 14);
  const H = (ox > 12 ? y + PITCH : Math.max(leftEnd, midEnd, ry)) + 6;
  labels.push({ x: 12, y: 24, t: 'Agents, prompts and tool calls', cls: 'colh' }, { x: VX, y: 24, t: 'Versions of the code', cls: 'colh' },
    { x: NX, y: 24, t: 'Functions', cls: 'colh' });
  if (refs.length) labels.push({ x: RX, y: 24, t: 'Snapshots of main', cls: 'colh' });
  Object.assign(G, { pos, W, H, vl });
  return labels;
}

function edgePath(r, k, n) {
  const { pos, N } = G, a = pos[r.s], b = pos[r.e], off = (k - (n - 1) / 2) * 5, ay = a.y + NH / 2 + off, by = b.y + NH / 2 + off;
  if (r.type === 'MADE' && N[r.s].label === 'Session') return `M${a.x + 11},${a.y + NH} V${by} H${b.x}`;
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
  svg.setAttribute('width', G.W); svg.setAttribute('height', G.H);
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
  const col = (n) => ({ Session: 0, Prompt: 0, ToolCall: 0, SymbolVersion: 1, Symbol: 1, Ref: 2 }[n.label] ?? 3);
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
  if (i < 0) return box.append(key());
  const n = G.N[i];
  const [lead, rest] = sentence(n);
  box.append(h('p', { class: 'say' }, [h('b', { text: lead }), rest]));
  if (n.label === 'SymbolVersion' && n.p.text) box.append(h('pre', { tabindex: 0, 'aria-label': 'The code of this version', text: n.p.text }));
  const ul = h('ul', { class: 'links', 'aria-label': 'Relationships' });
  for (const j of G.adj[i].slice().sort((a, b) => ORDER.indexOf(G.R[a].type) - ORDER.indexOf(G.R[b].type) || a - b)) {
    const r = G.R[j], m = G.N[other(j, i)], li = h('li');
    li.style.setProperty('--c', (REL[r.type] || [''])[0]);
    const props = Object.entries(r.p).filter(([k]) => k !== 'ts' && k !== 'told').map(([k, v]) => `${k}: ${fmt(v, false)}`);
    li.append(r.s === i ? '→ ' : '← ', h('b', { text: r.type }), ` ${G.pos[m.i] ? plain(m) : m.label + ' ' + m.key}` + (props.length ? `  {${props.join(', ')}}` : '') + (r.p.told ? '  (told)' : ''));
    ul.append(li);
  }
  box.append(ul);
  const dl = h('dl');
  for (const k of Object.keys(n.p).sort()) dl.append(h('dt', { text: k }), h('dd', { text: fmt(n.p[k]) }));
  box.append(h('details', {}, [h('summary', { text: `All properties of (:${n.labels.join(':')})` }), dl]));
  const q = h('button', { class: 'btn quiet', type: 'button', text: 'Query its relationships' });
  q.addEventListener('click', () => {
    $('explore-box').open = true;
    fill(`MATCH (n:${ident(n.label)} {${ident(G.KEY[n.label])}: $key})-[r]-(m)\nRETURN type(r) AS type, r, m\nORDER BY type, id(m)`, stringify({ key: n.key }), '');
    run();
    $('explore').scrollIntoView({ block: 'nearest' });
  });
  const c = h('button', { class: 'btn quiet', type: 'button', text: 'Close' });
  c.addEventListener('click', () => { const was = state.sel; select(-1); const e = G.N[was] && G.N[was].el; if (e) e.focus(); });
  box.append(h('div', { class: 'acts' }, [q, c]));
}

// The key: the node kinds and relationship types this example holds, each in a few words. A type is a button that
// shows or hides those relationships.
function key() {
  const frag = h('div', { class: 'key' });
  frag.append(h('h3', { text: 'How to read the drawing' }),
    h('p', { class: 'hint', text: 'Press a node, or focus it and press Enter, to see what it is. Press a relationship type to show or hide it.' }));
  const labels = new Set(G.N.map((n) => n.label));
  frag.append(h('ul', { class: 'kinds', 'aria-label': 'Node kinds' }, Object.entries(KIND).filter(([l]) => labels.has(l)).map(([l, [cls, words]]) =>
    h('li', {}, [h('i', { class: cls }), h('span', {}, [h('b', { text: l }), ' ' + words])]))));
  const counts = {};
  G.R.forEach((r) => { counts[r.type] = (counts[r.type] || 0) + 1; });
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
    G.reads = true; $('reads').checked = true; return draw();
  }
  $('svg').classList.toggle('lit', lit.size > 0);
  G.N.forEach((n) => { if (n.el) { n.el.classList.toggle('on', lit.has(n.i)); n.el.classList.toggle('sel', n.i === state.sel); } });
  G.R.forEach((r) => { if (r.el) r.el.classList.toggle('on', litR.has(r.j)); });
  if (state.mode === 'result') resultNote(lit, litR);
  if (scroll && lit.size && state.sel < 0) reveal(lit);
}
function reveal(lit) {   // scroll the drawing so the lit nodes are in view
  const box = $('canvas'), ps = [...lit].map((i) => G.pos[i]).filter(Boolean);
  if (!ps.length) return;
  const x0 = Math.min(...ps.map((p) => p.x)), x1 = Math.max(...ps.map((p) => p.x + p.w)), y0 = Math.min(...ps.map((p) => p.y)), y1 = Math.max(...ps.map((p) => p.y + NH));
  const svg = $('svg'), ox = svg.getBoundingClientRect().left - box.getBoundingClientRect().left + box.scrollLeft;
  const inX = x0 + ox >= box.scrollLeft && x1 + ox <= box.scrollLeft + box.clientWidth, inY = y0 >= box.scrollTop && y1 <= box.scrollTop + box.clientHeight;
  if (inX && inY) return;
  // Centre what is lit; when it does not fit, start from its top left corner.
  const at = (a, b, size, o) => Math.max(0, b - a + 40 > size ? a + o - 24 : (a + b) / 2 + o - size / 2);
  box.scrollTo({ left: inX ? box.scrollLeft : at(x0, x1, box.clientWidth, ox), top: inY ? box.scrollTop : at(y0, y1, box.clientHeight, 0), behavior: REDUCED.matches ? 'auto' : 'smooth' });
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
  const box = h('div', { class: 'tablebox', tabindex: 0, role: 'region', 'aria-label': label });
  const t = h('table'), hr = t.createTHead().insertRow(), tb = t.createTBody();
  for (const c of cols) hr.append(h('th', { scope: 'col', text: c }));
  for (const row of rows) { const tr = tb.insertRow(); row.forEach((v) => { const d = h('div', { class: 'v' + (v == null ? ' null' : ''), text: fmt(v) }); tr.insertCell().append(d); }); }
  t.append(tb); box.append(t);
  return box;
}
function tour(focus) {
  const steps = G.data.steps, ol = $('steps');
  ol.replaceChildren();
  steps.forEach((s, k) => {
    const cur = state.mode === 'tour' && k === state.step;
    const li = h('li', cur ? { 'aria-current': 'step' } : {});
    const b = h('button', { type: 'button', 'aria-expanded': String(cur) }, [h('span', { class: 'n', text: String(k + 1), 'aria-hidden': 'true' }), h('span', { text: s.say })]);
    b.setAttribute('aria-label', `Step ${k + 1} of ${steps.length}: ${s.say}`);
    b.addEventListener('click', () => go(k, true));
    li.append(b);
    if (cur) {
      const v = G.verified ? G.verified[k] : null;
      li.append(h('div', { class: 'stepbody' }, [
        h('p', { class: 'label', text: 'The query' }), tint(s.cypher),
        h('p', { class: 'label', text: `What it returns: ${s.rows.length} ${s.rows.length === 1 ? 'row' : 'rows'}` }),
        table(s.columns, s.rows, `Rows of step ${k + 1}`),
        h('p', { class: 'verified' + (v ? (v.same ? ' ok' : ' bad') : ''), id: 'verified', text: v ? v.text : 'These rows came from the store when this page was built. Relate in this tab runs the query again once it has started.' }),
        h('a', { class: 'jump', href: '#draw', text: 'See it on the drawing' })]));
    }
    ol.append(li);
  });
  $('back').disabled = state.mode === 'tour' && state.step === 0;
  $('next').textContent = state.mode !== 'tour' ? 'Start the tour' : state.step === steps.length - 1 ? 'Done' : 'Next';
  $('next').disabled = state.mode === 'tour' && state.step === steps.length - 1;
  $('leave').hidden = state.mode !== 'tour';
  $('cmd-step').textContent = `relate --read-only -d ${G.story.source} "${steps[state.mode === 'tour' ? state.step : 0].cypher.replace(/\n/g, ' ').replace(/"/g, '\\"')}"`;
  if (focus) { const c = ol.querySelector('[aria-current] button'); if (c) c.focus(); }
}
function go(k, focus) {   // focus: move focus to the step's own button (when it was pressed, and has been redrawn)
  const from = document.activeElement;
  state.mode = 'tour'; state.step = Math.max(0, Math.min(G.data.steps.length - 1, k)); state.sel = -1; state.row = -1;
  inspect(); tour(focus); paint();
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
  $('kicker').textContent = `Example ${k + 1} of ${order.length}`;
  $('story-h').textContent = s.title;
  $('adds').textContent = (k ? 'What this one adds: ' : '') + s.adds;
  // Cards in the order the agents first edited, read from the recorded tool calls.
  const firstEdit = (a) => G.N.filter((n) => n.label === 'ToolCall' && n.p.tool !== 'Read' && n.key.startsWith(a.session + '_')).reduce((m, n) => (m == null || n.p.ts < m ? n.p.ts : m), null);
  const nth = ['first', 'second', 'third', 'fourth'];
  $('agents').replaceChildren(...s.agents.slice().sort((x, y) => cmp(firstEdit(x), firstEdit(y))).map((a, k) => {
    const d = h('div', { class: 'diff', role: 'group', tabindex: 0, 'aria-label': `${a.name}'s change to ${a.path}` }, [h('div', { class: 'f', text: `${a.path}${a.before ? '' : ', new code'}` })]);
    for (const [sg, t] of diff(a.before, a.after)) d.append(h('code', { class: 'r' + (sg === '+' ? ' add' : sg === '-' ? ' del' : ''), 'data-s': sg === ' ' ? '' : sg === '-' ? '−' : '+', text: t || ' ' }));
    const c = h('div', { class: 'agent' }, [
      h('h3', {}, [h('i'), a.name, h('small', { text: `branch ${a.branch}` })]),
      h('p', { class: 'chips' }, [h('span', { text: `Edits ${nth[k] || k + 1}` }),
        h('span', { class: a.branch === s.landed ? 'landed' : '', text: a.branch === s.landed ? 'Lands on main first' : 'Not merged into main' })]),
      h('p', { class: 'asked' }, ['Asked: ', h('q', { text: a.asked })]),
      h('p', { class: 'did', text: a.did }), d]);
    c.style.setProperty('--c', BRANCH[a.branch] || '#9da0a8');
    return c;
  }));
  $('happened').replaceChildren(...s.happened.map((t) => h('li', { text: t })));
  $('told-h').textContent = `What Premise told ${s.told.to}, ${s.told.when}`;
  $('told').textContent = s.told.text;
  $('where').replaceChildren('Relate runs in this tab, compiled to WebAssembly, on a JSON copy of ', h('a', { href: `https://github.com/unshDee/premise/blob/main/${s.source}` }, h('code', { text: s.source })), ', a store in the repository.');
  $('cmd-serve').textContent = `relate serve -d ${s.source} --read-only --http 7474 --bolt 7687 --mcp 7688 --auth none`;
  const byLabel = {};
  G.N.forEach((n) => { byLabel[n.label] = (byLabel[n.label] || 0) + 1; });
  $('counts').textContent = `${G.N.length} nodes, ${G.R.length} relationships`;
  const reads = G.N.filter(isRead).length;
  $('reads-l').textContent = `Show the ${reads} Read calls`;
  $('reads').parentElement.hidden = !reads;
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
    const b = h('button', { type: 'button', 'aria-pressed': 'false' }, [h('b', { text: title }), words]);
    b.addEventListener('click', () => { document.querySelectorAll('.qs button').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); go(); run(); });
    $(box).append(b);
    return b;
  };
  $('saved').replaceChildren(); $('start').replaceChildren();
  for (const q of G.data.questions) mk('saved', q.name, 'When ' + q.ask, () => fill(body(q.statement), stringify(q.parameters), 'Ask this when ' + q.ask));
  for (const s of G.data.start) mk('start', s.title, '', () => fill(s.statement, '', ''));
  $('start-box').hidden = !G.data.start.length;
  const q = G.data.questions.find((x) => x.name === 'rests_on') || G.data.questions[0];
  fill(body(q.statement), stringify(q.parameters), 'Ask this when ' + q.ask);
  $('saved').firstChild.setAttribute('aria-pressed', 'true');
  $('meta').hidden = true; $('lit').hidden = true; $('result').replaceChildren();
}

// ---- engine -----------------------------------------------------------------------------------------------------
const mb = (n) => (n / 1e6).toFixed(1);
function status(text, cls) { $('engine-text').textContent = text; $('engine').className = cls || ''; }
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
  const say = (got) => status(`Loading Relate 1.0.1 (WebAssembly, about 2 MB to download): ${mb(got)} of ${mb(total)} MB.`);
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
  status(`Relate is ready: it loaded the ${N.length} nodes and ${R.length} relationships in ${Math.round(tLoad)} ms` + (ok ? ', and every step\'s query returns the same rows here.' : '. Some steps returned different rows here.'), ok ? 'ok' : 'bad');
  const v = $('verified'), cur = g.verified[state.step];
  if (v && state.mode === 'tour' && cur) { v.textContent = cur.text; v.className = 'verified ' + (cur.same ? 'ok' : 'bad'); }
}

// ---- examples ---------------------------------------------------------------------------------------------------
async function load(name) {
  if (!cache.has(name)) {
    const r = await fetch(`graph-data/${name}.json`);
    if (!r.ok) throw new Error(`graph-data/${name}.json: HTTP ${r.status}`);
    cache.set(name, parse(await r.text()));
  }
  return cache.get(name);
}
async function show(name, focusTab) {
  document.querySelectorAll('.tab').forEach((t) => { const on = t.dataset.name === name; t.setAttribute('aria-selected', String(on)); t.tabIndex = on ? 0 : -1; if (on) { const box = $('tabs'); if (t.offsetLeft < box.scrollLeft || t.offsetLeft + t.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollLeft = t.offsetLeft - 8; if (focusTab) t.focus({ preventScroll: true }); } });
  const data = await load(name);
  G = index(data);
  G.off = new Set(HIDDEN);
  $('reads').checked = false;
  Object.assign(state, { step: 0, mode: 'tour', rows: [], row: -1, sel: -1 });
  story(); draw(); inspect(); tour(); questions(); paint(false);
  $('canvas').scrollTo(0, 0);
  if (location.hash.slice(1) !== name) history.replaceState(null, '', '#' + name);
  if (mod) { $('run').disabled = true; try { attach(); } catch (e) { status('Relate did not load this example: ' + (e && e.message || e), 'bad'); } }
}

// ---- start ------------------------------------------------------------------------------------------------------
(async () => {
  try {
    const r = await fetch('graph-data/index.json');
    if (!r.ok) throw new Error(`graph-data/index.json: HTTP ${r.status}`);
    order = await r.json();
  } catch (e) { $('story-h').textContent = 'The examples did not load: ' + e.message; return; }
  const tabs = $('tabs');
  order.forEach((e, k) => {
    const t = h('button', { class: 'tab', type: 'button', role: 'tab', id: 'tab-' + e.name, 'aria-controls': 'story', 'aria-selected': 'false', tabindex: -1 },
      [h('i', { text: String(k + 1) }), h('b', { text: e.tab }), h('span', { text: e.title })]);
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
  $('leave').addEventListener('click', () => { state.mode = 'none'; state.sel = -1; inspect(); tour(); paint(); $('next').focus(); });
  $('reads').addEventListener('change', (e) => { G.reads = e.target.checked; if (state.sel >= 0 && !shown(state.sel)) state.sel = -1; draw(); inspect(); });
  $('run').addEventListener('click', run);
  for (const id of ['q', 'p']) $(id).addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); } });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && state.sel >= 0) { const was = state.sel; select(-1); const n = G.N[was].el; if (n) n.focus(); } });
  const want = location.hash.slice(1);
  try { await show(order.some((e) => e.name === want) ? want : order[0].name); } catch (e) { $('story-h').textContent = 'The example did not load: ' + e.message; return; }
  window.addEventListener('hashchange', () => { const n = location.hash.slice(1); if (order.some((e) => e.name === n) && n !== G.story.name) show(n); });
  try { await engine(); } catch (e) { status('Relate did not start: ' + (e && e.message || e), 'bad'); }
})();
