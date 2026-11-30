/* GoVibeMix MP3 tag editor: reads and writes ID3 tags (versions 2.2, 2.3, 2.4 and 1) on this device.
 * The sound itself is never decoded or changed: the new file is the new tag followed by the original audio bytes.
 * Only the boxes you change are rewritten. Every other part of the tag (DJ cue points, ratings, extra comments) is copied as it was.
 * If any part of a tag cannot be read, saving is refused, so nothing is lost without warning. */
(() => {
  const $ = (id) => document.getElementById(id);
  const MAX_PIC = 10 * 1048576, MAX_TAG = 64 * 1048576;
  const FIELDS = [['title', 'TIT2'], ['artist', 'TPE1'], ['album', 'TALB'], ['albumartist', 'TPE2'], ['track', 'TRCK'], ['year', 'TYER'], ['genre', 'TCON'], ['bpm', 'TBPM'], ['key', 'TKEY'], ['composer', 'TCOM'], ['comment', 'COMM']];
  /* version 2.2 used three letter names; the contents are laid out the same way, apart from pictures */
  const OLD = { TT1: 'TIT1', TT2: 'TIT2', TT3: 'TIT3', TP1: 'TPE1', TP2: 'TPE2', TP3: 'TPE3', TP4: 'TPE4', TCM: 'TCOM', TXT: 'TEXT', TLA: 'TLAN', TCO: 'TCON', TAL: 'TALB', TPA: 'TPOS', TRK: 'TRCK', TRC: 'TSRC', TYE: 'TYER', TDA: 'TDAT', TIM: 'TIME', TRD: 'TRDA', TMT: 'TMED', TFT: 'TFLT', TBP: 'TBPM', TCR: 'TCOP', TPB: 'TPUB', TEN: 'TENC', TSS: 'TSSE', TOF: 'TOFN', TLE: 'TLEN', TSI: 'TSIZ', TDY: 'TDLY', TKE: 'TKEY', TOT: 'TOAL', TOA: 'TOPE', TOL: 'TOLY', TOR: 'TORY', TCP: 'TCMP', TXX: 'TXXX', WAF: 'WOAF', WAR: 'WOAR', WAS: 'WOAS', WCM: 'WCOM', WCP: 'WCOP', WPB: 'WPUB', WXX: 'WXXX', UFI: 'UFID', ULT: 'USLT', SLT: 'SYLT', COM: 'COMM', GEO: 'GEOB', CNT: 'PCNT', POP: 'POPM', MCI: 'MCDI', IPL: 'IPLS', PIC: 'APIC', ETC: 'ETCO', MLL: 'MLLT', STC: 'SYTC', REV: 'RVRB' };

  /* ---------------------------------------------------------------- bytes */
  const ascii = (b, a, n) => String.fromCharCode(...b.subarray(a, a + n));
  const be32 = (b, o) => ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0;
  const safe32 = (b, o) => ((b[o] & 127) << 21) | ((b[o + 1] & 127) << 14) | ((b[o + 2] & 127) << 7) | (b[o + 3] & 127);
  const put32 = (n) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255];
  const putSafe = (n) => [(n >>> 21) & 127, (n >>> 14) & 127, (n >>> 7) & 127, n & 127];
  const join = (parts) => { const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0)); let at = 0; parts.forEach((p) => { out.set(p, at); at += p.length; }); return out; };
  const desync = (b) => { const out = new Uint8Array(b.length); let n = 0; for (let i = 0; i < b.length; i++) { out[n++] = b[i]; if (b[i] === 0xFF && b[i + 1] === 0) i++; } return out.subarray(0, n); };
  const bytesOf = async (blob) => new Uint8Array(await blob.arrayBuffer());

  /* ---------------------------------------------------------------- text */
  const decode = (enc, b) => {
    let label = 'windows-1252';
    if (enc === 3) label = 'utf-8';
    else if (enc === 2) label = 'utf-16be';
    else if (enc === 1) { label = b[0] === 0xFE && b[1] === 0xFF ? 'utf-16be' : 'utf-16le'; }
    return new TextDecoder(label).decode(b).replace(/﻿/g, '').replace(/\0+$/, '');
  };
  /* where a zero ended string stops: returns [end of text, start of what follows] */
  const cut = (enc, b, from) => {
    const wide = enc === 1 || enc === 2;
    for (let i = from; i < b.length; i += wide ? 2 : 1) if (b[i] === 0 && (!wide || b[i + 1] === 0)) return [i, i + (wide ? 2 : 1)];
    return [b.length, b.length];
  };
  const encodeText = (s) => {
    if (/^[\x00-\x7F]*$/.test(s)) return { enc: 0, data: Uint8Array.from(s, (c) => c.charCodeAt(0)), end: [0] };
    const out = new Uint8Array(2 + s.length * 2); out[0] = 0xFF; out[1] = 0xFE;
    for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); out[2 + i * 2] = c & 255; out[3 + i * 2] = c >> 8; }
    return { enc: 1, data: out, end: [0, 0] };
  };

  /* ---------------------------------------------------------------- reading */
  const goodId = (b, o, n) => { for (let i = 0; i < n; i++) { const c = b[o + i]; if (!((c >= 65 && c <= 90) || (c >= 48 && c <= 57))) return false; } return true; };
  /* some programs write version 2.4 sizes as plain numbers: pick the reading that lands on another frame, padding or the end */
  const size24 = (b, o) => {
    const plain = be32(b, o + 4), safe = safe32(b, o + 4);
    if ((b[o + 4] | b[o + 5] | b[o + 6] | b[o + 7]) & 128) return plain;
    if (plain === safe) return safe;
    const lands = (s) => { const n = o + 10 + s; return n === b.length || (n < b.length && (b[n] === 0 || (n + 10 <= b.length && goodId(b, n, 4)))); };
    return !lands(safe) && lands(plain) ? plain : safe;
  };

  function readFrames(body, ver) {
    const idLen = ver === 2 ? 3 : 4, head = ver === 2 ? 6 : 10, frames = [];
    let at = 0, damaged = false;
    while (at < body.length && body[at] !== 0) {
      if (at + head > body.length || !goodId(body, at, idLen)) { damaged = true; break; }
      const id = ascii(body, at, idLen);
      const size = ver === 2 ? (body[at + 3] << 16) | (body[at + 4] << 8) | body[at + 5] : ver === 3 ? be32(body, at + 4) : size24(body, at);
      if (at + head + size > body.length) { damaged = true; break; }
      if (size) frames.push({ id, flags: ver === 2 ? [0, 0] : [body[at + 8], body[at + 9]], data: body.subarray(at + head, at + head + size) });
      at += head + size;
    }
    /* what follows should be empty padding: a frame hiding further on would be lost on saving, so treat that as damage */
    for (let i = at; !damaged && i + head < body.length; i++) {
      if (!body[i] || !goodId(body, i, idLen)) continue;
      const size = ver === 2 ? (body[i + 3] << 16) | (body[i + 4] << 8) | body[i + 5] : ver === 3 ? be32(body, i + 4) : safe32(body, i + 4);
      if (size > 0 && i + head + size <= body.length) damaged = true;
    }
    /* sound inside the tag means the tag claims to be longer than it is: saving would cut the start off the song */
    for (let i = at; !damaged && i + 4 <= body.length; i++) if (body[i] === 0xFF) { const h = header(body, i); if (h && h.len) damaged = true; }
    return { frames, damaged };
  }

  /* the readable contents of a frame, or null when it is compressed or encrypted */
  function content(f, ver) {
    let d = f.data; const fl = f.flags[1];
    if (ver === 3) { if (fl & 0xC0) return null; if (fl & 0x20) d = d.subarray(1); }
    if (ver === 4) { if (fl & 0x0C) return null; let skip = 0; if (fl & 0x40) skip += 1; if (fl & 0x01) skip += 4; d = d.subarray(skip); if (fl & 0x02) d = desync(d); }
    return d;
  }
  const textOf = (f, ver) => { const d = content(f, ver); return d && d.length > 1 ? decode(d[0], d.subarray(1)).split('\0').filter(Boolean).join(' / ') : ''; };
  const commentOf = (f, ver) => {
    const d = content(f, ver); if (!d || d.length < 5) return null;
    const [end, next] = cut(d[0], d, 4);
    return { lang: ascii(d, 1, 3), desc: decode(d[0], d.subarray(4, end)), text: decode(d[0], d.subarray(next)) };
  };
  const pictureOf = (f, ver) => {
    const d = content(f, ver); if (!d || d.length < 4) return null;
    const [me, mn] = cut(0, d, 1), type = d[mn], [, start] = cut(d[0], d, mn + 1);
    return { mime: decode(0, d.subarray(1, me)), type, data: d.subarray(start) };
  };
  const sniff = (b) => (b[0] === 0xFF && b[1] === 0xD8 && b[2] === 0xFF ? 'image/jpeg' : b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4E && b[3] === 0x47 ? 'image/png' : b[0] === 0x47 && b[1] === 0x49 && b[2] === 0x46 ? 'image/gif' : '');

  /* ---------------------------------------------------------------- is it really an MP3? */
  const RATE1 = { 3: [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448], 2: [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384], 1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320] };
  const RATE2 = { 3: [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256], 2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160], 1: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160] };
  const header = (b, i) => {
    if (i + 4 > b.length || b[i] !== 0xFF || (b[i + 1] & 0xE0) !== 0xE0) return null;
    const v = (b[i + 1] >> 3) & 3, layer = (b[i + 1] >> 1) & 3, br = b[i + 2] >> 4, sr = (b[i + 2] >> 2) & 3, pad = (b[i + 2] >> 1) & 1;
    if (v === 1 || !layer || br === 15 || sr === 3) return null;
    const kbps = (v === 3 ? RATE1 : RATE2)[layer][br], hz = [44100, 48000, 32000][sr] >> (v === 3 ? 0 : v === 2 ? 1 : 2);
    const len = !kbps ? 0 : layer === 3 ? (Math.floor(12 * kbps * 1000 / hz) + pad) * 4 : Math.floor((layer === 1 && v !== 3 ? 72 : 144) * kbps * 1000 / hz) + pad;
    return { key: (v << 4) | (layer << 2) | sr, len };
  };
  const looksMp3 = (b) => {
    for (let i = 0; i + 4 <= b.length; i++) {
      const h = header(b, i); if (!h || !h.len) continue;
      if (i + h.len + 4 > b.length) { if (i + h.len <= b.length + 1) return true; continue; }
      const n = header(b, i + h.len); if (n && n.key === h.key) return true;
    }
    return false;
  };

  async function read(file) {
    const first = await bytesOf(file.slice(0, 12));
    const tag = { ver: 0, frames: [], damaged: false, dropped: [], start: 0, end: file.size, v1: null };
    const magic = ascii(first, 0, 4);
    if (magic === 'RIFF' || magic === 'fLaC' || magic === 'OggS' || ascii(first, 4, 4) === 'ftyp') throw new Error('This is not an MP3 file. The Audio converter can make an MP3 from it.');
    if (ascii(first, 0, 3) === 'ID3') {
      const ver = first[3], flags = first[5], size = safe32(first, 6);
      if (ver < 2 || ver > 4) throw new Error('This file uses a tag version this editor does not know, so it was left alone.');
      if (size + 10 > file.size || size > MAX_TAG) throw new Error('The tag in this file is damaged: it says it is longer than it can be.');
      if (ver === 2 && (flags & 0x40)) throw new Error('This file has a compressed tag, which cannot be edited.');
      let body = await bytesOf(file.slice(10, 10 + size));
      if (ver < 4 && (flags & 0x80)) body = desync(body);
      if (ver > 2 && (flags & 0x40)) { /* a short extra header sits before the frames: refuse one with an impossible length */
        const skip = body.length < 6 ? 0 : ver === 3 ? be32(body, 0) + 4 : safe32(body, 0);
        if (skip < 6 || skip > 64 || skip > body.length) throw new Error('The tag in this file is damaged, so it was left alone.');
        body = body.subarray(skip);
      }
      const r = readFrames(body, ver);
      tag.ver = ver; tag.damaged = r.damaged; tag.frames = r.frames;
      if (ver === 4 && (flags & 0x80)) tag.frames.forEach((f) => { f.flags = [f.flags[0], f.flags[1] | 0x02]; });
      if (ver === 2) {
        tag.ver = 3;
        tag.frames = r.frames.map((f) => {
          const id = OLD[f.id]; if (!id) { tag.dropped.push(f.id); return null; }
          if (id !== 'APIC') return { id, flags: [0, 0], data: f.data };
          const d = f.data, mime = 'image/' + (ascii(d, 1, 3).toUpperCase() === 'PNG' ? 'png' : 'jpeg');
          return { id, flags: [0, 0], data: join([[d[0]], Uint8Array.from(mime, (c) => c.charCodeAt(0)), [0], d.subarray(4)]) };
        }).filter(Boolean);
      }
      tag.start = 10 + size;
      /* version 2.4 may close the tag with a footer: only skip it when it is really there, never any sound */
      if (ver === 4 && (flags & 0x10) && ascii(await bytesOf(file.slice(tag.start, tag.start + 3)), 0, 3) === '3DI') tag.start += 10;
      /* the same check for a length that is out by only a byte or two: sound must not begin before the tag ends */
      const edge = await bytesOf(file.slice(tag.start - 3, tag.start + 4));
      for (let i = 0; i < 3; i++) { const h = header(edge, i); if (h && h.len) tag.damaged = true; }
    }
    if (file.size >= tag.start + 128) { const last = await bytesOf(file.slice(file.size - 128)); if (ascii(last, 0, 3) === 'TAG') { tag.v1 = last; tag.end = file.size - 128; } }
    const probe = await bytesOf(file.slice(tag.start, Math.min(tag.end, tag.start + 262144)));
    if (['RIFF', 'fLaC', 'OggS'].includes(ascii(probe, 0, 4)) || !looksMp3(probe)) throw new Error('No MP3 sound was found in this file. If it plays, the Audio converter can make a fresh MP3 from it.');
    return tag;
  }

  /* ---------------------------------------------------------------- what the boxes show */
  const v1Text = (t, a, n) => { const s = t.subarray(a, a + n), z = s.indexOf(0); return decode(0, z < 0 ? s : s.subarray(0, z)).trim(); };
  function values(tag) {
    const out = {}, fromTag = {}, find = (id) => tag.frames.find((f) => f.id === id);
    for (const [name, id] of FIELDS) {
      let text = '', has = false;
      if (name === 'comment') { const c = tag.frames.filter((f) => f.id === 'COMM').map((f) => commentOf(f, tag.ver)).find((x) => x && !x.desc); if (c) { text = c.text; has = true; } }
      else {
        const f = name === 'year' ? (tag.ver === 4 ? find('TDRC') || find('TYER') : find('TYER') || find('TDRC')) : find(id);
        if (f) { text = textOf(f, tag.ver); has = true; }
      }
      out[name] = text; fromTag[name] = has;
    }
    if (tag.v1) {
      const t = tag.v1, old = { title: v1Text(t, 3, 30), artist: v1Text(t, 33, 30), album: v1Text(t, 63, 30), year: v1Text(t, 93, 4), comment: v1Text(t, 97, t[125] === 0 ? 28 : 30), track: t[125] === 0 && t[126] ? String(t[126]) : '' };
      Object.keys(old).forEach((k) => { if (!fromTag[k]) out[k] = old[k]; });
    }
    const pics = tag.frames.filter((f) => f.id === 'APIC');
    const shown = pics.find((f) => { const p = pictureOf(f, tag.ver); return p && p.type === 3; }) || pics[0] || null;
    return { out, fromTag, pics, shown };
  }

  /* ---------------------------------------------------------------- writing */
  const textFrame = (id, s) => { const t = encodeText(s); return { id, flags: [0, 0], data: join([[t.enc], t.data]) }; };
  const commentFrame = (s, lang) => { const t = encodeText(s); return { id: 'COMM', flags: [0, 0], data: join([[t.enc], Uint8Array.from(lang, (c) => c.charCodeAt(0) & 255), t.enc ? [0xFF, 0xFE, 0, 0] : [0], t.data]) }; };
  const pictureFrame = (pic) => ({ id: 'APIC', flags: [0, 0], data: join([[0], Uint8Array.from(pic.mime, (c) => c.charCodeAt(0)), [0, 3, 0], pic.data]) });
  /* swap the first frame that matches for the new one (or drop it), remove other matches, add at the end if there was none */
  const replace = (frames, match, frame) => {
    let placed = false; const out = [];
    for (const f of frames) { if (!match(f)) out.push(f); else if (!placed && frame) { out.push(frame); placed = true; } }
    if (!placed && frame) out.push(frame);
    return out;
  };

  /* changes: { field name: new text } for the boxes that differ; picture: undefined keeps, null removes all, object replaces the one shown */
  function build(file, tag, changes, picture) {
    const had = values(tag), ver = tag.ver === 4 ? 4 : 3;
    let frames = tag.frames.slice();
    const edited = Object.keys(changes).length > 0 || picture !== undefined;
    for (const [name, id] of FIELDS) {
      const changed = Object.prototype.hasOwnProperty.call(changes, name);
      /* text that so far lived only in the old style tag at the end is carried into the new tag, so players do not lose it */
      const carry = !changed && edited && !had.fromTag[name] && had.out[name];
      if (!changed && !carry) continue;
      const text = changed ? changes[name].trim() : had.out[name];
      if (name === 'comment') {
        const mine = (f) => { if (f.id !== 'COMM') return false; const c = commentOf(f, tag.ver); return !!c && !c.desc; };
        const was = frames.find(mine), lang = was ? commentOf(was, tag.ver).lang : 'eng';
        frames = replace(frames, mine, text ? commentFrame(text, lang) : null);
      } else if (name === 'year') {
        const useId = ver === 4 ? 'TDRC' : 'TYER';
        frames = replace(frames, (f) => f.id === 'TYER' || f.id === 'TDRC', text ? textFrame(useId, text) : null);
      } else frames = replace(frames, (f) => f.id === id, text ? textFrame(id, text) : null);
    }
    if (picture === null) frames = frames.filter((f) => f.id !== 'APIC');
    else if (picture) frames = replace(frames, (f) => f === had.shown, pictureFrame(picture));

    const parts = [];
    if (frames.length) {
      const body = [];
      frames.forEach((f) => body.push(Uint8Array.from(f.id, (c) => c.charCodeAt(0)), (ver === 4 ? putSafe : put32)(f.data.length), f.flags, f.data));
      body.push(new Uint8Array(512)); /* spare room, as most taggers leave */
      const all = join(body);
      if (all.length >= 1 << 28) throw new Error('The tag would be too large.');
      parts.push(join([[0x49, 0x44, 0x33, ver, 0, 0], putSafe(all.length), all]));
    }
    parts.push(file.slice(tag.start, tag.end));
    if (tag.v1) {
      const t = tag.v1.slice(), set = (a, n, s) => { t.fill(0, a, a + n); Array.from(s.trim()).slice(0, n).forEach((c, i) => { const k = c.codePointAt(0); t[a + i] = k < 256 ? k : 63; }); };
      const c = changes;
      if ('title' in c) set(3, 30, c.title);
      if ('artist' in c) set(33, 30, c.artist);
      if ('album' in c) set(63, 30, c.album);
      if ('year' in c) set(93, 4, c.year);
      if ('comment' in c) set(97, t[125] === 0 && t[126] ? 28 : 30, c.comment);
      if ('track' in c) { const n = parseInt(c.track, 10); if (t[125] !== 0) { t[125] = 0; } t[126] = n > 0 && n < 256 ? n : 0; }
      if ('genre' in c) { const m = /^\(?(\d{1,3})\)?$/.exec(c.genre.trim()); t[127] = m && +m[1] < 192 ? +m[1] : 255; }
      parts.push(t);
    }
    return new Blob(parts, { type: 'audio/mpeg' });
  }

  /* ---------------------------------------------------------------- the page */
  const Q = window.GVQuick;
  let file = null, tag = null, base = null, picture, picUrl = '', turn = 0;
  const say = (t) => { $('status').textContent = t; };
  const changes = () => { const c = {}; if (!base) return c; FIELDS.forEach(([n]) => { const v = $('t-' + n).value; if (v !== $('t-' + n).dataset.was) c[n] = v; }); return c; };
  const refresh = () => { $('save').disabled = !tag || tag.damaged || (!Object.keys(changes()).length && picture === undefined); $('saved').textContent = ''; };
  const showPicture = (pic) => {
    if (picUrl) URL.revokeObjectURL(picUrl); picUrl = '';
    const img = $('cover'), mime = pic && sniff(pic.data);
    if (mime) { picUrl = URL.createObjectURL(new Blob([pic.data], { type: mime })); img.src = picUrl; } else img.removeAttribute('src');
    img.classList.toggle('hidden', !mime); $('nocover').classList.toggle('hidden', !!mime);
    $('nocover').textContent = pic && !mime ? 'This picture cannot be shown here' : 'No cover picture';
    $('picdel').disabled = !pic;
  };

  async function open(f) {
    const mine = ++turn; say('Reading ' + f.name + '…');
    try {
      const t = await read(f); if (mine !== turn) return;
      const v = values(t);
      file = f; tag = t; base = v; picture = undefined;
      FIELDS.forEach(([n]) => { const i = $('t-' + n); i.value = v.out[n]; i.dataset.was = i.value; i.disabled = t.damaged; });
      $('picpick').disabled = t.damaged;
      showPicture(v.shown ? pictureOf(v.shown, t.ver) : null);
      if (t.damaged) $('picdel').disabled = true;
      $('picnote').textContent = v.pics.length > 1 ? 'This file holds ' + v.pics.length + ' pictures. Choosing a new one replaces the one shown. Remove deletes all of them.' : '';
      $('fname').textContent = f.name;
      const kind = [t.start ? 'ID3 version 2.' + t.ver : '', t.v1 ? 'ID3 version 1' : ''].filter(Boolean).join(' and ');
      $('finfo').textContent = (f.size / 1048576).toFixed(1) + ' MB. ' + (kind ? 'Tag found: ' + kind + '.' : 'No tag yet. Fill in the boxes to add one.');
      const warn = t.damaged ? 'Part of the tag in this file cannot be read. Saving is turned off so that nothing gets lost.'
        : t.dropped.length ? 'This file has a very old tag. Saving updates it and leaves out these rare parts: ' + t.dropped.join(', ') + '.' : '';
      $('warn').textContent = warn; $('warn').classList.toggle('hidden', !warn);
      $('drop').classList.add('hidden'); $('editor').classList.remove('hidden'); say(''); refresh();
    } catch (e) {
      if (mine !== turn) return;
      say(e && e.name === 'NotReadableError' ? 'The browser could not read that file. If it is in cloud storage, download it to the device first.' : (e && e.message) || 'That file could not be read.');
    }
  }

  Q.hook($('drop'), open);
  FIELDS.forEach(([n]) => $('t-' + n).addEventListener('input', refresh));
  $('picpick').addEventListener('click', () => $('picfile').click());
  $('picfile').addEventListener('change', async () => {
    const p = $('picfile').files[0]; $('picfile').value = ''; if (!p || !tag) return;
    const mine = turn;
    if (p.size > MAX_PIC) return say('That picture is over 10 MB. Choose a smaller one.');
    let data; try { data = await bytesOf(p); } catch (_) { return say('That picture could not be read.'); }
    if (mine !== turn) return;
    const mime = sniff(data); if (mime !== 'image/jpeg' && mime !== 'image/png') return say('Choose a JPEG or PNG picture.');
    picture = { mime, data }; showPicture(picture); say(p.size > 1048576 ? 'This picture is large, so the file grows by ' + (p.size / 1048576).toFixed(1) + ' MB. Some players prefer a smaller one.' : ''); refresh();
  });
  $('picdel').addEventListener('click', () => { picture = base && base.pics.length ? null : undefined; showPicture(null); say(''); refresh(); });
  $('save').addEventListener('click', () => {
    try {
      const blob = build(file, tag, changes(), picture);
      Q.save(blob, /\.mp3$/i.test(file.name) ? file.name : Q.clean(file.name) + '.mp3');
      $('saved').textContent = 'Saved as a new copy in your downloads. The sound was not changed.';
    } catch (e) { say('Could not save: ' + e.message); }
  });
  $('again').addEventListener('click', () => $('file').click());
})();
