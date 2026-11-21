// The graph explorer: graph.json (examples/demo.rl, exported by graph_export.py) drawn as an SVG, and loaded
// into Relate compiled to WebAssembly (relate/, @relate/relate-wasm 1.0.1) to run Cypher on.
const $ = (id) => document.getElementById(id);
const SVGNS = 'http://www.w3.org/2000/svg';
const WASM_BYTES = 6932319;   // relate/relate_bg.wasm, unpacked; the progress total when the response is compressed

// Timestamps are nanoseconds, past 2^53. Parse integers of 16+ digits as BigInt, and write them back as plain digits.
const BIG = '__premise_big__';
const parse = (text) => JSON.parse(
  text.replace(/("(?:[^"\\]|\\.)*")|(?<![\w.])(-?\d{16,})(?![\d.eE])/g, (m, s, n) => s || `{"${BIG}":"${n}"}`),
  (k, v) => (v && typeof v === 'object' && typeof v[BIG] === 'string' && Object.keys(v).length === 1 ? BigInt(v[BIG]) : v));
const stringify = (v) => JSON.stringify(v, (k, x) => (typeof x === 'bigint' ? BIG + x : x)).replace(new RegExp(`"${BIG}(-?\\d+)"`, 'g'), '$1');
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const ident = (s) => '`' + String(s).replace(/`/g, '``') + '`';

const COLOR = { MADE: '#7a7e85', ASKED: '#7a7e85', READ: '#6b6f76', WROTE: '#6aab73', REPLACED: '#f75464', RESTS_ON: '#f2c55c',
  FLAGGED: '#f0705a', BREAKS: '#e0559b', CALLS: '#56a8f5', HAS_VERSION: '#9da0a8', HAS: '#8a8e96' };
const HIDDEN = new Set(['READ', 'HAS']);    // shown when a result or a selection lights them
const BRANCH = { a: '#56a8f5', b: '#b189f5' };

let N, R, KEY, adj, byKey, idx, pos, W, Hgt, db = null, trapped = false;
const byWasm = new Map();
const state = { rows: [], ctx: [], allowed: null, row: -1, sel: -1, hover: -1 };

// ---- data ----------------------------------------------------------------------------------------------
function index(data) {
  KEY = Object.fromEntries(data.constraints.map((c) => [c.label, c.property]));
  N = data.nodes.map((n, i) => ({ i, labels: n.labels, label: n.labels[0], p: n.properties, key: n.properties[KEY[n.labels[0]]] }));
  R = data.relationships.map((r, j) => ({ j, type: r.type, s: r.start, e: r.end, p: r.properties }));
  adj = N.map(() => []);
  R.forEach((r) => { adj[r.s].push(r.j); adj[r.e].push(r.j); });
  byKey = new Map(N.map((n) => [n.label + '\0' + n.key, n.i]));
  // Strings that name a node: its key, a version's hash or source text, a prompt's text. Some name more than one.
  idx = new Map();
  const add = (s, i) => { if (typeof s === 'string' && s.length > 2) (idx.get(s) || idx.set(s, []).get(s)).push(i); };
  N.forEach((n) => {
    add(n.key, n.i);
    if (n.label === 'SymbolVersion') { add(n.p.hash, n.i); add(n.p.text, n.i); }
    if (n.label === 'Prompt') add(n.p.text, n.i);
  });
}
const other = (j, i) => (R[j].s === i ? R[j].e : R[j].s);
const nbrs = (i, type) => adj[i].filter((j) => R[j].type === type).map((j) => other(j, i));

// ---- layout --------------------------------------------------------------------------------------------
// Fixed and deterministic. Left: each session, its prompt, and its tool calls in time order. Middle: one row per
// function (Symbol), grouped by file, with its versions to the left of its name, in the order first recorded.
// Right: the base snapshots (Ref). Monospace text is measured as 7.2px a character, so the layout does not wait for fonts.
const CH = 7.2, H = 20, PITCH = 24, TOP = 40;
const tw = (s) => s.length * CH + 16;
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
function layout() {
  pos = [];
  const tsOf = (i) => N[i].p.ts;
  // When a version was first recorded: the edit that wrote it, or else the first tool call or snapshot that touched it.
  const first = (i) => {
    const w = adj[i].find((j) => R[j].type === 'WROTE' && R[j].e === i);
    return w != null ? tsOf(R[w].s) : adj[i].map((j) => tsOf(other(j, i))).filter((t) => t != null).reduce((a, t) => (a == null || t < a ? t : a), null);
  };
  const after = (a, b) => (a == null ? (b == null ? 0 : 1) : b == null ? -1 : cmp(a, b));
  let y = TOP;
  const TCX = 30, TCW = 196;
  for (const s of N.filter((n) => n.label === 'Session').sort((a, b) => cmp(a.key, b.key))) {
    pos[s.i] = { x: 12, y, w: tw(s.key) + 14, t: s.key };
    let px = 12 + pos[s.i].w + 8;
    for (const p of nbrs(s.i, 'ASKED')) { pos[p] = { x: px, y, w: TCX + TCW - px, t: '“' + clip(N[p].p.text || '', 19) + '”' }; px += 999; }
    y += PITCH;
    for (const t of nbrs(s.i, 'MADE').sort((a, b) => cmp(tsOf(a), tsOf(b)))) {
      const n = N[t];
      pos[t] = { x: TCX, y, w: TCW, t: `${n.key.replace(/^sess-/, '')} ${(n.p.tool || '').padEnd(5)} ${clip(n.p.path || '', 13)}` };
      y += PITCH;
    }
    y += 10;
  }
  const leftEnd = y;
  const syms = N.filter((n) => n.label === 'Symbol');
  const versions = new Map(syms.map((s) => [s.i, nbrs(s.i, 'HAS_VERSION').sort((a, b) => after(first(a), first(b)) || a - b)]));
  const slots = Math.max(1, ...[...versions.values()].map((v) => v.length));
  const VX = TCX + TCW + 70, VW = 62, VS = 68, NX = VX + slots * VS + 8, NW = tw('x'.repeat(22)), RX = NX + NW + 28;
  const fileT = new Map();
  N.forEach((n) => { if (n.label === 'ToolCall' && n.p.path) fileT.set(n.p.path, after(fileT.get(n.p.path), n.p.ts) < 0 ? fileT.get(n.p.path) : n.p.ts); });
  const files = [...new Set(syms.map((s) => s.p.path))].sort((a, b) => after(fileT.get(a), fileT.get(b)) || cmp(a, b));
  const labels = [];
  y = TOP;
  for (const f of files) {
    labels.push({ x: NX, y: y + 11, t: f, cls: 'file' });
    y += 16;
    for (const s of syms.filter((n) => n.p.path === f)) {
      pos[s.i] = { x: NX, y, w: Math.min(NW, tw(s.p.name || s.key)), t: clip(s.p.name || s.key, 22) };
      versions.get(s.i).forEach((v, k) => { pos[v] = { x: VX + k * VS, y, w: VW, t: (N[v].p.hash || '').slice(0, 6) }; });
      y += PITCH;
    }
    y += 8;
  }
  const midEnd = y;
  const refs = N.filter((n) => n.label === 'Ref').sort((a, b) => cmp(a.key, b.key));
  let ry = Math.max(TOP, TOP + (midEnd - TOP - refs.length * 30) / 2);
  for (const r of refs) { pos[r.i] = { x: RX, y: ry, w: tw(r.key), t: r.key }; ry += 30; }
  // Anything the schema above does not place goes in a last row, so nothing is dropped silently.
  let ox = 12; y = Math.max(leftEnd, midEnd, ry) + 10;
  N.forEach((n) => { if (!pos[n.i]) { pos[n.i] = { x: ox, y, w: tw(clip(String(n.key), 20)), t: clip(String(n.key), 20) }; ox += pos[n.i].w + 8; } });
  W = Math.max(RX + Math.max(...refs.map((r) => pos[r.i].w), 0) + 12, ox);
  Hgt = (ox > 12 ? y + PITCH : Math.max(leftEnd, midEnd, ry)) + 8;
  labels.push({ x: 12, y: 22, t: 'Session, Prompt, ToolCall', cls: 'colh' }, { x: VX, y: 22, t: 'SymbolVersion', cls: 'colh' },
    { x: NX, y: 22, t: 'Symbol, by file', cls: 'colh' }, { x: RX, y: 22, t: 'Ref', cls: 'colh' });
  return labels;
}

function edgePath(r, k, n) {
  const a = pos[r.s], b = pos[r.e], off = (k - (n - 1) / 2) * 5, ay = a.y + H / 2 + off, by = b.y + H / 2 + off;
  if (r.type === 'MADE' && N[r.s].label === 'Session') return `M${a.x + 10},${a.y + H} V${by} H${b.x}`;
  const sameCol = N[r.s].label === 'SymbolVersion' && N[r.e].label === 'SymbolVersion';
  if (!sameCol && b.x >= a.x + a.w) { const m = (a.x + a.w + b.x) / 2; return `M${a.x + a.w},${ay} C${m},${ay} ${m},${by} ${b.x},${by}`; }
  if (!sameCol && b.x + b.w <= a.x) { const m = (a.x + b.x + b.w) / 2; return `M${a.x},${ay} C${m},${ay} ${m},${by} ${b.x + b.w},${by}`; }
  const d = 18 + Math.abs(by - ay) * 0.12;
  return `M${a.x},${ay} C${a.x - d},${ay} ${b.x - d},${by} ${b.x},${by}`;
}

function el(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function draw() {
  const labels = layout(), svg = $('svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${Hgt}`);
  svg.style.maxWidth = Math.round(W * 1.15) + 'px';
  const defs = el('defs', {}, svg);
  for (const [t, c] of Object.entries(COLOR)) {
    const m = el('marker', { id: 'm-' + t, viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 6, markerHeight: 6, orient: 'auto' }, defs);
    el('path', { d: 'M0,0 L8,4 L0,8 z', fill: c }, m);
  }
  for (const l of labels) el('text', { x: l.x, y: l.y, class: l.cls }, svg).textContent = l.t;
  const eg = el('g', {}, svg), ng = el('g', {}, svg);
  const par = new Map();
  R.forEach((r) => { const k = Math.min(r.s, r.e) + ',' + Math.max(r.s, r.e); (par.get(k) || par.set(k, []).get(k)).push(r.j); });
  for (const group of par.values()) group.forEach((j, k) => {
    const r = R[j], c = COLOR[r.type] || '#9da0a8';
    r.el = el('path', { d: edgePath(r, k, group.length), class: 'e', stroke: c, 'marker-end': COLOR[r.type] ? `url(#m-${r.type})` : '' }, eg);
    if (r.type === 'FLAGGED' || r.type === 'BREAKS') r.el.setAttribute('stroke-dasharray', '5 3');
    if (HIDDEN.has(r.type)) r.el.classList.add('off');
  });
  // Nodes go into the DOM in reading order (column, row, slot), which is also the Tab order.
  const col = (n) => ({ Session: 0, Prompt: 0, ToolCall: 0, SymbolVersion: 1, Symbol: 1, Ref: 2 }[n.label] ?? 3);
  N.slice().sort((a, b) => col(a) - col(b) || pos[a.i].y - pos[b.i].y || pos[a.i].x - pos[b.i].x).forEach((n) => {
    const p = pos[n.i];
    const g = n.el = el('g', { class: 'n', transform: `translate(${p.x},${p.y})`, tabindex: 0, role: 'button',
      'aria-label': `${n.label} ${n.key}` + (n.label === 'ToolCall' ? `, ${n.p.tool} ${n.p.path}` : '') }, ng);
    el('rect', { width: p.w, height: H, rx: 6 }, g);
    let tx = 8;
    if (n.label === 'ToolCall' || n.label === 'Session') {
      const b = n.label === 'Session' ? (n.key.match(/-(\w+)$/) || [])[1] : n.p.branch;
      el('circle', { cx: 10, cy: H / 2, r: n.label === 'Session' ? 5 : 3.5, fill: BRANCH[b] || '#4fbfb0' }, g);
      tx = 20;
    }
    el('text', { x: tx, y: 14, class: n.label === 'Prompt' || n.label === 'Ref' ? 'dim' : '' }, g).textContent = p.t;
    g.addEventListener('click', () => select(n.i === state.sel ? -1 : n.i));
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(n.i === state.sel ? -1 : n.i); } });
    g.addEventListener('mouseenter', () => { state.hover = n.i; inspect(); });
    g.addEventListener('mouseleave', () => { state.hover = -1; inspect(); });
    g.addEventListener('focus', () => { state.hover = n.i; inspect(); });
    g.addEventListener('blur', () => { state.hover = -1; inspect(); });
  });
  const counts = {};
  R.forEach((r) => { counts[r.type] = (counts[r.type] || 0) + 1; });
  for (const t of Object.keys(counts).sort((a, b) => counts[b] - counts[a] || cmp(a, b))) {
    const b = document.createElement('button');
    b.type = 'button'; b.style.setProperty('--c', COLOR[t] || '#9da0a8');
    b.setAttribute('aria-pressed', String(!HIDDEN.has(t)));
    b.innerHTML = '<i></i>'; b.append(t + ' '); const s = document.createElement('span'); s.textContent = counts[t]; b.append(s);
    b.addEventListener('click', () => {
      const on = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', String(on));
      R.forEach((r) => { if (r.type === t) r.el.classList.toggle('off', !on); });
    });
    $('legend').append(b);
  }
  const byLabel = {};
  N.forEach((n) => { byLabel[n.label] = (byLabel[n.label] || 0) + 1; });
  $('counts').textContent = `${N.length} nodes and ${R.length} relationships: ` +
    Object.entries(byLabel).sort((a, b) => b[1] - a[1]).map(([l, c]) => `${c} ${l}`).join(', ') + '.';
}

