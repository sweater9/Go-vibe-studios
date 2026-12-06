/* GoVibeMix: frequency ear trainer. A band of frequencies is boosted or cut on a built in loop, pink noise or your own track,
   and you say which band it was. Practice, not a game: no levels or streaks. Everything stays on this device. */
(() => {
  const $ = (id) => document.getElementById(id), Q = window.GVQuick;
  const BANDS = [
    { f: 100, name: 'Bass', hz: '100 Hz' }, { f: 250, name: 'Low mids', hz: '250 Hz' }, { f: 500, name: 'Mids', hz: '500 Hz' },
    { f: 1000, name: 'Upper mids', hz: '1 kHz' }, { f: 2000, name: 'Harsh zone', hz: '2 kHz' }, { f: 4000, name: 'Presence', hz: '4 kHz' }, { f: 8000, name: 'Air', hz: '8 kHz' }
  ];
  const SETS = { 3: [0, 3, 6], 5: [0, 2, 3, 5, 6], 7: [0, 1, 2, 3, 4, 5, 6] };
  /* the bands used for n choices, as indexes into BANDS */
  const bandsFor = (n) => SETS[n] || SETS[7];
  /* pick a question: which band, boost or cut. rnd is a function giving [0,1) so tests can steer it. */
  function pick(o, rnd) {
    const set = bandsFor(o.nb), band = set[Math.floor(rnd() * set.length) % set.length];
    const sign = o.mode === 'boost' ? 1 : o.mode === 'cut' ? -1 : (rnd() < 0.5 ? 1 : -1);
    return { band, db: sign * o.amt };
  }
  /* a built in loop with sound across the whole range: kick, snare, hats, bass and a chord pad. Pure arithmetic, about 10.7 seconds at 90 BPM. */
  function makeLoop(rate) {
    const bpm = 90, spb = 60 / bpm, bars = 4, n = Math.round(rate * spb * 4 * bars), out = new Float32Array(n);
    let seed = 12345; const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296 * 2 - 1; };
    const add = (t, len, fn, g) => { const a = Math.round(t * rate), m = Math.round(len * rate); for (let i = 0; i < m && a + i < n; i++) out[a + i] += fn(i / rate, i / m) * g; };
    for (let b = 0; b < bars * 4; b++) {
      const t = b * spb;
      if (b % 2 === 0) add(t, 0.25, (x, p) => Math.sin(2 * Math.PI * (45 * x + 90 * (1 - Math.exp(-x * 30)) / 30)) * (1 - p) * (1 - p), 0.9); /* kick */
      if (b % 2 === 1) { let lp = 0; add(t, 0.22, (x, p) => { lp += 0.5 * (rnd() - lp); return (rnd() * 0.6 + lp * 0.4 + Math.sin(2 * Math.PI * 190 * x) * 0.5) * (1 - p) * (1 - p); }, 0.5); } /* snare */
      for (let h = 0; h < 2; h++) { let prev = 0; add(t + h * spb / 2, 0.05, (x, p) => { const v = rnd(); const r = v - prev; prev = v; return r * (1 - p); }, 0.18); } /* hats: noise with the lows taken out */
      const root = [55, 55, 65.4, 49][Math.floor(b / 4) % 4];
      let lpb = 0; add(t, spb * 0.9, (x, p) => { const saw = 2 * ((x * root) % 1) - 1; lpb += 0.12 * (saw - lpb); return lpb * (1 - p * 0.5); }, 1.1); /* bass */
    }
    const chords = [[220, 261.6, 329.6], [220, 261.6, 329.6], [261.6, 329.6, 392], [196, 246.9, 293.7]];
    for (let c = 0; c < bars; c++) add(c * spb * 4, spb * 4, (x, p) => { let s = 0; chords[c].forEach((f) => { for (const d of [0.995, 1.005]) { s += 2 * ((x * f * d) % 1) - 1; } }); return s / 6 * Math.min(1, x * 20) * (1 - p * 0.3); }, 0.22);
    let pk = 0; for (let i = 0; i < n; i++) pk = Math.max(pk, Math.abs(out[i])); const k = pk ? 0.5 / pk : 1; for (let i = 0; i < n; i++) out[i] *= k;
    return out;
  }
  function makePink(rate) { /* pink noise (Paul Kellet's filter), 6 seconds */
    const n = rate * 6, out = new Float32Array(n); let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0, seed = 777;
    for (let i = 0; i < n; i++) {
      seed = (seed * 1664525 + 1013904223) >>> 0; const w = seed / 4294967296 * 2 - 1;
      b0 = 0.99886 * b0 + w * 0.0555179; b1 = 0.99332 * b1 + w * 0.0750759; b2 = 0.969 * b2 + w * 0.153852; b3 = 0.8665 * b3 + w * 0.3104856; b4 = 0.55 * b4 + w * 0.5329522; b5 = -0.7616 * b5 - w * 0.016898;
      out[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362) * 0.11; b6 = w * 0.115926;
    }
    return out;
  }

  let ctx = null, node = null, filt = null, src = null, userBuf = null, playing = false, cur = null, answered = false, hearing = 'changed', right = 0, total = 0;
  const OPT = () => ({ nb: +$('nb').value, mode: $('mode').value, amt: +$('amt').value });
  function graph() {
    if (ctx) return;
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    filt = ctx.createBiquadFilter(); filt.type = 'peaking'; filt.Q.value = 1.4; filt.frequency.value = 1000; filt.gain.value = 0;
    const lim = ctx.createDynamicsCompressor(); lim.threshold.value = -6; lim.knee.value = 0; lim.ratio.value = 20; lim.attack.value = 0.003; lim.release.value = 0.1;
    const out = ctx.createGain(); out.gain.value = 0.6; filt.connect(lim); lim.connect(out); out.connect(ctx.destination); node = filt;
  }
  function sourceBuffer() {
    const kind = $('src').value;
    if (kind === 'file' && userBuf) return userBuf;
    const rate = ctx.sampleRate, d = kind === 'pink' ? makePink(rate) : makeLoop(rate), b = ctx.createBuffer(1, d.length, rate); b.getChannelData(0).set(d); return b;
  }
  function start() {
    graph(); if (ctx.state === 'suspended') ctx.resume();
    stopSrc(); src = ctx.createBufferSource(); src.buffer = sourceBuffer(); src.loop = true; src.connect(node); src.start(); playing = true; $('play').textContent = 'Stop';
    if (window.GVAwake) GVAwake.set('ear', true);
  }
  function stopSrc() { if (src) { try { src.stop(); } catch (_) { /* already stopped */ } src.disconnect(); src = null; } }
  function stop() { stopSrc(); playing = false; $('play').textContent = 'Play'; if (window.GVAwake) GVAwake.set('ear', false); }
  /* set the filter to a band and gain; smoothly, to avoid clicks */
  function setEq(bandIdx, db) { if (!filt) graph(); const t = ctx.currentTime; if (bandIdx != null) filt.frequency.setTargetAtTime(BANDS[bandIdx].f, t, 0.01); filt.gain.setTargetAtTime(db, t, 0.02); }
  function applyHearing() {
    $('ab').textContent = 'Hearing: ' + (hearing === 'changed' ? 'the changed sound' : 'the plain sound'); $('ab').setAttribute('aria-pressed', hearing === 'plain' ? 'true' : 'false');
    if (cur) setEq(cur.band, hearing === 'changed' ? cur.db : 0);
  }
  function buildAnswers() {
    const box = $('answers'); box.textContent = '';
    bandsFor(+$('nb').value).forEach((i) => {
      const b = document.createElement('button'); b.className = 'btn'; b.type = 'button'; b.dataset.band = i; b.textContent = BANDS[i].name + ' ' + BANDS[i].hz; b.disabled = true;
      b.addEventListener('click', () => answer(i)); box.appendChild(b);
    });
  }
  function next() {
    if (!playing) start();
    cur = pick(OPT(), Math.random); answered = false; hearing = 'changed'; $('ab').disabled = false; applyHearing();
    [...$('answers').children].forEach((b) => { b.disabled = false; b.classList.remove('primary'); });
    $('q').textContent = 'Something is ' + (OPT().mode === 'boost' ? 'boosted' : OPT().mode === 'cut' ? 'cut' : 'boosted or cut') + '. Which band?'; $('fbk').textContent = '';
  }
  function answer(i) {
    if (!cur) return;
    if (answered) { /* after the answer, the buttons are for listening to each band */
      setEq(i, cur.db); hearing = 'changed'; $('ab').textContent = 'Hearing: the changed sound'; $('fbk').textContent = 'Playing ' + BANDS[i].name + ' (' + BANDS[i].hz + ') ' + (cur.db > 0 ? 'boosted' : 'cut') + ' by ' + Math.abs(cur.db) + ' dB.'; return;
    }
    answered = true; total++; const ok = i === cur.band; if (ok) right++;
    $('fbk').textContent = (ok ? 'Yes. ' : 'Not quite. ') + 'It was ' + BANDS[cur.band].name + ' (' + BANDS[cur.band].hz + '), ' + (cur.db > 0 ? 'boosted' : 'cut') + ' by ' + Math.abs(cur.db) + ' dB. ' + (ok ? '' : 'You chose ' + BANDS[i].name + '. ') + 'Press the band buttons to hear each one.';
    $('tally').textContent = 'This session: ' + right + ' of ' + total + ' right. Nothing is saved.';
    [...$('answers').children].forEach((b) => b.classList.toggle('primary', +b.dataset.band === cur.band));
  }
  $('play').onclick = () => { if (playing) { stop(); } else { start(); if (cur) applyHearing(); } };
  $('next').onclick = next;
  $('ab').onclick = () => { hearing = hearing === 'changed' ? 'plain' : 'changed'; applyHearing(); };
  ['nb', 'mode', 'amt'].forEach((id) => { $(id).onchange = () => { if (id === 'nb') buildAnswers(); cur = null; answered = false; $('ab').disabled = true; if (filt) setEq(null, 0); $('q').textContent = 'Settings changed. Press New question.'; $('fbk').textContent = ''; }; });
  $('src').onchange = () => { if (playing) { start(); if (cur) applyHearing(); } };
  Q.hook($('drop'), async (f) => {
    $('q').textContent = 'Reading ' + f.name + '…';
    try { userBuf = await Q.decode(f); } catch (e) { $('q').textContent = 'Could not read that file: ' + ((e && e.message) || 'unknown error'); return; }
    $('srcfile').disabled = false; $('src').value = 'file'; $('q').textContent = 'Using ' + f.name + '. Press Play, then New question.'; if (playing) { start(); if (cur) applyHearing(); }
  });
  window.addEventListener('pagehide', stop);
  buildAnswers();
  if (/[?&]gvtest\b/.test(location.search)) window.__ear = { BANDS, bandsFor, pick, makeLoop, makePink, setEq, next, answer, graph, get cur() { return cur; }, set cur(v) { cur = v; }, get filt() { return filt; }, get tally() { return [right, total]; }, get playing() { return playing; } };
})();
