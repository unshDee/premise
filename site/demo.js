/* Premise: a playable copy of the race `premise demo` builds, drawn as a small git client.
   Every file, diff, git message, traceback and briefing sentence below was taken from a real
   run of premise/demo.py (build() and resolve()). Nothing here talks to a network. */
(function () {
  'use strict';

  /* ---------- data: the demo repository, file by file ---------- */

  var CALL = 'convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")';

  // premise/fixture/*.py: the commit both branches fork from
  var BASE = {
    'kernels.py': [
      '"""Packs quantized expert weights into the layout each kernel reads."""',
      '',
      'GROUP_SIZE = 128',
      '',
      '',
      'def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):',
      '    """Pack `weights` for `backend`. `input_dtype` selects the 8-bit activation path."""',
      '    packed = [round(w / scale) for w in weights]',
      '    if input_dtype == "int8":',
      '        packed = repack_int8(packed)',
      '    return {"backend": backend, "group_size": group_size, "weights": packed}',
      '',
      '',
      'def repack_int8(values):',
      '    """Shift signed values into the unsigned range the 8-bit path reads."""',
      '    return [v + 128 for v in values]',
      '',
      '',
      'def pack_factor(num_bits):',
      '    """How many weights fit in one 32-bit word."""',
      '    return 32 // num_bits',
      '',
      '',
      'def describe(backend, num_bits):',
      '    """Name of the path a layer is served by, for the load-time log."""',
      '    return f"{backend}: W{num_bits}A16"'
    ].join('\n'),
    'cpu.py': [
      'CPU_THREADS = 8',
      '',
      '',
      'def cpu_supported(num_bits):',
      '    return num_bits in (4, 8)',
      '',
      '',
      'def cpu_label(name):',
      '    return f"CPU path: {name}"'
    ].join('\n'),
    'loader.py': [
      'from kernels import convert_weights',
      '',
      '',
      'def load_layer(layer):',
      '    return convert_weights("marlin", layer["weights"], layer["scale"], input_dtype=None)'
    ].join('\n'),
    'export.py': [
      'from kernels import convert_weights, describe',
      '',
      '',
      'def export_layer(layer):',
      '    packed = convert_weights("marlin", layer["weights"], layer["scale"], input_dtype=None)',
      '    return describe("marlin", layer["bits"]), packed'
    ].join('\n'),
    'benchmark.py': [
      'from kernels import convert_weights',
      '',
      '',
      'def benchmark(layers):',
      '    return [convert_weights("marlin", x["weights"], x["scale"], input_dtype=None) for x in layers]'
    ].join('\n')
  };

  function over(tree, files) {
    var out = {}, k;
    for (k in tree) out[k] = tree[k];
    for (k in files) out[k] = files[k];
    return out;
  }
  function swap(text, from, to) { return text.split(from).join(to); }

  // branch a: the edits Session a makes in build()
  var A = over(BASE, {
    'kernels.py': swap(swap(BASE['kernels.py'], 'scale, input_dtype, group_size', 'scale, group_size'),
      '    if input_dtype == "int8":\n        packed = repack_int8(packed)\n', ''),
    'loader.py': swap(BASE['loader.py'], ', input_dtype=None)', ')'),
    'export.py': swap(BASE['export.py'], ', input_dtype=None)', ')'),
    'benchmark.py': swap(BASE['benchmark.py'], ', input_dtype=None)', ')')
  });

  // branch b: the edits Session b makes in build()
  var B_FILES = {
    'cpu.py': [
      'from kernels import convert_weights',
      '',
      'CPU_THREADS = 8',
      '',
      '',
      'def serve_on_cpu(layer):',
      '    return ' + CALL,
      '',
      '',
      'def cpu_supported(num_bits):',
      '    return num_bits in (4, 8)',
      '',
      '',
      'def cpu_label(name):',
      '    return f"CPU: {name}"'
    ].join('\n'),
    'width_log.py': [
      'from kernels import convert_weights, describe',
      '',
      '',
      'def log_width(layer):',
      '    packed = ' + CALL,
      '    return describe("cpu", layer["bits"]), len(packed["weights"])'
    ].join('\n'),
    'test_cpu.py': [
      'from kernels import convert_weights',
      '',
      '',
      'def test_cpu_conversion_keeps_every_weight():',
      '    layer = {"weights": [0.5, 1.0], "scale": 0.5}',
      '    assert len(' + CALL + '["weights"]) == 2'
    ].join('\n'),
    'warmup.py': [
      'from width_log import log_width',
      '',
      '',
      'def warm_up(layers):',
      '    return [log_width(x) for x in layers]'
    ].join('\n')
  };
  // resolve(): b updates its three callers
  var B_FIXED = {};
  Object.keys(B_FILES).forEach(function (f) { B_FIXED[f] = swap(B_FILES[f], ', input_dtype="bf16")', ')'); });

  // branch c, the control: one edit to describe() in kernels.py
  var C = over(BASE, { 'kernels.py': swap(BASE['kernels.py'], '{backend}: W', '{backend} W') });

  var ORDER = ['kernels.py', 'loader.py', 'export.py', 'benchmark.py', 'cpu.py', 'width_log.py', 'test_cpu.py', 'warmup.py'];

  // new-file line numbers of the calls Premise names, and the function each sits in
  var SITES = {
    'cpu.py': { line: 7, fn: 'serve_on_cpu', kind: 'stale' },
    'width_log.py': { line: 5, fn: 'log_width', kind: 'stale' },
    'test_cpu.py': { line: 6, fn: 'test_cpu_conversion_keeps_every_weight', kind: 'stale' },
    'warmup.py': { line: 5, fn: 'warm_up', kind: 'built' }
  };

  var TEXT = {
    prompts: {
      a: 'Remove 8-bit activation support from convert_weights(); nothing uses it.',
      b: 'Serve 8-bit weights on the CPU path and log the width each layer is served at.',
      c: 'Drop the colon from the load-time path name.'
    },
    commits: {
      a: 'convert_weights(): remove input_dtype and the 8-bit activation path',
      b: 'CPU path: serve 8-bit weights, log the width',
      c: 'describe: no colon',
      fix: 'stop passing input_dtype to convert_weights()'
    },
    // git's own words, from the same run
    mergeA: 'Updating 39f7238..74b998d\nFast-forward\n benchmark.py | 2 +-\n export.py    | 2 +-\n kernels.py   | 4 +---\n loader.py    | 2 +-\n 4 files changed, 4 insertions(+), 6 deletions(-)',
    mergeB: "Merge made by the 'ort' strategy.\n cpu.py       | 8 +++++++-\n test_cpu.py  | 6 ++++++\n warmup.py    | 5 +++++\n width_log.py | 6 ++++++\n 4 files changed, 24 insertions(+), 1 deletion(-)\n create mode 100644 test_cpu.py\n create mode 100644 warmup.py\n create mode 100644 width_log.py",
    mergeBFixed: 'Updating 74b998d..6b4fb6e\nFast-forward\n cpu.py       | 8 +++++++-\n test_cpu.py  | 6 ++++++\n warmup.py    | 5 +++++\n width_log.py | 6 ++++++\n 4 files changed, 24 insertions(+), 1 deletion(-)\n create mode 100644 test_cpu.py\n create mode 100644 warmup.py\n create mode 100644 width_log.py',
    testCmd: 'python -c "import test_cpu; test_cpu.test_cpu_conversion_keeps_every_weight()"',
    traceback: 'Traceback (most recent call last):\n  File "<string>", line 1, in <module>\n  File "test_cpu.py", line 6, in test_cpu_conversion_keeps_every_weight\n    assert len(' + CALL + '["weights"]) == 2\n               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^',
    error: "TypeError: convert_weights() got an unexpected keyword argument 'input_dtype'",
    // the Stop hook's text to agent b, as resolve() returns it
    brief: {
      lead: 'Premise: 3 edits on branch b rest on code that has since changed on main.',
      lead2: 'Git merges the two branches without a conflict, so no other check reports this.',
      what: ['kernels.py#convert_weights on main no longer takes ', 'input_dtype'],
      oldLabel: 'when the edits were written:',
      oldSig: 'def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):',
      newLabel: 'on main now:',
      newSig: 'def convert_weights(backend, weights, scale, group_size=GROUP_SIZE):',
      editsLabel: 'edits written against the old version:',
      builtLabel: 'Code on this branch that calls the edits above, and so depends on the old version too:',
      built: 'warmup.py (warm_up, through log_width)',
      close: 'The code listed above will be wrong once b merges into main. Bringing main into b (git merge main) and then updating those call sites resolves it.'
    },
    stale: 'written against the old version: convert_weights() on main no longer takes input_dtype',
    built: 'built on one of those: warm_up() \u2192 log_width() \u2192 old convert_weights()',
    fixed: 'fixed: updated for the new convert_weights()',
    safe: 'b is safe to merge into main: 3 stale edits fixed',
    fixedLine: 'Fixed: cpu.py, width_log.py, test_cpu.py updated for the new convert_weights()',
    willBreak: '3 edits on b will break when it merges into main, and 1 more edit is built on them'
  };

  /* ---------- line diff and a small Python tokenizer ---------- */

  function lines(text) { return text ? text.split('\n') : []; }

  // Longest-common-subsequence line diff. Rows: {t: ' ' | '+' | '-', o, n, text}
  function diff(oldText, newText) {
    var x = lines(oldText), y = lines(newText), i, j, L = [];
    for (i = x.length; i >= 0; i--) {
      L[i] = [];
      for (j = y.length; j >= 0; j--) {
        L[i][j] = i === x.length || j === y.length ? 0
          : x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
      }
    }
    var rows = [];
    i = j = 0;
    while (i < x.length || j < y.length) {
      if (i < x.length && j < y.length && x[i] === y[j]) { rows.push({ t: ' ', o: i + 1, n: j + 1, text: x[i] }); i++; j++; }
      else if (i < x.length && (j === y.length || L[i + 1][j] >= L[i][j + 1])) { rows.push({ t: '-', o: i + 1, text: x[i] }); i++; }
      else { rows.push({ t: '+', n: j + 1, text: y[j] }); j++; }
    }
    return rows;
  }

  var TOKEN = /("""[^]*?"""|f?"(?:\\.|[^"\\])*"|f?'(?:\\.|[^'\\])*')|(#.*)|\b(def|return|from|import|if|for|in|assert|None)\b|\b(\d+)\b|([A-Za-z_]\w*)(?=\()/g;

  // [[class, text], ...]; class is '' for plain text
  function tokens(src) {
    var out = [], last = 0, m;
    TOKEN.lastIndex = 0;
    while ((m = TOKEN.exec(src))) {
      if (m.index > last) out.push(['', src.slice(last, m.index)]);
      out.push([m[1] ? (m[1].slice(0, 3) === '"""' ? 'doc' : 'str') : m[2] ? 'doc' : m[3] ? 'kw' : m[4] ? 'num' : 'fn', m[0]]);
      last = TOKEN.lastIndex;
    }
    if (last < src.length) out.push(['', src.slice(last)]);
    return out;
  }

  /* ---------- state ---------- */

  function fresh(premise) {
    return { branch: 'a', tab: 'changes', file: null, commit: null, premise: !!premise, mergedA: false, mergedB: false,
      told: false, fixed: false, tests: null, seenB: false, panel: 'intro', jump: null };
  }

  function mainTree(s) {
    var t = s.mergedA ? A : BASE;
    return s.mergedB ? over(t, s.fixed ? B_FIXED : B_FILES) : t;
  }

  function commits(s) {
    var list = [
      { id: 'base', br: 'main', msg: 'base', old: {}, now: BASE },
      { id: 'a', br: 'a', msg: TEXT.commits.a, old: BASE, now: A },
      { id: 'b', br: 'b', msg: TEXT.commits.b, old: BASE, now: over(BASE, B_FILES) },
      { id: 'c', br: 'c', msg: TEXT.commits.c, old: BASE, now: C }
    ];
    if (s.fixed) {
      list.push({ id: 'mb', br: 'b', msg: "Merge branch 'main' into b", merge: true, old: {}, now: {} });
      list.push({ id: 'fix', br: 'b', msg: TEXT.commits.fix, old: over(A, B_FILES), now: over(A, B_FIXED) });
    } else if (s.mergedB) {
      list.push({ id: 'mm', br: 'main', msg: "Merge branch 'b'", merge: true, old: {}, now: {} });
    }
    return list;
  }

  // which commit each branch name points at
  function tips(s) {
    return { main: s.mergedB ? (s.fixed ? 'fix' : 'mm') : s.mergedA ? 'a' : 'base', a: 'a', b: s.fixed ? 'fix' : 'b', c: 'c' };
  }

  function view(s) {
    if (s.tab === 'history') {
      var c = commits(s).filter(function (x) { return x.id === s.commit; })[0];
      return { old: c.old, now: c.now, sub: 'in commit \u201c' + c.msg + '\u201d', merge: c.merge };
    }
    if (s.branch === 'a') return { old: BASE, now: A, sub: 'a, compared with the commit it forked from' };
    if (s.branch === 'c') return { old: BASE, now: C, sub: 'c, compared with the commit it forked from' };
    if (s.branch === 'b') {
      return s.fixed ? { old: A, now: over(A, B_FIXED), sub: 'b, compared with main' }
        : { old: BASE, now: over(BASE, B_FILES), sub: 'b, compared with the commit it forked from' };
    }
    return { old: BASE, now: mainTree(s), sub: 'main, since the branches forked' };
  }

  function changed(v) {
    return ORDER.filter(function (f) { return v.old[f] !== v.now[f]; });
  }

  // {line: {kind, note}} for the file as shown in the Changes tab
  function flags(s, file) {
    var out = {}, site = SITES[file];
    if (s.tab !== 'changes' || !site) return out;
    if (s.branch === 'b' && s.fixed && site.kind === 'stale') out[site.line] = { kind: 'fixed', note: TEXT.fixed };
    else if (s.branch === 'b' && s.premise && s.told && !s.fixed) out[site.line] = { kind: site.kind, note: TEXT[site.kind] };
    else if (s.branch === 'main' && s.tests === 'fail' && file === 'test_cpu.py') out[site.line] = { kind: 'error', note: TEXT.error };
    return out;
  }

  function primary(s) {
    if (s.branch === 'main') return { label: 'Run the test' };
    if (s.branch === 'c') return { label: 'c stays unmerged', off: true };
    if (s.branch === 'a') return s.mergedA ? { label: 'a is on main', off: true } : { label: 'Merge a into main' };
    if (s.mergedB) return { label: 'b is on main', off: true };
    if (s.premise && s.mergedA && !s.told) return { label: 'End b\u2019s turn' };
    if (s.premise && s.told && !s.fixed) return { label: 'Apply the fix' };
    return { label: 'Merge b into main' };
  }

  // [text, key of the control to point at]
  function hint(s) {
    if (s.tests === 'pass') return ['Both branches are on main and the test passes. Start over to play it again.', 'reset'];
    if (s.tests === 'fail') return ['Git reported no conflict and main is broken. Turn on Premise to replay the same steps.', 'premise'];
    if (s.mergedB) return s.branch === 'main' ? ['Run the test on the merged code.', 'act'] : ['Both branches are on main. Switch to main and run the test.', 'br-main'];
    if (!s.mergedA) {
      if (!s.seenB) return ['Agent a removed a parameter. Read the diff, then switch to branch b to see what agent b wrote at the same time.', 'br-b'];
      return s.branch === 'a' ? ['Merge a into main.', 'act'] : ['Open b\u2019s files, then switch back to branch a and merge it into main.', 'br-a'];
    }
    if (s.branch !== 'b') return ['a is on main. Switch to branch b.', 'br-b'];
    if (s.premise && !s.told) return ['End b\u2019s turn. That is when Premise speaks.', 'act'];
    if (s.premise && !s.fixed) return ['Three call sites are flagged. Click a flagged file to see its line, then apply the fix.', 'act'];
    return ['Merge b into main.', 'act'];
  }

  /* ---------- rendering ---------- */

  function h(tag, attrs, kids) {
    var e = document.createElement(tag), k;
    for (k in attrs) {
      if (attrs[k] === false || attrs[k] == null) continue;
      if (k === 'text') e.textContent = attrs[k]; else e.setAttribute(k, attrs[k] === true ? '' : attrs[k]);
    }
    (kids || []).forEach(function (c) { if (c) e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return e;
  }

  var EMPH = /(input_dtype(?:="[^"]*"|=\w+)?)/;

  function code(text, emph) {
    var out = h('span', { class: 'pd-code' });
    (emph ? text.split(EMPH) : [text]).forEach(function (part, i) {
      var into = i % 2 ? h('mark') : out;
      tokens(part).forEach(function (t) { into.appendChild(t[0] ? h('span', { class: 'pd-t-' + t[0], text: t[1] }) : document.createTextNode(t[1])); });
      if (i % 2) out.appendChild(into);
    });
    return out;
  }

  var MARK = { stale: '\u2717', built: '\u25B2', fixed: '\u2713', error: '\u2717' };
  var LANE = { main: 0, a: 1, b: 2, c: 3 };

  // diff rows as DOM; fl is {new line number: {kind, note}}; notes adds a line of explanation under a flagged row
  function lineRows(rows, fl, notes) {
    var body = [];
    rows.forEach(function (r) {
      var flag = r.t !== '-' && fl[r.n];
      body.push(h('div', { class: 'pd-row pd-' + (r.t === '+' ? 'add' : r.t === '-' ? 'del' : 'ctx') + (flag ? ' pd-flag pd-is-' + flag.kind : ''), 'data-n': r.n }, [
        h('span', { class: 'pd-gut' }, [h('span', { class: 'pd-ln', text: r.o || '' }), h('span', { class: 'pd-ln', text: r.n || '' }),
          h('span', { class: 'pd-sign', text: r.t === '-' ? '−' : r.t })]),
        code(r.text, r.t === '-' || (flag && flag.kind !== 'fixed'))
      ]));
      if (flag && notes) body.push(h('div', { class: 'pd-ann pd-is-' + flag.kind }, [h('span', {}, [h('b', { text: MARK[flag.kind] }), flag.note])]));
    });
    return body;
  }

  // the rows `want` picks, with up to `before` and `after` rows of context, blank edges trimmed
  function hunk(rows, want, before, after) {
    var hit = [];
    rows.forEach(function (r, i) { if (want(r)) hit.push(i); });
    var out = rows.filter(function (r, i) { return hit.some(function (j) { return i - j <= after && j - i <= before; }); });
    while (out.length && !out[0].text) out.shift();
    while (out.length && !out[out.length - 1].text) out.pop();
    return out;
  }

  function arrows(root) {
    root.addEventListener('keydown', function (e) {
      var step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1, Home: 'first', End: 'last' }[e.key];
      var group = step && e.target.closest && e.target.closest('[data-arrows]');
      if (!group || e.target.tagName !== 'BUTTON') return;
      var items = Array.prototype.slice.call(group.querySelectorAll('button')), i = items.indexOf(e.target);
      var to = step === 'first' ? 0 : step === 'last' ? items.length - 1 : (i + step + items.length) % items.length;
      e.preventDefault();
      items[to].focus();
      if (group.getAttribute('data-arrows') === 'select') items[to].click();
    });
  }

  /* ---------- compact mode: the same race as a five-step walkthrough ---------- */

  var STEPS = ['A’s change', 'B’s callers', 'Merge', 'Main breaks', 'With Premise'];
  var CALLERS = ['cpu.py', 'width_log.py', 'test_cpu.py'];

  function compact(root) {
    var step = 0, sub = 0; // sub, on the last step: 0 told, 1 fixed, 2 merged and tested
    var win = h('div', { class: 'pd-win pd-compact' });
    var live = h('div', { class: 'pd-live', role: 'status', 'aria-live': 'polite' });
    root.textContent = '';
    root.appendChild(win);
    root.appendChild(h('p', { class: 'pd-note' }, ['A simulation of the example ', h('code', { text: 'premise demo' }), ' builds; nothing runs on your machine.']));
    root.appendChild(live);

    function isChange(r) { return r.t !== ' '; }
    function part(file, where, rows, fl) {
      return h('div', { class: 'pd-hunk' }, [
        h('div', { class: 'pd-hname' }, [h('strong', { text: file }), h('span', { text: where })]),
        h('div', { class: 'pd-diff', tabindex: '0', role: 'region', 'aria-label': file + ', ' + where }, [h('div', { class: 'pd-lines' }, lineRows(rows, fl || {}, false))])]);
    }
    function kernels(where, sigOnly) {
      var rows = diff(BASE['kernels.py'], A['kernels.py']);
      return part('kernels.py', where, sigOnly ? hunk(rows, function (r) { return isChange(r) && /^def /.test(r.text); }, 0, 0) : hunk(rows, isChange, 2, 2));
    }
    function caller(f, where, kind) {
      var fl = {};
      if (kind) fl[SITES[f].line] = { kind: kind };
      return part(f, where, hunk(diff(BASE[f], B_FILES[f]), function (r) { return r.n === SITES[f].line; }, f === 'test_cpu.py' && step < 4 ? 2 : 1, step === 1 ? 1 : 0), fl);
    }
    function head(cls, mark, title) { return h('h3', { class: 'pd-phead ' + cls }, [h('b', { 'aria-hidden': 'true', text: mark }), title]); }
    function term(text, err) { return h('pre', { class: 'pd-term' }, [text, err ? h('span', { class: 'pd-err', text: err }) : null]); }

    // [code hunks, message, label of the primary button]
    function scene() {
      var b = TEXT.brief;
      if (step === 0) return [[kernels('on branch a')],
        [head('pd-lane-a', '•', 'Agent a was asked'), h('blockquote', { text: '“' + TEXT.prompts.a + '”' })], 'Next: see what B wrote'];
      if (step === 1) return [CALLERS.map(function (f) { return caller(f, 'on branch b'); }),
        [head('pd-lane-b', '•', 'Agent b was asked'), h('blockquote', { text: '“' + TEXT.prompts.b + '”' }),
          h('p', { text: 'Three new callers, in files a never touched. warmup.py adds warm_up(), which calls log_width().' })], 'Merge both'];
      if (step === 2) return [[kernels('on main', true), caller('test_cpu.py', 'on main')],
        [head('pd-ok', '✓', 'Merged a and b into main. No conflicts.'),
          term('$ git merge --no-edit a\nFast-forward\n 4 files changed, 4 insertions(+), 6 deletions(-)\n$ git merge --no-edit b\nMerge made by the \'ort\' strategy.\n 4 files changed, 24 insertions(+), 1 deletion(-)')], 'Run the test'];
      if (step === 3) return [[caller('test_cpu.py', 'on main', 'error')],
        [head('pd-bad', '✗', 'main is broken'), term('$ ' + TEXT.testCmd + '\n', TEXT.error)], 'Replay with Premise'];
      if (sub === 0) {
        return [CALLERS.map(function (f) { return caller(f, 'on branch b', 'stale'); }), [
          head('pd-bad', '!', 'Premise told agent b when its turn ended'),
          h('p', { class: 'pd-lead' }, [h('strong', { text: b.lead })]),
          h('div', { class: 'pd-sigs' }, [
            h('div', { class: 'pd-sig pd-was' }, [h('span', { text: b.oldLabel }), code(b.oldSig, true)]),
            h('div', { class: 'pd-sig pd-now' }, [h('span', { text: b.newLabel }), code(b.newSig)])]),
          h('p', { class: 'pd-what', text: CALLERS.map(function (f) { return f + ' (' + SITES[f].fn + ')'; }).join('   ') }),
          h('details', {}, [h('summary', { text: 'Show full briefing' }), h('pre', { class: 'pd-term', text: [b.lead, b.lead2, '', b.what[0] + '`' + b.what[1] + '`',
            '  ' + b.oldLabel + ' ' + b.oldSig, '  ' + b.newLabel + '                 ' + b.newSig, '  ' + b.editsLabel]
            .concat(CALLERS.map(function (f) { return '    ' + f + ' (' + SITES[f].fn + ')'; }), ['', b.builtLabel, '    ' + b.built, '', b.close]).join('\n') })])
        ], 'Apply the fix'];
      }
      var fixed = CALLERS.map(function (f) { return part(f, sub === 1 ? 'on branch b' : 'on main', hunk(diff(B_FILES[f], B_FIXED[f]), isChange, 0, 0)); });
      if (sub === 1) return [fixed, [head('pd-ok', '✓', TEXT.safe), h('p', { text: TEXT.fixedLine + '.' })], 'Merge b and run the test'];
      return [fixed, [head('pd-ok', '✓', 'The test passes on main'), term('$ ' + TEXT.testCmd + '\nexit status 0')], null];
    }

    function render() {
      var sc = scene(), active = document.activeElement, key = active && root.contains(active) && active.getAttribute('data-k');
      win.textContent = '';
      win.appendChild(h('header', { class: 'pd-bar' }, [
        h('span', { class: 'pd-dots', 'aria-hidden': 'true' }, [h('i'), h('i'), h('i')]),
        h('ol', { class: 'pd-steps', 'aria-label': 'Steps', 'data-arrows': 'move' }, STEPS.map(function (name, i) {
          return h('li', {}, [h('button', { type: 'button', class: 'pd-step' + (i < step ? ' pd-done' : ''), 'data-k': 's' + i, 'data-act': 'step', 'data-arg': i,
            'aria-current': i === step ? 'step' : null }, [h('i', { 'aria-hidden': 'true', text: String(i + 1) }), name])]);
        }))]));
      win.appendChild(h('div', { class: 'pd-hunks pd-in' }, sc[0]));
      win.appendChild(h('div', { class: 'pd-foot' }, [
        h('section', { class: 'pd-say pd-in', 'aria-label': 'Message' }, sc[1]),
        sc[2] ? h('button', { type: 'button', class: 'pd-primary', 'data-k': 'act', 'data-act': 'next' }, [sc[2]])
          : h('button', { type: 'button', class: 'pd-link', 'data-k': 'act', 'data-act': 'step', 'data-arg': '0' }, ['Start over'])]));
      Array.prototype.forEach.call(win.querySelectorAll('.pd-diff'), function (box) { // narrow screens: bring the changed argument into view
        var mark = box.querySelector('mark');
        if (step > 2 && mark && mark.offsetLeft + mark.offsetWidth > box.clientWidth) box.scrollLeft = mark.offsetLeft + mark.offsetWidth - box.clientWidth + 16;
      });
      live.textContent = win.querySelector('.pd-phead').textContent.replace(/^./, '') + (win.querySelector('.pd-err') ? '. ' + TEXT.error : '');
      if (key) (win.querySelector('[data-k="' + key + '"]') || win.querySelector('[data-k="act"]')).focus();
    }

    root.addEventListener('click', function (e) {
      var t = e.target.closest ? e.target.closest('[data-act]') : null;
      if (!t || !root.contains(t)) return;
      if (t.getAttribute('data-act') === 'step') { step = +t.getAttribute('data-arg'); sub = 0; }
      else if (step < 4) step++; else sub++;
      render();
    });
    arrows(root);
    render();
    live.textContent = '';
  }

  // data-mode="compact" on the element opens the guided walkthrough; one quiet control switches to the full client and back
  function mount(root) {
    var guided = root.getAttribute('data-mode') === 'compact', box;
    var flip = h('button', { type: 'button', class: 'pd-link', 'data-k': 'mode' });
    function show() {
      if (box) root.removeChild(box);
      box = root.insertBefore(h('div'), root.firstChild);
      (guided ? compact : full)(box);
      flip.textContent = guided ? 'Open the full client' : 'Back to the guided walkthrough';
    }
    flip.addEventListener('click', function () { guided = !guided; show(); });
    root.textContent = '';
    root.appendChild(h('p', { class: 'pd-mode' }, [flip]));
    show();
  }

  function full(root) {
    var s = fresh(false), lastDiff = '', lastPanel = '';
    var win = h('div', { class: 'pd-win' });
    var live = h('div', { class: 'pd-live', role: 'status', 'aria-live': 'polite' });
    root.textContent = '';
    root.appendChild(win);
    root.appendChild(h('p', { class: 'pd-note' }, ['A simulation of the example ', h('code', { text: 'premise demo' }), ' builds; nothing runs on your machine.']));
    root.appendChild(live);

    function say(text) { live.textContent = text; }

    function btn(key, act, arg, attrs, kids) {
      return h('button', over({ type: 'button', 'data-k': key, 'data-act': act, 'data-arg': arg }, attrs), kids);
    }

    function toolbar() {
      var p = primary(s), tip = hint(s)[1];
      function next(key) { return tip === key ? ' pd-next' : ''; }
      return h('header', { class: 'pd-bar' }, [
        h('span', { class: 'pd-dots', 'aria-hidden': 'true' }, [h('i'), h('i'), h('i')]),
        h('span', { class: 'pd-repo' }, [h('span', { text: 'premise-demo' }), h('b', { text: 'repo' })]),
        h('div', { class: 'pd-branches', role: 'group', 'aria-label': 'Current branch', 'data-arrows': 'move' },
          ['main', 'a', 'b', 'c'].map(function (b) {
            return btn('br-' + b, 'branch', b, { class: 'pd-branch pd-lane-' + b + next('br-' + b), 'aria-pressed': String(s.branch === b),
              title: b === 'main' ? 'main' : 'Branch ' + b + (b === 'c' ? ' (control)' : ', agent ' + b) }, [h('i', { 'aria-hidden': 'true' }), b]);
          })),
        h('span', { class: 'pd-space' }),
        btn('premise', 'premise', '', { class: 'pd-switch' + next('premise'), role: 'switch', 'aria-checked': String(s.premise) },
          [h('i', { 'aria-hidden': 'true' }), 'Premise']),
        btn('act', 'primary', '', { class: 'pd-primary' + next('act'), 'aria-disabled': p.off ? 'true' : null }, [p.label]),
        btn('reset', 'reset', '', { class: 'pd-ghost' + next('reset') }, ['Start over'])
      ]);
    }

    function sidebar(v, files) {
      var list;
      if (s.tab === 'changes') {
        list = files.length ? h('ul', { class: 'pd-files', 'data-arrows': 'move' }, files.map(function (f) {
          var rows = diff(v.old[f], v.now[f]), add = 0, del = 0, fl = flags(s, f), kind = null, k;
          rows.forEach(function (r) { if (r.t === '+') add++; if (r.t === '-') del++; });
          for (k in fl) kind = fl[k].kind;
          return h('li', {}, [btn('f-' + f, 'file', f, { class: 'pd-file' + (kind ? ' pd-is-' + kind : ''), 'aria-current': f === s.file ? 'true' : null }, [
            h('span', { class: 'pd-badge', text: v.old[f] == null ? 'A' : 'M', title: v.old[f] == null ? 'New file' : 'Modified' }),
            h('span', { class: 'pd-fname', text: f }),
            kind ? h('span', { class: 'pd-flagmark', text: MARK[kind], title: fl[k].note }) : null,
            h('span', { class: 'pd-count' }, [h('ins', { text: '+' + add }), del ? h('del', { text: '\u2212' + del }) : null])
          ])]);
        })) : h('p', { class: 'pd-none', text: 'No changes on main yet.' });
      } else {
        var at = tips(s);
        list = h('ol', { class: 'pd-commits', 'data-arrows': 'move' }, commits(s).slice().reverse().map(function (c) {
          var refs = Object.keys(at).filter(function (b) { return at[b] === c.id; });
          return h('li', {}, [btn('c-' + c.id, 'commit', c.id, { class: 'pd-commit pd-lane-' + c.br, 'aria-current': c.id === s.commit ? 'true' : null }, [
            h('span', { class: 'pd-node', style: '--lane:' + LANE[c.br], 'aria-hidden': 'true' }, [h('i')]),
            h('span', { class: 'pd-msg' }, [h('span', { text: c.msg }),
              h('span', { class: 'pd-refs' }, refs.map(function (b) { return h('em', { class: 'pd-lane-' + b, text: b }); }))])
          ])]);
        }));
      }
      var notes = [];
      if (s.branch === 'a') notes.push(s.mergedA ? ['ok', 'Merged into main, no conflicts'] : ['', '4 files changed, not merged']);
      if (s.branch === 'b') {
        notes.push(s.mergedB ? ['ok', 'Merged into main, no conflicts'] : ['', '4 files changed, not merged']);
        if (s.fixed) notes.push(['ok', TEXT.safe]);
        else if (s.premise && s.told) notes.push(['bad', TEXT.willBreak]);
      }
      if (s.branch === 'c') notes.push(['', 'Control branch, never flagged']);
      if (s.branch === 'main') {
        notes.push(['', s.mergedB ? 'a and b are merged into main' : s.mergedA ? 'a is merged into main' : 'Nothing merged yet']);
        if (s.tests) notes.push(s.tests === 'pass' ? ['ok', 'The test passes'] : ['bad', 'The test fails: TypeError']);
      }
      if (s.premise && !(s.branch === 'b' && (s.told || s.fixed))) notes.push(['', 'Premise is recording edits']);
      return h('aside', { class: 'pd-side' }, [
        h('div', { class: 'pd-tabs', role: 'tablist', 'aria-label': 'Sidebar', 'data-arrows': 'select' }, ['changes', 'history'].map(function (t) {
          return btn('t-' + t, 'tab', t, { class: 'pd-tab', role: 'tab', id: 'pd-tab-' + t, 'aria-selected': String(s.tab === t), 'aria-controls': 'pd-list',
            tabindex: s.tab === t ? '0' : '-1' }, [t === 'changes' ? 'Changes' : 'History', t === 'changes' ? h('span', { class: 'pd-pill', text: String(s.tab === 'changes' ? files.length : changed(view(over(s, { tab: 'changes' }))).length) }) : null]);
        })),
        h('div', { class: 'pd-list', id: 'pd-list', role: 'tabpanel', 'aria-labelledby': 'pd-tab-' + s.tab }, [list]),
        h('ul', { class: 'pd-status' }, [h('li', { class: 'pd-on pd-lane-' + s.branch }, [h('i', { 'aria-hidden': 'true' }), 'On ', h('b', { text: s.branch })])]
          .concat(notes.map(function (n) { return h('li', { class: n[0] ? 'pd-' + n[0] : null, text: n[1] }); })))
      ]);
    }

    function diffPane(v, files) {
      if (!files.length) {
        return h('div', { class: 'pd-diffwrap' }, [h('div', { class: 'pd-empty' }, [
          h('strong', { text: v.merge ? 'A merge commit' : 'Nothing is merged into main yet' }),
          h('span', { text: v.merge ? 'Git joined the two histories and reported no conflicts.' : 'Both agents are still working on their own branches.' })])]);
      }
      var f = s.file, rows = diff(v.old[f], v.now[f]), add = 0, del = 0, body = lineRows(rows, flags(s, f), true);
      rows.forEach(function (r) { if (r.t === '+') add++; if (r.t === '-') del++; });
      return h('div', { class: 'pd-diffwrap' }, [
        h('div', { class: 'pd-filehead' }, [h('strong', { text: f }), h('span', { class: 'pd-sub', text: v.sub }),
          h('span', { class: 'pd-count' }, [h('ins', { text: '+' + add }), del ? h('del', { text: '\u2212' + del }) : null])]),
        h('div', { class: 'pd-diff', tabindex: '0', role: 'region', 'aria-label': 'Diff of ' + f }, [h('div', { class: 'pd-lines' }, body)])
      ]);
    }

    function term(cmd, out, err) {
      return h('pre', { class: 'pd-term' }, [cmd ? h('span', { class: 'pd-cmd', text: '$ ' + cmd + '\n' }) : null, out || null, err ? h('span', { class: 'pd-err', text: err }) : null]);
    }

    function panel() {
      var b = TEXT.brief, k = s.panel;
      function head(cls, mark, title) { return h('h3', { class: 'pd-phead ' + cls }, [h('b', { 'aria-hidden': 'true', text: mark }), title]); }
      if (k === 'brief') {
        return [
          h('div', { class: 'pd-headrow' }, [head('pd-bad', '!', 'Premise told agent b when its turn ended'),
            btn('fix', 'primary', '', { class: 'pd-primary' }, ['Apply the fix'])]),
          h('div', { class: 'pd-brief' }, [
            h('div', {}, [
              h('p', { class: 'pd-lead' }, [h('strong', { text: b.lead }), ' ' + b.lead2]),
              h('p', { class: 'pd-what' }, [b.what[0], h('code', { text: b.what[1] })]),
              h('div', { class: 'pd-sigs' }, [
                h('div', { class: 'pd-sig pd-was' }, [h('span', { text: b.oldLabel }), code(b.oldSig, true)]),
                h('div', { class: 'pd-sig pd-now' }, [h('span', { text: b.newLabel }), code(b.newSig)])])]),
            h('div', {}, [
              h('p', { class: 'pd-label', text: b.editsLabel }),
              h('ul', { class: 'pd-sites' }, ['cpu.py', 'width_log.py', 'test_cpu.py'].map(function (f) {
                return h('li', {}, [btn('j-' + f, 'jump', f, { class: 'pd-site pd-is-stale' }, [h('b', { text: MARK.stale }), f + ' (' + SITES[f].fn + ')'])]);
              })),
              h('p', { class: 'pd-label', text: b.builtLabel }),
              h('ul', { class: 'pd-sites' }, [h('li', {}, [btn('j-warmup.py', 'jump', 'warmup.py', { class: 'pd-site pd-is-built' }, [h('b', { text: MARK.built }), b.built])])]),
              h('p', { class: 'pd-close', text: b.close })])
          ])];
      }
      if (k === 'fixed') {
        return [head('pd-ok', '\u2713', TEXT.safe), h('p', { text: 'Agent b merged main into its branch and updated its callers. ' + TEXT.fixedLine + '.' }),
          term('git log --format="%h %s" -2', "6b4fb6e " + TEXT.commits.fix + "\nafe116e Merge branch 'main' into b")];
      }
      if (k === 'mergeA' || k === 'mergeB') {
        var which = k === 'mergeA' ? 'a' : 'b';
        return [head('pd-ok', '\u2713', 'Merged ' + which + ' into main. No conflicts.'),
          term('git merge --no-edit ' + which, k === 'mergeA' ? TEXT.mergeA : s.fixed ? TEXT.mergeBFixed : TEXT.mergeB),
          k === 'mergeB' && !s.fixed ? h('p', { class: 'pd-quiet', text: 'The two branches changed different files, so git has nothing to object to.' }) : null];
      }
      if (k === 'order') return [head('', '\u2022', 'a merges first in this example'), h('p', { text: 'In this example, agent a\u2019s change reaches main before b merges. Switch to branch a and merge it, then come back.' })];
      if (k === 'notest') return [head('', '\u2022', 'No test on main yet'), h('p', {}, [h('code', { text: 'test_cpu.py' }), ' was written by agent b. It arrives on main when b merges.'])];
      if (k === 'test') {
        return s.tests === 'pass'
          ? [head('pd-ok', '\u2713', 'The test passes on main'), term(TEXT.testCmd, 'exit status 0'),
            h('p', { class: 'pd-quiet', text: 'b was told before it merged, so the callers already match the new convert_weights().' })]
          : [head('pd-bad', '\u2717', 'main is broken'), term(TEXT.testCmd, TEXT.traceback + '\n', TEXT.error),
            h('p', { class: 'pd-quiet', text: 'Both merges were clean. Agent a removed input_dtype; agent b\u2019s new callers still pass it.' })];
      }
      if (k === 'rewind') {
        return [head('', '\u21BA', s.premise ? 'Back at the fork, with Premise on' : 'Back at the fork, without Premise'),
          h('p', { text: s.premise ? 'Same two agents, same edits. This time a hook records what each edit rests on, and tells an agent at the end of its turn if that code has changed on main.'
            : 'Same two agents, same edits, and nothing watching what they rest on.' })];
      }
      if (s.branch === 'main') {
        return [head('', '\u2022', 'main'), h('p', { text: 'Where both branches land. ' + (s.mergedB ? 'a and b are merged; git reported no conflict for either.' : s.mergedA ? 'a is merged. b is still open.' : 'Nothing has merged yet.') })];
      }
      var about = {
        a: 'It removed the input_dtype parameter from convert_weights() and updated the three callers that existed.',
        b: 'Forked from the same base as a, it added three callers that still pass input_dtype, in files a never touched, plus one function that calls one of those callers.',
        c: 'A control: it edits a different function in the same file as convert_weights(), and is never flagged.'
      };
      return [head('pd-lane-' + s.branch, '\u2022', 'Agent ' + s.branch + ' was asked'),
        h('blockquote', { text: '\u201c' + TEXT.prompts[s.branch] + '\u201d' }), h('p', { text: about[s.branch] })];
    }

    function render() {
      var v = view(s), files = changed(v);
      if (files.indexOf(s.file) < 0) s.file = files[0] || null;
      var active = document.activeElement, key = active && root.contains(active) && active.getAttribute('data-k');
      var tip = hint(s);
      var diffKey = s.tab + s.branch + s.commit + s.file + s.fixed, panelKey = s.panel + s.branch + s.premise;
      var pane = h('section', { class: 'pd-panel' + (panelKey !== lastPanel ? ' pd-in' : ''), 'aria-label': 'Messages' }, panel());
      var dp = diffPane(v, files);
      if (diffKey !== lastDiff) dp.className += ' pd-in';
      lastDiff = diffKey; lastPanel = panelKey;
      win.textContent = '';
      win.appendChild(toolbar());
      win.appendChild(h('p', { class: 'pd-hint' }, [h('b', { text: 'Next' }), h('span', { text: tip[0] })]));
      win.appendChild(h('div', { class: 'pd-body' }, [sidebar(v, files), h('div', { class: 'pd-main' }, [dp, pane])]));
      // bring the flagged line (or, failing that, the first changed line) into view
      var box = win.querySelector('.pd-diff'), row = box && box.querySelector(s.jump ? '.pd-row[data-n="' + s.jump + '"]' : '.pd-add, .pd-del');
      if (row && (s.jump || row.offsetTop > box.clientHeight - 66)) box.scrollTop = Math.max(0, row.offsetTop - box.clientHeight / 2 + row.offsetHeight);
      if (row && s.jump) {
        var mark = row.querySelector('mark'); // on a narrow screen the stale argument sits off to the right
        if (mark && mark.offsetLeft + mark.offsetWidth > box.clientWidth) box.scrollLeft = mark.offsetLeft + mark.offsetWidth - box.clientWidth + 16;
        row.classList.add('pd-flash');
      }
      s.jump = null;
      var cur = win.querySelector('.pd-files [aria-current]'), strip = cur && cur.closest('.pd-files');
      if (strip && strip.scrollWidth > strip.clientWidth) strip.scrollLeft = cur.offsetLeft - strip.offsetLeft - 8;
      if (key) (win.querySelector('[data-k="' + key + '"]') || win.querySelector('[data-k="act"]')).focus();
    }

    var acts = {
      branch: function (b) {
        s.branch = b; s.tab = 'changes'; s.file = null;
        if (b === 'b') s.seenB = true;
        s.panel = b === 'b' && s.premise && s.told && !s.fixed ? 'brief' : 'intro';
        say('On branch ' + b);
      },
      tab: function (t) { s.tab = t; s.file = null; if (t === 'history') s.commit = tips(s)[s.branch]; },
      file: function (f) { s.file = f; var site = flags(s, f); for (var n in site) s.jump = n; },
      commit: function (id) { s.commit = id; s.file = null; },
      jump: function (f) { s.tab = 'changes'; s.file = f; s.jump = SITES[f].line; say(f + ', line ' + SITES[f].line); },
      premise: function () {
        var moved = s.mergedA || s.told;
        s = over(fresh(!s.premise), moved ? {} : { branch: s.branch, seenB: s.seenB, file: s.file });
        if (moved) s.panel = 'rewind';
        say('Premise ' + (s.premise ? 'on' : 'off') + (moved ? '. Back at the fork.' : ''));
      },
      reset: function () { s = fresh(false); say('Started over'); },
      primary: function () {
        if (s.branch === 'a' && !s.mergedA) { s.mergedA = true; s.panel = 'mergeA'; say('Merged a into main. No conflicts.'); }
        else if (s.branch === 'main') {
          if (!s.mergedB) { s.panel = 'notest'; say('No test on main yet.'); return; }
          s.tests = s.fixed ? 'pass' : 'fail'; s.panel = 'test'; s.tab = 'changes';
          if (s.tests === 'fail') { s.file = 'test_cpu.py'; s.jump = SITES['test_cpu.py'].line; }
          say(s.tests === 'pass' ? 'The test passes on main.' : 'main is broken. ' + TEXT.error);
        } else if (s.branch === 'b' && !s.mergedB) {
          s.tab = 'changes';
          if (!s.mergedA) { s.panel = 'order'; say('a merges first in this example.'); }
          else if (s.premise && !s.told) { s.told = true; s.panel = 'brief'; s.file = 'cpu.py'; s.jump = SITES['cpu.py'].line; say(TEXT.brief.lead); }
          else if (s.premise && !s.fixed) { s.fixed = true; s.panel = 'fixed'; s.jump = (SITES[s.file] || {}).line; say(TEXT.safe); }
          else { s.mergedB = true; s.panel = 'mergeB'; say('Merged b into main. No conflicts.'); }
        }
      }
    };

    root.addEventListener('click', function (e) {
      var t = e.target.closest ? e.target.closest('[data-act]') : null;
      if (!t || !root.contains(t) || t.getAttribute('aria-disabled') === 'true') return;
      acts[t.getAttribute('data-act')](t.getAttribute('data-arg'));
      render();
    });

    arrows(root); // arrow keys move through tabs, branches, files and commits
    render();
  }

  var api = { data: { BASE: BASE, A: A, B_FILES: B_FILES, B_FIXED: B_FIXED, C: C, SITES: SITES, TEXT: TEXT }, diff: diff, tokens: tokens, mount: mount };
  (typeof window !== 'undefined' ? window : globalThis).PremiseDemo = api;
  if (typeof document !== 'undefined') {
    var start = function () { var el = document.getElementById('premise-demo'); if (el) mount(el); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  }
})();
