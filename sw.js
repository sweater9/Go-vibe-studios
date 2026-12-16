/* GoVibeMix service worker: lets the site open offline.
 * A first visit saves only the home page. Each page you open is saved too, and every tool can be saved at once with the button at the foot of the page.
 * Saved copy first so pages open at once, refreshed from the network in the background for next time.
 * Only same-origin GET requests are handled; API calls and downloads are never touched. */
const CACHE = 'govibe-v158';
const PRECACHE = [
  'index.html', 'karaoke.html', 'js/karaoke.js', 'loudness.html', 'js/loudness.js', 'chapters.html', 'js/chapters.js', 'open.html', 'js/open.js', 'js/handoff.js', 'bleep.html', 'js/bleep.js', 'video-split.html', 'js/video-split.js', 'audio-split.html', 'js/audio-split.js', 'js/parts.js', 'whatsnew.html', 'editor.html', 'video.html', 'dj.html', 'lessons.html', 'privacy.html', 'contact.html', 'js/contactmail.js', 'convert.html', 'record.html', 'metronome.html', 'icons/icon-180.png', 'images/shot-slowed.webp', 'images/shot-audio.webp', 'images/shot-cutter.webp', 'images/shot-booster.webp', 'images/shot-pitch.webp', 'images/shot-visualizer.webp', 'tuner.html', 'practice.html', 'js/practice.js', 'vocals.html', 'js/vocals.js', 'synth.html', 'reference.html', 'repair.html', 'rhythm.html', 'js/rhythm.js', 'images/shot-rhythm.webp', 'js/repair.js', 'images/shot-repair.webp', 'js/reference.js', 'images/shot-reference.webp', 'js/synthstudio.js', 'images/shot-synth.webp', 'images/shot-vocals.webp', 'images/shot-practice.webp', 'tomidi.html', 'js/pitch-detect.js', 'js/tuner.js', 'js/tomidi.js', 'images/shot-tuner.webp', 'images/shot-tomidi.webp', 'looper.html', 'js/looper.js', 'chords.html', 'js/chords.js', 'js/chordspage.js', 'js/metronome.js', 'js/spectrum.js', 'visualizer.html', 'cutter.html', 'booster.html', 'slowed.html', 'pitch.html', 'js/slowed.js', 'js/pitch.js', 'js/stretch.js', 'silence.html', 'mono.html', 'check.html', 'js/check.js', 'tags.html', 'js/tags.js', 'tone.html', 'video-to-audio.html', 'js/utils.js', 'audio.html', 'js/audio.js', 'js/quick.js', 'js/cutter.js', 'js/boost.js', 'js/visualizer.js', 'studio.html', 'bpm.html', 'tempo.html', 'js/tempo.js', 'earfix.html', 'js/earfix.js', 'shorts.html', 'js/shorts.js', 'tapgrid.html', 'js/tapgrid.js', 'about.html', 'inside.html', 'faq.html', 'blog.html', 'blog-beatmatching.html', 'blog-camelot.html', 'blog-record-mix.html', 'blog-slowed-reverb.html', 'blog-change-key.html', 'blog-cut-mp3.html', 'blog-tune-guitar.html', 'blog-audio-to-midi.html', 'blog-louder.html', 'blog-clean-audio.html', 'blog-vertical-video.html', 'terms.html',
  'css/style.css',
  'js/store.js', 'js/denoise.js', 'images/shot-studio.webp', 'images/shot-metronome.webp', 'images/shot-looper.webp', 'images/shot-chords.webp', 'images/shot-samples.webp', 'images/shot-record.webp', 'images/shot-keys.webp', 'images/shot-editor.webp', 'images/shot-video.webp', 'images/shot-master.webp', 'images/shot-convert.webp', 'images/shot-dj.webp', 'images/shot-bpm.webp', 'images/shot-lessons.webp', 'images/shot-learn.webp', 'js/editor.js', 'js/video.js', 'js/dj.js','js/beat.js','js/automix.js',
  'js/theme.js','djedit.html','js/djedit.js','js/editplan.js','js/demotracks.js','js/libexport.js','js/trackmap.js','js/djfx.js','js/keylock-worklet.js','js/mixplan.js','js/mixmaker.js','js/stems.js','js/knobs.js','js/view.js','js/library.js','js/djimport.js','js/zip.js','js/record.js','master.html','js/master.js','learn-music.html','js/learn.js','css/home.css','js/home.js', 'js/workspace.js', 'js/toolsearch.js', 'js/favorites.js', 'js/session.js','fonts/bricolage-grotesque.woff2','js/quiz.js','keys.html','samples.html','js/keys.js','js/samples.js','js/theory.js','js/master-dsp.js','js/master-worker.js','js/synth.js','js/fx.js','js/midi.js','js/studio-mixer.js','js/studio-rec.js','js/studio-core.js','js/studio-io.js','js/studio.js','js/studio-roll.js', 'js/studio-roll-plus.js','css/studio.css','js/analyze.js','js/convert.js','js/convert-worker.js','js/vendor/lame.min.js','js/rnnoise-worker.js','js/vendor/rnnoise-sync.js','js/vendor/mp4-muxer.js','js/vendor/webm-muxer.js', 'js/vendor/gifenc.js','js/bpm.js','js/bpmgrid.js','js/history.js','js/recorder.js','js/rec-worklet.js','js/jog.js','js/tabs.js','css/console.css','js/controls.js','js/stems-worker.js', 'js/lessons.js', 'js/pwa.js',
  'icons/favicon.svg', 'icons/icon-192.png', 'manifest.webmanifest'
];

