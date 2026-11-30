// Syntax colour for code blocks, with no library: a small regular-expression tokenizer per language.
//   <script src="hl.js" defer></script>; elements with data-lang="cypher" (etc.) are coloured on load, and
//   hl.all(root) or hl.block(element) colours blocks added later (docs.html after it renders docs.md).
// A block's language is its class="language-x" (the Markdown fence tag); an untagged block is coloured only when its
// form is unmistakable (see detect), otherwise it is left as it is. Colouring wraps runs of the text in spans and never
// changes a character: if the tokens do not add back up to the text exactly, that text is left plain.
// Languages: cypher, sql, bash (sh, shell), console ("$ " lines are commands, the rest output), json, yaml, python.
// "text" (or any other name) means: leave it plain.
// Token classes and colours are in site.css ("syntax colour"): hl-k keyword, hl-s string, hl-n number, hl-c comment,
// hl-f function or command, hl-l label, hl-p property, parameter or flag, hl-o operator, hl-r relationship type.
// The Cypher rules follow graph.js's tint() (labels in full text colour, each relationship type in its colour from the
// graph page's --rel-* tokens) and the Python rules are a small tokenizer of its own; the Cypher rules are copied here, not shared, so the
// graph page is unchanged.
(function () {
  var REL = ['ASKED', 'MADE', 'READ', 'WROTE', 'REPLACED', 'RESTS_ON', 'CALLS', 'HAS_VERSION', 'HAS', 'FLAGGED', 'BREAKS', 'WARNED'];

  // run(src, re, kind) -> [[class, text], ...]: the text re matches gets kind(match); the rest is plain ('')
  function run(src, re, kind) {
    var out = [], at = 0, m;
    re.lastIndex = 0;
    while ((m = re.exec(src))) {
      if (!m[0]) { re.lastIndex++; continue; }
      if (m.index > at) out.push(['', src.slice(at, m.index)]);
      var k = kind(m);
      if (typeof k === 'string') out.push([k, m[0]]); else out = out.concat(k);   // a list: tokens of an inner language
      at = m.index + m[0].length;
    }
    if (at < src.length) out.push(['', src.slice(at)]);
    return out;
  }
  var pick = function (m, names) { for (var i = 1; i < m.length; i++) if (m[i] !== undefined) return names[i - 1]; return ''; };

  var CY = /(\/\/.*)|('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*")|(\$\w+)|((?<=[:|]\s*)[A-Z][A-Z0-9_]+\b(?![a-z]))|((?<=:\s*)[A-Z]\w*)|\b(MATCH|OPTIONAL|WHERE|RETURN|ORDER|BY|WITH|AS|IN|IS|NOT|NULL|AND|OR|XOR|DISTINCT|EXISTS|LIMIT|SKIP|DESC|ASC|CREATE|MERGE|SET|DELETE|DETACH|REMOVE|UNWIND|CALL|YIELD|CASE|WHEN|THEN|ELSE|END|UNION|ALL|STARTS|ENDS|CONTAINS|TRUE|FALSE)\b|(\b[A-Za-z_]\w*(?=\())|((?<=\.)[A-Za-z_]\w*|\b[a-z_]\w*(?=:\s))|(\b\d+(?:\.\d+)?\b)|(<-|->|<>|<=|>=|=~|[=<>*+-])/g;
  function cypher(src) {
    return run(src, CY, function (m) {
      var k = pick(m, ['hl-c', 'hl-s', 'hl-p', 'hl-r', 'hl-l', 'hl-k', 'hl-f', 'hl-p', 'hl-n', 'hl-o']);
      return k === 'hl-r' ? 'hl-r hl-r-' + (REL.indexOf(m[0]) < 0 ? 'other' : m[0].toLowerCase().replace(/_/g, '-')) : k;
    });
  }

  var SQL = /(--.*)|('(?:[^'\n]|'')*')|(:\w+)|\b(WITH|RECURSIVE|AS|SELECT|FROM|JOIN|LEFT|RIGHT|INNER|OUTER|ON|WHERE|AND|OR|NOT|IN|IS|NULL|UNION|ALL|GROUP|BY|ORDER|LIMIT|DISTINCT|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|INDEX|PRIMARY|KEY|CASE|WHEN|THEN|ELSE|END|EXISTS)\b|(\b[A-Za-z_]\w*(?=\s*\())|((?<=\.)[A-Za-z_]\w*)|(\b\d+(?:\.\d+)?\b)|(<>|<=|>=|[=<>*+-])/gi;
  function sql(src) { return run(src, SQL, function (m) { return pick(m, ['hl-c', 'hl-s', 'hl-p', 'hl-k', 'hl-f', 'hl-p', 'hl-n', 'hl-o']); }); }

  // shell: one command per line; a double-quoted Cypher statement (relate ... "MATCH ...") is coloured as Cypher
  var SH = /((?<=^|\s)#.*)|("(?:[^"\\\n]|\\.)*"|'[^'\n]*')|((?<=^\s*|&&\s*|\|\|\s*|\|\s*|;\s*|\$\()[A-Za-z_.\/][\w.\/-]*)|((?<=\s)--?[A-Za-z][\w-]*)|(\$\{[^}\n]*\}|\$\w+)|(&&|\|\||[|<>;])/gm;
  function shell(src) {
    return run(src, SH, function (m) {
      if (m[2] && /^"\s*(MATCH|OPTIONAL|WITH|CALL|CREATE|MERGE)\b/.test(m[2])) return [['hl-s', '"']].concat(cypher(m[2].slice(1, -1)), [['hl-s', '"']]);
      return pick(m, ['hl-c', 'hl-s', 'hl-f', 'hl-p', 'hl-p', 'hl-o']);
    });
  }
  // a terminal session: lines that start with "$ " are commands (the prompt dimmed), the rest is output, left plain
  function consoleText(src) {
    var out = [];
    src.split(/(?<=\n)/).forEach(function (line) {
      if (/^\$ /.test(line)) out.push(['hl-c', '$ ']), out = out.concat(shell(line.slice(2))); else out.push(['', line]);
    });
    return out;
  }

  var JS = /("(?:[^"\\\n]|\\.)*")(?=\s*:)|("(?:[^"\\\n]|\\.)*")|\b(true|false|null)\b|(-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)/g;
  function json(src) { return run(src, JS, function (m) { return pick(m, ['hl-p', 'hl-s', 'hl-k', 'hl-n']); }); }

  var YM = /((?<=^|\s)#.*)|(^[ \t]*(?:- )?[\w.-]+(?=:(?:\s|$)))|("(?:[^"\\\n]|\\.)*"|'[^'\n]*')|(\$\{\{[^}\n]*\}\})|((?<=:\s+)(?:true|false|null|-?\d+(?:\.\d+)?)\s*$)/gm;
  function yaml(src) {
    return run(src, YM, function (m) {
      if (m[2]) { var d = /^([ \t]*)(- )?/.exec(m[2]); return [['', d[1]]].concat(d[2] ? [['hl-o', '-'], ['', ' ']] : [], [['hl-p', m[2].slice(d[0].length)]]); }
      return pick(m, ['hl-c', 'hl-p', 'hl-s', 'hl-k', 'hl-n']);
    });
  }

  var PY = /("""[^]*?"""|f?"(?:\\.|[^"\\])*"|f?'(?:\\.|[^'\\])*')|(#.*)|\b(def|class|return|from|import|if|elif|else|for|while|in|not|and|or|is|with|as|try|except|raise|assert|lambda|yield|None|True|False)\b|\b(\d+)\b|([A-Za-z_]\w*)(?=\()/g;
  function python(src) { return run(src, PY, function (m) { return pick(m, ['hl-s', 'hl-c', 'hl-k', 'hl-n', 'hl-f']); }); }

  var LANG = { cypher: cypher, sql: sql, bash: shell, sh: shell, shell: shell, console: consoleText, json: json, yaml: yaml, yml: yaml, python: python, py: python };

  // An untagged block: Cypher if it starts with a clause or every line is a (:Label) pattern; a terminal session if it
  // starts with "$ "; shell if every line starts with a known command. Anything else: null, left plain.
  function detect(text) {
    var lines = text.split('\n').filter(function (l) { return l.trim(); });
    if (!lines.length) return null;
    if (/^\s*(MATCH|OPTIONAL MATCH|RETURN|CREATE|MERGE|UNWIND)\b/.test(lines[0]) || lines.every(function (l) { return /^\(:?[A-Z]\w*[\s{)]/.test(l); })) return 'cypher';
    if (/^\$ /.test(lines[0])) return 'console';
    if (lines.every(function (l) { return /^(uv|git|relate|curl|premise|python3?|xargs|pip|npm|npx|cd)\s/.test(l); })) return 'bash';
    return null;
  }

  // Colour an element in place: each text node is split into token spans, so markup already inside (a diff's
  // added and removed lines, a <mark>) stays as it is. The language is the element's data-lang, its class="language-x"
  // or, failing both, detect(); a descendant with its own data-lang (a diff line inside a "text" block) uses that one.
  // Returns the language, or null when the element was left plain.
  function block(el, lang) {
    if (el.dataset.hl) return el.dataset.hl;
    lang = lang || el.dataset.lang || ((/language-(\w+)/.exec(el.className) || [])[1]) || detect(el.textContent) || '';
    var walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), nodes = [], n, used = false;
    while ((n = walk.nextNode())) nodes.push(n);
    nodes.forEach(function (t) {
      var own = t.parentElement.closest('[data-lang]'), l = (own && el.contains(own) && own !== el ? own.dataset.lang : lang).toLowerCase();
      var fn = LANG[l];
      if (!fn || !t.data) return;
      var toks = fn(t.data);
      if (toks.map(function (x) { return x[1]; }).join('') !== t.data) return;   // never change the text
      var frag = document.createDocumentFragment();
      toks.forEach(function (x) {
        if (!x[0]) { frag.appendChild(document.createTextNode(x[1])); return; }
        var s = document.createElement('span'); s.className = x[0]; s.textContent = x[1]; frag.appendChild(s);
      });
      t.replaceWith(frag); used = true;
    });
    el.dataset.hl = used ? lang : 'plain';
    return used ? lang : null;
  }
  // every code block under root: elements marked data-lang (outermost only), and <pre><code> blocks
  function all(root) {
    [].forEach.call((root || document).querySelectorAll('[data-lang], pre > code'), function (el) {
      if (!el.parentElement.closest('[data-lang]')) block(el);
    });
  }

  var api = { block: block, all: all, detect: detect, tokens: function (src, lang) { return LANG[lang](src); } };
  if (typeof module === 'object' && module.exports) { module.exports = api; return; }
  window.hl = api;
  // blocks written into the page's HTML with a data-lang are coloured as soon as the page is parsed
  var marked = function () { [].forEach.call(document.querySelectorAll('[data-lang]'), function (el) { if (!el.parentElement.closest('[data-lang]')) block(el); }); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', marked); else marked();
})();