// ---- lighting ------------------------------------------------------------------------------------------
// What a result row names: nodes and relationships it returns, strings that are a node's key, hash or text, a file
// and function name that together name a version, and the query's parameters and string literals. Then, repeatedly:
// nodes one relationship away whose name or path#name is among those strings. Only relationships of the types the
// query mentions count (all types if it names none). Not lit: a node the result names only by a property this does
// not index (a path alone, a severity, a bare count), or one the query passed through without returning.
function lightRow(row, ctx, allowed) {
  const lit = new Set(), litR = new Set(), strs = [...ctx];
  (function walk(v) {
    if (v == null) return;
    if (Array.isArray(v)) return v.forEach(walk);
    if (typeof v === 'string') return void strs.push(v);
    if (typeof v !== 'object') return;
    if (v.kind === 'node') { const i = byWasm.get(Number(v.id)); if (i != null) lit.add(i); return; }
    if (v.kind === 'relationship') {
      const s = byWasm.get(Number(v.start_node)), e = byWasm.get(Number(v.end_node));
      const j = s == null ? undefined : adj[s].find((j) => R[j].s === s && R[j].e === e && R[j].type === v.type);
      if (j != null) { litR.add(j); lit.add(s); lit.add(e); }
      return;
    }
    Object.values(v).forEach(walk);
  })(row);
  const ok = (j) => !allowed || allowed.has(R[j].type);
  const set = new Set(strs), amb = [];
  for (const s of set) { const c = idx.get(s); if (c) (c.length === 1 ? lit.add(c[0]) : amb.push(c)); }
  const pairs = new Map();
  N.forEach((n) => {
    if (n.label === 'SymbolVersion' && set.has(n.p.path) && set.has(n.p.name)) (pairs.get(n.p.path + '#' + n.p.name) || pairs.set(n.p.path + '#' + n.p.name, []).get(n.p.path + '#' + n.p.name)).push(n.i);
  });
  for (const c of pairs.values()) (c.length === 1 ? lit.add(c[0]) : amb.push(c));
  const near = (i) => adj[i].some((j) => ok(j) && lit.has(other(j, i)));
  for (const c of amb) { const k = c.filter(near); (k.length ? k : c).forEach((i) => lit.add(i)); }
  // A version shares its name with its function and the other versions, so a name never leads from a node to one
  // that carries the same name.
  const named = (m, i) => (set.has(m.p.name) && m.p.name !== N[i].p.name) ||
    (m.p.path && set.has(m.p.path + '#' + m.p.name) && m.p.path + '#' + m.p.name !== N[i].key && m.p.name !== N[i].p.name);
  for (let grew = true, round = 0; grew && round < 8; round++) {
    grew = false;
    for (const i of [...lit]) for (const j of adj[i]) {
      const m = other(j, i);
      if (ok(j) && !lit.has(m) && named(N[m], i)) { lit.add(m); grew = true; }
    }
  }
  R.forEach((r) => { if (ok(r.j) && lit.has(r.s) && lit.has(r.e)) litR.add(r.j); });
  return { lit, litR };
}

