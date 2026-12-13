/* GoVibeMix service worker: lets the site open offline after the first visit.
 * Saved copy first so pages open at once, refreshed from the network in the background for next time.
 * Only same-origin GET requests are handled; API calls and downloads are never touched. */
const CACHE = 'govibe-v156';
/* Large libraries are not downloaded on the first visit. Each is saved the first time a tool asks for it, in a cache that new
 * versions of the site keep. Raise the number in LIB when one of these files changes. */
const LIB = 'govibe-lib-1';
const ON_FIRST_USE = ['js/vendor/rnnoise-sync.js'];
const PRECACHE = [
  'index.html', 'open.html', 'js/open.js', 'js/handoff.js', 'bleep.html', 'js/bleep.js', 'video-split.html', 'js/video-split.js', 'audio-split.html', 'js/audio-split.js', 'js/parts.js', 'whatsnew.html', 'editor.html', 'video.html', 'dj.html', 'lessons.html', 'privacy.html', 'contact.html', 'js/contactmail.js', 'convert.html', 'record.html', 'metronome.html', 'icons/icon-180.png', 'images/shot-slowed.webp', 'images/shot-audio.webp', 'images/shot-cutter.webp', 'images/shot-booster.webp', 'images/shot-pitch.webp', 'images/shot-visualizer.webp', 'tuner.html', 'practice.html', 'js/practice.js', 'vocals.html', 'js/vocals.js', 'synth.html', 'reference.html', 'repair.html', 'rhythm.html', 'js/rhythm.js', 'images/shot-rhythm.webp', 'js/repair.js', 'images/shot-repair.webp', 'js/reference.js', 'images/shot-reference.webp', 'js/synthstudio.js', 'images/shot-synth.webp', 'images/shot-vocals.webp', 'images/shot-practice.webp', 'tomidi.html', 'js/pitch-detect.js', 'js/tuner.js', 'js/tomidi.js', 'images/shot-tuner.webp', 'images/shot-tomidi.webp', 'looper.html', 'js/looper.js', 'chords.html', 'js/chords.js', 'js/chordspage.js', 'js/metronome.js', 'js/spectrum.js', 'visualizer.html', 'cutter.html', 'booster.html', 'slowed.html', 'pitch.html', 'js/slowed.js', 'js/pitch.js', 'js/stretch.js', 'silence.html', 'mono.html', 'check.html', 'js/check.js', 'tags.html', 'js/tags.js', 'tone.html', 'video-to-audio.html', 'js/utils.js', 'audio.html', 'js/audio.js', 'js/quick.js', 'js/cutter.js', 'js/boost.js', 'js/visualizer.js', 'studio.html', 'bpm.html', 'tempo.html', 'js/tempo.js', 'earfix.html', 'js/earfix.js', 'shorts.html', 'js/shorts.js', 'tapgrid.html', 'js/tapgrid.js', 'about.html', 'inside.html', 'faq.html', 'blog.html', 'blog-beatmatching.html', 'blog-camelot.html', 'blog-record-mix.html', 'blog-slowed-reverb.html', 'blog-change-key.html', 'blog-cut-mp3.html', 'blog-tune-guitar.html', 'blog-audio-to-midi.html', 'blog-louder.html', 'blog-clean-audio.html', 'blog-vertical-video.html', 'terms.html',
  'css/style.css',
  'js/store.js', 'js/denoise.js', 'images/shot-studio.webp', 'images/shot-metronome.webp', 'images/shot-looper.webp', 'images/shot-chords.webp', 'images/shot-samples.webp', 'images/shot-record.webp', 'images/shot-keys.webp', 'images/shot-editor.webp', 'images/shot-video.webp', 'images/shot-master.webp', 'images/shot-convert.webp', 'images/shot-dj.webp', 'images/shot-bpm.webp', 'images/shot-lessons.webp', 'images/shot-learn.webp', 'js/editor.js', 'js/video.js', 'js/dj.js','js/beat.js','js/automix.js',
  'js/theme.js','js/lyrics.js','js/prompter.js','djedit.html','js/djedit.js','js/editplan.js','js/demotracks.js','js/libexport.js','js/trackmap.js','js/djfx.js','js/keylock-worklet.js','js/mixplan.js','js/mixmaker.js','js/stems.js','js/knobs.js','js/view.js','js/library.js','js/djimport.js','js/zip.js','js/record.js','master.html','js/master.js','learn-music.html','js/learn.js','css/home.css','js/home.js', 'js/workspace.js', 'js/toolsearch.js', 'js/favorites.js', 'js/session.js','fonts/bricolage-grotesque.woff2','js/quiz.js','keys.html','samples.html','js/keys.js','js/samples.js','js/theory.js','js/master-dsp.js','js/master-worker.js','js/synth.js','js/fx.js','js/midi.js','js/studio-mixer.js','js/studio-rec.js','js/studio-core.js','js/studio-io.js','js/studio.js','js/studio-roll.js', 'js/studio-roll-plus.js','css/studio.css','js/analyze.js','js/convert.js','js/convert-worker.js','js/vendor/lame.min.js','js/rnnoise-worker.js','js/vendor/mp4-muxer.js','js/vendor/webm-muxer.js', 'js/vendor/gifenc.js','js/bpm.js','js/bpmgrid.js','js/history.js','js/recorder.js','js/rec-worklet.js','js/jog.js','js/tabs.js','css/console.css','js/controls.js','js/stems-worker.js', 'js/lessons.js', 'js/pwa.js',
  'icons/favicon.svg', 'icons/icon-192.png', 'manifest.webmanifest'
];

/* browsers that saved a large library with an earlier version keep it, without downloading it again */
const keepLibs = () => caches.open(LIB).then((lib) => Promise.all(ON_FIRST_USE.map((f) => lib.match(f).then((has) => has || caches.match(f).then((old) => old && lib.put(f, old))))));
self.addEventListener('install', (e) => {
  e.waitUntil(keepLibs().then(() => caches.open(CACHE)).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== LIB).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

/* Safari refuses a page the worker answers with a redirected response, so hand back a clean copy */
const clean = (res) => (res && res.redirected ? res.blob().then((b) => new Response(b, { status: res.status, statusText: res.statusText, headers: res.headers })) : Promise.resolve(res));
/* Offline and nothing saved under this address: the live site leaves .html off addresses, so try the saved page.html, then the home page */
const offlinePage = (url) => caches.match(url.pathname + '.html').then((page) => page || caches.match('index.html')).then(clean);
self.addEventListener('fetch', (e) => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== self.location.origin || req.headers.has('range')) return;
  /* large libraries: the saved copy, or one download that is then kept */
  if (ON_FIRST_USE.some((f) => url.pathname.endsWith('/' + f))) {
    e.respondWith(caches.open(LIB).then((c) => c.match(req, { ignoreSearch: true }).then((hit) => hit || fetch(req).then((res) => {
      if (res.ok) e.waitUntil(c.put(req, res.clone()));
      return res;
    }))));
    return;
  }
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
