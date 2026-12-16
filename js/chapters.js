/* GoVibeMix — chapter and tracklist maker. Mark times while a recording plays; the list stays in this browser and nothing is uploaded. */
(() => {
  const $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; }, KEY = 'govibe.chapters';
  const player = $('player'); let rows = [], url = null, name = 'chapters';
  const fmt = (s) => { s = Math.max(0, Math.floor(s)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, p = (n) => String(n).padStart(2, '0'); return h ? h + ':' + p(m) + ':' + p(s % 60) : m + ':' + p(s % 60); };
  /* "90", "1:30" or "1:02:03"; null when it is not a time */
  const parse = (t) => { const a = String(t).trim().split(':'); if (a.length > 3 || !a.every((x) => /^\d+$/.test(x))) return null; if (a.slice(1).some((x) => +x > 59)) return null; return a.reduce((n, x) => n * 60 + +x, 0); };
  const title = (r, i) => r.title.trim() || 'Part ' + (i + 1);
  const clean = (t) => t.replace(/"/g, "'");
  const out = {
    text: () => rows.map((r, i) => fmt(r.t) + ' ' + title(r, i)).join('\n'),
    cue: () => ['FILE "' + clean(name) + '" MP3', ...rows.map((r, i) => { const n = String(i + 1).padStart(2, '0'), m = String(Math.floor(r.t / 60)).padStart(2, '0'), s = String(Math.floor(r.t % 60)).padStart(2, '0'); return '  TRACK ' + n + ' AUDIO\n    TITLE "' + clean(title(r, i)) + '"\n    INDEX 01 ' + m + ':' + s + ':00'; })].join('\n'),
    csv: () => ['time,seconds,title', ...rows.map((r, i) => { let t = title(r, i); if (/^[=+\-@]/.test(t)) t = "'" + t; /* stop spreadsheets reading a title as a formula */ return fmt(r.t) + ',' + Math.floor(r.t) + ',"' + t.replace(/"/g, '""') + '"'; })].join('\n')
  };
  const text = () => (rows.length ? out[$('fmt').value]() : '');
  const store = () => { try { localStorage.setItem(KEY, JSON.stringify({ name, rows })); } catch (_) { /* private windows may refuse */ } };
  /* YouTube only makes chapters from a list that starts at 0:00, has three or more lines, each at least 10 seconds long */
  function hint() {
    let h = '';
    if (rows.length && $('fmt').value === 'text') { if (rows[0].t !== 0) h = 'For video chapters the first line should be 0:00.'; else if (rows.length < 3) h = 'Video chapters need at least 3 lines.'; else if (rows.some((r, i) => i && r.t - rows[i - 1].t < 10)) h = 'Video chapters need at least 10 seconds between lines.'; }
    $('hint').textContent = h;
  }
  const refresh = () => { $('out').textContent = text(); hint(); store(); };
  function render() {
    const ol = $('list'); ol.replaceChildren();
    rows.forEach((r, i) => {
      const li = document.createElement('li'); li.style.justifyContent = 'flex-start'; li.style.alignItems = 'center';
      const inp = (label, value, width) => { const x = document.createElement('input'); x.type = 'text'; x.value = value; x.setAttribute('aria-label', label + ' ' + (i + 1)); x.style.width = width; return x; };
      const t = inp('Time', fmt(r.t), '92px'), n = inp('Title', r.title, 'auto'); n.style.flex = '1 1 160px'; n.placeholder = 'Part ' + (i + 1);
      t.onchange = () => { const v = parse(t.value); if (v == null) { t.value = fmt(r.t); return say('Write the time as 1:30 or 1:02:03.'); } r.t = v; sort(); render(); };
      n.oninput = () => { r.title = n.value; refresh(); };
      const go = document.createElement('button'); go.type = 'button'; go.className = 'btn mini'; go.textContent = 'Play'; go.setAttribute('aria-label', 'Play from line ' + (i + 1)); go.onclick = () => { if (!url) return say('Choose the recording first.'); player.currentTime = r.t; player.play().catch(() => {}); };
      const del = document.createElement('button'); del.type = 'button'; del.className = 'btn mini'; del.textContent = '✕'; del.setAttribute('aria-label', 'Remove line ' + (i + 1)); del.onclick = () => { rows.splice(i, 1); render(); };
      li.append(t, n, go, del); ol.appendChild(li);
    });
    refresh();
  }
  const sort = () => rows.sort((a, b) => a.t - b.t);
  function add(t) { const row = { t: Math.floor(t), title: '' }; rows.push(row); sort(); render(); say('Marked ' + fmt(row.t) + '.'); return rows.indexOf(row); }
  const mark = () => { if (!url) return say('Choose a recording to mark while it plays, or use Add a line and type the time.'); add(player.currentTime); };
  function open(f) {
    if (url) URL.revokeObjectURL(url); url = URL.createObjectURL(f); player.src = url; name = f.name; $('name').textContent = f.name; $('work').classList.remove('hidden'); $('drop').classList.add('hidden'); say(''); refresh();
  }
  player.addEventListener('error', () => { if (player.getAttribute('src')) say('This browser cannot play that file. You can still type times by hand.'); });
  const input = $('file'), drop = $('drop');
  drop.onclick = () => input.click(); drop.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } };
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over'); }; drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files[0]) open(e.dataTransfer.files[0]); };
  input.onchange = () => { if (input.files[0]) open(input.files[0]); input.value = ''; };
  $('again').onclick = () => { player.pause(); player.removeAttribute('src'); player.load(); if (url) URL.revokeObjectURL(url); url = null; $('work').classList.add('hidden'); $('drop').classList.remove('hidden'); };
  $('back').onclick = () => { player.currentTime = Math.max(0, player.currentTime - 10); }; $('fwd').onclick = () => { player.currentTime += 30; };
  $('mark').onclick = mark;
  $('add').onclick = () => { const i = add(rows.length ? rows[rows.length - 1].t + 60 : 0); $('list').children[i].querySelector('input').focus(); };
  document.addEventListener('keydown', (e) => { if (e.key.toLowerCase() === 'm' && !e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) { e.preventDefault(); mark(); } });
  $('fmt').onchange = refresh;
  $('copy').onclick = async () => { if (!rows.length) return say('Mark or add a line first.'); try { await navigator.clipboard.writeText(text()); say('Copied.'); } catch (_) { say('This browser would not copy. Select the text below instead.'); } };
  $('dl').onclick = () => { if (!rows.length) return say('Mark or add a line first.'); const f = $('fmt').value, ext = { text: 'txt', cue: 'cue', csv: 'csv' }[f], a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text() + '\n'], { type: 'text/plain' })); a.download = name.replace(/\.[a-z0-9]{2,4}$/i, '') + ' chapters.' + ext; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 6000); };
  $('clear').onclick = () => { if (rows.length && !confirm('Clear the whole list?')) return; rows = []; render(); say(''); };
  try { const s = JSON.parse(localStorage.getItem(KEY) || 'null'); if (s && Array.isArray(s.rows)) { rows = s.rows.filter((r) => r && Number.isFinite(r.t) && typeof r.title === 'string'); name = String(s.name || name); } } catch (_) { /* nothing saved */ }
  render();
  if (/[?&]gvtest\b/.test(location.search)) window.__chap = { open, add, parse, fmt, text, get rows() { return rows; } };
})();