function paint() {
  let lit = new Set(), litR = new Set();
  if (state.sel >= 0) {
    lit.add(state.sel);
    for (const j of adj[state.sel]) { litR.add(j); lit.add(other(j, state.sel)); }
  } else {
    const rows = state.row >= 0 ? [state.rows[state.row]] : state.rows;
    for (const row of rows) { const o = lightRow(row, state.ctx, state.allowed); o.lit.forEach((i) => lit.add(i)); o.litR.forEach((j) => litR.add(j)); }
  }
  $('svg').classList.toggle('lit', lit.size > 0);
  N.forEach((n) => { n.el.classList.toggle('on', lit.has(n.i)); n.el.classList.toggle('sel', n.i === state.sel); });
  R.forEach((r) => r.el.classList.toggle('on', litR.has(r.j)));
  const box = $('lit');
  if (state.sel >= 0) { box.hidden = true; return; }
  box.hidden = !state.rows.length;
  box.textContent = '';
  if (!state.rows.length) return;
  box.append(lit.size ? `Lit on the drawing${state.row >= 0 ? `, for row ${state.row + 1}` : ''}: ${lit.size} nodes, ${litR.size} relationships. ` : 'Nothing in this result names a node on the drawing. ');
  if (state.row >= 0) {
    const b = document.createElement('button'); b.className = 'linkish'; b.type = 'button'; b.textContent = 'Light every row';
    b.addEventListener('click', () => pickRow(-1)); box.append(b);
  } else if (state.rows.length > 1 && lit.size) box.append('Click a row to light only that row.');
}

