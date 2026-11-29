// Light and dark theme. The choice is html.light (or not), saved in localStorage.theme. A page sets it before first
// paint with this inline script in <head>:
//   <script>try{var t=localStorage.getItem('theme');if(t==='light'||(!t&&matchMedia('(prefers-color-scheme: light)').matches))document.documentElement.classList.add('light')}catch(e){}</script>
// and puts the switch in its header:
//   <button class="theme-toggle" type="button" role="switch" aria-checked="false"><span class="knob">sun and moon svgs</span></button>
// The switch reveals the new theme in a circle growing from the switch (View Transitions API). Under reduced motion,
// or where view transitions are missing, the theme changes at once.
(function () {
  var root = document.documentElement;
  var btns = [].slice.call(document.querySelectorAll('.theme-toggle'));   // one in the rail, one in the dock
  var meta = document.querySelector('meta[name="theme-color"]');
  function light() { return root.classList.contains('light'); }
  function label() {
    if (meta) meta.setAttribute('content', light() ? '#f2f1ed' : '#151515');
    var to = light() ? 'Switch to dark theme' : 'Switch to light theme';
    btns.forEach(function (btn) { btn.setAttribute('aria-checked', String(light())); btn.setAttribute('aria-label', to); btn.title = to; });
  }
  function apply(toLight) {
    root.classList.toggle('light', toLight);
    try { localStorage.setItem('theme', toLight ? 'light' : 'dark'); } catch (e) { /* private mode: not remembered */ }
    label();
    if (window.premiseGrain) window.premiseGrain.retheme();   // repaint the grain in the new colours before the snapshot
  }
  label();
  btns.forEach(function (btn) { btn.addEventListener('click', function () {
    var toLight = !light();
    var calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (calm || !document.startViewTransition) { apply(toLight); return; }
    var r = btn.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    root.style.setProperty('--theme-x', x + 'px');
    root.style.setProperty('--theme-y', y + 'px');
    root.style.setProperty('--theme-r', Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)) + 'px');
    root.classList.add('theme-switching');
    var vt = document.startViewTransition(function () { apply(toLight); });
    vt.finished.finally(function () { root.classList.remove('theme-switching'); });
  }); });
  // Follow the system only while the visitor has not chosen.
  matchMedia('(prefers-color-scheme: light)').addEventListener('change', function (e) {
    var saved = null;
    try { saved = localStorage.getItem('theme'); } catch (err) { /* ignore */ }
    if (!saved) { root.classList.toggle('light', e.matches); label(); if (window.premiseGrain) window.premiseGrain.retheme(); }
  });
})();
