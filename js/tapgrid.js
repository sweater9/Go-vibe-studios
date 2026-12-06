/* GoVibeMix: beat grid tapper. Tap along to a playing track; a straight line is fitted through the taps to get the tempo and the
   first beat. The grid is drawn on the waveform, can be heard as a click, and saved as CSV, JSON or Audacity labels. Everything stays on this device. */
(() => {
  const $ = (id) => document.getElementById(id), Q = window.GVQuick, WIN = 10;
  const say = (t) => { $('status').textContent = t; };
  const r3 = (v) => Math.round(v * 1000) / 1000;
  const median = (a) => { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };

  /* fit tempo and phase to tap times (seconds). Each tap is assigned to the nearest beat number, so a skipped beat is fine,
     then a least squares line gives the beat length. Returns null if fewer than two different beats were tapped. */
  function fit(taps) {
    const t = [...taps].sort((a, b) => a - b); if (t.length < 2) return null;
    const diffs = []; for (let i = 1; i < t.length; i++) if (t[i] - t[i - 1] > 0.05) diffs.push(t[i] - t[i - 1]); if (!diffs.length) return null;
    let p = median(diffs), idx = [], a = t[0];
    for (let pass = 0; pass < 4; pass++) {
      idx = t.map((x) => Math.round((x - t[0]) / p));
      const n = t.length, mi = idx.reduce((s, v) => s + v, 0) / n, mt = t.reduce((s, v) => s + v, 0) / n;
      let num = 0, den = 0; for (let i = 0; i < n; i++) { num += (idx[i] - mi) * (t[i] - mt); den += (idx[i] - mi) * (idx[i] - mi); }
      if (!den) return null; p = num / den; a = mt - p * mi;
    }
    const res = t.map((x, i) => (x - (a + p * idx[i])) * 1000), sd = Math.sqrt(res.reduce((s, v) => s + v * v, 0) / t.length);
    let first = a % p; if (first < 0) first += p;
    return { bpm: 60 / p, period: p, first, sd, n: t.length, distinct: new Set(idx).size };
  }
  /* every beat in a track of dur seconds: { n, t, bar, inBar }. down is the beat of the cycle that starts a bar (1 based). */
  function beats(g, dur, bpb, down) {
    const out = [], p = 60 / g.bpm; bpb = Math.max(1, bpb | 0); const d = ((down | 0) || 1) - 1;
    for (let j = 0; g.first + j * p < dur; j++) {
      const k = j - d, bar = Math.floor(k / bpb) + 1, inBar = ((k % bpb) + bpb) % bpb + 1;
      out.push({ n: j + 1, t: g.first + j * p, bar, inBar });
    }
    return out;
  }
  const text = {
    csv: (b) => 'beat,seconds,bar,beat in bar\n' + b.map((x) => [x.n, x.t.toFixed(4), x.bar, x.inBar].join(',')).join('\n') + '\n',
    json: (b, g, bpb, down) => JSON.stringify({ bpm: r3(g.bpm), firstBeatSeconds: r3(g.first), beatsPerBar: bpb, barStartsOnBeat: down, beats: b.map((x) => +x.t.toFixed(4)) }, null, 2) + '\n',
    labels: (b) => b.map((x) => x.t.toFixed(6) + '\t' + x.t.toFixed(6) + '\t' + (x.inBar === 1 ? x.bar + '' : x.bar + '.' + x.inBar)).join('\n') + '\n'
  };

  let buf = null, pk = null, name = '', ctx = null, src = null, playing = false, startCtx = 0, startOff = 0, rateNow = 1, pausedAt = 0;
  let taps = [], g = null, schedUntil = 0, timer = 0, raf = 0;
  const lat = () => +$('lat').value / 1000;
  const pos = () => (playing ? Math.min(buf.duration, startOff + (ctx.currentTime - startCtx) * rateNow) : pausedAt);
  const bpb = () => Math.max(1, Math.min(12, parseInt($('bpb').value, 10) || 4)), down = () => Math.max(1, Math.min(bpb(), parseInt($('down').value, 10) || 1));

  function draw() {
    if (!buf) return;
    const cv = $('cv'), W = cv.width, H = cv.height, c = cv.getContext('2d'), dur = buf.duration, len = Math.min(WIN, dur), p = pos();
    let start = playing ? Math.max(0, Math.min(dur - len, p - len * 0.25)) : (+$('pos').value / 1000) * Math.max(0, dur - len);
    c.fillStyle = '#0b0b14'; c.fillRect(0, 0, W, H); c.fillStyle = '#8b5cf6';
    const per = pk.length / dur;
    for (let x = 0; x < W; x++) { const v = (pk[Math.min(pk.length - 1, Math.floor((start + (x / W) * len) * per))] || 0) * H * 0.46; c.fillRect(x, H / 2 - v, 1, Math.max(1, v * 2)); }
    if (g) {
      const bt = beats(g, dur, bpb(), down()); c.lineWidth = 2;
      for (const b of bt) { if (b.t < start) continue; if (b.t > start + len) break; const x = ((b.t - start) / len) * W; c.strokeStyle = b.inBar === 1 ? '#f472b6' : '#22d3ee'; c.beginPath(); c.moveTo(x, 0); c.lineTo(x, H); c.stroke(); }
    }
    c.fillStyle = '#facc15'; taps.forEach((t) => { const x = ((t - lat() - start) / len) * W; if (x >= 0 && x <= W) c.fillRect(x - 1, H - 10, 3, 10); });
    c.fillStyle = '#fff'; const px = ((p - start) / len) * W; if (px >= 0 && px <= W) c.fillRect(px - 1, 0, 2, H);
  }
  const loop = () => { draw(); if (playing) { if (pos() >= buf.duration) stop(true); else raf = requestAnimationFrame(loop); } };

  function refresh(fromTaps) {
    if (fromTaps) {
      const f = fit(taps.map((t) => t - lat()));
      if (f && f.distinct >= 2) { g = { bpm: f.bpm, first: f.first }; table(f); } else { g = null; $('tbl').textContent = ''; }
    }
    if (g) { $('bpm').value = r3(g.bpm); $('off').value = r3(g.first); }
    $('live').textContent = taps.length ? taps.length + ' taps' + (g ? ', ' + g.bpm.toFixed(2) + ' BPM' : ', tap a few more') : 'Press Play, then tap on each beat.';
    schedUntil = pos(); draw();
  }
  function table(f) {
    const rows = [['Tempo', f.bpm.toFixed(2) + ' BPM'], ['First beat', f.first.toFixed(3) + ' s'], ['Taps used', f.n + ' on ' + f.distinct + ' different beats'],
      ['Steadiness of your taps', f.sd.toFixed(1) + ' ms from the line' + (f.sd < 15 ? ' (tight)' : f.sd < 30 ? ' (fair)' : ' (loose, tap again for longer)')], ['Beats in the track', String(beats(g, buf.duration, bpb(), down()).length)]];
    const tb = $('tbl'); tb.textContent = '';
    rows.forEach(([a, b]) => { const tr = document.createElement('tr'), th = document.createElement('th'), td = document.createElement('td'); th.scope = 'row'; th.textContent = a; td.textContent = b; tr.append(th, td); tb.appendChild(tr); });
  }
  function addTap(t) { taps.push(t); if (taps.length > 400) taps.shift(); refresh(true); }
  function tapNow() { if (!buf) return; if (!playing) { $('live').textContent = 'Press Play first, then tap on the beat.'; return; } addTap(pos()); }

  function click(at, strong) {
    const o = ctx.createOscillator(), a = ctx.createGain(); o.frequency.value = strong ? 2000 : 1300; a.gain.setValueAtTime(0.0001, at); a.gain.exponentialRampToValueAtTime(0.5, at + 0.002); a.gain.exponentialRampToValueAtTime(0.0001, at + 0.05);
    o.connect(a); a.connect(ctx.destination); o.start(at); o.stop(at + 0.06);
  }
  function schedule() {
    if (!playing || !g || !$('clk').checked) { schedUntil = pos(); return; }
    const now = pos(), ahead = now + 0.15 * rateNow, bt = beats(g, buf.duration, bpb(), down());
    for (const b of bt) { if (b.t <= schedUntil) continue; if (b.t > ahead) break; if (b.t >= now - 0.01) click(startCtx + (b.t - startOff) / rateNow, b.inBar === 1); }
    schedUntil = ahead;
  }
  function play(from) {
    if (!ctx) ctx = new (window.AudioContext || window.webkitAudioContext)(); if (ctx.state === 'suspended') ctx.resume();
    stopSrc(); rateNow = +$('rate').value; src = ctx.createBufferSource(); src.buffer = buf; src.playbackRate.value = rateNow; src.connect(ctx.destination);
    startOff = Math.max(0, Math.min(buf.duration - 0.01, from)); startCtx = ctx.currentTime; src.start(0, startOff); playing = true; schedUntil = startOff - 0.01;
    $('play').textContent = 'Pause'; clearInterval(timer); timer = setInterval(schedule, 25); cancelAnimationFrame(raf); raf = requestAnimationFrame(loop);
    if (window.GVAwake) GVAwake.set('tapgrid', true);
  }
  function stopSrc() { if (src) { src.onended = null; try { src.stop(); } catch (_) { /* already stopped */ } src.disconnect(); src = null; } }
  function stop(end) { if (playing) pausedAt = end ? 0 : pos(); playing = false; stopSrc(); clearInterval(timer); cancelAnimationFrame(raf); $('play').textContent = 'Play'; if (window.GVAwake) GVAwake.set('tapgrid', false); draw(); }

  async function open(f) {
    stop(); say('Reading ' + f.name + '…');
    try { buf = await Q.decode(f); } catch (e) { return say('Could not read that file: ' + ((e && e.message) || 'unknown error')); }
    name = Q.clean(f.name); pk = Q.peaks(buf, Math.min(400000, Math.max(1200, Math.round(buf.duration * 100)))); taps = []; g = null; pausedAt = 0; $('pos').value = 0;
    $('name').textContent = name + ', ' + Q.fmt(buf.duration); $('work').classList.remove('hidden'); $('tbl').textContent = ''; $('bpm').value = ''; $('off').value = ''; say(''); refresh(false);
  }
  Q.hook($('drop'), open);
  $('play').onclick = () => { if (!buf) return; if (playing) stop(); else play(pausedAt); };
  $('back').onclick = () => { if (!buf) return; const t = Math.max(0, pos() - 5); if (playing) play(t); else { pausedAt = t; draw(); } };
  $('rate').onchange = () => { if (playing) play(pos()); };
  $('clk').onchange = () => { schedUntil = pos(); };
  $('pos').oninput = () => { if (!playing) draw(); };
  $('cv').addEventListener('click', (e) => { if (!buf) return; const r = e.currentTarget.getBoundingClientRect(), len = Math.min(WIN, buf.duration), start = playing ? Math.max(0, Math.min(buf.duration - len, pos() - len * 0.25)) : (+$('pos').value / 1000) * Math.max(0, buf.duration - len), t = start + ((e.clientX - r.left) / r.width) * len; if (playing) play(t); else { pausedAt = t; draw(); } });
  $('tap').addEventListener('pointerdown', (e) => { e.preventDefault(); tapNow(); });
  $('tap').addEventListener('click', (e) => { if (e.detail === 0) tapNow(); });
  document.addEventListener('keydown', (e) => { if ((e.key === 't' || e.key === 'T') && !e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(INPUT|SELECT|TEXTAREA)$/.test((e.target.tagName || ''))) { e.preventDefault(); tapNow(); } });
  $('lat').oninput = () => { $('latout').textContent = $('lat').value + ' ms'; refresh(true); };
  $('clr').onclick = () => { taps = []; g = null; $('tbl').textContent = ''; refresh(false); say('Taps cleared.'); };
  const manual = () => { const b = parseFloat($('bpm').value), o = parseFloat($('off').value); if (isFinite(b) && b >= 20 && b <= 400 && isFinite(o) && o >= 0) { g = { bpm: b, first: o }; schedUntil = pos(); draw(); } };
  ['bpm', 'off', 'bpb', 'down'].forEach((id) => $(id).addEventListener('input', () => { if (id === 'bpb') $('down').max = bpb(); if (g || id === 'bpm' || id === 'off') manual(); draw(); }));
  const nudge = (ms) => { if (!g) return say('Tap a few beats first.'); const p = 60 / g.bpm; g.first = ((g.first + ms / 1000) % p + p) % p; $('off').value = r3(g.first); schedUntil = pos(); draw(); };
  $('nm5').onclick = () => nudge(-5); $('np5').onclick = () => nudge(5);
  const scale = (k) => { if (!g) return say('Tap a few beats first.'); g.bpm = Math.min(400, Math.max(20, g.bpm * k)); $('bpm').value = r3(g.bpm); schedUntil = pos(); draw(); };
  $('half').onclick = () => scale(0.5); $('dbl').onclick = () => scale(2);
  function out() { if (!g) { say('Tap a few beats first, so there is a grid to save.'); return null; } const b = beats(g, buf.duration, bpb(), down()); return text[$('fmt').value](b, g, bpb(), down()); }
  const EXT = { csv: ['csv', 'text/csv'], json: ['json', 'application/json'], labels: ['txt', 'text/plain'] };
  $('dl').onclick = () => { const s = out(); if (s == null) return; const [ext, mime] = EXT[$('fmt').value]; Q.save(new Blob([s], { type: mime }), name + ' beats.' + ext); say('Saved ' + name + ' beats.' + ext + '.'); };
  $('copy').onclick = () => { const s = out(); if (s == null) return; if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(s).then(() => say('Copied.'), () => say('Could not copy. Use Download instead.')); else say('Copying is not available here. Use Download instead.'); };
  window.addEventListener('pagehide', () => stop());
  if (/[?&]gvtest\b/.test(location.search)) window.__tg = { fit, beats, text, open, addTap, get g() { return g; }, get taps() { return taps; }, get playing() { return playing; }, pos, play, stop, out };
})();