function select(i) { state.sel = i; inspect(); paint(); }

function inspect() {
  const i = state.hover >= 0 ? state.hover : state.sel, box = $('insp');
  if (i < 0) {
    box.innerHTML = '<p class="hint">Hover over a node to see its properties. Click it, or focus it and press Enter, to light its neighbours. Esc clears.</p>';
    return;
  }
  const n = N[i];
  box.textContent = '';
  const h = document.createElement('h3'); h.textContent = `(:${n.labels.join(':')} {${KEY[n.label]}: ${JSON.stringify(n.key)}})`; box.append(h);
  const dl = document.createElement('dl');
  for (const k of Object.keys(n.p).sort()) {
    const dt = document.createElement('dt'), dd = document.createElement('dd');
    dt.textContent = k; dd.textContent = fmt(n.p[k]); dl.append(dt, dd);
  }
  box.append(dl);
  const ul = document.createElement('ul');
  for (const j of adj[i].slice().sort((a, b) => cmp(R[a].type, R[b].type) || a - b)) {
    const r = R[j], m = N[other(j, i)], li = document.createElement('li'), b = document.createElement('b');
    li.style.setProperty('--c', COLOR[r.type] || '');
    b.textContent = r.type;
    li.append(r.s === i ? '→ ' : '← ', b, ` ${m.label} ${m.key}` + (Object.keys(r.p).length ? ' ' + fmt(r.p) : ''));
    ul.append(li);
  }
  box.append(ul);
  if (i === state.sel) {
    const acts = document.createElement('div'); acts.className = 'acts';
    const q = document.createElement('button'); q.className = 'btn quiet'; q.type = 'button'; q.textContent = 'Query its relationships';
    q.addEventListener('click', () => {
      fill(`MATCH (n:${ident(n.label)} {${ident(KEY[n.label])}: $key})-[r]-(m)\nRETURN type(r) AS type, r, m\nORDER BY type, id(m)`, stringify({ key: n.key }), '');
      run();
    });
    const c = document.createElement('button'); c.className = 'btn quiet'; c.type = 'button'; c.textContent = 'Clear';
    c.addEventListener('click', () => select(-1));
    acts.append(q, c); box.append(acts);
  }
}

