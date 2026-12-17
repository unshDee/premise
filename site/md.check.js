// Self-check for md.js: node site/md.check.js (exits non-zero on failure).
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const render = require('./md.js');

const r = (s) => render(s).html.trim();
assert.strictEqual(r('## Does it help?'), '<h2 id="does-it-help">Does it help?</h2>');
assert.strictEqual(r('a **b** `<c>|d`'), '<p>a <strong>b</strong> <code>&lt;c&gt;|d</code></p>');
assert.strictEqual(r('[`x.py`](../x.py)'), '<p><a href="../x.py"><code>x.py</code></a></p>');
assert.strictEqual(r('[x](javascript:alert)'), '<p><a href="#">x</a></p>');
assert.strictEqual(r('![a "b"](i.png)'), '<p><img src="i.png" alt="a &quot;b&quot;"></p>');
assert.strictEqual(r('```bash\na < b\n```'), '<pre tabindex="0"><code class="language-bash">a &lt; b</code></pre>');
assert.strictEqual(r('- a\n  b\n  - c\n- d'), '<ul>\n<li>a b\n<ul>\n<li>c</li>\n</ul></li>\n<li>d</li>\n</ul>');
assert.strictEqual(r('1. **A.** x\n   y\n2. z'), '<ol>\n<li><strong>A.</strong> x y</li>\n<li>z</li>\n</ol>');
assert.ok(r('| a | `b | c` |\n| --- | --- |\n| 1 | 2 |').includes('<th scope="col"><code>b | c</code></th>'));

// The real document: every section has its GitHub id, and no Markdown is left over in the text.
const doc = render(fs.readFileSync(path.join(__dirname, 'docs.md'), 'utf8'));
const ids = doc.headings.filter((h) => h.level === 2).map((h) => h.id);
for (const id of ['installation', 'quick-start', 'checking-a-branch', 'checking-pairs-of-branches', 'github-action', 'agent-hooks', 'one-graph-for-a-team',
  'blame-for-agents', 'graph-queries-for-agents', 'watch-page', 'other-languages-experimental', 'configuration', 'cli-reference', 'how-it-works',
  'how-relate-is-used', 'known-limits', 'faq', 'does-it-help', 'development', 'related-work', 'ai-use', 'license']) assert.ok(ids.includes(id), id);
const text = doc.html.replace(/<pre[\s\S]*?<\/pre>/g, '').replace(/<code>[^<]*<\/code>/g, '').replace(/<[^>]+>/g, '');
assert.ok(!/\*\*|\]\(|`|^#/m.test(text), 'leftover Markdown: ' + (text.match(/.*(\*\*|\]\(|`).*/) || [''])[0]);
console.log('md.js ok:', ids.length, 'sections');
