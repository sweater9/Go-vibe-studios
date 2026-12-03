/* GoVibeMix — video splitter and resizer: cut a video into parts of up to 60 seconds and fit each to one or more shapes.
 * Everything stays on this device. Fast export uses WebCodecs with the MIT licensed muxers in js/vendor; otherwise each part is recorded as it plays. */
(() => {
  const P = window.GVParts, Q = window.GVQuick, $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; };
  const SIZES = { '16:9': [1920, 1080], '9:16': [1080, 1920], '1:1': [1080, 1080], '4:5': [1080, 1350] };
  const QUAL = { low: 2.5e6, std: 5e6, high: 12e6 }, SR = 48000, MAX_SOUND_BYTES = 250 * 1024 * 1024, MAX_SOUND_SECONDS = 15 * 60, MAX_ZIP = 1024 * 1024 * 1024;
  const TYPES = ['video/mp4;codecs=avc1.42E01E,mp4a.40.2', 'video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'];
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const cv = $('cv'), g = cv.getContext('2d'), tiny = document.createElement('canvas'), tg = tiny.getContext('2d'), mid = document.createElement('canvas'), mg = mid.getContext('2d');
  const pos = {}; const at = (shape) => (pos[shape] = pos[shape] || { x: 0.5, y: 0.5 });
  let ac = null, v = null, url = null, file = null, name = 'video', source = null, spk = null, recDest = null, sound, busy = false, cancelled = false, results = [], raf = 0, playEnd = null, seekMisses = 0;

  const parts = P.mount($('parts'), { position: () => +$('pos').value, onChange: () => { stopPlay(); count(); }, onPlay: (i) => (parts.playing === i ? stopPlay() : playPart(i)) });
  const shapes = () => [...document.querySelectorAll('input[name=shape]:checked')].map((x) => x.value);
  const dims = (shape, res) => {
    if (shape !== 'original') { const [w, h] = SIZES[shape], k = res / 1080; return [Math.round(w * k / 2) * 2, Math.round(h * k / 2) * 2]; }
    const w = v ? v.videoWidth : 1280, h = v ? v.videoHeight : 720, k = Math.min(1, res / Math.min(w, h), res * 16 / 9 / Math.max(w, h));
    return [Math.max(2, Math.round(w * k / 2) * 2), Math.max(2, Math.round(h * k / 2) * 2)];
  };
  const settings = () => ({ shapes: shapes(), res: +$('res').value, fit: $('fit').value, fps: +$('fps').value, q: $('q').value, format: $('vfmt').value, mode: $('mode').value });

  /* ---------- drawing ---------- */
  function paint(shape, fit) {
    const W = cv.width, H = cv.height; g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
    if (!v || v.readyState < 2) return;
    const vw = v.videoWidth, vh = v.videoHeight; g.imageSmoothingQuality = 'high';
    if (shape === 'original') return g.drawImage(v, 0, 0, W, H);
    if (fit === 'fill') { const s = Math.max(W / vw, H / vh), w = vw * s, h = vh * s, p = at(shape); return g.drawImage(v, (W - w) * p.x, (H - h) * p.y, w, h); }
    if (fit === 'blur') {                   // shrinking and enlarging blurs in every browser, including those without canvas filters
      const tw = Math.max(8, Math.round(W / 48)), th = Math.max(8, Math.round(H / 48));
      if (tiny.width !== tw || tiny.height !== th) { tiny.width = tw; tiny.height = th; mid.width = tw * 6; mid.height = th * 6; }
      const s = Math.max(tw / vw, th / vh); tg.drawImage(v, (tw - vw * s) / 2, (th - vh * s) / 2, vw * s, vh * s);
      mg.imageSmoothingQuality = 'high'; mg.drawImage(tiny, 0, 0, mid.width, mid.height); g.drawImage(mid, 0, 0, W, H); g.fillStyle = 'rgba(0, 0, 0, 0.35)'; g.fillRect(0, 0, W, H);
    }
    const s = Math.min(W / vw, H / vh), w = vw * s, h = vh * s; g.drawImage(v, (W - w) / 2, (H - h) / 2, w, h);
  }
  const shown = () => $('pshape').value || 'original';
  /* how far the filled picture spills past the frame on each side, in canvas pixels */
  const spill = () => { if (!v || $('fit').value !== 'fill' || shown() === 'original') return [0, 0]; const s = Math.max(cv.width / v.videoWidth, cv.height / v.videoHeight); return [v.videoWidth * s - cv.width, v.videoHeight * s - cv.height]; };
  function preview() {
    if (!v || busy) return;
    const [W, H] = dims(shown(), +$('res').value); if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    paint(shown(), $('fit').value);
  }
  function refresh() {
    const list = shapes(), sel = $('pshape'), was = sel.value;
    sel.replaceChildren(...(list.length ? list : ['original']).map((s) => { const o = document.createElement('option'); o.value = s; o.textContent = s === 'original' ? 'Original' : s; return o; }));
    if ([...sel.options].some((o) => o.value === was)) sel.value = was;
    cropUi(); preview(); count();
  }
  function cropUi() {
    preview(); const [ox, oy] = spill(), p = at(shown());
    $('crop').classList.toggle('hidden', ox < 1 && oy < 1);
    $('cx').value = Math.round(p.x * 100); $('cy').value = Math.round(p.y * 100); $('cx').disabled = ox < 1; $('cy').disabled = oy < 1;
    cv.classList.toggle('drag', ox >= 1 || oy >= 1);
  }
  function count() {
    const n = parts.chosen.length * shapes().length;
    $('go').textContent = n ? 'Make ' + n + (n === 1 ? ' video' : ' videos') : 'Make the videos'; $('go').disabled = busy || !n || !v;
  }
  document.querySelectorAll('input[name=shape]').forEach((x) => { x.onchange = refresh; });
  $('pshape').onchange = cropUi; $('fit').onchange = cropUi; $('res').onchange = preview;
  $('cx').oninput = () => { at(shown()).x = $('cx').value / 100; preview(); }; $('cy').oninput = () => { at(shown()).y = $('cy').value / 100; preview(); };
  let drag = null;
  cv.addEventListener('pointerdown', (e) => { const [ox, oy] = spill(); if (busy || (ox < 1 && oy < 1)) return; const p = at(shown()); drag = { x: e.clientX, y: e.clientY, px: p.x, py: p.y, k: cv.width / cv.getBoundingClientRect().width, ox, oy }; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener('pointermove', (e) => {
    if (!drag) return; const p = at(shown());
    if (drag.ox >= 1) p.x = clamp(drag.px - (e.clientX - drag.x) * drag.k / drag.ox, 0, 1);
    if (drag.oy >= 1) p.y = clamp(drag.py - (e.clientY - drag.y) * drag.k / drag.oy, 0, 1);
    $('cx').value = Math.round(p.x * 100); $('cy').value = Math.round(p.y * 100); preview();
  });
  ['pointerup', 'pointercancel'].forEach((k) => cv.addEventListener(k, () => { drag = null; }));
  $('pos').oninput = () => { if (!v || busy) return; stopPlay(); v.currentTime = +$('pos').value; };

  /* ---------- opening a video ---------- */
  function fixDuration(el) {   // recorded files often report an endless length until the end is reached
    return new Promise((res) => { let timer = 0; const done = () => { clearTimeout(timer); el.ontimeupdate = null; el.currentTime = 0; res(); }; el.ontimeupdate = done; el.currentTime = 1e101; timer = setTimeout(done, 3000); });
  }
  async function open(f) {
    const note = (t) => { $('load').textContent = t; };
    if (busy) return note('Wait for the videos to finish, or press Cancel.');
    note('Reading ' + f.name + '…'); stopPlay();
    const nu = URL.createObjectURL(f), el = document.createElement('video'); el.preload = 'auto'; el.playsInline = true; el.src = nu; $('vids').appendChild(el);
    try {
      await new Promise((res, rej) => { el.onloadedmetadata = res; el.onerror = () => rej(new Error('bad')); });
      if (!isFinite(el.duration)) await fixDuration(el);
      if (!isFinite(el.duration) || el.duration <= 0 || !el.videoWidth) throw new Error('bad');
    } catch (_) { el.remove(); URL.revokeObjectURL(nu); return note('Could not read "' + f.name + '". Try MP4 (H.264) or WebM.'); }
    if (v) { v.pause(); v.remove(); URL.revokeObjectURL(url); if (source) source.disconnect(); source = null; }
    v = el; url = nu; file = f; name = Q.clean(f.name); sound = undefined; Object.keys(pos).forEach((k) => delete pos[k]); clearResults();
    ['seeked', 'loadeddata'].forEach((k) => v.addEventListener(k, preview));
    $('work').classList.remove('hidden'); $('drop').classList.add('hidden'); $('again').classList.remove('hidden');
    $('pos').max = Math.max(0, v.duration - 0.05); $('pos').value = 0; parts.setDuration(v.duration);
    $('info').textContent = f.name + ' · ' + P.fmt(v.duration) + ', ' + v.videoWidth + ' × ' + v.videoHeight + '.'; note(''); say('');
    refresh(); await seek(Math.min(0.05, v.duration / 2)); preview();
  }
  Q.hook($('drop'), open); $('again').onclick = () => $('file').click();

  /* the video's sound goes to the speakers for the preview, and to the recorder while exporting */
  function audio() {
    if (!ac) { ac = new (window.AudioContext || window.webkitAudioContext)(); spk = ac.createGain(); spk.connect(ac.destination); recDest = ac.createMediaStreamDestination(); }
    if (!source) { source = ac.createMediaElementSource(v); source.connect(spk); source.connect(recDest); }
    return ac.resume();
  }
  const seek = (t) => new Promise((res) => {
    if (Math.abs(v.currentTime - t) < 0.002 && v.readyState >= 2) return res();
    const done = () => { v.removeEventListener('seeked', done); clearTimeout(timer); res(); }, timer = setTimeout(() => { seekMisses++; done(); }, 1500);
    v.addEventListener('seeked', done); v.currentTime = t;
  });
  function stopPlay() {
    cancelAnimationFrame(raf); if (playEnd == null) return;
    playEnd = null; v.pause(); if (parts && parts.playing >= 0) parts.mark(-1);
  }
  async function playPart(i) {
    const p = parts.all[i]; if (!v || busy || !p) return; stopPlay(); audio(); spk.gain.value = 1;
    playEnd = p.end; parts.mark(i); v.currentTime = p.start;
    try { await v.play(); } catch (_) { stopPlay(); return say('The browser would not play the video. Press Play again.'); }
    const tick = () => { if (playEnd == null) return; preview(); $('pos').value = v.currentTime; if (v.currentTime >= playEnd - 0.02 || v.ended) return stopPlay(); raf = requestAnimationFrame(tick); }; tick();
  }

  /* ---------- export ---------- */
  const nap = () => new Promise((r) => { const ch = new MessageChannel(); ch.port1.onmessage = () => { ch.port1.close(); r(); }; ch.port2.postMessage(0); });
  const loaded = {};
  const loadScript = (src) => new Promise((res, rej) => { if (loaded[src]) return res(); const sc = document.createElement('script'); sc.src = src; sc.onload = () => { loaded[src] = 1; res(); }; sc.onerror = () => rej(new Error('Could not load ' + src)); document.head.appendChild(sc); });
  const fastCapable = () => !!(window.VideoEncoder && window.AudioEncoder && window.VideoFrame && window.AudioData && window.OfflineAudioContext);
  /* the whole sound track, for fast export; null for long or large videos, or when it cannot be read, so that real time export keeps the sound instead */
  async function decodeSound() {
    if (sound !== undefined) return sound;
    if (file.size > MAX_SOUND_BYTES || v.duration > MAX_SOUND_SECONDS) return (sound = null);
    try { const oc = new OfflineAudioContext(2, 1, SR); sound = await oc.decodeAudioData(await file.arrayBuffer()); } catch (_) { sound = null; }
    return sound;
  }
  async function pickCodecs(want, W, H, fps, bitrate) {
    const tries = [], avc = W * H > 2228224 ? 'avc1.640033' : fps > 30 ? 'avc1.64002a' : 'avc1.640028';
    if (want !== 'webm') tries.push({ kind: 'mp4', v: avc, a: 'mp4a.40.2' });
    if (want !== 'mp4') tries.push({ kind: 'webm', v: 'vp09.00.40.08', a: 'opus', mv: 'V_VP9' }, { kind: 'webm', v: 'vp8', a: 'opus', mv: 'V_VP8' });
    for (const t of tries) {
      try {
        const a = await VideoEncoder.isConfigSupported({ codec: t.v, width: W, height: H, bitrate, framerate: fps }), b = await AudioEncoder.isConfigSupported({ codec: t.a, sampleRate: SR, numberOfChannels: 2, bitrate: 128000 });
        if (a.supported && b.supported) return t;
      } catch (_) { /* try the next one */ }
    }
    return null;
  }
  const bitrateFor = (s, W, H) => Math.round(QUAL[s.q] * Math.max(0.35, (W * H) / (1280 * 720)) * (s.fps > 30 ? 1.5 : 1));
  /* frames and sound made as quickly as the device can; null means "use real time instead" */
  async function exportFast(job, s, pcm, progress) {
    const [W, H] = dims(job.shape, s.res), fps = s.fps, bitrate = bitrateFor(s, W, H), T = job.end - job.start;
    let venc = null, aenc = null; const t0 = performance.now(); seekMisses = 0;
    try {
      const pick = await pickCodecs(s.format, W, H, fps, bitrate); if (!pick) return null;
      await loadScript(pick.kind === 'mp4' ? 'js/vendor/mp4-muxer.js' : 'js/vendor/webm-muxer.js');
      const M = pick.kind === 'mp4' ? window.Mp4Muxer : window.WebMMuxer, target = new M.ArrayBufferTarget();
      const muxer = new M.Muxer(pick.kind === 'mp4' ? { target, video: { codec: 'avc', width: W, height: H }, audio: { codec: 'aac', numberOfChannels: 2, sampleRate: SR }, fastStart: 'in-memory', firstTimestampBehavior: 'offset' }
        : { target, video: { codec: pick.mv, width: W, height: H, frameRate: fps }, audio: { codec: 'A_OPUS', numberOfChannels: 2, sampleRate: SR }, firstTimestampBehavior: 'offset' });
      let fail = null; const onErr = (e) => { fail = e; };
      const drain = async (enc, max) => { const t1 = performance.now(); while (enc.encodeQueueSize > max) { if (fail || enc.state === 'closed' || cancelled) return; if (performance.now() - t1 > 8000) throw new Error('The encoder stopped responding.'); await nap(); } };
      const within = (pr, ms) => Promise.race([pr, new Promise((_, rej) => setTimeout(() => rej(new Error('The encoder did not finish.')), ms))]);
      venc = new VideoEncoder({ output: (c, meta) => muxer.addVideoChunk(c, meta), error: onErr }); venc.configure({ codec: pick.v, width: W, height: H, bitrate, framerate: fps });
      aenc = new AudioEncoder({ output: (c, meta) => muxer.addAudioChunk(c, meta), error: onErr }); aenc.configure({ codec: pick.a, sampleRate: SR, numberOfChannels: 2, bitrate: 128000 });
      const a0 = Math.round(job.start * SR), total = Math.round(job.end * SR) - a0, L = pcm.getChannelData(0), R = pcm.numberOfChannels > 1 ? pcm.getChannelData(1) : L;
      for (let o = 0; o < total; o += 4800) {
        const n = Math.min(4800, total - o), buf = new Float32Array(n * 2); buf.set(L.subarray(a0 + o, a0 + o + n), 0); buf.set(R.subarray(a0 + o, a0 + o + n), n);     // past the end of the sound track stays silent
        const ad = new AudioData({ format: 'f32-planar', sampleRate: SR, numberOfFrames: n, numberOfChannels: 2, timestamp: Math.round(o / SR * 1e6), data: buf }); aenc.encode(ad); ad.close(); await drain(aenc, 16);
      }
      cv.width = W; cv.height = H;
      const frames = Math.max(1, Math.round(T * fps));
      for (let f = 0; f < frames; f++) {
        if (cancelled || fail) break;
        await seek(Math.min(job.start + (f + 0.25) / fps, v.duration - 0.001)); paint(job.shape, s.fit);
        const vf = new VideoFrame(cv, { timestamp: Math.round(f * 1e6 / fps), duration: Math.round(1e6 / fps) }); venc.encode(vf, { keyFrame: f % (fps * 2) === 0 }); vf.close(); await drain(venc, 12);
        if ((f === 15 || f === 45) && (performance.now() - t0) / 1000 / f * frames > T * 1.5 + 5) return null;     // slower than real time on this device
        if (f >= 10 && f <= 40 && seekMisses >= 6) return null;
        if (f % 5 === 0) { progress(f / frames); await nap(); }
      }
      if (cancelled || fail) return null;
      await within(venc.flush(), 30000); await within(aenc.flush(), 30000); if (fail) return null; muxer.finalize();
      return { blob: new Blob([target.buffer], { type: pick.kind === 'mp4' ? 'video/mp4' : 'video/webm' }), ext: pick.kind, fast: true };
    } catch (_) { return null; }
    finally { try { if (venc && venc.state !== 'closed') venc.close(); if (aenc && aenc.state !== 'closed') aenc.close(); } catch (_) { /* closed */ } }
  }
  /* the part is played once and recorded; the recorder waits until the picture is really moving, so parts start without a frozen moment */
  async function exportReal(job, s, progress) {
    if (!window.MediaRecorder || !cv.captureStream) throw new Error('This browser cannot record video. Try Chrome, Edge, Firefox or Safari.');
    const pool = s.format === 'auto' ? TYPES : TYPES.filter((t) => t.includes('/' + s.format)), mime = pool.find((t) => MediaRecorder.isTypeSupported(t));
    if (s.format !== 'auto' && !mime) throw new Error('This browser cannot make ' + s.format.toUpperCase() + ' files this way. Choose Automatic.');
    const [W, H] = dims(job.shape, s.res); cv.width = W; cv.height = H;
    await seek(job.start); paint(job.shape, s.fit);
    const stream = cv.captureStream(s.fps); recDest.stream.getAudioTracks().forEach((t) => stream.addTrack(t));
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: bitrateFor(s, W, H) } : { videoBitsPerSecond: bitrateFor(s, W, H) }), chunks = [];
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    const stopped = new Promise((r) => { rec.onstop = r; });
    let timer = 0, onHide = null;
    try {
      spk.gain.value = 0; rec.start(250); rec.pause();
      await v.play().catch(() => { throw new Error('The browser would not play the video. Press Make again.'); });
      rec.resume();
      await new Promise((res, rej) => {
        let last = -1, moved = performance.now();
        onHide = () => { if (document.hidden) { v.pause(); if (rec.state === 'recording') rec.pause(); } else { moved = performance.now(); v.play().then(() => { if (rec.state === 'paused') rec.resume(); }).catch(() => rej(new Error('Playback stopped while the page was hidden.'))); } };
        document.addEventListener('visibilitychange', onHide);
        const step = () => {
          if (cancelled) return res();
          if (document.hidden) { say('Paused because this page is hidden. Come back to it to continue.'); return; }
          paint(job.shape, s.fit);
          const t = v.currentTime; if (t !== last) { last = t; moved = performance.now(); }
          if (t >= job.end - 0.5 / s.fps || v.ended) return res();
          if (performance.now() - moved > 10000) return rej(new Error('The video stopped playing.'));
          progress(clamp((t - job.start) / (job.end - job.start), 0, 0.99));
        };
        timer = setInterval(step, 1000 / s.fps); step();
      });
    } finally {
      clearInterval(timer); if (onHide) document.removeEventListener('visibilitychange', onHide);
      v.pause(); try { rec.stop(); } catch (_) { /* stopped */ } await Promise.race([stopped, new Promise((r) => setTimeout(r, 10000))]);
      stream.getVideoTracks().forEach((t) => t.stop());
    }
    if (cancelled) return null;
    const type = rec.mimeType || mime || 'video/webm', blob = new Blob(chunks, { type });
    if (!blob.size) throw new Error('Nothing was recorded.');
    return { blob, ext: /mp4/.test(type) ? 'mp4' : 'webm', fast: false };
  }

  function clearResults() { results.forEach((r) => URL.revokeObjectURL(r.url)); results = []; $('results').replaceChildren(); $('zip').classList.add('hidden'); }
  function addResult(r) {
    r.url = URL.createObjectURL(r.blob); results.push(r);
    const li = document.createElement('li'), n = document.createElement('span'), size = document.createElement('span'), a = document.createElement('a');
    n.className = 'bname'; n.textContent = r.name; size.className = 'bstate'; size.textContent = (r.blob.size / 1048576).toFixed(1) + ' MB'; a.className = 'btn sm'; a.href = r.url; a.download = r.name; a.textContent = 'Save'; a.setAttribute('aria-label', 'Save ' + r.name);
    li.append(n, size, a); $('results').appendChild(li);
  }
  function working(on) {
    busy = on; parts.lock(on); document.querySelectorAll('#work select, #work input').forEach((x) => { if (!x.closest('#parts')) x.disabled = on; }); $('again').disabled = on;
    $('cancel').classList.toggle('hidden', !on); $('busy').classList.toggle('hidden', !on); $('pct').classList.toggle('hidden', !on); if (!on) $('pct').textContent = ''; if (window.GVAwake) GVAwake.set('video-split', on); count();
  }
  async function run() {
    const s = settings(), chosen = parts.chosen; if (busy || !v || !chosen.length || !s.shapes.length) return null;
    stopPlay(); audio(); spk.gain.value = 0; const unlock = v.play();     // asked for during the tap, so that phones allow playing later
    working(true); cancelled = false; clearResults(); $('busy').value = 0;
    const jobs = []; chosen.forEach((p) => s.shapes.forEach((shape) => jobs.push({ start: p.start, end: p.end, n: p.n, shape })));
    const count0 = parts.all.length; let failed = '', done = 0;
    try {
      if (unlock) await unlock.catch(() => {}); v.pause();
      let pcm = null, fast = s.mode === 'fast' && fastCapable();
      if (fast) { say('Reading the sound…'); await nap(); pcm = await decodeSound(); fast = !!pcm; }
      for (let k = 0; k < jobs.length && !cancelled; k++) {
        const job = jobs[k], label = 'video ' + (k + 1) + ' of ' + jobs.length;
        /* the status line is read aloud, so it changes once per video; the percentage sits outside it */
        const progress = (x) => { $('busy').value = (k + x) / jobs.length; $('pct').textContent = Math.round(x * 100) + '% of this video'; const msg = 'Making ' + label + ' (keep this page open)'; if ($('status').textContent !== msg) say(msg); };
        progress(0);
        let out = fast ? await exportFast(job, s, pcm, progress) : null;
        if (!out && !cancelled) { fast = false; out = await exportReal(job, s, progress); }
        if (!out) break;
        addResult({ blob: out.blob, fast: out.fast, shape: job.shape, n: job.n, name: name + ' ' + P.tag(job.n, count0) + (job.shape === 'original' ? '' : ' ' + job.shape.replace(':', 'x')) + '.' + out.ext }); done++;
      }
    } catch (e) { failed = (e && e.message) || 'unknown error'; }
    finally { spk.gain.value = 1; working(false); cropUi(); }
    if (results.length > 1 && results.reduce((n, r) => n + r.blob.size, 0) <= MAX_ZIP) $('zip').classList.remove('hidden');
    say(cancelled ? 'Cancelled. ' + done + ' finished.' : failed ? 'Could not finish: ' + failed + ' ' + done + ' of ' + jobs.length + ' finished.' : 'Done: ' + done + (done === 1 ? ' video.' : ' videos.') + ' Use Save beside each one.');
    return results;
  }
  $('go').onclick = run;
  $('cancel').onclick = () => { cancelled = true; say('Cancelling…'); };
  $('zip').onclick = async () => {
    $('zip').disabled = true;
    try { say('Making the ZIP…'); const zip = await window.GVZip.write(results.map((r) => ({ name: r.name, blob: r.blob }))); Q.save(zip, name + ' parts.zip'); say('Saved ' + name + ' parts.zip.'); }
    catch (e) { say('Could not make the ZIP. Save the videos one at a time.'); }
    finally { $('zip').disabled = false; }
  };
  if (/[?&]gvtest\b/.test(location.search)) window.__vs = { open, run, parts, dims, pos, seek, preview, get video() { return v; }, get results() { return results; }, get busy() { return busy; } };
})();