// ---- results -------------------------------------------------------------------------------------------
function ent(v) {
  if (v.kind === 'node') { const l = (v.labels || [])[0]; return `(:${(v.labels || []).join(':')} ${fmt(v.properties?.[KEY[l]] ?? v.id, false)})`; }
  return `[:${v.type}]`;
}
function fmt(v, top = true) {
  if (v === null || v === undefined) return 'null';
  if (typeof v === 'string') return top ? v : JSON.stringify(v);
  if (typeof v !== 'object') return String(v);
  if (Array.isArray(v)) {
    if (v.length && v.every((x) => x && (x.kind === 'node' || x.kind === 'relationship'))) {
      let out = '', prev = null;
      for (const x of v) {
        if (x.kind === 'node') { out += ent(x); prev = x.id; } else out += x.start_node === prev ? `-${ent(x)}->` : `<-${ent(x)}-`;
      }
      return out;
    }
    return '[' + v.map((x) => fmt(x, false)).join(', ') + ']';
  }
  if (v.kind === 'node' || v.kind === 'relationship') return ent(v);
  return '{' + Object.entries(v).map(([k, x]) => `${k}: ${fmt(x, false)}`).join(', ') + '}';
}

function pickRow(k) {
  state.row = k;
  state.sel = -1; inspect();
  document.querySelectorAll('#result tbody tr').forEach((tr, i) => tr.setAttribute('aria-selected', String(i === k)));
  paint();
}

