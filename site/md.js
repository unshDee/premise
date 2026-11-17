// A small Markdown renderer for docs.md, written for the subset that file uses:
// headings, paragraphs, nested lists, tables, fenced code, inline code, links,
// images and bold. Anything else comes out as plain text. Heading ids follow
// GitHub's rule, so #anchors work the same on GitHub and on the site.
// Check: node site/md.check.js
(function () {
  var esc = function (s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); };
  var safe = function (u) { return /^\s*(javascript|data|vbscript):/i.test(u) ? '#' : u; };
  var LIST = /^( *)([-*]|\d+\.) +/;

  function slug(text) {
    return text.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[`*]/g, '').trim().toLowerCase()
      .replace(/[^\p{L}\p{N}\- _]/gu, '').replace(/ /g, '-');
  }

  function inline(s, o) {
    var code = [];
    s = s.replace(/`([^`]+)`/g, function (_, c) { code.push('<code>' + esc(c) + '</code>'); return '\u0000' + (code.length - 1) + '\u0000'; });
    s = esc(s)
      .replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, function (_, alt, u) { return '<img src="' + safe(o.url(u)) + '" alt="' + alt + '">'; })
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, function (_, t, u) { return '<a href="' + safe(o.url(u)) + '">' + t + '</a>'; })
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    return s.replace(/\u0000(\d+)\u0000/g, function (_, i) { return code[i]; });
  }

  function cells(row) {   // split a table row on | outside code spans
    var out = [], cur = '', tick = false;
    row.trim().replace(/^\||\|$/g, '').split('').forEach(function (ch) {
      if (ch === '`') tick = !tick;
      if (ch === '|' && !tick) { out.push(cur.trim()); cur = ''; } else cur += ch;
    });
    out.push(cur.trim());
    return out;
  }

  function blocks(lines, o, tight) {
    var html = '', i = 0, m;
    var starts = function (l) { return /^(#{1,6} |```|\|)/.test(l) || LIST.test(l); };
    while (i < lines.length) {
      var l = lines[i];
      if (!l.trim()) { i++; continue; }
      if ((m = /^(#{1,6}) +(.*)$/.exec(l))) {
        var n = m[1].length, id = slug(m[2]), k = id;
        for (var d = 1; o.ids[k]; d++) k = id + '-' + d;
        o.ids[k] = 1;
        o.headings.push({ level: n, id: k, text: m[2] });
        html += '<h' + n + ' id="' + k + '">' + inline(m[2], o) + '</h' + n + '>\n'; i++;
      } else if ((m = /^```(\w*)/.exec(l))) {
        var body = [];
        for (i++; i < lines.length && !/^```/.test(lines[i]); i++) body.push(lines[i]);
        i++;
        html += '<pre tabindex="0"><code' + (m[1] ? ' class="language-' + m[1] + '"' : '') + '>' + esc(body.join('\n')) + '</code></pre>\n';
      } else if (/^\|/.test(l)) {
        var rows = [];
        for (; i < lines.length && /^\|/.test(lines[i]); i++) rows.push(cells(lines[i]));
        var head = rows.shift(); rows.shift();   // the second row is the --- separator
        html += '<div class="table" tabindex="0" role="region" aria-label="Table: ' + esc(head.join(', ')) + '"><table>\n<thead><tr>'
          + head.map(function (c) { return '<th scope="col">' + inline(c, o) + '</th>'; }).join('') + '</tr></thead>\n<tbody>\n'
          + rows.map(function (r) { return '<tr>' + r.map(function (c) { return '<td>' + inline(c, o) + '</td>'; }).join('') + '</tr>'; }).join('\n')
          + '\n</tbody></table></div>\n';
      } else if ((m = LIST.exec(l))) {
        var base = m[1].length, ordered = /\d/.test(m[2]), items = [], item;
        for (; i < lines.length; i++) {
          var x = lines[i], lm = LIST.exec(x);
          if (lm && lm[1].length === base) { item = [x.slice(lm[0].length)]; items.push(item); continue; }
          if (!x.trim() && !(lines[i + 1] && /^ +\S/.test(lines[i + 1]))) break;
          if (x.trim() && !/^ /.test(x)) break;
          item.push(x.replace(/^ {1,3}/, '').replace(new RegExp('^ {0,' + base + '}'), ''));
        }
        var tag = ordered ? 'ol' : 'ul';
        html += '<' + tag + '>\n' + items.map(function (it) { return '<li>' + blocks(it, o, true).trim() + '</li>'; }).join('\n') + '\n</' + tag + '>\n';
      } else {
        var para = [];
        for (; i < lines.length && lines[i].trim() && !(para.length && starts(lines[i])); i++) para.push(lines[i].trim());
        var p = inline(para.join(' '), o);
        html += tight ? p + '\n' : '<p>' + p + '</p>\n';
      }
    }
    return html;
  }

  // render(markdown, {url: fn}) -> {html, headings: [{level, id, text}]}
  function render(md, opts) {
    var o = { url: (opts && opts.url) || function (u) { return u; }, ids: {}, headings: [] };
    return { html: blocks(md.replace(/\r\n?/g, '\n').split('\n'), o, false), headings: o.headings };
  }

  if (typeof module === 'object' && module.exports) module.exports = render; else window.renderMarkdown = render;
})();
