/* Remembers which tools were opened last, only in this browser, so the home page can offer them again. */
(() => {
  const T = { 'studio.html': 'Studio', 'editor.html': 'Audio editor', 'video.html': 'Video editor', 'dj.html': 'DJ console', 'slowed.html': 'Slowed and reverb', 'pitch.html': 'Pitch and speed', 'cutter.html': 'Audio cutter', 'booster.html': 'Volume booster', 'bleep.html': 'Bleep tool', 'video-split.html': 'Video splitter', 'audio-split.html': 'Audio splitter', 'open.html': 'Open a file', 'audio.html': 'Audio cleanup', 'convert.html': 'Converter', 'visualizer.html': 'Visualizer', 'master.html': 'Mastering', 'looper.html': 'Loop station', 'metronome.html': 'Metronome', 'bpm.html': 'BPM and key', 'record.html': 'Recorder', 'samples.html': 'Samples', 'keys.html': 'Keys', 'chords.html': 'Chords', 'silence.html': 'Silence remover', 'mono.html': 'Stereo to mono', 'tone.html': 'Tone generator', 'tempo.html': 'Tempo converter', 'earfix.html': 'Ear trainer', 'shorts.html': 'Shorts maker', 'tapgrid.html': 'Beat grid tapper', 'check.html': 'Quality checker', 'video-to-audio.html': 'Video to audio', 'tuner.html': 'Tuner', 'practice.html': 'Practice player', 'vocals.html': 'Vocal studio', 'synth.html': 'Synth and sampler', 'reference.html': 'Mix analyzer', 'repair.html': 'Audio repair', 'rhythm.html': 'Rhythm trainer', 'tomidi.html': 'Audio to MIDI', 'djedit.html': 'DJ edit maker', 'lessons.html': 'Learn to DJ', 'learn-music.html': 'Music lessons', 'tags.html': 'Tag editor' };
  let f = (location.pathname.split('/').pop() || '').toLowerCase();
  if (f && !f.includes('.')) f += '.html'; /* the live site leaves .html off addresses */
  if (!T[f] || /[?&]gvtest\b/.test(location.search)) return;
  try {
    const a = (JSON.parse(localStorage.getItem('govibe.recent')) || []).filter((x) => x && x.h !== f);
    const prev = a[0];
    if (prev && T[prev.h] && !/[?&]gvtest\b/.test(location.search)) window.addEventListener('DOMContentLoaded', () => {
      const h1 = document.querySelector('main h1'); if (!h1 || !h1.parentNode) return;
      const l = document.createElement('a'); l.href = prev.h; l.textContent = '\u2190 Back to ' + T[prev.h]; l.style.cssText = 'display:inline-block;margin-bottom:6px;font-size:13px;color:var(--muted)';
      h1.parentNode.insertBefore(l, h1);
    });
    a.unshift({ h: f, t: T[f], ts: Date.now() }); localStorage.setItem('govibe.recent', JSON.stringify(a.slice(0, 8)));
  } catch (_) { /* private mode: nothing is remembered */ }
})();
/* Registers the offline service worker (https or localhost only; skipped in test mode). */
(() => {
  if (!('serviceWorker' in navigator)) return;
  if (/[?&]gvtest\b/.test(location.search)) return;
  if (location.protocol !== 'https:' && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') return;
  window.addEventListener('load', () => { navigator.serviceWorker.register('sw.js').catch(() => {}); });
})();
/* iPhone and iPad: a one line hint, shown once on the home page, about adding the site to the Home Screen. Local only. */
(() => {
  if (/[?&]gvtest\b/.test(location.search)) return;
  const f = (location.pathname.split('/').pop() || 'index.html').toLowerCase();
  if (f !== 'index.html' && f !== '') return;
  const ua = navigator.userAgent || '', ios = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  if (!ios || navigator.standalone || (window.matchMedia && matchMedia('(display-mode: standalone)').matches)) return;
  try { if (localStorage.getItem('govibe.a2hs')) return; } catch (_) { return; }
  const main = document.getElementById('main'); if (!main) return;
  const box = document.createElement('div'); box.setAttribute('role', 'note');
  box.style.cssText = 'display:flex;gap:10px;align-items:center;justify-content:space-between;margin:12px 0;padding:10px 14px;background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);font-size:14px;color:var(--muted)';
  const t = document.createElement('span'); t.textContent = 'Tip: tap the Share button in Safari, then Add to Home Screen, to open GoVibeMix like an app. It also works offline after your first visit.';
  const b = document.createElement('button'); b.className = 'btn'; b.textContent = 'Got it'; b.setAttribute('aria-label', 'Dismiss the Home Screen tip');
  b.addEventListener('click', () => { try { localStorage.setItem('govibe.a2hs', '1'); } catch (_) {} box.remove(); });
  box.append(t, b); main.insertBefore(box, main.firstChild);
})();
/* A small status line in the footer: "Ready offline" once every tool is saved in this browser, and a notice while the connection is down. Local only. */
(() => {
  if (!('serviceWorker' in navigator) || !window.caches || /[?&]gvtest\b/.test(location.search)) return;
  const secure = location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1';
  if (!secure) return;
  const start = () => {
    const foot = document.querySelector('footer'); if (!foot) return;
    const s = document.createElement('div'); s.id = 'offlinebadge'; s.setAttribute('role', 'status'); s.style.cssText = 'margin-top:8px;font-size:12px;color:var(--muted)';
    foot.appendChild(s);
    let ready = false;
    const paint = () => { s.textContent = !navigator.onLine ? 'You are offline. Working from the copy saved in this browser.' : ready ? 'Ready offline: the tools are saved in this browser. Noise removal is saved the first time you use it.' : ''; };
    const probe = () => navigator.serviceWorker.getRegistration().then((r) => (r && r.active ? caches.keys() : [])).then((keys) => {
      const k = keys.filter((x) => /^govibe-v/.test(x)).pop(); return k ? caches.open(k).then((c) => c.keys()) : [];
    }).then((reqs) => { ready = reqs.length > 40; paint(); }).catch(() => {});
    addEventListener('online', paint); addEventListener('offline', paint);
    probe(); setTimeout(probe, 6000); navigator.serviceWorker.addEventListener('controllerchange', () => setTimeout(probe, 3000));
  };
  window.addEventListener('load', start);
})();
/* Keeps the screen on while something long is running (an export, a recording, the metronome, the tuner), where the browser allows it.
 * Each job holds it under its own name; the screen may sleep again once no job is left. The browser drops the hold when the page is hidden, so it is asked for again on return. */
(() => {
  const jobs = new Set(); let lock = null, asking = false;
  const sync = () => {
    if (!jobs.size) { if (lock) { const l = lock; lock = null; l.release().catch(() => {}); } return; }
    if (lock || asking || !navigator.wakeLock || document.visibilityState !== 'visible') return;
    asking = true;
    navigator.wakeLock.request('screen').then((l) => { asking = false; lock = l; l.addEventListener('release', () => { if (lock === l) lock = null; }); sync(); }, () => { asking = false; /* refused, for example on low battery: carry on without it */ });
  };
  document.addEventListener('visibilitychange', sync);
  window.GVAwake = { set(job, on) { if (on) jobs.add(job); else jobs.delete(job); sync(); }, get jobs() { return [...jobs]; } };
})();
/* A file picked on the "Open a file" page: hand it to this tool's own file box, exactly as if it had been chosen here. */
(() => {
  let f = (location.pathname.split('/').pop() || '').toLowerCase();
  if (f && !f.includes('.')) f += '.html';
  try { if (sessionStorage.getItem('govibe.handoff') !== f) return; sessionStorage.removeItem('govibe.handoff'); } catch (_) { return; }
  const deliver = () => {
    const H = window.GVHandoff, tool = H.TOOLS.find((t) => t.page === f); if (!tool) return;
    H.get().then((r) => {
      const input = document.getElementById(tool.input); if (!r || r.target !== f || !input) return;
      const box = new DataTransfer(); (input.multiple ? r.files : r.files.slice(0, 1)).forEach((x) => box.items.add(x));
      input.files = box.files; input.dispatchEvent(new Event('change', { bubbles: true }));
      return H.clear();
    }).catch(() => { /* the file box on the page still works */ });
  };
  const load = () => { if (window.GVHandoff) return deliver(); const s = document.createElement('script'); s.src = 'js/handoff.js'; s.onload = deliver; document.body.appendChild(s); };
  if (document.readyState === 'complete') load(); else window.addEventListener('load', load);
})();