function showError(text, where = 'The engine returned an error.') {
  $('meta').textContent = where;
  const pre = document.createElement('pre'); pre.className = 'err'; pre.setAttribute('role', 'alert'); pre.textContent = text;
  $('result').replaceChildren(pre);
  state.rows = []; state.row = -1; paint();
}

function stripComments(q) { return q.replace(/("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|\/\/[^\n]*|\/\*[\s\S]*?\*\//g, (m, s) => s || ' '); }

function run() {
  if (!db || trapped) return;
  const stmt = $('q').value, ptext = $('p').value.trim();
  let params = {};
  if (ptext) {
    try { params = parse(ptext); if (!params || typeof params !== 'object' || Array.isArray(params)) throw new Error('expected an object, such as {"name": "convert_weights"}'); } catch (e) { return showError(e.message, 'The parameters are not a JSON object, so nothing was sent to the engine.'); }
  }
  let raw;
  try { raw = db.execute(stmt, ptext || null); } catch (e) {
    if (isTrap(e)) { trapped = true; $('run').disabled = true; return showError(String(e && e.message || e), 'The engine stopped (a WebAssembly trap). Reload the page to start it again.'); }
    return showError(String(e && e.message || e), 'The engine threw an error.');
  }
  window.premiseLast = raw;   // the raw envelope, for anyone comparing with the CLI from the console
  const env = parse(raw);
  if (env.error) return showError(env.error);
  const rows = env.rows || [], cols = env.columns || [];
  const ms = env.elapsed_ms, meta = $('meta');
  meta.textContent = '';
  const b = document.createElement('b'); b.textContent = `${rows.length} ${rows.length === 1 ? 'row' : 'rows'}`;
  meta.append(b, typeof ms === 'number' ? `, ${ms < 1 ? ms.toFixed(2) : ms.toFixed(1)} ms in the engine.` : '.');
  const out = [];
  const st = env.stats || {};
  const wrote = Object.entries(st).filter(([k, v]) => !/^(labels|indexes|constraints)_/.test(k) && Number(v) > 0);
  if (wrote.length || Number(st.constraints_added) || Number(st.labels_added)) {
    const n = document.createElement('p'); n.className = 'note';
    n.textContent = `This changed the copy in this tab (${Object.entries(st).filter(([, v]) => Number(v) > 0).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(', ')}). The drawing still shows the exported graph. Reload the page to start again.`;
    out.push(n);
  }
  if (cols.length) {
    const box = document.createElement('div'); box.className = 'tablebox'; box.tabIndex = 0;
    box.setAttribute('role', 'region'); box.setAttribute('aria-label', 'Result rows');
    const t = document.createElement('table'), thead = t.createTHead(), hr = thead.insertRow(), tb = t.createTBody();
    for (const c of cols) { const th = document.createElement('th'); th.scope = 'col'; th.textContent = c; hr.append(th); }
    rows.slice(0, 1000).forEach((row, k) => {
      const tr = tb.insertRow(); tr.tabIndex = 0; tr.setAttribute('aria-selected', 'false');
      tr.setAttribute('aria-label', `Row ${k + 1}: light it on the drawing`);
      for (const c of cols) {
        const td = tr.insertCell(), d = document.createElement('div'); d.className = 'v';
        d.textContent = fmt(row[c]); if (row[c] == null) d.classList.add('null');
        td.append(d);
      }
      tr.addEventListener('click', () => pickRow(state.row === k ? -1 : k));
      tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickRow(state.row === k ? -1 : k); } });
    });
    t.append(tb); box.append(t); out.push(box);
    if (rows.length > 1000) { const p = document.createElement('p'); p.className = 'hint'; p.textContent = `Showing the first 1000 of ${rows.length} rows.`; out.push(p); }
  }
  $('result').replaceChildren(...out);
  const body = stripComments(stmt);
  const types = new Set(R.map((r) => r.type).filter((t) => new RegExp(`[:|]\\s*\`?${t}\\b`).test(body)));
  const lits = [...body.matchAll(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1] ?? m[2]);
  const pvals = [];
  (function walk(v) { if (typeof v === 'string') pvals.push(v); else if (v && typeof v === 'object') Object.values(v).forEach(walk); })(params);
  state.rows = rows; state.ctx = [...lits, ...pvals]; state.allowed = types.size ? types : null; state.row = -1; state.sel = -1;
  inspect(); paint();
}

