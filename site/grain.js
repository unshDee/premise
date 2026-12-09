// Moving grain on gradient surfaces. Each .grain keeps its CSS gradient (site.css); this script draws a field of small
// coloured points over it that wander slowly around home positions, twinkle, and move away from the cursor. With
// data-field on a .grain (the hero), a slow domain-warped colour field is drawn under the points as well. With
// data-ambient on <body>, a fixed layer of sparse points drifts upward behind the whole page, with scroll parallax.
//
// One shared WebGL context and one render loop serve every surface: each surface on screen is drawn into the shared
// canvas and copied into its own 2D canvas. At most 30 frames a second, device pixel ratio capped at 1.5 (1 for the
// hero and the page layer), nothing drawn off screen or in a hidden tab. Under prefers-reduced-motion one still frame
// is drawn. Without JavaScript or WebGL the CSS gradient and grain from site.css stay.
(function () {
  var surfaces = [].slice.call(document.querySelectorAll('.grain'));
  // Touch devices (phones, tablets) draw the hero only: a canvas for every card, under blurred glass, ran iOS Safari
  // out of memory and it reloaded the page. The cards keep their CSS gradient and grain.
  if (matchMedia('(hover: none)').matches) surfaces = surfaces.filter(function (el) { return el.hasAttribute('data-field'); });
  var calm = matchMedia('(prefers-reduced-motion: reduce)');
  var ambient = document.body.hasAttribute('data-ambient') && !calm.matches;
  if ((!surfaces.length && !ambient) || !('IntersectionObserver' in window) || !('ResizeObserver' in window)) return;
  var glc = document.createElement('canvas');
  var gl = glc.getContext('webgl', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, preserveDrawingBuffer: false });
  if (!gl) return;
  var MAXP = 120000;          // points in the shared buffer; a surface draws a prefix sized to its area
  var DENSITY = 0.26;         // points per CSS pixel on a surface
  var AMBIENT_DENSITY = 0.0022;

  // ---- programs ------------------------------------------------------------------------------------------------
  var NOISE = [
    'float h(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}',
    'float n(vec2 p){vec2 i=floor(p),f=fract(p),u=f*f*(3.-2.*f);',
    ' return mix(mix(h(i),h(i+vec2(1,0)),u.x),mix(h(i+vec2(0,1)),h(i+1.),u.x),u.y);}'
  ].join('\n');
  // The colour field under the hero's points: warped noise in the surface's family.
  var FIELD_VS = 'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}';
  var FIELD_FS = [
    'precision highp float;uniform vec2 uRes;uniform float uT,uSeed;uniform vec3 uC0,uC1,uC2,uC3,uC4;', NOISE,
    'float fbm(vec2 p){float v=0.,a=.5;for(int i=0;i<4;i++){v+=a*n(p);p=p*2.03+vec2(1.7,9.2);a*=.5;}return v;}',
    'void main(){vec2 p=(gl_FragCoord.xy-uRes*.5)/(uRes.y*.75)+uSeed;float t=uT*.05;',
    ' vec2 q=vec2(fbm(p+vec2(0.,t)),fbm(p+vec2(5.2,1.3)-t*.8));',
    ' vec2 r=vec2(fbm(p+1.6*q+vec2(1.7,9.2)+t*.7),fbm(p+1.6*q+vec2(8.3,2.8)-t*.6));',
    ' float f=fbm(p+1.8*r);vec3 c=mix(uC0,uC4,.6);',
    ' c=mix(c,uC1,smoothstep(.3,.72,f));c=mix(c,uC2,smoothstep(.3,.75,r.x)*.9);',
    ' c=mix(c,uC3,smoothstep(.42,.8,q.y)*.8);c=mix(c,uC0,smoothstep(.55,.85,r.y)*.7);',
    ' c+=(h(gl_FragCoord.xy+fract(uT*.37)*97.)-.5)*.035;',
    ' gl_FragColor=vec4(c,1.);}'
  ].join('\n');
  // The points. a_home: home position (0-1). a_r: depth, colour pick, size and phase randoms.
  var PTS_VS = [
    'precision highp float;attribute vec2 a_home;attribute vec4 a_r;',
    'uniform vec2 uRes;uniform float uT,uSeed,uDpr,uMode,uScroll,uIntro,uPtrS;uniform vec2 uPtr;',
    'uniform vec3 uC1,uC2,uC3,uC4,uInk;uniform float uAlpha,uInkMix,uClump;varying vec4 vC;varying float vSoft;', NOISE,
    'void main(){',
    ' float d=a_r.x, t=uT*.22;',
    ' vec2 hm=fract(a_home+vec2(uSeed*.137,uSeed*.071));',
    ' vec2 p=hm*uRes;',
    // slow flow: broad sine folds plus a finer eddy; deeper points wander farther
    ' vec2 fold=vec2(sin(hm.y*5.3+t*1.3+uSeed)+.5*sin(hm.x*12.7-t*2.1),cos(hm.x*4.7-t*1.1+uSeed)+.5*cos(hm.y*11.3+t*1.7));',
    ' vec2 eddy=vec2(n(hm*9.+t*.6)-.5,n(hm*9.+vec2(3.1,7.7)-t*.6)-.5);',
    ' p+=(fold*(5.+20.*d)+eddy*(14.+30.*d))*uDpr;',
    ' if(uMode>.5){p.y=mod(p.y-uT*(5.+16.*d)*uDpr-uScroll*(.05+.45*d)*uDpr,uRes.y+40.*uDpr)-20.*uDpr;}',
    // the cursor pushes points outward and swirls them sideways
    ' vec2 v=p-uPtr;float dist=length(v)+.001;float R=150.*uDpr;',
    ' float k=uPtrS*(1.-smoothstep(0.,R,dist));',
    ' p+=v/dist*k*46.*uDpr+vec2(-v.y,v.x)/dist*k*22.*uDpr;',
    // the hero's points arrive from scattered positions
    ' vec2 from=uRes*.5+(vec2(h(a_home*91.7),h(a_home*53.3))-.5)*uRes*2.2;',
    ' float e=clamp(uIntro*(1.2-.4*a_r.w),0.,1.);e=1.-pow(1.-e,3.);p=mix(from,p,e);',
    ' gl_Position=vec4(p/uRes*2.-1.,0.,1.);gl_Position.y=-gl_Position.y;',
    // colour and density follow two slow noise fields, so the points themselves form the soft colour regions
    ' float f1=n(hm*vec2(1.7,1.3)+vec2(uSeed,0.)+t*.06),f2=n(hm*vec2(2.2,1.8)+vec2(4.1,uSeed)-t*.05);',
    ' vec3 c=mix(uC1,uC2,smoothstep(.28,.72,f1));c=mix(c,uC3,smoothstep(.42,.8,f2)*.85);c=mix(c,uC4,smoothstep(.5,.85,f1*f2*1.9)*.6);',
    ' c=mix(c,uInk,(.18+.32*a_r.z)*uInkMix);',
    ' float a=mix(1.,.08+.92*smoothstep(.3,.85,f1*.55+f2*.6),uClump)*(.55+.45*sin(uT*1.4+a_r.w*40.))*uAlpha;',
    ' if(uMode>.5)a=.18+.3*a_r.z;',
    ' float s=(1.+.7*a_r.z)*uDpr;vSoft=0.;',
    ' if(d>.985){s=(5.+7.*a_r.z)*uDpr;a*=.16;vSoft=1.;}',   // a few deep points: large and soft
    ' gl_PointSize=s;vC=vec4(c,a);}'
  ].join('\n');
  var PTS_FS = [
    'precision mediump float;varying vec4 vC;varying float vSoft;',
    'void main(){float r=length(gl_PointCoord-.5);float a=vC.a*(1.-smoothstep(mix(.38,.05,vSoft),.5,r));',
    ' gl_FragColor=vec4(vC.rgb*a,a);}'
  ].join('\n');

  function program(vs, fs) {
    var p = gl.createProgram();
    [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]].forEach(function (x) {
      var s = gl.createShader(x[0]); gl.shaderSource(s, x[1]); gl.compileShader(s); gl.attachShader(p, s);
    });
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) return null;
    var u = {}, k = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
    for (var i = 0; i < k; i++) { var nm = gl.getActiveUniform(p, i).name; u[nm] = gl.getUniformLocation(p, nm); }
    return { p: p, u: u };
  }
  var FIELD = program(FIELD_VS, FIELD_FS), PTS = program(PTS_VS, PTS_FS);
  if (!FIELD || !PTS) return;

  var tri = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, tri);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  var data = new Float32Array(MAXP * 6);
  for (var i = 0; i < MAXP; i++) {
    data[i * 6] = Math.random(); data[i * 6 + 1] = Math.random();
    data[i * 6 + 2] = Math.random(); data[i * 6 + 3] = Math.random(); data[i * 6 + 4] = Math.random(); data[i * 6 + 5] = Math.random();
  }
  var pts = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, pts);
  gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
  var aHome = gl.getAttribLocation(PTS.p, 'a_home'), aR = gl.getAttribLocation(PTS.p, 'a_r'), aTri = gl.getAttribLocation(FIELD.p, 'a');

  function rgb(v) {
    v = (v || '').trim().replace('#', '');
    if (v.length === 3) v = v.replace(/./g, '$&$&');
    var x = parseInt(v || '888888', 16);
    return [(x >> 16 & 255) / 255, (x >> 8 & 255) / 255, (x & 255) / 255];
  }

  function num(v, d) { var x = parseFloat(v); return isFinite(x) ? x : d; }
  // ---- targets -------------------------------------------------------------------------------------------------
  function target(el, i, opts) {
    var cv = document.createElement('canvas');
    cv.className = 'grain-cv';
    cv.setAttribute('aria-hidden', 'true');
    el.appendChild(cv);
    var cs = getComputedStyle(el);
    return Object.assign({ el: el, cv: cv, ctx: cv.getContext('2d'), on: false, w: 0, h: 0, cw: 0, ch: 0, drawn: false,
      seed: 1.7 + i * 3.37, field: el.hasAttribute('data-field'), tint: el.hasAttribute('data-tint'),
      // per surface: data-density (point count), data-alpha (opacity), data-ink (how far points lighten toward
      // --grain-ink; lower keeps them in the surface's own colour), data-clump (1 = dense bright regions, 0 = even)
      dens: num(el.dataset.density, 1), alpha: num(el.dataset.alpha, 1), inkMix: num(el.dataset.ink, 1), clump: num(el.dataset.clump, 1), mode: 0, dpr: Math.min(devicePixelRatio || 1, 1.5),
      c: [0, 1, 2, 3, 4].map(function (k) { return rgb(cs.getPropertyValue('--g' + k)); }),
      px: -9999, py: -9999, ps: 0, inside: false, moved: 0 }, opts || {});
  }
  var T = surfaces.map(function (el, i) { return target(el, i, el.hasAttribute('data-field') ? { dpr: 1 } : null); });
  if (ambient) {
    var amb = document.createElement('div');
    amb.className = 'ambient';
    amb.setAttribute('aria-hidden', 'true');
    document.body.prepend(amb);
    T.push(target(amb, 99, { mode: 1, dpr: 1, density: AMBIENT_DENSITY }));
  }
  var ink;
  function palette() {   // read the colours again, for example after a theme change
    ink = rgb(getComputedStyle(document.documentElement).getPropertyValue('--grain-ink') || '#fff3de');
    T.forEach(function (t) { var cs = getComputedStyle(t.el); t.c = [0, 1, 2, 3, 4].map(function (k) { return rgb(cs.getPropertyValue('--g' + k)); }); });
  }
  palette();
  var byEl = new Map(T.map(function (t) { return [t.el, t]; }));
  var t0 = performance.now();
  function now() { return 30 + (performance.now() - t0) / 1000; }
  var introStart = performance.now();

  function draw(t, time) {
    if (!t.w || !t.h) return;
    if (glc.width < t.w || glc.height < t.h) { glc.width = Math.max(glc.width, t.w); glc.height = Math.max(glc.height, t.h); }
    gl.viewport(0, glc.height - t.h, t.w, t.h);   // top-left corner of the shared canvas
    gl.disable(gl.BLEND);
    if (t.field) {
      gl.useProgram(FIELD.p);
      gl.bindBuffer(gl.ARRAY_BUFFER, tri);
      gl.enableVertexAttribArray(aTri); gl.vertexAttribPointer(aTri, 2, gl.FLOAT, false, 0, 0);
      gl.uniform2f(FIELD.u.uRes, t.w, t.h); gl.uniform1f(FIELD.u.uT, time); gl.uniform1f(FIELD.u.uSeed, t.seed);
      for (var k = 0; k < 5; k++) gl.uniform3fv(FIELD.u['uC' + k], t.c[k]);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.disableVertexAttribArray(aTri);
    } else {
      gl.enable(gl.SCISSOR_TEST); gl.scissor(0, glc.height - t.h, t.w, t.h);
      gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.disable(gl.SCISSOR_TEST);
    }
    gl.useProgram(PTS.p);
    gl.bindBuffer(gl.ARRAY_BUFFER, pts);
    gl.enableVertexAttribArray(aHome); gl.vertexAttribPointer(aHome, 2, gl.FLOAT, false, 24, 0);
    gl.enableVertexAttribArray(aR); gl.vertexAttribPointer(aR, 4, gl.FLOAT, false, 24, 8);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    var u = PTS.u;
    gl.uniform2f(u.uRes, t.w, t.h); gl.uniform1f(u.uT, time); gl.uniform1f(u.uSeed, t.seed); gl.uniform1f(u.uDpr, t.dpr);
    gl.uniform1f(u.uMode, t.mode); gl.uniform1f(u.uScroll, t.mode ? scrollY : 0);
    gl.uniform1f(u.uIntro, t.field && !calm.matches ? Math.min(1, (performance.now() - introStart) / 2600) : 1);
    gl.uniform2f(u.uPtr, t.px * t.dpr, t.py * t.dpr); gl.uniform1f(u.uPtrS, t.ps);
    for (k = 1; k < 5; k++) gl.uniform3fv(u['uC' + k], t.c[k]);
    gl.uniform3fv(u.uInk, ink);
    gl.uniform1f(u.uAlpha, t.alpha); gl.uniform1f(u.uInkMix, t.inkMix); gl.uniform1f(u.uClump, t.clump);
    var count = Math.min(MAXP, Math.round(t.cw * t.ch * (t.density || DENSITY) * t.dens * quality));
    gl.drawArrays(gl.POINTS, 0, count);
    gl.disableVertexAttribArray(aHome); gl.disableVertexAttribArray(aR);
    t.ctx.clearRect(0, 0, t.w, t.h);
    t.ctx.drawImage(glc, 0, 0, t.w, t.h, 0, 0, t.w, t.h);
    if (!t.drawn) { t.drawn = true; t.el.classList.add('gl'); }
  }

  var ro = new ResizeObserver(function (es) {
    es.forEach(function (e) {
      var t = byEl.get(e.target), r = e.contentRect;
      t.cw = r.width; t.ch = r.height;
      var w = Math.max(1, Math.round(r.width * t.dpr)), h = Math.max(1, Math.round(r.height * t.dpr));
      if (w === t.w && h === t.h) return;
      t.w = t.cv.width = w; t.h = t.cv.height = h;
      if (t.on) draw(t, calm.matches ? 30 : now());
    });
  });
  var io = new IntersectionObserver(function (es) {
    es.forEach(function (e) { var t = byEl.get(e.target); t.on = e.isIntersecting; if (t.on && !t.drawn) draw(t, now()); });
    kick();
  }, { rootMargin: '40px 0px' });
  T.forEach(function (t) { ro.observe(t.el); io.observe(t.el); });

  // ---- cursor: strength eases in while the pointer moves inside a surface, and decays after ----------------------
  addEventListener('pointermove', function (e) {
    if (e.pointerType !== 'mouse') return;
    T.forEach(function (t) {
      if (!t.on) return;
      var r = t.el.getBoundingClientRect();
      var x = e.clientX - r.left, y = e.clientY - r.top;
      t.inside = x >= 0 && y >= 0 && x <= r.width && y <= r.height;
      if (t.inside) { t.px = x; t.py = y; t.moved = performance.now(); }
    });
    kick();
  }, { passive: true });
  document.addEventListener('pointerleave', function () { T.forEach(function (t) { t.inside = false; }); });

  // ---- loop ----------------------------------------------------------------------------------------------------
  // Quality: if drawing every surface takes too long (a slow or software GPU), draw fewer points.
  var quality = 1, slow = 0;
  // A surface that is on screen but fully transparent (itself or a parent, as on the slides) is not drawn.
  function shown(t) { return !t.el.checkVisibility || t.el.checkVisibility({ opacityProperty: true, checkOpacity: true }); }
  var last = 0, running = false, lost = false, frames = 0;
  function frame(ts) {
    running = false;
    if (lost) return;
    var any = T.some(function (t) { return t.on; });
    if (!any) return;
    if (ts - last >= 30) {   // about 30 frames a second (every second frame at 60 Hz)
      last = ts; frames++;
      var time = now(), tn = performance.now();
      T.forEach(function (t) {
        if (!t.on || !shown(t)) return;
        var goal = t.inside && tn - t.moved < 700 ? 1 : 0;
        t.ps += (goal - t.ps) * (goal ? .12 : .05);
        if (t.tint) { var cs = getComputedStyle(t.el); t.c = [0, 1, 2, 3, 4].map(function (k) { return rgb(cs.getPropertyValue('--g' + k)); }); }   // colours that ease, such as the feature detail card
        draw(t, time);
      });
      var spent = performance.now() - tn;
      slow = spent > 18 ? slow + 1 : Math.max(0, slow - 1);
      if (slow > 6 && quality > .12) { quality *= .7; slow = 0; }
    }
    if (!calm.matches) { running = true; requestAnimationFrame(frame); }
  }
  function kick() { if (!running && !lost) { running = true; requestAnimationFrame(frame); } }
  if (ambient) addEventListener('scroll', kick, { passive: true });
  if (calm.addEventListener) calm.addEventListener('change', kick);
  glc.addEventListener('webglcontextlost', function () { lost = true; T.forEach(function (t) { t.el.classList.remove('gl'); t.cv.remove(); }); });
  // theme.js calls this inside the view transition, so the new snapshot already has the new colours.
  function retheme() { palette(); var time = calm.matches ? 30 : now(); T.forEach(function (t) { if (t.on) draw(t, time); }); }
  window.premiseGrain = { retheme: retheme, surfaces: T.length, drawing: function () { return T.filter(function (t) { return t.on && shown(t); }).length; }, frames: function () { return frames; }, quality: function () { return quality; } };
})();
