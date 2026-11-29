// "Run with Relate": loads Relate 1.4.0 compiled to WebAssembly (relate/, @relate/relate-wasm, 7.2 MB) on the first click, loads the demo's
// graph (graph-data/demo.json, the JSON copy of examples/demo.rl) into an in-memory database, and runs the query
// shown above the button. Nothing is downloaded until a button is pressed.
const WASM_BYTES = 7166602;   // relate/relate_bg.wasm, unpacked
const KEYS = { Session: 'id', Prompt: 'id', ToolCall: 'id', SymbolVersion: 'key', Symbol: 'key', Ref: 'name' };
const ident = (s) => '`' + String(s).replace(/`/g, '``') + '`';
let ready = null;   // the promise of a loaded database

async function engine(say) {
  if (typeof WebAssembly !== 'object') throw new Error('This browser does not run WebAssembly.');
  const t0 = performance.now();
  const res = await fetch('relate/relate_bg.wasm?v=1.4.0');
  if (!res.ok) throw new Error(`relate/relate_bg.wasm: HTTP ${res.status}`);
  const total = (!res.headers.get('content-encoding') && Number(res.headers.get('content-length'))) || WASM_BYTES;
  let bytes;
  if (res.body && res.body.getReader) {
    const reader = res.body.getReader(), chunks = [];
    let got = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value); got += value.length;
      say(`Loading Relate in WebAssembly: ${(got / 1e6).toFixed(1)} of ${(total / 1e6).toFixed(1)} MB`);
    }
    bytes = new Uint8Array(got);
    let o = 0;
    for (const c of chunks) { bytes.set(c, o); o += c.length; }
  } else bytes = new Uint8Array(await res.arrayBuffer());
  say('Starting Relate.');
  const mod = await import('./relate/relate.js?v=1.4.0');
  await mod.default({ module_or_path: bytes });
  const r = await fetch('graph-data/demo.json');
  if (!r.ok) throw new Error(`graph-data/demo.json: HTTP ${r.status}`);
  const data = await r.json();
  const db = new mod.RelateDb();
  const ex = (q, p) => { const env = JSON.parse(db.execute(q, p ? JSON.stringify(p) : null)); if (env.error) throw new Error(env.error); return env; };
  const KEY = { ...KEYS, ...Object.fromEntries(data.constraints.map((c) => [c.label, c.property])) };
  for (const c of data.constraints) ex(`CREATE CONSTRAINT ${ident(c.name)} FOR (n:${ident(c.label)}) REQUIRE n.${ident(c.property)} IS UNIQUE`);
  // Nodes and relationships in runs of the same label (or type and end labels), one UNWIND each.
  const runs = (list, key, f) => { for (let a = 0; a < list.length;) { let b = a; while (b < list.length && key(list[b]) === key(list[a])) b++; f(list.slice(a, b)); a = b; } };
  const N = data.nodes;
  runs(N, (n) => n.labels.join(':'), (g) => ex(`UNWIND $rows AS p CREATE (n:${g[0].labels.map(ident).join(':')}) SET n = p`, { rows: g.map((n) => n.properties) }));
  const lab = (i) => N[i].labels[0];
  runs(data.relationships, (r) => [r.type, lab(r.start), lab(r.end)].join(' '), (g) => {
    const a = lab(g[0].start), b = lab(g[0].end);
    ex(`UNWIND $rows AS r MATCH (a:${ident(a)} {${ident(KEY[a])}: r.a}) MATCH (b:${ident(b)} {${ident(KEY[b])}: r.b}) CREATE (a)-[x:${ident(g[0].type)}]->(b) SET x = r.p`,
      { rows: g.map((r) => ({ a: N[r.start].properties[KEY[a]], b: N[r.end].properties[KEY[b]], p: r.properties })) });
  });
  return { ex, ms: performance.now() - t0, nodes: N.length, rels: data.relationships.length };
}

const cell = (v) => (v == null ? 'null' : typeof v === 'object' ? JSON.stringify(v) : String(v));
function table(env) {
  const cols = env.columns || Object.keys((env.rows || [])[0] || {});
  const t = document.createElement('table');
  const head = t.createTHead().insertRow();
  cols.forEach((c) => { const th = document.createElement('th'); th.textContent = c; head.appendChild(th); });
  const body = t.createTBody();
  (env.rows || []).forEach((r) => { const tr = body.insertRow(); cols.forEach((c) => { const td = tr.insertCell(); td.textContent = cell(r[c]); }); });
  const wrap = document.createElement('div'); wrap.className = 'table-wrap'; wrap.appendChild(t);
  return wrap;
}

document.querySelectorAll('[data-run]').forEach((btn) => {
  btn.addEventListener('click', async () => {
    const box = btn.closest('.runner'), out = box.querySelector('.out'), status = box.querySelector('.status');
    const say = (s) => { status.textContent = s; };
    btn.disabled = true;
    try {
      if (!ready) ready = engine(say);
      const db = await ready;
      const t = performance.now();
      const env = db.ex(box.querySelector('.q code').textContent);
      const n = (env.rows || []).length;
      out.replaceChildren(table(env));
      say(`${n} ${n === 1 ? 'row' : 'rows'}, from Relate 1.4.0 running in this tab (WebAssembly) on the demo graph: ${db.nodes} nodes, ${db.rels} relationships. Query took ${Math.max(1, Math.round(performance.now() - t))} ms.`);
      box.dataset.rows = n;
    } catch (e) {
      ready = null;
      say('Relate could not run here: ' + (e && e.message || e));
    } finally { btn.disabled = false; }
  });
});