function fill(stmt, params, about) {
  $('q').value = stmt; $('p').value = params; $('about').textContent = about;
}

function buttons(data) {
  const mk = (box, label, words, title, go) => {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'chip' + (words ? ' words' : ''); b.textContent = label;
    if (title) b.title = title;
    b.addEventListener('click', () => { document.querySelectorAll('.chip[aria-current]').forEach((x) => x.removeAttribute('aria-current')); b.setAttribute('aria-current', 'true'); go(); run(); });
    $(box).append(b);
    return b;
  };
  const saved = data.questions.map((q) => mk('saved', q.name, false, 'Ask this when: ' + q.ask,
    () => fill(q.statement, JSON.stringify(q.parameters), 'Ask this when: ' + q.ask)));
  const start = data.start.map((s) => mk('start', s.title, true, '', () => fill(s.statement, '', '')));
  return { saved, start };
}

// ---- engine --------------------------------------------------------------------------------------------
let isTrap = (e) => e instanceof WebAssembly.RuntimeError;
const mb = (n) => (n / 1e6).toFixed(1);
function status(text, cls) { $('engine-text').textContent = text; $('engine').className = cls || ''; }

async function engine(data) {
  if (typeof WebAssembly !== 'object' || typeof WebAssembly.instantiate !== 'function') {
    status('This browser does not run WebAssembly, so the engine cannot start here. The drawing works without it. To run the queries, use the Relate CLI command above.', 'bad');
    $('engine').setAttribute('role', 'alert');
    return;
  }
  const t0 = performance.now(), bar = $('engine-bar');
  const res = await fetch('relate/relate_bg.wasm');
  if (!res.ok) throw new Error(`relate/relate_bg.wasm: HTTP ${res.status}`);
  const total = (!res.headers.get('content-encoding') && Number(res.headers.get('content-length'))) || WASM_BYTES;
  bar.hidden = false; bar.max = total;
  const say = (got) => status(`Loading the engine: Relate 1.0.1 compiled to WebAssembly, ${mb(total)} MB, about 2 MB to download when compressed. ${mb(got)} MB so far.`);
  say(0);
  let bytes;
  if (res.body && res.body.getReader) {
    const reader = res.body.getReader(), chunks = [];
    let got = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value); got += value.length; bar.value = got; say(got);
    }
    bytes = new Uint8Array(got);
    let o = 0;
    for (const c of chunks) { bytes.set(c, o); o += c.length; }
  } else bytes = new Uint8Array(await res.arrayBuffer());
  status('Starting the engine.');
  const mod = await import('./relate/relate.js');
  ({ isWasmTrap: isTrap } = await import('./relate/trap.js'));
  await mod.default({ module_or_path: bytes });
  const tEngine = performance.now() - t0;
  db = new mod.RelateDb();
  const tLoad = load(data);
  bar.hidden = true;
  status(`Engine ready: Relate 1.0.1 in WebAssembly, started in ${tEngine < 1000 ? Math.round(tEngine) + ' ms' : (tEngine / 1000).toFixed(1) + ' s'}. It loaded the ${N.length} nodes and ${R.length} relationships in ${Math.round(tLoad)} ms.`, 'ok');
  window.premiseTiming = { engineMs: tEngine, loadMs: tLoad, wasmBytes: bytes.length };
  $('run').disabled = false;
}

