/* "How it works": upgrades the static list of four steps to one pinned scene driven by scroll position.
   Native scrolling only: nothing here listens to wheel or touch, and nothing is prevented.
   Every element's state is a pure function of scene time t (0..4), so scrolling back reverses it.
   Left alone (no .how-live) when motion is reduced or the window is too small for 14px text. */
(function () {
  var sec = document.getElementById('how');
  if (!sec || !sec.querySelector('.hboard')) return;
  var track = sec.querySelector('.htrack'), fit = sec.querySelector('.hfit'), board = sec.querySelector('.hboard'), list = sec.querySelector('.hsteps');
  var calls = [].slice.call(list.children), dots = [].slice.call(sec.querySelectorAll('.hdots i'));
  var timed = [].slice.call(board.querySelectorAll('[data-at]'));
  var one = function (r) { return board.querySelector('[data-role="' + r + '"]'); };
  var agentB = one('agent'), v1 = one('v1'), bline = one('bline'), oldCall = one('oldcall');
  var calm = matchMedia('(prefers-reduced-motion: reduce)'), roomy = matchMedia('(min-width: 1280px) and (min-height: 760px)');
  var W = 1200, H = 560, STEPS = 4, HOLD = .72;   // each step animates over the first 72% of its scroll, then rests
  // where each step's text sits on the board, next to what it describes: [left, top, width]
  var SPOT = [[0, 190, 500], [30, 250, 480], [30, 296, 480], [0, 462, 540]];
  var live = false, cur = 0, raf = 0;

  function ez(x) { return x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x); }
  function ramp(t, at, len) { return ez((t - at) / (len || .22)); }

  function draw(p) {
    var x = p * STEPS, i = Math.min(STEPS - 1, Math.floor(x)), f = x - i;
    var t = i + Math.min(1, f / HOLD);   // scene time
    timed.forEach(function (e) {
      var q = ramp(t, +e.dataset.at, +e.dataset.len);
      if (e.dataset.out) q *= 1 - ramp(t, +e.dataset.out, .2);
      if (e.dataset.fx === 'draw') { e.setAttribute('stroke-dashoffset', (1 - q).toFixed(4)); e.style.opacity = q > 0 ? 1 : 0; return; }
      e.style.opacity = q.toFixed(3);
      if (e.dataset.fx === 'pop') e.style.transform = 'translateY(' + ((1 - q) * 8).toFixed(2) + 'px) scale(' + (.96 + .04 * q).toFixed(4) + ')';
    });
    v1.classList.toggle('gone', t >= 2.72);
    bline.classList.toggle('stale', t >= 2.8);
    agentB.style.height = (166 + 284 * ramp(t, 3.02, .34)).toFixed(1) + 'px';
    var fixed = t >= 3.44; oldCall.className = 'hrow ' + (fixed ? 'del' : 'add'); oldCall.firstChild.textContent = fixed ? '−' : '+';
    calls.forEach(function (c, n) {
      var a = n === 0 ? 1 : ez((x - n) / .12), b = n === STEPS - 1 ? 0 : ez((x - (n + 1) + .1) / .1);
      var o = a * (1 - b);
      c.style.opacity = o.toFixed(3); c.style.transform = 'translateY(' + ((1 - a) * 10).toFixed(2) + 'px)';
    });
    dots.forEach(function (d, n) { d.className = n === i ? 'on' : ''; });
  }

  function target() {
    var span = track.offsetHeight - innerHeight;
    return span > 0 ? Math.max(0, Math.min(1, -track.getBoundingClientRect().top / span)) : 0;
  }
  function tick() {
    raf = 0;
    var want = target(), d = want - cur;
    cur = Math.abs(d) < .0004 ? want : cur + d * .2;   // ease towards the scroll position
    draw(cur);
    if (cur !== want) raf = requestAnimationFrame(tick);
  }
  function kick() { if (live && !raf) raf = requestAnimationFrame(tick); }

  function size() {
    var s = Math.min((innerWidth - 160) / W, (innerHeight - 150) / H, 1.2);
    fit.style.width = (W * s).toFixed(1) + 'px'; fit.style.height = (H * s).toFixed(1) + 'px';
    board.style.transform = list.style.transform = 'scale(' + s.toFixed(4) + ')';
  }

  function mode() {
    var want = !calm.matches && roomy.matches;
    if (want === live) { if (live) { size(); kick(); } return; }
    live = want;
    sec.classList.toggle('how-live', live);
    if (live) {
      calls.forEach(function (c, n) { c.style.left = SPOT[n][0] + 'px'; c.style.top = SPOT[n][1] + 'px'; c.style.width = SPOT[n][2] + 'px'; });
      size(); cur = target(); draw(cur);
    } else {
      fit.removeAttribute('style'); list.removeAttribute('style');
      calls.forEach(function (c) { c.removeAttribute('style'); });
    }
  }

  addEventListener('scroll', kick, { passive: true });
  addEventListener('resize', mode);
  [calm, roomy].forEach(function (m) { m.addEventListener ? m.addEventListener('change', mode) : m.addListener(mode); });
  mode();
})();
