/* GoVibeMix — passes a file from the "Open a file" page to a tool.
 * The file waits in this browser's own storage for a moment and is removed once the tool has it. */
window.GVHandoff = (() => {
  const DB = 'govibe-handoff', STORE = 'files', KEY = 'waiting', MAX_AGE = 60 * 60 * 1000;
  /* every tool that can be handed a file: its page, the file box it reads, what it takes and whether it takes several */
  const TOOLS = [
    { page: 'editor.html', input: 'file', name: 'Audio editor', does: 'Trim, fade and export.', kinds: ['audio'] },
    { page: 'cutter.html', input: 'cfile', name: 'Audio cutter', does: 'Keep or remove a part.', kinds: ['audio'] },
    { page: 'convert.html', input: 'file', name: 'Converter', does: 'Make an MP3 or WAV.', kinds: ['audio'], many: true },
    { page: 'booster.html', input: 'bfile', name: 'Volume booster', does: 'Louder, more bass.', kinds: ['audio'], many: true },
    { page: 'silence.html', input: 'file', name: 'Silence remover', does: 'Cut the quiet gaps.', kinds: ['audio'], many: true },
    { page: 'karaoke.html', input: 'file', name: 'Karaoke maker', does: 'Turn down the singer.', kinds: ['audio'] },
    { page: 'loudness.html', input: 'file', name: 'Loudness match', does: 'Set several files to one level.', kinds: ['audio'], many: true },
    { page: 'chapters.html', input: 'file', name: 'Chapter maker', does: 'Mark songs or topics.', kinds: ['audio'] },
    { page: 'mono.html', input: 'file', name: 'Stereo to mono', does: 'Mix or pick a side.', kinds: ['audio'], many: true },
    { page: 'audio-split.html', input: 'file', name: 'Audio splitter', does: 'Cut into parts of up to 60 seconds.', kinds: ['audio'] },
    { page: 'bleep.html', input: 'file', name: 'Bleep tool', does: 'Cover words with a beep.', kinds: ['audio', 'video'] },
    { page: 'audio.html', input: 'rfile', name: 'Audio cleanup', does: 'Reduce noise and level it.', kinds: ['audio'] },
    { page: 'pitch.html', input: 'pfile', name: 'Pitch and speed', does: 'Change key or tempo.', kinds: ['audio'] },
    { page: 'slowed.html', input: 'sfile', name: 'Slowed and reverb', does: 'Slow it down or speed it up.', kinds: ['audio'] },
    { page: 'bpm.html', input: 'file', name: 'BPM and key', does: 'Find the tempo and key.', kinds: ['audio'], many: true },
    { page: 'check.html', input: 'file', name: 'Quality checker', does: 'Cutoff, clipping and more.', kinds: ['audio'] },
    { page: 'master.html', input: 'file', name: 'Mastering', does: 'Set streaming loudness.', kinds: ['audio'] },
    { page: 'tags.html', input: 'file', name: 'MP3 tag editor', does: 'Title, artist and cover.', kinds: ['audio'], only: /\.mp3$/i },
    { page: 'video.html', input: 'hfile', name: 'Video editor', does: 'Edit and export a video.', kinds: ['video'], many: true },
    { page: 'video-split.html', input: 'file', name: 'Video splitter and resizer', does: 'Cut into parts and change the shape.', kinds: ['video'] },
    { page: 'video-to-audio.html', input: 'file', name: 'Video to audio', does: 'Save the sound.', kinds: ['video'] }
  ];
  const kind = (f) => (/^video\//.test(f.type) || /\.(mp4|m4v|mov|webm|mkv)$/i.test(f.name) ? 'video' : /^audio\//.test(f.type) || /\.(mp3|wav|m4a|aac|ogg|oga|opus|flac|caf|aif|aiff|3gp|amr)$/i.test(f.name) ? 'audio' : '');
  const fits = (tool, f) => tool.kinds.includes(kind(f)) && (!tool.only || tool.only.test(f.name));
  const open = () => new Promise((res, rej) => { const r = indexedDB.open(DB, 1); r.onupgradeneeded = () => r.result.createObjectStore(STORE); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
  const tx = async (mode, fn) => {
    const db = await open();
    return new Promise((res, rej) => { const t = db.transaction(STORE, mode), req = fn(t.objectStore(STORE)); t.oncomplete = () => { db.close(); res(req.result); }; t.onerror = t.onabort = () => { db.close(); rej(t.error); }; });
  };
  const put = (files, target) => (files.length ? tx('readwrite', (s) => s.put({ files, target: target || '', at: Date.now() }, KEY)) : Promise.reject(new Error('No file')));
  const clear = () => tx('readwrite', (s) => s.delete(KEY));
  const get = async () => { const r = await tx('readonly', (s) => s.get(KEY)); if (r && Date.now() - r.at > MAX_AGE) { await clear(); return null; } return r || null; };
  return { TOOLS, kind, fits, put, get, clear };
})();