// Load graph.json into the empty in-memory database: the store's constraints, then nodes and relationships in store
// order, one UNWIND ... CREATE per run of the same label or the same type and end labels.
function load(data) {
  const t = performance.now();
  const ex = (q, p) => { const env = parse(db.execute(q, p === undefined ? null : stringify(p))); if (env.error) throw new Error(env.error + '\nin: ' + q); return env; };
  const runs = (list, key, f) => { for (let a = 0; a < list.length;) { let b = a; while (b < list.length && key(list[b]) === key(list[a])) b++; f(list.slice(a, b)); a = b; } };
  for (const c of data.constraints) ex(`CREATE CONSTRAINT ${ident(c.name)} FOR (n:${ident(c.label)}) REQUIRE n.${ident(c.property)} IS UNIQUE`);
  runs(N, (n) => n.labels.join('\0'), (g) => ex(`UNWIND $rows AS p CREATE (n:${g[0].labels.map(ident).join(':')}) SET n = p`, { rows: g.map((n) => n.p) }));
  runs(R, (r) => [r.type, N[r.s].label, N[r.e].label].join('\0'), (g) => {
    const a = N[g[0].s].label, b = N[g[0].e].label;
    ex(`UNWIND $rows AS r MATCH (a:${ident(a)} {${ident(KEY[a])}: r.a}) MATCH (b:${ident(b)} {${ident(KEY[b])}: r.b}) CREATE (a)-[x:${ident(g[0].type)}]->(b) SET x = r.p`,
      { rows: g.map((r) => ({ a: N[r.s].key, b: N[r.e].key, p: r.p })) });
  });
  const nn = ex('MATCH (n) RETURN count(n) AS n').rows[0].n, nr = ex('MATCH ()-[r]->() RETURN count(r) AS n').rows[0].n;
  if (Number(nn) !== N.length || Number(nr) !== R.length) throw new Error(`loaded ${nn} nodes and ${nr} relationships, expected ${N.length} and ${R.length}`);
  for (const row of ex('MATCH (n) RETURN id(n) AS i, labels(n)[0] AS l, properties(n) AS p').rows) byWasm.set(Number(row.i), byKey.get(row.l + '\0' + row.p[KEY[row.l]]));
  return performance.now() - t;
}

// ---- start ---------------------------------------------------------------------------------------------
(async () => {
  let data;
  try {
    const r = await fetch('graph.json');
    if (!r.ok) throw new Error(`graph.json: HTTP ${r.status}`);
    data = parse(await r.text());
    index(data);
    draw();
  } catch (e) { status('The graph did not load: ' + e.message, 'bad'); return; }
  const chips = buttons(data);
  $('run').addEventListener('click', run);
  $('q').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); } });
  $('p').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); } });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && state.sel >= 0) select(-1); });
  const stale = data.questions.findIndex((q) => q.name === 'stale');
  const firstOne = chips.saved[stale >= 0 ? stale : 0];
  firstOne.setAttribute('aria-current', 'true');
  const q = data.questions[stale >= 0 ? stale : 0];
  fill(q.statement, JSON.stringify(q.parameters), 'Ask this when: ' + q.ask);
  try { await engine(data); } catch (e) { status('The engine did not start: ' + (e && e.message || e), 'bad'); return; }
  if (db) run();
})();
