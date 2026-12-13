/* GoVibeMix — lyric video for the Music visualizer: tap each line in time with the song, then the line is drawn on the video.
 * Timings can be saved and loaded as SRT files. Everything stays on this device.
 * A cue is { t, i }: at time t show line i, or nothing when i is -1. */
window.GVLyrics = (() => {
  const $ = (id) => document.getElementById(id);
  let api = null, lines = [], cues = [], next = 0, timing = false;

  const typed = () => $('lytext').value.split('\n').map((s) => s.trim()).filter(Boolean);
  const stamp = (s) => { const ms = Math.round(s * 1000), p = (n, w) => String(n).padStart(w, '0'); return p(Math.floor(ms / 3600000), 2) + ':' + p(Math.floor(ms / 60000) % 60, 2) + ':' + p(Math.floor(ms / 1000) % 60, 2) + ',' + p(ms % 1000, 3); };
  const placed = () => cues.filter((c) => c.i >= 0).length;

  function paint(msg) {
    $('lystart').classList.toggle('hidden', timing);
    $('lytiming').classList.toggle('hidden', !timing);
    $('lyafter').classList.toggle('hidden', timing || !placed());
    $('lytext').readOnly = timing;
    $('lynow').textContent = timing ? (next < lines.length ? 'Tap when you hear: ' + lines[next] : 'All lines are placed. Press Clear the screen when the last one ends, or Done.') : '';
    $('lytap').disabled = next >= lines.length;
    $('lystatus').textContent = msg != null ? msg : placed() ? placed() + ' of ' + lines.length + ' lines timed. They show on the preview and in the video you make.' : '';
  }

  function start() {
    const l = typed();
    if (!l.length) { paint('Type or paste the words first, one line for each line of the song.'); $('lytext').focus(); return; }
    lines = l; cues = []; next = 0; timing = true; api.restart(); paint('Listen, and press Next line as each line begins.'); $('lytap').focus();
  }
  function finish() { if (!timing) return; timing = false; api.pause(); paint(); }
  /* after a seek backwards, the taps from that point on are replaced */
  function rewind(t) { while (cues.length && cues[cues.length - 1].t >= t) { if (cues.pop().i >= 0) next--; } }
  function tap(i) {
    if (!timing) return;
    if (!api.playing()) return paint('Press Play first, then tap along.');
    const t = api.time(); rewind(t);
    if (i < 0) { if (cues.length && cues[cues.length - 1].i >= 0) cues.push({ t, i: -1 }); } else if (next < lines.length) cues.push({ t, i: next++ });
    paint();
  }
  function undo() {
    const c = cues.pop(); if (!c) return;
    if (c.i >= 0) next = c.i;
    api.seek(Math.max(0, c.t - 3)); paint('Took back the last tap and went back 3 seconds.');
  }
  function shift(by) { cues.forEach((c) => { c.t = Math.max(0, c.t + by); }); paint('Every line now shows ' + Math.abs(by).toFixed(1) + ' s ' + (by < 0 ? 'earlier.' : 'later.')); }

  /* ---------- SRT ---------- */
  function toSrt() {
    const out = [];
    cues.forEach((c, k) => { if (c.i < 0 || !lines[c.i]) return; const end = k + 1 < cues.length ? cues[k + 1].t : Math.max(c.t + 1, api.duration()); if (end - c.t < 0.01) return; out.push((out.length + 1) + '\n' + stamp(c.t) + ' --> ' + stamp(end) + '\n' + lines[c.i] + '\n'); });
    return out.join('\n');
  }
  function fromSrt(src) {
    const time = /(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})/, sec = (h, m, s, f) => (+h || 0) * 3600 + +m * 60 + +s + +f.padEnd(3, '0') / 1000;
    const found = [];
    src.replace(/\r/g, '').split(/\n{2,}/).forEach((block) => {
      const rows = block.split('\n'), at = rows.findIndex((r) => time.test(r)); if (at < 0) return;
      const m = rows[at].match(time), words = rows.slice(at + 1).join(' ').replace(/<[^>]*>/g, '').trim();
      if (words) found.push({ start: sec(m[1], m[2], m[3], m[4]), end: sec(m[5], m[6], m[7], m[8]), words });
    });
    found.sort((a, b) => a.start - b.start);
    if (!found.length) return 0;
    timing = false; lines = found.map((f) => f.words); next = lines.length; cues = [];
    found.forEach((f, i) => { cues.push({ t: f.start, i }); if (i + 1 >= found.length || found[i + 1].start - f.end > 0.05) cues.push({ t: f.end, i: -1 }); });
    $('lytext').value = lines.join('\n'); paint(); return found.length;
  }

  /* ---------- drawing ---------- */
  const look = () => ({ lines, cues, pos: $('lypos').value, scale: +$('lysize').value });
  function wrap(g, text, maxW) {
    const rows = []; let row = '';
    text.split(/\s+/).forEach((w) => { const t = row ? row + ' ' + w : w; if (row && g.measureText(t).width > maxW) { rows.push(row); row = w; } else row = t; });
    if (row) rows.push(row);
    return rows;
  }
  function draw(g, W, H, t, o) {
    if (!o || !o.cues.length) return;
    let cue = null; for (const c of o.cues) { if (c.t <= t) cue = c; else break; }
    if (!cue || cue.i < 0 || !o.lines[cue.i]) return;
    const M = Math.min(W, H), maxW = W * 0.84;
    let size = Math.round(M * 0.065 * o.scale), rows;
    const font = () => { g.font = '800 ' + size + 'px system-ui, sans-serif'; };
    font(); rows = wrap(g, o.lines[cue.i], maxW);
    while (size > 12 && (rows.length > 3 || rows.some((r) => g.measureText(r).width > maxW))) { size -= 2; font(); rows = wrap(g, o.lines[cue.i], maxW); }
    const after = o.lines[cue.i + 1] || '', lh = size * 1.25, small = Math.round(size * 0.62);
    const cy = H * (o.pos === 'top' ? 0.2 : o.pos === 'bottom' ? 0.7 : 0.5), top = cy - rows.length * lh / 2;
    g.save(); g.textAlign = 'center'; g.textBaseline = 'middle'; g.globalAlpha = Math.min(1, 0.25 + (t - cue.t) / 0.18);
    const widest = Math.max(...rows.map((r) => g.measureText(r).width));
    g.fillStyle = 'rgba(8,8,16,.55)'; g.fillRect(W / 2 - widest / 2 - size * 0.5, top - size * 0.2, widest + size, rows.length * lh + size * 0.4);
    g.shadowColor = 'rgba(0,0,0,.75)'; g.shadowBlur = M * 0.012; g.fillStyle = '#fff';
    rows.forEach((r, k) => g.fillText(r, W / 2, top + (k + 0.5) * lh));
    if (after) { g.globalAlpha = 0.6; g.font = '600 ' + small + 'px system-ui, sans-serif'; const w = g.measureText(after).width; if (w > maxW) g.font = '600 ' + Math.max(9, Math.floor(small * maxW / w)) + 'px system-ui, sans-serif'; g.fillText(after, W / 2, top + rows.length * lh + small); }
    g.restore();
  }

  /* ---------- wiring ---------- */
  function setup(a) {
    api = a;
    $('lystart').onclick = start; $('lydone').onclick = finish; $('lyundo').onclick = undo;
    $('lytap').onclick = () => tap(next); $('lyclear').onclick = () => tap(-1);
    $('lytap').addEventListener('keydown', (e) => { if (e.repeat) e.preventDefault(); }); /* a held key counts once */
    $('lyearly').onclick = () => shift(-0.1); $('lylate').onclick = () => shift(0.1);
    $('lyremove').onclick = () => { cues = []; next = 0; paint('Timings removed. Your words are still in the box.'); };
    $('lytext').addEventListener('input', () => {
      if (!placed()) return;
      const l = typed();
      if (l.length === lines.length) { lines = l; paint(); } else paint('The number of lines changed. Press Start timing to time them again.');
    });
    $('lysave').onclick = () => { const u = URL.createObjectURL(new Blob([toSrt()], { type: 'application/x-subrip' })), x = document.createElement('a'); x.href = u; x.download = 'GoVibeMix lyrics.srt'; document.body.appendChild(x); x.click(); x.remove(); setTimeout(() => URL.revokeObjectURL(u), 4000); };
    $('lyload').onclick = () => $('lyfile').click();
    $('lyfile').onchange = async () => { const f = $('lyfile').files[0]; $('lyfile').value = ''; if (!f) return; const n = fromSrt(await f.text()); if (!n) paint('No timed lines found in that file. Use an SRT or VTT file.'); };
    paint();
  }
  /* a new song: the words stay, the old timings do not fit it */
  function newSong() { timing = false; cues = []; next = 0; paint(); }

  return { setup, newSong, ended: finish, draw, look, toSrt, fromSrt, get cues() { return cues.map((c) => ({ ...c })); }, get timing() { return timing; } };
})();
