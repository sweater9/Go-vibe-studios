/* GoVibeMix home page: the playable beat strip and the line that draws above each group of tools. */
(() => {
  const $ = (id) => document.getElementById(id);
  const ROWS = [['Kick', '#b9a3ff'], ['Snare', '#4fe0f5'], ['Hat', '#ffc94d'], ['Clap', '#ff8fc3']];
  const PRESETS = {
    'Boom bap': { bpm: 92, Kick: [0, 7, 10], Snare: [4, 12], Hat: [0, 2, 4, 6, 8, 10, 12, 14], Clap: [] },
    'House': { bpm: 124, Kick: [0, 4, 8, 12], Snare: [], Hat: [2, 6, 10, 14], Clap: [4, 12] },
    'Trap': { bpm: 140, Kick: [0, 7, 11], Snare: [], Hat: [0, 2, 4, 6, 8, 10, 12, 14, 15], Clap: [8] },
    'Empty': { Kick: [], Snare: [], Hat: [], Clap: [] }
  };
  const grid = {}; ROWS.forEach(([n]) => { grid[n] = Array(16).fill(0); });
  const cells = {}; let ctx = null, timer = 0, step = 0, next = 0, playing = false, bus = null;
  const box = $('steps');
  ROWS.forEach(([n, col], r) => {
    const lab = document.createElement('div'); lab.className = 'rl'; lab.textContent = n; box.appendChild(lab); cells[n] = [];
    for (let i = 0; i < 16; i++) {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'st' + (i % 4 === 0 ? ' b' : ''); b.style.setProperty('--sc', col); b.style.setProperty('--i', i + r * 3);
      b.setAttribute('aria-pressed', 'false'); b.setAttribute('aria-label', n + ' step ' + (i + 1));
      b.onclick = () => { grid[n][i] = grid[n][i] ? 0 : 1; paint(); if (grid[n][i]) hit(n, 0); stat(); };
      box.appendChild(b); cells[n].push(b);
    }
  });
  function paint() { ROWS.forEach(([n]) => cells[n].forEach((b, i) => b.setAttribute('aria-pressed', !!grid[n][i]))); }
  function load(name) { const p = PRESETS[name]; ROWS.forEach(([n]) => { grid[n] = Array(16).fill(0); (p[n] || []).forEach((i) => { grid[n][i] = 1; }); }); if (p.bpm) { $('dbpm').value = p.bpm; $('dbpmv').textContent = p.bpm; } paint(); stat(); }
  function stat() { const n = ROWS.reduce((a, [r]) => a + grid[r].reduce((x, y) => x + y, 0), 0); $('dstat').textContent = n ? n + ' hits on the grid at ' + $('dbpm').value + ' BPM.' : 'The grid is empty. Tap a square to add a hit.'; }
  function audio() { if (!ctx) { ctx = new (window.AudioContext || window.webkitAudioContext)(); bus = ctx.createGain(); bus.gain.value = 0.9; route(); } ctx.resume(); if (el) el.play().catch(() => {}); return ctx; }
  /* iPhones silence Web Audio when the ring switch is off; sending the sound through an audio element plays it like music instead */
  let el = null;
  function route() {
    const ios = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    if (ios && ctx.createMediaStreamDestination) { try { const d = ctx.createMediaStreamDestination(); bus.connect(d); el = new Audio(); el.setAttribute('playsinline', ''); el.srcObject = d.stream; el.play().catch(() => {}); return; } catch (e) { el = null; } }
    bus.connect(ctx.destination);
  }
  function hit(name, when) { const c = audio(); GVSynth.drum(c, bus, name, c.currentTime + 0.01 + (when || 0), 0.9); }
  function mark(i) { box.querySelectorAll('.now').forEach((b) => b.classList.remove('now')); ROWS.forEach(([n]) => cells[n][i].classList.add('now')); }
  function tick() {
    const c = ctx, spb16 = 60 / +$('dbpm').value / 4;
    while (next < c.currentTime + 0.12) {
      ROWS.forEach(([n]) => { if (grid[n][step]) GVSynth.drum(c, bus, n, next, 0.9); });
      const s = step, delay = Math.max(0, (next - c.currentTime) * 1000); setTimeout(() => { if (playing) mark(s); }, delay);
      step = (step + 1) % 16; next += spb16;
    }
  }
  function play() { audio(); playing = true; step = 0; next = ctx.currentTime + 0.06; timer = setInterval(tick, 25); tick(); $('dplay').setAttribute('aria-pressed', 'true'); $('dplay').setAttribute('aria-label', 'Stop the beat'); }
  function stop() { playing = false; clearInterval(timer); timer = 0; box.querySelectorAll('.now').forEach((b) => b.classList.remove('now')); $('dplay').setAttribute('aria-pressed', 'false'); $('dplay').setAttribute('aria-label', 'Play the beat'); }
  $('dplay').onclick = () => (playing ? stop() : play());
  $('dpat').onchange = () => load($('dpat').value);
  $('dbpm').oninput = () => { $('dbpmv').textContent = $('dbpm').value; stat(); };
  $('dopen').onclick = (e) => {
    e.preventDefault(); const g = {}; ROWS.forEach(([n]) => { g[n] = grid[n].slice(); });
    try { localStorage.setItem('govibe.loop', JSON.stringify({ bpm: +$('dbpm').value, bars: 4, spec: { type: 'drum', name: 'Home beat', grid: g, swing: 0 } })); location.href = 'studio.html?from=samples'; } catch (_) { location.href = 'studio.html'; }
  };

  /* a beat link keeps the whole pattern in the address after the #, so nothing is stored or sent anywhere */
  const hex = (n) => ROWS.map(([r]) => grid[r].reduce((a, v, i) => a | (v ? 1 << i : 0), 0).toString(16).padStart(4, '0')).join('');
  function fromHash() {
    const m = /[#&]beat=(\d{2,3})-([0-9a-f]{16})(?:&|$)/.exec(location.hash); if (!m) return false;
    const bpm = Math.max(60, Math.min(200, +m[1])); ROWS.forEach(([n], r) => { const v = parseInt(m[2].slice(r * 4, r * 4 + 4), 16); grid[n] = Array.from({ length: 16 }, (_, i) => (v >> i) & 1); });
    $('dbpm').value = bpm; $('dbpmv').textContent = bpm; paint(); stat(); return true;
  }
  const sh = $('dshare');
  if (sh) sh.onclick = async () => {
    const url = location.origin + location.pathname + '#beat=' + $('dbpm').value + '-' + hex();
    try { await navigator.clipboard.writeText(url); $('dstat').textContent = 'Link copied. Anyone who opens it hears this beat.'; }
    catch (_) { history.replaceState(null, '', '#beat=' + $('dbpm').value + '-' + hex()); $('dstat').textContent = 'The address bar now holds this beat. Copy it to share.'; }
  };
  if (!fromHash()) load('Boom bap');
  window.addEventListener('pagehide', stop);

  /* the coloured line above each group draws in when it scrolls into view */
  const groups = [...document.querySelectorAll('.grp')];
  if ('IntersectionObserver' in window) { const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } }), { threshold: 0.15 }); groups.forEach((g) => io.observe(g)); } else groups.forEach((g) => g.classList.add('in'));
  if (/[?&]gvtest\b/.test(location.search)) window.__home = { grid, play, stop, get playing() { return playing; } };
})();
