/* GoVibeMix — bleep tool: mark parts of a recording and cover them with a beep or with silence. The marks are made by hand and everything stays on this device. */
(() => {
  const Q = window.GVQuick, $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; }, note = (t) => { $('savestatus').textContent = t; };
  const FADE = 0.008, SHORTEST = 0.02;
  let buf = null, name = 'audio', marks = [], past = [], sel = null, view = [0, 1], pk = null, pos = 0;
  let play = null; /* { src, keep, beep, osc, t0, from, to } while sound is running */
  let held = null; /* start time of the mark being held */
  const dur = () => (buf ? buf.duration : 0), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const opts = () => ({ mode: $('mode').value, freq: +$('freq').value, level: +$('level').value / 100 });

  /* sorted, inside the file, and with marks that overlap or nearly touch joined together */
  function tidy(list, length) {
    const out = [];
    list.map(([a, b]) => [clamp(Math.min(a, b), 0, length), clamp(Math.max(a, b), 0, length)]).filter(([a, b]) => b - a >= SHORTEST - 1e-9).sort((x, y) => x[0] - y[0]).forEach((m) => {
      const last = out[out.length - 1]; if (last && m[0] <= last[1] + 2 * FADE) last[1] = Math.max(last[1], m[1]); else out.push(m);
    });
    return out;
  }
  /* the marked parts are replaced completely; the short fades that stop clicks sit just outside each mark */
  function apply(chs, rate, list, o) {
    const out = chs.map((c) => c.slice()), n = chs[0].length, f = Math.round(FADE * rate);
    tidy(list, n / rate).forEach(([a, b]) => {
      const i0 = Math.round(a * rate), i1 = Math.min(n, Math.round(b * rate)), from = Math.max(0, i0 - f), to = Math.min(n, i1 + f);
      for (let i = from; i < to; i++) {
        const w = i < i0 ? (i - from + 1) / (f + 1) : i >= i1 ? (to - i) / (f + 1) : 1, t = o.mode === 'silence' ? 0 : o.level * Math.sin(2 * Math.PI * o.freq * (i - from) / rate);
        for (const d of out) d[i] = d[i] * (1 - w) + t * w;
      }
    });
    return out;
  }

  /* ---------- picture ---------- */
  function measure() {
    const cv = $('wave'), r = window.devicePixelRatio || 1, w = Math.max(100, Math.round((cv.clientWidth || 600) * r)), h = Math.max(60, Math.round((cv.clientHeight || 180) * r));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    if (!buf) return;
    const ch = [...Array(Math.min(2, buf.numberOfChannels))].map((_, i) => buf.getChannelData(i)), a = view[0] * buf.sampleRate, step = (view[1] - view[0]) * buf.sampleRate / w;
    pk = new Float32Array(w);
    for (let x = 0; x < w; x++) { const s = Math.floor(a + x * step), e = Math.min(buf.length, Math.max(s + 1, Math.floor(a + (x + 1) * step))), k = Math.max(1, Math.floor((e - s) / 200)); let m = 0; for (const d of ch) for (let i = s; i < e; i += k) { const v = Math.abs(d[i]); if (v > m) m = v; } pk[x] = m; }
    paint();
  }
  const now = () => (play ? clamp(play.from + Math.max(0, Q.AC().currentTime - play.t0), 0, play.to) : pos);
  function paint() {
    if (!buf || !pk) return;
    const cv = $('wave'), g = cv.getContext('2d'), W = cv.width, H = cv.height, X = (t) => (t - view[0]) / (view[1] - view[0]) * W, p = now();
    g.fillStyle = '#0b0b14'; g.fillRect(0, 0, W, H);
    const shown = held == null ? marks : marks.concat([[held, Math.max(held, p)]]);
    shown.forEach(([a, b]) => { if (b < view[0] || a > view[1]) return; g.fillStyle = 'rgba(244,63,94,.42)'; g.fillRect(X(a), 0, Math.max(2, X(b) - X(a)), H); });
    g.fillStyle = '#8b5cf6'; for (let x = 0; x < W; x++) { const h = Math.max(1, pk[x] * H * 0.92); g.fillRect(x, (H - h) / 2, 1, h); }
    if (sel) { g.fillStyle = 'rgba(34,211,238,.25)'; g.fillRect(X(sel[0]), 0, X(sel[1]) - X(sel[0]), H); g.fillStyle = '#22d3ee'; g.fillRect(X(sel[0]) - 1, 0, 2, H); g.fillRect(X(sel[1]) - 1, 0, 2, H); }
    g.fillStyle = '#fff'; g.fillRect(X(p) - 1, 0, 2, H);
    $('pos').textContent = 'At ' + Q.fmt(p) + ' of ' + Q.fmt(dur()) + '. Showing ' + Q.fmt(view[0]) + ' to ' + Q.fmt(view[1]) + '.';
  }
  function show(a, span) {
    span = clamp(span, Math.min(1, dur()), dur()); a = clamp(a, 0, dur() - span); view = [a, a + span];
    const part = dur() - span > 1e-6; $('scrollw').classList.toggle('hidden', !part); if (part) $('scroll').value = Math.round(a / (dur() - span) * 1000);
    $('zin').disabled = span <= Math.min(1, dur()) + 1e-6; $('zout').disabled = $('zall').disabled = !part; measure();
  }
  const zoom = (k) => { const mid = sel ? (sel[0] + sel[1]) / 2 : now(), span = (view[1] - view[0]) * k; show(mid - span / 2, span); };
  function follow(t) { if (t < view[0] || t > view[1]) { const span = view[1] - view[0]; show(t - span * 0.1, span); } }

  /* ---------- selection ---------- */
  function select(a, b, fromInputs) {
    sel = a == null ? null : [clamp(Math.min(a, b), 0, dur()), clamp(Math.max(a, b), 0, dur())];
    if (!fromInputs) { $('ss').value = sel ? sel[0].toFixed(2) : ''; $('se').value = sel ? sel[1].toFixed(2) : ''; }
    const ok = !!sel && sel[1] - sel[0] >= SHORTEST; $('addsel').disabled = $('playsel').disabled = !ok; paint();
  }
  let drag = null;
  const timeAt = (e) => { const r = $('wave').getBoundingClientRect(); return clamp(view[0] + (e.clientX - r.left) / r.width * (view[1] - view[0]), 0, dur()); };
  $('wave').addEventListener('pointerdown', (e) => { if (!buf) return; drag = { t: timeAt(e), x: e.clientX, moved: false }; try { $('wave').setPointerCapture(e.pointerId); } catch (_) { /* not supported */ } });
  $('wave').addEventListener('pointermove', (e) => { if (!drag) return; if (Math.abs(e.clientX - drag.x) > 5) drag.moved = true; if (drag.moved) select(drag.t, timeAt(e)); });
  $('wave').addEventListener('pointerup', () => { if (!drag) return; const d = drag; drag = null; if (!d.moved) seek(d.t); });
  $('wave').addEventListener('pointercancel', () => { drag = null; });
  $('wave').addEventListener('keydown', (e) => { if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return; e.preventDefault(); seek(now() + (e.key === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 1 : 0.1)); });
  const typed = () => { const a = parseFloat($('ss').value), b = parseFloat($('se').value); if (isFinite(a) && isFinite(b)) select(a, b, true); else { sel = null; $('addsel').disabled = $('playsel').disabled = true; paint(); } };
  $('ss').oninput = typed; $('se').oninput = typed;

  /* ---------- listening: the original runs through one gain and the beep through another, so marks take effect without making a second copy of the file ---------- */
  function schedule() {
    if (!play) return;
    const c = Q.AC(), t = c.currentTime, at = now(), o = opts(), raw = $('orig').checked, k = play.keep.gain, z = play.beep.gain;
    k.cancelScheduledValues(0); z.cancelScheduledValues(0); play.osc.frequency.setValueAtTime(o.freq, t);
    const inside = !raw && (held != null || marks.some(([a, b]) => at >= a && at < b)), loud = o.mode === 'silence' ? 0 : o.level;
    k.setValueAtTime(inside ? 0 : 1, t); z.setValueAtTime(inside ? loud : 0, t);
    if (raw || held != null) return;
    marks.forEach(([a, b]) => {
      if (b <= at) return;
      const on = play.t0 + (a - play.from), off = play.t0 + (b - play.from);
      if (on > t) { k.setValueAtTime(1, Math.max(t, on - FADE)); k.linearRampToValueAtTime(0, on); z.setValueAtTime(0, Math.max(t, on - FADE)); z.linearRampToValueAtTime(loud, on); }
      k.setValueAtTime(0, Math.max(t, off)); k.linearRampToValueAtTime(1, Math.max(t, off) + FADE); z.setValueAtTime(loud, Math.max(t, off)); z.linearRampToValueAtTime(0, Math.max(t, off) + FADE);
    });
  }
  function halt() {
    if (!play) return; const p = play; if (held != null) release(); pos = now(); play = null;
    try { p.src.onended = null; p.src.stop(); p.osc.stop(); } catch (_) { /* already ended */ }
    try { p.keep.disconnect(); p.beep.disconnect(); } catch (_) { /* gone */ }
    $('play').textContent = '▶ Play'; paint();
  }
  function start(from, to) {
    halt(); if (!buf) return;
    const c = Q.AC(); c.resume(); to = to == null ? dur() : to; if (from >= to - 0.01) from = 0;
    const src = c.createBufferSource(), keep = c.createGain(), beep = c.createGain(), osc = c.createOscillator();
    src.buffer = buf; src.connect(keep); keep.connect(c.destination); osc.type = 'sine'; osc.connect(beep); beep.gain.value = 0; beep.connect(c.destination);
    const t0 = c.currentTime + 0.03; play = { src, keep, beep, osc, t0, from, to }; src.start(t0, from, to - from); osc.start(); schedule(); $('play').textContent = '❚❚ Stop';
    src.onended = () => { if (!play || play.src !== src) return; const end = play.to; halt(); pos = end >= dur() - 0.01 ? 0 : end; paint(); };
    const tick = () => { if (!play || play.src !== src) return; follow(now()); paint(); requestAnimationFrame(tick); }; tick();
  }
  function seek(t) { t = clamp(t, 0, dur()); const was = !!play; halt(); pos = t; if (was && t < dur() - 0.05) start(t); else { follow(t); paint(); } }

  /* ---------- marks ---------- */
  function setMarks(next, keepPast) {
    if (!keepPast) { past.push(marks.map((m) => m.slice())); if (past.length > 100) past.shift(); }
    marks = tidy(next, dur()); list(); schedule(); paint();
  }
  const add = (a, b) => { const next = tidy(marks.concat([[a, b]]), dur()); if (JSON.stringify(next) !== JSON.stringify(marks)) setMarks(next); };
  function list() {
    const ul = $('marks'); ul.replaceChildren();
    marks.forEach(([a, b], i) => {
      const li = document.createElement('li'), row = document.createElement('div'); row.className = 'row markrow';
      const field = (label, value, which) => { const l = document.createElement('label'), x = document.createElement('input'); l.className = 'time markfield'; x.type = 'number'; x.min = 0; x.step = 0.01; x.inputMode = 'decimal'; x.value = value.toFixed(2); x.setAttribute('aria-label', label + ' of mark ' + (i + 1) + ' in seconds');
        x.onchange = () => { const v = parseFloat(x.value); if (!isFinite(v)) return list(); const next = marks.map((m) => m.slice()); next[i][which] = v; if (next[i][1] - next[i][0] < SHORTEST) return list(); setMarks(next); }; l.append(label, x); return l; };
      const button = (text, aria, fn) => { const x = document.createElement('button'); x.type = 'button'; x.className = 'btn mini'; x.textContent = text; x.setAttribute('aria-label', aria); x.onclick = fn; return x; };
      const acts = document.createElement('div'); acts.className = 'row'; acts.append(button('Play', 'Play mark ' + (i + 1), () => { const from = Math.max(0, a - 0.8); follow(from); start(from, Math.min(dur(), b + 0.8)); }), button('Remove', 'Remove mark ' + (i + 1), () => setMarks(marks.filter((_, k) => k !== i)))); row.append(field('Start', a, 0), field('End', b, 1), acts);
      li.appendChild(row); ul.appendChild(li);
    });
    const secs = marks.reduce((s, [a, b]) => s + b - a, 0);
    $('summary').textContent = marks.length ? marks.length + ' mark' + (marks.length === 1 ? '' : 's') + ', ' + secs.toFixed(2) + ' s covered.' : 'No marks yet. Select a part and press Bleep selection, or hold the button while the file plays.';
    $('go').disabled = !marks.length; $('clear').disabled = !marks.length; $('undo').disabled = !past.length;
  }

  /* ---------- holding the button ---------- */
  function press() {
    if (!buf) return;
    if (!play) { start(pos); say('Playing. Hold the button again when you hear the word.'); return; }
    if (held != null) return;
    held = Math.max(0, now() - +$('early').value); $('hold').classList.add('held'); $('hold').setAttribute('aria-pressed', 'true'); schedule();
  }
  function release() {
    if (held == null) return; const a = held, b = Math.max(now(), a + 0.1); held = null; $('hold').classList.remove('held'); $('hold').setAttribute('aria-pressed', 'false'); add(a, b); say('Marked ' + Q.fmt(a) + ' to ' + Q.fmt(Math.min(b, dur())) + '.');
  }
  const hold = $('hold');
  hold.addEventListener('pointerdown', (e) => { if (e.button) return; e.preventDefault(); try { hold.setPointerCapture(e.pointerId); } catch (_) { /* not supported */ } press(); });
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach((n) => hold.addEventListener(n, release));
  hold.addEventListener('click', () => { if (play) Q.AC().resume(); }); /* some phones only start sound from a completed tap */
  hold.addEventListener('contextmenu', (e) => e.preventDefault());
  hold.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); if (!e.repeat) press(); } });
  hold.addEventListener('keyup', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); release(); } });
  hold.addEventListener('blur', release);
  const typing = (t) => t && /INPUT|SELECT|TEXTAREA/.test(t.tagName) && t.type !== 'range' && t.type !== 'checkbox';
  document.addEventListener('keydown', (e) => { if (!buf || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return; if (e.key === 'b' || e.key === 'B') { e.preventDefault(); if (!e.repeat) press(); } });
  document.addEventListener('keyup', (e) => { if (e.key === 'b' || e.key === 'B') release(); });
  window.addEventListener('blur', release);

  /* ---------- file, controls and saving ---------- */
  async function open(f) {
    let next; try { say('Reading ' + f.name + '…'); next = await Q.decode(f); } catch (e) { return say('Could not read the sound of that file: ' + ((e && e.message) || 'unknown error')); }
    halt(); buf = next; name = Q.clean(f.name); marks = []; past = []; pos = 0; note('');
    $('main2').classList.remove('hidden'); $('marksbox').classList.remove('hidden'); $('drop').classList.add('hidden');
    ['ss', 'se'].forEach((i) => { $(i).max = dur().toFixed(2); }); select(null); list(); show(0, dur()); say(name + ' · ' + Q.fmt(dur()) + '.');
  }
  async function save() {
    if (!buf || !marks.length) return null; halt(); $('go').disabled = true; note('Covering the marked parts…'); if (window.GVAwake) GVAwake.set('bleep', true); await new Promise((r) => setTimeout(r, 20));
    try {
      const chs = apply([...Array(buf.numberOfChannels)].map((_, i) => buf.getChannelData(i)), buf.sampleRate, marks, opts()), f = $('ofmt').value, blob = await Q.encode(chs, buf.sampleRate, f, 192, (x) => note('Encoding MP3… ' + Math.round(x * 100) + '%'));
      Q.save(blob, name + ' bleeped.' + f); note('Saved ' + name + ' bleeped.' + f + '. Listen to it before you share it.'); return blob;
    } catch (e) { note('Could not save: ' + e.message); return null; }
    finally { if (window.GVAwake) GVAwake.set('bleep', false); $('go').disabled = !marks.length; }
  }
  const readout = () => { $('vf').textContent = $('freq').value + ' Hz'; $('vl').textContent = $('level').value + '%'; $('ve').textContent = (+$('early').value).toFixed(2) + ' s'; $('freq').disabled = $('level').disabled = $('mode').value === 'silence'; };
  ['mode', 'freq', 'level', 'early', 'orig'].forEach((i) => $(i).addEventListener('input', () => { readout(); schedule(); }));
  $('play').onclick = () => (play ? halt() : start(pos)); $('restart').onclick = () => seek(0);
  $('playsel').onclick = () => { if (sel) { follow(sel[0]); start(sel[0], sel[1]); } };
  $('addsel').onclick = () => { if (!sel) return; const [a, b] = sel; add(a, b); select(null); say('Marked ' + Q.fmt(a) + ' to ' + Q.fmt(b) + '.'); };
  $('undo').onclick = () => { if (past.length) setMarks(past.pop(), true); }; $('clear').onclick = () => setMarks([]);
  $('zin').onclick = () => zoom(0.5); $('zout').onclick = () => zoom(2); $('zall').onclick = () => show(0, dur());
  $('scroll').oninput = () => { const span = view[1] - view[0]; view = [(dur() - span) * $('scroll').value / 1000, 0]; view[1] = view[0] + span; measure(); };
  $('go').onclick = save;
  $('again').onclick = () => { halt(); buf = null; pk = null; marks = []; past = []; $('main2').classList.add('hidden'); $('marksbox').classList.add('hidden'); $('drop').classList.remove('hidden'); say(''); };
  window.addEventListener('resize', () => { if (buf) measure(); });
  window.addEventListener('pagehide', halt);
  Q.hook($('drop'), open); readout();
  if (/[?&]gvtest\b/.test(location.search)) window.__bleep = { open, save, apply, tidy, add, seek, press, release, start, halt, now, get marks() { return marks; }, get view() { return view; }, get sel() { return sel; }, get playing() { return !!play; }, get gains() { return play ? [play.keep.gain.value, play.beep.gain.value] : null; } };
})();
