/* GoVibeMix — "Open a file": take a file from the file box, from a drop, from an installed app opening it, or from a share menu, then pass it to the tool you pick. Nothing is uploaded. */
(() => {
  const H = window.GVHandoff, $ = (id) => document.getElementById(id), say = (t) => { $('status').textContent = t; };
  let files = [];
  const size = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');
  function show(list) {
    const known = list.filter((f) => H.kind(f));
    if (!known.length) return say(list.length ? 'That is not an audio or video file this site can open.' : '');
    files = known;
    const ul = $('chosen'); ul.replaceChildren(); files.forEach((f) => { const li = document.createElement('li'), n = document.createElement('span'), s = document.createElement('span'); n.className = 'bname'; s.className = 'bstate'; n.textContent = f.name; s.textContent = size(f.size); li.append(n, s); ul.appendChild(li); });
    const box = $('picks'); box.replaceChildren();
    const usable = H.TOOLS.map((t) => ({ t, take: files.filter((f) => H.fits(t, f)) })).filter((x) => x.take.length);
    if (files.length > 1) usable.sort((a, b) => !!b.t.many - !!a.t.many);
    usable.forEach(({ t, take }) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'btn openpick'; b.dataset.page = t.page;
      const n = document.createElement('b'), d = document.createElement('span'); n.textContent = t.name;
      const count = t.many ? take.length : 1; d.textContent = t.does + (files.length > 1 ? (count === files.length ? ' Takes all ' + count + ' files.' : count === 1 ? ' Takes one file: ' + take[0].name + '.' : ' Takes ' + count + ' of the files.') : '');
      b.append(n, d); b.onclick = () => go(t, t.many ? take : take.slice(0, 1)); box.appendChild(b);
    });
    $('pickbox').classList.remove('hidden'); $('drop').classList.add('hidden'); say(known.length < list.length ? (list.length - known.length) + ' file(s) skipped: not audio or video.' : '');
  }
  async function go(tool, take) {
    try { await H.put(take, tool.page); sessionStorage.setItem('govibe.handoff', tool.page); } catch (_) { return say('This browser would not hold the file for the next page (private windows can do that). Open ' + tool.name + ' and choose the file there.'); }
    location.href = tool.page + (/[?&]gvtest\b/.test(location.search) ? '?gvtest' : '');
  }
  const input = $('file'), drop = $('drop');
  drop.onclick = () => input.click(); drop.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } };
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over'); }; drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove('over'); show([...e.dataTransfer.files]); };
  input.onchange = () => { show([...input.files]); input.value = ''; };
  $('forget').onclick = async () => { files = []; $('pickbox').classList.add('hidden'); drop.classList.remove('hidden'); say(''); try { await H.clear(); } catch (_) { /* nothing was kept */ } };

  /* opened with the installed app on a computer */
  if (window.launchQueue) window.launchQueue.setConsumer(async (p) => {
    if (!p || !p.files || !p.files.length) return;
    try { show(await Promise.all(p.files.map((h) => h.getFile()))); } catch (_) { say('The file could not be read. Choose it here instead.'); }
  });
  /* sent from a share menu: the service worker has put the files aside */
  const shared = new URLSearchParams(location.search).get('shared');
  if (shared === '0') say('The shared file did not arrive. Choose it here instead.');
  else H.get().then((r) => { if (shared === '1') { if (r && !files.length) show(r.files); else if (!r) say('The shared file is no longer waiting. Choose it here instead.'); } }).catch(() => { if (shared) say('The shared file could not be read. Choose it here instead.'); });
  if (/[?&]gvtest\b/.test(location.search)) window.__open = { show, get files() { return files; } };
})();
