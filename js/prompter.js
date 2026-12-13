/* GoVibeMix — teleprompter: a script that scrolls at the top of the screen while you record your camera or voice.
 * Pages put <div data-prompter></div> where the settings belong. The recorder calls GVPrompter.begin(stop) and GVPrompter.end().
 * The script and settings are kept in this browser only. */
window.GVPrompter = (() => {
  const KEY = 'govibe.prompter', LEAD = 2;
  const def = { text: '', wpm: 130, size: 32, mirror: false, auto: true };
  let cfg = { ...def };
  try { cfg = { ...def, ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch (_) { /* private mode */ }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(cfg)); } catch (_) { /* private mode */ } };
  const el = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props || {}); e.append(...kids); return e; };

  let box = null, view, text, playBtn, stopBtn, rate, raf = 0, last = 0, pos = 0, wait = 0, running = false, stopRec = null, fromRecording = false;

  const words = () => (cfg.text.trim().match(/\S+/g) || []).length;
  /* pixels per second that carry the whole script past in the time it takes to read it at the chosen speed */
  const speed = () => { const n = words(); return n ? text.clientHeight / (n / cfg.wpm * 60) : 0; };

  function tick(now) {
    if (!running) return;
    const dt = Math.min(0.1, Math.max(0, (now - last) / 1000)); last = now;
    if (Math.abs(view.scrollTop - pos) > 2) pos = view.scrollTop; /* scrolled by hand: carry on from there */
    if (wait > 0) wait -= dt;
    else {
      const end = Math.min(text.clientHeight, view.scrollHeight - view.clientHeight);
      pos = Math.min(end, pos + speed() * dt); view.scrollTop = pos;
      if (pos >= end - 0.5) return pause();
    }
    raf = requestAnimationFrame(tick);
  }
  function play() { if (!box || running) return; running = true; last = performance.now(); playBtn.textContent = 'Pause'; raf = requestAnimationFrame(tick); }
  function pause() { running = false; cancelAnimationFrame(raf); if (playBtn) playBtn.textContent = 'Scroll'; }
  function restart(go) { pause(); pos = 0; wait = LEAD; view.scrollTop = 0; if (go) play(); }
  function faster(by) { cfg.wpm = Math.max(60, Math.min(260, cfg.wpm + by)); save(); rate.textContent = cfg.wpm + ' words a minute'; document.querySelectorAll('.prompt-wpm').forEach((i) => { i.value = cfg.wpm; i.dispatchEvent(new Event('paint')); }); }
  function close() { if (!box) return; pause(); box.remove(); box = null; fromRecording = false; }

  function open() {
    if (!box) {
      text = el('div', { className: 'prompttext' });
      view = el('div', { className: 'promptview', tabIndex: 0 }, text);
      const btn = (label, fn) => el('button', { type: 'button', className: 'btn mini', textContent: label, onclick: fn });
      stopBtn = btn('■ Stop recording', () => { if (stopRec) stopRec(); }); stopBtn.classList.add('promptstop');
      playBtn = btn('Scroll', () => (running ? pause() : play()));
      rate = el('span', { className: 'status' });
      box = el('div', { className: 'prompter' }, view, el('div', { className: 'promptbar row' }, stopBtn, playBtn, btn('From the top', () => restart(true)), btn('Slower', () => faster(-10)), btn('Faster', () => faster(10)), btn('Close', close), rate));
      box.setAttribute('role', 'region'); box.setAttribute('aria-label', 'Teleprompter');
      document.body.appendChild(box);
    }
    text.textContent = cfg.text.trim(); text.style.fontSize = cfg.size + 'px'; view.classList.toggle('mirror', !!cfg.mirror);
    stopBtn.hidden = !stopRec; faster(0);
  }

  /* a recording has started: show the script and scroll it, with a Stop button that stays in reach */
  function begin(stop) {
    stopRec = stop || null;
    if (!cfg.auto || !words()) return;
    const was = !!box; open(); fromRecording = fromRecording || !was; restart(true);
  }
  function end() {
    stopRec = null; if (!box) return;
    if (fromRecording) close(); else { pause(); stopBtn.hidden = true; }
  }

  function mount(host) {
    const script = el('textarea', { rows: 6, value: cfg.text, placeholder: 'Type or paste what you want to say' });
    script.oninput = () => { cfg.text = script.value; save(); count(); if (box) text.textContent = cfg.text.trim(); };
    const info = el('p', { className: 'status' });
    const count = () => { const n = words(), s = Math.round(n / cfg.wpm * 60); info.textContent = n ? n + ' words, about ' + Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') + ' to read.' : 'Your script stays in this browser.'; };
    const wpm = el('input', { type: 'range', min: 60, max: 260, step: 5, value: cfg.wpm, className: 'prompt-wpm' });
    wpm.oninput = () => { cfg.wpm = +wpm.value; save(); count(); if (box) faster(0); };
    wpm.addEventListener('paint', count);
    const size = el('select', {}, ...[[24, 'Small'], [32, 'Medium'], [44, 'Large'], [58, 'Very large']].map(([v, l]) => el('option', { value: v, textContent: l })));
    size.value = cfg.size; size.onchange = () => { cfg.size = +size.value; save(); if (box) open(); };
    const check = (key, label) => { const c = el('input', { type: 'checkbox', checked: !!cfg[key] }); c.onchange = () => { cfg[key] = c.checked; save(); if (box) open(); }; return el('label', { className: 'row time' }, c, ' ' + label); };
    const go = el('button', { type: 'button', className: 'btn', textContent: 'Practise now', onclick: () => { if (!words()) { info.textContent = 'Type a script first.'; script.focus(); return; } open(); fromRecording = false; restart(true); } });
    host.append(el('details', { className: 'prompt-setup' },
      el('summary', { textContent: 'Teleprompter: read a script while you record' }),
      el('label', { className: 'ctl' }, 'Script', script),
      el('div', { className: 'row' }, el('label', { className: 'ctl' }, 'Reading speed', wpm), el('label', { className: 'ctl' }, 'Text size', size)),
      el('div', { className: 'row' }, check('auto', 'Start when recording starts'), check('mirror', 'Mirror the text'), go),
      info));
    count();
  }

  window.addEventListener('keydown', (e) => { if (e.key === 'Escape' && box) close(); });
  document.querySelectorAll('[data-prompter]').forEach(mount);
  return { begin, end, open, close, get isOpen() { return !!box; }, get running() { return running; } };
})();
