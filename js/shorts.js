/* GoVibeMix: Shorts maker. Finds the liveliest moments of a long video from its sound (and, if asked, its movement), fits one to a
   tall 9:16 frame with a title and captions, and records it as a short clip. Everything stays on this device. */
(() => {
  const Q = window.GVQuick, $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; };
  const STEP = 0.5, clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const TYPES = ['video/mp4;codecs=avc1.42E01E,mp4a.40.2', 'video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'];

  /* energy: one number per STEP seconds. Score of a window = mean level plus how much it changes, so busy beats flat loud noise. */
  function energyOf(buf) {
    const ch = buf.getChannelData(0), n = Math.floor(buf.duration / STEP), per = Math.floor(buf.sampleRate * STEP), out = new Float32Array(n);
    for (let i = 0; i < n; i++) { let s = 0; const a = i * per; for (let j = 0; j < per; j += 4) { const v = ch[a + j] || 0; s += v * v; } out[i] = Math.sqrt(s / (per / 4)); }
    return out;
  }
  const norm = (a) => { let m = 0; for (const v of a) m = Math.max(m, v); return m ? Array.from(a, (v) => v / m) : Array.from(a); };
  /* e: array of levels, one per `step` seconds. Returns up to `count` non overlapping windows, best first: { start, end, score }. */
  function findHighlights(e, step, len, count) {
    const w = Math.max(1, Math.round(len / step)), n = e.length; if (!n) return [];
    const L = Math.min(w, n), sc = [];
    for (let i = 0; i + L <= n; i++) { let s = 0, s2 = 0; for (let k = i; k < i + L; k++) { s += e[k]; s2 += e[k] * e[k]; } const m = s / L, sd = Math.sqrt(Math.max(0, s2 / L - m * m)); sc.push({ i, score: m + sd }); }
    const out = [], taken = [];
    sc.slice().sort((a, b) => b.score - a.score).forEach((c) => {
      if (out.length >= count || taken.some((t) => c.i < t + L && c.i + L > t)) return;
      taken.push(c.i); out.push({ start: c.i * step, end: (c.i + L) * step, score: c.score });
    });
    return out;
  }
  const toSec = (s) => { const p = s.replace(',', '.').split(':').map(parseFloat); return p.length === 3 ? p[0] * 3600 + p[1] * 60 + p[2] : p.length === 2 ? p[0] * 60 + p[1] : p[0]; };
  /* SRT or VTT text to [{ a, b, text }] in seconds of the source video */
  function parseSub(txt) {
    const out = [], blocks = txt.replace(/\r/g, '').replace(/^﻿/, '').split(/\n\s*\n/);
    blocks.forEach((b) => {
      const lines = b.split('\n'), k = lines.findIndex((l) => l.includes('-->')); if (k < 0) return;
      const m = lines[k].match(/([\d:.,]+)\s*-->\s*([\d:.,]+)/); if (!m) return;
      const text = lines.slice(k + 1).join(' ').replace(/<[^>]+>/g, '').trim(); if (text) out.push({ a: toSec(m[1]), b: toSec(m[2]), text });
    });
    return out;
  }
  /* typed lines "m:ss text", relative to the clip; each lasts until the next one (or 3 seconds) */
  function typedLines(txt, clipLen) {
    const rows = []; txt.split('\n').forEach((l) => { const m = l.trim().match(/^(\d+(?::\d+)*(?:[.,]\d+)?)\s+(.+)$/); if (m) rows.push({ a: toSec(m[1]), text: m[2] }); });
    rows.sort((x, y) => x.a - y.a); return rows.map((r, i) => ({ a: r.a, b: Math.min(clipLen, i + 1 < rows.length ? rows[i + 1].a : r.a + 3), text: r.text }));
  }

  let fileRef = null, v = null, url = null, name = 'video', dur = 0, start = 0, ac = null, srcNode = null, spk = null, dest = null, subs = [], energy = null, busy = false, raf = 0, ending = 0, hold = false;
  const cv = $('cv'), g = cv.getContext('2d'), tiny = document.createElement('canvas'), tg = tiny.getContext('2d'), mid = document.createElement('canvas'), mg = mid.getContext('2d');
  const len = () => +$('len').value, clipLen = () => Math.min(len(), Math.max(0.5, dur - start));
  const size = () => { const h = +$('res').value === 1080 ? 1920 : 1280; return [h * 9 / 16, h]; };
  const caps = () => typedLines($('caps').value, clipLen()).concat(subs.filter((s) => s.b > start && s.a < start + clipLen()).map((s) => ({ a: Math.max(0, s.a - start), b: Math.min(clipLen(), s.b - start), text: s.text })));
  const capAt = (t) => { const c = caps().filter((x) => t >= x.a && t < x.b); return c.length ? c[c.length - 1].text : ''; };

  function wrap(g2, text, maxW) { const words = text.split(/\s+/), lines = []; let cur = ''; words.forEach((w) => { const t = cur ? cur + ' ' + w : w; if (g2.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t; }); if (cur) lines.push(cur); return lines; }
  function drawText(text, y, size2, W, anchor) {
    g.font = '800 ' + size2 + 'px system-ui, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round'; g.lineWidth = size2 * 0.22; g.strokeStyle = '#000'; g.fillStyle = '#fff';
    const ls = wrap(g, text, W * 0.86).slice(0, 4), lh = size2 * 1.2, y0 = anchor === 'bottom' ? y - (ls.length - 1) * lh : y;
    ls.forEach((l, i) => { g.strokeText(l, W / 2, y0 + i * lh); g.fillText(l, W / 2, y0 + i * lh); });
  }
  function paint(t) {
    const W = cv.width, H = cv.height; g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
    if (v && v.readyState >= 2) {
      const vw = v.videoWidth, vh = v.videoHeight; g.imageSmoothingQuality = 'high';
      if ($('fit').value === 'fill') { const s = Math.max(W / vw, H / vh), w = vw * s, h = vh * s; g.drawImage(v, (W - w) * (+$('cx').value / 100), (H - h) / 2, w, h); }
      else {
        const tw = Math.max(8, Math.round(W / 48)), th = Math.max(8, Math.round(H / 48)); tiny.width = tw; tiny.height = th; mid.width = Math.max(8, tw * 4); mid.height = Math.max(8, th * 4);
        const sb = Math.max(W / vw, H / vh); tg.drawImage(v, (tw - vw * sb * tw / W) / 2, (th - vh * sb * th / H) / 2, vw * sb * tw / W, vh * sb * th / H); mg.drawImage(tiny, 0, 0, mid.width, mid.height); g.drawImage(mid, 0, 0, W, H);
        g.fillStyle = 'rgba(0,0,0,.35)'; g.fillRect(0, 0, W, H); const s = Math.min(W / vw, H / vh); g.drawImage(v, (W - vw * s) / 2, (H - vh * s) / 2, vw * s, vh * s);
      }
    }
    const tt = $('title').value.trim(); if (tt) drawText(tt, H * 0.1, W * 0.075, W, 'top');
    const c = capAt(t); if (c) drawText(c, H * 0.82, W * 0.058, W, 'bottom');
  }
  const here = () => (v ? clamp(v.currentTime - start, 0, clipLen()) : 0);
  function loop() { paint(here()); if (v && !v.paused && v.currentTime >= start + clipLen() - 0.02) { v.pause(); if (!busy) { $('play').textContent = 'Play preview'; ending = 0; } return; } raf = requestAnimationFrame(loop); }
  const seek = (t) => new Promise((res) => { if (Math.abs(v.currentTime - t) < 0.02) return res(); const f = () => { v.removeEventListener('seeked', f); res(); }; v.addEventListener('seeked', f); v.currentTime = t; setTimeout(res, 3000); });

  async function fixDuration() { /* recordings from MediaRecorder have no length in their header */
    if (isFinite(v.duration)) return v.duration;
    await new Promise((r) => { const f = () => { v.removeEventListener('timeupdate', f); r(); }; v.addEventListener('timeupdate', f); v.currentTime = 1e9; setTimeout(r, 4000); });
    const d = v.duration; v.currentTime = 0; return isFinite(d) ? d : 0;
  }
  async function open(f) {
    stopAll(); $('info').textContent = 'Reading ' + f.name + '…'; if (url) URL.revokeObjectURL(url);
    v = document.createElement('video'); v.muted = false; v.playsInline = true; v.preload = 'auto'; url = URL.createObjectURL(f); v.src = url; srcNode = null;
    try { await new Promise((res, rej) => { v.onloadeddata = res; v.onerror = () => rej(new Error('This browser cannot play that video.')); }); } catch (e) { $('info').textContent = e.message; return; }
    dur = await fixDuration(); if (!dur) { $('info').textContent = 'Could not find the length of that video.'; return; }
    fileRef = f; name = Q.clean(f.name); energy = null; subs = []; start = 0; $('start').value = 0; $('cands').textContent = ''; $('fstat').textContent = ''; $('work').classList.remove('hidden');
    $('info').textContent = name + ', ' + Q.fmt(dur) + ', ' + v.videoWidth + ' by ' + v.videoHeight; sizeCanvas(); await seek(0); paint(0); readout();
  }
  function sizeCanvas() { const [w, h] = size(); cv.width = Math.round(w / 2) * 2; cv.height = h; }
  function readout() { $('sout').textContent = Q.fmt(start) + ' to ' + Q.fmt(start + clipLen()); $('xwrap').classList.toggle('hidden', $('fit').value !== 'fill'); $('xout').textContent = +$('cx').value === 50 ? 'centre' : $('cx').value + '%'; }
  const setStart = async (t) => { start = clamp(t, 0, Math.max(0, dur - Math.min(len(), dur))); $('start').value = Math.round(dur > len() ? start / (dur - len()) * 1000 : 0); readout(); stopPlay(); await seek(start); paint(0); };

  async function motionOf() { /* one small picture per second, difference from the one before */
    const c = document.createElement('canvas'); c.width = 32; c.height = 18; const x = c.getContext('2d'), out = []; let prev = null;
    for (let t = 0; t < dur; t += 1) {
      await seek(t); x.drawImage(v, 0, 0, 32, 18); const d = x.getImageData(0, 0, 32, 18).data; let s = 0; if (prev) for (let i = 0; i < d.length; i += 4) s += Math.abs(d[i] - prev[i]) + Math.abs(d[i + 1] - prev[i + 1]) + Math.abs(d[i + 2] - prev[i + 2]);
      out.push(s); prev = d; if (t % 10 === 0) $('fstat').textContent = 'Looking at movement… ' + Math.round(t / dur * 100) + '%';
    }
    return out;
  }
  async function find() {
    if (!v) return; stopPlay(); $('find').disabled = true; $('cands').textContent = '';
    try {
      let e = null;
      if (!energy) { $('fstat').textContent = 'Listening to the sound…'; try { energy = norm(energyOf(await Q.decode(fileRef))); } catch (_) { energy = null; } }
      e = energy;
      if ($('motion').checked) { const m = norm(await motionOf()), out = new Array(Math.floor(dur / STEP)).fill(0).map((_, i) => (m[Math.floor(i * STEP)] || 0)); e = e ? out.map((x, i) => (x + (e[i] || 0)) / 2) : out; }
      if (!e) { $('fstat').textContent = 'No sound could be read. Tick "Also look at movement" and try again.'; return; }
      const found = findHighlights(e, STEP, len(), 5); show(found);
      $('fstat').textContent = found.length ? 'Found ' + found.length + ' moments. Press one to jump to it.' : 'The video is shorter than one clip. Move the start slider to choose a part.';
    } finally { $('find').disabled = false; }
  }
  function show(found) {
    const ol = $('cands'); ol.textContent = '';
    found.forEach((c, i) => { const li = document.createElement('li'), b = document.createElement('button'); b.className = 'btn'; b.type = 'button'; b.textContent = (i + 1) + '. ' + Q.fmt(c.start) + ' to ' + Q.fmt(c.end) + (i === 0 ? ' (liveliest)' : ''); b.onclick = () => setStart(c.start); li.appendChild(b); ol.appendChild(li); });
    if (found[0]) setStart(found[0].start);
  }

  function audioGraph() {
    if (srcNode) return; ac = new (window.AudioContext || window.webkitAudioContext)(); srcNode = ac.createMediaElementSource(v); dest = ac.createMediaStreamDestination(); spk = ac.createGain();
    srcNode.connect(dest); srcNode.connect(spk); spk.connect(ac.destination);
  }
  function stopPlay() { cancelAnimationFrame(raf); if (v) v.pause(); $('play').textContent = 'Play preview'; }
  function stopAll() { stopPlay(); busy = false; }
  async function play() {
    if (!v) return; if (!$('play').textContent.startsWith('Play')) { stopPlay(); return; }
    audioGraph(); if (ac.state === 'suspended') await ac.resume(); spk.gain.value = 1; await seek(start); await v.play(); $('play').textContent = 'Stop'; cancelAnimationFrame(raf); raf = requestAnimationFrame(loop);
  }
  async function save() {
    if (!v || busy) return; const type = TYPES.find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)); if (!type) return say('This browser cannot record video, so it cannot save the clip.');
    busy = true; stopPlay(); $('save').disabled = true; audioGraph(); if (ac.state === 'suspended') await ac.resume(); spk.gain.value = 0;
    try {
      const T = clipLen(); await seek(start); paint(0);
      const stream = cv.captureStream(30); dest.stream.getAudioTracks().forEach((t) => stream.addTrack(t));
      const rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: +$('res').value === 1080 ? 8e6 : 5e6 }), ch = []; rec.ondataavailable = (e) => e.data.size && ch.push(e.data);
      const done = new Promise((r) => { rec.onstop = r; }); if (window.GVAwake) GVAwake.set('shorts', true);
      rec.start(250); await v.play(); cancelAnimationFrame(raf);
      await new Promise((res) => { (function f() { paint(here()); say('Recording… ' + Math.min(100, Math.round(here() / T * 100)) + '%'); if (!busy || v.paused || v.currentTime >= start + T - 0.02) res(); else raf = requestAnimationFrame(f); })(); });
      v.pause(); rec.stop(); await done; paint(0);
      const mp4 = type.startsWith('video/mp4'), blob = new Blob(ch, { type: mp4 ? 'video/mp4' : 'video/webm' }); Q.save(blob, name + ' short.' + (mp4 ? 'mp4' : 'webm'));
      say('Saved ' + name + ' short.' + (mp4 ? 'mp4' : 'webm') + ' (' + Math.round(T) + ' seconds).'); last = { size: blob.size, type: blob.type };
    } catch (e) { say('Could not save the clip: ' + ((e && e.message) || 'unknown error')); }
    finally { busy = false; spk.gain.value = 1; $('save').disabled = false; if (window.GVAwake) GVAwake.set('shorts', false); }
  }
  let last = null;
  Q.hook($('drop'), open);
  $('find').onclick = find; $('play').onclick = play; $('save').onclick = save;
  $('start').oninput = () => setStart(+$('start').value / 1000 * Math.max(0, dur - Math.min(len(), dur)));
  $('len').onchange = () => { setStart(start); $('cands').textContent = ''; $('fstat').textContent = 'Length changed. Press Find moments again.'; };
  ['fit', 'cx', 'title', 'caps'].forEach((id) => { $(id).addEventListener('input', () => { readout(); if (v && $('play').textContent.startsWith('Play')) paint(here()); }); });
  $('res').onchange = () => { sizeCanvas(); paint(here()); };
  $('subfile-b').onclick = () => $('subfile').click();
  $('subfile').onchange = async () => { const f = $('subfile').files[0]; $('subfile').value = ''; if (!f) return; subs = parseSub(await f.text()); say(subs.length ? 'Loaded ' + subs.length + ' subtitle lines. Times are taken from the source video.' : 'No subtitle lines were found in that file.'); paint(here()); };
  window.addEventListener('pagehide', stopAll);
  if (/[?&]gvtest\b/.test(location.search)) window.__sh = { findHighlights, parseSub, typedLines, energyOf, open, find, setStart, save, get start() { return start; }, get dur() { return dur; }, get last() { return last; }, caps, capAt, get busy() { return busy; } };
})();
