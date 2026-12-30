/* GoVibeMix — loudness match: bring several files to one LUFS target (BS.1770), peaks held at -1 dB true peak. Everything runs on this device. */
(() => {
  const Q = window.GVQuick, M = window.GVMaster, $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; };
  let first = null, name = 'audio';
  const target = () => +$('target').value;
  const num = (x) => x.toFixed(1).replace('-', '−');
  /* the mastering maths runs in a worker so the page stays responsive */
  const inWorker = (chans, rate, opts) => new Promise((res, rej) => {
    const w = new Worker('js/master-worker.js');
    w.onmessage = (e) => { w.terminate(); if (e.data.error) rej(new Error(e.data.error)); else res(e.data); };
    w.onerror = () => { w.terminate(); rej(new Error('this browser could not measure the file')); };
    w.postMessage({ op: 'master', chans, rate, opts }, chans.map((c) => c.buffer));
  });
  async function match(b, to) {
    const copy = () => [...Array(Math.min(2, b.numberOfChannels))].map((_, i) => b.getChannelData(i).slice());
    const was = M.loudness(copy(), b.sampleRate).lufs;
    if (!isFinite(was)) return { chs: copy(), rate: b.sampleRate, note: 'Too quiet or short to measure, saved as it was' };
    const r = await inWorker(copy(), b.sampleRate, { targetLufs: to, ceiling: -1, glue: 0 }), now = r.result.lufs;
    const note = 'Was ' + num(was) + ', now ' + num(now) + ' LUFS' + (Math.abs(now - to) > 0.5 ? ' (held back by its peaks)' : r.maxReduction > 1 ? ' (peaks limited)' : '');
    return { chs: r.chans, rate: b.sampleRate, note, was, now };
  }
  const batch = Q.batch({ host: $('work'), about: 'Every one is brought to the target above.', say, settings: target, format: () => $('fmt').value, suffix: () => ' matched', zipName: 'GoVibeMix loudness.zip', work: (b, to) => match(b, to) });
  /* listen before saving: the first 30 seconds, original or matched (single file only) */
  let dec = null, mcache = null, pn = null, src = null, busyP = false;
  const stopP = () => { try { if (src) src.stop(); } catch (_) { /* ended */ } src = null; $('play').textContent = '▶ Hear matched'; $('orig').textContent = 'Hear the original'; };
  async function preview(original) {
    if (busyP || !first) return; const was = src ? src.original : null; stopP(); if (was === original) return;
    busyP = true; const c = Q.AC(); c.resume();
    try {
      if (!dec || dec.file !== first) { say('Reading…'); dec = { file: first, b: await Q.decode(first) }; mcache = null; }
      const b = dec.b, n = Math.min(b.length, Math.round(30 * b.sampleRate)); let chs;
      if (original) chs = [...Array(Math.min(2, b.numberOfChannels))].map((_, i) => b.getChannelData(i).slice(0, n));
      else { const to = target(); if (!mcache || mcache.to !== to) { say('Measuring…'); await new Promise((r) => setTimeout(r, 20)); mcache = { to, out: await match(b, to) }; } chs = mcache.out.chs.map((d) => d.slice(0, n)); say(mcache.out.note + '. This is the first 30 seconds.'); }
      const nb = c.createBuffer(chs.length, chs[0].length, b.sampleRate); chs.forEach((d, i) => nb.copyToChannel(d, i));
      const s = c.createBufferSource(); s.buffer = nb; s.connect(c.destination); s.original = original; src = s; s.onended = () => { if (src === s) stopP(); }; s.start(); $(original ? 'orig' : 'play').textContent = '❚❚ Stop';
      if (original) say('Playing the original, the first 30 seconds.');
    } catch (e) { say('Could not play: ' + e.message); } finally { busyP = false; }
  }
  async function open(f, all) {
    const many = all && all.length > 1 ? all : null; first = many ? null : f; name = Q.clean(f.name);
    batch.set(many); stopP(); $('go').classList.toggle('hidden', !!many); $('pv').classList.toggle('hidden', !!many); $('work').classList.remove('hidden'); $('drop').classList.add('hidden'); say(many ? 'Choose a target, then press the button below.' : f.name + ' chosen.');
  }
  async function save() {
    if (!first) return; $('go').disabled = true; if (window.GVAwake) GVAwake.set('loudness', true); say('Measuring…');
    try {
      const b = await Q.decode(first); await new Promise((r) => setTimeout(r, 20));
      const out = await match(b, target()), f = $('fmt').value, blob = await Q.encode(out.chs, out.rate, f, 192, (x) => say('Encoding MP3… ' + Math.round(x * 100) + '%'));
      Q.save(blob, name + ' matched.' + f); say(out.note + '. Saved ' + name + ' matched.' + f + '.');
    } catch (e) { say('Could not save: ' + e.message); } finally { $('go').disabled = false; if (window.GVAwake) GVAwake.set('loudness', false); }
  }
  Q.hook($('drop'), open);
  $('play').onclick = () => preview(false); $('orig').onclick = () => preview(true); $('target').onchange = stopP; $('go').onclick = save; $('again').onclick = () => { stopP(); first = null; dec = null; mcache = null; batch.set(null); $('work').classList.add('hidden'); $('drop').classList.remove('hidden'); say(''); };
  if (/[?&]gvtest\b/.test(location.search)) window.__loud = { preview, get playing() { return !!src; }, open, match, save, batch };
})();
