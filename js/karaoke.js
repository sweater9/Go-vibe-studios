/* GoVibeMix — karaoke maker. Splits a song with the stem worker, then mixes the parts with the voice turned down. Signal processing, not AI; everything runs on this device. */
(() => {
  const Q = window.GVQuick, $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; };
  const MAX_SECS = 300;
  let buf = null, parts = null, name = 'song', worker = null, src = null, voiceGain = null, run = 0;
  const level = () => +$('voice').value / 100;
  const readout = () => { $('vv').textContent = $('voice').value + '%'; if (voiceGain) voiceGain.gain.value = level(); };
  function stop() { try { if (src) src.forEach((s) => s.stop()); } catch (_) { /* ended */ } src = null; voiceGain = null; $('play').textContent = '▶ Preview'; $('orig').textContent = 'Hear the original'; }
  function reset() { run++; stop(); if (worker) worker.terminate(); worker = null; buf = parts = null; $('work').classList.add('hidden'); $('drop').classList.remove('hidden'); say(''); }
  function split(b) {
    return new Promise((res, rej) => {
      const L = new Float32Array(b.getChannelData(0)), R = new Float32Array(b.getChannelData(b.numberOfChannels > 1 ? 1 : 0));
      const w = (worker = new Worker('js/stems-worker.js'));
      w.onerror = () => { w.terminate(); rej(new Error('splitting failed in this browser')); };
      w.onmessage = (e) => {
        const m = e.data; if (m.progress != null) return say('Splitting… ' + Math.round(m.progress * 100) + '%');
        if (!m.done) return; const o = m.out, voice = o.vocals, sum = (a, c, d) => { const x = new Float32Array(a.length); for (let i = 0; i < x.length; i++) x[i] = a[i] + c[i] + d[i]; return x; };
        w.terminate(); res({ rate: b.sampleRate, voice, mono: m.mono, backing: [sum(o.bass, o.drumsL, o.musicL), sum(o.bass, o.drumsR, o.musicR)] });
      };
      w.postMessage({ L, R, sr: b.sampleRate }, [L.buffer, R.buffer]);
    });
  }
  async function open(f) {
    reset(); const me = run; $('drop').classList.add('hidden');
    try {
      say('Reading ' + f.name + '…'); const b = await Q.decode(f); if (me !== run) return;
      if (b.duration > MAX_SECS) throw new Error('songs can be up to 5 minutes here. Trim it in the Audio cutter first');
      say('Splitting… 0%'); const p = await split(b); if (me !== run) return;
      buf = b; parts = p; name = Q.clean(f.name); $('name').textContent = name + ' · ' + Q.fmt(b.duration); $('work').classList.remove('hidden'); readout();
      say(p.mono ? 'Ready, but this file looks mono, so much of the music will drop with the voice. A stereo file works better.' : 'Ready. Press Preview to listen.');
    } catch (e) { if (me !== run) return; $('drop').classList.remove('hidden'); say('Could not use that file: ' + ((e && e.message) || 'unknown error') + '.'); }
  }
  /* the saved mix: backing plus the voice at the chosen level, turned down only if it would clip */
  function mix(v = level()) {
    const chs = parts.backing.map((c) => { const o = new Float32Array(c.length); for (let i = 0; i < c.length; i++) o[i] = c[i] + parts.voice[i] * v; return o; });
    let m = 0; chs.forEach((c) => { for (let i = 0; i < c.length; i++) { const a = Math.abs(c[i]); if (a > m) m = a; } });
    if (m > 1) chs.forEach((c) => { for (let i = 0; i < c.length; i++) c[i] /= m; });
    return chs;
  }
  function play(original) {
    const was = src ? src.original : null; stop(); if (was === original) return; /* the same button stops it */
    const c = Q.AC(); c.resume();
    const make = (chs) => { const b = c.createBuffer(chs.length, chs[0].length, parts.rate); chs.forEach((d, i) => b.copyToChannel(d, i)); const s = c.createBufferSource(); s.buffer = b; return s; };
    if (original) { const s = c.createBufferSource(); s.buffer = buf; s.connect(c.destination); src = [s]; }
    else { const a = make(parts.backing), v = make([parts.voice]); voiceGain = c.createGain(); voiceGain.gain.value = level(); a.connect(c.destination); v.connect(voiceGain); voiceGain.connect(c.destination); src = [a, v]; }
    src.original = original; const mine = src; const at = c.currentTime + 0.05; src.forEach((s) => s.start(at)); src[0].onended = () => { if (src === mine) stop(); };
    $(original ? 'orig' : 'play').textContent = '❚❚ Stop';
  }
  async function save() {
    if (!parts) return; $('go').disabled = true; if (window.GVAwake) GVAwake.set('karaoke', true); say('Processing…'); await new Promise((r) => setTimeout(r, 20));
    try { const f = $('fmt').value, blob = await Q.encode(mix(), parts.rate, f, 192, (x) => say('Encoding MP3… ' + Math.round(x * 100) + '%')); Q.save(blob, name + ' karaoke.' + f); say('Saved ' + name + ' karaoke.' + f + '.'); }
    catch (e) { say('Could not save: ' + e.message); } finally { $('go').disabled = false; if (window.GVAwake) GVAwake.set('karaoke', false); }
  }
  Q.hook($('drop'), open);
  $('voice').addEventListener('input', readout); readout();
  $('play').onclick = () => play(false); $('orig').onclick = () => play(true); $('go').onclick = save; $('again').onclick = reset;
  if (/[?&]gvtest\b/.test(location.search)) window.__kar = { open, mix, get parts() { return parts; } };
})();
