/* GoVibeMix — audio splitter: cut a long recording into parts of up to 60 seconds and save them as MP3 or WAV. Everything stays on this device. */
(() => {
  const Q = window.GVQuick, P = window.GVParts, $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; };
  const MAX_BYTES = 300 * 1024 * 1024, MAX_ZIP = 1024 * 1024 * 1024;
  let buf = null, pk = null, name = 'audio', src = null, raf = 0, busy = false, cancelled = false;
  const showPos = (t) => { $('pos').value = t; $('postime').textContent = 'Preview at ' + P.fmt(+$('pos').value) + '.'; $('pos').setAttribute('aria-valuetext', P.fmt(+$('pos').value)); };
  const parts = P.mount($('parts'), { position: () => +$('pos').value, onChange: () => { stop(); paint(+$('pos').value); count(); }, onPlay: (i) => (parts.playing === i ? stop() : play(i)), onSave: (i) => saveOne(i) });
  const count = () => { const n = parts.chosen.length; $('saveall').textContent = 'Save ' + n + (n === 1 ? ' part' : ' parts') + ' as a ZIP'; $('saveall').disabled = busy || !n; };
  function paint(at) {
    if (!buf) return;
    const c = $('wave'), g = c.getContext('2d'), W = c.width, H = c.height, d = buf.duration, x = (t) => t / d * W;
    Q.draw(c, pk, null, d, null);
    g.fillStyle = 'rgba(11, 11, 20, 0.72)';
    const [a, b] = parts.range; g.fillRect(0, 0, x(a), H); g.fillRect(x(b), 0, W - x(b), H);
    const list = parts.all; list.forEach((p) => { if (!p.on) g.fillRect(x(p.start), 0, x(p.end) - x(p.start), H); });
    g.fillStyle = '#22d3ee'; if (list.length <= W / 4) { list.forEach((p) => g.fillRect(x(p.start) - 1, 0, 2, H)); if (list.length) g.fillRect(x(list[list.length - 1].end) - 1, 0, 2, H); }
    if (at != null) { g.fillStyle = '#fff'; g.fillRect(x(at) - 1, 0, 2, H); }
  }
  async function open(f) {
    if (busy) return say('Wait for the current save to finish, or press Cancel.');
    if (f.size > MAX_BYTES) return say('That file is over 300 MB, which is too big to open here.');
    let b; try { say('Reading ' + f.name + '…'); stop(); b = await Q.decode(f); } catch (e) { return say('Could not read that file: ' + ((e && e.message) || 'unknown error')); }
    buf = b; name = Q.clean(f.name); pk = Q.peaks(buf, 1200); $('split').classList.remove('hidden'); $('drop').classList.add('hidden'); $('pos').max = buf.duration; showPos(0); parts.setDuration(buf.duration);
    say(name + ' · ' + P.fmt(buf.duration) + ', ' + buf.numberOfChannels + ' channel' + (buf.numberOfChannels > 1 ? 's' : '') + ', ' + buf.sampleRate + ' Hz.');
  }
  Q.hook($('drop'), open);
  $('again').onclick = () => $('file').click();
  function stop() {
    cancelAnimationFrame(raf); $('listen').textContent = '▶ Play from here'; const s = src; src = null; if (s) { s.onended = null; try { s.stop(); } catch (_) { /* ended */ } }
    if (parts && parts.playing >= 0) { parts.mark(-1); paint(+$('pos').value); }
  }
  function playSpan(a, b, i) {
    const c = Q.AC(); c.resume(); const s = c.createBufferSource(); s.buffer = buf; s.connect(c.destination); const t0 = c.currentTime; s.start(0, a, b - a); src = s; if (i >= 0) parts.mark(i);
    s.onended = () => { if (src === s) stop(); };
    const tick = () => { if (src !== s) return; const t = Math.min(b, a + c.currentTime - t0); showPos(t); paint(t); raf = requestAnimationFrame(tick); }; tick();
  }
  function play(i) { stop(); const p = parts.all[i]; if (buf && p) playSpan(p.start, p.end, i); }
  function listen() {
    if (src) return stop();
    if (!buf) return; const a = +$('pos').value >= buf.duration - 0.1 ? 0 : +$('pos').value; playSpan(a, buf.duration, -1); $('listen').textContent = '■ Stop';
  }
  $('listen').onclick = listen;
  $('pos').oninput = () => { if (!buf) return; const t = +$('pos').value; stop(); showPos(t); paint(t); };
  $('wave').addEventListener('click', (e) => {
    if (!buf) return; const r = $('wave').getBoundingClientRect(), t = (e.clientX - r.left) / r.width * buf.duration, i = parts.all.findIndex((p) => t >= p.start && t < p.end);
    if (i >= 0) play(i);
  });
  /* boundaries are rounded to the same sample for the part before and after, so nothing is lost or doubled */
  function cut(p) {
    const r = buf.sampleRate, a = Math.round(p.start * r), b = Math.min(buf.length, Math.round(p.end * r)), n = Math.min(2, buf.numberOfChannels);
    return [...Array(n)].map((_, c) => buf.getChannelData(c).slice(a, b));
  }
  const make = (p, onP) => Q.encode(cut(p), buf.sampleRate, $('fmt').value, +$('kbps').value, onP);
  const nameOf = (n) => name + ' ' + P.tag(n, parts.all.length) + '.' + $('fmt').value;
  function working(on) {
    busy = on; parts.lock(on); ['fmt', 'kbps', 'again', 'pos', 'listen'].forEach((id) => { $(id).disabled = on; }); $('cancel').classList.toggle('hidden', !on); $('busy').classList.toggle('hidden', !on); count();
    if (window.GVAwake) GVAwake.set('audio-split', on);
  }
  async function saveOne(i) {
    if (busy || !buf || !parts.all[i]) return null; stop(); working(true); cancelled = false;
    try { say('Making part ' + (i + 1) + '…'); const blob = await make(parts.all[i]); if (cancelled) { say('Cancelled.'); return null; } const n = nameOf(i + 1); Q.save(blob, n); say('Saved ' + n + '.'); return { name: n, blob }; }
    catch (e) { say('Could not save: ' + ((e && e.message) || 'unknown error')); return null; }
    finally { working(false); }
  }
  async function saveAll() {
    const todo = parts.chosen; if (busy || !buf || !todo.length) return null; stop();
    const secs = todo.reduce((s, p) => s + p.end - p.start, 0), bytes = $('fmt').value === 'wav' ? secs * buf.sampleRate * Math.min(2, buf.numberOfChannels) * 2 : secs * +$('kbps').value * 125;
    if (bytes > MAX_ZIP) { say('That set would be over 1 GB. Tick fewer parts, or choose MP3.'); return null; }
    working(true); cancelled = false; const entries = [];
    try {
      for (let k = 0; k < todo.length; k++) {
        say('Making part ' + (k + 1) + ' of ' + todo.length + '…'); await new Promise((r) => setTimeout(r, 0));
        const blob = await make(todo[k]); if (cancelled) { say('Cancelled.'); return null; } entries.push({ name: nameOf(todo[k].n), blob });
      }
      say('Making the ZIP…'); const zip = await window.GVZip.write(entries); if (cancelled) { say('Cancelled.'); return null; }
      Q.save(zip, name + ' parts.zip'); say('Saved ' + name + ' parts.zip with ' + entries.length + (entries.length === 1 ? ' part.' : ' parts.')); return { entries, zip };
    } catch (e) { say('Could not save: ' + ((e && e.message) || 'unknown error')); return null; }
    finally { working(false); }
  }
  $('saveall').onclick = saveAll;
  $('cancel').onclick = () => { cancelled = true; say('Cancelling…'); };
  $('fmt').onchange = () => { $('kbpsbox').classList.toggle('hidden', $('fmt').value !== 'mp3'); };
  if (/[?&]gvtest\b/.test(location.search)) window.__as = { get playing() { return !!src; }, open, saveAll, saveOne, parts, get buf() { return buf; } };
})();
