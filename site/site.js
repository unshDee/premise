// Shared behaviour for pages that link site.css. Every part is optional: the page works without this script
// (gradients stay still, content is visible, copy buttons do nothing).
(function () {
  var root = document.documentElement;
  var calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var IO = 'IntersectionObserver' in window;

  // Grain gradients move only while on screen, and never under reduced motion.
  if (IO && !calm) {
    var live = new IntersectionObserver(function (es) {
      es.forEach(function (e) { e.target.classList.toggle('live', e.isIntersecting); });
    }, { rootMargin: '80px 0px' });
    document.querySelectorAll('.grain').forEach(function (g) { live.observe(g); });
  }

  // Scroll-in fades, once each. Hidden only after this line runs, so content never depends on it.
  if (IO && !calm) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { rootMargin: '0px 0px -6% 0px' });
    root.classList.add('js-rv');
    document.querySelectorAll('.rv').forEach(function (e) { io.observe(e); });
  }

  // Header (pages with the top bar): a glass bar once the page has scrolled.
  var head = document.querySelector('.site-head');
  if (head) {
    var onScroll = function () { head.classList.toggle('scrolled', window.scrollY > 24); };
    addEventListener('scroll', onScroll, { passive: true }); onScroll();
  }

  // Navigation: mark the section crossing the middle of the screen, in the dock menu and the dock's label.
  var links = document.querySelectorAll('.dock nav a[href^="#"], .site-nav a[href^="#"]');
  var now = document.getElementById('dock-now');
  if (IO && links.length) {
    var spy = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return;
        var id = '#' + e.target.id;
        links.forEach(function (a) {
          var on = a.getAttribute('href') === id;
          if (on) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
          if (on && now && a.closest('.dock')) now.textContent = a.textContent;
        });
      });
    }, { rootMargin: '-50% 0px -50% 0px' });
    var seen = {};
    links.forEach(function (a) { var id = a.getAttribute('href').slice(1), t = id && document.getElementById(id); if (t && !seen[id]) { seen[id] = 1; spy.observe(t); } });
  }
  // The dock's menu closes on a link, on Escape (focus returns to the menu button) and on a click outside it.
  var menu = document.querySelector('.dock details');
  // The dock shows only once the hero has scrolled away, and hides while the footer, or anything marked
  // data-dock-avoid (controls at the bottom right it could cover), is in view.
  var dock = document.querySelector('.dock');
  if (dock && IO) {
    var inView = new Set();
    var dio = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) inView.add(e.target); else inView.delete(e.target); });
      var off = inView.size > 0;
      dock.classList.toggle('dock-off', off);
      if (off && menu && menu.open) menu.open = false;
    });
    document.querySelectorAll('.hero, .site-foot, [data-dock-avoid]').forEach(function (el) { dio.observe(el); });
  }
  if (menu) {
    menu.querySelectorAll('nav a').forEach(function (a) { a.addEventListener('click', function () { menu.open = false; }); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && menu.open) { menu.open = false; menu.querySelector('summary').focus(); } });
    document.addEventListener('click', function (e) { if (menu.open && !menu.contains(e.target)) menu.open = false; });
  }

  // Feature cards: on wide screens, a vertical tab list of strips beside one detail card; every feature shown in full
  // when narrow or without this script.
  var wide = matchMedia('(min-width: 901px)');
  document.querySelectorAll('.feats').forEach(function (row) {
    var list = row.querySelector('.feat-list'), detail = row.querySelector('.feat-detail');
    var cards = [].slice.call(row.querySelectorAll('.feat')), tabs = cards.map(function (c) { return c.querySelector('.feat-tab'); });
    var own = tabs.map(function (t) { return t.getAttribute('aria-controls'); });
    // Words of each body fade up in turn when it is shown.
    cards.forEach(function (c) {
      var i = 0, walk = function (node) {
        [].slice.call(node.childNodes).forEach(function (k) {
          if (k.nodeType === 3 && k.nodeValue.trim()) {
            var f = document.createDocumentFragment();
            k.nodeValue.split(/(\s+)/).forEach(function (w) {
              if (!w) return;
              if (/^\s+$/.test(w)) { f.appendChild(document.createTextNode(w)); return; }
              var sp = document.createElement('span'); sp.className = 'w'; sp.style.setProperty('--i', i++); sp.textContent = w; f.appendChild(sp);
            });
            k.replaceWith(f);
          } else if (k.nodeType === 1 && (k.tagName === 'CODE' || k.tagName === 'A')) { k.classList.add('w'); k.style.setProperty('--i', i++); }   // code and links fade in whole, box and underline with them
          else if (k.nodeType === 1 && !k.classList.contains('stat')) walk(k);
        });
      };
      var b = c.querySelector('.feat-body'); if (b) walk(b);
    });
    var cur = -1;
    function family(c) { return [].filter.call(c.querySelector('.grain').classList, function (k) { return /^g-/.test(k); })[0]; }
    function select(k) {
      if (!wide.matches || !detail || k === cur) return;
      cur = k;
      cards.forEach(function (c, j) {
        c.classList.toggle('on', j === k);
        tabs[j].setAttribute('aria-selected', String(j === k));
        tabs[j].tabIndex = j === k ? 0 : -1;
      });
      var c = cards[k];
      detail.className = 'feat-detail ' + family(c);
      detail.setAttribute('aria-labelledby', tabs[k].id);
      detail.querySelector('.num').textContent = c.querySelector('.num').textContent;
      detail.querySelector('h4').innerHTML = c.querySelector('.t-full').innerHTML;
      detail.querySelector('.feat-body').innerHTML = c.querySelector('.feat-body').innerHTML;
      void detail.offsetWidth; detail.classList.add('swap');   // restart the word fade
    }
    function sync() {
      var on = wide.matches && detail;
      row.classList.toggle('js', !!on);
      if (detail) detail.hidden = !on;
      if (on) {
        list.setAttribute('role', 'tablist'); list.setAttribute('aria-orientation', 'vertical'); list.setAttribute('aria-label', 'Relate features');
        detail.setAttribute('role', 'tabpanel');
        tabs.forEach(function (t) { t.setAttribute('role', 'tab'); t.removeAttribute('aria-expanded'); t.setAttribute('aria-controls', detail.id); });
        var k = cur < 0 ? 0 : cur; cur = -1; select(k);
      } else {
        ['role', 'aria-orientation', 'aria-label'].forEach(function (a) { list.removeAttribute(a); });
        tabs.forEach(function (t, j) { t.removeAttribute('role'); t.removeAttribute('aria-selected'); t.removeAttribute('tabindex'); t.setAttribute('aria-expanded', 'true'); t.setAttribute('aria-controls', own[j]); });
      }
    }
    var keyboard = false;
    addEventListener('keydown', function () { keyboard = true; }, true);
    addEventListener('pointerdown', function () { keyboard = false; }, true);
    cards.forEach(function (c, k) {
      c.addEventListener('pointerenter', function (e) { if (e.pointerType === 'mouse' && !(keyboard && row.contains(document.activeElement))) select(k); });
      tabs[k].addEventListener('click', function () { select(k); });
      tabs[k].addEventListener('focus', function () { select(k); });
      tabs[k].addEventListener('keydown', function (e) {
        if (!wide.matches) return;
        var to = { ArrowDown: k + 1, ArrowUp: k - 1, Home: 0, End: cards.length - 1 }[e.key];
        if (to == null) return;
        e.preventDefault(); tabs[(to + cards.length) % cards.length].focus();
      });
    });
    if (wide.addEventListener) wide.addEventListener('change', sync);
    sync();
  });

  // Statements: the white words light up in reading order as the statement scrolls into view.
  var lit = [].slice.call(document.querySelectorAll('.statement[data-light]'));
  if (lit.length && !calm) {
    lit.forEach(function (st) {
      st.querySelectorAll('b').forEach(function (b) {
        b.innerHTML = b.textContent.split(/(\s+)/).map(function (w) { return /^\s*$/.test(w) ? w : '<span class="lw">' + w.replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</span>'; }).join('');
      });
      st.classList.add('lighting');
      st._w = [].slice.call(st.querySelectorAll('.lw'));
    });
    var pending = false;
    var light = function () {
      pending = false;
      var vh = innerHeight;
      lit.forEach(function (st) {
        var r = st.getBoundingClientRect();
        var p = Math.min(1, Math.max(0, (vh * .88 - r.top) / (r.height + vh * .3)));
        var n = Math.round(p * st._w.length);
        st._w.forEach(function (w, i) { w.classList.toggle('on', i < n); });
      });
    };
    addEventListener('scroll', function () { if (!pending) { pending = true; requestAnimationFrame(light); } }, { passive: true });
    light();
  }

  // Copy buttons: copy the text of the <code> before the button.
  document.querySelectorAll('.copy').forEach(function (b) {
    b.addEventListener('click', function () {
      var text = (b.previousElementSibling || {}).textContent;
      if (!navigator.clipboard || !text) return;
      navigator.clipboard.writeText(text).then(function () {   // the icon turns into a tick for a moment
        b.classList.add('done'); b.textContent = 'Copied';
        setTimeout(function () { b.classList.remove('done'); b.textContent = 'Copy'; }, 1600);
      });
    });
  });
})();
