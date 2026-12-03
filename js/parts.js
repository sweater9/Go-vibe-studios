/* GoVibeMix — cutting a long file into parts of up to 60 seconds. Shared by the audio splitter and the video splitter.
 * Parts follow one another with no gap. Changing the length of one part moves the parts after it. */
window.GVParts = (() => {
  const MAX = 60, MIN = 1, TAIL = 0.1, LIMIT = 600;
  const round = (n) => Math.round(n * 1000) / 1000;
  const fmt = (s) => { const t = Math.round(Math.max(0, s) * 10) / 10, h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, x = (t % 60).toFixed(1).padStart(4, '0'); return h ? h + ':' + String(m).padStart(2, '0') + ':' + x : m + ':' + x; };
  const parse = (s) => { const t = String(s).trim().replace(',', '.'); return /^(\d+:){0,2}\d+(\.\d*)?$/.test(t) ? t.split(':').reduce((a, b) => a * 60 + +b, 0) : null; };
  const lenOf = (v) => Math.min(MAX, Math.max(MIN, +v || MAX));
  function plan(from, to, len) {
    const out = []; let a = from;
    while (to - a > TAIL && out.length < LIMIT) { const b = Math.min(to, a + len); out.push({ start: round(a), end: round(b), on: true }); a = b; }
    return out;
  }
  const el = (tag, props, ...kids) => { const n = document.createElement(tag); Object.entries(props || {}).forEach(([k, v]) => { if (k === 'class') n.className = v; else if (k === 'text') n.textContent = v; else n.setAttribute(k, v); }); n.append(...kids); return n; };
  /* o: { onChange(), onPlay(i), onSave(i) (optional), position() (optional, adds Start here and Finish here) } */
  function mount(host, o) {
    let dur = 0, from = 0, to = 0, len = MAX, parts = [], playing = -1, locked = false;
    const field = (label, props) => { const input = el('input', props); return [el('label', { class: 'ctl' }, label, input), input]; };
    const [l1, ilen] = field('Part length in seconds (up to 60)', { type: 'number', id: 'plen', min: MIN, max: MAX, step: 1, value: MAX });
    const [l2, ifrom] = field('Start at', { type: 'text', id: 'pfrom', autocomplete: 'off' });
    const [l3, ito] = field('Finish at', { type: 'text', id: 'pto', autocomplete: 'off' });
    const sum = el('p', { class: 'status', id: 'psum', role: 'status' }), all = el('button', { type: 'button', class: 'btn mini', id: 'pall', text: 'Tick all' }), none = el('button', { type: 'button', class: 'btn mini', id: 'pnone', text: 'Untick all' });
    const list = el('ol', { class: 'splitlist', id: 'plist', 'aria-label': 'Parts' });
    const here = [];
    if (o.position) {
      const mark = (id, text, isStart) => {
        const b = el('button', { type: 'button', class: 'btn mini', id, text });
        b.onclick = () => {
          const t = round(Math.min(dur, Math.max(0, o.position())));
          if ((isStart ? to - t : t - from) <= TAIL) { sum.textContent = isStart ? 'Move the preview before the finish time, then press Start here.' : 'Move the preview after the start time, then press Finish here.'; return; }
          if (isStart) from = t; else to = t;
          replan();
        };
        return b;
      };
      here.push(el('div', { class: 'row splithere' }, mark('phere1', 'Start here', true), mark('phere2', 'Finish here', false), el('span', { class: 'status', text: 'Uses the preview position.' })));
    }
    host.append(el('div', { class: 'row splitset' }, l1, l2, l3), ...here, sum, el('div', { class: 'row' }, all, none), list);
    function summary() {
      const on = parts.filter((p) => p.on).length, cut = parts.length === LIMIT && to - parts[LIMIT - 1].end > TAIL;
      sum.textContent = parts.length + (parts.length === 1 ? ' part, ' : ' parts, ') + on + ' ticked. Changing the length of a part moves the parts after it.' + (cut ? ' Only the first ' + LIMIT + ' parts are listed: use a longer part length.' : '');
    }
    function row(i) {
      const p = parts[i], n = i + 1;
      const tick = el('input', { type: 'checkbox', 'data-k': 'on' }), times = el('span', { class: 'ptimes' }), size = el('input', { type: 'number', 'data-k': 'len', min: MIN, max: MAX, step: 0.1, 'aria-label': 'Length of part ' + n + ' in seconds' });
      const play = el('button', { type: 'button', class: 'btn sm', 'data-k': 'play', 'aria-label': (playing === i ? 'Stop part ' : 'Play part ') + n, text: playing === i ? '■ Stop' : '▶ Play' });
      const li = el('li', null, el('label', { class: 'pname' }, tick, 'Part ' + n), times, el('label', { class: 'plenbox' }, size, 's'), play);
      tick.checked = p.on; times.textContent = fmt(p.start) + ' to ' + fmt(p.end); size.value = +(p.end - p.start).toFixed(1);
      tick.onchange = () => { p.on = tick.checked; summary(); o.onChange(); };
      size.onchange = () => resize(i, size.value);
      play.onclick = () => o.onPlay(i);
      if (o.onSave) { const save = el('button', { type: 'button', class: 'btn sm', 'data-k': 'save', 'aria-label': 'Save part ' + n, text: 'Save' }); save.onclick = () => o.onSave(i); li.appendChild(save); }
      li.querySelectorAll('input, button').forEach((x) => { x.disabled = locked; });
      return li;
    }
    function render() {
      const a = document.activeElement, at = a && list.contains(a) ? [[...list.children].indexOf(a.closest('li')), a.dataset.k] : null;
      list.replaceChildren(...parts.map((_, i) => row(i)));
      if (at && list.children[at[0]]) { const back = list.children[at[0]].querySelector('[data-k="' + at[1] + '"]'); if (back) back.focus(); }
      summary();
    }
    function replan() { parts = plan(from, to, len); playing = -1; ifrom.value = fmt(from); ito.value = fmt(to); render(); o.onChange(); }
    function resize(i, v) {
      const p = parts[i]; if (!p) return;
      const end = round(Math.min(to, p.start + lenOf(v))), later = parts.slice(i + 1), rest = plan(end, to, len);
      rest.forEach((r, k) => { if (later[k]) r.on = later[k].on; });
      p.end = end; parts = parts.slice(0, i + 1).concat(rest).slice(0, LIMIT); playing = -1; render(); o.onChange();
    }
    ilen.onchange = () => { len = lenOf(ilen.value); ilen.value = len; replan(); };
    const range = () => {
      /* the boxes show tenths of a second, so a box that was not retyped keeps its exact time */
      const read = (box, now) => { const t = box.value === fmt(now) ? now : parse(box.value); return t == null ? now : Math.min(t, dur); };
      const na = read(ifrom, from), nb = read(ito, to);
      if (na === from && nb === to) { ifrom.value = fmt(from); ito.value = fmt(to); } else if (nb - na > TAIL) { from = na; to = nb; replan(); } else { ifrom.value = fmt(from); ito.value = fmt(to); }
    };
    ifrom.onchange = range; ito.onchange = range;
    all.onclick = () => { parts.forEach((p) => { p.on = true; }); render(); o.onChange(); };
    none.onclick = () => { parts.forEach((p) => { p.on = false; }); render(); o.onChange(); };
    return {
      setDuration(d) { dur = d; from = 0; to = d; replan(); },
      resize,
      mark(i) { playing = i; render(); },
      lock(flag) { locked = flag; host.querySelectorAll('input, button').forEach((x) => { x.disabled = flag; }); },
      get all() { return parts; },
      get chosen() { return parts.map((p, i) => ({ ...p, n: i + 1, i })).filter((p) => p.on); },
      get range() { return [from, to]; },
      get playing() { return playing; }
    };
  }
  /* "part 01" and so on, wide enough for the whole set */
  const tag = (n, count) => 'part ' + String(n).padStart(Math.max(2, String(count).length), '0');
  return { MAX, plan, fmt, parse, mount, tag };
})();