/* what a first visit saves: enough for the home page */
const CORE = ['index.html', 'css/style.css', 'css/home.css', 'js/theme.js', 'js/pwa.js', 'js/home.js', 'js/synth.js', 'js/store.js', 'js/session.js', 'js/workspace.js', 'js/toolsearch.js', 'js/favorites.js', 'fonts/bricolage-grotesque.woff2', 'icons/favicon.svg', 'icons/icon-180.png', 'icons/icon-192.png', 'manifest.webmanifest'];
/* this empty store marks a browser that wants every tool saved, so an update saves them all again */
const KEEP = 'govibe-keep';
const pathOf = (u) => new URL(u, self.registration.scope).pathname;
/* save the addresses not saved yet, one at a time so a missing one does not stop the rest */
const addMissing = async (cache, urls) => {
  const have = new Set((await cache.keys()).map((r) => pathOf(r.url)));
  const want = [...new Set(urls.map(pathOf))].filter((p) => !have.has(p));
  await Promise.all(want.map((p) => cache.add(p).catch(() => {})));
};

self.addEventListener('install', (e) => {
  e.waitUntil((async () => {
    const before = [];
    for (const k of await caches.keys()) if (/^govibe-v/.test(k) && k !== CACHE) before.push(...(await (await caches.open(k)).keys()).map((r) => r.url));
    let all = await caches.has(KEEP);
    /* earlier versions saved everything on the first visit: those browsers keep it that way */
    if (!all && before.length > 150) { all = true; await caches.open(KEEP); }
    const cache = await caches.open(CACHE);
    await cache.addAll(all ? PRECACHE : CORE);
    await addMissing(cache, before);
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== KEEP).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

/* requests from the site's own pages */
self.addEventListener('message', (e) => {
  const d = e.data || {}, port = e.ports[0], reply = (m) => { if (port) port.postMessage(m); };
  const full = () => caches.open(CACHE).then((c) => c.keys()).then((keys) => { const have = new Set(keys.map((r) => pathOf(r.url))); return PRECACHE.every((u) => have.has(pathOf(u))); });
  if (d.type === 'status') e.waitUntil(full().then((ok) => reply({ full: ok })));
  else if (d.type === 'save-all') e.waitUntil(caches.open(KEEP).then(() => caches.open(CACHE)).then((c) => addMissing(c, PRECACHE)).then(full).then((ok) => reply({ full: ok }), () => reply({ full: false })));
  else if (d.type === 'save' && Array.isArray(d.urls)) e.waitUntil(caches.open(CACHE).then((c) => addMissing(c, d.urls.filter((u) => new URL(u, self.registration.scope).origin === self.location.origin))).then(() => reply({ done: true })));
});

/* Safari refuses a page the worker answers with a redirected response, so hand back a clean copy */
const clean = (res) => (res && res.redirected ? res.blob().then((b) => new Response(b, { status: res.status, statusText: res.statusText, headers: res.headers })) : Promise.resolve(res));
/* Offline and nothing saved under this address: the live site leaves .html off addresses, so try the other spelling, then the home page */
const offlinePage = (url) => {
  const other = url.pathname.endsWith('.html') ? url.pathname.slice(0, -5) : url.pathname + '.html';
  return caches.match(other, { ignoreSearch: true }).then((page) => page || caches.match('index.html')).then(clean);
};
self.addEventListener('fetch', (e) => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== self.location.origin || req.headers.has('range')) return;
  /* answer from the cache straight away so pages open instantly, and refresh the copy in the background for next time */
  e.respondWith(caches.match(req, { ignoreSearch: true }).then((hit) => {
    const net = fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
      return res;
    }).catch(() => null);
    if (hit) { e.waitUntil(net); return clean(hit); }
    return net.then((res) => clean(res).then((r) => r || (req.mode === 'navigate' ? offlinePage(url) : Response.error())));
  }));
});
