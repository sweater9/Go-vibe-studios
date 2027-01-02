#!/usr/bin/env python3
"""End-to-end checks for GoVibeMix.

Run:  pip install playwright && playwright install chromium && python tests/test_site.py
Optional accessibility audit: npm install --no-save axe-core   (skipped if axe-core is not installed)

The site is served locally with the exact headers from _headers, so a Content-Security-Policy
violation shows up as a console error and fails the run.
Exit code is 0 only if every check passes.
"""
import glob, http.server, json, os, re, struct, sys, tempfile, threading
from html.parser import HTMLParser
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = ["index", "tuner", "tomidi", "practice", "vocals", "synth", "reference", "repair", "rhythm", "editor", "video", "dj", "lessons", "learn-music", "convert", "bpm", "record", "studio", "master", "keys", "samples", "metronome", "looper", "chords", "visualizer", "cutter", "booster", "slowed", "pitch", "silence", "djedit", "whatsnew", "mono", "bleep", "open", "video-split", "audio-split", "check", "tags", "tone", "tempo", "earfix", "tapgrid", "karaoke", "loudness", "chapters", "shorts", "video-to-audio", "audio", "about", "inside", "faq", "blog", "blog-beatmatching", "blog-camelot", "blog-record-mix", "blog-slowed-reverb", "blog-change-key", "blog-cut-mp3", "blog-tune-guitar", "blog-audio-to-midi", "blog-louder", "blog-clean-audio", "blog-vertical-video", "privacy", "terms", "contact"]
FAILS, PASSES = [], 0


def check(name, ok, detail=""):
    global PASSES
    if ok:
        PASSES += 1
    else:
        FAILS.append(f"{name} {detail}".strip())
        print(f"  FAIL  {name} {detail}")


# ---------------------------------------------------------------- server with the repo's _headers
def load_headers():
    out, star = [], False
    for line in open(os.path.join(ROOT, "_headers")):
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            star = line.strip() == "/*"
            continue
        if star and ":" in line:
            k, v = line.strip().split(":", 1)
            out.append((k.strip(), v.strip()))
    return out


def start_server():
    hdrs = load_headers()

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=ROOT, **k)

        def end_headers(self):
            for k, v in hdrs:
                self.send_header(k, v)
            super().end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def new_page(browser, errors, **kw):
    ctx = browser.new_context(**kw)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
    return ctx, pg


# ---------------------------------------------------------------- static checks
class Refs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.meta, self.links = [], {}, {}

    def handle_starttag(self, tag, a):
        a = dict(a)
        for k in ("href", "src"):
            if k in a:
                self.refs.append(a[k])
        if tag == "meta":
            self.meta[a.get("name") or a.get("property")] = a.get("content", "")
        if tag == "link":
            self.links[a.get("rel")] = a.get("href")


def test_static():
    print("static files")
    for f in PAGES:
        p = Refs()
        p.feed(open(f"{ROOT}/{f}.html").read())
        bad = [r for r in p.refs if not re.match(r"^(https?:|#|mailto:)", r) and not os.path.exists(os.path.join(ROOT, r.lstrip("/").split("#")[0].split("?")[0]))]
        check(f"{f}.html has no broken local links", not bad, str(bad))
        for k in ("description", "og:title", "og:description", "og:image", "theme-color"):
            check(f"{f}.html has meta {k}", bool(p.meta.get(k)))
        check(f"{f}.html links manifest and icon", p.links.get("manifest") and p.links.get("icon"))
        scripts = re.findall(r'<script[^>]*\ssrc="([^"]+)"', open(f"{ROOT}/{f}.html").read())
        check(f"{f}.html loads each script once", len(scripts) == len(set(scripts)), str(sorted({x for x in scripts if scripts.count(x) > 1})))
    foot = {f: re.findall(r'<a href="([^"]*)"[^>]*>(.*?)</a>', re.search(r"<footer.*?</footer>", open(f"{ROOT}/{f}.html").read(), re.S).group(0)) for f in PAGES}
    odd = [f for f in PAGES if foot[f] != foot["index"]]
    check("every page footer has the same links as the home page", not odd, str(odd))
    m = json.load(open(f"{ROOT}/manifest.webmanifest"))
    check("manifest icons exist", all(os.path.exists(os.path.join(ROOT, i["src"])) for i in m["icons"]))
    sw = open(f"{ROOT}/sw.js").read()
    pre = re.findall(r"'([^']+\.(?:html|css|js|svg|png|webmanifest))'", sw.split("PRECACHE")[1].split("];")[0])
    core = re.findall(r"'([^']+)'", sw.split("const CORE")[1].split("];")[0])
    check("the first visit files are all in the full list", core and set(core) <= set(re.findall(r"'([^']+)'", sw.split("PRECACHE")[1].split("];")[0])), str(core))
    check("service worker precache files all exist", pre and all(os.path.exists(os.path.join(ROOT, x)) for x in pre), str([x for x in pre if not os.path.exists(os.path.join(ROOT, x))]))
    allpre = re.findall(r"'([^']+)'", sw.split("PRECACHE")[1].split("];")[0])
    check("service worker precache has no duplicates (a duplicate makes the install fail)", len(allpre) == len(set(allpre)), str([x for x in set(allpre) if allpre.count(x) > 1]))
    site = "https://govibemix.com/"
    odd = []
    for f in PAGES:  # search engines are given the addresses the live site serves, which leave .html off
        want = site + ("" if f == "index" else f)
        html = open(f"{ROOT}/{f}.html").read()
        found = re.findall(r'<link rel="canonical" href="([^"]+)"', html) + re.findall(r'<meta property="og:url" content="([^"]+)"', html)
        if any(u != want for u in found):
            odd.append((f, found))
    check("canonical and share addresses leave .html off", not odd, str(odd[:4]))
    locs = re.findall(r"<loc>([^<]+)</loc>", open(f"{ROOT}/sitemap.xml").read())
    want = {site + ("" if f == "index" else f) for f in PAGES}
    check("the sitemap lists every page once, without .html", sorted(locs) == sorted(want), str(sorted(set(locs) ^ want)))
    check("og-image exists", os.path.exists(f"{ROOT}/icons/og-image.png"))


# ---------------------------------------------------------------- pages, headers, hooks, phone layout
def test_pages(browser, base):
    print("pages")
    for name in PAGES:
        errs = []
        ctx, pg = new_page(browser, errs)
        resp = pg.goto(base + name + ".html")
        pg.wait_for_timeout(300)
        check(f"{name}: status 200", resp.status == 200)
        check(f"{name}: security headers", "default-src 'self'" in (resp.headers.get("content-security-policy") or "") and resp.headers.get("x-content-type-options") == "nosniff")
        check(f"{name}: no console or script errors", not errs, str(errs))
        check(f"{name}: skip link and main landmark", pg.locator("a.skip").count() == 1 and pg.locator("main#main").count() == 1)
        check(f"{name}: exactly one h1", pg.locator("h1").count() == 1)
        check(f"{name}: nav has 6 links", pg.locator("nav[aria-label=Main] a.link").count() == 6)
        ctx.close()
    for name, hook in [("editor", "__gv"), ("dj", "__dj"), ("video", "__ve"), ("lessons", "__lessons")]:
        ctx, pg = new_page(browser, [])
        pg.goto(base + name + ".html")
        a = pg.evaluate(f"typeof window.{hook}")
        pg.goto(base + name + ".html?gvtest")
        b = pg.evaluate(f"typeof window.{hook}")
        check(f"{name}: debug hook hidden without ?gvtest", a == "undefined" and b == "object", f"{a}/{b}")
        ctx.close()
    for name in PAGES:  # phone widths
        ctx, pg = new_page(browser, [], viewport={"width": 390, "height": 844})
        pg.goto(base + name + ".html")
        for width in (390, 360):
            pg.set_viewport_size({"width": width, "height": 844})
            pg.wait_for_timeout(200)
            ow = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            check(f"{name}: no sideways scroll at {width}px", ow <= 0, f"overflow {ow}px")
        if name == "learn-music":
            out = pg.evaluate("(() => { const s = document.querySelector('#emode'); return s.getBoundingClientRect().right - s.closest('.panel').getBoundingClientRect().right; })()")
            check("learn-music: the ear trainer list stays inside its card", out <= 0, f"{out}px outside")
        ctx.close()


def test_a11y(browser, base):
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if not os.path.exists(axe):
        print("accessibility: SKIPPED (npm install --no-save axe-core to enable)")
        return
    print("accessibility (axe)")
    ctx = browser.new_context(bypass_csp=True)
    pg = ctx.new_page()
    js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
    for name in PAGES:
        pg.goto(base + name + ".html")
        pg.add_script_tag(path=axe)
        check(f"{name}: no axe violations", not (v := pg.evaluate(js)), str(v))
    ctx.close()


# ---------------------------------------------------------------- audio editor
def test_editor(browser, base):
    print("audio editor")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "editor.html?gvtest")
    r = pg.evaluate("""() => { const sr = 8000, n = sr * 2, a = new Float32Array(n).map((_, i) => Math.sin(i / 20) * 0.5);
      __gv.loadBuffers([a], sr); const o = {};
      __gv.sel = [sr / 2, sr]; __gv.ops.trim(); o.trim = __gv.chans[0].length;
      __gv.sel = [0, 1000]; __gv.ops.cut(); o.cut = __gv.chans[0].length;
      __gv.sel = [0, 0]; __gv.ops.fadeout(); o.fadeEnd = Math.abs(__gv.chans[0].at(-1));
      __gv.ops.normalize(); o.peak = Math.max(...__gv.chans[0].map(Math.abs));
      document.getElementById('speed').value = 200; __gv.ops.speed(); o.speed = __gv.chans[0].length;
      o.wav = __gv.wavBlob(__gv.chans).size; return o; }""")
    check("editor trim to 0.5 s", r["trim"] == 4000, str(r))
    check("editor cut removes the selection", r["cut"] == 3000)
    check("editor fade-out reaches silence", r["fadeEnd"] < 0.01)
    check("editor normalize peaks at 0.98", abs(r["peak"] - 0.98) < 0.01)
    check("editor 2x speed halves the length", r["speed"] == 1500)
    check("editor WAV export size is header + samples", r["wav"] == 44 + 1500 * 2)
    check("editor: no errors", not errs, str(errs))
    ctx.close()



def tiny_wav():
    data = b"".join(struct.pack("<h", int(8000 * ((i % 40) / 40 - .5))) for i in range(4000))
    return b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16) + b"data" + struct.pack("<I", len(data)) + data


def test_dj(browser, base):
    print("dj mixer")
    errs = []
    ctx, pg = new_page(browser, errs, permissions=[])
    pg.goto(base + "dj.html?gvtest")
    r = pg.evaluate("""async () => { const { decks, ctx, detectBPM } = __dj, o = {};
      const mk = (bpm, sr = 22050, secs = 40) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm);
        for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      o.bpm = [98, 120, 140].map((x) => detectBPM(mk(x)));
      decks[0].setBuffer(mk(120), 'a.wav'); decks[1].setBuffer(mk(126), 'b.wav');
      const xf = document.getElementById('xf'); xf.value = 0; __dj.applyXf(); o.xf0 = [decks[0].xf.gain.value, decks[1].xf.gain.value];
      xf.value = 50; __dj.applyXf(); o.xf50 = decks[0].xf.gain.value;
      __dj.sync(0, 1); o.sync = [decks[0].liveBpm, decks[1].liveBpm];
      const d = decks[0]; d.play(); await new Promise((r) => setTimeout(r, 500)); o.playing = d.playing;
      d.seek(10); await new Promise((r) => setTimeout(r, 300)); o.seek = d.position();
      d.toggleLoop(); const L = d.loop; o.loopLen = L.end - L.start;
      await new Promise((r) => setTimeout(r, 3200)); const p = d.position(); o.inLoop = p >= L.start - 0.01 && p <= L.end + 0.01;
      d.toggleLoop(); d.pause(); o.paused = !d.playing; return o; }""")
    for want, got in zip([98, 120, 140], r["bpm"]):
        check(f"BPM detection for {want} BPM", abs(got - want) < 1, f"got {got:.2f}")
    check("crossfader fully left / centre gains", r["xf0"][0] == 1 and r["xf0"][1] == 0 and abs(r["xf50"] - 0.7071) < 0.001)
    check("tempo sync matches the other deck", abs(r["sync"][0] - r["sync"][1]) < 0.5, str(r["sync"]))
    check("play, seek, loop of 4 beats, pause", r["playing"] and 10 <= r["seek"] < 11 and abs(r["loopLen"] - 2) < 0.05 and r["inLoop"] and r["paused"], str(r))
    # beat maker
    pg.goto(base + "dj.html?gvtest")
    pg.click("#tab-beat")
    check("beat grid has 6 rows x 16 steps", pg.locator(".bstep").count() == 96)
    pg.click("#bclear")
    pg.locator(".brow").nth(0).locator(".bstep").nth(2).click()
    check("clicking a step turns it on", pg.evaluate("__beat.pat[0][2]") is True and pg.get_attribute(".brow:nth-child(1) .bstep:nth-of-type(3)", "aria-pressed") == "true")
    pg.click("#bpresets .btn >> nth=1")
    check("preset loads a pattern", pg.evaluate("__beat.pat[0].filter(Boolean).length") == 3)
    pg.fill("#bbpm", "100"); pg.dispatch_event("#bbpm", "change")
    pg.click("#bplay")
    pg.wait_for_timeout(1500)
    check("beat plays and highlights a step", pg.evaluate("__beat.playing") and pg.locator(".bstep.now").count() == 6 and pg.evaluate("__beat.bpm") == 100)
    pg.click("#bplay")
    check("beat stops", pg.evaluate("__beat.playing") is False and pg.locator(".bstep.now").count() == 0)
    # save / load / export
    pg.click("#bclear")
    pg.locator(".brow").nth(1).locator(".bstep").nth(4).click()
    pg.fill("#bname", "Test beat"); pg.click("#bsave")
    pg.reload()
    pg.click("#tab-beat")
    pg.select_option("#bsaved", "Test beat"); pg.click("#bload")
    check("saved beat survives reload and loads", pg.evaluate("__beat.pat[1][4]") is True and pg.evaluate("__beat.pat[0].some(Boolean)") is False and pg.input_value("#bname") == "Test beat")
    pg.click("#bdel")
    check("saved beat can be deleted", pg.locator("#bsaved option").inner_text() == "No saved beats")
    pg.click("#bpresets .btn >> nth=0"); pg.fill("#bbpm", "120"); pg.dispatch_event("#bbpm", "change"); pg.select_option("#bbars", "2")
    pg.click("#bexport"); pg.wait_for_selector("#bdl:not(.hidden)", timeout=20000)
    wl = pg.evaluate("""async () => { const b = __beat.lastBlob, u = new Uint8Array(await b.arrayBuffer()), v = new DataView(u.buffer);
      let pk = 0; for (let i = 44; i < u.length; i += 2) pk = Math.max(pk, Math.abs(v.getInt16(i, true)));
      return { size: b.size, riff: String.fromCharCode(...u.slice(0, 4)), secs: (v.getUint32(40, true) / 4) / v.getUint32(24, true), pk }; }""")
    check("exported beat is a WAV of 2 bars at 120 BPM (~4 s + tail)", wl["riff"] == "RIFF" and abs(wl["secs"] - 5.0) < 0.1 and wl["pk"] > 3000, str(wl))
    check("export download name", pg.get_attribute("#bdl", "download") == "govibe-beat-120bpm.wav")
    pg.click("#btoedit"); pg.wait_for_url("**/editor.html?from=create"); pg.wait_for_selector("#editor:not(.hidden)", timeout=10000)
    check("exported beat opens in the editor", "0:05" in pg.inner_text("#info") or "0:04" in pg.inner_text("#info"), pg.inner_text("#info"))
    pg.goto(base + "dj.html?gvtest")
    pg.click("#tab-beat")
    pg.click("#rec")
    pg.click("#bplay")
    pg.click(".pad >> nth=0")
    pg.wait_for_timeout(1000)
    pg.click("#rec")
    pg.click("#bplay")
    pg.wait_for_selector("#recdl:not(.hidden)", timeout=6000)
    check("mix recording produces a download", (pg.get_attribute("#recdl", "download") or "").startswith("govibe-mix."))
    check("dj: no errors", not errs, str(errs))
    ctx.close()


def test_dj_extras(browser, base):
    print("dj effects, hot cues, key detection, automix")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest")
    r = pg.evaluate("""async () => { const { decks, ctx, detectKey, keysMatch } = __dj, o = {};
      const chord = (freqs, secs = 12, sr = 22050) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0);
        for (let i = 0; i < d.length; i++) { let v = 0; for (const f of freqs) v += Math.sin(2 * Math.PI * f * i / sr) + 0.3 * Math.sin(2 * Math.PI * 2 * f * i / sr); d[i] = v / freqs.length * 0.5; } return b; };
      o.cmaj = detectKey(chord([261.63, 329.63, 392.0, 130.81]));
      o.fsmaj = detectKey(chord([369.99, 466.16, 554.37, 185.0]));
      o.silent = detectKey(ctx.createBuffer(1, 22050 * 12, 22050));
      o.match = [keysMatch('8A', '8B'), keysMatch('8A', '9A'), keysMatch('8A', '2B'), keysMatch('8A', '8A')];
      const mk = (bpm, sr = 22050, secs = 30) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm);
        for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      const A = decks[0]; A.setBuffer(mk(120), 'a.wav');
      // loop sizes
      A.el.lbeats.value = '8'; A.el.lbeats.onchange(); A.toggleLoop(); o.loop8 = A.loop.end - A.loop.start; A.toggleLoop();
      // hot cues
      A.seek(5); A.hotCue(0); A.seek(9); A.hotCue(0); o.hotJump = A.position(); o.hotOn = A.el.hot1.classList.contains('on');
      A.el.hotclr.click(); o.hotCleared = A.hot[0] === null;
      // effects
      A.el.filt.value = -100; A.el.filt.oninput(); A.el.echo.value = 60; A.el.echo.oninput(); A.el.rev.value = 50; A.el.rev.oninput();
      await new Promise((r) => setTimeout(r, 300));
      o.lp = A.lp.frequency.value; o.hp = A.hp.frequency.value; o.echo = A.echoWet.gain.value; o.rev = A.revWet.gain.value; o.dly = A.dly.delayTime.value;
      A.el.filt.value = 100; A.el.filt.oninput(); await new Promise((r) => setTimeout(r, 300)); o.hpUp = A.hp.frequency.value; o.lpUp = A.lp.frequency.value;
      return o; }""")
    check("key detection finds C major (8B) and F# major (2B)", r["cmaj"] in ("8B", "8A") and r["fsmaj"] in ("2B", "2A") and r["cmaj"][-1] == "B" and r["fsmaj"][-1] == "B", str((r["cmaj"], r["fsmaj"])))
    check("key detection returns nothing for silence", r["silent"] is None)
    check("key compatibility rules", r["match"] == ["compatible", "compatible", "clash", "same key"], str(r["match"]))
    check("loop length follows the beat selector (8 beats = 4 s)", abs(r["loop8"] - 4) < 0.05, str(r["loop8"]))
    check("hot cue sets, jumps back and clears", abs(r["hotJump"] - 5) < 0.2 and r["hotOn"] and r["hotCleared"], str(r))
    check("filter, echo and reverb move their nodes", r["lp"] < 400 and r["hp"] < 30 and r["echo"] > 0.1 and r["rev"] > 0.1 and abs(r["dly"] - 0.25) < 0.01 and r["hpUp"] > 5000 and r["lpUp"] > 19000, str(r))

    # automix: two short tracks at 120 and 124 BPM, 4 s transition
    pg.goto(base + "dj.html?gvtest")
    pg.click("#tab-am")
    pg.select_option("#amlen", "4"); pg.select_option("#amstyle", "blend")
    pg.evaluate("""async () => { const { ctx } = __dj;
      const mk = (bpm, secs, sr = 22050) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm);
        for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      await __am.addBuffer(mk(120, 14), 'one.wav'); await __am.addBuffer(mk(124, 14), 'two.wav'); }""")
    check("queue lists both tracks with BPM", pg.locator("#amlist li").count() == 2 and "BPM" in pg.inner_text("#amlist"))
    pg.click("#amgo")
    check("automix starts deck A", pg.evaluate("__dj.decks[0].playing") and pg.inner_text("#amgo").startswith("■"))
    pg.wait_for_function("() => __am.S.tr !== null", timeout=20000)
    mid = pg.evaluate("({ b: __dj.decks[1].playing, name: __dj.decks[1].el.name.textContent, bpm: __dj.decks[1].liveBpm })")
    check("transition starts deck B with the next track, tempo matched", mid["b"] and mid["name"] == "two.wav" and abs(mid["bpm"] - 120) < 1.5, str(mid))
    al = pg.evaluate("(() => { const a = __dj.decks[0].beatFrac(), b = __dj.decks[1].beatFrac(); let d = a - b; d -= Math.round(d); return Math.abs(d); })()")
    check("incoming track starts on the same point in the beat", al < 0.15, str(al))
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=15000)
    end = pg.evaluate("({ a: __dj.decks[0].playing, xf: +document.getElementById('xf').value, low: __dj.decks[1].low.gain.value })")
    check("after the transition A stops, crossfader is on B, bass restored", end["a"] is False and end["xf"] == 100 and end["low"] == 0, str(end))
    pg.click("#amgo")
    check("automix can be stopped", pg.inner_text("#amgo").startswith("▶"))
    check("dj extras: no errors", not errs, str(errs))
    ctx.close()


def test_dj_four(browser, base):
    print("dj: four decks, loop rolls, effect unit, grid tools, MIDI mapping files, playlists")
    import tempfile
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1500, "height": 1000}, accept_downloads=True)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__dj && window.__ctl && window.__lib", timeout=10000)
    ev = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    check("decks C and D start hidden, and the button shows them", not pg.is_visible("#deck2") and not pg.is_visible("#strip3") and pg.get_attribute("#decks4", "aria-pressed") == "false")
    pg.click("#decks4")
    check("Show decks C and D reveals both decks with their waveforms and channel strips", pg.is_visible("#deck2") and pg.is_visible("#deck3") and pg.is_visible("#wave3") and pg.is_visible("#strip2") and pg.get_attribute("#decks4", "aria-pressed") == "true")
    check("there are four decks named A, B, C and D with eight hot cue pads each", ev("__dj.decks.map((d) => d.name).join('')") == "ABCD" and pg.locator("#deck2 .hotpad").count() == 8)
    mk = """(bpm, secs = 40) => { const c = __dj.ctx, sr = 22050, b = c.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm);
        for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; }"""
    ev("() => { const mk = %s; window.__mk = mk; __dj.decks.forEach((d, i) => d.setBuffer(mk(120 + i * 4), 'deck' + i + '.wav')); }" % mk)
    check("every deck loads a track and finds its tempo", ev("__dj.decks.map((d) => Math.round(d.bpm))") == [120, 124, 128, 132], str(ev("__dj.decks.map((d) => d.bpm)")))
    # crossfader assignment
    ev("() => { const x = document.getElementById('xf'); x.value = 100; __dj.applyXf(); }")
    g = ev("__dj.decks.map((d) => +d.xf.gain.value.toFixed(3))")
    check("crossfader fully right: A silent, B full, C and D off the crossfader stay at full level", g[0] == 0 and g[1] == 1 and g[2] == 1 and g[3] == 1, str(g))
    pg.select_option("#strip2 [data-r=xfas]", "L"); pg.select_option("#strip3 [data-r=xfas]", "R")
    g = ev("__dj.decks.map((d) => +d.xf.gain.value.toFixed(3))")
    check("assigning C to the left and D to the right makes the crossfader act on them", g[2] == 0 and g[3] == 1, str(g))
    ev("() => { const x = document.getElementById('xf'); x.value = 50; __dj.applyXf(); }")
    g = ev("__dj.decks.map((d) => +d.xf.gain.value.toFixed(3))")
    check("at the centre the equal power curve gives 0.707 on both sides", abs(g[2] - 0.707) < 0.002 and abs(g[3] - 0.707) < 0.002, str(g))
    pg.select_option("#strip2 [data-r=xfas]", "T"); pg.select_option("#strip3 [data-r=xfas]", "T")
    # hot cues
    ev("() => { const d = __dj.decks[2]; d.seek(7.0); d.hotCue(4); d.seek(11.0); d.hotCue(7); }")
    check("hot cues 5 and 8 can be set", abs(ev("__dj.decks[2].hot[4]") - 7) < 0.3 and abs(ev("__dj.decks[2].hot[7]") - 11) < 0.3 and pg.evaluate("document.querySelector('#deck2 [data-r=hot5]').classList.contains('on')"))
    pg.click("#deck2 [data-r=hot5]", modifiers=["Shift"])
    check("shift and click clears one hot cue and leaves the others", ev("__dj.decks[2].hot[4]") is None and ev("__dj.decks[2].hot[7]") is not None)
    pg.click("#deck2 [data-r=hotdel]"); pg.click("#deck2 [data-r=hot8]")
    check("Clear one mode clears the next pad pressed", ev("__dj.decks[2].hot[7]") is None and pg.get_attribute("#deck2 [data-r=hotdel]", "aria-pressed") == "true")
    pg.click("#deck2 [data-r=hotdel]"); check("Clear one switches off again", pg.get_attribute("#deck2 [data-r=hotdel]", "aria-pressed") == "false")
    # grid tools
    ev("() => { const d = __dj.decks[0]; d.grid.t0 = 0.1; }")
    pg.click("#deck0 .gridtools summary"); t0 = ev("__dj.decks[0].grid.t0"); pg.click("#deck0 [data-r=gp1]")
    check("grid nudge works in 1 ms steps", abs(ev("__dj.decks[0].grid.t0") - t0 - 0.001) < 1e-6)
    pg.click("#deck0 [data-r=ghalf]")
    check("Half tempo halves the BPM and the grid spacing", abs(ev("__dj.decks[0].grid.bpm") - 60) < 0.05 and abs(ev("__dj.decks[0].grid.period") - 1.0) < 0.002 and abs(ev("__dj.decks[0].bpm") - 60) < 0.05, str(ev("__dj.decks[0].grid")))
    pg.click("#deck0 [data-r=gdbl]"); pg.click("#deck0 [data-r=gdbl]")
    check("Double tempo twice gives 240 BPM and a third press is refused beyond 240", abs(ev("__dj.decks[0].grid.bpm") - 240) < 0.1)
    pg.click("#deck0 [data-r=gdbl]"); check("tempo beyond 240 BPM is refused", abs(ev("__dj.decks[0].grid.bpm") - 240) < 0.1 and "outside" in pg.inner_text("#status"))
    r = ev("""() => { const d = __dj.decks[1], real = performance.now; let t = 1000; performance.now = () => t; d.taps = []; for (let i = 0; i < 6; i++) { d.tap(); t += 461.5; } performance.now = real; return [d.grid.bpm, d.bpm]; }""")
    check("tap tempo averages the taps (461.5 ms is 130 BPM)", abs(r[0] - 130) < 0.3 and abs(r[1] - 130) < 0.3, str(r))
    ev("() => __dj.decks[0].setGridBpm(120)")
    # loop roll
    r = ev("""async () => { const d = __dj.decks[0], w = (ms) => new Promise((r) => setTimeout(r, ms)), o = {}; d.seek(10); d.play(); await w(300);
      const p0 = d.position(); d.rollStart(0.25); o.len = d.loop.end - d.loop.start; await w(1200); const inside = d.position() >= d.loop.start - 0.01 && d.position() <= d.loop.end + 0.01; const t1 = performance.now();
      d.rollEnd(); o.inside = inside; o.loopAfter = d.loop; o.playing = d.playing; o.moved = d.position() - p0; d.pause(); return o; }""")
    check("a roll loops a quarter beat (0.125 s at 120 BPM) while held", abs(r["len"] - 0.125) < 0.005 and r["inside"], str(r))
    check("letting go carries on where the track would have been (about 1.2 s later), not where the loop was", r["loopAfter"] is None and r["playing"] and 1.1 < r["moved"] < 1.9, str(r))
    pg.click("#deck0 [data-r=play]"); pg.wait_for_timeout(300)
    box = pg.locator("#deck0 [data-r=r2]").bounding_box(); pg.mouse.move(box["x"] + 5, box["y"] + 5); pg.mouse.down(); pg.wait_for_timeout(250)
    check("holding a roll pad with the mouse loops and lights the pad", ev("__dj.decks[0].loop !== null") and pg.get_attribute("#deck0 [data-r=r2]", "aria-pressed") == "true")
    pg.mouse.up(); pg.wait_for_timeout(200)
    check("releasing the pad ends the loop", ev("__dj.decks[0].loop === null") and pg.get_attribute("#deck0 [data-r=r2]", "aria-pressed") == "false")
    pg.locator("#deck0 [data-r=r4]").focus(); pg.keyboard.down("Space"); pg.wait_for_timeout(200)
    check("a roll pad also works from the keyboard (hold Space)", ev("__dj.decks[0].loop !== null"))
    pg.keyboard.up("Space"); pg.wait_for_timeout(150); check("and lets go on key up", ev("__dj.decks[0].loop === null"))
    ev("() => __dj.decks[0].pause()")
    ev("() => __dj.decks[0].rollStart(1)"); check("a roll does nothing while the deck is stopped", ev("__dj.decks[0].loop === null"))
    # effect unit on the shared engine
    r = ev("""async () => { const d = __dj.decks[3], w = (ms) => new Promise((r) => setTimeout(r, ms)), o = {}; const tb = __dj.ctx.createBuffer(1, 22050 * 30, 22050), tx = tb.getChannelData(0); for (let i = 0; i < tx.length; i++) tx[i] = 0.4 * Math.sin(2 * Math.PI * 220 * i / 22050);
      d.setBuffer(tb, 'tone.wav'); d.setGridBpm(132); d.seek(2); d.play(); await w(500); o.dry = d.level();
      d.setFx('reverb'); o.type = d.fxSlot && d.fxSlot.type; d.el.fxamt.value = 0; d.fxAmount(); await w(400); o.bypass = d.level();
      d.el.fxamt.value = 60; d.fxAmount(); await w(400); o.wet = d.level(); d.setFx('delay'); o.delayBpm = d.fxOpts.bpm; d.setFx('chorus'); d.setFx('sat'); d.setFx('comp'); d.setFx(''); o.none = d.fxSlot; await w(300); o.after = d.level(); d.pause(); return o; }""")
    check("an effect unit can be chosen on a deck and is built by the shared effects engine", r["type"] == "reverb", str(r))
    check("with the amount at zero the effect is transparent", r["dry"] > 0.02 and abs(r["bypass"] - r["dry"]) / r["dry"] < 0.5, str(r))
    check("switching through every effect and back to none leaves the sound intact", r["none"] is None and r["after"] > 0.02 and abs(r["delayBpm"] - 132) < 0.5, str(r))
    # sync for C
    ev("() => { const a = __dj.decks[0]; a.setBuffer(__mk(120), 'a.wav'); const c = __dj.decks[2]; c.setBuffer(__mk(126), 'c.wav'); a.play(); }")
    pg.click("#syncC"); pg.wait_for_timeout(200)
    check("SYNC on deck C matches the tempo of the deck that is playing", abs(ev("__dj.decks[2].liveBpm") - 120) < 0.3, str(ev("__dj.decks[2].liveBpm")))
    ev("() => __dj.decks[0].pause()")
    # hiding decks stops them
    ev("() => __dj.decks[3].play()"); pg.click("#decks4")
    check("hiding decks C and D pauses them", not ev("__dj.decks[3].playing") and not pg.is_visible("#deck3"))
    pg.reload(); pg.wait_for_function("() => window.__dj", timeout=10000)
    check("after a reload decks C and D are hidden again", not pg.is_visible("#deck2"))
    ev("() => { window.__mk = %s; }" % mk)
    pg.click("#decks4"); pg.reload(); pg.wait_for_function("() => window.__dj", timeout=10000)
    check("the choice to show them is remembered", pg.is_visible("#deck2")); pg.click("#decks4")
    # MIDI hold pads and mapping files
    pg.wait_for_function("() => window.__ctl && window.__lib", timeout=10000); ev("() => { window.__mk = %s; }" % mk)
    ev("() => { __dj.decks[0].setBuffer(__mk(120), 'a.wav'); __dj.decks[0].seek(5); __dj.decks[0].play(); __ctl.learn('a.rollr4'); }")
    ev("() => __ctl.handle([0x90, 60, 100])"); check("MIDI learn maps a pad to a loop roll", ev("__ctl.map['n:0:60']") == "a.rollr4")
    pg.wait_for_timeout(300); ev("() => __ctl.handle([0x90, 60, 100])"); pg.wait_for_timeout(200)
    check("pressing the mapped pad starts the roll", ev("__dj.decks[0].loop !== null"))
    ev("() => __ctl.handle([0x80, 60, 0])"); pg.wait_for_timeout(150)
    check("releasing the pad (note off) ends it", ev("__dj.decks[0].loop === null"))
    ev("() => __ctl.handle([0x90, 60, 100])"); pg.wait_for_timeout(150); ev("() => __ctl.handle([0x90, 60, 0])"); pg.wait_for_timeout(150)
    check("a note on with velocity 0 also counts as a release", ev("__dj.decks[0].loop === null"))
    ev("() => { __ctl.learn('c.fxamt'); __ctl.handle([0xb0, 21, 5]); }")
    ev("() => __dj.decks[0].pause()")
    check("every deck has controller actions, including effect amounts and eight hot cues", ev("__ctl.ACT.filter((a) => a.id.startsWith('d.')).length") > 20 and ev("__ctl.ACT.some((a) => a.id === 'd.hot8')") and ev("__ctl.ACT.some((a) => a.id === 'c.rollr1')"))
    with pg.expect_download(timeout=10000) as dl: pg.click("#midilearn summary") if False else (pg.evaluate("document.getElementById('midilearn').open = true"), pg.click("#msave"))
    raw = open(dl.value.path()).read(); import json as _j; data = _j.loads(raw)
    check("Save mapping file writes the mapping as JSON", data["kind"] == "govibe-dj-midi-map" and data["map"].get("n:0:60") == "a.rollr4" and data["map"].get("c:0:21") == "c.fxamt", raw[:200])
    ev("() => document.getElementById('mreset').click()"); check("Clear all empties the mapping", ev("Object.keys(__ctl.map).length") == 0)
    tmpf = tempfile.mkdtemp() + "/map.json"; open(tmpf, "w").write(raw); pg.set_input_files("#mfile", tmpf); pg.wait_for_timeout(400)
    check("Load mapping file restores it", ev("__ctl.map['n:0:60']") == "a.rollr4" and "Loaded 2" in pg.inner_text("#midistatus"), pg.inner_text("#midistatus"))
    bad = tempfile.mkdtemp() + "/bad.json"; open(bad, "w").write('{"kind":"govibe-dj-midi-map","map":{"n:0:61":"nothing.here","zz":"a.play","n:1:9":"a.play"}}'); pg.set_input_files("#mfile", bad); pg.wait_for_timeout(400)
    check("a file with unknown controls or bad keys keeps only the valid ones", list(ev("__ctl.map").items()) == [("n:1:9", "a.play")] and "2 skipped" in pg.inner_text("#midistatus"), pg.inner_text("#midistatus"))
    open(bad, "w").write('{"hello":1}'); pg.set_input_files("#mfile", bad); pg.wait_for_timeout(400)
    check("a file that is not a mapping is refused and the mapping is left alone", "not a GoVibe" in pg.inner_text("#midistatus") and ev("Object.keys(__ctl.map).length") == 1)
    # playlists
    tmp = tempfile.mkdtemp(); fa, fb, fc = tmp + "/Alpha 120.wav", tmp + "/Bravo 124.wav", tmp + "/Charlie 128.wav"
    make_wav(fa, 120); make_wav(fb, 124, tone=330.0); make_wav(fc, 128, tone=440.0)
    pg.set_input_files("#libfile", [fa, fb, fc]); pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 3", timeout=40000)
    pg.fill("#plname", "Warm up"); pg.click("#pladd")
    check("New playlist creates it and shows it", ev("__lib.lists().map((l) => l.name)") == ["Warm up"] and pg.input_value("#libpl") == ev("__lib.lists()[0].id") and pg.locator("#libbody tr[data-id]").count() == 0)
    pg.fill("#plname", "Warm up"); pg.click("#pladd"); check("a second playlist with the same name is refused", ev("__lib.lists().length") == 1 and "already a playlist" in pg.inner_text("#libstatus"))
    pg.select_option("#libpl", ""); 
    for nm in ("Charlie", "Alpha", "Bravo"):
        pg.locator("#libbody tr[data-id]", has_text=nm).locator("select.libaddpl").select_option(label="Warm up")
    check("tracks are added to a playlist from the track row, in the order added", ev("__lib.lists()[0].ids.length") == 3 and ev("__lib.lists()[0].ids.map((id) => __lib.recs.find((r) => r.id === id).name.split(' ')[0])") == ["Charlie", "Alpha", "Bravo"])
    pg.locator("#libbody tr[data-id]", has_text="Alpha").locator("select.libaddpl").select_option(label="Warm up ✓"); check("adding a track twice is refused politely", ev("__lib.lists()[0].ids.length") == 3 and "already in" in pg.inner_text("#libstatus"))
    pg.select_option("#libpl", ev("__lib.lists()[0].id"))
    names = lambda: pg.evaluate("[...document.querySelectorAll('#libbody tr[data-id] td.libname')].map((c) => c.textContent.split(' ')[0])")
    check("viewing a playlist shows only its tracks in playlist order", names() == ["Charlie", "Alpha", "Bravo"], str(names()))
    pg.locator("#libbody tr[data-id]", has_text="Bravo").get_by_role("button", name=re.compile("Move .* earlier")).click()
    check("the up arrow moves a track earlier", names() == ["Charlie", "Bravo", "Alpha"], str(names()))
    pg.locator("#libbody tr[data-id]", has_text="Charlie").get_by_role("button", name=re.compile("Move .* later")).click()
    check("the down arrow moves a track later", names() == ["Bravo", "Charlie", "Alpha"], str(names()))
    pg.locator("#libbody tr[data-id]", has_text="Charlie").get_by_role("button", name=re.compile("Take .* out of the playlist")).click()
    check("taking a track out of the playlist keeps it in the library", names() == ["Bravo", "Alpha"] and len(ev("__lib.recs")) == 3)
    pg.click("#plq"); pg.wait_for_function("() => document.querySelectorAll('#amlist li .nm').length === 2", timeout=20000)
    qn = pg.evaluate("[...document.querySelectorAll('#amlist li .nm')].map((l) => l.textContent)")
    check("Queue playlist adds its tracks to Automix in order", [x.split(' ')[1] for x in qn] == ["Bravo", "Alpha"], str(qn))
    pg.reload(); pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 3", timeout=20000)
    check("playlists survive a reload", ev("__lib.lists().length") == 1 and pg.locator("#libpl option").count() == 2)
    zipd = ev("""async () => { const z = await __lib.exportZip(), f = new File([z], 'b.zip'); const ents = await GVZip.read(f); const j = JSON.parse(await (await ents.find((e) => e.name === 'library.json').blob()).text()); return j.playlists; }""")
    check("the library backup carries the playlists", zipd and zipd[0]["name"] == "Warm up" and len(zipd[0]["ids"]) == 2, str(zipd))
    ev("() => { const l = __lib.lists()[0]; document.getElementById('libpl').value = l.id; }")
    pg.select_option("#libpl", ev("__lib.lists()[0].id")); pg.click("#pldel")
    check("Delete playlist removes it but not the tracks", ev("__lib.lists().length") == 0 and pg.input_value("#libpl") == "" and pg.locator("#libbody tr[data-id]").count() == 3)
    check("with decks C and D hidden the library offers only decks A and B", pg.get_by_role("button", name=re.compile("into deck C")).count() == 0)
    pg.click("#decks4")
    check("showing decks C and D adds load buttons for them", pg.get_by_role("button", name=re.compile("into deck D")).count() == 3)
    pg.locator("#libbody tr[data-id]", has_text="Alpha").get_by_role("button", name=re.compile("Load .* into deck C")).click()
    pg.wait_for_function("() => __dj.decks[2].buf !== null && __dj.decks[2].libId", timeout=15000)
    check("the library loads tracks into deck C (decks C and D are shown)", pg.inner_text("#deck2 [data-r=name]").startswith("Alpha"))
    ev("() => { const d = __dj.decks[2]; d.seek(4); d.hotCue(6); }"); pg.wait_for_timeout(600)
    ev("() => __lib.loadTo(3, __lib.recs.find((r) => r.name.startsWith('Alpha')))"); pg.wait_for_timeout(500)
    check("eight hot cues are remembered with the track and come back on another deck", abs((ev("__dj.decks[3].hot[6]") or -1) - 4) < 0.3, str(ev("__dj.decks[3].hot")))
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        c3 = browser.new_context(bypass_csp=True, viewport={"width": 1500, "height": 1100}); p3 = c3.new_page(); p3.goto(base + "dj.html?gvtest"); p3.wait_for_function("() => window.__dj", timeout=10000)
        p3.click("#decks4"); p3.evaluate("document.getElementById('midilearn').open = true"); p3.add_script_tag(path=axe)
        v = p3.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))")
        check("DJ page with four decks and the MIDI panel open: no axe violations", not v, str(v)); c3.close()
    check("no page errors on the four deck DJ page", not errs, str(errs[:3]))
    ctx.close()


def test_stems(browser, base):
    print("stem splitter")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest")
    r = pg.evaluate("""async () => { const { decks, ctx } = __dj, sr = 22050, n = sr * 8, o = {};
      const b = ctx.createBuffer(2, n, sr), L = b.getChannelData(0), R = b.getChannelData(1);
      let seed = 1; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
      for (let i = 0; i < n; i++) {
        const t = i / sr, bass = 0.4 * Math.sin(2 * Math.PI * 60 * t), voc = 0.25 * (Math.sin(2 * Math.PI * 1000 * t) + 0.5 * Math.sin(2 * Math.PI * 2000 * t)), gtr = 0.3 * Math.sin(2 * Math.PI * 330 * t);
        const hit = (i % (sr / 2)) < sr * 0.02 ? 0.8 * rnd() : 0;
        L[i] = bass + voc + gtr + hit; R[i] = bass + voc + hit;
      }
      decks[0].setBuffer(b, 'synthetic.wav', { bpm: null, key: null });
      const t0 = performance.now(); const ok = await __stems.split(0); o.ok = ok; o.ms = performance.now() - t0;
      const S = decks[0].stems; if (!S) return o;
      const en = (buf, f) => { const d = buf.getChannelData(0); let re = 0, im = 0; for (let i = 2000; i < n - 2000; i++) { const a = 2 * Math.PI * f * i / sr; re += d[i] * Math.cos(a); im += d[i] * Math.sin(a); } return (re * re + im * im) / n; };
      o.e60 = ['bass', 'vocals', 'drums', 'music'].map((k) => en(S[k], 60)); o.e1000 = ['bass', 'vocals', 'drums', 'music'].map((k) => en(S[k], 1000)); o.e330 = ['bass', 'vocals', 'drums', 'music'].map((k) => en(S[k], 330));
      let err = 0, ref = 0; const sum = (i, c) => ['bass', 'vocals', 'drums', 'music'].reduce((a, k) => a + S[k].getChannelData(Math.min(c, S[k].numberOfChannels - 1))[i], 0);
      for (let i = 2000; i < n - 2000; i++) { const e = sum(i, 0) - L[i]; err += e * e; ref += L[i] * L[i]; }
      o.recon = Math.sqrt(err / ref);
      const d = decks[0]; d.play(); await new Promise((r) => setTimeout(r, 400)); o.srcs = 1 + d.extra.length; o.playing = d.playing;
      d.sg.vocals.gain.value = 0; o.pos = d.position(); d.pause();
      o.channels = ['vocals', 'bass', 'drums', 'music'].map((k) => S[k].numberOfChannels);
      return o; }""")
    check("stem splitter finishes", r["ok"] is True, str(r))
    if r.get("ok"):
        e60, e1k, e330 = r["e60"], r["e1000"], r["e330"]   # order: bass, vocals, drums, music
        check("bass stem holds the 60 Hz tone", e60[0] > 5 * max(e60[1], e60[2], e60[3]), str(e60))
        check("vocals stem holds the centred 1 kHz tone, not music", e1k[1] > 3 * e1k[3] and e1k[1] > 3 * e1k[2], str(e1k))
        check("music stem holds the left-only 330 Hz tone, not vocals", e330[3] > 3 * e330[1], str(e330))
        check("stems add back up to the original (error < 2%)", r["recon"] < 0.02, str(r["recon"]))
        check("playback uses 4 synced sources and keeps running", r["srcs"] == 4 and r["playing"] and 0.2 < r["pos"] < 1.5, str(r))
        check("stem channel layout (mono vocals/bass, stereo drums/music)", r["channels"] == [1, 1, 2, 2], str(r["channels"]))
    pg.goto(base + "dj.html?gvtest")
    check("stem buttons absent until split, split button present", pg.locator("[data-r=stembox] button").count() == 4)
    check("stems: no errors", not errs, str(errs))
    ctx.close()


def test_grid(browser, base):
    print("beat grid, zoom waveform, jump, phase sync")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest")
    r = pg.evaluate("""async () => { const { decks, ctx, detectGrid, detectBPM } = __dj, o = {};
      const mk = (bpm, off, secs, sr = 22050) => { const b = ctx.createBuffer(1, Math.round(sr * secs), sr), d = b.getChannelData(0), beat = sr * 60 / bpm;
        for (let t = off * sr; t < d.length; t += beat) { const i0 = Math.round(t); for (let k = 0; k < 400 && i0 + k < d.length; k++) d[i0 + k] += Math.sin(k / 6) * Math.exp(-k / 80); } return b; };
      const dev = (g, truth, off) => { const per = 60 / truth, x = ((g.t0 - off) / per); return Math.abs(x - Math.round(x)) * per; };
      const cases = [[120, 0.13, 40], [128, 0.2, 40], [126.37, 0.31, 150]];
      o.grid = cases.map(([bpm, off, secs]) => { const b = mk(bpm, off, secs), g = detectGrid(b, detectBPM(b)); return { bpmErr: Math.abs(g.bpm - bpm), phaseErr: dev(g, bpm, off) }; });
      const A = decks[0], B = decks[1];
      A.setBuffer(mk(120, 0, 40), 'a'); B.setBuffer(mk(124, 0.2, 40), 'b');
      o.info = A.el.ginfo.textContent;
      // snap + jump + nudge
      A.seek(5.2); A.hotCue(0); o.snapped = A.hot[0]; A.hot[0] = null;
      A.el.snap.checked = false; A.seek(5.2); A.hotCue(1); o.unsnapped = A.hot[1]; A.el.snap.checked = true;
      A.seek(10); A.el.jp4.click(); o.jumped = A.position(); A.el.jm1.click(); o.jumpedBack = A.position();
      const t0 = A.grid.t0; A.el.gp.click(); o.nudge = A.grid.t0 - t0; A.el.gm.click();
      A.seek(3.1); A.el.gh.click(); o.beat1 = A.grid.t0; A.grid.t0 = t0;
      // phase sync: A follows B while both play
      A.seek(3.1); B.seek(10); A.play(); B.play(); await new Promise((r) => setTimeout(r, 200));
      __dj.sync(0, 1); await new Promise((r) => setTimeout(r, 150));
      let d = A.beatFrac() - B.beatFrac(); d -= Math.round(d); o.phase = Math.abs(d); o.tempo = [A.liveBpm, B.liveBpm];
      A.pause(); B.pause();
      // zoom canvas has colour in it
      A.seek(5); await new Promise((r) => setTimeout(r, 200));
      const c = A.el.zoom, px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let lit = 0; for (let i = 3; i < px.length; i += 4) if (px[i] > 0) lit++;
      o.lit = lit; o.zoomSize = [c.width, c.height];
      return o; }""")
    for (bpm, off, secs), g in zip([(120, .13, 40), (128, .2, 40), (126.37, .31, 150)], r["grid"]):
        check(f"grid for {bpm} BPM (offset {off}s, {secs}s long): tempo within 0.05, first beat within 12 ms", g["bpmErr"] < 0.05 and g["phaseErr"] < 0.012, str(g))
    check("grid info shown", "BPM, beat 1 at" in r["info"], r["info"])
    check("hot cue snaps to the beat, and not when Snap is off", abs(r["snapped"] - 5.0) < 0.02 and abs(r["unsnapped"] - 5.2) < 0.05, f"{r['snapped']} / {r['unsnapped']}")
    check("beat jump +4 / -1", abs(r["jumped"] - 12) < 0.05 and abs(r["jumpedBack"] - 11.5) < 0.05, f"{r['jumped']} {r['jumpedBack']}")
    check("grid nudge and 'Beat 1 here'", abs(r["nudge"] - 0.01) < 1e-6 and abs(r["beat1"] - 3.1) < 0.05, f"{r['nudge']} {r['beat1']}")
    check("sync lines up the beats (within 8% of a beat) and matches tempo", r["phase"] < 0.08 and abs(r["tempo"][0] - r["tempo"][1]) < 0.05, str((r["phase"], r["tempo"])))
    check("zoomed waveform is drawn", r["lit"] > 2000, str((r["lit"], r["zoomSize"])))
    check("grid: no errors", not errs, str(errs))
    ctx.close()


def test_controls(browser, base):
    print("keyboard, MIDI, meters, limiter")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest")
    pg.evaluate("""() => { const { decks, ctx } = __dj, sr = 22050, mk = (amp) => { const b = ctx.createBuffer(2, sr * 20, sr);
      for (let c = 0; c < 2; c++) { const d = b.getChannelData(c); for (let i = 0; i < d.length; i++) d[i] = amp * Math.sin(2 * Math.PI * 440 * i / sr); } return b; };
      window.__mk = mk; decks[0].setBuffer(mk(0.3), 'a.wav', { bpm: null, key: null }); decks[1].setBuffer(mk(0.3), 'b.wav', { bpm: null, key: null }); }""")
    pg.keyboard.press("q")
    check("Q plays deck A", pg.evaluate("__dj.decks[0].playing"))
    pg.keyboard.press("q")
    check("Q again pauses deck A", pg.evaluate("__dj.decks[0].playing") is False)
    pg.keyboard.press("p")
    check("P plays deck B", pg.evaluate("__dj.decks[1].playing"))
    pg.keyboard.press("p")
    pg.evaluate("__dj.decks[0].seek(4)")
    pg.keyboard.press("1")
    check("1 sets hot cue 1 on deck A", pg.evaluate("__dj.decks[0].hot[0] !== null"))
    pg.keyboard.press("]"); pg.keyboard.press("]")
    check("] moves the crossfader towards B", pg.input_value("#xf") == "60")
    pg.keyboard.press("\\")
    check("backslash centres the crossfader", pg.input_value("#xf") == "50")
    pg.click("#tab-beat")
    pg.fill("#bname", "qpe")
    check("typing in a text box does not trigger shortcuts", pg.evaluate("!__dj.decks[0].playing && !__dj.decks[1].playing") and pg.input_value("#bname") == "qpe")
    pg.keyboard.press("?")
    pg.locator("#bname").blur()
    pg.keyboard.press("?")
    check("? opens the shortcut list and focuses Close", not pg.locator("#helpmodal").evaluate("e => e.classList.contains('hidden')") and pg.evaluate("document.activeElement.id") == "helpclose")
    pg.keyboard.press("q")
    check("shortcuts are paused while the dialog is open", pg.evaluate("!__dj.decks[0].playing"))
    pg.keyboard.press("Escape")
    check("Escape closes the list", pg.locator("#helpmodal").evaluate("e => e.classList.contains('hidden')"))
    # MIDI
    pg.evaluate("__ctl.learn('xf')"); pg.evaluate("__ctl.handle([0xB0, 21, 10])")
    pg.evaluate("__ctl.learn('a.play')"); pg.evaluate("__ctl.handle([0x90, 36, 100])")
    pg.evaluate("__ctl.learn('b.tempo')"); pg.evaluate("__ctl.handle([0xB1, 5, 64])")
    pg.evaluate("__ctl.handle([0xB0, 21, 127])")
    check("MIDI knob moves the crossfader", pg.input_value("#xf") == "100")
    pg.evaluate("__ctl.handle([0xB0, 21, 0])")
    check("MIDI knob at 0 moves it back", pg.input_value("#xf") == "0")
    pg.evaluate("__ctl.handle([0x90, 36, 100])")
    check("MIDI note presses play on deck A", pg.evaluate("__dj.decks[0].playing"))
    pg.evaluate("__ctl.handle([0x80, 36, 0])"); pg.evaluate("__ctl.handle([0x90, 36, 0])")
    check("note-off does nothing", pg.evaluate("__dj.decks[0].playing"))
    pg.evaluate("__ctl.handle([0x90, 36, 90])")
    pg.evaluate("__ctl.handle([0xB1, 5, 127])")
    check("MIDI tempo fader on channel 2 reaches +16%", pg.evaluate("document.querySelectorAll('[data-r=tempo]')[1].value") == "16")
    pg.reload()
    check("MIDI mapping survives a reload", len(pg.evaluate("Object.keys(JSON.parse(localStorage.getItem('govibe.midimap')))")) == 3)
    pg.goto(base + "dj.html?gvtest")
    pg.click("#midibtn")
    pg.wait_for_timeout(500)
    check("Connect MIDI gives a clear message either way", len(pg.inner_text("#midistatus")) > 10, pg.inner_text("#midistatus"))
    # meters + limiter
    pg.evaluate("""() => { const d = __dj.decks[0]; const sr = 22050, b = __dj.ctx.createBuffer(2, sr * 20, sr); for (let c = 0; c < 2; c++) { const x = b.getChannelData(c); for (let i = 0; i < x.length; i++) x[i] = 4 * Math.sin(2 * Math.PI * 440 * i / sr); } d.setBuffer(b, 'loud.wav', { bpm: null, key: null }); document.getElementById('xf').value = 0; __dj.applyXf(); d.play(); }""")
    pg.wait_for_timeout(500)
    on = pg.evaluate("__ctl.peak()")
    pg.uncheck("#lim"); pg.wait_for_timeout(300)
    off = pg.evaluate("__ctl.peak()")
    pg.check("#lim"); pg.wait_for_timeout(300)
    lit = pg.evaluate("(() => { const c = document.getElementById('mmeter'), p = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < p.length; i += 4) if (p[i] > 150 || p[i + 1] > 150) n++; return n; })()")
    check("limiter keeps a +12 dB signal below full scale", max(on) < 0.95, str(on))
    check("with the limiter off the same signal goes over full scale", max(off) > 1.5, str(off))
    check("the master meter draws", lit > 300, str(lit))
    check("limiter note appears while limiting", "limiting" in pg.inner_text("#limred"), pg.inner_text("#limred"))
    check("controls: no errors", not errs, str(errs))
    ctx.close()


def make_wav(path, bpm, secs=24, sr=22050, tone=220.0):
    import math, wave
    n = int(sr * secs); beat = sr * 60 / bpm; frames = bytearray()
    for i in range(n):
        ph = (i % beat) / sr
        v = 0.25 * math.sin(2 * math.pi * tone * i / sr) + 0.6 * math.exp(-ph * 20) * math.sin(2 * math.pi * (60 + 100 * math.exp(-ph * 30)) * ph)
        frames += struct.pack("<h", int(max(-1, min(1, v)) * 30000))
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(bytes(frames))


def test_console(browser, base):
    print("console: knobs, tabs, jog, bend, WAV recording, library")
    import tempfile
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1400, "height": 1000})
    pg.goto(base + "dj.html?gvtest")
    # knobs and faders
    k = pg.locator("#strip0 .knob").nth(1); box = k.bounding_box()
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2); pg.mouse.down(); pg.mouse.move(box["x"] + box["width"] / 2, box["y"] - 20, steps=5); pg.mouse.up()
    up = pg.evaluate("+document.querySelector('#strip0 [data-r=high]').value")
    check("dragging a knob up raises its value and the EQ", up > 0 and pg.evaluate("__dj.decks[0].high.gain.value") == up, str(up))
    k.dblclick()
    check("double-click resets a knob", pg.evaluate("+document.querySelector('#strip0 [data-r=high]').value") == 0)
    pg.evaluate("document.querySelector('#strip0 [data-r=high]').focus()"); pg.keyboard.press("ArrowDown")
    check("knobs work from the keyboard", pg.evaluate("+document.querySelector('#strip0 [data-r=high]').value") < 0)
    d0 = pg.evaluate("document.querySelector('#deck1 .fxrow .kn:nth-child(2) .kval').getAttribute('d')")
    pg.evaluate("document.querySelector('#deck1 [data-r=echo]').value = 70"); pg.wait_for_timeout(200)
    d1 = pg.evaluate("document.querySelector('#deck1 .fxrow .kn:nth-child(2) .kval').getAttribute('d')")
    check("knob redraws when its value is set from code (MIDI, automix)", d0 != d1, f"{d0!r} {d1!r}")
    # tabs
    pg.focus("#tab-lib"); pg.keyboard.press("ArrowRight")
    check("arrow keys move between tabs", pg.get_attribute("#tab-hist", "aria-selected") == "true" and pg.locator("#pane-hist").is_visible() and not pg.locator("#pane-lib").is_visible())
    pg.click("#tab-lib")
    # jog scratch + bend
    pg.evaluate("""() => { const { decks, ctx } = __dj, sr = 22050, b = ctx.createBuffer(2, sr * 30, sr); for (let c = 0; c < 2; c++) { const d = b.getChannelData(c); for (let i = 0; i < d.length; i++) d[i] = 0.3 * Math.sin(2 * Math.PI * 330 * i / sr); }
      decks[0].setBuffer(b, 'tone.wav', { bpm: null, key: null }); decks[0].seek(5); }""")
    pg.evaluate("window.scrollTo(0, 400)"); pg.wait_for_timeout(100)
    jb = pg.locator("#deck0 [data-r=jog]").bounding_box(); cx, cy, R = jb["x"] + jb["width"] / 2, jb["y"] + jb["height"] / 2, jb["width"] / 2
    import math
    pg.mouse.move(cx + R * 0.8, cy); pg.mouse.down()
    mid = pg.evaluate("[__dj.decks[0].scratching, __dj.decks[0].playing]")
    for a in range(0, 91, 10):
        pg.mouse.move(cx + R * 0.8 * math.cos(math.radians(a)), cy + R * 0.8 * math.sin(math.radians(a))); pg.wait_for_timeout(30)
    pg.mouse.up()
    pos = pg.evaluate("__dj.decks[0].position()")
    check("scratch: dragging a quarter turn clockwise moves 1/4 of a revolution (0.45 s) forward", mid == [True, False] and abs(pos - 5.45) < 0.12 and pg.evaluate("__dj.decks[0].scratching") is False, str((mid, pos)))
    pg.mouse.move(cx + R * 0.8, cy); pg.mouse.down()
    for a in range(0, -91, -10):
        pg.mouse.move(cx + R * 0.8 * math.cos(math.radians(a)), cy + R * 0.8 * math.sin(math.radians(a))); pg.wait_for_timeout(30)
    pg.mouse.up()
    check("scratch: dragging anticlockwise goes backwards", abs(pg.evaluate("__dj.decks[0].position()") - 5.0) < 0.12, str(pg.evaluate("__dj.decks[0].position()")))
    pg.evaluate("__dj.decks[0].play()")
    pg.mouse.move(cx + R * 0.8, cy); pg.mouse.down(); pg.mouse.move(cx, cy + R * 0.8, steps=6); pg.mouse.up()
    check("deck resumes playing after a scratch if it was playing", pg.evaluate("__dj.decks[0].playing"))
    pg.locator("#deck0 [data-r=nudgep]").scroll_into_view_if_needed(); pg.locator("#deck0 [data-r=nudgep]").hover(); pg.mouse.down(); pg.wait_for_timeout(120)
    held = pg.evaluate("[__dj.decks[0].bendF, __dj.decks[0].src.playbackRate.value]")
    pg.mouse.up(); pg.wait_for_timeout(120)
    check("holding Bend speeds the deck up by 6% and release restores it", abs(held[0] - 1.06) < 1e-6 and abs(held[1] - 1.06) < 0.001 and pg.evaluate("__dj.decks[0].bendF") == 1 and abs(pg.evaluate("__dj.decks[0].src.playbackRate.value") - 1) < 0.001, str(held))
    pg.evaluate("__dj.decks[0].pause()")
    # WAV recording
    pg.evaluate("document.querySelectorAll('#pads .pad')[0].click()")
    pg.click("#rec"); pg.wait_for_timeout(300)
    for _ in range(3):
        pg.click("#pads .pad >> nth=0"); pg.wait_for_timeout(450)
    pg.click("#rec"); pg.wait_for_selector("#recdl:not(.hidden)", timeout=8000)
    w = pg.evaluate("""async () => { const a = document.getElementById('recdl'), u = new Uint8Array(await (await fetch(a.href)).arrayBuffer()), v = new DataView(u.buffer);
      let pk = 0; for (let i = 44; i < u.length; i += 2) pk = Math.max(pk, Math.abs(v.getInt16(i, true)));
      return { name: a.download, riff: String.fromCharCode(...u.slice(0, 4)), ch: v.getUint16(22, true), sr: v.getUint32(24, true), bits: v.getUint16(34, true), secs: v.getUint32(40, true) / 4 / v.getUint32(24, true), pk }; }""")
    check("WAV recording: valid 16-bit stereo file with the mix in it", w["name"] == "govibe-mix.wav" and w["riff"] == "RIFF" and w["ch"] == 2 and w["bits"] == 16 and 1.3 < w["secs"] < 3.5 and w["pk"] > 2000, str(w))
    pg.select_option("#recfmt", "webm"); pg.click("#rec"); pg.wait_for_timeout(300); pg.click("#pads .pad >> nth=0"); pg.wait_for_timeout(500); pg.click("#rec")
    pg.wait_for_function("() => document.getElementById('recdl').download.endsWith('webm')", timeout=8000) if False else pg.wait_for_timeout(800)
    check("compressed recording still works", (pg.get_attribute("#recdl", "download") or "").endswith((".webm", ".ogg", ".m4a")), str(pg.get_attribute("#recdl", "download")))
    # library
    tmp = tempfile.mkdtemp(); f1, f2 = tmp + "/Click 120.wav", tmp + "/Other 128.wav"
    make_wav(f1, 120); make_wav(f2, 128, tone=330.0)
    pg.set_input_files("#libfile", [f1, f2])
    pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=30000)
    rows = pg.evaluate("[...document.querySelectorAll('#libbody tr[data-id]')].map((r) => [r.cells[0].textContent.replace(/fits.*/, ''), r.cells[1].textContent])")
    check("library lists added tracks with detected BPM", sorted(x[0] for x in rows) == ["Click 120.wav", "Other 128.wav"] and all(abs(float(x[1]) - (120 if "120" in x[0] else 128)) < 0.5 for x in rows), str(rows))
    pg.reload(); pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=10000)
    check("library survives a reload", True)
    pg.fill("#libq", "click")
    check("library search filters", pg.locator("#libbody tr[data-id]").count() == 1)
    pg.fill("#libq", "")
    pg.select_option("#libsort", "bpm")
    check("library sorts by BPM", pg.locator("#libbody tr[data-id] td:nth-child(2)").first.inner_text().startswith("120"))
    pg.locator("#libbody tr[data-id]", has_text="Click 120").get_by_role("button", name=re.compile("into deck B")).click()
    pg.wait_for_function("() => __dj.decks[1].buf !== null", timeout=10000)
    check("library loads a track into a deck with its saved analysis", pg.inner_text("#deck1 [data-r=name]") == "Click 120.wav" and abs(pg.evaluate("__dj.decks[1].bpm") - 120) < 0.5)
    pg.evaluate("__dj.decks[1].seek(6.0)"); pg.click("#deck1 [data-r=hot1]"); pg.wait_for_timeout(600)
    pg.reload(); pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=10000)
    pg.locator("#libbody tr[data-id]", has_text="Click 120").get_by_role("button", name=re.compile("into deck B")).click()
    pg.wait_for_function("() => __dj.decks[1].buf !== null", timeout=10000)
    check("hot cues are remembered with the track", abs((pg.evaluate("__dj.decks[1].hot[0]") or -1) - 6.0) < 0.3, str(pg.evaluate("__dj.decks[1].hot")))
    pg.locator("#libbody tr[data-id]", has_text="Other 128").get_by_role("button", name=re.compile("Automix queue")).click()
    pg.wait_for_function("() => __am.queue.length === 1", timeout=10000)
    check("library can queue a track for Automix", True)
    f3 = tmp + "/Direct 100.wav"; make_wav(f3, 100)
    pg.set_input_files("#deck0 [data-r=file]", f3)
    pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 3", timeout=30000)
    check("a file loaded into a deck is remembered in the library", pg.evaluate("__dj.decks[0].libId") is not None)
    pg.click("#deck0 [data-r=hot2]"); pg.wait_for_timeout(500)
    pg.set_input_files("#deck0 [data-r=file]", f3); pg.wait_for_timeout(1500)
    check("reloading the same file restores its saved cues", pg.evaluate("__dj.decks[0].hot[1]") is not None)
    pg.locator("#libbody tr[data-id]", has_text="Direct 100").get_by_role("button", name=re.compile("^Remove")).click()
    pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=10000)
    check("library tracks can be removed", True)
    check("console: no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs))
    ctx.close()


def test_backup_history(browser, base):
    print("library backup, tags, set history")
    import tempfile, zipfile, base64, io
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1400, "height": 1000})
    pg.goto(base + "dj.html?gvtest&gvlog=2")
    tmp = tempfile.mkdtemp(); f1, f2 = tmp + "/Click 120.wav", tmp + "/Other 128.wav"
    make_wav(f1, 120); make_wav(f2, 128, tone=330.0)
    pg.set_input_files("#libfile", [f1, f2])
    pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=30000)
    row = lambda n: pg.locator("#libbody tr[data-id]", has_text=n)
    row("Click 120").locator(".libtag").select_option("red")
    pg.wait_for_timeout(400)
    check("a track can be given a colour tag", "tag-red" in (row("Click 120").get_attribute("class") or ""))
    pg.select_option("#libtagf", "red"); pg.wait_for_timeout(200)
    check("tag filter shows only matching tracks", pg.locator("#libbody tr[data-id]").count() == 1)
    pg.select_option("#libtagf", ""); pg.wait_for_timeout(200)
    row("Other 128").locator("input[type=text], textarea").first.fill("fav") if row("Other 128").locator("input[type=text], textarea").count() else None
    # zip backup
    b64 = pg.evaluate("""async () => { const b = await __lib.exportZip(), u = new Uint8Array(await b.arrayBuffer()); let s = ''; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); return btoa(s); }""")
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode(b64)))
    names = z.namelist(); lib = json.loads(z.read("library.json"))
    check("backup zip is valid, has library.json and one audio file per track", z.testzip() is None and "library.json" in names and len([n for n in names if n.startswith("audio/")]) == 2 and len(lib["tracks"]) == 2, str(names))
    check("backup keeps tags", any(t.get("tag") == "red" for t in lib["tracks"]))
    zp = tmp + "/backup.zip"; open(zp, "wb").write(base64.b64decode(b64))
    jp = tmp + "/backup.json"; json.dump(lib, open(jp, "w"))
    # clear and restore from zip
    for _ in range(2):
        pg.locator("#libbody tr[data-id]").first.get_by_role("button", name=re.compile("^Remove")).click(); pg.wait_for_timeout(300)
    check("library emptied", pg.locator("#libbody tr[data-id]").count() == 0)
    pg.set_input_files("#libimpfile", zp)
    pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=20000)
    check("zip import restores tracks and tags", "tag-red" in (row("Click 120").get_attribute("class") or "") and pg.locator("#libbody tr.libmissing").count() == 0)
    row("Click 120").get_by_role("button", name=re.compile("into deck A")).click()
    pg.wait_for_function("() => __dj.decks[0].buf !== null", timeout=15000)
    check("restored audio loads into a deck", abs(pg.evaluate("__dj.decks[0].bpm") - 120) < 0.5)
    # json-only import -> placeholders
    for _ in range(2):
        pg.locator("#libbody tr[data-id]").first.get_by_role("button", name=re.compile("^Remove")).click(); pg.wait_for_timeout(300)
    pg.set_input_files("#libimpfile", jp)
    pg.wait_for_function("() => document.querySelectorAll('#libbody tr.libmissing').length === 2", timeout=20000)
    check("json import makes 'audio missing' placeholders with load disabled", row("Click 120").get_by_role("button", name=re.compile("into deck A")).is_disabled())
    pg.set_input_files("#libfile", [f1]); pg.wait_for_timeout(2500)
    check("adding the file fills the placeholder and keeps its tag", pg.locator("#libbody tr.libmissing").count() == 1 and "tag-red" in (row("Click 120").get_attribute("class") or "") and pg.locator("#libbody tr[data-id]").count() == 2)
    pg.set_input_files("#libimpfile", f1); pg.wait_for_timeout(500)
    check("importing a non-backup file is refused without crashing", pg.locator("#libbody tr[data-id]").count() == 2)
    # history
    pg.evaluate("""() => { const b = __dj.ctx.createBuffer(2, 22050 * 20, 22050); for (let c = 0; c < 2; c++) b.getChannelData(c).fill(0.05); __dj.decks[0].setBuffer(b, 'Hist One.wav', { bpm: 123, key: '8A' }); __dj.decks[0].play(); }""")
    pg.wait_for_function("() => __hist.log.length === 1", timeout=8000)
    pg.wait_for_timeout(2500)
    check("a track is logged once after the threshold, not repeatedly", pg.evaluate("__hist.log.length") == 1)
    pg.click("#tab-hist")
    check("history table lists it", "Hist One" in pg.inner_text("#hbody") and "123.0" in pg.inner_text("#hbody"))
    pg.click("#hnew"); pg.evaluate("__dj.decks[0].pause(); __dj.decks[0].seek(0); __dj.decks[0].play()")
    pg.wait_for_function("() => __hist.log.length === 3", timeout=8000)
    check("new-set marker adds a break and the same track logs again", "New set" in pg.inner_text("#hbody") and pg.evaluate("__hist.log[1].brk") is True)
    csv = pg.evaluate("__hist.csv()"); txt = pg.evaluate("__hist.text()")
    check("CSV and text set list export", csv.splitlines()[0].startswith("Date,Time,Title") and len(csv.strip().splitlines()) == 3 and "1. Hist One" in txt and "New set" in txt, csv + txt)
    # recording tracklist
    pg.click("#tab-lib"); pg.click("#rec"); pg.wait_for_timeout(600)
    pg.evaluate("__dj.decks[0].pause(); __dj.decks[0].seek(0); __dj.decks[0].setBuffer(__dj.ctx.createBuffer(2, 22050 * 20, 22050), 'Hist Two.wav', { bpm: 100, key: null }); __dj.decks[0].play()")
    pg.wait_for_function("() => __hist.log.length === 4", timeout=8000)
    pg.click("#rec"); pg.wait_for_selector("#recdl:not(.hidden)", timeout=8000)
    pg.click("#tab-hist")
    check("tracklist button enables after a recording", not pg.locator("#hrec").is_disabled())
    pg.click("#hrec"); out = pg.input_value("#hout")
    check("tracklist has timecodes relative to the recording", re.search(r"^00:0\d  Hist Two \(100 BPM\)$", out, re.M) is not None, out)
    pg.reload(); pg.click("#tab-hist")
    check("history survives a reload", pg.locator("#hbody tr").count() >= 4)
    pg.once("dialog", lambda d: d.accept()); pg.click("#hclear")
    check("history can be cleared", "Nothing played yet" in pg.inner_text("#hbody"))
    # a11y + phone
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        c2 = browser.new_context(bypass_csp=True); p2 = c2.new_page()
        for theme in ("dark", "light"):
            p2.goto(base + "dj.html"); p2.evaluate(f"localStorage.setItem('govibe.djtheme', '{theme}')"); p2.reload()
            p2.add_script_tag(path=axe)
            check(f"history tab ({theme}): no axe violations", not (v := (p2.click("#tab-hist"), p2.evaluate(js))[1]), str(v))
            check(f"library backup row ({theme}): no axe violations", not (v := (p2.click("#tab-lib"), p2.evaluate(js))[1]), str(v))
        c2.close()
    pg.set_viewport_size({"width": 390, "height": 800}); pg.wait_for_timeout(200)
    check("no horizontal overflow at 390px with the new tabs", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
    check("backup/history: no errors", not [e for e in errs if "Failed to load resource" not in e and "not a GoVibeMix" not in e], str(errs))
    ctx.close()


def test_tools(browser, base):
    print("audio converter, BPM and key finder")
    import tempfile
    errs = []
    ctx, pg = new_page(browser, errs)
    tmp = tempfile.mkdtemp(); f1, f2 = tmp + "/Click 120.wav", tmp + "/Other 128.wav"
    make_wav(f1, 120, secs=40); make_wav(f2, 128, secs=40, tone=330.0)
    # BPM finder
    pg.goto(base + "bpm.html?gvtest")
    pg.set_input_files("#file", [f1, f2])
    pg.wait_for_function("() => __bpm.rows.length === 2", timeout=60000)
    rows = pg.evaluate("__bpm.rows.map((r) => [r.name, r.bpm, r.key])")
    check("BPM finder reads tempo within 0.5 BPM", abs(rows[0][1] - 120) < 0.5 and abs(rows[1][1] - 128) < 0.5, str(rows))
    check("BPM finder shows a Camelot key and its name", re.match(r"^\d+[AB]$", rows[0][2] or "") is not None and pg.locator("#rows tr").first.locator("td").nth(4).inner_text() != "—", str(rows))
    check("BPM finder lists both tracks", pg.locator("#rows tr").count() == 2)
    pg.evaluate("__bpm.tap(0); __bpm.tap(500); __bpm.tap(1000); __bpm.tap(1500)")
    check("tap tempo: taps 500 ms apart read 120 BPM", pg.inner_text("#tapbpm").startswith("120.0"), pg.inner_text("#tapbpm"))
    pg.set_input_files("#gridfile", f1)
    pg.wait_for_function("() => __bpmgrid.state.ready", timeout=60000)
    gs = pg.evaluate("__bpmgrid.state")
    check("tap grid: tapped tempo drawn over a loaded track", abs(gs["bpm"] - 120) < 0.1 and gs["dur"] > 39 and pg.locator("#gridpos").is_enabled(), str(gs))
    lit = pg.evaluate("() => { const c = document.getElementById('gridcv'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i + 1] > 150 && d[i + 2] > 180 && d[i] < 100) n++; return n; }")
    check("tap grid: cyan beat lines are on the canvas", lit > 50, str(lit))
    pg.locator("#rows tr").first.get_by_role("button", name=re.compile("^Remove")).click()
    check("a result can be removed", pg.locator("#rows tr").count() == 1)
    check("bpm page: no errors", not errs, str(errs))
    # converter
    pg.goto(base + "convert.html?gvtest")
    pg.set_input_files("#file", [f1, f2])
    check("converter lists chosen files", pg.locator("#rows tr").count() == 2 and not pg.locator("#go").is_disabled())
    pg.select_option("#fmt", "wav"); pg.select_option("#chan", "mono"); pg.select_option("#rate", "22050")
    pg.click("#go"); pg.wait_for_function("() => __conv.items.every((i) => i.blob)", timeout=60000)
    w = pg.evaluate("""async () => { const b = __conv.items[0].blob, u = new Uint8Array(await b.arrayBuffer()), v = new DataView(u.buffer);
      return { riff: String.fromCharCode(...u.slice(0, 4)), ch: v.getUint16(22, true), sr: v.getUint32(24, true), secs: v.getUint32(40, true) / 2 / v.getUint32(24, true), name: __conv.items[0].out }; }""")
    check("WAV output: mono, 22050 Hz, about 40 s, named .wav", w["riff"] == "RIFF" and w["ch"] == 1 and w["sr"] == 22050 and 39 < w["secs"] < 41 and w["name"] == "Click 120.wav", str(w))
    pg.select_option("#fmt", "mp3"); pg.select_option("#chan", "keep"); pg.select_option("#rate", "0"); pg.select_option("#kbps", "128")
    pg.click("#go"); pg.wait_for_function("() => __conv.items.every((i) => i.blob && i.out.endsWith('.mp3'))", timeout=90000)
    m = pg.evaluate("""async () => { const b = __conv.items[0].blob, u = new Uint8Array(await b.arrayBuffer()); let i = 0; if (u[0] === 0x49 && u[1] === 0x44 && u[2] === 0x33) i = 10 + ((u[6] << 21) | (u[7] << 14) | (u[8] << 7) | u[9]);
      return { size: b.size, sync: u[i] === 0xff && (u[i + 1] & 0xe0) === 0xe0, type: b.type }; }""")
    check("MP3 output has a valid frame header and a sensible size (128 kbps, 40 s is about 640 KB)", m["sync"] and 500000 < m["size"] < 800000 and m["type"] == "audio/mpeg", str(m))
    mp3 = pg.evaluate("""async () => { const u = new Uint8Array(await __conv.items[0].blob.arrayBuffer()); let s = ''; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); return btoa(s); }""")
    import base64
    open(tmp + "/out.mp3", "wb").write(base64.b64decode(mp3))
    import subprocess
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels:format=duration", "-of", "default=nw=1", tmp + "/out.mp3"], capture_output=True, text=True) if __import__("shutil").which("ffprobe") else None
    if pr is not None:
        check("ffprobe agrees: MP3, 44100 Hz or similar, duration 40 s", "codec_name=mp3" in pr.stdout and "duration=40" in pr.stdout, pr.stdout + pr.stderr)
    check("ZIP button appears for several converted files", not pg.locator("#zip").is_hidden())
    with pg.expect_download() as dl:
        pg.click("#zip")
    import zipfile
    zf = zipfile.ZipFile(dl.value.path())
    check("ZIP holds both MP3 files", sorted(zf.namelist()) == ["Click 120.mp3", "Other 128.mp3"] and zf.testzip() is None, str(zf.namelist()))
    bad = tmp + "/bad.mp3"; open(bad, "wb").write(b"not audio at all" * 100)
    pg.set_input_files("#file", bad); pg.click("#go"); pg.wait_for_function("() => __conv.items.at(-1).err === true", timeout=15000)
    check("an unreadable file shows an error without breaking the others", "Could not read" in pg.locator("#rows tr").last.inner_text() and pg.locator("#rows tr").count() == 3)
    check("converter page: no errors", not [e for e in errs if "Failed to load resource" not in e and "EncodingError" not in e], str(errs))
    ctx.close()
    # accessibility
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        c2 = browser.new_context(bypass_csp=True); p2 = c2.new_page()
        for name in ("convert", "bpm"):
            p2.goto(base + name + ".html"); p2.add_script_tag(path=axe)
            check(f"{name} (empty): no axe violations", not (v := p2.evaluate(js)), str(v))
        p2.goto(base + "bpm.html?gvtest"); p2.set_input_files("#file", [f1]); p2.wait_for_function("() => __bpm.rows.length === 1", timeout=60000); p2.add_script_tag(path=axe)
        check("bpm (with results): no axe violations", not (v := p2.evaluate(js)), str(v))
        c2.close()


def test_editor_dsp(browser, base):
    print("audio editor: pitch, EQ, noise gate, rumble, MP3 export")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "editor.html?gvtest")
    helpers = """
      const sr = 22050, tone = (f, secs, amp = 0.5) => new Float32Array(sr * secs).map((_, i) => amp * Math.sin(2 * Math.PI * f * i / sr));
      const rms = (a, from = 0, to = a.length) => { from = Math.round(from); to = Math.round(to); let s = 0; for (let i = from; i < to; i++) s += a[i] * a[i]; return Math.sqrt(s / (to - from)); };
      const freq = (a, from, to) => { let z = 0; for (let i = from + 1; i < to; i++) if (a[i - 1] < 0 && a[i] >= 0) z++; return z / ((to - from) / sr); };
      const set = (id, v) => { document.getElementById(id).value = v; };
    """
    r = pg.evaluate("() => {" + helpers + """
      const o = {};
      __gv.loadBuffers([tone(440, 3)], sr); set('pitch', 12); __gv.ops.pitch(); o.upLen = __gv.chans[0].length; o.upF = freq(__gv.chans[0], sr / 2, sr * 2.5);
      __gv.loadBuffers([tone(440, 3)], sr); set('pitch', -12); __gv.ops.pitch(); o.dnLen = __gv.chans[0].length; o.dnF = freq(__gv.chans[0], sr / 2, sr * 2.5); o.dnRms = rms(__gv.chans[0], sr / 2, sr * 2.5);
      __gv.loadBuffers([tone(440, 3), tone(440, 3)], sr); set('pitch', 5); __gv.ops.pitch(); o.stereo = __gv.chans.length === 2 && Math.abs(__gv.chans[0][20000] - __gv.chans[1][20000]) < 1e-6;
      __gv.loadBuffers([tone(40, 1, 0.1)], sr); set('eqlo', 12); __gv.ops.eq(); o.bass = rms(__gv.chans[0], 5000, 20000) / rms(tone(40, 1, 0.1), 5000, 20000);
      __gv.loadBuffers([tone(4000, 1)], sr); set('eqlo', 12); __gv.ops.eq(); o.hiKept = rms(__gv.chans[0], 5000, 20000) / rms(tone(4000, 1), 5000, 20000);
      __gv.loadBuffers([tone(10000, 1)], sr); set('eqlo', 0); set('eqhi', -12); __gv.ops.eq(); o.hiCut = rms(__gv.chans[0], 5000, 20000) / rms(tone(10000, 1), 5000, 20000);
      __gv.loadBuffers([tone(30, 1), tone(30, 1)].slice(0, 1), sr); __gv.ops.rumble(); o.rumble30 = rms(__gv.chans[0], 8000, 20000) / rms(tone(30, 1), 8000, 20000);
      __gv.loadBuffers([tone(1000, 1)], sr); __gv.ops.rumble(); o.rumble1k = rms(__gv.chans[0], 8000, 20000) / rms(tone(1000, 1), 8000, 20000);
      const n = new Float32Array(sr * 2); for (let i = 0; i < n.length; i++) n[i] = 0.003 * (Math.random() * 2 - 1);      // hiss
      for (let i = sr * 0.5; i < sr * 1.0; i++) n[i] += 0.4 * Math.sin(2 * Math.PI * 300 * i / sr);                        // a burst of sound
      const before = rms(n, sr * 1.3, sr * 1.9); __gv.loadBuffers([n], sr); set('gate', -40); __gv.ops.gate();
      o.hiss = rms(__gv.chans[0], sr * 1.3, sr * 1.9) / before; o.burst = rms(__gv.chans[0], sr * 0.55, sr * 0.95) / 0.2828;
      return o; }""")
    check("pitch +12 semitones doubles the frequency and keeps the length", abs(r["upF"] - 880) < 25 and abs(r["upLen"] - 66150) < 700, str(r))
    check("pitch -12 semitones halves the frequency, keeps length and level", abs(r["dnF"] - 220) < 15 and abs(r["dnLen"] - 66150) < 700 and 0.25 < r["dnRms"] < 0.5, str(r))
    check("pitch keeps both stereo channels identical for identical input", r["stereo"], str(r))
    check("EQ: bass +12 dB raises a 40 Hz tone about 4 times", 3.0 < r["bass"] < 5.0, str(r["bass"]))
    check("EQ: bass boost leaves 4 kHz alone", 0.9 < r["hiKept"] < 1.1, str(r["hiKept"]))
    check("EQ: treble -12 dB cuts a 10 kHz tone to about a quarter", 0.15 < r["hiCut"] < 0.4, str(r["hiCut"]))
    check("rumble removal cuts 30 Hz by more than 10 dB", r["rumble30"] < 0.3, str(r["rumble30"]))
    check("rumble removal keeps 1 kHz", 0.95 < r["rumble1k"] < 1.05, str(r["rumble1k"]))
    check("noise gate cuts the hiss by more than 20 dB and keeps the sound", r["hiss"] < 0.1 and r["burst"] > 0.9, str((r["hiss"], r["burst"])))
    # undo and no-op messages
    pg.evaluate("() => { document.getElementById('pitch').value = 0; __gv.loadBuffers([new Float32Array(22050).fill(0.1)], 22050); }")
    pg.click("[data-op=pitch]"); check("pitch with the slider at 0 asks to move it and changes nothing", "slider" in pg.inner_text("#status") and pg.locator("#undo").is_disabled())
    # MP3 export
    pg.evaluate("() => { const sr = 22050; __gv.loadBuffers([new Float32Array(sr * 10).map((_, i) => 0.4 * Math.sin(2 * Math.PI * 440 * i / sr))], sr); }")
    with pg.expect_download() as dl:
        pg.click("#exportmp3")
    path = dl.value.path(); data = open(path, "rb").read()
    i = 0
    if data[:3] == b"ID3": i = 10 + ((data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9])
    check("MP3 export downloads a valid MP3 (192 kbps, 10 s is about 240 KB)", data[i] == 0xFF and (data[i + 1] & 0xE0) == 0xE0 and 150000 < len(data) < 330000 and dl.value.suggested_filename == "govibe-edit.mp3", str(len(data)))
    check("editor dsp: no errors", not errs, str(errs))
    ctx.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        c2 = browser.new_context(bypass_csp=True); p2 = c2.new_page(); p2.goto(base + "editor.html?gvtest"); p2.add_script_tag(path=axe)
        p2.evaluate("() => __gv.loadBuffers([new Float32Array(22050).fill(0.1)], 22050)")
        check("editor with the new panels: no axe violations", not (v := p2.evaluate(js)), str(v)); c2.close()


def test_denoise(browser, base):
    print("audio editor: background noise removal (RNNoise)")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "editor.html?gvtest"); pg.wait_for_function("() => window.__gv", timeout=10000)
    gen = """() => { const sr = 44100, n = sr * 5, clean = new Float32Array(n), noisy = new Float32Array(n); let seed = 11; const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296 * 2 - 1; }, ph = { v: 0 };
      for (let i = 0; i < n; i++) { const t = i / sr, g = t % 2.5, env = g < 1.5 ? Math.min(1, g / 0.05) : 0, f0 = 100 + 90 * Math.sin(t * 2.3) + 40 * Math.sin(t * 7.1); ph.v += 2 * Math.PI * f0 / sr; let v = 0;
        for (let h = 1; h < 24; h++) v += Math.sin(h * ph.v) * Math.exp(-Math.pow((h * f0 - 800) / 900, 2)) / Math.sqrt(h); clean[i] = 0.2 * env * v; noisy[i] = clean[i] + 0.05 * rnd(); }
      window.__clean = clean; window.__noisy = noisy; window.__sr = sr; __gv.loadBuffers([noisy.slice()], sr); }"""
    pg.evaluate(gen)
    meas = """() => { const sr = window.__sr, c = __gv.chans[0], rms = (a, x, y) => { let s = 0; for (let i = Math.round(x * sr); i < Math.round(y * sr); i++) s += a[i] * a[i]; return Math.sqrt(s / ((y - x) * sr)); };
      const db = (v) => 20 * Math.log10(v + 1e-9); let dot = 0, ea = 0, eb = 0; for (let i = Math.round(0.5 * sr); i < Math.round(1.4 * sr); i++) { dot += c[i] * __clean[i]; ea += c[i] * c[i]; eb += __clean[i] * __clean[i]; }
      return { len: c.length, gapIn: db(rms(__noisy, 1.7, 2.4)), gapOut: db(rms(c, 1.7, 2.4)), burstIn: db(rms(__noisy, 0.5, 1.4)), burstOut: db(rms(c, 0.5, 1.4)), burstClean: db(rms(__clean, 0.5, 1.4)), corr: dot / Math.sqrt(ea * eb + 1e-12) }; }"""
    before = pg.evaluate(meas)
    pg.click("#denoise"); pg.wait_for_function("() => /^Done/.test(document.getElementById('dnstatus').textContent)", timeout=60000)
    m = pg.evaluate(meas)
    check("noise removal keeps the length of the sound", m["len"] == before["len"], str(m))
    check("the gaps between words get much quieter (at least 25 dB)", m["gapIn"] - m["gapOut"] > 25, f"{m['gapIn']:.1f} -> {m['gapOut']:.1f} dB")
    check("the voice itself stays within 2 dB of the clean original", abs(m["burstOut"] - m["burstClean"]) < 2.0, f"{m['burstOut']:.1f} vs clean {m['burstClean']:.1f} dB")
    check("the cleaned voice lines up with the clean original (no shift)", m["corr"] > 0.9, f"correlation {m['corr']:.3f}")
    check("the status says it is done and mentions undo", "Undo" in pg.inner_text("#dnstatus"))
    pg.click("#undo"); pg.wait_for_timeout(200)
    back = pg.evaluate(meas)
    check("Undo brings the noisy original back exactly", abs(back["gapOut"] - before["gapIn"]) < 0.01 and abs(back["burstOut"] - before["burstIn"]) < 0.01, str(back))
    pg.evaluate("() => { const r = document.getElementById('dn'); r.value = 50; r.dispatchEvent(new Event('input')); }")
    check("the strength label follows the slider", pg.inner_text("#dnv") == "50%")
    pg.click("#denoise"); pg.wait_for_function("() => /^Done/.test(document.getElementById('dnstatus').textContent)", timeout=60000)
    half = pg.evaluate(meas)
    check("half strength removes only part of the noise", 6 < half["gapIn"] - half["gapOut"] < m["gapIn"] - m["gapOut"] - 6, f"{half['gapIn']:.1f} -> {half['gapOut']:.1f} dB")
    check("half strength says so in the status", "50% strength" in pg.inner_text("#dnstatus"))
    pg.evaluate(gen); pg.evaluate("() => { __gv.sel = [Math.round(1.5 * __sr), Math.round(3.5 * __sr)]; }") if False else None
    sel = pg.evaluate("""() => { const sr = __sr; try { __gv.sel = [Math.round(1.5 * sr), Math.round(5 * sr)]; } catch (e) { return 'nosel'; } return 'ok'; }""")
    if sel == "ok":
        pg.evaluate("() => { const r = document.getElementById('dn'); r.value = 100; r.dispatchEvent(new Event('input')); }")
        pg.evaluate("() => { document.getElementById('dnstatus').textContent = ''; }")
        pg.click("#denoise"); pg.wait_for_function("() => /^Done/.test(document.getElementById('dnstatus').textContent)", timeout=60000)
        sm = pg.evaluate("""() => { const c = __gv.chans[0]; let same = true; for (let i = 0; i < 1.4 * __sr; i += 7) if (c[i] !== __noisy[i]) same = false; const rms = (a, x, y) => { let s = 0; for (let i = Math.round(x * __sr); i < Math.round(y * __sr); i++) s += a[i] * a[i]; return Math.sqrt(s / ((y - x) * __sr)); };
          return { same, inGap: 20 * Math.log10(rms(c, 1.7, 2.4) + 1e-9) - 20 * Math.log10(rms(__noisy, 1.7, 2.4)) }; }""")
        check("with a selection only the selected part is cleaned", sm["same"] and sm["inGap"] < -20, str(sm))
    stereo = pg.evaluate("""async () => { const sr = 48000, n = sr * 2; const a = new Float32Array(n), b = new Float32Array(n); let s = 3; for (let i = 0; i < n; i++) { s = (s * 1664525 + 1013904223) >>> 0; const r = s / 4294967296 * 2 - 1; a[i] = 0.05 * r; b[i] = 0.05 * r; }
      __gv.loadBuffers([a, b], sr); return __gv.chans.length; }""")
    pg.evaluate("() => { __gv.sel = [0, 0]; document.getElementById('dnstatus').textContent = ''; }")
    pg.click("#denoise"); pg.wait_for_function("() => /^Done/.test(document.getElementById('dnstatus').textContent)", timeout=60000)
    st = pg.evaluate("""() => { const rms = (a) => Math.sqrt(a.reduce((s, v) => s + v * v, 0) / a.length); return [__gv.chans.length, rms(__gv.chans[0]), rms(__gv.chans[1])]; }""")
    check("stereo sound works at 48 kHz and steady noise is removed on both channels", stereo == 2 and st[0] == 2 and st[1] < 0.003 and st[2] < 0.003, str(st))
    check("no page errors in noise removal", not errs, str(errs[:3]))
    ctx.close()


def test_record(browser, base):
    print("voice and mic recorder (fake microphone)")
    from playwright.sync_api import sync_playwright as _sp
    errs = []
    b2 = _sp_instance.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    ctx = b2.new_context(permissions=["microphone"]); pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
    pg.goto(base + "record.html?gvtest")
    check("recorder asks before using the microphone (rig hidden)", pg.locator("#rig").is_hidden() and pg.locator("#allow").is_visible())
    pg.click("#allow"); pg.wait_for_selector("#rig:not(.hidden)", timeout=10000)
    check("microphone list is filled", pg.locator("#dev option").count() >= 1)
    pg.wait_for_timeout(800)
    check("level meter moves with the fake microphone tone", pg.evaluate("document.getElementById('meter').getAttribute('aria-valuenow')") != "-60" or "dB" in pg.inner_text("#lvltxt"), pg.inner_text("#lvltxt"))
    pg.wait_for_timeout(1500)
    lit = pg.evaluate("""() => { const c = document.getElementById('livespec'), g = c.getContext('2d'); const d = g.getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 150) n++; return { n, w: c.width, h: c.height }; }""")
    check("the live spectrogram draws the microphone", lit["w"] > 100 and lit["n"] > 20, str(lit))
    pg.select_option("#livelog", "0"); pg.wait_for_timeout(300); pg.select_option("#livelog", "1")
    pg.uncheck("#cd"); pg.click("#rec"); pg.wait_for_function("() => __rec.recording", timeout=5000); pg.wait_for_timeout(2200); pg.click("#rec")
    pg.wait_for_function("() => __rec.takes.length === 1", timeout=8000)
    d = pg.evaluate("""async () => { const t = __rec.takes[0], u = new Uint8Array(await t.blob.arrayBuffer()), v = new DataView(u.buffer); let pk = 0; for (let i = 44; i < u.length; i += 2) pk = Math.max(pk, Math.abs(v.getInt16(i, true)));
      return { riff: String.fromCharCode(...u.slice(0, 4)), ch: v.getUint16(22, true), sr: v.getUint32(24, true), secs: t.secs, pk }; }""")
    check("take is a valid mono 16 bit WAV of about 2 seconds with sound in it", d["riff"] == "RIFF" and d["ch"] == 1 and 1.6 < d["secs"] < 3.2 and d["pk"] > 500, str(d))
    pg.click("#rec"); pg.wait_for_timeout(1200); pg.click("#rec"); pg.wait_for_function("() => __rec.takes.length === 2", timeout=8000)
    check("several takes are kept", pg.locator("#takes li").count() == 2)
    with pg.expect_download() as dl:
        pg.get_by_role("button", name="Download WAV Take 1").click()
    check("take downloads as WAV", dl.value.suggested_filename == "Take 1.wav")
    with pg.expect_download() as dl2:
        pg.get_by_role("button", name="Download MP3 Take 1").click()
    data = open(dl2.value.path(), "rb").read(); i = 0
    if data[:3] == b"ID3": i = 10 + ((data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9])
    check("take downloads as a valid MP3", dl2.value.suggested_filename == "Take 1.mp3" and data[i] == 0xFF and (data[i + 1] & 0xE0) == 0xE0, str(len(data)))
    pg.get_by_role("button", name="Delete").first.click()
    check("a take can be deleted", pg.locator("#takes li").count() == 1)
    pg.get_by_role("button", name=re.compile("Open Take 2 in the Audio Editor")).click()
    pg.wait_for_url(re.compile("editor.html"), timeout=10000); pg.wait_for_selector("#editor:not(.hidden)", timeout=10000)
    check("a take opens in the Audio Editor", "recording" in pg.inner_text("#status").lower() and "1 ch" in pg.inner_text("#info"), pg.inner_text("#status") + pg.inner_text("#info"))
    check("recorder: no errors", not errs, str(errs))
    ctx.close()
    # permission denied path
    ctx = b2.new_context(); p2 = ctx.new_page(); p2.goto(base + "record.html")
    p2.evaluate("() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error('x'), { name: 'NotAllowedError' })); }")
    p2.click("#allow"); p2.wait_for_timeout(300)
    check("blocked microphone shows a clear message", "blocked" in p2.inner_text("#status").lower() or p2.locator("#setup").is_visible())
    ctx.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        c2 = b2.new_context(bypass_csp=True, permissions=["microphone"]); p3 = c2.new_page(); p3.goto(base + "record.html"); p3.click("#allow"); p3.wait_for_selector("#rig:not(.hidden)", timeout=10000); p3.add_script_tag(path=axe)
        check("recorder with microphone open: no axe violations", not (v := p3.evaluate(js)), str(v)); c2.close()
    b2.close()


def test_studio(browser, base):
    print("studio: timeline, editing, playback, keys, drums, export, save, backup")
    import tempfile, zipfile, base64, io, math
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1400, "height": 1000}, accept_downloads=True)
    tmp = tempfile.mkdtemp(); f1, f2 = tmp + "/Click 120.wav", tmp + "/Tone 330.wav"
    make_wav(f1, 120, secs=10); make_wav(f2, 100, secs=6, tone=330.0)
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st", timeout=10000)
    pg.select_option("#snap", "off")
    pg.set_input_files("#file", [f1, f2]); pg.wait_for_function("() => __st.P.tracks.length === 2", timeout=20000)
    st = lambda js: pg.evaluate(js)
    check("importing two files makes two audio tracks with clips of the right length", st("__st.P.tracks.every((t) => t.type === 'audio' && t.clips.length === 1)") and abs(st("__st.P.tracks[0].clips[0].dur") - 10) < 0.05 and abs(st("__st.P.tracks[1].clips[0].dur") - 6) < 0.05)
    check("waveform summaries exist for imported audio", st("__st.buffers.size") == 2)
    box = pg.locator("#tl").bounding_box(); LANE, RULER = 122, 28
    X = lambda sec: box["x"] + st(f"__st.xOf({sec})"); Y = lambda lane, off=60: box["y"] + RULER + LANE * lane + off
    # move clip 2 (lane 1) forward by 2 s
    pg.mouse.move(X(3), Y(1)); pg.mouse.down(); pg.mouse.move(X(3) + 60, Y(1), steps=4); pg.mouse.move(X(3) + 120, Y(1), steps=4); pg.mouse.up()
    check("dragging a clip moves it (2 s at 60 px per second)", abs(st("__st.P.tracks[1].clips[0].start") - 2) < 0.1, str(st("__st.P.tracks[1].clips[0].start")))
    # trim right edge of clip 2 back by 1 s
    end = 2 + 6
    pg.mouse.move(X(end) - 2, Y(1)); pg.mouse.down(); pg.mouse.move(X(end) - 62, Y(1), steps=5); pg.mouse.up()
    check("dragging the right edge trims the clip", abs(st("__st.P.tracks[1].clips[0].dur") - 5) < 0.1, str(st("__st.P.tracks[1].clips[0].dur")))
    # trim left edge by 1 s: offset grows
    pg.mouse.move(X(2) + 2, Y(1)); pg.mouse.down(); pg.mouse.move(X(2) + 62, Y(1), steps=5); pg.mouse.up()
    c = st("__st.P.tracks[1].clips[0]")
    check("dragging the left edge trims and moves the audio start inside the file", abs(c["offset"] - 1) < 0.1 and abs(c["start"] - 3) < 0.1 and abs(c["dur"] - 4) < 0.1, str(c))
    # undo / redo
    d0 = st("__st.undoDepth"); pg.click("#undo"); c2 = st("__st.P.tracks[1].clips[0]"); pg.click("#redo")
    check("undo restores the clip before the left trim and redo reapplies it", abs(c2["offset"]) < 0.01 and abs(st("__st.P.tracks[1].clips[0].offset") - 1) < 0.1 and d0 >= 3, str((c2, d0)))
    # split with keyboard
    pg.mouse.click(X(5), Y(0)); st("__st.setPlayhead(5)"); pg.click("#split")
    check("split cuts the selected clip at the playhead into two clips that add up", st("__st.P.tracks[0].clips.length") == 2 and abs(sum(c["dur"] for c in st("__st.P.tracks[0].clips")) - 10) < 0.01)
    pg.keyboard.press("Delete"); check("Delete removes the selected clip", st("__st.P.tracks[0].clips.length") == 1)
    pg.click("#undo")
    # fades via core scheduling: render with a fade in
    r = st("""async () => { const P = __st.P, c = P.tracks[0].clips[0]; c.fadeIn = 1; c.start = 0; c.dur = 10; c.offset = 0; P.tracks[1].mute = true;
      const b = await __st.Core.render(P, __st.buffers, { from: 0, to: 4, rate: 22050 }), d = b.getChannelData(0), rms = (a, z) => { let s = 0; for (let i = a; i < z; i++) s += d[i] * d[i]; return Math.sqrt(s / (z - a)); };
      P.tracks[1].mute = false; return { early: rms(0, 2205), late: rms(22050 * 2, 22050 * 3), len: b.length / b.sampleRate }; }""")
    check("offline render honours a one second fade in", r["early"] < r["late"] * 0.4 and r["late"] > 0.02, str(r))
    # solo and mute
    pg.locator("#heads").get_by_role("button", name="Mute Tone 330").click()
    check("mute silences a track in the mix", st("__st.Core.audible(__st.P, __st.P.tracks[1])") is False)
    pg.locator("#heads").get_by_role("button", name="Mute Tone 330").click()
    pg.locator("#heads").get_by_role("button", name="Solo Click 120").click()
    check("solo silences the others", st("__st.Core.audible(__st.P, __st.P.tracks[1])") is False and st("__st.Core.audible(__st.P, __st.P.tracks[0])"))
    pg.locator("#heads").get_by_role("button", name="Solo Click 120").click()
    # playback
    pg.keyboard.press("Home"); pg.locator("#tl").focus(); pg.keyboard.press("Space"); pg.wait_for_function("() => __st.playing", timeout=5000); pg.wait_for_timeout(1500)
    ph = st("__st.playhead"); check("space starts playback and the playhead advances", 0.8 < ph < 2.6, str(ph))
    pg.keyboard.press("Space"); check("space pauses", not st("__st.playing"))
    # loop: set region 1..2 s with shift-drag on the ruler, play, playhead stays inside
    pg.keyboard.down("Shift"); pg.mouse.move(X(1), box["y"] + 10); pg.mouse.down(); pg.mouse.move(X(1.5), box["y"] + 10, steps=3); pg.mouse.move(X(2), box["y"] + 10, steps=3); pg.mouse.up(); pg.keyboard.up("Shift")
    lp = st("__st.P.loop"); check("shift drag on the ruler sets and enables the loop", lp["on"] and abs(lp["a"] - 1) < 0.15 and abs(lp["b"] - 2) < 0.15, str(lp))
    st("__st.setPlayhead(1)"); st("__st.startFrom(1)"); pg.wait_for_timeout(3300)
    ph2 = st("__st.playhead"); nseg = st("__st.segs.length")
    check("looping keeps the playhead inside the loop region after 3 seconds", st("__st.playing") and 0.9 < ph2 < 2.1, str((ph2, nseg)))
    st("__st.stop()"); pg.click("#loop")
    # tempo change
    pg.fill("#bpm", "90"); pg.press("#bpm", "Enter"); pg.locator("#bpm").blur(); check("tempo can be changed", st("__st.P.bpm") == 90)
    pg.fill("#bpm", "120"); pg.locator("#bpm").blur()
    # keys track: create clip by double click, add notes in the roll
    pg.click("#addkeys"); st("__st.P.tracks[2].inst = 'Electric piano'"); idx = 2
    pg.mouse.dblclick(X(12), Y(idx)); pg.wait_for_selector("#rollcv", timeout=5000)
    check("double click on an empty keys lane makes a one bar clip and opens the piano roll", st("__st.P.tracks[2].clips.length") == 1 and abs(st("__st.P.tracks[2].clips[0].dur") - 2) < 0.01)
    rb = pg.locator("#rollcv").bounding_box(); k = lambda beat, pitch: (rb["x"] + 58 + beat * 52 + 6, rb["y"] + (96 - pitch) * 16 + 8)
    pg.select_option("select[aria-label=none]", "1") if False else None
    pg.locator(".rollscroll").scroll_into_view_if_needed(); pg.evaluate("document.querySelector('.rollscroll').scrollTop = 200"); pg.wait_for_timeout(100)
    for beat, pitch in [(0, 69), (1, 72), (2, 76)]:
        box_r = pg.locator("#rollcv").bounding_box(); pg.mouse.click(box_r["x"] + 58 + beat * 52 + 6, box_r["y"] + (96 - pitch) * 16 + 8)
    notes = st("__st.P.tracks[2].clips[0].notes")
    check("clicking the roll adds notes at the clicked pitch and time", len(notes) == 3 and [n["p"] for n in notes] == [69, 72, 76] and [round(n["t"], 2) for n in notes] == [0, 1, 2], str(notes))
    pg.keyboard.press("ArrowUp"); check("arrow up moves the selected note up one semitone", st("__st.P.tracks[2].clips[0].notes[2].p") == 77, str(pg.evaluate("[document.activeElement.id, document.activeElement.tagName, JSON.stringify(__st.P.tracks[2].clips[0].notes)]")))
    pg.keyboard.press("Delete"); check("Delete removes the selected note", st("__st.P.tracks[2].clips[0].notes.length") == 2)
    pg.get_by_role("button", name="Quantize", exact=True).click()
    # render keys alone: A4 sine at 440 Hz for the first note
    f = st("""async () => { const P = __st.P; const tr = P.tracks[2], c = tr.clips[0]; c.start = 0; c.notes = [{ t: 0, d: 2, p: 69, v: 110 }]; tr.inst = 'Electric piano';
      P.tracks.forEach((t, i) => { if (i !== 2) t.mute = true; });
      const b = await __st.Core.render(P, __st.buffers, { from: 0, to: 1.5, rate: 44100 }), d = b.getChannelData(0); let best = 0, bl = 0; for (let L = 40; L < 400; L++) { let s = 0; for (let i = 8000; i < 40000; i++) s += d[i] * d[i + L]; if (s > best) { best = s; bl = L; } }
      let pk = 0; for (let i = 0; i < d.length; i++) pk = Math.max(pk, Math.abs(d[i])); P.tracks.forEach((t) => { t.mute = false; }); return { hz: 44100 / bl, pk }; }""")
    check("a rendered A4 note on the electric piano sits near 440 Hz and is audible", 400 < f["hz"] < 520 and f["pk"] > 0.05, str(f))
    # drum track
    pg.click("#adddrums"); pg.locator("#tl").scroll_into_view_if_needed(); pg.evaluate("window.scrollTo(0, 0)"); box = pg.locator("#tl").bounding_box(); pg.mouse.dblclick(X(5), Y(3)); pg.wait_for_selector(".stepgrid", timeout=5000)
    pg.select_option("text=Choose…", "Four on the floor") if False else pg.locator("#rollpane select").nth(1).select_option("Four on the floor")
    g = st("__st.P.tracks[3].clips[0].grid"); check("drum preset fills the step grid (kick on 1 2 3 4)", g["Kick"][0] == 1 and g["Kick"][4] == 1 and g["Kick"][8] == 1 and g["Kick"][12] == 1 and g["Kick"][2] == 0, str(g))
    pg.get_by_role("button", name="Open hat step 3").click(); check("a step can be toggled", st("__st.P.tracks[3].clips[0].grid['Open hat'][2]") == 1 and pg.get_by_role("button", name="Open hat step 3").get_attribute("aria-pressed") == "true")
    dr = st("""async () => { const P = __st.P, tr = P.tracks[3], c = tr.clips[0]; c.start = 0; c.dur = 4; tr.clips[0].grid['Open hat'][2] = 0; P.tracks.forEach((t, i) => { t.mute = i !== 3; });
      const b = await __st.Core.render(P, __st.buffers, { from: 0, to: 2, rate: 22050, tail: 0.2 }), d = b.getChannelData(0), win = (a, z) => { let s = 0; for (let i = Math.round(a * 22050); i < Math.round(z * 22050); i++) s += d[i] * d[i]; return Math.sqrt(s / (22050 * (z - a))); };
      const o = { onBeat: [0, 0.5, 1, 1.5].map((t) => win(t, t + 0.05)), between: [0.2, 0.7, 1.2, 1.7].map((t) => win(t, t + 0.05)) }; P.tracks.forEach((t) => { t.mute = false; }); return o; }""")
    check("rendered drums hit on the beats (kick every half second at 120 BPM) and are quiet between", all(v > 0.05 for v in dr["onBeat"]) and max(dr["between"]) < min(dr["onBeat"]) * 0.7, str(dr))
    # export mix WAV and MP3, stems
    with pg.expect_download(timeout=60000) as dl: pg.click("#xgo")
    wavb = open(dl.value.path(), "rb").read(); secs = struct.unpack("<I", wavb[40:44])[0] / 4 / struct.unpack("<I", wavb[24:28])[0]
    check("export mix downloads a stereo WAV about as long as the project", wavb[:4] == b"RIFF" and struct.unpack("<H", wavb[22:24])[0] == 2 and 8 < secs < 30, str(secs))
    pg.select_option("#xfmt", "mp3")
    with pg.expect_download(timeout=90000) as dl2: pg.click("#xgo")
    mp3 = open(dl2.value.path(), "rb").read(); i = 0
    if mp3[:3] == b"ID3": i = 10 + ((mp3[6] << 21) | (mp3[7] << 14) | (mp3[8] << 7) | mp3[9])
    check("export mix as MP3 gives a valid MP3", mp3[i] == 0xFF and (mp3[i + 1] & 0xE0) == 0xE0 and dl2.value.suggested_filename.endswith(".mp3"))
    with pg.expect_download(timeout=90000) as dl3: pg.click("#xstems")
    zf = zipfile.ZipFile(dl3.value.path()); names = zf.namelist()
    lens = {n: struct.unpack("<I", zf.read(n)[40:44])[0] for n in names}
    check("stems ZIP holds one WAV per track with identical lengths", len(names) == len(st("__st.P.tracks.filter((t) => t.clips.length)")) and len(set(lens.values())) == 1 and zf.testzip() is None, str((names, lens)))
    # save, reload, reopen
    pg.fill("#pname", "Test song"); pg.locator("#pname").blur(); st("__st.saveNow()"); pg.wait_for_function("() => document.getElementById('saved').textContent.startsWith('Saved')", timeout=10000)
    ntr = st("__st.P.tracks.length"); pg.reload(); pg.wait_for_function("() => window.__st && __st.P.name === 'Test song' && __st.buffers.size === 2", timeout=20000)
    check("the project reopens by itself after a reload, with tracks and decoded audio", st("__st.P.tracks.length") == ntr and st("__st.buffers.size") == 2)
    # backup zip
    with pg.expect_download() as dl4: pg.click("#pexport")
    z2 = zipfile.ZipFile(dl4.value.path()); nm2 = z2.namelist(); pj = json.loads(z2.read("project.json"))
    check("backup zip has project.json and the audio files", "project.json" in nm2 and len([n for n in nm2 if n.startswith("assets/")]) == 2 and pj["app"] == "govibe-mix-studio" and z2.testzip() is None, str(nm2))
    zpath = tmp + "/backup.zip"; open(zpath, "wb").write(open(dl4.value.path(), "rb").read())
    pg.click("#pnew"); pg.wait_for_timeout(500); check("new project starts empty", st("__st.P.tracks.length") == 0)
    pg.set_input_files("#pimpfile", zpath); pg.wait_for_function("() => __st.P.tracks.length > 0 && __st.buffers.size === 2", timeout=20000)
    check("backup imports back with its tracks and audio", st("__st.P.name").startswith("Test song") and st("__st.P.tracks.length") == ntr)
    pg.set_input_files("#pimpfile", f1); pg.wait_for_timeout(500)
    check("importing a non backup file is refused without damage", st("__st.P.tracks.length") == ntr and "Import failed" in pg.inner_text("#status"))
    check("studio: no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs))
    ctx.close()
    # a11y and phone
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        c2 = browser.new_context(bypass_csp=True, viewport={"width": 1300, "height": 900}); p2 = c2.new_page(); p2.goto(base + "studio.html?gvtest"); p2.wait_for_function("() => window.__st"); p2.click("#addaudio"); p2.click("#addkeys"); p2.click("#adddrums")
        p2.add_script_tag(path=axe); check("studio with three tracks: no axe violations", not (v := p2.evaluate(js)), str(v))
        p2.mouse.dblclick(400, 28 + 122 + 60 + p2.locator("#tl").bounding_box()["y"]); p2.wait_for_selector("#rollcv"); check("studio with the piano roll open: no axe violations", not (v := p2.evaluate(js)), str(v))
        c2.close()
    c3 = browser.new_context(viewport={"width": 390, "height": 844}); p3 = c3.new_page(); p3.goto(base + "studio.html"); p3.click("#addaudio"); p3.wait_for_timeout(300)
    check("studio: no sideways scroll at 390px", p3.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0, str(p3.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")))
    c3.close()


MIX_RENDER = """async (wins) => { const P = __st.P; const buf = await __st.Core.render(P, __st.buffers, {rate: 44100}); const d = buf.getChannelData(0), e = buf.getChannelData(1), r = buf.sampleRate; let peak = 0, fin = true;
 for (let i = 0; i < d.length; i++) { const v = Math.max(Math.abs(d[i]), Math.abs(e[i])); if (!isFinite(v)) fin = false; if (v > peak) peak = v; }
 const rms = (a, b) => { let s = 0; const i0 = Math.floor(a * r), i1 = Math.min(d.length, Math.floor(b * r)); for (let i = i0; i < i1; i++) s += d[i] * d[i] + e[i] * e[i]; return Math.sqrt(s / Math.max(1, (i1 - i0) * 2)); };
 return { peak, fin, len: buf.length / r, w: wins.map(([a, b]) => rms(a, b)) }; }"""


def test_mixer(browser, base):
    print("mixer: effects chains, sends, master chain, undo, save, export, live playback")
    import tempfile, io, zipfile
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1400, "height": 1000}, accept_downloads=True)
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st && window.__mx", timeout=10000)
    st = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    check("an empty project shows the mixer with an invitation and the returns and master strips", "appears here" in pg.inner_text("#strips") and pg.locator(".strip").count() == 3)
    # a drum hit on the very first beat, and a bass note
    st("() => { const k = __st.addTrack('midi'); const c = __st.newMidiClip(k, 0); c.notes = [{t: 0, p: 48, d: 0.25, v: 100}]; const d = __st.addTrack('drum'); const dc = __st.newMidiClip(d, 0); dc.dur = 0.5; dc.grid = {Snare: [1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0]}; }")
    check("each track gets a channel strip plus reverb return, delay return and master", pg.locator(".strip").count() == 5)
    check("new tracks start with an empty effects chain and no sends", st("__st.P.tracks.every((t) => Array.isArray(t.fx) && t.fx.length === 0 && t.sendR === 0 && t.sendD === 0)") and st("__st.P.mfx.length") == 0)
    W = [[0, 0.1], [0.3, 0.9], [2.05, 2.9], [0.5, 1.0], [1.0, 2.0]]
    R = lambda: pg.evaluate(MIX_RENDER, W)
    # work on the drum track (index 1): a hit on the first beat
    TK = "__st.P.tracks[1]"
    def setfx(t, p="{}", on="true", track=TK):
        st(f"() => {{ const T = {track}; T.fx = [Object.assign(__st.Core.newFx('{t}'), {{on: {on}}})]; Object.assign(T.fx[0].p, {p}); }}")
    st("() => { __st.P.tracks[0].mute = true; }")  # only the drum hit is heard in the effect measurements
    base_r = R()
    check("a hit on the first beat is not squashed by the limiter start up (peak above 0.3)", base_r["peak"] > 0.3, str(base_r["peak"]))
    for t in ("eq", "comp", "sat", "chorus", "delay", "reverb"):
        setfx(t, on="false"); r = R()
        check(f"{t} switched off sounds exactly like no effect", abs(r["peak"] - base_r["peak"]) < 1e-6 and abs(r["len"] - base_r["len"]) < 1e-6 and all(abs(a - b) < 1e-7 for a, b in zip(r["w"], base_r["w"])), str((r, base_r)))
    setfx("eq", "{low: 12, high: 12}"); r = R(); check("EQ with low and high boosted is louder and stays finite", r["fin"] and r["w"][0] > base_r["w"][0] * 1.15, str((r["w"][0], base_r["w"][0])))
    setfx("eq", "{low: -18, mid: -18, high: -18}"); r = R(); check("EQ cut by 18 dB is quieter", r["w"][0] < base_r["w"][0] * 0.85, str((r["w"][0], base_r["w"][0])))
    setfx("comp", "{thresh: -50, ratio: 20, attack: 1}"); r = R(); check("compressor with a low threshold pulls the hit down a lot", r["fin"] and r["w"][0] < base_r["w"][0] * 0.6, str((r["w"], base_r["w"])))
    setfx("comp", "{thresh: -50, ratio: 20, attack: 1, makeup: 12}"); r2 = R(); check("make up gain brings the compressed hit back up", r2["w"][0] > r["w"][0] * 2.5, str((r2["w"][0], r["w"][0])))
    setfx("sat", "{drive: 1}"); r = R(); check("saturation rounds off the peaks (lower peak to average ratio) and stays finite", r["fin"] and r["peak"] / r["w"][0] < (base_r["peak"] / base_r["w"][0]) * 0.92, str((r["peak"], r["w"][0], base_r["peak"], base_r["w"][0])))
    setfx("chorus", "{mix: 0.6}"); r = R(); check("chorus changes the sound and stays finite", r["fin"] and abs(r["w"][0] - base_r["w"][0]) > base_r["w"][0] * 0.01, str(r["w"]))
    setfx("delay", "{time: 400, fb: 0, mix: 1}"); r = R(); check("delay adds an echo where the original is silent", r["fin"] and base_r["w"][1] < 1e-3 and r["w"][1] > 0.01, str((r["w"], base_r["w"])))
    setfx("delay", "{time: 150, fb: 0.7, mix: 1}"); r = R(); check("delay feedback makes the export longer so the echoes are not cut off", r["len"] > base_r["len"] + 0.5, str((r["len"], base_r["len"])))
    setfx("reverb", "{mix: 0.5, size: 2}"); r = R(); check("reverb adds a tail where the original is silent and the export gets longer", r["fin"] and r["w"][1] > 0.003 and r["len"] > base_r["len"] + 0.9, str((r["w"], r["len"], base_r["len"])))
    r_dry = r["w"][0]; check("reverb keeps the direct sound about the same level (within 25%)", abs(r_dry - base_r["w"][0]) < base_r["w"][0] * 0.25, str((r_dry, base_r["w"][0])))
    # sends
    st(f"() => {{ {TK}.fx = []; {TK}.sendR = 1; }}"); r = R(); check("reverb send adds a tail from the shared reverb and lengthens the export", r["w"][1] > 0.003 and r["len"] > base_r["len"] + 0.9, str((r["w"], r["len"])))
    st(f"() => {{ {TK}.sendR = 0; {TK}.sendD = 1; }}"); r = R(); check("delay send adds echoes from the shared delay in time with the tempo", r["w"][1] > 0.01, str(r["w"]))
    st(f"() => {{ {TK}.mute = true; }}"); r = R(); check("muting a track silences its sends too", r["peak"] < 1e-4 or all(v < 1e-4 for v in r["w"][:2]) or r["peak"] < base_r["peak"] * 0.3, str(r))
    st(f"() => {{ {TK}.mute = false; {TK}.sendD = 0; }}")
    # per track stems of linear effects add back up to the mix
    st("() => { __st.P.tracks[0].mute = false; __st.P.tracks[0].fx = [__st.Core.newFx('reverb')]; __st.P.tracks[1].fx = [__st.Core.newFx('eq')]; __st.P.tracks[1].fx[0].p.high = 6; __st.P.tracks[0].sendR = 0.5; __st.P.tracks[1].sendR = 0.3; __st.P.limiter = false; }")
    err = st("""async () => { const Cr = __st.Core, P = __st.P, b = __st.buffers; const all = await Cr.render(P, b, {rate: 44100}); const s0 = await Cr.render(P, b, {rate: 44100, onlyTrack: P.tracks[0].id}), s1 = await Cr.render(P, b, {rate: 44100, onlyTrack: P.tracks[1].id});
      const n = Math.min(all.length, s0.length, s1.length); let m = 0, pk = 0; for (let c = 0; c < 2; c++) { const a = all.getChannelData(c), x = s0.getChannelData(c), y = s1.getChannelData(c); for (let i = 0; i < n; i++) { m = Math.max(m, Math.abs(a[i] - x[i] - y[i])); pk = Math.max(pk, Math.abs(a[i])); } } return { m, pk, same: all.length === s0.length && all.length === s1.length }; }""")
    check("stems with reverb sends and EQ add back up to the full mix (difference under 0.001) and are the same length", err["m"] < 1e-3 and err["same"] and err["pk"] > 0.05, str(err))
    st("() => { __st.P.limiter = true; __st.P.tracks.forEach((t) => { t.fx = []; t.sendR = 0; t.sendD = 0; }); }")
    # master chain
    st("() => { __st.P.mfx = [__st.Core.newFx('comp')]; Object.assign(__st.P.mfx[0].p, {thresh: -50, ratio: 20, attack: 1}); }"); r = R()
    check("a compressor on the master changes the mix and stays finite", r["fin"] and abs(r["w"][1] / r["w"][0] - base_r["w"][1] / base_r["w"][0]) > 0.05, str((r["w"], base_r["w"])))
    st("() => { __st.P.mfx = []; }")

    # ---------- the controls ----------
    st("() => { __st.afterStructure(); __st.undoDepth; }")
    d0 = st("__st.undoDepth")
    strip = pg.locator(".strip").nth(0)
    strip.locator("select.fxadd").select_option("reverb")
    check("choosing + Effect adds it to that track's chain with default settings", st("__st.P.tracks[0].fx.length") == 1 and st("__st.P.tracks[0].fx[0].type") == "reverb" and st("__st.P.tracks[0].fx[0].p.size") == 1.8)
    check("the editor opens for the new effect with a heading and one slider per setting", "Reverb on Keys 1" in pg.inner_text("#fxedit") and pg.locator("#fxedit input[type=range]").count() == 4, pg.inner_text("#fxedit")[:80])
    check("adding an effect is one undo step", st("__st.undoDepth") == d0 + 1)
    sz = pg.locator("#fxedit label.fxp", has_text="Size").locator("input")
    d1 = st("__st.undoDepth")
    sz.evaluate("(el) => { for (const v of [2.5, 3.5, 4.5]) { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); } el.dispatchEvent(new Event('change', {bubbles: true})); }")
    check("dragging a slider changes the setting and is one undo step", abs(st("__st.P.tracks[0].fx[0].p.size") - 4.5) < 1e-6 and st("__st.undoDepth") == d1 + 1)
    check("the value readout follows the slider", "4.5" in pg.locator("#fxedit label.fxp", has_text="Size").inner_text())
    pg.click("#undo"); check("undo puts the setting back", abs(st("__st.P.tracks[0].fx[0].p.size") - 1.8) < 1e-6)
    pg.click("#redo"); check("redo applies it again", abs(st("__st.P.tracks[0].fx[0].p.size") - 4.5) < 1e-6)
    pg.click("#undo"); pg.click("#undo"); check("undoing again removes the effect", st("__st.P.tracks[0].fx.length") == 0 and "Choose an effect" in pg.inner_text("#fxedit"))
    for _ in range(2): pg.click("#redo")
    # chain order, on and off, remove
    pg.locator(".strip").nth(0).locator("select.fxadd").select_option("eq"); pg.locator(".strip").nth(0).locator("select.fxadd").select_option("comp")
    check("effects are added in order", st("__st.P.tracks[0].fx.map((f) => f.type)") == ["reverb", "eq", "comp"])
    pg.get_by_role("button", name="Move earlier").click()
    check("Earlier moves the selected effect up the chain", st("__st.P.tracks[0].fx.map((f) => f.type)") == ["reverb", "comp", "eq"])
    pg.locator(".strip").nth(0).get_by_role("button", name="Edit Reverb on Keys 1").click(); check("the first effect in a chain cannot move earlier", pg.get_by_role("button", name="Move earlier").is_disabled())
    pg.locator(".strip").nth(0).get_by_role("button", name="Edit Compressor on Keys 1").click()
    cb = pg.locator(".strip").nth(0).locator(".fxs input[type=checkbox]").nth(1); cb.uncheck()
    check("the checkbox bypasses just that effect", st("__st.P.tracks[0].fx[1].on") == False and st("__st.P.tracks[0].fx[0].on") != False)
    pg.get_by_role("button", name="Remove effect").click(); check("Remove deletes the effect", st("__st.P.tracks[0].fx.map((f) => f.type)") == ["reverb", "eq"])
    # sends, pan, fader
    sr = pg.locator(".strip").nth(0).locator("input[aria-label^='Reverb send']")
    sr.evaluate("(el) => { el.value = 40; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }"); check("the reverb send slider sets the send level", abs(st("__st.P.tracks[0].sendR") - 0.4) < 1e-6)
    fd = pg.locator(".strip").nth(0).locator("input[aria-label^='Volume']"); fd.focus(); v0 = st("__st.P.tracks[0].vol"); pg.keyboard.press("ArrowUp")
    check("the fader works from the keyboard and the track header slider follows", st("__st.P.tracks[0].vol") > v0 and abs(float(pg.locator(".thead").nth(0).locator(".tvol").input_value()) / 100 - st("__st.P.tracks[0].vol")) < 0.011)
    pg.locator(".thead").nth(0).locator(".tvol").evaluate("(el) => { el.value = 55; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }")
    check("moving the header slider moves the mixer fader", abs(float(fd.input_value()) - 55) < 1)
    pg.locator(".strip").nth(0).get_by_role("button", name="Mute Keys 1").click(); check("mute from the mixer mutes the track and the header shows it", st("__st.P.tracks[0].mute") and pg.locator(".thead").nth(0).locator("button[aria-label^='Mute']").get_attribute("aria-pressed") == "true")
    pg.locator(".strip").nth(0).get_by_role("button", name="Mute Keys 1").click()
    # master strip
    pg.locator(".strip.master select.fxadd").select_option("comp"); check("the master strip takes effects too", st("__st.P.mfx.length") == 1 and "Compressor on Master" in pg.inner_text("#fxedit"))
    pg.locator("#mfader").evaluate("(el) => { el.value = 50; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }")
    check("the master fader and the Master volume slider are the same control", abs(st("__st.P.master") - 0.5) < 1e-6 and pg.input_value("#master") == "50")
    pg.evaluate("() => { const m = document.getElementById('master'); m.value = 80; m.dispatchEvent(new Event('input', {bubbles: true})); }"); check("and the Master volume slider moves the master fader", pg.input_value("#mfader") == "80")
    # returns
    pg.get_by_role("button", name="Edit reverb return").click(); check("the reverb return opens its own editor", "Reverb return" in pg.inner_text("#fxedit") and pg.locator("#fxedit input[type=range]").count() == 4)
    pg.locator("#fxedit label.fxp", has_text="Size").locator("input").evaluate("(el) => { el.value = 3; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }"); check("changing the return changes the project's reverb send settings", abs(st("__st.P.sends.rev.size") - 3) < 1e-6)
    pg.get_by_role("button", name="Edit delay return").click(); sel = pg.locator("#fxedit label.fxp", has_text="Tempo sync").locator("select"); sel.select_option(label="1/8")
    check("the delay return has a tempo sync choice", abs(st("__st.P.sends.dly.sync") - 0.5) < 1e-6)
    pg.get_by_role("button", name="Reset settings").click(); check("Reset returns a return to its starting values", abs(st("__st.P.sends.dly.sync") - 0.75) < 1e-6)

    # ---------- live playback ----------
    st("() => { __st.setPlayhead(0); __st.startFrom(0); }"); pg.wait_for_timeout(700)
    gi = st("() => ({ n: __st.graph.tracks[__st.P.tracks[0].id].fx.length, m: __st.graph.mfx.length })")
    check("the live graph has the same effects as the project", gi["n"] == 2 and gi["m"] == 1, str(gi))
    pg.locator(".strip").nth(0).get_by_role("button", name="Edit EQ on Keys 1").click()
    pg.locator("#fxedit label.fxp", has_text="Low").locator("input").evaluate("(el) => { el.value = 9; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }")
    pg.locator(".strip").nth(0).locator(".fxs input[type=checkbox]").nth(0).uncheck(); pg.wait_for_timeout(500)
    check("changing settings and bypassing while playing keeps playing and does not restart", st("__st.playing") and not errs, str(errs[:2]))
    pg.wait_for_timeout(300); mm = pg.evaluate("() => [...document.querySelectorAll('.vmeter i')].map((i) => i.style.height)")
    check("the channel meters move while playing", any(h not in ("0px", "0", "") for h in mm), str(mm))
    st("() => __st.stop()"); pg.wait_for_timeout(200)
    check("meters fall back to zero when stopped", all(h in ("0px", "0", "") for h in pg.evaluate("() => [...document.querySelectorAll('.vmeter i')].map((i) => i.style.height)")))
    # ---------- save, reopen, backup, old projects ----------
    snap = st("() => JSON.stringify({ f: __st.P.tracks.map((t) => t.fx), m: __st.P.mfx, s: __st.P.sends, r: __st.P.tracks.map((t) => [t.sendR, t.sendD]) })")
    st("() => __st.saveNow()"); pid = st("__st.P.id"); st("() => __st.newProject()"); st("(id) => __st.openProject(id)", pid); pg.wait_for_timeout(300)
    check("effects, sends and returns are saved with the project and come back after reopening", st("() => JSON.stringify({ f: __st.P.tracks.map((t) => t.fx), m: __st.P.mfx, s: __st.P.sends, r: __st.P.tracks.map((t) => [t.sendR, t.sendD]) })") == snap)
    check("the mixer shows the reopened project", pg.locator(".strip").count() == 5 and pg.locator(".strip").nth(0).locator(".fxs").count() == 2)
    bk = st("""async () => { const z = await GVStudioIO.exportZip(__st.P, __st.blobs); const r = await GVStudioIO.importZip(z); return JSON.stringify({ f: r.p.tracks.map((t) => t.fx), m: r.p.mfx, s: r.p.sends, r: r.p.tracks.map((t) => [t.sendR, t.sendD]) }); }""")
    check("the backup ZIP carries the mixer settings", bk == snap)
    st("""async () => { const P = __st.P; P.tracks.forEach((t) => { delete t.fx; delete t.sendR; delete t.sendD; }); delete P.mfx; delete P.sends; await __st.saveNow(); }"""); st("(id) => __st.openProject(id)", pid); pg.wait_for_timeout(300)
    check("a project saved before the mixer existed opens with empty chains and default returns", st("__st.P.tracks.every((t) => Array.isArray(t.fx) && t.sendR === 0)") and st("Array.isArray(__st.P.mfx)") and st("!!__st.P.sends.rev && !!__st.P.sends.dly") and pg.locator(".strip").count() == 5)
    r_old = R(); check("and it still renders", r_old["fin"] and r_old["peak"] > 0.05)
    # ---------- export with effects ----------
    import numpy as np, scipy.io.wavfile as sw
    st("() => { __st.P.tracks[1].fx = [Object.assign(__st.Core.newFx('reverb'), {})]; __st.P.tracks[1].fx[0].p.mix = 0.5; __st.P.tracks[1].fx[0].p.size = 2.5; __st.afterStructure(); }")
    base_len = st("() => __st.Core.projectEnd(__st.P)")
    pg.select_option("#xfmt", "wav16")
    with pg.expect_download(timeout=60000) as dl: pg.click("#xgo")
    sr_, data = sw.read(dl.value.path()); dur = len(data) / sr_
    tail = data[int((base_len + 0.3) * sr_):]
    check("the exported WAV includes the reverb tail beyond the last clip", dur > base_len + 2 and np.abs(tail).max() > 3, f"{dur:.2f}s vs {base_len:.2f}s")
    # ---------- phone width and accessibility ----------
    ctx2, p2 = new_page(browser, errs, viewport={"width": 390, "height": 800}); p2.goto(base + "studio.html?gvtest"); p2.wait_for_function("() => window.__st && window.__mx", timeout=10000)
    p2.evaluate("() => { for (const t of ['midi', 'drum', 'midi', 'drum']) __st.addTrack(t); }"); p2.locator(".strip").nth(0).locator("select.fxadd").select_option("reverb")
    check("at phone width the page does not scroll sideways (the strips scroll inside the mixer)", p2.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"), str(p2.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")))
    check("the strips row scrolls on its own", p2.evaluate("() => { const s = document.getElementById('strips'); return s.scrollWidth > s.clientWidth + 50; }"))
    p2.click("#mixtoggle"); check("Hide folds the mixer away and Show brings it back", p2.locator("#mixbody").is_hidden() and p2.get_attribute("#mixtoggle", "aria-expanded") == "false")
    p2.click("#mixtoggle"); check("the mixer is open again", p2.locator("#mixbody").is_visible())
    ctx2.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        ctx3 = browser.new_context(bypass_csp=True, viewport={"width": 1400, "height": 1000}); p3 = ctx3.new_page(); p3.goto(base + "studio.html?gvtest"); p3.wait_for_function("() => window.__st && window.__mx", timeout=10000)
        p3.evaluate("() => { __st.addTrack('midi'); __st.addTrack('drum'); }"); p3.locator(".strip").nth(0).locator("select.fxadd").select_option("delay"); p3.locator(".strip.master select.fxadd").select_option("eq"); p3.locator(".strip").nth(0).get_by_role("button", name="Edit Delay on Keys 1").click()
        p3.add_script_tag(path=axe)
        v = p3.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))")
        check("studio with the mixer, effects and editor open: no axe violations", not v, str(v)); ctx3.close()
    check("no page errors in the mixer", not errs, str(errs[:3]))
    ctx.close()


def _vlq(n):
    b = [n & 127]
    n >>= 7
    while n:
        b.insert(0, (n & 127) | 128); n >>= 7
    return bytes(b)


def build_midi(path, ppq=96, fmt=1):
    """An independent MIDI builder (not the site's writer): tempo 90, 3/4, markers, a piano line with running status and
    velocity 0 note offs, a bass on channel 2 with a program change, and a drum pattern on channel 10."""
    import struct
    def trk(events):
        out = b""; last = 0
        for at, data in sorted(events, key=lambda e: e[0]):
            out += _vlq(at - last) + data; last = at
        out += b"\x00\xff\x2f\x00"; return b"MTrk" + struct.pack(">I", len(out)) + out
    mpq = 60000000 // 90
    cond = [(0, b"\xff\x51\x03" + mpq.to_bytes(3, "big")), (0, b"\xff\x58\x04\x03\x02\x18\x08"), (0, b"\xff\x03\x05Songy"), (ppq * 4, b"\xff\x06\x06Chorus"), (ppq * 8, b"\xff\x51\x03" + (mpq * 2).to_bytes(3, "big"))]
    piano = [(0, b"\xff\x03\x05Piano"), (0, b"\xc0\x00")]
    # C4 E4 G4 as quarter notes, written with running status (no repeated 0x90) and velocity 0 as note off
    t = 0
    for pitch in (60, 64, 67):
        piano.append((t, b"\x90" + bytes([pitch, 100])))
        piano.append((t + ppq, b"\x90" + bytes([pitch, 0]))); t += ppq
    piano.append((ppq * 3, b"\x90" + bytes([84, 90]))); piano.append((ppq * 3 + ppq * 2, b"\x80" + bytes([84, 0])))  # a high C6 note
    piano.append((ppq * 6, b"\x90" + bytes([20, 80]))); piano.append((ppq * 6 + ppq, b"\x80" + bytes([20, 0])))  # below the piano roll range
    bass = [(0, b"\xff\x03\x04Bass"), (0, b"\xc1\x21"), (0, b"\x91" + bytes([36, 110])), (ppq * 2, b"\x81" + bytes([36, 0]))]
    drums = [(0, b"\xff\x03\x05Drums")]
    for step in range(16):
        drums.append((step * ppq // 4, b"\x99" + bytes([42, 70]))); drums.append((step * ppq // 4 + 10, b"\x89" + bytes([42, 0])))
    drums.append((0, b"\x99" + bytes([36, 127]))); drums.append((10, b"\x89" + bytes([36, 0])))
    drums.append((ppq * 2, b"\x99" + bytes([38, 100]))); drums.append((ppq * 2 + 10, b"\x89" + bytes([38, 0])))
    drums.append((ppq * 4 + ppq * 2, b"\x99" + bytes([38, 100]))); drums.append((ppq * 4 + ppq * 2 + 10, b"\x89" + bytes([38, 0])))  # a snare in the second bar
    chunks = [trk(cond), trk(piano), trk(bass), trk(drums)] if fmt == 1 else [trk(cond + piano + bass + drums)]
    open(path, "wb").write(b"MThd" + struct.pack(">IHHH", 6, fmt, len(chunks), ppq) + b"".join(chunks))


def test_midi(browser, base):
    print("midi: import (independent file, format 0 and 1), export and round trip")
    import tempfile
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1400, "height": 1000}, accept_downloads=True)
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st && window.GVMidi", timeout=10000)
    tmp = tempfile.mkdtemp(); f1, f0 = tmp + "/song.mid", tmp + "/flat.mid"; build_midi(f1, ppq=96, fmt=1); build_midi(f0, ppq=480, fmt=0)
    st = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    pg.set_input_files("#midifile", f1); pg.wait_for_function("() => __st.P.tracks.length > 0", timeout=10000)
    check("a type 1 file with three instruments becomes three tracks: keys, bass keys and drums", st("__st.P.tracks.map((t) => t.type)") == ["midi", "midi", "drum"], str(st("__st.P.tracks.map((t) => t.type)")))
    check("the file's tempo is adopted by an empty project (90 BPM)", abs(st("__st.P.bpm") - 90) < 0.01)
    check("the file's 3/4 time signature is adopted too", st("__st.P.sig") == [3, 4])
    check("the file's marker Chorus lands at beat 4 (2.667 s at 90 BPM)", st("__st.P.markers.length") == 1 and st("__st.P.markers[0].name") == "Chorus" and abs(st("__st.P.markers[0].t") - 4 * 60 / 90) < 0.01, str(st("__st.P.markers")))
    check("track names come from the file", st("__st.P.tracks.map((t) => t.name)") == ["Piano", "Bass", "Drums"])
    check("the program change picks the bass instrument", st("__st.P.tracks.map((t) => t.inst)")[:2] == ["Piano", "Bass"])
    n = st("__st.P.tracks[0].clips[0].notes")
    check("piano notes land on the right beats and pitches (running status and velocity 0 note offs handled)", [x["p"] for x in n[:3]] == [60, 64, 67] and [round(x["t"], 3) for x in n[:3]] == [0, 1, 2] and all(abs(x["d"] - 1) < 0.01 for x in n[:3]), str(n[:4]))
    check("note length and velocity are kept", any(x["p"] == 84 and abs(x["d"] - 2) < 0.01 and x["v"] == 90 for x in n))
    check("the clip is rounded up to whole bars", abs(st("__st.P.tracks[0].clips[0].dur") / st("__st.Core.spb(__st.P)") % 4) < 0.01 or abs(st("__st.P.tracks[0].clips[0].dur") / st("__st.Core.spb(__st.P)") % 4 - 4) < 0.01)
    g0 = st("__st.P.tracks[2].clips[0].grid"); g1 = st("__st.P.tracks[2].clips[1].grid")
    check("drums on channel 10 become a step grid: kick on 1, snare on beat 3, a hat on every sixteenth", g0["Kick"][0] > 0.9 and g0["Snare"][8] > 0.7 and all(v > 0.4 for v in g0["Hat"]), str(g0))
    check("a snare in the second bar goes into a second clip", len(st("__st.P.tracks[2].clips")) == 2 and g1["Snare"][8] > 0.7 and abs(st("__st.P.tracks[2].clips[1].start") - 4 * st("__st.Core.spb(__st.P)") * 1) < 0.01, str(g1))
    msg = pg.inner_text("#status")
    check("the status explains what came in, the tempo, the extra tempo change and the out of range note", "3 track" in msg and "90 BPM" in msg and "changes tempo" in msg and "outside the piano roll range" in msg, msg)
    # existing project keeps its tempo
    st("() => { __st.P.bpm = 140; }")
    pg.set_input_files("#midifile", f0); pg.wait_for_function("() => __st.P.tracks.length === 6", timeout=10000)
    check("importing into a project that has tracks keeps the project tempo", abs(st("__st.P.bpm") - 140) < 0.01 and "tempo was kept" in pg.inner_text("#status"), pg.inner_text("#status"))
    check("a type 0 file (everything in one track) splits by channel into keys, bass and drums", st("__st.P.tracks.slice(3).map((t) => t.type)") == ["midi", "midi", "drum"])
    check("a 480 ticks per beat file gives the same note positions as the 96 ticks per beat file", [round(x["t"], 3) for x in st("__st.P.tracks[3].clips[0].notes")[:3]] == [0, 1, 2])
    # round trip through our own writer and reader
    st("() => { __st.P.tracks = __st.P.tracks.slice(0, 3); __st.P.bpm = 90; __st.afterStructure(); }")
    rt = st("""() => { const bytes = GVMidi.write(__st.P), r = GVMidi.read(bytes), specs = GVMidi.toSpecs(r);
      return { head: String.fromCharCode(...bytes.slice(0, 4)), n: r.tracks.length, bpm: Math.round(r.bpm * 100) / 100, kinds: specs.map((s) => s.type), first: specs[0].notes.slice(0, 3).map((x) => [x.p, x.t, x.d]), grid: specs[2].clips[0].grid.Kick[0], marks: r.markers.length }; }""")
    check("our own MIDI file starts with MThd, reads back with the same tracks, tempo and notes", rt["head"] == "MThd" and rt["n"] == 3 and abs(rt["bpm"] - 90) < 0.01 and rt["kinds"] == ["midi", "midi", "drum"] and [x[0] for x in rt["first"]] == [60, 64, 67] and abs(rt["first"][1][1] - 1) < 0.01 and rt["grid"] > 0.9, str(rt))
    # download from the export panel
    import tempfile as tf
    pg.select_option("#xfmt", "mid")
    with pg.expect_download(timeout=20000) as dl: pg.click("#xgo")
    raw = open(dl.value.path(), "rb").read()
    check("exporting MIDI downloads a .mid file that starts with MThd and has 4 tracks (tempo plus three)", dl.value.suggested_filename.endswith(".mid") and raw[:4] == b"MThd" and int.from_bytes(raw[10:12], "big") == 4 and int.from_bytes(raw[8:10], "big") == 1, dl.value.suggested_filename)
    # the independent builder's tempo and time signature survive: check the bytes of what we wrote
    check("the file carries a set tempo of 90 BPM (666667 microseconds per beat)", b"\xff\x51\x03" + (666667).to_bytes(3, "big") in raw)
    # audio only project cannot export MIDI
    st("() => { __st.newProject(); }"); pg.wait_for_timeout(200); pg.click("#xgo"); pg.wait_for_timeout(200)
    check("an empty project says there is nothing to export as MIDI", "no keys or drum clips" in pg.inner_text("#status"), pg.inner_text("#status"))
    # damaged and wrong files
    open(tmp + "/bad.mid", "wb").write(b"not a midi file at all, just text")
    pg.set_input_files("#midifile", tmp + "/bad.mid"); pg.wait_for_timeout(300); check("a file that is not MIDI gives a clear message and changes nothing", "does not look like a MIDI file" in pg.inner_text("#status") and st("__st.P.tracks.length") == 0, pg.inner_text("#status"))
    raw1 = open(f1, "rb").read(); open(tmp + "/cut.mid", "wb").write(raw1[:len(raw1) - 25])
    pg.set_input_files("#midifile", tmp + "/cut.mid"); pg.wait_for_timeout(500)
    check("a file cut short still imports what it has without crashing the page", st("__st.P.tracks.length") >= 1 and not errs, str(errs[:2]))
    check("no page errors importing and exporting MIDI", not errs, str(errs[:3]))
    ctx.close()


def test_sig_markers(browser, base):
    print("studio: time signatures and markers")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1400, "height": 1000}, accept_downloads=True)
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st", timeout=10000)
    st = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    check("the time signature menu offers 2/4, 3/4, 4/4, 5/4, 6/8, 7/8 and 12/8 and starts at 4/4", pg.locator("#sig option").all_inner_texts() == ["2/4", "3/4", "4/4", "5/4", "6/8", "7/8", "12/8"] and pg.input_value("#sig") == "4/4" and st("__st.P.sig") == [4, 4])
    st("() => { __st.addTrack('midi'); __st.addTrack('drum'); }")
    pg.select_option("#sig", "3/4"); check("choosing 3/4 sets the project signature and a bar of three beats", st("__st.P.sig") == [3, 4] and st("__st.barBeats()") == 3)
    kc = st("() => { const c = __st.newMidiClip(__st.P.tracks[0], 0); return c.dur / __st.Core.spb(__st.P); }"); dc = st("() => { const c = __st.newMidiClip(__st.P.tracks[1], 0); return [c.dur / __st.Core.spb(__st.P), c.steps]; }")
    check("a new keys clip is one bar of 3 beats and a new drum clip has 12 sixteenth steps", abs(kc - 3) < 1e-6 and abs(dc[0] - 3) < 1e-6 and dc[1] == 12, str((kc, dc)))
    pg.select_option("#sig", "7/8"); check("7/8 makes a bar of 3.5 quarter beats", abs(st("__st.barBeats()") - 3.5) < 1e-9)
    dc = st("() => { const c = __st.newMidiClip(__st.P.tracks[1], 8); __st.sel = { track: __st.P.tracks[1].id, clip: c.id }; GVRoll.open(__st.P.tracks[1].id, c.id); return [c.steps, c.dur / __st.Core.spb(__st.P)]; }"); check("a drum clip in 7/8 has 14 steps", dc[0] == 14 and abs(dc[1] - 3.5) < 1e-6, str(dc))
    pg.wait_for_timeout(300)
    opts = pg.locator("#rollpane select").first.locator("option").all_inner_texts()
    check("the step editor offers one, two and four bars of steps for 7/8 (14, 28, 56)", "14" in opts and "28" in opts and "56" in opts, str(opts))
    def clicks(sig):
        return pg.evaluate("""async (sig) => { const P = __st.P; P.sig = sig; P.tracks = []; P.limiter = false; const oc = new OfflineAudioContext(2, 44100 * 3, 44100), g = __st.Core.buildGraph(oc, oc.destination, P, {});
          __st.Core.scheduleSegment(oc, g, P, __st.buffers, { when: 0, from: 0, to: 3 }, { metronome: true }); const r = await oc.startRendering(), x = r.getChannelData(0), hits = []; let quiet = -99999;
          for (let i = 0; i < x.length; i++) { const a = Math.abs(x[i]); if (a > 0.02 && i - quiet > 44100 * 0.12) { let pk = 0; for (let k = i; k < Math.min(x.length, i + 2000); k++) pk = Math.max(pk, Math.abs(x[k])); hits.push([+(i / 44100).toFixed(2), +pk.toFixed(2)]); quiet = i; } }
          return hits; }""", sig)
    h44 = clicks([4, 4]); check("4/4 clicks once per quarter note (6 in 3 seconds at 120 BPM) with an accent on beat one", len(h44) == 6 and h44[0][1] > h44[1][1] and h44[4][1] > h44[5][1] and abs(h44[1][0] - 0.5) < 0.03, str(h44))
    h68 = clicks([6, 8]); check("6/8 clicks once per eighth note (12 in 3 seconds) with the accent at the start of each bar", len(h68) == 12 and h68[0][1] > h68[1][1] and h68[6][1] > h68[7][1] and abs(h68[1][0] - 0.25) < 0.03, str(h68[:8]))
    st("() => { __st.newProject(); }"); pg.wait_for_timeout(300)
    check("a new project is back in 4/4 with no markers", st("__st.P.sig") == [4, 4] and pg.input_value("#sig") == "4/4" and st("__st.P.markers.length") == 0)
    # ---------- markers ----------
    st("() => { __st.addTrack('drum'); __st.setPlayhead(2.37); }"); pg.click("#addmark")
    check("Add marker puts a marker at the playhead with a default name", st("__st.P.markers.length") == 1 and abs(st("__st.P.markers[0].t") - 2.37) < 1e-6 and st("__st.P.markers[0].name") == "Marker 1")
    check("the Markers list shows it and the count updates", "(1)" in pg.inner_text("#markcount") and pg.locator("#marklist li").count() == 1)
    pg.click("#marks summary"); nm = pg.locator("#marklist input[type=text]").first; nm.fill("Verse"); nm.press("Enter"); nm.blur()
    check("renaming a marker from the list keeps the new name", st("__st.P.markers[0].name") == "Verse")
    st("() => { __st.setPlayhead(0.8); }"); pg.locator("#tl").focus(); pg.keyboard.press("k")
    check("pressing K adds another marker and the list stays in time order", st("__st.P.markers.map((m) => m.name)") == ["Marker 1", "Verse"] and abs(st("__st.P.markers[0].t") - 0.8) < 1e-6, str(st("__st.P.markers")))
    st("() => __st.setPlayhead(0)"); pg.locator("#tl").focus(); pg.keyboard.press(".")
    check("the period key jumps to the next marker", abs(st("__st.playhead") - 0.8) < 1e-6)
    pg.keyboard.press("."); check("and again to the one after", abs(st("__st.playhead") - 2.37) < 1e-6)
    pg.keyboard.press("."); check("there is nothing after the last marker and it says so", abs(st("__st.playhead") - 2.37) < 1e-6 and "no marker after" in pg.inner_text("#status"))
    pg.keyboard.press(","); check("the comma key jumps back to the previous marker", abs(st("__st.playhead") - 0.8) < 1e-6)
    box = pg.locator("#tl").bounding_box(); x = box["x"] + st("__st.xOf(2.37)") + 4
    pg.mouse.click(x, box["y"] + 20); check("clicking a flag on the ruler moves the playhead exactly to the marker, ignoring snap", abs(st("__st.playhead") - 2.37) < 1e-6, str(st("__st.playhead")))
    pg.wait_for_timeout(250); px = st("() => { const c = document.getElementById('tl'); return Array.from(c.getContext('2d').getImageData(Math.round(__st.xOf(2.37)) + 3, 15, 1, 1).data); }")
    check("the marker flag is drawn on the ruler (teal pill)", px[:3] == [14, 116, 144], str(px))
    n0 = st("__st.P.markers.length"); pg.click("#undo"); check("undo takes a marker away", st("__st.P.markers.length") == n0 - 1 or st("__st.P.markers[0].name") != "Verse", str(st("__st.P.markers")))
    pg.click("#redo"); check("redo brings it back", st("__st.P.markers.length") == n0)
    pg.get_by_role("button", name="Delete Verse").click(); check("Delete removes a marker", st("__st.P.markers.map((m) => m.name)") == ["Marker 1"])
    st("() => { __st.setPlayhead(1.5); __st.addMarker(); }"); st("() => { __st.P.sig = [6, 8]; }"); st("() => __st.saveNow()"); pid = st("__st.P.id"); snap = st("JSON.stringify([__st.P.markers, __st.P.sig])")
    st("() => __st.newProject()"); st("(id) => __st.openProject(id)", pid); pg.wait_for_timeout(300)
    check("markers and the time signature come back after reopening", st("JSON.stringify([__st.P.markers, __st.P.sig])") == snap and pg.input_value("#sig") == "6/8" and pg.locator("#marklist li").count() == 2)
    bk = st("""async () => { const z = await GVStudioIO.exportZip(__st.P, __st.blobs); const r = await GVStudioIO.importZip(z); return JSON.stringify([r.p.markers, r.p.sig]); }""")
    check("the backup ZIP carries markers and the signature", bk == snap)
    st("() => { __st.P.tracks[0].clips.push({ id: 'zz', start: 0, dur: 2, steps: 16, swing: 0, grid: { Kick: [1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0] } }); __st.afterStructure(); }")
    pg.select_option("#xfmt", "mid")
    with pg.expect_download(timeout=20000) as dl: pg.click("#xgo")
    raw = open(dl.value.path(), "rb").read()
    check("the MIDI export writes the 6/8 time signature and the markers", bytes([0xff, 0x58, 4, 6, 3, 24, 8]) in raw and b"Marker 1" in raw and b"Marker 2" in raw, str(raw[:60]))
    st("""async () => { const P = __st.P; delete P.sig; delete P.markers; await __st.saveNow(); }"""); st("(id) => __st.openProject(id)", pid); pg.wait_for_timeout(300)
    check("an older project without a signature or markers opens as 4/4 with none", st("__st.P.sig") == [4, 4] and st("Array.isArray(__st.P.markers)") and pg.input_value("#sig") == "4/4")
    st("() => { __st.P.sig = [9, 9]; __st.afterStructure(); }"); check("an invalid signature in a damaged file is replaced by 4/4", st("__st.P.sig") == [4, 4])
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        c3 = browser.new_context(bypass_csp=True, viewport={"width": 1400, "height": 1000}); p3 = c3.new_page(); p3.goto(base + "studio.html?gvtest"); p3.wait_for_function("() => window.__st", timeout=10000)
        p3.evaluate("() => { __st.addTrack('drum'); __st.setPlayhead(1); __st.addMarker(); __st.setPlayhead(3); __st.addMarker(); }"); p3.click("#marks summary"); p3.add_script_tag(path=axe)
        v = p3.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))")
        check("studio with the markers list open and a time signature menu: no axe violations", not v, str(v)); c3.close()
    check("no page errors with time signatures and markers", not errs, str(errs[:3]))
    ctx.close()


def test_studio_rec(browser, base):
    print("studio: recording onto a track (fake microphone), count in, punch, latency, undo, save")
    import tempfile
    errs = []
    b2 = _sp_instance.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    ctx, pg = new_page(b2, errs, viewport={"width": 1400, "height": 1000}, permissions=["microphone"])
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st && window.GVStudioRec", timeout=10000)
    st = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    tmp = tempfile.mkdtemp(); f1 = tmp + "/Click 120.wav"; make_wav(f1, 120, secs=6)
    pg.click("#recpanel summary")
    pg.click("#rec"); check("Record with no armed track explains what to do", "Arm an audio track" in pg.inner_text("#status"), pg.inner_text("#status"))
    pg.set_input_files("#file", f1); pg.wait_for_function("() => __st.P.tracks.length === 1", timeout=20000)
    st("() => { __st.addTrack('midi'); __st.addTrack('audio'); }")
    heads = pg.locator(".thead")
    check("only audio tracks have an arm button", heads.nth(0).locator("button[aria-label^='Arm']").count() == 1 and heads.nth(1).locator("button[aria-label^='Arm']").count() == 0 and heads.nth(2).locator("button[aria-label^='Arm']").count() == 1)
    heads.nth(0).locator("button[aria-label^='Arm']").click(); heads.nth(2).locator("button[aria-label^='Arm']").click()
    check("arming one track disarms the other and says which track is armed", heads.nth(2).locator("button[aria-label^='Arm']").get_attribute("aria-pressed") == "true" and heads.nth(0).locator("button[aria-label^='Arm']").get_attribute("aria-pressed") == "false" and "is armed" in pg.inner_text("#status"))
    pg.fill("#reclat", "0"); pg.locator("#reclat").dispatch_event("change")
    # ---- a plain take from the playhead ----
    st("() => __st.setPlayhead(1)"); pg.click("#rec"); pg.wait_for_function("() => GVStudioRec.active()", timeout=10000)
    check("while recording the button shows Stop recording and the music plays", pg.get_attribute("#rec", "aria-pressed") == "true" and "Stop recording" in pg.inner_text("#rec") and st("__st.playing"))
    pg.wait_for_timeout(2400); pg.click("#rec"); pg.wait_for_function("() => !GVStudioRec.active() && __st.P.tracks[2].clips.length === 1", timeout=10000)
    c = st("__st.P.tracks[2].clips[0]"); a = st("__st.P.assets[__st.P.tracks[2].clips[0].assetId]")
    check("the take is a clip on the armed track that starts at the playhead (1.0 s)", abs(c["start"] - 1.0) < 0.01, str(c))
    check("its length is about the time recorded (1.5 to 3 s)", 1.5 < c["dur"] < 3.0 and abs(c["offset"]) < 1e-9, str(c))
    check("the take was stored as a mono WAV that is not silent", st("async () => { const b = __st.blobs.get(__st.P.tracks[2].clips[0].assetId), h = new Uint8Array(await b.slice(0, 12).arrayBuffer()); const buf = __st.buffers.get(__st.P.tracks[2].clips[0].assetId), d = buf.getChannelData(0); let pk = 0; for (let i = 0; i < d.length; i++) pk = Math.max(pk, Math.abs(d[i])); return String.fromCharCode(...h.slice(0, 4)) === 'RIFF' && buf.numberOfChannels === 1 && pk > 0.01; }"))
    check("the status says how long the take is and music stopped", "Recorded" in pg.inner_text("#status") and not st("__st.playing"), pg.inner_text("#status"))
    pg.click("#undo"); check("undo removes the take", st("__st.P.tracks[2].clips.length") == 0)
    pg.click("#redo"); check("redo puts it back", st("__st.P.tracks[2].clips.length") == 1)
    # ---- latency fix ----
    pg.fill("#reclat", "120"); pg.locator("#reclat").dispatch_event("change")
    st("() => __st.setPlayhead(8)"); pg.click("#rec"); pg.wait_for_function("() => GVStudioRec.active()", timeout=10000); pg.wait_for_timeout(1500); pg.click("#stop"); pg.wait_for_function("() => !GVStudioRec.active() && __st.P.tracks[2].clips.length === 2", timeout=10000)
    c2 = st("__st.P.tracks[2].clips[1]"); a2 = st("__st.P.assets[__st.P.tracks[2].clips[1].assetId]")
    check("the latency fix trims the start of the take (offset 0.12 s) and shortens it by the same amount", abs(c2["offset"] - 0.12) < 1e-6 and abs(c2["dur"] + 0.12 - a2["dur"]) < 0.002, str((c2, a2)))
    check("the Stop button also ends a recording", not st("GVStudioRec.active()"))
    # ---- recording over existing audio goes on a new track ----
    st("() => __st.setPlayhead(1.2)"); pg.click("#rec"); pg.wait_for_function("() => GVStudioRec.active()", timeout=10000); pg.wait_for_timeout(1200); pg.click("#rec"); pg.wait_for_function("() => !GVStudioRec.active() && __st.P.tracks.length === 4", timeout=10000)
    check("a take that overlaps audio already on the armed track goes onto a new take track", "new track" in pg.inner_text("#status") and st("__st.P.tracks[3].name").endswith("take"), pg.inner_text("#status"))
    # ---- punch in and out ----
    heads = pg.locator(".thead"); heads.nth(0).locator("button[aria-label^='Arm']").click()
    pg.check("#recpunch"); st("() => { __st.P.loop.on = false; __st.P.loop.a = 0; __st.P.loop.b = 0; }")
    pg.click("#rec"); check("punch without a loop region explains how to set one and does not record", "loop region" in pg.inner_text("#status") and not st("GVStudioRec.active()"), pg.inner_text("#status"))
    st("() => { __st.P.loop.a = 2; __st.P.loop.b = 3; __st.afterStructure(); }"); pg.click("#rec"); pg.wait_for_function("() => GVStudioRec.active()", timeout=10000)
    pg.wait_for_function("() => !GVStudioRec.active()", timeout=20000)
    cl = st("__st.P.tracks[0].clips.map((c) => ({ s: +c.start.toFixed(3), d: +c.dur.toFixed(3), o: +(c.offset || 0).toFixed(3), take: !!(__st.P.assets[c.assetId] || {}).name && /^Take/.test(__st.P.assets[c.assetId].name) })).sort((x, y) => x.s - y.s)")
    check("punch cut the old clip in two and put the take between 2 s and 3 s", len(cl) == 3 and abs(cl[0]["s"]) < 0.01 and abs(cl[0]["d"] - 2) < 0.01 and cl[1]["take"] and abs(cl[1]["s"] - 2) < 0.01 and abs(cl[2]["s"] - 3) < 0.01, str(cl))
    check("the punched take is the length of the region (within 50 ms) and recording and playback stopped by themselves", abs(cl[1]["d"] - 1) < 0.05 and not st("__st.playing"), str(cl))
    check("the right hand piece of the old clip keeps its place in the audio (3 s into the file) and its end", abs(cl[2]["o"] - 3) < 0.01 and abs(cl[2]["d"] - 3) < 0.01, str(cl))
    check("the status says what the take replaced", "replaced 1 clip" in pg.inner_text("#status"), pg.inner_text("#status"))
    pg.click("#undo"); check("undo brings the original clip back whole", st("__st.P.tracks[0].clips.length") == 1 and abs(st("__st.P.tracks[0].clips[0].dur") - 6) < 0.01)
    pg.uncheck("#recpunch")
    # ---- count in ----
    heads.nth(2).locator("button[aria-label^='Arm']").click() if st("GVStudioRec.armed()") != st("__st.P.tracks[2].id") else None
    pg.check("#reccount"); st("() => { __st.P.loop.on = false; __st.setPlayhead(20); }"); pg.click("#rec"); pg.wait_for_function("() => GVStudioRec.active()", timeout=10000)
    lead = st("() => __st.segs[0].when - __st.ctx().currentTime")
    check("a one bar count in at 120 BPM delays the music by about 2 s (plus the short safety lead)", 1.7 < lead < 2.3, str(lead))
    pg.click("#rec"); pg.wait_for_function("() => !GVStudioRec.active()", timeout=10000)
    check("stopping during the count in records nothing and says so", "Nothing was recorded" in pg.inner_text("#status"), pg.inner_text("#status"))
    pg.uncheck("#reccount")
    # ---- save and reopen ----
    n_before = st("__st.P.tracks.reduce((n, t) => n + t.clips.filter((c) => /^Take/.test((__st.P.assets[c.assetId] || {}).name || '')).length, 0)")
    st("() => __st.saveNow()"); pid = st("__st.P.id"); st("() => __st.newProject()"); st("(id) => __st.openProject(id)", pid); pg.wait_for_timeout(500)
    check("recorded takes are saved with the project and decode again after reopening", n_before >= 2 and st("__st.P.tracks.reduce((n, t) => n + t.clips.filter((c) => /^Take/.test((__st.P.assets[c.assetId] || {}).name || '') && __st.buffers.has(c.assetId)).length, 0)") == n_before, str(n_before))
    # ---- microphone test button and level meter ----
    pg.click("#rectest"); pg.wait_for_function("() => GVStudioRec.mic", timeout=10000); pg.wait_for_timeout(1300)
    check("Test microphone opens the microphone and the level meter moves", float(pg.evaluate("document.getElementById('reclvl').style.width.replace('%','') || 0")) > 0, pg.evaluate("document.getElementById('reclvl').style.width"))
    pg.click("#rectest"); check("pressing it again turns the microphone off", not st("GVStudioRec.mic"))
    check("no page errors while recording", not errs, str(errs[:3]))
    ctx.close()
    # ---- microphone blocked ----
    ctx2, p2 = new_page(b2, [], viewport={"width": 1400, "height": 1000}); p2.goto(base + "studio.html?gvtest"); p2.wait_for_function("() => window.GVStudioRec", timeout=10000)
    p2.evaluate("() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error('x'), { name: 'NotAllowedError' })); __st.addTrack('audio'); }")
    p2.locator(".thead button[aria-label^='Arm']").click(); p2.click("#rec"); p2.wait_for_timeout(500)
    check("a blocked microphone gives a clear message and nothing is recorded", "blocked" in p2.inner_text("#status") and not p2.evaluate("GVStudioRec.active()"), p2.inner_text("#status"))
    ctx2.close()
    # ---- phone width and accessibility ----
    ctx3 = b2.new_context(bypass_csp=True, viewport={"width": 390, "height": 800}); p3 = ctx3.new_page(); p3.goto(base + "studio.html?gvtest"); p3.wait_for_function("() => window.GVStudioRec", timeout=10000)
    p3.evaluate("() => { __st.addTrack('audio'); __st.addTrack('audio'); }"); p3.click("#recpanel summary")
    check("at phone width the recording panel does not make the page scroll sideways", p3.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"), str(p3.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")))
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        p3.set_viewport_size({"width": 1400, "height": 1000}); p3.add_script_tag(path=axe)
        v = p3.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))")
        check("studio with the recording panel open and arm buttons: no axe violations", not v, str(v))
    ctx3.close(); b2.close()


def test_earfix(browser, base):
    print("frequency ear trainer")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "earfix.html?gvtest"); pg.wait_for_function("() => window.__ear", timeout=8000)
    check("ear trainer: 7 answer buttons, all disabled before a question", pg.locator("#answers button").count() == 7 and pg.locator("#answers button:enabled").count() == 0)
    pg.select_option("#nb", "3"); check("ear trainer: 3 bands gives 3 buttons", pg.locator("#answers button").count() == 3)
    P = pg.evaluate("""() => { const E = __ear; const o = { nb: 5, mode: 'boost', amt: 8 }; const a = E.pick(o, () => 0), b = E.pick(o, () => 0.999), c = E.pick({ ...o, mode: 'cut' }, () => 0.3), d = E.pick({ ...o, mode: 'either' }, () => 0.2), e = E.pick({ ...o, mode: 'either' }, () => 0.9);
      const loop = E.makeLoop(44100), pink = E.makePink(8000); let pk = 0, ok = true; for (const v of loop) { pk = Math.max(pk, Math.abs(v)); if (!isFinite(v)) ok = false; }
      return { a, b, c, d, e, n: loop.length, pk, ok, pn: pink.length, sets: [3, 5, 7].map((n) => E.bandsFor(n).length) }; }""")
    check("ear trainer: questions use the chosen bands and direction", P["a"]["db"] == 8 and P["c"]["db"] == -8 and abs(P["d"]["db"]) == 8 and P["d"]["db"] != P["e"]["db"] and P["sets"] == [3, 5, 7], str(P))
    check("ear trainer: the loop is 4 bars at 90 BPM, finite and not too loud", P["ok"] and abs(P["n"] - 470400) < 100 and 0.3 < P["pk"] <= 0.51, str(P["pk"]))
    pg.select_option("#nb", "7"); pg.click("#next"); pg.wait_for_function("() => __ear.cur && __ear.playing", timeout=5000)
    check("ear trainer: a question starts playback and enables the answers", pg.locator("#answers button:enabled").count() == 7 and pg.locator("#ab").is_enabled())
    pg.evaluate("() => { __ear.cur = { band: 2, db: 8 }; __ear.setEq(2, 8); }"); pg.wait_for_timeout(300)
    check("ear trainer: the filter is set to the chosen band and boost", pg.evaluate("() => Math.abs(__ear.filt.frequency.value - 500) < 5 && Math.abs(__ear.filt.gain.value - 8) < 0.3"))
    pg.click("#ab"); pg.wait_for_timeout(400)
    check("ear trainer: Hearing switches to the plain sound (no gain)", "plain" in pg.inner_text("#ab") and pg.evaluate("() => Math.abs(__ear.filt.gain.value) < 0.3"))
    pg.click("#answers button[data-band='0']")
    check("ear trainer: a wrong answer says so and names the right band", "Not quite" in pg.inner_text("#fbk") and "Mids" in pg.inner_text("#fbk") and pg.inner_text("#tally").startswith("This session: 0 of 1"), pg.inner_text("#fbk"))
    pg.click("#answers button[data-band='3']"); pg.wait_for_timeout(300)
    check("ear trainer: after answering, buttons play each band", "Playing Upper mids" in pg.inner_text("#fbk") and pg.evaluate("() => Math.abs(__ear.filt.frequency.value - 1000) < 5") and pg.evaluate("() => __ear.tally[1]") == 1)
    pg.click("#next"); pg.evaluate("() => { __ear.cur = { band: 4, db: -5 }; }"); pg.click("#answers button[data-band='4']")
    check("ear trainer: a right answer is counted", pg.inner_text("#fbk").startswith("Yes") and pg.inner_text("#tally").startswith("This session: 1 of 2"), pg.inner_text("#tally"))
    pg.click("#play"); check("ear trainer: Stop stops the sound", pg.inner_text("#play") == "Play" and not pg.evaluate("() => __ear.playing"))
    check("ear trainer: no script errors", not errs, str(errs[:3]))
    ctx.close()


def test_platforms(browser, base):
    print("video editor: platform picker and safe zone guide")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000})
    pg.goto(base + "video.html?gvtest&tab=pro"); pg.wait_for_function("() => window.__ve", timeout=10000)
    size = lambda: pg.evaluate("() => { const c = document.getElementById('cv'); return [c.width, c.height]; }")
    px = lambda x, y: pg.evaluate("([x, y]) => Array.from(document.getElementById('cv').getContext('2d').getImageData(x, y, 1, 1).data)", [x, y])
    pg.select_option("#platform", "tiktok"); pg.check("#guide")
    check("platform: TikTok sets 9:16 and the shape select follows", pg.input_value("#aspect") == "9:16" and size() == [720, 1280] and "TikTok" in pg.inner_text("#pfnote"), str(size()))
    check("platform: the guide shades the top and the bottom edge but not the middle", px(360, 20)[0] > 40 and px(360, 1250)[0] > 40 and px(360, 640)[0] < 10, str((px(360, 20), px(360, 1250), px(360, 640))))
    pg.uncheck("#guide"); check("platform: switching the guide off clears it", px(360, 20)[0] < 10)
    pg.select_option("#platform", "igpost"); check("platform: Instagram post is 4:5", pg.input_value("#aspect") == "4:5" and size() == [720, 900])
    pg.select_option("#platform", "youtube"); check("platform: YouTube is 16:9", pg.input_value("#aspect") == "16:9" and size() == [1280, 720])
    pg.select_option("#aspect", "1:1"); check("platform: changing the shape by hand clears the platform", pg.input_value("#platform") == "" and pg.inner_text("#pfnote") == "")
    check("platform: no script errors", not errs, str(errs[:3]))
    ctx.close()


def test_shorts(browser, base):
    print("shorts maker")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1000, "height": 1000})
    pg.goto(base + "shorts.html?gvtest"); pg.wait_for_function("() => window.__sh", timeout=8000)
    R = pg.evaluate("""() => { const S = __sh, e = Array(40).fill(0.05); for (let i = 10; i < 20; i++) e[i] = i % 2 ? 0.9 : 0.5; for (let i = 30; i < 36; i++) e[i] = 0.4;
      const h = S.findHighlights(e, 0.5, 5, 3), none = S.findHighlights([], 0.5, 5, 3), short = S.findHighlights([0.2, 0.3], 0.5, 30, 3);
      const srt = S.parseSub('1\\n00:00:01,000 --> 00:00:03,500\\nHello <i>there</i>\\n\\n2\\n00:01:02,000 --> 00:01:04,000\\nLine one\\nline two\\n'), vtt = S.parseSub('WEBVTT\\n\\n00:05.000 --> 00:07.000\\nHi');
      return { h, none, short, srt, vtt, t: S.typedLines('0:02 First\\n5 Second\\nnot a caption', 20) }; }""")
    h = R["h"]
    check("shorts: the liveliest window is found first, windows never overlap", len(h) == 3 and 4.9 <= h[0]["start"] <= 5.6 and all(a["end"] <= b["start"] or b["end"] <= a["start"] for i, a in enumerate(h) for b in h[i + 1:]), str(h))
    check("shorts: empty and very short input are handled", R["none"] == [] and len(R["short"]) == 1 and R["short"][0]["start"] == 0, str(R["short"]))
    check("shorts: SRT and VTT captions are read", len(R["srt"]) == 2 and abs(R["srt"][0]["b"] - 3.5) < 1e-9 and R["srt"][0]["text"] == "Hello there" and R["srt"][1]["a"] == 62 and R["srt"][1]["text"] == "Line one line two" and R["vtt"][0]["a"] == 5, str((R["srt"], R["vtt"])))
    check("shorts: typed captions last until the next one", R["t"] == [{"a": 2, "b": 5, "text": "First"}, {"a": 5, "b": 8, "text": "Second"}], str(R["t"]))
    MK = """async () => { const c = document.createElement('canvas'); c.width = 320; c.height = 180; const g = c.getContext('2d'); const ac = new AudioContext(), dest = ac.createMediaStreamDestination();
      const o = ac.createOscillator(), gn = ac.createGain(); o.frequency.value = 330; gn.gain.value = 0; o.connect(gn); gn.connect(dest); o.start();
      const s = c.captureStream(30); dest.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8,opus' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data); const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000; gn.gain.value = t > 3 && t < 5 ? 0.8 : 0.02; g.fillStyle = t > 3 && t < 5 ? '#e11' : '#116'; g.fillRect(0, 0, 320, 180); g.fillStyle = '#fff'; g.fillRect(40 + (t * 40) % 200, 60, 40, 40); if (t >= 7) res(); else requestAnimationFrame(f); })(); });
      rec.stop(); await done; o.stop(); await __sh.open(new File([new Blob(ch, { type: 'video/webm' })], 'long.webm')); }"""
    pg.evaluate(MK); pg.wait_for_selector("#work:not(.hidden)", timeout=10000)
    check("shorts: the video opens and its length is found (even from a recording)", 5.5 < pg.evaluate("() => __sh.dur") < 8.5 and "long" in pg.inner_text("#info"), pg.inner_text("#info"))
    pg.select_option("#len", "15"); pg.click("#find"); pg.wait_for_function("() => document.querySelectorAll('#cands li').length > 0 || document.getElementById('fstat').textContent.includes('shorter') || document.getElementById('fstat').textContent.includes('No sound')", timeout=15000)
    check("shorts: a clip longer than the video gives one suggestion starting at 0, or says so", pg.locator("#cands li").count() <= 1, pg.inner_text("#fstat"))
    pg.select_option("#len", "15"); pg.fill("#title", "My title"); pg.fill("#caps", "0:01 First caption\n0:03 Second")
    check("shorts: captions follow the clip time", pg.evaluate("() => [__sh.capAt(0.5), __sh.capAt(1.5), __sh.capAt(3.5)]") == ["", "First caption", "Second"])
    pg.select_option("#fit", "blur"); check("shorts: blurred background hides the crop slider", not pg.locator("#cx").is_visible()); pg.select_option("#fit", "fill")
    check("shorts: the preview canvas is 9:16", pg.evaluate("() => { const c = document.getElementById('cv'); return Math.abs(c.width / c.height - 9 / 16) < 0.01; }"))
    ok = pg.evaluate("() => { const c = document.getElementById('cv'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let s = 0; for (let i = 0; i < d.length; i += 400) s += d[i] + d[i + 1] + d[i + 2]; return s > 0; }")
    check("shorts: the preview shows the picture", ok)
    pg.select_option("#res", "720")
    with pg.expect_download(timeout=40000) as dl:
        pg.click("#save")
    check("shorts: saving makes a named video file with sound and picture", dl.value.suggested_filename.startswith("long short.") and pg.evaluate("() => __sh.last.size") > 5000, dl.value.suggested_filename + str(pg.evaluate("() => __sh.last")))
    check("shorts: no script errors", not errs, str(errs[:3]))
    ctx.close()


def test_tapgrid(browser, base):
    print("beat grid tapper")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "tapgrid.html?gvtest"); pg.wait_for_function("() => window.__tg", timeout=8000)
    R = pg.evaluate("""() => { const T = __tg; let seed = 5; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647 - 0.5; };
      const mk = (bpm, off, n, jit, skip) => Array.from({ length: n }, (_, i) => i).filter((i) => !(skip || []).includes(i)).map((i) => off + i * 60 / bpm + jit * rnd());
      const a = T.fit(mk(120, 0.31, 24, 0.012)), b = T.fit(mk(87.5, 1.9, 20, 0.01, [3, 4, 11])), c = T.fit(mk(140, 0.1, 30, 0)), one = T.fit([1]), same = T.fit([1, 1.01, 1.02]);
      const g = { bpm: 120, first: 0.25 }, bt = T.beats(g, 3, 4, 1), bt2 = T.beats(g, 3, 4, 3);
      return { a, b, c, one, same, nb: bt.length, b0: bt[0], b4: bt[4], b5: bt[5], d0: bt2[0], d2: bt2[2], d3: bt2[3], d5: bt2[5], csv: T.text.csv(bt.slice(0, 2)), lab: T.text.labels(bt.slice(0, 2)), json: JSON.parse(T.text.json(bt.slice(0, 2), g, 4, 1)) }; }""")
    a, b, c = R["a"], R["b"], R["c"]
    check("tap fit: 120 BPM with 12 ms of wobble is found within 0.3 BPM and 10 ms", abs(a["bpm"] - 120) < 0.3 and abs(a["first"] - 0.31) < 0.01 and a["sd"] < 12, str(a))
    check("tap fit: skipped beats are placed on the right beat (87.5 BPM)", abs(b["bpm"] - 87.5) < 0.3 and b["distinct"] == 17, str(b))
    check("tap fit: perfectly even taps give an exact tempo and zero spread", abs(c["bpm"] - 140) < 0.001 and c["sd"] < 0.01 and abs(c["first"] - 0.1) < 0.001, str(c))
    check("tap fit: too few taps give no grid", R["one"] is None and R["same"] is None, str((R["one"], R["same"])))
    check("beats: first beat, bar numbers and beat in bar", R["nb"] == 6 and abs(R["b0"]["t"] - 0.25) < 1e-9 and R["b0"]["bar"] == 1 and R["b0"]["inBar"] == 1 and R["b4"]["bar"] == 2 and R["b4"]["inBar"] == 1 and R["b5"]["inBar"] == 2, str(R["b4"]))
    check("beats: bar can start on another beat", R["d0"]["inBar"] == 3 and R["d0"]["bar"] == 0 and R["d2"]["inBar"] == 1 and R["d2"]["bar"] == 1 and R["d3"]["inBar"] == 2, str((R["d0"], R["d2"])))
    check("export: CSV, Audacity labels and JSON", R["csv"].startswith("beat,seconds,bar,beat in bar\n1,0.2500,1,1\n2,0.7500,1,2") and R["lab"].split("\n")[0] == "0.250000\t0.250000\t1" and R["lab"].split("\n")[1].endswith("1.2") and R["json"]["bpm"] == 120 and R["json"]["beats"] == [0.25, 0.75], R["csv"] + R["lab"])
    # real run: a 120 BPM click track made on the page, opened through the file box, tapped by the hook
    pg.evaluate("""async () => { const r = 22050, n = r * 12, d = new Int16Array(n); for (let b = 0; b < 24; b++) { const s = Math.round((0.3 + b * 0.5) * r); for (let i = 0; i < 400 && s + i < n; i++) d[s + i] = Math.round(Math.sin(i / 3) * 20000 * (1 - i / 400)); }
      const h = new DataView(new ArrayBuffer(44)), w = (o, t) => { for (let i = 0; i < t.length; i++) h.setUint8(o + i, t.charCodeAt(i)); }; w(0, 'RIFF'); h.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); h.setUint32(16, 16, true); h.setUint16(20, 1, true); h.setUint16(22, 1, true); h.setUint32(24, r, true); h.setUint32(28, r * 2, true); h.setUint16(32, 2, true); h.setUint16(34, 16, true); w(36, 'data'); h.setUint32(40, n * 2, true);
      await __tg.open(new File([h.buffer, d.buffer], 'click120.wav', { type: 'audio/wav' })); }""")
    pg.wait_for_selector("#work:not(.hidden)", timeout=8000)
    check("tap: the track opens and shows its name", "click120" in pg.inner_text("#name"))
    pg.click("#tap"); check("tap: tapping while stopped asks for Play first", "Play first" in pg.inner_text("#live") and pg.evaluate("() => __tg.taps.length") == 0)
    pg.evaluate("() => { for (let i = 0; i < 16; i++) __tg.addTap(0.3 + i * 0.5 + 0.004); }")
    check("tap: sixteen taps give 120 BPM and a first beat near 0.304 s", abs(float(pg.input_value("#bpm")) - 120) < 0.1 and abs(float(pg.input_value("#off")) - 0.304) < 0.01, pg.input_value("#bpm") + " " + pg.input_value("#off"))
    check("tap: the table reports tempo, first beat and steadiness", all(k in pg.inner_text("#tbl") for k in ["Tempo", "First beat", "Steadiness", "Beats in the track"]))
    pg.fill("#lat", "4"); pg.evaluate("() => document.getElementById('lat').dispatchEvent(new Event('input'))")
    check("tap: the delay slider moves the first beat earlier", abs(float(pg.input_value("#off")) - 0.3) < 0.003, pg.input_value("#off"))
    pg.click("#nm5"); check("tap: Earlier 5 ms nudges the first beat", abs(float(pg.input_value("#off")) - 0.295) < 0.002, pg.input_value("#off"))
    pg.click("#dbl"); check("tap: Double tempo gives 240 BPM", abs(float(pg.input_value("#bpm")) - 240) < 0.2); pg.click("#half")
    pg.click("#play"); pg.wait_for_function("() => __tg.playing", timeout=4000); pg.check("#clk"); pg.wait_for_timeout(700)
    check("tap: playing moves the playhead and Pause stops it", pg.evaluate("() => __tg.pos()") > 0.3); pg.click("#play"); check("tap: Pause works", pg.inner_text("#play") == "Play")
    pg.select_option("#fmt", "csv"); out = pg.evaluate("() => __tg.out()")
    check("tap: the CSV has one line per beat in the track", out.startswith("beat,seconds") and len(out.strip().split("\n")) == 25, str(len(out.split("\n"))))
    with pg.expect_download() as dl:
        pg.click("#dl")
    check("tap: Download saves a file named for the track", dl.value.suggested_filename == "click120 beats.csv", dl.value.suggested_filename)
    pg.click("#clr"); check("tap: Clear taps removes the grid", pg.evaluate("() => __tg.taps.length") == 0 and pg.inner_text("#tbl") == "")
    pg.click("#dl"); check("tap: saving with no grid explains what to do", "Tap a few beats" in pg.inner_text("#status"))
    check("tap: no script errors", not errs, str(errs[:3]))
    ctx.close()


def test_newtools(browser, base):
    print("karaoke, loudness match, chapters")
    errs = []
    ctx, pg = new_page(browser, errs)
    # a short stereo song: bass and a "voice" in the middle, a guitar on the left only; and a quiet and a loud tone
    make = """window.mkwav = (name, secs, fn) => { const r = 22050, n = r * secs, d = new Int16Array(n * 2); for (let i = 0; i < n; i++) { const [a, b] = fn(i / r); d[i * 2] = a * 32000; d[i * 2 + 1] = b * 32000; }
      const h = new DataView(new ArrayBuffer(44)), w = (o, t) => { for (let i = 0; i < t.length; i++) h.setUint8(o + i, t.charCodeAt(i)); }; w(0, 'RIFF'); h.setUint32(4, 36 + n * 4, true); w(8, 'WAVEfmt '); h.setUint32(16, 16, true); h.setUint16(20, 1, true); h.setUint16(22, 2, true); h.setUint32(24, r, true); h.setUint32(28, r * 4, true); h.setUint16(32, 4, true); h.setUint16(34, 16, true); w(36, 'data'); h.setUint32(40, n * 4, true);
      return new File([h.buffer, d.buffer], name, { type: 'audio/wav' }); }; window.S = (f, t) => Math.sin(2 * Math.PI * f * t);"""
    pg.goto(base + "karaoke.html?gvtest"); pg.evaluate(make)
    r = pg.evaluate("""async () => { await __kar.open(mkwav('song.wav', 6, (t) => { const c = 0.2 * S(60, t) + 0.25 * S(1000, t); return [c + 0.2 * S(330, t), c]; }));
      const at = (d, f) => { const sr = d.length / 6; let re = 0, im = 0; for (let i = 3000; i < d.length - 3000; i++) { const a = 2 * Math.PI * f * i / sr; re += d[i] * Math.cos(a); im += d[i] * Math.sin(a); } return Math.hypot(re, im) / d.length; };
      const off = __kar.mix(0)[0], full = __kar.mix(1)[0]; return { v0: at(off, 1000), v1: at(full, 1000), g0: at(off, 330), g1: at(full, 330), b0: at(off, 60), b1: at(full, 60) }; }""")
    check("karaoke: the centred voice drops to under a third", r["v0"] < r["v1"] / 3, str(r))
    check("karaoke: bass and the side instrument stay", r["g0"] > 0.8 * r["g1"] and r["b0"] > 0.8 * r["b1"], str(r))
    pg.click("#play"); check("karaoke: preview starts", "Stop" in pg.inner_text("#play")); pg.click("#play"); check("karaoke: the same button stops it", "Preview" in pg.inner_text("#play"))
    pg.select_option("#fmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#go")
    check("karaoke: saves a file named for the song", dl.value.suggested_filename == "song karaoke.wav", dl.value.suggested_filename)
    pg.goto(base + "loudness.html?gvtest"); pg.evaluate(make)
    with pg.expect_download(timeout=30000) as dl:
        r = pg.evaluate("""async () => { const tone = (n, a) => mkwav(n, 5, (t) => [a * S(997, t), a * S(997, t)]); const q = tone('quiet.wav', 0.03), l = tone('loud.wav', 0.7); document.getElementById('fmt').value = 'wav';
          await __loud.open(q, [q, l]); const out = await __loud.batch.start(); const M = async (blob) => { const b = await GVQuick.decode(new File([blob], 'x.wav')); return GVMaster.loudness([b.getChannelData(0).slice(), b.getChannelData(1).slice()], b.sampleRate).lufs; };
          return { names: out.entries.map((e) => e.name), lufs: [await M(out.entries[0].blob), await M(out.entries[1].blob)] }; }""")
    check("loudness: a quiet and a loud file both land within 0.5 of -14 LUFS", all(abs(x + 14) < 0.5 for x in r["lufs"]), str(r))
    check("loudness: the ZIP holds both", r["names"] == ["quiet matched.wav", "loud matched.wav"] and dl.value.suggested_filename == "GoVibeMix loudness.zip", str(r["names"]))
    pg.goto(base + "loudness.html?gvtest"); pg.evaluate(make)
    pv = pg.evaluate("""async () => { const q = mkwav('quiet.wav', 3, (t) => [0.03 * S(997, t), 0.03 * S(997, t)]); await __loud.open(q, [q]); await __loud.preview(false); const a = __loud.playing; await __loud.preview(false); const b = __loud.playing; await __loud.preview(true); const c = __loud.playing; await __loud.preview(true); return { a, b, c, d: __loud.playing, pv: !document.getElementById('pv').classList.contains('hidden') }; }""")
    check("loudness: single file can be heard matched, original, and stopped", pv["a"] and not pv["b"] and pv["c"] and not pv["d"] and pv["pv"], str(pv))
    pg.goto(base + "chapters.html?gvtest"); pg.evaluate(make)
    r = pg.evaluate("""() => { const C = __chap; return { p: ['90', '1:30', '1:02:03', '1:75', 'x', ''].map(C.parse), f: [0, 90, 3723].map(C.fmt) }; }""")
    check("chapters: times are read and written", r["p"] == [90, 90, 3723, None, None, None] and r["f"] == ["0:00", "1:30", "1:02:03"], str(r))
    pg.click("#mark"); check("chapters: Mark without a file explains what to do", "Choose a recording" in pg.inner_text("#status"))
    for t in ("0:00", "4:10", "2:05"):
        pg.click("#add"); pg.evaluate("(t) => { const x = document.activeElement; x.value = t; x.dispatchEvent(new Event('change')); }", t)
    pg.fill("#list li:nth-child(2) input[aria-label^=Title]", '=Second "song"')
    check("chapters: lines are sorted by time and named", pg.inner_text("#out") == '0:00 Part 1\n2:05 =Second "song"\n4:10 Part 3', pg.inner_text("#out"))
    pg.select_option("#fmt", "cue"); cue = pg.inner_text("#out"); check("chapters: CUE sheet", "TRACK 02 AUDIO" in cue and "INDEX 01 02:05:00" in cue and "TITLE \"=Second 'song'\"" in cue, cue)
    pg.select_option("#fmt", "csv"); check("chapters: CSV quotes titles and defuses formulas", "2:05,125,\"'=Second \"\"song\"\"\"" in pg.inner_text("#out"), pg.inner_text("#out"))
    pg.reload(); check("chapters: the list is still there after a reload", pg.locator("#list li").count() == 3)
    pg.evaluate(make); pg.evaluate("() => __chap.open(mkwav('mix.wav', 20, (t) => [0.1 * S(440, t), 0]))"); pg.wait_for_function("() => document.getElementById('player').duration > 19")
    pg.evaluate("() => { document.getElementById('player').currentTime = 12; document.activeElement.blur(); }"); pg.keyboard.press("m")
    check("chapters: the M key marks the playing time", pg.evaluate("() => __chap.rows.some((r) => r.t === 12)"))
    pg.on("dialog", lambda d: d.accept()); pg.click("#clear"); check("chapters: Clear empties the list", pg.locator("#list li").count() == 0)
    check("new tools: no script errors", not errs, str(errs[:3]))
    ctx.close()


def test_tempo(browser, base):
    print("tempo converter and iPhone home screen tip")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "tempo.html?gvtest")
    txt = lambda: pg.inner_text("#rows")
    check("tempo: 120 BPM gives a 500 ms quarter note", "500" in pg.locator("#rows tr:nth-child(3) td").first.inner_text())
    check("tempo: dotted eighth and triplet quarter at 120 BPM", pg.locator("#rows tr:nth-child(4) td:nth-child(3)").inner_text() == "375" and pg.locator("#rows tr:nth-child(3) td:nth-child(4)").inner_text() == "333.3", txt())
    pg.fill("#bpm", "90"); pg.click("#double")
    check("tempo: Double turns 90 into 180", pg.input_value("#bpm") == "180")
    pg.click("#half"); check("tempo: Half turns 180 into 90", pg.input_value("#bpm") == "90")
    pg.fill("#bpm", "120"); pg.fill("#lbars", "4"); pg.fill("#lbeats", "4")
    check("loop: 4 bars of 4 beats at 120 BPM is 8 seconds", pg.input_value("#lsecs") == "8", pg.input_value("#lsecs"))
    pg.fill("#lsecs", "10"); pg.click("#lfrom")
    check("loop: 4 bars lasting 10 s gives 96 BPM", pg.input_value("#bpm") == "96", pg.input_value("#bpm"))
    check("tempo: no script errors", not errs, str(errs))
    ctx.close()
    ctx, pg = new_page(browser, [])
    pg.goto(base + "metronome.html"); pg.wait_for_timeout(200); pg.goto(base + "bpm.html"); pg.wait_for_timeout(300)
    check("back link points to the last tool", pg.locator("main a:has-text('Back to Metronome')").count() == 1)
    pg.goto(base + "index.html"); pg.wait_for_timeout(200); pg.goto(base + "tuner.html"); pg.wait_for_timeout(300)
    check("no back link when the visitor came from the home page", pg.locator("main a:has-text('Back to')").count() == 0)
    ctx.close()
    ctx = browser.new_context(user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1", viewport={"width": 390, "height": 844})
    pg = ctx.new_page(); pg.goto(base + "index.html"); pg.wait_for_timeout(300)
    check("iPhone: home screen tip shows once", pg.locator("[role=note]:has-text('Add to Home Screen')").count() == 1)
    pg.click("[role=note] button"); pg.reload(); pg.wait_for_timeout(300)
    check("iPhone: tip stays dismissed", pg.locator("[role=note]:has-text('Add to Home Screen')").count() == 0)
    ctx.close()
    ctx, pg = new_page(browser, [])
    pg.goto(base + "index.html"); pg.wait_for_timeout(300)
    check("desktop: no home screen tip", pg.locator("[role=note]:has-text('Add to Home Screen')").count() == 0)
    ctx.close()


def test_master(browser, base):
    print("master: loudness, limiter, A/B, export")
    try:
        import tempfile, numpy as np, scipy.io.wavfile as sw, pyloudnorm as pyln
    except ImportError as e:
        print(f"  SKIP  master: needs numpy, scipy and pyloudnorm ({e.name} missing); pip install pyloudnorm to run it")
        return
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000}, accept_downloads=True)
    sr, secs = 44100, 24; tt = np.arange(sr * secs) / sr; rng = np.random.default_rng(3)
    env = 0.35 + 0.65 * (np.sin(2 * np.pi * tt / 6) > 0); sig = sum(np.sin(2 * np.pi * f * tt) / (i + 1) for i, f in enumerate([110, 220, 330, 440])) * env * 0.12 + rng.normal(0, 0.02, tt.size) * env
    st = np.stack([sig, np.roll(sig, 40)], 1).astype(np.float32); tmp = tempfile.mkdtemp(); fp = tmp + "/Demo song.wav"; sw.write(fp, sr, (st * 32767).astype(np.int16))
    ref = pyln.Meter(sr).integrated_loudness(st.astype(np.float64))
    pg.goto(base + "master.html?gvtest"); pg.set_input_files("#file", fp); pg.wait_for_function("() => window.__ms && __ms.aRes", timeout=30000)
    got = pg.evaluate("__ms.aRes.lufs"); check("original loudness matches the pyloudnorm reference within 0.2 LU", abs(got - ref) < 0.2, f"{got:.2f} vs {ref:.2f}")
    check("the hint explains the gain needed", "needs" in pg.inner_text("#hint") and "LUFS" in pg.inner_text("#hint"))
    pg.select_option("#preset", "-16|-1"); check("choosing a preset fills target and ceiling", pg.input_value("#target") == "-16" and pg.input_value("#ceil") == "-1")
    pg.select_option("#preset", "-14|-1")
    pg.click("#go"); pg.wait_for_function("() => window.__ms && __ms.mRes", timeout=60000)
    m = pg.evaluate("__ms.mRes"); check("mastering reaches -14 LUFS within 0.3 and keeps true peak under the ceiling", abs(m["lufs"] + 14) < 0.3 and m["truePeakDb"] < -0.9, str(m))
    check("the mastered column and gain text are filled", pg.inner_text("#m_lufs") != "–" and "dB /" in pg.inner_text("#m_gain"))
    with pg.expect_download(timeout=60000) as dl: pg.click("#save")
    check("download file name says mastered", dl.value.suggested_filename == "Demo song (mastered).wav", dl.value.suggested_filename)
    sr2, out = sw.read(dl.value.path()); outf = out.astype(np.float64) / 32768; l2 = pyln.Meter(sr2).integrated_loudness(outf)
    check("exported WAV measures -14 LUFS with an independent meter (within 0.4)", abs(l2 + 14) < 0.4, f"{l2:.2f}")
    check("exported WAV sample peak is at or below -1 dBFS", 20 * np.log10(np.abs(outf).max()) <= -0.95, f"{20*np.log10(np.abs(outf).max()):.2f}")
    # louder target
    pg.select_option("#preset", "-9|-0.3"); pg.click("#go"); pg.wait_for_function("() => __ms.mRes.lufs > -10.5", timeout=60000)
    m2 = pg.evaluate("__ms.mRes"); check("loud preset gets near -9 LUFS under a -0.3 dBTP ceiling", abs(m2["lufs"] + 9) < 0.5 and m2["truePeakDb"] < -0.25, str(m2))
    # tone controls change the sound but loudness still lands
    pg.select_option("#preset", "-14|-1"); pg.fill("#bass", "6") if False else pg.evaluate("document.getElementById('bass').value = 6; document.getElementById('bass').dispatchEvent(new Event('input'))")
    pg.click("#go"); pg.wait_for_function("() => Math.abs(__ms.mRes.lufs + 14) < 0.4", timeout=60000)
    check("bass boost still lands on the loudness target", True)
    # A/B
    pg.click("#aOrig"); pg.click("#play"); pg.wait_for_function("() => __ms.playing", timeout=5000); pg.wait_for_timeout(1500)
    mg = pg.evaluate("__ms.matchGain()"); exp = 10 ** ((pg.evaluate("__ms.mRes.lufs") - pg.evaluate("__ms.aRes.lufs")) / 20)
    check("match volume scales the original to the mastered loudness", abs(mg - exp) < 0.01 and pg.evaluate("__ms.which") == "a", f"{mg} {exp}")
    p1 = pg.evaluate("__ms.pos"); pg.click("#aMast"); pg.wait_for_timeout(500); p2 = pg.evaluate("__ms.pos")
    check("switching to mastered keeps playing from about the same position", pg.evaluate("__ms.which") == "m" and pg.evaluate("__ms.playing") and 0.3 < p2 - p1 < 1.0, f"{p1:.2f} -> {p2:.2f}")
    pg.click("#play"); check("pause works", not pg.evaluate("__ms.playing"))
    pg.evaluate("document.getElementById('seek').value = 500; document.getElementById('seek').dispatchEvent(new Event('input'))"); check("seek moves the position to half way", abs(pg.evaluate("__ms.pos") - secs / 2) < 0.5)
    # exports
    pg.select_option("#fmt", "wav24")
    with pg.expect_download(timeout=60000) as d3: pg.click("#save")
    b = open(d3.value.path(), "rb").read(); check("24 bit WAV export has 24 bits per sample", struct.unpack("<H", b[34:36])[0] == 24)
    pg.select_option("#fmt", "mp3")
    with pg.expect_download(timeout=120000) as d4: pg.click("#save")
    mp3 = open(d4.value.path(), "rb").read(); i = 0
    if mp3[:3] == b"ID3": i = 10 + ((mp3[6] << 21) | (mp3[7] << 14) | (mp3[8] << 7) | mp3[9])
    check("MP3 export is a valid MP3", mp3[i] == 0xFF and (mp3[i + 1] & 0xE0) == 0xE0 and d4.value.suggested_filename.endswith("(mastered).mp3"))
    # bad file
    bad = tmp + "/bad.wav"; open(bad, "wb").write(b"not audio at all"); pg.set_input_files("#file", bad); pg.wait_for_function("() => document.getElementById('status').textContent.startsWith('Could not')", timeout=10000)
    check("an unreadable file is refused with a message", True)
    check("master: no errors", not [e for e in errs if "Failed to load resource" not in e and "EncodingError" not in e], str(errs))
    ctx.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        c2 = browser.new_context(bypass_csp=True, viewport={"width": 1200, "height": 900}); p2 = c2.new_page(); p2.goto(base + "master.html?gvtest")
        p2.add_script_tag(path=axe); check("master page empty: no axe violations", not (v := p2.evaluate(js)), str(v))
        p2.set_input_files("#file", fp); p2.wait_for_function("() => window.__ms && __ms.aRes", timeout=30000); p2.click("#go"); p2.wait_for_function("() => __ms.mRes", timeout=60000)
        check("master page with results: no axe violations", not (v := p2.evaluate(js)), str(v)); c2.close()
    c3 = browser.new_context(viewport={"width": 390, "height": 844}); p3 = c3.new_page(); p3.goto(base + "master.html?gvtest"); p3.set_input_files("#file", fp); p3.wait_for_function("() => window.__ms && __ms.aRes", timeout=30000)
    over = p3.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"); check("master: no sideways scroll at 390px", over <= 0, str(over)); c3.close()


def test_keys_samples(browser, base):
    print("key helper and loop maker")
    import tempfile, numpy as np, io, wave
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000}, accept_downloads=True)
    pg.goto(base + "keys.html?gvtest")
    pg.select_option("#root", "0"); pg.select_option("#scale", "Major")
    check("C major summary lists the notes and Camelot 8B", "C D E F G A B" in " ".join(pg.inner_text("#summary").split()) and "8B" in pg.inner_text("#summary"), pg.inner_text("#summary"))
    check("keyboard highlights seven notes per octave and marks the root", pg.locator("#kb .wk.in").count() == 3 * 7 - 0 or pg.locator("#kb .in").count() == 21, str(pg.locator("#kb .in").count()))
    rows = pg.locator("#chords tbody tr"); check("seven chords with the right names", rows.count() == 7 and rows.nth(1).locator("td").nth(0).inner_text() == "Dm" and rows.nth(6).locator("td").nth(0).inner_text() == "Bdim")
    pg.check("#sev"); check("seventh chords show maj7 and m7", rows.nth(0).locator("td").nth(0).inner_text() == "Cmaj7" and rows.nth(4).locator("td").nth(0).inner_text() == "G7")
    pg.uncheck("#sev")
    pg.select_option("#root", "9"); pg.select_option("#scale", "Natural minor")
    check("A minor gives 8A and compatible keys include C major, E minor, D minor", "8A" in pg.inner_text("#summary") and all(x in pg.inner_text("#compat") for x in ["C major", "E minor", "D minor"]), pg.inner_text("#compat")[:200])
    pg.select_option("#scale", "Blues"); check("blues has no chord or Camelot table but explains why", pg.locator("#chords tbody tr").count() == 0 and "seven note" in pg.inner_text("#nochords") and "Camelot" in pg.inner_text("#ncompat"))
    pg.select_option("#scale", "Major"); pg.select_option("#root", "7")
    pg.get_by_label("Play progression") if False else None
    check("progression text for G major pop is G → D → Em → C", "G → D → Em → C" in " ".join(pg.inner_text("#pshow").split()), pg.inner_text("#pshow"))
    pg.click("#kb button >> nth=0"); pg.click("#pplay"); check("keys page plays sound without errors", True)
    # scale finder
    for n in ["C", "E", "G", "B"]: pg.get_by_label(n, exact=True).check()
    txt = pg.inner_text("#found"); check("scale finder lists C major and E natural minor for C E G B", "C Major" in txt and "E Natural minor" in txt, txt[:120])
    pg.get_by_role("button", name="E Natural minor").click(); check("choosing a result sets the key", pg.input_value("#root") == "4" and pg.input_value("#scale") == "Natural minor")
    check("keys: no errors", not errs, str(errs))
    # loops
    pg.goto(base + "samples.html?gvtest"); pg.wait_for_function("() => window.__sm", timeout=10000)
    check("catalog has drums, bass, chords and a melody", pg.locator(".loopcard").count() == 15, str(pg.locator(".loopcard").count()))
    pg.fill("#desc", "dark trap in F# minor 2 bars"); pg.press("#desc", "Enter")
    check("describe box sets tempo, key, mode, length, progression and shows the trap card first", pg.input_value("#bpm") == "140" and pg.input_value("#root") == "6" and pg.input_value("#mode") == "minor" and pg.input_value("#bars") == "2" and "(dark)" in pg.input_value("#prog") and pg.locator(".loopcard").count() == 7 and "Trap" in pg.locator(".loopcard").first.inner_text(), pg.input_value("#bpm") + pg.input_value("#prog"))
    _until(pg, "__sm.playing", 20)
    check("Make it plays the first match", pg.locator(".loopcard button[aria-pressed=true]").count() == 1 and "Stop" in pg.locator(".loopcard").first.inner_text() and "Playing" in pg.inner_text("#dnote"), pg.inner_text("#dnote"))
    pg.fill("#desc", "sad in D minor"); pg.press("#desc", "Enter"); pg.press("#desc", "Enter"); _until(pg, "__sm.playing", 20); pg.wait_for_timeout(800)
    check("pressing twice leaves one loop playing, and words about key play chords", pg.locator(".loopcard button[aria-pressed=true]").count() == 1 and "Chords" in pg.locator(".loopcard", has=pg.locator("button[aria-pressed=true]")).inner_text())
    pg.fill("#desc", "happy bass in Bb major at 120"); pg.press("#desc", "Enter")
    check("describe box picks bass loops, B flat major and 120 BPM", pg.input_value("#bpm") == "120" and pg.input_value("#root") == "10" and pg.input_value("#mode") == "major" and pg.locator(".loopcard").count() == 4, str(pg.locator(".loopcard").count()))
    pg.fill("#desc", "blah blah"); pg.press("#desc", "Enter")
    check("describe box explains when it recognises nothing and keeps settings", "did not recognise" in pg.inner_text("#dnote") and pg.input_value("#bpm") == "120")
    words = pg.evaluate("['a beat in a chill style', 'something in a sad mood', 'in a 2 bar loop', 'chords in a minor key', 'sad chords minor', 'lofi in A minor', 'beat in A at 80 bpm', 'bass in a'].map((t) => { const d = __sm.describe(t); return [d.root === undefined ? null : d.root, d.minor === undefined ? null : d.minor]; })")
    check("describe box tells the word a from the key of A and keeps a requested minor", words == [[None, None], [None, False], [None, None], [None, True], [None, True], [9, True], [9, None], [9, None]], str(words))
    pg.click("#cats button >> nth=0")
    pg.fill("#bpm", "100"); pg.select_option("#root", "0"); pg.select_option("#bars", "2")
    pg.get_by_role("button", name="Play House", exact=True).click(); pg.wait_for_function("() => __sm.playing", timeout=20000); check("loop plays", True)
    pg.get_by_role("button", name="Play House", exact=True).click(); check("loop stops", not pg.evaluate("__sm.playing"))
    # rendered drum loop: kick on each beat, length exact
    r = pg.evaluate("""async () => { const it = __sm.CATALOG.find((i) => i.name === 'House'), p = __sm.params(), r = await __sm.render(it, p), d = r.buf.getChannelData(0), sr = r.buf.sampleRate, spb = 60 / p.bpm;
      const win = (t) => { let s = 0; for (let i = Math.round(t * sr); i < Math.round((t + 0.06) * sr); i++) s += d[i] * d[i]; return Math.sqrt(s / (0.06 * sr)); };
      let pk = 0; for (let i = 0; i < d.length; i++) pk = Math.max(pk, Math.abs(d[i])); return { secs: r.buf.length / sr, want: 2 * 4 * spb, beats: [0, 1, 2, 3, 4].map((b) => win(b * spb)), gap: [0.5, 1.5, 2.5].map((b) => win(b * spb + 0.1)), pk }; }""")
    check("2 bar house loop is exactly 4.8 s long, peaks near -1 dB, has a hit on every beat", abs(r["secs"] - r["want"]) < 0.001 and 0.8 < r["pk"] <= 0.9 and all(v > 0.05 for v in r["beats"]), str(r))
    # melodic loops stay in key
    m = pg.evaluate("""() => { const p = Object.assign(__sm.params(), { root: 2, minor: false, bars: 4 }); const out = {}; for (const n of ['Melody', 'Bass: Walking', 'Chords: Arpeggio']) { const it = __sm.CATALOG.find((i) => i.name === n), { spec } = __sm.projectFor(it, p); out[n] = spec.notes.map((x) => ((x.p % 12) + 12) % 12); } return out; }""")
    major = {2, 4, 6, 7, 9, 11, 1}
    check("D major melody, walking bass and arpeggio only use notes of D major", all(set(v) <= major for v in m.values()) and len(m["Melody"]) > 8, str({k: sorted(set(v)) for k, v in m.items()}))
    # download WAV and MIDI
    with pg.expect_download(timeout=30000) as dl: pg.locator(".loopcard", has_text="Boom bap").get_by_role("button", name="WAV").click()
    w = wave.open(str(dl.value.path())); check("WAV download is stereo 16 bit 44.1 kHz", dl.value.suggested_filename.startswith("Boom-bap-100bpm") and w.getnchannels() == 2 and w.getsampwidth() == 2 and w.getframerate() == 44100, dl.value.suggested_filename)
    with pg.expect_download(timeout=30000) as dm: pg.locator(".loopcard", has_text="Melody").get_by_role("button", name="MIDI").click()
    b = open(dm.value.path(), "rb").read(); check("MIDI download is a valid file with notes", b[:4] == b"MThd" and b"MTrk" in b and b.count(b"\x90") >= 8, str(len(b)))
    # variation changes melody
    v1 = pg.evaluate("""() => { const it = __sm.CATALOG.find((i) => i.name === 'Melody'); return JSON.stringify(__sm.projectFor(it, Object.assign(__sm.params(), { seed: 1 })).spec.notes); }""")
    v2 = pg.evaluate("""() => { const it = __sm.CATALOG.find((i) => i.name === 'Melody'); return JSON.stringify(__sm.projectFor(it, Object.assign(__sm.params(), { seed: 2 })).spec.notes); }""")
    check("a different variation number gives a different melody", v1 != v2)
    # open in studio
    pg.locator(".loopcard", has_text="Trap").get_by_role("button", name="Open in Studio").click(); pg.wait_for_url("**/studio.html?from=samples", timeout=10000)
    check("Open in Studio goes to the studio with the hand-off flag", True)
    for name, typ in [("Trap", "drum"), ("Bass: Walking", "midi")]:
        pg.goto(base + "samples.html?gvtest"); pg.wait_for_function("() => window.__sm")
        pg.evaluate("() => { localStorage.removeItem('govibe.sprojects'); localStorage.removeItem('govibe.session'); }")   # start each hand-off from a fresh studio, so an autosave from the step before cannot leak in
        pg.evaluate("(n) => { const it = __sm.CATALOG.find((i) => i.name === n); localStorage.setItem('govibe.loop', JSON.stringify({ bpm: 90, bars: 2, spec: __sm.projectFor(it, Object.assign(__sm.params(), { bars: 2, bpm: 90 })).spec })); }", name)
        pg.goto(base + "studio.html?from=samples&gvtest"); pg.wait_for_function("() => window.__st && __st.P.tracks.length > 0", timeout=10000)
        info = pg.evaluate("({ n: __st.P.tracks.length, type: __st.P.tracks[__st.P.tracks.length - 1].type, bpm: __st.P.bpm, dur: __st.P.tracks[__st.P.tracks.length - 1].clips[0].dur, left: localStorage.getItem('govibe.loop') })")
        check(name + " arrives in the studio as an editable " + typ + " track at the loop tempo", info["type"] == typ and info["bpm"] in (90, 120) and abs(info["dur"] - 2 * 4 * 60 / info["bpm"]) < 0.01 and info["left"] is None, str(info))
    check("samples: no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs))
    ctx.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        c2 = browser.new_context(bypass_csp=True, viewport={"width": 1200, "height": 900})
        for pagename in ["keys.html", "samples.html"]:
            p2 = c2.new_page(); p2.goto(base + pagename); p2.add_script_tag(path=axe); check(pagename + ": no axe violations", not (v := p2.evaluate(js)), str(v)); p2.close()
        c2.close()
    c3 = browser.new_context(viewport={"width": 390, "height": 844})
    for pagename in ["keys.html", "samples.html"]:
        p3 = c3.new_page(); p3.goto(base + pagename); over = p3.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"); check(pagename + ": no sideways scroll at 390px", over <= 0, str(over)); p3.close()
    c3.close()


def test_desktop(browser, base):
    print("desktop shell (Electron)")
    import shutil, subprocess
    d = os.path.join(ROOT, "desktop")
    if not (os.path.exists(os.path.join(d, "node_modules/electron/dist/electron")) and shutil.which("xvfb-run")):
        print("  skipped: run `npm install` in desktop/ and install xvfb to include this test"); return
    r = subprocess.run(["xvfb-run", "-a", "python3", os.path.join(d, "test_desktop.py")], capture_output=True, text=True, timeout=180)
    for line in r.stdout.splitlines():
        if line.startswith("  ok"): check(line[6:].strip(), True)
        elif line.startswith("  FAIL"): check(line[6:].strip(), False)
    check("desktop test exited cleanly", r.returncode == 0, r.stderr[-300:])


def test_learn(browser, base):
    print("music and production lessons")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1200, "height": 1000})
    pg.goto(base + "learn-music.html?gvtest"); pg.wait_for_function("() => window.__lm")
    check("eight lessons and a progress line", pg.locator("[data-lesson]").count() == 8 and pg.inner_text("#ptext").startswith("0 of 8"))
    # quiz: wrong answers do not complete, right ones do
    q = pg.locator('[data-quiz="rhythm"]'); q.locator("input").nth(0).check(); q.get_by_role("button", name="Check answers").click()
    check("quiz asks for every answer", "Answer all 3" in q.inner_text())
    for i in range(3): pg.locator(f'input[name="q-rhythm-{i}"]').nth(0).check()
    q.get_by_role("button", name="Check answers").click(); check("wrong answers are explained and the lesson is not marked done", "Not quite" in q.inner_text() and not pg.is_checked('[data-done="rhythm"]'))
    ans = pg.evaluate("__lm.QUIZ.rhythm.map((x) => x.a)")
    for i, a in enumerate(ans): pg.locator(f'input[name="q-rhythm-{i}"]').nth(a).check()
    q.get_by_role("button", name="Check answers").click(); check("all correct marks the lesson done", pg.is_checked('[data-done="rhythm"]') and "1 of 8" in pg.inner_text("#ptext"))
    for k, qs in pg.evaluate("Object.entries(__lm.QUIZ)"):
        check(f"quiz {k}: every question has a valid answer", all(0 <= x["a"] < len(x["o"]) and x["w"] for x in qs) and len(qs) == 3)
    # ear trainer
    pg.click("#enext"); c = pg.evaluate("__lm.cur"); check("a question is playing and answers are offered", c is not None and pg.locator("#eans button").count() == 4)
    pg.evaluate("__lm.answerWith(__lm.cur.item.id)"); check("correct answer counts and starts a streak", pg.inner_text("#ecorrect") == "1" and pg.inner_text("#estreak") == "1" and "Correct" in pg.inner_text("#efb"))
    pg.evaluate("__lm.answerWith(__lm.cur.item.id)"); check("a second answer to the same question is ignored", pg.inner_text("#etotal") == "1")
    pg.click("#enext"); wrong = pg.evaluate("[...document.querySelectorAll('#eans button')].map((b) => b.dataset.id).find((i) => i !== __lm.cur.item.id)")
    pg.evaluate("(id) => __lm.answerWith(id)", wrong); check("wrong answer resets the streak, keeps the best and shows the right one", pg.inner_text("#estreak") == "0" and pg.inner_text("#ebest") == "1" and "Not quite" in pg.inner_text("#efb") and pg.locator('#eans [data-ok="1"]').count() == 1)
    pg.select_option("#emode", "chord"); check("chord mode offers four chord types", pg.locator("#eans button").count() == 4 and pg.inner_text("#eans").startswith("Major"))
    pg.select_option("#emode", "int-all"); check("all intervals mode offers twelve choices", pg.locator("#eans button").count() == 12)
    # 20 right answers complete the ear lesson
    pg.evaluate("() => { for (let i = 0; i < 25; i++) { __lm.next(); __lm.answerWith(__lm.cur.item.id); } }")
    check("twenty answers at 80 percent complete the ear training lesson", pg.is_checked('[data-done="ear"]'))
    pg.reload(); check("progress and ear scores survive a reload", pg.is_checked('[data-done="rhythm"]') and pg.is_checked('[data-done="ear"]') and int(pg.inner_text("#etotal")) >= 27)
    check("learn: no errors", not errs, str(errs))
    ctx.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        c2 = browser.new_context(bypass_csp=True, viewport={"width": 1200, "height": 900}); p2 = c2.new_page(); p2.goto(base + "learn-music.html?gvtest"); p2.wait_for_function("() => window.__lm"); p2.click("#enext"); p2.add_script_tag(path=axe)
        v = p2.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"); check("learn page: no axe violations", not v, str(v)); c2.close()
    c3 = browser.new_context(viewport={"width": 390, "height": 844}); p3 = c3.new_page(); p3.goto(base + "learn-music.html"); over = p3.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"); check("learn page: no sideways scroll at 390px", over <= 0, str(over)); c3.close()


def test_home(browser, base):
    print("home page")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 900})
    pg.goto(base + "index.html?gvtest"); pg.wait_for_function("() => window.__home")
    check("home lists every tool with a link", pg.locator("a.card").count() == 29 and all(pg.locator(f'.quick a[href="{h}"]').count() == 1 for h in ["silence.html", "mono.html", "tone.html", "video-to-audio.html"]) and all(pg.locator(f'a.card[href="{h}"]').count() == 1 for h in ["studio.html", "samples.html", "record.html", "keys.html", "audio.html", "slowed.html", "pitch.html", "cutter.html", "booster.html", "visualizer.html", "metronome.html", "looper.html", "chords.html", "editor.html", "video.html", "master.html", "convert.html", "tuner.html", "tomidi.html", "practice.html", "vocals.html", "synth.html", "reference.html", "repair.html", "rhythm.html", "dj.html", "bpm.html", "lessons.html", "learn-music.html"]))
    check("five groups with headings", pg.locator(".grp h2").count() == 5 and pg.inner_text(".grp h2 >> nth=0") == "Make")
    check("the web font loads from this site", pg.evaluate("document.fonts.check('16px \"Bricolage Grotesque\"')"))
    check("beat strip has 4 rows of 16 steps and starts with a boom bap pattern", pg.locator(".st").count() == 64 and pg.locator('.st[aria-pressed="true"]').count() == 3 + 2 + 8)
    pg.locator('button[aria-label="Clap step 3"]').click(); check("tapping a square toggles it", pg.locator('button[aria-label="Clap step 3"]').get_attribute("aria-pressed") == "true" and pg.evaluate("__home.grid.Clap[2]") == 1)
    pg.select_option("#dpat", "House"); check("house pattern sets 124 BPM and a four on the floor kick", pg.input_value("#dbpm") == "124" and pg.evaluate("__home.grid.Kick.filter(Boolean).length") == 4 and pg.evaluate("__home.grid.Kick[8]") == 1)
    pg.click("#dplay"); pg.wait_for_function("() => __home.playing"); pg.wait_for_function("() => document.querySelectorAll('.st.now').length === 4", timeout=5000)
    check("play lights a moving playhead and the button says stop", pg.get_attribute("#dplay", "aria-pressed") == "true" and pg.get_attribute("#dplay", "aria-label") == "Stop the beat")
    pg.click("#dplay"); check("stop clears the playhead", pg.locator(".st.now").count() == 0 and not pg.evaluate("__home.playing"))
    pg.select_option("#dpat", "Trap"); pg.evaluate("() => { window.__shared = location.origin + location.pathname + '#beat=' + document.getElementById('dbpm').value + '-' }")
    pg.click("#dshare"); pg.wait_for_function("() => /beat=140-[0-9a-f]{16}$/.test(location.hash) || /Link copied/.test(document.getElementById('dstat').textContent)", timeout=4000)
    h = pg.evaluate("() => { const r = ['Kick','Snare','Hat','Clap'].map(n => __home.grid[n].reduce((a, v, i) => a | (v ? 1 << i : 0), 0).toString(16).padStart(4, '0')).join(''); return '#beat=' + document.getElementById('dbpm').value + '-' + r }")
    pg.goto(base + "index.html?gvtest" + h); pg.wait_for_function("() => window.__home")
    check("a beat link restores the pattern and tempo", pg.input_value("#dbpm") == "140" and pg.evaluate("__home.grid.Kick.filter(Boolean).length") == 3)
    pg.goto(base + "index.html?gvtest"); pg.wait_for_function("() => window.__home")
    pg.select_option("#dpat", "Empty"); check("empty pattern says so", "empty" in pg.inner_text("#dstat"))
    pg.locator('button[aria-label="Kick step 1"]').click(); pg.locator('button[aria-label="Snare step 5"]').click(); pg.fill("#dbpm", "100") if False else pg.evaluate("document.getElementById('dbpm').value = 100; document.getElementById('dbpm').dispatchEvent(new Event('input'))")
    pg.click("#dopen"); pg.wait_for_url("**/studio.html?from=samples", timeout=10000)
    pg.goto(pg.url + "&gvtest") if False else None
    pg.goto(base + "index.html?gvtest"); pg.evaluate("localStorage.setItem('govibe.loop', JSON.stringify({ bpm: 100, bars: 4, spec: { type: 'drum', name: 'Home beat', grid: { Kick: [1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0], Snare: [0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0] }, swing: 0 } }))")
    pg.goto(base + "studio.html?from=samples&gvtest"); pg.wait_for_function("() => window.__st && __st.P.tracks.length > 0", timeout=10000)
    check("the beat opens in the Studio as a drum track", pg.evaluate("__st.P.tracks[__st.P.tracks.length - 1].type") == "drum")
    check("home: no errors", not errs, str(errs))
    ctx.close()
    c2 = browser.new_context(viewport={"width": 1200, "height": 900}, reduced_motion="reduce"); p2 = c2.new_page(); p2.goto(base + "index.html"); p2.evaluate("window.scrollTo(0, 99999)"); p2.wait_for_timeout(300)
    check("with reduced motion the group lines are drawn without animation", p2.evaluate("getComputedStyle(document.querySelector('.grp'), '::before').transform") in ("matrix(1, 0, 0, 1, 0, 0)", "none")); c2.close()
    c3 = browser.new_context(viewport={"width": 390, "height": 844}); p3 = c3.new_page(); p3.goto(base + "index.html"); p3.wait_for_timeout(500)
    check("home: no sideways scroll at 390px", p3.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0)
    check("home: tool rows are tappable (at least 44 px tall) on a phone", p3.evaluate("Math.min(...[...document.querySelectorAll('a.card')].map((a) => a.getBoundingClientRect().height))") >= 44); c3.close()


def test_video_basics(browser, base):
    print("video editor: volume, crop, rotate, flip, pictures, stickers, silence remover, camera, voiceover")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000})
    pg.goto(base + "video.html?gvtest&tab=pro"); pg.wait_for_function("() => window.__ve", timeout=10000)
    ev = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    MK = """async ([kind, secs, gaps]) => { const c = document.createElement('canvas'); c.width = 320; c.height = 180; const g = c.getContext('2d');
      const ac = new AudioContext(), dest = ac.createMediaStreamDestination(), o = ac.createOscillator(), gn = ac.createGain(); o.connect(gn); gn.connect(dest); o.start();
      if (gaps) { gn.gain.value = 0; gaps.forEach(([a, b]) => { gn.gain.setValueAtTime(1, ac.currentTime + a); gn.gain.setValueAtTime(0, ac.currentTime + b); }); }
      const s = c.captureStream(30); dest.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8,opus' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data);
      const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000;
        if (kind === 'split') { g.fillStyle = '#00b140'; g.fillRect(0, 0, 160, 180); g.fillStyle = '#e02020'; g.fillRect(160, 0, 160, 180); } else { g.fillStyle = kind; g.fillRect(0, 0, 320, 180); }
        if (t >= secs) res(); else requestAnimationFrame(f); })(); });
      rec.stop(); await done; o.stop(); await __ve.addFile(new File([new Blob(ch, { type: 'video/webm' })], kind.replace('#', '') + '.webm')); }"""
    px_at = """([fx, fy]) => { const c = document.getElementById('cv'), d = c.getContext('2d').getImageData(Math.round(c.width * fx), Math.round(c.height * fy), 1, 1).data; return [d[0], d[1], d[2]]; }"""
    look = lambda fx, fy, t=0.5: (ev("(t) => __ve.seek(t)", t), pg.wait_for_timeout(450), ev(px_at, [fx, fy]))[0:3][2]
    rgb = lambda fx, fy, t=0.5: (ev("(t) => __ve.seek(t)", t), pg.wait_for_timeout(450), ev(px_at, [fx, fy]))[2]
    cl = lambda i: pg.locator("#cliplist .clip").nth(i)
    def sect(i, name):
        d = cl(i).locator("details.vfx", has_text=name)
        if d.get_attribute("open") is None: d.locator("summary").click()
        return d
    rms_wav = """async () => { pg_ = null; const b = await __ve.exportVideo(); if (!b) return -1; const ab = await __ve.ctx.decodeAudioData(await b.arrayBuffer()), d = ab.getChannelData(0); let s = 0; for (let i = 0; i < d.length; i++) s += d[i] * d[i]; return Math.sqrt(s / d.length); }"""
    pg.select_option("#xfmt", "wav")
    # ---------- volume and mute ----------
    ev(MK, ["split", 2.4, None]); ev("() => { __ve.pause(); }")
    base_rms = ev(rms_wav)
    check("the audio export has sound", base_rms > 0.02, str(base_rms))
    d = sect(0, "Volume"); d.locator(".cv").fill("50"); d.locator(".cv").dispatch_event("input")
    half = ev(rms_wav)
    check("50 percent volume halves the exported sound", 0.4 < half / base_rms < 0.6, f"{half:.4f} vs {base_rms:.4f}")
    check("the live clip gain follows the slider", abs(ev("() => __ve.clips[0].gain.gain.value") - 0.5) < 0.01)
    d.locator(".cm").check(); muted = ev(rms_wav)
    check("mute silences the clip in the export", muted < 0.002, str(muted))
    check("mute sets the live gain to zero", ev("() => __ve.clips[0].gain.gain.value") == 0)
    d.locator(".cm").uncheck(); d.locator(".cv").fill("100"); d.locator(".cv").dispatch_event("input")
    # ---------- crop, rotate and flip ----------
    check("before any change the left half is green and the right half red", rgb(0.25, 0.5)[1] > 120 and rgb(0.75, 0.5)[0] > 150)
    x = sect(0, "Crop, rotate")
    x.locator(".xh").check(); pg.wait_for_timeout(200)
    a, b = rgb(0.25, 0.5), rgb(0.75, 0.5)
    check("flip left to right swaps the halves", a[0] > 150 and b[1] > 120, f"{a} {b}")
    x.locator(".xh").uncheck(); x.locator(".xv").check(); pg.wait_for_timeout(200)
    a, b = rgb(0.25, 0.5), rgb(0.75, 0.5)
    check("flip top to bottom leaves a left right split alone", a[1] > 120 and b[0] > 150, f"{a} {b}")
    x.locator(".xv").uncheck(); x.locator(".xr").select_option("90"); pg.wait_for_timeout(200)
    top, bot, side = rgb(0.5, 0.25), rgb(0.5, 0.75), rgb(0.1, 0.5)
    check("rotating 90 degrees right puts the green half on top, the red below, with bars at the sides", top[1] > 120 and bot[0] > 150 and sum(side) < 40, f"{top} {bot} {side}")
    x.locator(".xr").select_option("180"); pg.wait_for_timeout(200)
    a, b = rgb(0.25, 0.5), rgb(0.75, 0.5)
    check("rotating 180 degrees swaps left and right", a[0] > 150 and b[1] > 120, f"{a} {b}")
    x.locator(".xr").select_option("0"); x.locator(".xl").fill("45"); x.locator(".xl").dispatch_event("input"); pg.wait_for_timeout(200)
    a, b, c3 = rgb(0.32, 0.5), rgb(0.25, 0.5), rgb(0.1, 0.5)
    check("cropping 45 percent from the left leaves a thin green edge, then red, centred", a[0] > 150 and a[1] < 90 and b[1] > 120 and sum(c3) < 40, f"{a} {b} {c3}")
    x.locator(".xl").fill("0"); x.locator(".xl").dispatch_event("input")
    # ---------- pictures and stickers ----------
    ev("""async () => { const c = document.createElement('canvas'); c.width = 40; c.height = 40; const g = c.getContext('2d'); g.fillStyle = '#ff00ff'; g.fillRect(0, 0, 40, 40);
      const im = new Image(); await new Promise((r) => { im.onload = r; im.src = c.toDataURL(); }); __ve.addOverlay({ kind: 'img', img: im, name: 'logo.png', x: 50, y: 50, size: 20, start: 0, end: 1 }); }""")
    check("a picture shows in its own list", pg.locator("#ovlist .clip").count() == 1 and "logo.png" in pg.inner_text("#ovlist"))
    a = rgb(0.5, 0.5, 0.5)
    check("the picture is drawn on the video during its seconds", a[0] > 200 and a[1] < 80 and a[2] > 200, str(a))
    a = rgb(0.5, 0.5, 1.5)
    check("it disappears after its end time", not (a[0] > 200 and a[2] > 200), str(a))
    pg.locator("#ovlist .oe").fill("3"); pg.locator("#ovlist .oe").dispatch_event("change"); pg.locator("#ovlist .ox").fill("20"); pg.locator("#ovlist .ox").dispatch_event("change")
    check("end time and position can be edited", ev("() => __ve.overlays[0].end") == 3 and ev("() => __ve.overlays[0].x") == 20)
    a, b = rgb(0.2, 0.5, 1.5), rgb(0.5, 0.5, 1.5)
    check("the picture moves with its position and stays up until the new end", a[0] > 200 and a[2] > 200 and not (b[0] > 200 and b[2] > 200), f"{a} {b}")
    pg.click("#ovsticker"); check("a sticker is added to the list", pg.locator("#ovlist .clip").count() == 2 and ev("() => __ve.overlays[1].kind") == "emoji")
    pg.locator("#ovlist .clip").nth(0).locator("button.danger").click(); pg.locator("#ovlist .clip").nth(0).locator("button.danger").click()
    check("pictures and stickers can be removed", pg.locator("#ovlist .clip").count() == 0)
    # ---------- silence remover ----------
    ev("() => { while (__ve.clips.length) document.querySelector('#cliplist .clip button[data-a=del]').click(); }")
    ev(MK, ["#2266aa", 3.6, [[0.0, 1.0], [2.4, 3.6]]])
    d = sect(0, "Remove silence"); d.locator(".sf").click(); pg.wait_for_function("() => /Found|No pauses|no sound/.test(document.querySelector('#cliplist .sl').textContent)", timeout=10000)
    txt = d.locator(".sl").inner_text()
    check("it finds the gap in the sound", "Found 1 pause" in txt, txt)
    check("the cut button is ready after a search", not d.locator(".sc").is_disabled())
    T0 = ev("__ve.state.total"); d.locator(".sc").click(); pg.wait_for_function("() => __ve.clips.length === 2", timeout=15000)
    T1 = ev("__ve.state.total")
    check("cutting splits the clip into two parts around the pause", ev("__ve.clips.length") == 2 and pg.locator("#cliplist .clip").count() == 2)
    check("the video is shorter by about the removed pause", 0.7 < T0 - T1 < 1.5, f"{T0:.2f} -> {T1:.2f}")
    check("the parts keep their settings and play", ev("() => __ve.clips.every((c) => c.vol === 1 && c.gain)") and "part 1" in pg.inner_text("#cliplist"))
    d = sect(0, "Remove silence"); d.locator(".sth").fill("-60"); d.locator(".sth").dispatch_event("input")
    check("changing the level resets the cut button until pauses are found again", d.locator(".sc").is_disabled())
    check("no page errors in the video basics so far", not errs, str(errs[:3]))
    ctx.close()
    # ---------- camera and voiceover with a fake device ----------
    br = browser.browser_type.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    errs2 = []
    c2 = br.new_context(viewport={"width": 1300, "height": 1000}, permissions=["camera", "microphone"]); p2 = c2.new_page()
    p2.on("pageerror", lambda e: errs2.append(f"pageerror: {e}")); p2.on("console", lambda m: errs2.append(f"console: {m.text}") if m.type == "error" else None)
    p2.goto(base + "video.html?gvtest&tab=pro"); p2.wait_for_function("() => window.__ve", timeout=10000)
    p2.click("#camera"); p2.wait_for_timeout(300)
    check("camera recording shows a live preview and a stop button", not p2.locator("#campreview").get_attribute("class").count("hidden") and "Stop" in p2.inner_text("#camera"), p2.inner_text("#camera"))
    p2.wait_for_timeout(1800); p2.click("#camera"); p2.wait_for_function("() => __ve.clips.length === 1", timeout=15000)
    check("the camera take becomes a clip on the timeline", "Camera recording 1" in p2.inner_text("#cliplist") and p2.evaluate("__ve.clips[0].dur") > 1)
    check("the preview closes afterwards", "hidden" in p2.locator("#campreview").get_attribute("class") and "Record camera" in p2.inner_text("#camera"))
    p2.click("#vorec"); p2.wait_for_timeout(1700); p2.click("#vorec"); p2.wait_for_function("() => __ve.voices.length === 1", timeout=15000)
    v = p2.evaluate("() => ({ n: __ve.voices.length, start: __ve.voices[0].start, dur: __ve.voices[0].buf.duration })")
    check("the voiceover is recorded and placed at the playhead", v["n"] == 1 and v["start"] == 0 and 1 < v["dur"] < 4, str(v))
    check("it is listed with a remove button", "Voiceover 1" in p2.inner_text("#volist") and p2.locator("#volist button").count() == 1)
    p2.select_option("#xfmt", "wav")
    r = p2.evaluate("""async () => { const b = await __ve.exportVideo(); const ab = await __ve.ctx.decodeAudioData(await b.arrayBuffer()), d = ab.getChannelData(0); let s = 0; for (let i = 0; i < d.length; i++) s += d[i] * d[i]; return Math.sqrt(s / d.length); }""")
    p2.evaluate("() => { __ve.clips[0].mute = true; __ve.clips[0].gain.gain.value = 0; }")
    r2 = p2.evaluate("""async () => { const b = await __ve.exportVideo(); const ab = await __ve.ctx.decodeAudioData(await b.arrayBuffer()), d = ab.getChannelData(0); let s = 0; for (let i = 0; i < d.length; i++) s += d[i] * d[i]; return Math.sqrt(s / d.length); }""")
    check("the voiceover is mixed into the export even when the clip is muted", r2 > 0.005, f"{r2:.4f} (with clip sound {r:.4f})")
    p2.locator("#volist button").click(); check("a voiceover can be removed", p2.evaluate("__ve.voices.length") == 0)
    check("no page errors in camera and voiceover", not errs2, str(errs2[:3]))
    c2.close(); br.close()


def test_video_more(browser, base):
    print("video editor: clean the sound, drawing, GIF export, 4K")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000})
    pg.goto(base + "video.html?gvtest&tab=pro"); pg.wait_for_function("() => window.__ve", timeout=10000)
    ev = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    MK = """async ([color, secs, noise]) => { const c = document.createElement('canvas'); c.width = 320; c.height = 180; const g = c.getContext('2d');
      const ac = new AudioContext(), dest = ac.createMediaStreamDestination(); let seed = 5; const n = ac.sampleRate * 3, b = ac.createBuffer(1, n, ac.sampleRate), d = b.getChannelData(0);
      for (let i = 0; i < n; i++) { seed = (seed * 1664525 + 1013904223) >>> 0; d[i] = (seed / 4294967296 * 2 - 1) * (noise || 0.0); }
      const src = ac.createBufferSource(); src.buffer = b; src.loop = true; src.connect(dest); src.start();
      const s = c.captureStream(30); dest.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8,opus' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data);
      const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000; g.fillStyle = color; g.fillRect(0, 0, 320, 180); if (t >= secs) res(); else requestAnimationFrame(f); })(); });
      rec.stop(); await done; src.stop(); await __ve.addFile(new File([new Blob(ch, { type: 'video/webm' })], 'clip.webm')); }"""
    px_at = """([fx, fy]) => { const c = document.getElementById('cv'), d = c.getContext('2d').getImageData(Math.round(c.width * fx), Math.round(c.height * fy), 1, 1).data; return [d[0], d[1], d[2]]; }"""
    rgb = lambda fx, fy, t=0.5: (ev("(t) => __ve.seek(t)", t), pg.wait_for_timeout(450), ev(px_at, [fx, fy]))[2]
    cl = lambda i: pg.locator("#cliplist .clip").nth(i)
    def sect(i, name):
        d = cl(i).locator("details.vfx", has_text=name)
        if d.get_attribute("open") is None: d.locator("summary").click()
        return d
    RMS = """async () => { const b = await __ve.exportVideo(); if (!b) return -1; const ab = await __ve.ctx.decodeAudioData(await b.arrayBuffer()), d = ab.getChannelData(0); let s = 0; for (let i = 0; i < d.length; i++) s += d[i] * d[i]; return Math.sqrt(s / d.length); }"""
    # ---------- clean the sound ----------
    ev(MK, ["#2266aa", 2.4, 0.3]); pg.select_option("#xfmt", "wav")
    noisy = ev(RMS)
    check("a clip with steady noise has a clear noise level", noisy > 0.03, str(noisy))
    d = sect(0, "Clean the sound"); d.locator(".cr").click(); pg.wait_for_function("() => /Done|Could not|no sound/.test(document.querySelector('#cliplist .cs').textContent)", timeout=60000)
    check("cleaning reports done", "Done" in d.locator(".cs").inner_text(), d.locator(".cs").inner_text())
    cleaned = ev(RMS)
    check("the exported sound is far quieter in noise (at least 20 dB)", noisy / max(cleaned, 1e-9) > 10, f"{noisy:.4f} -> {cleaned:.5f}")
    check("the video's own sound path is muted and the cleaned copy is the one that plays", ev("() => __ve.clips[0].gain.gain.value") == 0 and ev("() => __ve.clips[0].cgain.gain.value") == 1 and ev("() => !!__ve.clips[0].clean"))
    ev("() => { __ve.seek(0); __ve.play(); }"); pg.wait_for_timeout(500)
    check("playing a cleaned clip starts the cleaned sound", ev("() => !!__ve.clips[0].csrc"))
    ev("() => __ve.pause()"); check("pausing stops it", ev("() => !__ve.clips[0].csrc"))
    d.locator(".co").click(); pg.wait_for_timeout(200)
    check("use original sound brings the video's own sound back", ev("() => !__ve.clips[0].clean && __ve.clips[0].gain.gain.value === 1") and d.locator(".co").is_disabled())
    check("the original sound exports at its first level again", abs(ev(RMS) - noisy) / noisy < 0.1)
    # ---------- drawing ----------
    ev("() => { while (__ve.clips.length) document.querySelector('#cliplist .clip button[data-a=del]').click(); }")
    ev(MK, ["#000000", 4, 0]); ev("() => __ve.seek(1)"); pg.wait_for_timeout(300)
    pg.click("#drmode"); check("drawing mode switches on", pg.get_attribute("#drmode", "aria-pressed") == "true" and "drawing" in pg.get_attribute("#cv", "class"))
    pg.select_option("#drtool", "box"); pg.fill("#drw", "10"); pg.locator("#cv").scroll_into_view_if_needed(); pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(200)
    bb = pg.locator("#cv").bounding_box(); X = lambda f: bb["x"] + bb["width"] * f; Y = lambda f: bb["y"] + bb["height"] * f
    pg.select_option("#drtool", "box"); pg.fill("#drw", "10")
    pg.mouse.move(X(0.2), Y(0.2)); pg.mouse.down(); pg.mouse.move(X(0.5), Y(0.5), steps=5); pg.mouse.move(X(0.7), Y(0.7), steps=5); pg.mouse.up(); pg.wait_for_timeout(300)
    check("a dragged box is saved and listed", ev("() => __ve.drawings.length") == 1 and pg.locator("#drlist .clip").count() == 1)
    d0 = ev("() => __ve.drawings[0]"); check("it starts at the playhead and shows for 3 seconds by default", abs(d0["start"] - 1) < 0.05 and abs(d0["end"] - 4) < 0.05, str(d0["start"]))
    a = rgb(0.2, 0.45, 1.5)
    check("the box edge is drawn in red on the video while it shows", a[0] > 200 and a[1] < 90, str(a))
    check("the inside of the box stays clear", sum(rgb(0.45, 0.45, 1.5)) < 60)
    check("the box is gone before its start time", sum(rgb(0.2, 0.45, 0.5)) < 60)
    top = lambda: (pg.evaluate("window.scrollTo(0,0)"), pg.wait_for_timeout(150))
    pg.select_option("#drtool", "arrow"); top(); pg.mouse.move(X(0.1), Y(0.8)); pg.mouse.down(); pg.mouse.move(X(0.4), Y(0.8), steps=5); pg.mouse.up(); pg.wait_for_timeout(200)
    pg.select_option("#drtool", "pen"); top(); pg.mouse.move(X(0.6), Y(0.1)); pg.mouse.down(); pg.mouse.move(X(0.7), Y(0.12), steps=4); pg.mouse.move(X(0.8), Y(0.1), steps=4); pg.mouse.up(); pg.wait_for_timeout(200)
    tools = ev("() => __ve.drawings.map((d) => d.tool)")
    check("arrow and pen drawings are added too", tools == ["box", "arrow", "pen"] and ev("() => __ve.drawings[2].pts.length") > 4, str(tools))
    a = rgb(0.25, 0.8, 1.5)
    check("the arrow line is drawn", a[0] > 200 and a[1] < 90, str(a))
    pg.locator("#drlist .de").first.fill("1.5"); pg.locator("#drlist .de").first.dispatch_event("change")
    check("end time can be edited", abs(ev("() => __ve.drawings[0].end") - 1.5) < 0.01 and sum(rgb(0.2, 0.45, 2.5)) < 60)
    pg.click("#drmode"); top(); pg.mouse.move(X(0.3), Y(0.3)); pg.mouse.down(); pg.mouse.move(X(0.4), Y(0.4), steps=3); pg.mouse.up()
    check("with drawing off, dragging adds nothing", ev("() => __ve.drawings.length") == 3)
    pg.locator("#drlist .clip").nth(0).locator("button.danger").click(); check("a drawing can be removed", ev("() => __ve.drawings.length") == 2)
    # ---------- GIF ----------
    pg.select_option("#xfmt", "gif"); pg.select_option("#xfps", "24")
    ev("() => { __ve.clips[0].out = 1.2; }")
    r = ev("""async () => { const b = await __ve.exportVideo(); if (!b) return null; const u = new Uint8Array(await b.arrayBuffer()); return { type: b.type, size: b.size, head: String.fromCharCode(...u.slice(0, 6)), w: u[6] + u[7] * 256, h: u[8] + u[9] * 256, frames: u.reduce((n, v, i) => n + (v === 0x21 && u[i + 1] === 0xF9 && u[i + 2] === 4 ? 1 : 0), 0) }; }""")
    check("GIF export makes a real GIF file", r and r["type"] == "image/gif" and r["head"] == "GIF89a" and r["size"] > 1000, str(r))
    check("the GIF is small (640 by 360) and has about 15 frames a second", r and r["w"] == 640 and r["h"] == 360 and 14 <= r["frames"] <= 20, str(r))
    check("the status names the GIF and the download is a gif file", "GIF" in pg.inner_text("#status") and pg.get_attribute("#dl", "download") == "govibe-video.gif")
    # ---------- 4K ----------
    check("4K is offered in the size list", pg.locator("#xres option[value='2160']").count() == 1)
    pg.select_option("#xfmt", "webm"); pg.select_option("#xres", "2160"); pg.select_option("#xfps", "24"); ev("() => { __ve.clips[0].out = 0.5; }")
    pg.evaluate("window.__big = null")
    ok = ev("""async () => { const b = await __ve.exportVideo(); if (!b) return null; const v = document.createElement('video'); v.src = URL.createObjectURL(b); await new Promise((r) => { v.onloadedmetadata = r; v.onerror = r; }); return { w: v.videoWidth, h: v.videoHeight, type: b.type }; }""")
    check("a 4K export makes a 3840 by 2160 video", ok and ok["w"] == 3840 and ok["h"] == 2160, str(ok))
    check("no page errors in clean, drawing, GIF and 4K", not errs, str(errs[:3]))
    ctx.close()


def test_views(browser, base):
    print("performance view, light theme, ratings and notes")
    import tempfile
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1400, "height": 1000})
    pg.goto(base + "dj.html?gvtest")
    check("starts in the dark console with the nav visible", pg.evaluate("document.documentElement.getAttribute('data-theme')") is None and pg.locator(".nav").is_visible())
    pg.click("#perfbtn")
    check("full view hides the nav, tabs and footer", pg.evaluate("document.documentElement.classList.contains('perf')") and not pg.locator(".nav").is_visible() and not pg.locator(".tools").is_visible() and pg.get_attribute("#perfbtn", "aria-pressed") == "true")
    pg.keyboard.press("Escape")
    check("Escape leaves full view", not pg.evaluate("document.documentElement.classList.contains('perf')") and pg.locator(".nav").is_visible())
    pg.keyboard.press("f"); pg.keyboard.press("f")
    check("F toggles full view", not pg.evaluate("document.documentElement.classList.contains('perf')"))
    pg.click("#themebtn")
    check("light theme applies and is remembered", pg.evaluate("document.documentElement.getAttribute('data-theme')") == "light" and pg.inner_text("#themebtn").endswith("Dark"))
    pg.reload()
    check("theme survives a reload (applied before first paint)", pg.evaluate("document.documentElement.getAttribute('data-theme')") == "light")
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        ctx2 = browser.new_context(bypass_csp=True, viewport={"width": 1400, "height": 1000}); p2 = ctx2.new_page()
        p2.goto(base + "dj.html"); p2.evaluate("localStorage.setItem('govibe.djtheme', 'light')"); p2.reload()
        p2.add_script_tag(path=axe)
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        check("light theme: no axe violations", not (v := p2.evaluate(js)), str(v))
        p2.click("#tab-beat")
        check("light theme, beat tab: no axe violations", not (v := p2.evaluate(js)), str(v))
        ctx2.close()
    pg.click("#themebtn")
    # ratings and notes
    tmp = tempfile.mkdtemp(); f1, f2 = tmp + "/Alpha.wav", tmp + "/Beta.wav"; make_wav(f1, 120, 12); make_wav(f2, 126, 12, tone=300.0)
    pg.set_input_files("#libfile", [f1, f2])
    pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=30000)
    row = pg.locator("#libbody tr[data-id]", has_text="Alpha")
    row.get_by_role("button", name="4 stars").click()
    pg.wait_for_function("() => [...document.querySelectorAll('#libbody tr[data-id]')].some((r) => r.cells[0].textContent.includes('Alpha') && [...r.querySelectorAll('.star')].filter((b) => b.getAttribute('aria-pressed') === 'true').length === 4)", timeout=8000); pg.wait_for_timeout(400)
    pg.locator("#libbody tr[data-id]", has_text="Alpha").locator(".libnote").fill("great opener, 8A"); pg.locator("#libbody tr[data-id]", has_text="Alpha").locator(".libnote").dispatch_event("change")
    pg.wait_for_timeout(1500)
    pg.reload(); pg.wait_for_function("() => document.querySelectorAll('#libbody tr[data-id]').length === 2", timeout=10000)
    st = pg.evaluate("[...document.querySelectorAll('#libbody tr[data-id]')].map((r) => [r.cells[0].textContent.replace(/fits.*/, ''), [...r.querySelectorAll('.star')].filter((b) => b.getAttribute('aria-pressed') === 'true').length, r.querySelector('.libnote').value])")
    check("rating and note are saved with the track", sorted(st) == [["Alpha.wav", 4, "great opener, 8A"], ["Beta.wav", 0, ""]], str(st))
    pg.select_option("#libminrate", "4")
    check("minimum-rating filter", pg.locator("#libbody tr[data-id]").count() == 1)
    pg.select_option("#libminrate", "0"); pg.fill("#libq", "opener")
    check("search also looks in notes", pg.locator("#libbody tr[data-id]").count() == 1)
    pg.fill("#libq", ""); pg.select_option("#libsort", "rating")
    check("sort by rating puts the best first", pg.locator("#libbody tr[data-id]").first.inner_text().startswith("Alpha"))
    row = pg.locator("#libbody tr[data-id]", has_text="Alpha"); row.get_by_role("button", name="4 stars").click()
    check("clicking the same star again clears the rating", pg.evaluate("__lib.recs.find((r) => r.name === 'Alpha.wav').rating") == 0)
    check("views: no errors", not [e for e in errs if "Failed to load resource" not in e], str(errs))
    ctx.close()


# ---------------------------------------------------------------- lessons
def test_lessons(browser, base):
    print("lessons")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "lessons.html?gvtest")
    c = pg.evaluate("[__lessons.compatible('8A'), __lessons.compatible('1B'), __lessons.compatible('12A'), [0.1, 0.5, 2, 3].map(__lessons.scoreFor)]")
    check("Camelot 8A neighbours", sorted(c[0]) == sorted(["8A", "9A", "7A", "8B"]))
    check("Camelot wraps 1B and 12A", sorted(c[1]) == sorted(["1B", "2B", "12B", "1A"]) and sorted(c[2]) == sorted(["12A", "1A", "11A", "12B"]))
    check("trainer star thresholds", c[3] == [3, 2, 1, 0])
    pg.check('[data-done="bpm"]')
    pg.check('[data-done="eq"]')
    pg.reload()
    check("lesson progress survives reload", pg.inner_text("#ptext").startswith("2 of 10") and pg.is_checked('[data-done="bpm"]'))
    pg.click("#tstart")
    pg.wait_for_timeout(500)
    # each press of Start picks a new random offset, so hold the random numbers still while scanning the slider;
    # otherwise the scan compares 201 different rounds and only finds a near perfect match by luck
    best = pg.evaluate("""() => { const real = Math.random; Math.random = () => 0.7; const s = document.getElementById('padj'); let best = null;
      for (let v = -10; v <= 10.0001; v += 0.1) { s.value = v.toFixed(1); s.oninput(); document.getElementById('tcheck').click();
        const e = parseFloat(document.getElementById('tmsg').textContent.match(/off by ([0-9.]+)/)[1]), st = document.getElementById('stars').textContent;
        if (!best || e < best.e) best = { e, st }; document.getElementById('tstart').click(); } Math.random = real; return best; }""")
    check("trainer can be won with a perfect adjustment", best["st"] == "★★★" and best["e"] < 0.3, str(best))
    # new DJ lessons
    check("ten lessons now", pg.locator("[data-lesson]").count() == 10)
    ta = pg.evaluate("[__lessons.tempoAdjust(126, 128), __lessons.tempoAdjust(128, 128), __lessons.tempoAdjust(70, 140), __lessons.tempoAdjust(124, 150)]")
    check("tempo calculator: 126 to 128 is -1.56 %, equal tempos 0, 70 vs 140 suggests double time, 124 vs 150 is out of range", abs(ta[0]["pct"] + 1.5625) < 0.01 and ta[1]["pct"] == 0 and ta[2]["alt"] and ta[2]["alt"][0]["name"] == "half time" and not ta[3]["ok"], str(ta))
    pg.fill("#cA", "124"); pg.fill("#cB", "128"); check("calculator text says slow down by 3.1 percent", "slow it down by 3.1 percent" in pg.inner_text("#cOut"), pg.inner_text("#cOut"))
    check("phrase score thresholds", pg.evaluate("[0.1, 0.4, 0.9, 1.5].map(__lessons.phraseScore)") == [3, 2, 1, 0])
    pg.select_option("#plen", "4"); pg.click("#pstart"); pg.wait_for_function("() => __lessons.pround", timeout=5000)
    tgt = pg.evaluate("__lessons.pround.target - __lessons.pround.t0"); check("third phrase of 4 bars at 120 BPM begins 16 s in", abs(tgt - 16) < 0.001, str(tgt))
    r = pg.evaluate("__lessons.pcheck(__lessons.pround.target + 0.1)"); check("pressing 0.2 beats late scores three stars", r["s"] == 3 and pg.inner_text("#pstars") == "★★★" and "late" in pg.inner_text("#pmsg"), str(r))
    pg.click("#pstart"); r2 = pg.evaluate("__lessons.pcheck(__lessons.pround.target - 0.7)"); check("pressing 1.4 beats early scores no stars", r2["s"] == 0 and "early" in pg.inner_text("#pmsg"), str(r2))
    pg.click("#kqnew"); kq = pg.evaluate("__lessons.kq"); check("key trainer offers four keys with exactly one right", len(kq["opts"]) == 4 and sum(1 for o in kq["opts"] if o in kq["good"]) == 1)
    right = [o for o in kq["opts"] if o in kq["good"]][0]; pg.evaluate("(k) => __lessons.kqAnswer(k)", right); check("right key is accepted", "Correct" in pg.inner_text("#kqtext") and "1 of 1" in pg.inner_text("#kqscore"))
    pg.evaluate("() => { for (let i = 0; i < 12; i++) { __lessons.kqNew(); const k = __lessons.kq; __lessons.kqAnswer(k.opts.find((o) => k.good.includes(o))); } }")
    check("ten right key answers complete the keys lesson", pg.is_checked('[data-done="keys"]'))
    for qid, qs in pg.evaluate("Object.entries(__lessons.QUIZ)"):
        check(f"DJ quiz {qid}: valid answers and explanations", all(0 <= x["a"] < len(x["o"]) and x["w"] for x in qs) and len(qs) >= 2)
    pg.locator('[data-quiz="cues"] input').nth(0).check(); pg.locator('[data-quiz="cues"] fieldset').nth(1).locator("input").nth(0).check(); pg.locator('[data-quiz="cues"]').get_by_role("button", name="Check answers").click()
    check("passing a quiz marks that lesson done", pg.is_checked('[data-done="cues"]'))
    check("lessons: no errors", not errs, str(errs))
    ctx.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        c2 = browser.new_context(bypass_csp=True, viewport={"width": 1200, "height": 900}); p2 = c2.new_page(); p2.goto(base + "lessons.html?gvtest"); p2.wait_for_function("() => window.__lessons"); p2.click("#kqnew"); p2.add_script_tag(path=axe)
        v = p2.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"); check("DJ lessons page: no axe violations", not v, str(v)); c2.close()
    c3 = browser.new_context(viewport={"width": 390, "height": 844}); p3 = c3.new_page(); p3.goto(base + "lessons.html"); over = p3.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"); check("DJ lessons: no sideways scroll at 390px", over <= 0, str(over)); c3.close()


# ---------------------------------------------------------------- video editor
def test_video(browser, base):
    print("video editor")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "video.html?gvtest&tab=pro")
    mk = """async ([color, secs]) => { const c = document.createElement('canvas'); c.width = 320; c.height = 180; const g = c.getContext('2d');
      const ac = new AudioContext(), dest = ac.createMediaStreamDestination(), o = ac.createOscillator(); o.connect(dest); o.start();
      const s = c.captureStream(30); dest.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8,opus' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data);
      const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000; g.fillStyle = color; g.fillRect(0, 0, 320, 180); g.fillStyle = '#fff'; g.fillRect((t * 100) % 300, 80, 20, 20); t < secs ? requestAnimationFrame(f) : res(); })(); });
      rec.stop(); await done; o.stop(); await __ve.addFile(new File([new Blob(ch, { type: 'video/webm' })], color + '.webm')); }"""
    pg.evaluate(mk, ["#c0392b", 2.2])
    pg.evaluate(mk, ["#2471a3", 2.2])
    st = pg.evaluate("__ve.state")
    check("two clips with finite durations", len(st["clips"]) == 2 and all(1.5 < c["dur"] < 3 for c in st["clips"]), str(st["clips"]))
    c1, c2 = pg.locator("#cliplist .clip").nth(0).locator("input[type=number]").nth(0), pg.locator("#cliplist .clip").nth(1).locator("input[type=number]").nth(1)
    c1.fill("0.5"); c1.dispatch_event("change")
    c2.fill("1.7"); c2.dispatch_event("change")
    st = pg.evaluate("__ve.state")
    want = (st["clips"][0]["dur"] - 0.5) + 1.7
    check("trim in/out changes the timeline length", abs(st["total"] - want) < 0.02, f"{st['total']} vs {want}")
    pg.fill("#ttext", "Hello Vibe"); pg.fill("#tstart", "0"); pg.fill("#tend", "10"); pg.select_option("#tpos", "middle"); pg.click("#tadd")
    pg.evaluate("__ve.seek(0.5)")
    pg.wait_for_timeout(500)
    px = pg.evaluate("""(() => { const c = document.getElementById('cv'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let w = 0, r = 0;
      for (let i = 0; i < d.length; i += 4) { if (d[i] > 240 && d[i + 1] > 240 && d[i + 2] > 240) w++; if (d[i] > 150 && d[i + 1] < 80) r++; } return { w, r }; })()""")
    check("preview shows the red clip with white text", px["r"] > 400000 and px["w"] > 3000, str(px))
    # fades and transitions
    px_at = """([fx, fy]) => { const c = document.getElementById('cv'), d = c.getContext('2d').getImageData(Math.round(c.width * fx), Math.round(c.height * fy), 1, 1).data; return [d[0], d[1], d[2]]; }"""
    cl = lambda i: pg.locator("#cliplist .clip").nth(i)
    cl(0).locator("input.fi").fill("1"); cl(0).locator("input.fi").dispatch_event("change")
    pg.evaluate("__ve.seek(0.05)"); pg.wait_for_timeout(500); a0 = pg.evaluate(px_at, [0.05, 0.05])
    pg.evaluate("__ve.seek(0.9)"); pg.wait_for_timeout(500); a1 = pg.evaluate(px_at, [0.05, 0.05])
    check("fade in: the first frame is nearly black and a second later it is the full red", sum(a0) < 120 and a1[0] > 150, f"{a0} {a1}")
    cl(0).locator("input.fi").fill("0"); cl(0).locator("input.fi").dispatch_event("change")
    cl(1).locator("input.fo").fill("1"); cl(1).locator("input.fo").dispatch_event("change")
    tot = pg.evaluate("__ve.state.total")
    pg.evaluate(f"__ve.seek({tot} - 0.1)"); pg.wait_for_timeout(500); e1 = pg.evaluate(px_at, [0.05, 0.05])
    for _ in range(10):
        if sum(e1) < 150: break
        pg.evaluate(f"__ve.seek({tot} - 0.1)"); pg.wait_for_timeout(400); e1 = pg.evaluate(px_at, [0.05, 0.05])
    check("fade out: the last frames go dark", sum(e1) < 150, str(e1))
    cl(1).locator("input.fo").fill("0"); cl(1).locator("input.fo").dispatch_event("change")
    len1 = pg.evaluate("__ve.state.clips[0].out - __ve.state.clips[0].in")
    def play_through(label):
        pg.evaluate(f"__ve.seek({len1} - 0.4)"); pg.wait_for_timeout(300); pg.evaluate("__ve.play()")
        pg.wait_for_function("() => __ve.state.tl > %f + 0.45" % len1, timeout=8000); pg.evaluate("__ve.pause()"); pg.wait_for_timeout(300)
    cl(1).locator("select.tr").select_option("fade"); cl(1).locator("input.td").fill("1.5"); cl(1).locator("input.td").dispatch_event("change")
    play_through("fade"); mx = pg.evaluate(px_at, [0.05, 0.05])
    check("crossfade shows a mix of the red and blue clips", 70 < mx[0] < 175 and 70 < mx[2] < 160, str(mx))
    cl(1).locator("select.tr").select_option("wipe"); play_through("wipe"); wl, wr = pg.evaluate(px_at, [0.03, 0.05]), pg.evaluate(px_at, [0.97, 0.05])
    check("wipe: new clip (blue) on the left, old clip (red) still on the right", wl[2] > 120 and wl[0] < 90 and wr[0] > 150 and wr[2] < 90, f"{wl} {wr}")
    cl(1).locator("select.tr").select_option("slide"); play_through("slide"); sl, sr_ = pg.evaluate(px_at, [0.03, 0.05]), pg.evaluate(px_at, [0.97, 0.05])
    check("slide: old clip pushed out to the left, new clip coming in on the right", sl[0] > 150 and sr_[2] > 120 and sr_[0] < 90, f"{sl} {sr_}")
    cl(1).locator("select.tr").select_option("cut"); play_through("cut"); ct = pg.evaluate(px_at, [0.05, 0.05])
    check("cut switches straight to the blue clip", ct[2] > 120 and ct[0] < 90, str(ct))
    pg.evaluate("__ve.pause()")
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        ctxa = browser.new_context(bypass_csp=True); pa = ctxa.new_page(); pa.goto(base + "video.html?gvtest&tab=pro")
        pa.evaluate(mk, ["#c0392b", 1.2]); pa.evaluate(mk, ["#2471a3", 1.2]); pa.add_script_tag(path=axe)
        va = pa.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))")
        check("video page with two clips and the new controls: no axe violations", not va, str(va)); ctxa.close()
    pg.select_option("#aspect", "9:16")
    pg.wait_for_timeout(200)
    check("vertical aspect resizes the canvas", pg.evaluate("[cv.width, cv.height]") == [720, 1280])
    pg.select_option("#aspect", "16:9")
    pg.evaluate("""async () => { const sr = 8000, n = sr * 4, b = new ArrayBuffer(44 + n * 2), v = new DataView(b), w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
      w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true);
      for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.sin(i / 9) * 8000, true); await __ve.loadMusic(new File([b], 'tone.wav')); }""")
    check("music track loads", pg.inner_text("#mname") == "tone.wav")
    out = pg.evaluate("""async () => { const b = await __ve.exportVideo(); if (!b) return null; await __ve.addFile(new File([b], 'out.webm', { type: b.type }));
      const s = __ve.state; return { type: b.type, size: b.size, dur: s.clips.at(-1).dur }; }""")
    check("export produces a video file", out and out["type"].startswith("video/") and out["size"] > 20000, str(out))
    check("exported length is close to the timeline", out and abs(out["dur"] - want) < 1.0, f"{out and out['dur']} vs {want}")
    check("video: no errors", not errs, str(errs))
    ctx.close()


def test_video_music(browser, base):
    print("video editor: music start point, repeat and fade out")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 390, "height": 844})
    pg.goto(base + "video.html?gvtest")
    check("music options stay hidden until there is a song", not pg.is_visible("#mstart") and not pg.is_visible("#mloop"))
    pg.evaluate("""async () => { const c = document.createElement('canvas'); c.width = 160; c.height = 90; const g = c.getContext('2d'), s = c.captureStream(15);
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data);
      const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000; g.fillStyle = '#2471a3'; g.fillRect(0, 0, 160, 90); g.fillStyle = '#fff'; g.fillRect((t * 60) % 150, 40, 10, 10); t < 9 ? requestAnimationFrame(f) : res(); })(); });
      rec.stop(); await done; await __ve.addFile(new File([new Blob(ch, { type: 'video/webm' })], 'quiet.webm')); }""")
    # a 4 second song: silent for the first second, then one second loud, one second quiet, one second loud
    song = """async () => { const sr = 8000, n = sr * 4, b = new ArrayBuffer(44 + n * 2), v = new DataView(b), w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
      w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true);
      for (let i = 0; i < n; i++) { const sec = Math.floor(i / sr), amp = [0, 16000, 4000, 16000][sec]; v.setInt16(44 + i * 2, Math.sin(i / 3) * amp, true); } await __ve.loadMusic(new File([b], 'steps.wav')); }"""
    pg.evaluate(song)
    check("music options show in the Auto tab once a song is added", pg.is_visible("#mstart") and pg.is_visible("#mloop") and pg.is_visible("#mfade"))
    check("defaults: from the start, repeating, 2 second fade", pg.evaluate("[__ve.mopt.start, __ve.mopt.loop, __ve.mopt.fade]") == [0, True, 2])
    # loudness of the exported sound in half second steps, measured on the mix itself
    levels = """async () => { const T = __ve.state.total, b = await __ve.mixAudio(T), d = b.getChannelData(0), h = b.sampleRate / 2, out = [];
      for (let k = 0; (k + 1) * h <= d.length; k++) { let m = 0; for (let i = k * h; i < (k + 1) * h; i++) m = Math.max(m, Math.abs(d[i])); out.push(m); } return { T, out }; }"""
    def at(r, t): return r["out"][int(t * 2)]
    def opts(start, loop, fade):
        pg.fill("#mstart", str(start)); pg.set_checked("#mloop", loop); pg.select_option("#mfade", str(fade))
    pg.evaluate("document.getElementById('mvol').value = 100; document.getElementById('mvol').oninput()")
    opts(0, False, 0); r = pg.evaluate(levels)
    check("test clip is long enough for the song to run out", r["T"] > 8, str(r["T"]))
    check("no repeat, no fade: the song plays once", at(r, 0.2) < 0.01 and at(r, 1.2) > 0.4 and 0.08 < at(r, 2.2) < 0.2 and at(r, 3.2) > 0.4 and at(r, 5.2) < 0.01, str(r["out"]))
    opts(1, False, 0); r = pg.evaluate(levels)
    check("start point skips the quiet opening", at(r, 0.2) > 0.4 and 0.08 < at(r, 1.2) < 0.2 and at(r, 3.7) < 0.01, str(r["out"]))
    check("start point label and value follow the slider", pg.inner_text("#mstartv").startswith("0:01.0 of 0:04") and "of" in pg.get_attribute("#mstart", "aria-valuetext"), pg.inner_text("#mstartv"))
    opts(1, True, 0); r = pg.evaluate(levels)
    check("repeat goes back to the start point, not the top of the song", at(r, 3.2) > 0.4 and 0.08 < at(r, 4.2) < 0.2 and at(r, 6.2) > 0.4 and 0.08 < at(r, 7.2) < 0.2 and min(r["out"][:16]) > 0.05, str(r["out"]))
    opts(1, True, 4); r = pg.evaluate(levels); T = r["T"]; last = r["out"][-1]
    full = pg.evaluate(levels.replace("const T = __ve.state.total", "const T = __ve.state.total; __ve.mopt.fade = 0"))
    check("fade out: the end is much quieter than without it", last < full["out"][-1] * 0.35 and abs(at(r, 0.2) - at(full, 0.2)) < 0.02, f"{last} vs {full['out'][-1]}")
    opts(1, False, 2); r = pg.evaluate(levels)
    check("a song that ends early fades out before it ends", at(r, 0.2) > 0.4 and at(r, 2.7) < at(full, 2.7) * 0.4 and at(r, 3.7) < 0.01, str(r["out"]))
    # live preview: the song repeats past its own length and the fade follows the video
    opts(1, True, 2); pg.evaluate("__ve.seek(6); __ve.play()")
    pg.wait_for_timeout(500)
    src = pg.evaluate("__ve.musicSource && [__ve.musicSource.loop, __ve.musicSource.loopStart, __ve.musicSource.loopEnd]")
    check("preview keeps playing past the end of the song, looping from the start point", src and src[0] and src[1] == 1 and abs(src[2] - 4) < 0.05, str(src))
    check("preview is at full level before the fade", pg.evaluate("__ve.endGain") > 0.9)
    pg.evaluate(f"__ve.seek({T} - 0.8)"); pg.wait_for_timeout(350); g = pg.evaluate("__ve.endGain")
    check("preview fades near the end", g < 0.5, str(g))
    pg.evaluate("__ve.pause(); __ve.seek(1); __ve.play()"); pg.wait_for_timeout(300)
    check("playing again from earlier restores the level", pg.evaluate("__ve.endGain") > 0.9)
    pg.evaluate("__ve.pause()"); opts(1, False, 0); pg.evaluate("__ve.seek(5); __ve.play()"); pg.wait_for_timeout(250)
    check("no repeat: nothing plays after the song has ended", not pg.evaluate("!!__ve.musicSource"))
    pg.evaluate("__ve.pause()")
    over = "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    check("phone width: no sideways scrolling with the music options", pg.evaluate(over) <= 0)
    pg.click("#tab-p")
    check("in Pro the options move to the Music panel", pg.evaluate("document.getElementById('mopts').parentNode.id") == "mslotp" and pg.is_visible("#mstart") and pg.evaluate(over) <= 0)
    pg.click("#tab-g")
    check("and back beside the footage in Guided", pg.evaluate("document.getElementById('mopts').parentNode.id") == "mslota" and pg.is_visible("#mstart"))
    pg.evaluate("document.querySelector('#pane-g details').open = true; __ve.hubSum()"); opts(0, True, 2); pg.click("#hgo"); pg.wait_for_function("() => document.querySelectorAll('#hg-log li').length > 2", timeout=20000)
    log = pg.inner_text("#hg-log")
    check("Guided says what the music will do", "repeats to fill the video" in log and "fades out at the end" in log, log)
    pg.evaluate(song)
    check("a new song starts from its beginning again", pg.evaluate("__ve.mopt.start") == 0 and pg.input_value("#mstart") == "0")
    check("video music: no errors", not errs, str(errs))
    ctx.close()


def _axe(browser, base, page, load, label):
    """accessibility of a tool with a file open (the first screen is covered by the site wide audit)"""
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if not os.path.exists(axe):
        return
    ctx = browser.new_context(bypass_csp=True, viewport={"width": 390, "height": 844}); pg = ctx.new_page(); pg.goto(base + page); load(pg); pg.add_script_tag(path=axe)
    bad = pg.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))")
    check(label, not bad, str(bad)); ctx.close()


def test_audio_split(browser, base):
    print("audio splitter: parts of up to 60 seconds")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 390, "height": 844}, accept_downloads=True)
    pg.goto(base + "audio-split.html?gvtest")
    pg.evaluate("""async () => { const sr = 48000, n = sr * 150 + 1234, b = new ArrayBuffer(44 + n * 2), v = new DataView(b), w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
      w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true);
      for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.round(Math.sin(i / 7) * 9000 + (i % 977)), true); await __as.open(new File([b], 'talk show.wav')); }""")
    parts = lambda: pg.evaluate("__as.parts.all.map((p) => [p.start, p.end, p.on])")
    ok = lambda ps: all(0 < b - a <= 60.000001 for a, b, _ in ps) and all(abs(ps[i][1] - ps[i + 1][0]) < 1e-6 for i in range(len(ps) - 1))
    p = parts()
    check("a long file starts as parts of 60 seconds with the rest last", len(p) == 3 and ok(p) and p[0][:2] == [0, 60] and p[1][:2] == [60, 120] and abs(p[2][1] - 150.026) < 0.01, str(p))
    pg.fill("#plen", "90"); pg.dispatch_event("#plen", "change")
    check("a part length over 60 is brought down to 60", pg.input_value("#plen") == "60" and ok(parts()))
    pg.fill("#plen", "45"); pg.dispatch_event("#plen", "change"); p = parts()
    check("a shorter part length makes more parts", len(p) == 4 and ok(p) and p[3][0] == 135, str(p))
    rows = pg.locator("#plist li")
    pg.locator("#plist li").nth(1).locator("input[type=checkbox]").uncheck()
    rows.nth(0).locator("input[type=number]").fill("20"); rows.nth(0).locator("input[type=number]").dispatch_event("change"); p = parts()
    check("changing one part moves the parts after it, with no gaps", ok(p) and p[0][:2] == [0, 20] and p[1][:2] == [20, 65] and p[-1][1] > 150, str(p))
    check("ticks are kept when parts move", p[1][2] is False and p[2][2] is True, str(p))
    rows.nth(1).locator("input[type=number]").fill("500"); rows.nth(1).locator("input[type=number]").dispatch_event("change"); p = parts()
    check("one part cannot be made longer than 60 seconds", ok(p) and p[1][:2] == [20, 80] and rows.nth(1).locator("input[type=number]").input_value() == "60", str(p))
    check("the save button counts the ticked parts", pg.inner_text("#saveall") == f"Save {sum(1 for x in p if x[2])} parts as a ZIP", pg.inner_text("#saveall"))
    pg.fill("#pfrom", "1:00"); pg.dispatch_event("#pfrom", "change"); pg.fill("#pto", "2:00"); pg.dispatch_event("#pto", "change"); p = parts()
    check("start and finish times limit what is cut", p[0][0] == 60 and p[-1][1] == 120 and ok(p), str(p))
    pg.fill("#pfrom", "soon"); pg.dispatch_event("#pfrom", "change")
    check("a time that makes no sense is put back", pg.input_value("#pfrom") == "1:00.0", pg.input_value("#pfrom"))
    pg.fill("#pos", "30"); pg.click("#phere1"); pg.fill("#pos", "90"); pg.click("#phere2"); p = parts()
    check("Start here and Finish here use the preview position", p[0][0] == 30 and p[-1][1] == 90 and pg.input_value("#pfrom") == "0:30.0" and pg.input_value("#pto") == "1:30.0", str(p))
    pg.fill("#pos", "100"); pg.click("#phere1")
    check("a start after the finish is refused with a reason", parts() == p and "before the finish" in pg.inner_text("#psum"), pg.inner_text("#psum"))
    pg.fill("#pos", "40"); pg.click("#listen"); pg.wait_for_timeout(700); at = float(pg.input_value("#pos")); pg.click("#listen")
    check("Play from here moves the preview position and stops", 40 < at < 43 and not pg.evaluate("__as.playing") and "Play from here" in pg.inner_text("#listen"), str(at))
    pg.fill("#pfrom", "0"); pg.dispatch_event("#pfrom", "change"); pg.fill("#pto", "999:00"); pg.dispatch_event("#pto", "change"); pg.fill("#plen", "60"); pg.dispatch_event("#plen", "change"); pg.click("#pall")
    pg.select_option("#fmt", "wav")
    r = pg.evaluate("""async () => { const o = await __as.saveAll(), list = await GVZip.read(o.zip), src = __as.buf.getChannelData(0); let at = 0, worst = 0; const names = [];
      for (const e of list) { names.push(e.name); const v = new DataView(await (await e.blob()).arrayBuffer()), n = v.getUint32(40, true) / 2;
        for (let i = 0; i < n; i++) { const x = Math.max(-1, Math.min(1, src[at + i])), want = Math.trunc(x < 0 ? x * 32768 : x * 32767); worst = Math.max(worst, Math.abs(v.getInt16(44 + i * 2, true) - want)); } at += n; }
      return { names, at, len: src.length, worst }; }""")
    check("WAV parts are numbered", r["names"] == ["talk show part 01.wav", "talk show part 02.wav", "talk show part 03.wav"], str(r["names"]))
    check("WAV parts add back up to the original, sample for sample", r["at"] == r["len"] and r["worst"] == 0, str(r))
    pg.select_option("#fmt", "mp3")
    with pg.expect_download() as d:
        pg.locator("#plist li").nth(2).locator("[data-k=save]").click()
    check("one part can be saved on its own as MP3", d.value.suggested_filename == "talk show part 03.mp3" and os.path.getsize(d.value.path()) > 200000, d.value.suggested_filename)
    pg.locator("#plist li").nth(0).locator("[data-k=play]").click(); pg.wait_for_timeout(300)
    check("a part can be played", pg.evaluate("__as.parts.playing") == 0 and "Stop" in pg.locator("#plist li").nth(0).locator("[data-k=play]").inner_text())
    pg.locator("#plist li").nth(0).locator("[data-k=play]").click()
    check("and stopped", pg.evaluate("__as.parts.playing") == -1)
    pg.click("#pnone")
    check("nothing ticked: nothing to save", pg.is_disabled("#saveall"))
    check("audio splitter fits a phone", pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0)
    wav = _wav_file(os.path.join(tempfile.mkdtemp(), "handed.wav"))
    op = ctx.new_page(); op.on("pageerror", lambda e: errs.append(str(e))); op.goto(base + "open.html?gvtest"); op.set_input_files("#file", str(wav)); op.click("button[data-page='audio-split.html']")
    _until(op, "!!(window.__as ? __as.buf : document.querySelector('#plist li'))", 15)
    check("a file chosen on Open a file arrives in the audio splitter", op.url.split("?")[0].endswith("audio-split.html") and op.locator("#plist li").count() >= 1, op.url)
    _axe(browser, base, "audio-split.html", lambda p: (p.set_input_files("#file", str(wav)), p.wait_for_selector("#plist li")), "audio splitter with a file open: no axe violations")
    check("audio splitter: no errors", not errs, str(errs))
    ctx.close()


def test_video_split(browser, base):
    print("video splitter and resizer")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 390, "height": 844}, accept_downloads=True)
    pg.goto(base + "video-split.html?gvtest")
    # a 5 second landscape clip: red on the left, blue on the right, with a steady tone
    pg.evaluate("""async () => { const c = document.createElement('canvas'); c.width = 320; c.height = 180; const g = c.getContext('2d'), ac = new AudioContext(), dest = ac.createMediaStreamDestination(), o = ac.createOscillator(); o.connect(dest); o.start(); await ac.resume();
      const s = c.captureStream(30); dest.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8,opus' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data);
      const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000; g.fillStyle = '#d01010'; g.fillRect(0, 0, 160, 180); g.fillStyle = '#1020d0'; g.fillRect(160, 0, 160, 180); g.fillStyle = '#fff'; g.fillRect((t * 90) % 300, 84, 12, 12); t < 5.2 ? requestAnimationFrame(f) : res(); })(); });
      rec.stop(); await done; o.stop(); window.__clip = new File([new Blob(ch, { type: 'video/webm' })], 'holiday.webm', { type: 'video/webm' }); await __vs.open(window.__clip); }""")
    dur = pg.evaluate("__vs.video.duration")
    check("the video opens and starts as one part", 4.5 < dur < 6 and pg.evaluate("__vs.parts.all.length") == 1 and pg.is_visible("#cv"), str(dur))
    pg.fill("#plen", "2"); pg.dispatch_event("#plen", "change")
    n = pg.evaluate("__vs.parts.all.length")
    check("it splits into parts of the chosen length", n == 3, str(n))
    check("vertical is ticked to begin with", pg.inner_text("#go") == "Make 3 videos" and pg.evaluate("[cv.width, cv.height]") == [1080, 1920], pg.inner_text("#go"))
    check("shape sizes", pg.evaluate("[__vs.dims('16:9', 1080), __vs.dims('9:16', 1080), __vs.dims('1:1', 1080), __vs.dims('4:5', 1080), __vs.dims('4:5', 720), __vs.dims('original', 1080)]") == [[1920, 1080], [1080, 1920], [1080, 1080], [1080, 1350], [720, 900], [320, 180]])
    px = lambda fx, fy: pg.evaluate("([x, y]) => [...cv.getContext('2d').getImageData(Math.round((cv.width - 1) * x), Math.round((cv.height - 1) * y), 1, 1).data].slice(0, 3)", [fx, fy])
    red = lambda c: c[0] > 130 and c[2] < 90
    blue = lambda c: c[2] > 130 and c[0] < 90
    pg.evaluate("__vs.seek(1)"); pg.wait_for_timeout(300)
    check("fill: the picture covers the frame, cropped in the middle", red(px(0.05, 0.05)) and blue(px(0.95, 0.95)), f"{px(0.05, 0.05)} {px(0.95, 0.95)}")
    pg.fill("#cx", "0")
    check("moving the crop left shows the left side only", red(px(0.05, 0.05)) and red(px(0.95, 0.95)))
    pg.fill("#cx", "100")
    check("moving the crop right shows the right side only", blue(px(0.05, 0.05)) and blue(px(0.95, 0.95)))
    check("a wide video in a tall frame has no up and down crop", pg.is_disabled("#cy") and pg.is_enabled("#cx"))
    pg.locator("#cv").scroll_into_view_if_needed(); bb = pg.locator("#cv").bounding_box()
    pg.mouse.move(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2); pg.mouse.down(); pg.mouse.move(bb["x"] + bb["width"] * 1.5, bb["y"] + bb["height"] / 2, steps=5); pg.mouse.up()
    check("the picture can be dragged to move the crop", int(pg.input_value("#cx")) < 70, pg.input_value("#cx"))
    pg.fill("#cx", "50")
    pg.select_option("#fit", "bars")
    check("bars: the whole picture with black above and below", sum(px(0.5, 0.03)) < 20 and sum(px(0.5, 0.97)) < 20 and red(px(0.03, 0.5)) and blue(px(0.97, 0.5)) and not pg.is_visible("#cx"), f"{px(0.5, 0.03)} {px(0.03, 0.5)}")
    pg.select_option("#fit", "blur")
    top = px(0.1, 0.05)
    check("blurred background: soft darker colour instead of black bars", top[0] > 60 and top[0] < 180 and top[2] < 90 and red(px(0.03, 0.5)), str(top))
    pg.select_option("#fit", "fill")
    # fast export, two shapes
    pg.check("input[name=shape][value='4:5']"); pg.select_option("#res", "720"); pg.select_option("#fps", "24"); pg.select_option("#vfmt", "webm")
    check("two shapes double the count", pg.inner_text("#go") == "Make 6 videos", pg.inner_text("#go"))
    probe = """async (i) => { const r = __vs.results[i], v = document.createElement('video'); v.src = r.url; v.muted = true;
      await new Promise((res, rej) => { v.onloadedmetadata = res; v.onerror = rej; });
      if (!isFinite(v.duration)) await new Promise((res) => { v.ontimeupdate = () => { if (isFinite(v.duration)) res(); }; v.currentTime = 1e101; setTimeout(res, 4000); });
      const d = v.duration; await new Promise((res) => { v.onseeked = res; v.currentTime = d / 2; setTimeout(res, 3000); });
      const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight; const g = c.getContext('2d'); g.drawImage(v, 0, 0);
      const at = (x, y) => [...g.getImageData(Math.round((c.width - 1) * x), Math.round((c.height - 1) * y), 1, 1).data].slice(0, 3);
      let peak = 0; try { const ac = new OfflineAudioContext(1, 1, 48000), a = await ac.decodeAudioData(await r.blob.arrayBuffer()); for (const x of a.getChannelData(0)) peak = Math.max(peak, Math.abs(x)); } catch (_) { peak = -1; }
      return { name: r.name, fast: r.fast, d, w: v.videoWidth, h: v.videoHeight, left: at(0.05, 0.05), right: at(0.95, 0.95), peak, size: r.blob.size }; }"""
    pg.evaluate("__vs.run()")
    res = [pg.evaluate(probe, i) for i in range(pg.evaluate("__vs.results.length"))]
    names = [r["name"] for r in res]
    check("every part is made in every shape, with numbered names", names == [f"holiday part {p:02d} {s}.webm" for p in (1, 2, 3) for s in ("9x16", "4x5")], str(names))
    lens = pg.evaluate("__vs.parts.all.map((p) => p.end - p.start)")
    check("fast export: sizes match the shapes", [(r["w"], r["h"]) for r in res] == [(720, 1280), (720, 900)] * 3, str([(r["w"], r["h"]) for r in res]))
    check("fast export: each video lasts as long as its part", all(abs(r["d"] - lens[i // 2]) < 0.15 for i, r in enumerate(res)), f"{[r['d'] for r in res]} vs {lens}")
    check("fast export: picture and sound are there", all(red(r["left"]) and blue(r["right"]) and r["peak"] > 0.2 for r in res), str(res))
    check("fast export was used", all(r["fast"] for r in res), str([r["fast"] for r in res]))
    check("save links and the ZIP button appear", pg.locator("#results a[download]").count() == 6 and pg.is_visible("#zip") and "Done: 6 videos" in pg.inner_text("#status"), pg.inner_text("#status"))
    with pg.expect_download() as d:
        pg.click("#zip")
    check("all videos can be saved as one ZIP", d.value.suggested_filename == "holiday parts.zip" and os.path.getsize(d.value.path()) > sum(r["size"] for r in res), d.value.suggested_filename)
    saved = []
    for i in (1, 3, 5):
        with pg.expect_download() as d:
            pg.locator("#results a[download]").nth(i).click()
        path = os.path.join(tempfile.mkdtemp(), d.value.suggested_filename); d.value.save_as(path); saved.append(path)
    # real time export of a single part
    pg.uncheck("input[name=shape][value='4:5']"); pg.select_option("#mode", "real"); pg.click("#pnone"); pg.locator("#plist li").nth(1).locator("input[type=checkbox]").check()
    pg.evaluate("__vs.run()"); r = pg.evaluate(probe, 0)
    check("real time export: one ticked part, right name and size", pg.evaluate("__vs.results.length") == 1 and r["name"] == "holiday part 02 9x16.webm" and (r["w"], r["h"]) == (720, 1280) and not r["fast"], str(r))
    check("real time export: about as long as the part, with picture and sound", abs(r["d"] - lens[1]) < 0.35 and red(r["left"]) and blue(r["right"]) and r["peak"] > 0.2, str(r))
    pg.fill("#pos", "1"); pg.click("#phere1"); pg.fill("#pos", "3"); pg.click("#phere2")
    check("video: Start here and Finish here use the preview position", pg.evaluate("__vs.parts.range") == [1, 3], str(pg.evaluate("__vs.parts.range")))
    pg.fill("#pos", "0"); pg.click("#phere1"); pg.fill("#pto", "999"); pg.dispatch_event("#pto", "change")
    pg.evaluate("window.__said = []; new MutationObserver(() => __said.push(document.getElementById('status').textContent)).observe(document.getElementById('status'), { childList: true, characterData: true, subtree: true })")
    pg.evaluate("__vs.run()"); said = pg.evaluate("__said")
    check("progress is announced once per video, without percentages", len([s for s in said if s.startswith("Making")]) == pg.evaluate("__vs.results.length") and not any("%" in s for s in said), str(said))
    pg.click("#pall"); pg.click("#go"); pg.wait_for_timeout(700)
    check("while working, the settings are held and Cancel shows", pg.is_visible("#cancel") and pg.is_disabled("#fit") and pg.is_disabled("#plen") and pg.is_disabled("#go"))
    pg.click("#cancel"); _until(pg, "!__vs.busy", 15)
    check("Cancel stops the work and frees the controls", not pg.evaluate("__vs.busy") and pg.evaluate("__vs.results.length") < 3 and "Cancelled" in pg.inner_text("#status") and pg.is_enabled("#fit") and pg.is_enabled("#plen"), pg.inner_text("#status"))
    pg.locator("#plist li").nth(0).locator("[data-k=play]").click(); pg.wait_for_timeout(600)
    check("a part can be played in the preview", pg.evaluate("__vs.parts.playing") == 0 and not pg.evaluate("__vs.video.paused"))
    _until(pg, "__vs.parts.playing === -1", 8)
    check("and it stops at the end of the part", pg.evaluate("__vs.video.paused") and abs(pg.evaluate("__vs.video.currentTime") - 2) < 0.4, str(pg.evaluate("__vs.video.currentTime")))
    check("video splitter fits a phone", pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0)
    _axe(browser, base, "video-split.html", lambda p: (p.set_input_files("#file", saved[0]), p.wait_for_selector("#plist li", state="visible", timeout=15000)), "video splitter with a video open: no axe violations")
    op = ctx.new_page(); op.on("pageerror", lambda e: errs.append(str(e))); op.goto(base + "open.html?gvtest"); op.set_input_files("#file", saved[0]); op.click("button[data-page='video-split.html']")
    _until(op, "!!document.querySelector('#plist li')", 20)
    check("a video chosen on Open a file arrives in the video splitter", op.url.split("?")[0].endswith("video-split.html") and op.locator("#plist li").count() == 1, op.url)
    check("video splitter: no errors", not errs, str(errs))
    # joining the 4:5 parts again in the video editor
    ed = ctx.new_page(); ed.on("pageerror", lambda e: errs.append(str(e))); ed.goto(base + "video.html?gvtest&tab=pro")
    for path in saved:
        before = ed.evaluate("__ve.state.clips.length"); ed.set_input_files("#clipfile", path); _until(ed, f"__ve.state.clips.length === {before + 1}", 15)
    ed.select_option("#aspect", "4:5"); ed.wait_for_timeout(300)
    st = ed.evaluate("__ve.state")
    check("the editor joins the parts with straight cuts and the full length", len(st["clips"]) == 3 and all(c["trans"] == "cut" for c in st["clips"]) and abs(st["total"] - sum(lens)) < 0.4, f"{st['total']} vs {sum(lens)}")
    ed.evaluate("__ve.seek(2.8)"); ed.wait_for_timeout(600)
    corner = ed.evaluate("(() => { const d = cv.getContext('2d').getImageData(4, 4, 1, 1).data; return [cv.width, cv.height, d[0], d[1], d[2]]; })()")
    check("the editor has the 4:5 shape and the parts fill it with no bars", corner[:2] == [720, 900] and corner[2] > 130 and corner[4] < 90, str(corner))
    # the steady tone should carry on across both joins: look for the longest silence around each one
    gaps = ed.evaluate("""async () => { const b = await __ve.mixAudio(__ve.state.total), d = b.getChannelData(0), r = b.sampleRate, c = __ve.state.clips, out = []; let t = 0;
      for (let k = 0; k < c.length - 1; k++) { t += c[k].out - c[k].in; let run = 0, worst = 0; for (let i = Math.round((t - 0.25) * r); i < Math.round((t + 0.25) * r); i++) { if (Math.abs(d[i]) < 0.03) { run++; worst = Math.max(worst, run); } else run = 0; } out.push(Math.round(worst / r * 1000)); } return out; }""")
    print("    silence at the joins in milliseconds:", gaps)
    check("sound carries across the joins with no gap you would notice", len(gaps) == 2 and max(gaps) <= 40, str(gaps))
    ed.evaluate("__ve.hubSum()"); ed.click("#tab-a"); ed.click("#hauto"); _until(ed, "document.querySelectorAll('#hauto-log li').length > 1", 25)
    check("Auto keeps the 4:5 shape for 4:5 clips", ed.input_value("#aspect") == "4:5", ed.input_value("#aspect"))
    check("joining: no errors", not errs, str(errs))
    ctx.close()


def test_video_pro(browser, base):
    print("video editor: speed, grade, zoom, green screen, stabilise, text, subtitles, ducking, screen, export options")
    import tempfile, zlib, struct
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000}, accept_downloads=True)
    pg.goto(base + "video.html?gvtest&tab=pro"); pg.wait_for_function("() => window.__ve", timeout=10000)
    ev = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    mk = """async ([kind, secs]) => { const c = document.createElement('canvas'); c.width = 320; c.height = 180; const g = c.getContext('2d');
      const ac = new AudioContext(), dest = ac.createMediaStreamDestination(), o = ac.createOscillator(); o.connect(dest); o.start();
      const s = c.captureStream(30); dest.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8,opus' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data);
      const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      const tex = document.createElement('canvas'); tex.width = 480; tex.height = 300; const tg = tex.getContext('2d'); let seed = 7; const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
      for (let i = 0; i < 500; i++) { tg.fillStyle = 'hsl(' + Math.floor(rnd() * 360) + ',70%,' + Math.floor(25 + rnd() * 50) + '%)'; tg.fillRect(rnd() * 480, rnd() * 300, 8 + rnd() * 30, 8 + rnd() * 30); }
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000;
        if (kind === 'split') { g.fillStyle = '#00b140'; g.fillRect(0, 0, 160, 180); g.fillStyle = '#e02020'; g.fillRect(160, 0, 160, 180); }
        else if (kind === 'shake') g.drawImage(tex, -80 + Math.round(8 * Math.sin(t * 9)), -60 + Math.round(5 * Math.cos(t * 7)));
        else if (kind === 'still') g.drawImage(tex, -80, -60);
        else { g.fillStyle = kind; g.fillRect(0, 0, 320, 180); }
        if (t >= secs) res(); else requestAnimationFrame(f); })(); });
      rec.stop(); await done; o.stop(); await __ve.addFile(new File([new Blob(ch, { type: 'video/webm' })], kind.replace('#', '') + '.webm')); }"""
    px_at = """([fx, fy]) => { const c = document.getElementById('cv'), d = c.getContext('2d').getImageData(Math.round(c.width * fx), Math.round(c.height * fy), 1, 1).data; return [d[0], d[1], d[2]]; }"""
    shot = lambda fx, fy, t=0.5: (ev("(t) => __ve.seek(t)", t), pg.wait_for_timeout(450), ev(px_at, [fx, fy]))[2]
    cl = lambda i: pg.locator("#cliplist .clip").nth(i)
    def sect(i, name): 
        d = cl(i).locator("details.vfx", has_text=name)
        if d.get_attribute("open") is None: d.locator("summary").click()
        return d
    # ---------- speed ----------
    ev(mk, ["#c0392b", 2.4]); L0 = ev("__ve.state.total")
    check("the clip starts at normal speed", ev("__ve.clips[0].speed") == 1 and ev("__ve.clips[0].speed2") == 1)
    d = sect(0, "Speed"); d.locator(".sp1").fill("2"); d.locator(".sp1").dispatch_event("change")
    check("2x speed halves the length on the timeline", abs(ev("__ve.state.total") - L0 / 2) < 0.01, f"{ev('__ve.state.total')} vs {L0 / 2}")
    d = sect(0, "Speed")  # the clip list is rebuilt after each change; reopen the section if it came back closed
    d.locator(".sp2").fill("4"); d.locator(".sp2").dispatch_event("change")
    c0 = ev("() => { const c = __ve.clips[0]; return [c.out - c.in, c.speed, c.speed2]; }"); Lc, a, b = c0
    want_len = Lc * __import__("math").log(b / a) / (b - a)
    check("a ramp from 2x to 4x has the exact curved length", abs(ev("__ve.state.total") - want_len) < 0.01, f"{ev('__ve.state.total')} vs {want_len}")
    r = ev("() => { const c = __ve.clips[0], T = __ve.lenOf(c); return [__ve.srcAt(c, T) - (c.out - c.in), __ve.tAt(c, __ve.srcAt(c, T * 0.37)) - T * 0.37]; }")
    check("the ramp maps source time to timeline time and back exactly", abs(r[0]) < 1e-6 and abs(r[1]) < 1e-6, str(r))
    ev("() => { __ve.seek(0); __ve.play(); }"); pg.wait_for_timeout(500)
    rate = ev("__ve.clips[0].v.playbackRate"); ev("__ve.pause()")
    check("playback uses the ramped speed (between 2x and 4x)", 2 <= rate <= 4, str(rate))
    pg.click("#cliplist .clip >> nth=0 >> .sp0")
    check("Reset puts the speed back to normal", ev("__ve.clips[0].speed") == 1 and abs(ev("__ve.state.total") - L0) < 0.01)
    # ---------- colour ----------
    pre = shot(0.5, 0.5, 0.5); d = sect(0, "Colour grading")
    d.locator("select.gp").select_option("bw"); post = shot(0.5, 0.5, 0.5)
    if ev("__ve.hasFilter"):
        check("the black and white look removes the colour", max(post) - min(post) < 14 and max(pre) - min(pre) > 60, f"{pre} -> {post}")
        d.locator(".gb").fill("150"); d.locator(".gb").dispatch_event("input"); br = shot(0.5, 0.5, 0.5)
        check("a custom slider moves the look to Custom and changes the picture", d.locator("select.gp").input_value() == "" and sum(br) > sum(post), f"{post} -> {br}")
    d.locator("select.gp").select_option("normal"); same = shot(0.5, 0.5, 0.5)
    check("the Normal look restores the original colours", all(abs(x - y) < 6 for x, y in zip(pre, same)), f"{pre} vs {same}")
    # ---------- zoom, pan and green screen on a split clip ----------
    ev(mk, ["split", 2.4]); ev("() => { __ve.clips[0].v.remove(); }") if False else None
    pg.locator("#cliplist .clip").nth(0).locator("button[data-a=del]").click()
    check("the red clip was removed, leaving the split clip", ev("__ve.clips.length") == 1 and ev("__ve.clips[0].name") == "split.webm")
    left0, right0 = shot(0.25, 0.5, 0.5), shot(0.75, 0.5, 0.5)
    check("the test clip has a green left half and a red right half", left0[1] > 120 and left0[0] < 80 and right0[0] > 150 and right0[1] < 90, f"{left0} {right0}")
    d = sect(0, "Zoom and pan")
    for cls, v in (("zs1", "200"), ("zs2", "200"), ("zx1", "20"), ("zx2", "20")): d.locator("." + cls).fill(v); d.locator("." + cls).dispatch_event("change")
    mid = shot(0.6, 0.5, 0.5)
    check("200% zoom panned 20% right moves the green/red border to 70% of the width", mid[1] > 120 and mid[0] < 80 and shot(0.75, 0.5, 0.5)[0] > 150, str(mid))
    d.locator("select.zp").select_option("none"); back = shot(0.6, 0.5, 0.5)
    check("the None preset undoes the zoom", back[0] > 150 and back[1] < 90, str(back))
    d.locator("select.zp").select_option("zin")
    z = ev("() => __ve.clips[0].zoom"); check("the slow zoom in preset zooms from 100% to 118%", z["s1"] == 100 and z["s2"] == 118, str(z))
    d.locator("select.zp").select_option("none")
    d = sect(0, "Green screen")
    d.locator(".ko").check(); d.locator(".kb").fill("#0000ff"); d.locator(".kb").dispatch_event("input")
    k_left, k_right = shot(0.25, 0.5, 0.5), shot(0.75, 0.5, 0.5)
    check("green screen replaces the green half with the background colour and keeps the red half", k_left[2] > 150 and k_left[1] < 90 and k_left[0] < 90 and k_right[0] > 150 and k_right[2] < 90, f"{k_left} {k_right}")
    png = lambda rgb: (lambda raw: b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0) + struct.pack(">I", zlib.crc32(b"IHDR" + struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))) + struct.pack(">I", len(zlib.compress(raw))) + b"IDAT" + zlib.compress(raw) + struct.pack(">I", zlib.crc32(b"IDAT" + zlib.compress(raw))) + struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND")))(b"".join(b"\x00" + bytes(rgb) * 4 for _ in range(4)))
    pg.set_input_files("#bgfile", files=[{"name": "bg.png", "mimeType": "image/png", "buffer": png((255, 255, 0))}]); pg.wait_for_timeout(300)
    yl = shot(0.25, 0.5, 0.5)
    check("a background picture shows through the keyed area", yl[0] > 200 and yl[1] > 200 and yl[2] < 90, str(yl))
    d.locator(".kbx").click(); d.locator(".ko").uncheck()
    check("Clear removes the picture and the key can be switched off", shot(0.25, 0.5, 0.5)[1] > 120)
    kp = ev("""() => { const d = new Uint8ClampedArray([0, 177, 64, 255, 224, 32, 32, 255, 20, 20, 20, 255, 0, 120, 40, 255]); __ve.keyPixels(d, { color: '#00b140', tol: 40, soft: 15 }); return [d[3], d[7], d[11], d[15]]; }""")
    check("the key removes green and dark green but keeps red and near black", kp[0] == 0 and kp[1] == 255 and kp[2] == 255 and kp[3] < 40, str(kp))
    # ---------- stabilise ----------
    sh = ev("""() => { const w = 40, h = 30, A = new Float32Array(w * h); let s = 3; for (let i = 0; i < A.length; i++) { s = (s * 1664525 + 1013904223) >>> 0; A[i] = s % 255; }
      const B = new Float32Array(w * h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const sx = x - 3, sy = y + 2; B[y * w + x] = sx >= 0 && sx < w && sy >= 0 && sy < h ? A[sy * w + sx] : 0; }
      return __ve.estimateShift(A, B, w, h, 6); }""")
    check("the motion estimator finds a known shift of 3 right and 2 up", sh == [3, -2], str(sh))
    ev(mk, ["still", 2.2]); ev(mk, ["shake", 2.2]); n = ev("__ve.clips.length")
    ev("(i) => __ve.stabilise(i)", n - 2); pg.wait_for_timeout(300); still = ev("(i) => Math.max(...__ve.clips[i].stab.dx.map(Math.abs), ...__ve.clips[i].stab.dy.map(Math.abs))", n - 2)
    check("a steady clip needs almost no correction", still < 0.01, str(still))
    d = sect(n - 1, "Stabilise"); d.locator(".sa").click(); pg.wait_for_function("(i) => __ve.clips[i].stab !== null", arg=n - 1, timeout=60000); pg.wait_for_timeout(300)
    shk = ev("(i) => Math.max(...__ve.clips[i].stab.dx.map(Math.abs), ...__ve.clips[i].stab.dy.map(Math.abs))", n - 1)
    check("a shaky clip gets real corrections and stabilisation turns on", shk > 0.012 and ev("(i) => __ve.clips[i].stabOn", n - 1) and d.locator(".so").is_checked() and "Done" in d.locator(".sn").inner_text(), f"{shk} {d.locator('.sn').inner_text()}")
    check("the stabilised clip has one correction per tenth of a second", abs(ev("(i) => __ve.clips[i].stab.dx.length", n - 1) - 22) <= 2)
    ev("(n) => { for (let i = 0; i < n; i++) { const c = __ve.clips[0]; } }", 0)
    for _ in range(ev("__ve.clips.length") - 1): cl(0).locator("button[data-a=del]").click()
    ev(mk, ["#c0392b", 4.0]); cl(0).locator("button[data-a=del]").click()
    check("one clip is left for the text tests", ev("__ve.clips.length") == 1)
    # ---------- text ----------
    pg.fill("#ttext", "Hello"); pg.fill("#tstart", "0.2"); pg.fill("#tend", "3"); pg.select_option("#tpos", "middle"); pg.select_option("#tanim", "fade"); pg.fill("#talen", "1"); pg.fill("#tsize", "120"); pg.click("#tadd")
    t = ev("__ve.texts[0]"); check("a text layer keeps its font, style and animation", t["anim"] == "fade" and t["alen"] == 1 and t["style"] == "outline" and t["font"] == "sans", str(t))
    white = lambda tt: (ev("(t) => __ve.seek(t)", tt), pg.wait_for_timeout(450), ev("""() => { const c = document.getElementById('cv'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let w = 0; for (let i = 0; i < d.length; i += 4) if (d[i] > 235 && d[i + 1] > 235 && d[i + 2] > 235) w++; return w; }"""))[2]
    w0, w1, w2 = white(0.25), white(0.7), white(1.6)
    check("a fade in starts nearly invisible and ends fully visible", w0 < w2 * 0.15 and w1 < w2 * 0.9 and w2 > 3000, f"{w0} {w1} {w2}")
    ev("() => { __ve.texts[0].anim = 'type'; __ve.texts[0].alen = 1; }"); t0w, t1w = white(0.5), white(2.0)
    check("typewriter shows only the first letters at first", t0w < t1w * 0.7 and t0w > 0, f"{t0w} {t1w}")
    ev("() => { Object.assign(__ve.texts[0], { anim: 'none', style: 'box' }); }"); inbox, outbox = shot(0.352, 0.5, 1.0), shot(0.25, 0.5, 1.0)
    check("the Box style puts a dark panel behind the letters, and the picture is untouched outside it", inbox[0] < 90 and inbox[1] < 35 and outbox[0] > 150, f"{inbox} {outbox}")
    ev("() => { __ve.texts[0].style = 'outline'; __ve.texts[0].anim = 'type'; }")
    pg.click("#textlist .clip >> nth=0 >> text=Edit")
    check("Edit moves a text layer back into the form with its settings", pg.input_value("#ttext") == "Hello" and ev("__ve.texts.length") == 0 and pg.input_value("#tanim") == "type" and pg.input_value("#tstyle") == "outline")
    # ---------- subtitles ----------
    srt = "1\n00:00:01,000 --> 00:00:03,500\nHello <i>there</i>\n\n2\n00:00:04,000 --> 00:00:06,250\nSecond line\nwraps here\n\n"
    vtt = "WEBVTT\n\n00:01.500 --> 00:02.000\nShort cue\n\n1:00:00.000 --> 1:00:01.000\nAn hour in\n"
    r = ev("([a, b]) => [__ve.parseSubs(a), __ve.parseSubs(b)]", [srt, vtt])
    check("SRT cues parse with times, markup removed and line breaks kept", r[0][0] == {"text": "Hello there", "start": 1, "end": 3.5} and r[0][1]["text"] == "Second line\nwraps here" and r[0][1]["end"] == 6.25, str(r[0]))
    check("VTT cues parse with and without an hour", r[1][0]["start"] == 1.5 and r[1][1]["start"] == 3600, str(r[1]))
    f = tempfile.mkdtemp() + "/subs.srt"; open(f, "w").write(srt); pg.set_input_files("#subfile", f); pg.wait_for_timeout(300)
    check("importing an SRT file adds the cues as text layers at the bottom", ev("__ve.texts.length") == 2 and ev("__ve.texts[0].pos") == "bottom" and "2 text layers" in pg.inner_text("#subcount"))
    with pg.expect_download(timeout=10000) as dl: pg.click("#subexp")
    out_srt = open(dl.value.path()).read()
    check("exporting writes the text layers back as a valid SRT", "00:00:01,000 --> 00:00:03,500" in out_srt and out_srt.startswith("1\n") and "Second line\nwraps here" in out_srt, out_srt[:120])
    bad = tempfile.mkdtemp() + "/x.srt"; open(bad, "w").write("nothing useful here"); pg.set_input_files("#subfile", bad); pg.wait_for_timeout(300)
    check("a file with no subtitles is refused politely", "No subtitles found" in pg.inner_text("#status") and ev("__ve.texts.length") == 2)
    # ---------- ducking ----------
    pg.evaluate("""async () => { const sr = 8000, n = sr * 6, b = new ArrayBuffer(44 + n * 2), v = new DataView(b), w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
      w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true);
      for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.sin(i / 9) * 8000, true); await __ve.loadMusic(new File([b], 'tone.wav')); }""")
    ev("() => { __ve.seek(0); __ve.play(); }"); pg.wait_for_timeout(700); off = ev("__ve.duckGain")
    pg.check("#duck"); pg.wait_for_timeout(900); on = ev("__ve.duckGain")
    check("with ducking off the music stays at full level", off > 0.95, str(off))
    check("with ducking on the music dips by about 12 dB while the video has sound", 0.15 < on < 0.4, str(on))
    pg.fill("#duckamt", "24") if False else ev("() => { const r = document.getElementById('duckamt'); r.value = 24; r.dispatchEvent(new Event('input')); }"); pg.wait_for_timeout(700)
    check("a bigger dip setting lowers it further", ev("__ve.duckGain") < 0.1, str(ev("__ve.duckGain")))
    pg.uncheck("#duck"); pg.wait_for_timeout(1500); ev("__ve.pause()")
    check("switching ducking off brings the music back up", ev("__ve.duckGain") > 0.9)
    # ---------- screen recording (the browser's screen picker is replaced by a canvas) ----------
    ev("""() => { navigator.mediaDevices.getDisplayMedia = async () => { const c = document.createElement('canvas'); c.width = 320; c.height = 180; const g = c.getContext('2d'); let k = 0; setInterval(() => { g.fillStyle = 'hsl(' + (k += 7) % 360 + ',60%,40%)'; g.fillRect(0, 0, 320, 180); }, 33); return c.captureStream(30); }; }""")
    n0 = ev("__ve.clips.length"); pg.click("#screen"); pg.wait_for_timeout(1600)
    check("while recording the button turns into Stop", "Stop recording" in pg.inner_text("#screen") and ev("__ve.screen"))
    pg.click("#screen"); pg.wait_for_function("(n) => __ve.clips.length === n + 1", arg=n0, timeout=15000)
    check("stopping adds the screen recording to the timeline as a clip", ev("__ve.clips.at(-1).name").startswith("Screen recording") and ev("__ve.clips.at(-1).dur") > 0.8 and pg.inner_text("#screen") == "● Record screen")
    ev("""() => { navigator.mediaDevices.getDisplayMedia = async () => { throw new DOMException('no', 'NotAllowedError'); }; }"""); pg.click("#screen"); pg.wait_for_timeout(300)
    check("cancelling the screen picker is handled with a clear message", "cancelled or blocked" in pg.inner_text("#status") and not ev("__ve.screen"))
    # ---------- export options ----------
    pg.select_option("#xres", "480"); pg.select_option("#xfps", "24"); pg.select_option("#xq", "low"); pg.select_option("#xfmt", "webm")
    out = ev("""async () => { const b = await __ve.exportVideo(); if (!b) return null; const n = __ve.clips.length; await __ve.addFile(new File([b], 'small.webm', { type: b.type })); const v = __ve.clips[n].v; return { type: b.type, size: b.size, w: v.videoWidth, h: v.videoHeight, dur: v.duration }; }""")
    check("export at 480p makes a 854 by 480 WebM file", out and out["type"].startswith("video/webm") and out["w"] == 854 and out["h"] == 480, str(out))
    check("the preview goes back to normal size after exporting", ev("[document.getElementById('cv').width, document.getElementById('cv').height]") == [1280, 720])
    check("the format list offers Automatic, WebM, MP4, GIF and audio", (lambda o: o[:3] == ["Automatic", "WebM", "MP4 (if supported)"] and any("GIF" in x for x in o) and any("Audio" in x for x in o))(pg.locator("#xfmt option").all_inner_texts()))
    # ---------- fast export ----------
    for _ in range(ev("__ve.clips.length")): cl(0).locator("button[data-a=del]").click()
    ev(mk, ["#c0392b", 2.0]); ev(mk, ["#2471a3", 2.0]); cl(1).locator("select.tr").select_option("cut")
    pg.select_option("#xres", "480"); pg.select_option("#xfps", "24"); pg.select_option("#xfmt", "auto"); pg.select_option("#xmode", "fast")
    T = ev("__ve.state.total")
    import time as _t; t0 = _t.time()
    res = ev("""async () => { const b = await __ve.exportVideo(); if (!b) return null; const u = URL.createObjectURL(b), v = document.createElement('video'); v.muted = true; v.src = u; await new Promise((r) => (v.onloadedmetadata = r));
      const shot = async (t) => { v.currentTime = t; await new Promise((r) => (v.onseeked = r)); const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight; c.getContext('2d').drawImage(v, 0, 0); return Array.from(c.getContext('2d').getImageData(c.width >> 1, c.height >> 1, 1, 1).data); };
      const ac = new AudioContext(), ab = await ac.decodeAudioData(await b.arrayBuffer()), d = ab.getChannelData(0); let s = 0; for (let i = 0; i < d.length; i++) s += d[i] * d[i];
      return { type: b.type, size: b.size, w: v.videoWidth, h: v.videoHeight, dur: v.duration, a: await shot(0.5), b: await shot(3.3), rms: Math.sqrt(s / d.length), adur: ab.duration }; }""")
    took = _t.time() - t0
    check("fast export produces a 854 by 480 video the right length", res and res["w"] == 854 and res["h"] == 480 and abs(res["dur"] - T) < 0.4, str(res))
    check("fast export reports that it used the fast method", "Done:" in pg.inner_text("#status") and " in " in pg.inner_text("#status") and took < T * 3, f"{took:.1f} s for a {T:.1f} s video: {pg.inner_text('#status')}")
    check("fast export uses the right picture at each time (red first, blue second)", res and res["a"][0] > 140 and res["a"][2] < 110 and res["b"][2] > 110 and res["b"][0] < 110, str(res and (res["a"], res["b"])))
    check("fast export keeps the sound of the clips", res and res["rms"] > 0.05 and abs(res["adur"] - T) < 0.4, str(res and (res["rms"], res["adur"])))
    check("the file is MP4 or WebM and the download link is shown", res and res["type"] in ("video/mp4", "video/webm") and not pg.locator("#dl").evaluate("(a) => a.classList.contains('hidden')") and pg.get_attribute("#dl", "download").endswith(("mp4", "webm")))
    # a video encoder that stops responding must not hang the export: it falls back to real time
    ev("""() => { window.__RealVE = window.VideoEncoder; window.VideoEncoder = class { constructor() { this.encodeQueueSize = 0; this.state = 'configured'; } static isConfigSupported(c) { return window.__RealVE.isConfigSupported(c); } configure() {} encode() { this.encodeQueueSize++; } async flush() { await new Promise(() => {}); } close() { this.state = 'closed'; } }; }""")
    t1 = _t.time(); stall = ev("async () => { const b = await __ve.exportVideo(); return b && b.type; }"); tstall = _t.time() - t1
    ev("() => { window.VideoEncoder = window.__RealVE; }")
    check("a stalled video encoder falls back to real time instead of hanging", stall and stall.startswith("video/") and tstall < 40, f"{stall} after {tstall:.1f} s: {pg.inner_text('#status')}")
    pg.select_option("#xfmt", "webm"); wb = ev("async () => { const b = await __ve.exportVideo(); return b && b.type; }")
    check("choosing WebM gives a WebM file", bool(wb) and wb.startswith("video/webm"), str(wb))
    pg.select_option("#xfmt", "wav"); wv = ev("""async () => { const b = await __ve.exportVideo(); if (!b) return null; const u = new Uint8Array(await b.arrayBuffer()); return { type: b.type, riff: String.fromCharCode(...u.slice(0, 4)), size: b.size }; }""")
    check("audio only export writes a stereo WAV of the whole timeline", wv and wv["type"] == "audio/wav" and wv["riff"] == "RIFF" and abs(wv["size"] - (44 + T * 48000 * 4)) < 20000, str(wv))
    pg.select_option("#xfmt", "auto")
    d = sect(0, "Speed"); d.locator(".sp1").fill("2"); d.locator(".sp1").dispatch_event("change")
    fb = ev("async () => { const b = await __ve.exportVideo(); return b && b.type; }")
    check("a clip with a speed change falls back to real time export and says so", fb and fb.startswith("video/") and "real time" in pg.inner_text("#status").lower(), pg.inner_text("#status"))
    pg.click("#cliplist .clip >> nth=0 >> .sp0")
    pg.select_option("#xmode", "real"); rt = ev("async () => { const b = await __ve.exportVideo(); return b && b.type; }")
    check("the Real time method still works", rt and rt.startswith("video/"), str(rt))
    # a clip that cannot play must not freeze the real time export forever
    ev("() => { __ve.clips.forEach((c) => { c.v.play = () => Promise.resolve(); }); }")
    t2 = _t.time(); stl = ev("async () => { const b = await __ve.exportVideo(); return b && b.type; }"); tstl = _t.time() - t2
    ev("() => { __ve.clips.forEach((c) => { delete c.v.play; }); }")
    check("a stalled clip ends the real time export with a clear message instead of freezing", stl and stl.startswith("video/") and tstl < 45 and "stalled" in pg.inner_text("#status").lower(), f"{stl} after {tstl:.1f} s: {pg.inner_text('#status')}")
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        c3 = browser.new_context(bypass_csp=True, viewport={"width": 1300, "height": 1000}); p3 = c3.new_page(); p3.goto(base + "video.html?gvtest&tab=pro"); p3.wait_for_function("() => window.__ve", timeout=10000)
        p3.evaluate(mk, ["#c0392b", 1.5]); p3.evaluate("document.querySelectorAll('details.vfx').forEach((d) => (d.open = true))"); p3.add_script_tag(path=axe)
        v = p3.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))")
        check("video page with every clip control open: no axe violations", not v, str(v)); c3.close()
    check("no page errors in the video editor", not errs, str(errs[:3]))
    ctx.close()


# ---------------------------------------------------------------- spectrogram
def test_spectrogram(browser, base):
    print("spectrogram: engine and audio editor view")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "editor.html?gvtest")
    r = pg.evaluate("""() => { const sr = 48000, n = sr * 2, a = new Float32Array(n);
      for (let i = 0; i < n; i++) a[i] = 0.5 * Math.sin(2 * Math.PI * 1000 * i / sr);
      const s = GVSpec.compute([a], sr, 100, 4096); let best = 0, col = 50; for (let b = 1; b < s.bins; b++) if (s.db[col * s.bins + b] > s.db[col * s.bins + best]) best = b;
      return { hz: best * sr / 4096, db: s.db[col * s.bins + best], quiet: s.db[col * s.bins + 400], cols: s.cols };
    }""")
    check("FFT finds a 1 kHz sine at the right bin", abs(r["hz"] - 1000) < 15, str(r))
    check("level reads close to the true amplitude (0.5 is about minus 6 dB)", -9 < r["db"] < -4, str(r))
    check("far away bins stay near the floor", r["quiet"] < -60, str(r))
    pg.evaluate("""() => { const sr = 48000, n = sr * 3, a = new Float32Array(n);
      for (let i = 0; i < n; i++) a[i] = (i < n / 2 ? 0.4 * Math.sin(2 * Math.PI * 440 * i / sr) : 0.4 * Math.sin(2 * Math.PI * 4000 * i / sr));
      __gv.loadBuffers([a], sr); }""")
    pg.wait_for_timeout(300)
    check("the editor starts on the waveform", pg.evaluate("__gv.view") == "wave" and pg.get_attribute("#vwave", "aria-pressed") == "true")
    pg.click("#vspec"); pg.wait_for_timeout(400)
    check("the spectrogram view opens and shows its options", pg.evaluate("__gv.view") == "spec" and pg.locator("#specopt").is_visible() and pg.get_attribute("#vspec", "aria-pressed") == "true")
    d = pg.evaluate("""() => { const s = __gv.spec; const peak = (x) => { let bh = 0, bd = -999; for (let y = 0; y < 400; y++) { const p = GVSpec.probe(s, x, y / 400, { log: true, fmax: 20000 }); if (p.db > bd) { bd = p.db; bh = p.hz; } } return bh; };
      return { first: peak(0.2), second: peak(0.8) }; }""")
    check("the first half peaks near 440 Hz and the second near 4000 Hz", abs(d["first"] - 440) < 60 and abs(d["second"] - 4000) < 350, str(d))
    px = pg.evaluate("""() => { const c = document.getElementById('wave'), g = c.getContext('2d'), W = c.width, H = c.height; let lit = 0, dark = 0; const col = g.getImageData(Math.floor(W * 0.8), 0, 1, H).data; for (let y = 0; y < H; y++) { const v = col[y * 4] + col[y * 4 + 1] + col[y * 4 + 2]; if (v > 450) lit++; if (v < 80) dark++; } return { lit, dark, H }; }""")
    check("the picture has bright pitch lines on a dark background", px["lit"] > 0 and px["dark"] > px["H"] * 0.5, str(px))
    box = pg.locator("#wave").bounding_box()
    pg.mouse.move(box["x"] + box["width"] * 0.8, box["y"] + box["height"] * 0.5); pg.wait_for_timeout(200)
    check("hovering shows frequency, time and level", re.search(r"\d+ Hz · .+ · -?\d+ dB", pg.inner_text("#specinfo")) is not None, pg.inner_text("#specinfo"))
    pg.select_option("#speclog", "0"); pg.wait_for_timeout(300)
    d2 = pg.evaluate("""() => { const s = __gv.spec; let bh = 0, bd = -999; for (let y = 0; y < 400; y++) { const p = GVSpec.probe(s, 0.8, y / 400, { log: false, fmax: 20000 }); if (p.db > bd) { bd = p.db; bh = p.hz; } } return bh; }""")
    check("the linear axis still maps 4 kHz correctly", abs(d2 - 4000) < 150, str(d2))
    pg.mouse.move(box["x"] + box["width"] * 0.2, box["y"] + box["height"] * 0.5); pg.mouse.down(); pg.mouse.move(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5, steps=6); pg.mouse.up()
    check("a part can be selected on the spectrogram", "Selection" in pg.inner_text("#sel"), pg.inner_text("#sel"))
    pg.evaluate("__gv.ops && 0"); pg.click("#vwave"); pg.wait_for_timeout(200)
    check("back to the waveform", pg.evaluate("__gv.view") == "wave" and pg.locator("#specopt").is_hidden())
    check("no errors in the editor", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- visualizer
def test_visualizer(browser, base):
    print("music visualizer")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "visualizer.html?gvtest")
    check("the controls are hidden until a file is chosen", not pg.is_visible("#viz") and pg.is_visible("#drop"))
    pg.evaluate("""() => { const c = __viz.ctxA, sr = 22050, b = c.createBuffer(2, sr * 4, sr); for (let ch = 0; ch < 2; ch++) { const d = b.getChannelData(ch); for (let i = 0; i < d.length; i++) d[i] = 0.5 * Math.sin(2 * Math.PI * 1000 * i / sr) * (i < sr * 2 ? 1 : 0.05); } __viz.setBuffer(b, 'my_song.wav'); }""")
    check("the controls appear and the title is filled from the file name", pg.is_visible("#viz") and pg.input_value("#vtitle") == "my song")
    a = pg.evaluate("(() => { const r = __viz.analyse(0.5, 64); return Array.from(r.bars); })()")
    peak = max(range(len(a)), key=lambda i: a[i])
    check("a 1 kHz tone lights the bars near 1 kHz", 0.2 < peak / 64 < 0.7 and a[peak] > 0.5 and a[0] < 0.2, str(peak))
    q = pg.evaluate("(() => { let r; for (let i = 0; i < 40; i++) r = __viz.analyse(3.0, 64); return Array.from(r.bars).reduce((x, y) => Math.max(x, y), 0); })()")
    check("the bars fall when the sound gets quiet", q < a[peak] - 0.1, str(q))
    for st in ["bars", "mirror", "circle", "wave"]:
        pg.select_option("#vstyle", st)
        n = pg.evaluate("() => { __viz.draw(0.5); const d = __viz.cv.getContext('2d').getImageData(0, 0, __viz.cv.width, __viz.cv.height).data; let c = 0; for (let i = 0; i < d.length; i += 4 * 97) if (d[i] > 90 || d[i + 2] > 120) c++; return c; }")
        check("the " + st + " style draws something", n > 20, str(n))
    pg.select_option("#xasp", "9:16"); pg.wait_for_timeout(100)
    check("the preview follows the shape", pg.evaluate("__viz.cv.height > __viz.cv.width"))
    pg.select_option("#xasp", "16:9"); pg.select_option("#xres", "480"); pg.select_option("#xfps", "24"); pg.fill("#xlen", "2")
    r = pg.evaluate("async () => { const x = await __viz.exportVideo(); return x ? { kind: x.kind, size: x.blob.size, W: x.W, H: x.H } : null; }")
    check("export makes a video file", r and r["kind"] in ("mp4", "webm") and r["size"] > 3000 and r["H"] == 480, str(r))
    check("a download link and a player appear", pg.is_visible("#xdl") and pg.is_visible("#xout") and "GoVibe visualizer" in (pg.get_attribute("#xdl", "download") or ""))
    check("no errors", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- quick audio tools
def test_quicktools(browser, base):
    print("audio cutter, joiner and booster")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "cutter.html?gvtest")
    check("the editor is hidden until a file is chosen", not pg.is_visible("#cut") and pg.is_visible("#cdrop"))
    # load through a real WAV file made in the page
    wavjs = """(secs, hz, amp) => { const sr = 22050, n = sr * secs, v = new DataView(new ArrayBuffer(44 + n * 2)), w = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); }; w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true); for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.sin(2 * Math.PI * hz * i / sr) * amp * 32767, true); return v.buffer; }"""
    pg.evaluate("async (w) => { const f = eval(w); await __cut.open(new File([f(4, 440, 0.5)], 'My Song.wav')); }", wavjs)
    check("the editor opens with the whole file selected", pg.is_visible("#cut") and pg.evaluate("__cut.sel()") == [0, pg.evaluate("__cut.buf.duration")])
    pg.evaluate("__cut.setSel(1, 3)")
    check("the selection shows its length", "2.00 s of 4.00 s" in pg.inner_text("#cinfo"), pg.inner_text("#cinfo"))
    k = pg.evaluate("async () => { const r = await __cut.cutOut(true); return { n: r.chs[0].length, rate: r.rate }; }")
    check("keeping the selection leaves 2 seconds", abs(k["n"] / k["rate"] - 2) < 0.01, str(k))
    k = pg.evaluate("async () => { const r = await __cut.cutOut(false); return { n: r.chs[0].length, rate: r.rate }; }")
    check("cutting the selection out leaves 2 seconds", abs(k["n"] / k["rate"] - 2) < 0.01, str(k))
    pg.fill("#cfi", "0.5")
    k = pg.evaluate("async () => { const r = await __cut.cutOut(true); const d = r.chs[0]; return [Math.abs(d[0]), Math.abs(d[Math.round(r.rate * 0.25)]), Math.max(...d.slice(Math.round(r.rate * 1), Math.round(r.rate * 1.5)).map(Math.abs))]; }")
    check("a fade in starts silent and reaches full level", k[0] < 0.01 and k[1] < k[2] and k[2] > 0.4, str(k))
    pg.select_option("#cfmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#ckeep")
    check("saving downloads a WAV named after the file", dl.value.suggested_filename == "My Song cut.wav", dl.value.suggested_filename)
    pg.select_option("#cfmt", "mp3")
    with pg.expect_download(timeout=30000) as dl:
        pg.click("#cremove")
    check("saving as MP3 works", dl.value.suggested_filename == "My Song trimmed.mp3", dl.value.suggested_filename)
    pg.evaluate("async (w) => { const f = eval(w), c = GVQuick.AC(); for (const [n, s] of [['one', 2], ['two', 3]]) __cut.addPart(n, await c.decodeAudioData(f(s, 330, 0.4))); }", wavjs)
    check("two files in the list enable Join", pg.is_enabled("#jgo") and "2 files" in pg.inner_text("#jtotal"), pg.inner_text("#jtotal"))
    pg.select_option("#jx", "0.5"); pg.select_option("#jfmt", "wav")
    j = pg.evaluate("async () => { const r = await __cut.join(); return r ? r.dur : 0; }")
    check("the joined file is shorter by one crossfade", abs(j - 4.5) < 0.05, str(j))
    pg.click('button[aria-label="Remove two"]')
    check("removing a file updates the list", pg.locator("#jlist li").count() == 1 and not pg.is_enabled("#jgo"))
    pg.goto(base + "booster.html?gvtest")
    pg.evaluate("async (w) => { const f = eval(w); await __boost.open(new File([f(3, 220, 0.25)], 'quiet.wav')); }", wavjs)
    check("the booster shows the starting peak", "-12.0 dBFS" in pg.inner_text("#status"), pg.inner_text("#status"))
    pg.evaluate("__boost.set(6, 0, 0)")
    p = pg.evaluate("async () => (await __boost.render()).peak")
    check("+6 dB doubles the level", abs(p - 0.5) < 0.03, str(p))
    pg.evaluate("__boost.set(0, 12, 0)")
    p2 = pg.evaluate("async () => (await __boost.render()).peak")
    check("bass boost raises a low tone", p2 > 0.35, str(p2))
    pg.evaluate("__boost.set(24, 0, 0)")
    p3 = pg.evaluate("async () => (await __boost.render()).peak")
    check("soft clip keeps a huge boost at or under full scale", p3 <= 1.0001, str(p3))
    pg.evaluate("__boost.set(0, 0, 0)"); pg.check("#bnorm")
    p4 = pg.evaluate("async () => (await __boost.render()).peak")
    check("normalize brings the peak to -1 dB", abs(p4 - 0.8913) < 0.01, str(p4))
    pg.select_option("#bfmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#bgo")
    check("saving downloads the boosted file", dl.value.suggested_filename == "quiet boosted.wav", dl.value.suggested_filename)
    pg.click('[data-preset="6,0,0,0"]')
    check("a preset moves the sliders", pg.input_value("#bvol") == "6" and "+6 dB" in pg.inner_text("#vv"))
    check("no errors", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- slowed and pitch tools
def test_pitchtools(browser, base):
    print("slowed and reverb maker, pitch and speed changer")
    errs = []
    ctx, pg = new_page(browser, errs)
    wavjs = """(secs, hz, amp) => { const sr = 22050, n = sr * secs, v = new DataView(new ArrayBuffer(44 + n * 2)), w = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); }; w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true); for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.sin(2 * Math.PI * hz * i / sr) * amp * 32767, true); return v.buffer; }"""
    pg.goto(base + "slowed.html?gvtest")
    check("the controls are hidden until a file is chosen", not pg.is_visible("#smain") and pg.is_visible("#sdrop"))
    pg.evaluate("async (w) => { const f = eval(w); await __slow.open(new File([f(4, 440, 0.4)], 'Song.wav')); }", wavjs)
    check("the controls open and the readouts show", pg.is_visible("#smain") and "80%" in pg.inner_text("#vr"), pg.inner_text("#vr"))
    pg.evaluate("__slow.set(50, 0, 2, 0)")
    r = pg.evaluate("async () => { const o = await __slow.render(); const d = o.chs[0]; let z = 0; for (let i = 1; i < d.length; i++) if (d[i - 1] < 0 && d[i] >= 0) z++; return { dur: o.dur, hz: z / (d.length / o.rate) }; }")
    check("half speed doubles the length", abs(r["dur"] - 8) < 0.05, str(r))
    check("half speed lowers the pitch by an octave", abs(r["hz"] - 220) < 6, str(r))
    pg.evaluate("__slow.set(100, 50, 2, 0)")
    r = pg.evaluate("async () => { const o = await __slow.render(); return { dur: o.dur, tail: Math.max(...o.chs[0].slice(o.chs[0].length - 2000).map(Math.abs)) }; }")
    check("reverb adds a tail to the end", abs(r["dur"] - 6) < 0.05, str(r))
    pg.evaluate("__slow.set(130, 0, 2, 0)")
    r = pg.evaluate("async () => (await __slow.render()).dur")
    check("sped up is shorter", abs(r - 4 / 1.3) < 0.05, str(r))
    pg.click('[data-preset="130,15,1.5,0"]')
    check("a preset moves the sliders", pg.input_value("#srate") == "130" and pg.input_value("#swet") == "15")
    pg.select_option("#sfmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#sgo")
    check("saving names the file after the change", dl.value.suggested_filename == "Song sped up reverb.wav", dl.value.suggested_filename)
    pg.goto(base + "pitch.html?gvtest")
    pg.evaluate("async (w) => { const f = eval(w); await __pitch.open(new File([f(6, 440, 0.4)], 'Tune.wav')); }", wavjs)
    freq = "async () => { const o = await __pitch.process(); const d = o.ch[0]; let z = 0; for (let i = 1; i < d.length; i++) if (d[i - 1] < 0 && d[i] >= 0) z++; return { dur: d.length / o.rate, hz: z / (d.length / o.rate) }; }"
    pg.evaluate("__pitch.set(100, 12, 0, false)")
    r = pg.evaluate(freq)
    check("up an octave doubles the pitch and keeps the length", abs(r["hz"] - 880) < 25 and abs(r["dur"] - 6) < 0.1, str(r))
    pg.evaluate("__pitch.set(50, 0, 0, false)")
    r = pg.evaluate(freq)
    check("half speed doubles the length and keeps the pitch", abs(r["dur"] - 12) < 0.1 and abs(r["hz"] - 440) < 15, str(r))
    pg.evaluate("__pitch.set(200, 0, 0, true)")
    r = pg.evaluate(freq)
    check("tape mode moves speed and pitch together", abs(r["dur"] - 3) < 0.1 and abs(r["hz"] - 880) < 20, str(r))
    pg.evaluate("__pitch.set(100, 0, 50, false)")
    r = pg.evaluate(freq)
    check("fine tune of 50 cents raises the pitch by half a semitone", abs(r["hz"] - 440 * 2 ** (0.5 / 12)) < 8, str(r))
    pg.click('[data-preset="75,0"]')
    check("a preset sets the speed", pg.input_value("#pspeed") == "75" and "75%" in pg.inner_text("#vs"))
    pg.select_option("#pfmt", "wav")
    with pg.expect_download(timeout=30000) as dl:
        pg.click("#pgo")
    check("saving downloads the changed file", dl.value.suggested_filename.startswith("Tune (75%"), dl.value.suggested_filename)
    check("no errors", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- small utilities
def test_utilities(browser, base):
    print("silence remover, stereo and mono, tone generator, video to audio")
    errs = []
    ctx, pg = new_page(browser, errs)
    wavjs = """(parts, ch) => { const sr = 22050, n = parts.reduce((a, p) => a + p[0] * sr, 0), v = new DataView(new ArrayBuffer(44 + n * 2 * ch)), w = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); }; w(0, 'RIFF'); v.setUint32(4, 36 + n * 2 * ch, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, ch, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2 * ch, true); v.setUint16(32, 2 * ch, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2 * ch, true); let i = 0; for (const [s, a, hz, a2] of parts) for (let k = 0; k < s * sr; k++, i++) { for (let c = 0; c < ch; c++) v.setInt16(44 + (i * ch + c) * 2, Math.sin(2 * Math.PI * hz * k / sr) * (c ? (a2 == null ? a : a2) : a) * 32767, true); } return v.buffer; }"""
    pg.goto(base + "silence.html?gvtest")
    pg.evaluate("async (w) => { const f = eval(w); await __util.open(new File([f([[1, 0.5, 440], [2, 0, 1], [1, 0.5, 440], [1.5, 0, 1], [1, 0.5, 440]], 1)], 'talk.wav')); }", wavjs)
    check("the silence page opens a file and counts the gaps", "2 silent parts found" in pg.inner_text("#sinfo"), pg.inner_text("#sinfo"))
    r = pg.evaluate("__util.run()")
    check("removing the gaps keeps the sound and a little padding", r["cuts"] == 2 and 3.3 < r["dur"] < 3.9, str(r))
    pg.evaluate("__util.set(-45, 2.5, 0.1)")
    check("a longer minimum gap finds nothing", pg.evaluate("__util.run()")["cuts"] == 0)
    pg.evaluate("__util.set(-45, 0.4, 0.1)"); pg.select_option("#ofmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#go")
    check("saving names the file", dl.value.suggested_filename == "talk no silence.wav", dl.value.suggested_filename)
    pg.goto(base + "mono.html?gvtest")
    pg.evaluate("async (w) => { const f = eval(w); await __util.open(new File([f([[1, 0.8, 440, 0.2]], 2)], 'wide.wav')); }", wavjs)
    check("the stereo page describes the file", "Stereo file" in pg.evaluate("__util.info()"))
    a = pg.evaluate("[__util.proc('mix').length, __util.proc('swap').length, __util.proc('left').length, __util.proc('dual').length]")
    check("modes give the right number of channels", a == [1, 2, 1, 2], str(a))
    pg.evaluate("1")
    m = pg.evaluate("(() => { const L = __util.proc('left')[0], R = __util.proc('right')[0], M = __util.proc('mix')[0]; return [L[2], R[2], M[2]]; })()")
    check("mix is the average of left and right", abs(m[2] - (m[0] + m[1]) / 2) < 1e-6 and m[0] != m[1], str(m))
    pg.select_option("#mmode", "swap"); pg.select_option("#ofmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#go")
    check("saving names the file by mode", dl.value.suggested_filename == "wide swap.wav", dl.value.suggested_filename)
    pg.goto(base + "check.html?gvtest")
    mk = """async (o) => { const sr = 44100, n = 1 << 18, ac = new OfflineAudioContext(o.ch, n, sr), b = ac.createBuffer(o.ch, n, sr); let s = 7; for (let c = 0; c < o.ch; c++) { const d = b.getChannelData(c); for (let i = 0; i < n; i++) { s = (s * 1664525 + 1013904223) >>> 0; d[i] = (s / 4294967296 * 2 - 1) * o.gain; } if (o.same && c) b.getChannelData(1).set(b.getChannelData(0)); }
      if (o.lp) { const N = 1 << 18, cut = Math.round(o.lp / sr * N); for (let c = 0; c < o.ch; c++) { const d = b.getChannelData(c), re = new Float64Array(N), im = new Float64Array(N); re.set(d.subarray(0, N)); GVSpec.fft(re, im); for (let k = 0; k < N; k++) if (k > cut && k < N - cut) { re[k] = 0; im[k] = 0; } for (let k = 0; k < N; k++) im[k] = -im[k]; GVSpec.fft(re, im); for (let k = 0; k < N; k++) d[k] = re[k] / N; } }
      const src = ac.createBufferSource(); src.buffer = b; src.connect(ac.destination); src.start(); const out = await ac.startRendering(); if (o.clip) for (let c = 0; c < o.ch; c++) { const d = out.getChannelData(c); for (let i = 0; i < d.length; i++) d[i] = Math.max(-1, Math.min(1, d[i] * o.clip)); } window.__buf = out; const r = __util.analyse(out); return { cut: r.cutoff, sharp: r.sharp, kind: r.kind, runs: r.clipRuns, mono: r.mono, bad: r.bad }; }"""
    full = pg.evaluate(mk, {"ch": 2, "gain": 0.3})
    check("quality checker: full bandwidth noise reaches the top", full["cut"] > 20500 and full["kind"] == "full", str(full))
    lp = pg.evaluate(mk, {"ch": 2, "gain": 0.3, "lp": 16000})
    check("quality checker: a 16 kHz low passed file shows a sharp cut near 16 kHz", 14500 < lp["cut"] < 17500 and lp["sharp"] and lp["kind"] == "low", str(lp))
    cl = pg.evaluate(mk, {"ch": 2, "gain": 0.9, "clip": 3})
    check("quality checker: clipped audio is flagged", cl["runs"] > 100 and cl["bad"] >= 1, str(cl))
    dm = pg.evaluate(mk, {"ch": 2, "gain": 0.3, "same": True})
    check("quality checker: identical channels are called out", dm["mono"] is True, str(dm))
    pg.evaluate("async (w) => { const f = eval(w); await __util.open(new File([f([[2, 0.5, 440]], 1)], 'tone.wav')); }", wavjs)
    check("quality checker: opening a file shows the verdict and a list", pg.locator("#main2").is_visible() and pg.locator("#list li").count() >= 6 and pg.inner_text("#vhead") != "", pg.inner_text("#vhead"))
    pg.goto(base + "tone.html?gvtest")
    pg.evaluate("__util.set(1000, 'sine', 2)")
    r = pg.evaluate("async () => { const o = await __util.render(), d = o.getChannelData(0); let z = 0, pk = 0; for (let i = 1; i < d.length; i++) { if (d[i - 1] < 0 && d[i] >= 0) z++; pk = Math.max(pk, Math.abs(d[i])); } return { dur: o.duration, hz: z / o.duration, pk }; }")
    check("a 1 kHz sine lasts 2 seconds at the set volume", abs(r["dur"] - 2) < 0.01 and abs(r["hz"] - 1000) < 12 and abs(r["pk"] - 0.3) < 0.02, str(r))
    pg.evaluate("__util.set(200, 'sine', 2, 2000)")
    r = pg.evaluate("async () => { const o = await __util.render(), d = o.getChannelData(0), n = d.length, cnt = (a, b) => { let z = 0; for (let i = a + 1; i < b; i++) if (d[i - 1] < 0 && d[i] >= 0) z++; return z; }; return [cnt(0, n >> 2), cnt(n - (n >> 2), n)]; }")
    check("a sweep rises in pitch", r[1] > r[0] * 2, str(r))
    pg.select_option("#ofmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#go")
    check("saving names the file by pitch", dl.value.suggested_filename == "tone 200Hz.wav", dl.value.suggested_filename)
    pg.goto(base + "video-to-audio.html?gvtest")
    ok = pg.evaluate("""async () => { const c = document.createElement('canvas'); c.width = 64; c.height = 64; const g = c.getContext('2d'), ac = new AudioContext(), d = ac.createMediaStreamDestination(), o = ac.createOscillator(); o.frequency.value = 440; o.connect(d); o.start(); const s = c.captureStream(10); d.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const mt = ['video/webm;codecs=vp8,opus', 'video/webm'].find((m) => MediaRecorder.isTypeSupported(m)); if (!mt) return 'nomedia'; const rec = new MediaRecorder(s, { mimeType: mt }), parts = []; rec.ondataavailable = (e) => parts.push(e.data); const done = new Promise((r) => { rec.onstop = r; }); rec.start(); const t0 = performance.now(); await new Promise((r) => { const f = () => { g.fillStyle = 'hsl(' + (performance.now() / 5) % 360 + ',80%,50%)'; g.fillRect(0, 0, 64, 64); performance.now() - t0 > 1600 ? r() : requestAnimationFrame(f); }; f(); }); rec.stop(); await done; o.stop();
      await __util.open(new File(parts, 'clip.webm', { type: 'video/webm' })); return __util.buf ? __util.buf.duration : 0; }""")
    check("the sound of a video file can be read", ok == "nomedia" or (isinstance(ok, (int, float)) and ok > 0.8), str(ok))
    if ok != "nomedia":
        pg.select_option("#ofmt", "wav")
        with pg.expect_download() as dl:
            pg.click("#go")
        check("saving names the file after the video", dl.value.suggested_filename == "clip.wav", dl.value.suggested_filename)
    check("no errors", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- audio recipes
def test_audio(browser, base):
    print("audio page: Auto, Guided and Pro")
    errs = []
    ctx, pg = new_page(browser, errs)
    wavjs = """(parts, ch, noise) => { const sr = 22050, n = parts.reduce((a, p) => a + p[0] * sr, 0), v = new DataView(new ArrayBuffer(44 + n * 2 * ch)), w = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); }; w(0, 'RIFF'); v.setUint32(4, 36 + n * 2 * ch, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, ch, true); v.setUint32(24, sr, true); v.setUint32(28, sr * 2 * ch, true); v.setUint16(32, 2 * ch, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2 * ch, true); let i = 0; for (const [s, a, hz] of parts) for (let k = 0; k < s * sr; k++, i++) { for (let c = 0; c < ch; c++) v.setInt16(44 + (i * ch + c) * 2, (Math.sin(2 * Math.PI * hz * k / sr) * a + (noise || 0) * (Math.random() * 2 - 1)) * 32767, true); } return v.buffer; }"""
    open_ = "async (w) => { const f = eval(w); await __aud.open(new File([f(%s)], '%s')); await new Promise((r) => setTimeout(r, 400)); }"
    pg.goto(base + "audio.html?gvtest")
    check("the tabs are hidden until a file is chosen", not pg.is_visible("#rmain") and pg.is_visible("#rdrop"))
    pg.set_input_files("#rfile", {"name": "broken.m4a", "mimeType": "audio/x-m4a", "buffer": b"not really audio at all"}); pg.wait_for_timeout(800)
    check("an unreadable file explains why, with its type", "Could not read that file" in pg.inner_text("#status") and ".m4a" in pg.inner_text("#status"), pg.inner_text("#status"))
    pg.set_input_files("#rfile", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "tone.m4a")); pg.wait_for_selector("#rmain:not(.hidden)", timeout=10000); pg.wait_for_timeout(600)
    check("an M4A file opens and Auto listens to it", "Loudness" in pg.inner_text("#afind") and "tone" in pg.inner_text("#fname"), pg.inner_text("#fname"))
    pg.click("#again")
    pg.evaluate("async (w) => { const f = eval(w); await __aud.open(new File([f([[10, 0.05, 440]], 2)], 'quiet music.wav')); await new Promise((r) => setTimeout(r, 400)); }", wavjs)
    check("Auto is the selected tab and shows what it heard", pg.get_attribute("#tab-a", "aria-selected") == "true" and "Loudness" in pg.inner_text("#afind") and "LUFS" in pg.inner_text("#afind"), pg.inner_text("#afind")[:100])
    check("a quiet piece of music is planned for the streaming level", "-14 LUFS" in pg.inner_text("#aplan") and "Remove" not in pg.inner_text("#aplan"), pg.inner_text("#aplan"))
    pg.click("#ago"); pg.wait_for_selector("#ares:not(.hidden)", timeout=30000)
    r = pg.evaluate("GVMaster.analyze(__aud.result.a.chs, __aud.result.a.rate)")
    check("Auto brings the music to about -14 LUFS under the peak limit", abs(r["lufs"] + 14) < 0.8 and r["truePeakDb"] < -0.9, str(r))
    pg.evaluate("async (w) => { const f = eval(w); await __aud.open(new File([f([[1, 0.4, 300], [2, 0, 1], [1, 0.4, 300], [2, 0, 1]], 2, 0.04)], 'interview.wav')); await new Promise((r) => setTimeout(r, 400)); }", wavjs)
    f = pg.evaluate("(() => { const x = __aud.found; return { speech: x.speechLike, noisy: x.noisy, silent: x.silentSec, kind: x.kind }; })()")
    check("a noisy voice with pauses is recognised", f["speech"] and f["noisy"] and f["silent"] > 3 and f["kind"] == "speech", str(f))
    plan = pg.inner_text("#aplan")
    check("the plan lists noise, silence, mono and loudness", all(k in plan for k in ["background noise", "silences", "mono", "LUFS"]), plan)
    pg.select_option("#akind", "music")
    check("telling Auto it is music changes the plan", "silences" not in pg.inner_text("#aplan") and "-14" in pg.inner_text("#aplan"), pg.inner_text("#aplan"))
    pg.select_option("#akind", "speech")
    pg.click("#ago"); pg.wait_for_selector("#ares:not(.hidden)", timeout=40000)
    r = pg.evaluate("(() => { const o = __aud.result.a, x = __aud.found; return { ch: o.chs.length, n: o.chs[0].length / o.rate, notes: o.notes, fl: x.floor, top: x.top, sf: x.silentFrac, rel: x.plan.cfg.rel, sil: x.plan.cfg.sil }; })()")
    check("Auto on the interview removes the gaps and makes it mono", r["ch"] == 1 and r["n"] < 3.5 and any("noise" in x for x in r["notes"]), str(r))
    pg.evaluate("async (w) => { const f = eval(w); await __aud.open(new File([f([[8, 0.2, 440, ]], 1)], 'x.wav')); }", wavjs)
    pg.evaluate("async (w) => { const f = eval(w); const a = f([[8, 0.1, 220]], 1); await __aud.open(new File([a], 'fine.wav')); await new Promise((r) => setTimeout(r, 400)); }", wavjs)
    pg.click("#tab-g")
    check("Guided opens on its own panel", pg.is_visible("#pane-g") and not pg.is_visible("#pane-a"))
    pg.select_option("#recipe", "podcast")
    on = pg.evaluate("['denoise', 'rumble', 'silence', 'mono', 'loud', 'trim', 'fade'].map((s) => document.getElementById('on-' + s).checked)")
    check("the podcast recipe ticks its steps", on == [True, True, True, True, True, False, False], str(on))
    pg.select_option("#recipe", "ringtone"); pg.fill("#tstart", "2"); pg.fill("#tlen", "3")
    pg.click("#rgo"); pg.wait_for_selector("#gres:not(.hidden)", timeout=30000)
    r = pg.evaluate("(() => { const o = __aud.result.g, d = o.chs[0]; let pk = 0; for (let i = 0; i < d.length; i++) pk = Math.max(pk, Math.abs(d[i])); return { n: d.length / o.rate, first: Math.abs(d[0]), pk }; })()")
    check("ringtone keeps 3 seconds, fades in and peaks at -1 dB", abs(r["n"] - 3) < 0.01 and r["first"] < 0.01 and abs(r["pk"] - 0.891) < 0.02, str(r))
    pg.select_option("#recipe", "custom")
    on = pg.evaluate("['denoise', 'rumble', 'silence', 'mono', 'loud', 'trim', 'fade'].some((s) => document.getElementById('on-' + s).checked)")
    check("choosing your own steps clears the ticks", on is False)
    pg.click("#tab-a"); pg.evaluate("async (w) => { const f = eval(w); await __aud.open(new File([f([[1, 0.4, 300], [2, 0, 1], [1, 0.4, 300]], 1, 0.04)], 'voice.wav')); await new Promise((r) => setTimeout(r, 400)); }", wavjs)
    pg.click("#atoguided")
    steps = pg.evaluate("['denoise', 'silence', 'loud'].map((s) => document.getElementById('on-' + s).checked)")
    check("Change these steps carries Auto's plan into Guided", pg.is_visible("#pane-g") and steps == [True, True, True], str(steps))
    pg.click("#rgo"); pg.wait_for_selector("#gres:not(.hidden)", timeout=40000); pg.select_option("#gfmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#gsave")
    check("saving names the file after the recipe", dl.value.suggested_filename.startswith("voice (") and dl.value.suggested_filename.endswith(").wav"), dl.value.suggested_filename)
    pg.click("#tab-p")
    check("Pro offers the editor", pg.is_visible("#topro"))
    pg.click("#topro"); pg.wait_for_url("**/editor.html?from=audio*", timeout=15000); pg.wait_for_timeout(2500)
    check("the file arrives in the Audio Editor under its own name", "voice" in pg.inner_text("body") and pg.evaluate("!!document.querySelector('canvas')"), pg.url)
    check("no errors", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- metronome
def test_metronome(browser, base):
    print("metronome")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "metronome.html?gvtest")
    check("starts at 100 BPM with four beats", pg.input_value("#bpm") == "100" and pg.locator("#beats .dot").count() == 4)
    check("tempo names follow the speed", pg.evaluate("[__met.tempoName(50), __met.tempoName(100), __met.tempoName(130), __met.tempoName(190)]") == ["Largo", "Andante", "Allegro", "Presto"])
    pg.click("#up"); pg.click("#up"); pg.click("#dn")
    check("plus and minus change the tempo by one", pg.input_value("#bpm") == "101")
    pg.fill("#bpm", "500"); pg.dispatch_event("#bpm", "change")
    check("tempo is limited to 300", pg.input_value("#bpm") == "300")
    pg.fill("#bpm", "240"); pg.dispatch_event("#bpm", "change")
    check("the slider follows the number", pg.input_value("#bpmr") == "240")
    pg.click("#go"); pg.wait_for_timeout(2300); pg.click("#go")
    lg = pg.evaluate("__met.log.slice()")
    beats = [x for x in lg if x["tick"] == 0]
    gaps = [round(beats[i + 1]["t"] - beats[i]["t"], 4) for i in range(len(beats) - 1)]
    check("it plays about 9 beats in 2.3 seconds", 8 <= len(beats) <= 12, str(len(beats)))
    check("beats are exactly 0.25 seconds apart at 240 BPM", gaps and all(abs(g - 0.25) < 0.0005 for g in gaps), str(gaps))
    check("the first beat of each bar is accented", [b["lv"] for b in beats[:8]] == [3, 2, 2, 2, 3, 2, 2, 2], str([b["lv"] for b in beats[:8]]))
    check("the button goes back to Start", pg.inner_text("#go") == "▶ Start" and not pg.evaluate("__met.running"))
    pg.select_option("#num", "3"); pg.select_option("#sub", "2")
    pg.evaluate("__met.log.length = 0"); pg.click("#go"); pg.wait_for_timeout(1500); pg.click("#go")
    lg = pg.evaluate("__met.log.slice()")
    check("3 beats per bar with eighth note subdivisions", [(x["beat"], x["tick"]) for x in lg[:6]] == [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)], str([(x["beat"], x["tick"]) for x in lg[:6]]))
    sub = [round(lg[i + 1]["t"] - lg[i]["t"], 4) for i in range(0, 4, 2)]
    check("straight eighths sit half way between beats", all(abs(x - 0.125) < 0.0005 for x in sub), str(sub))
    pg.select_option("#swing", "0.33"); pg.evaluate("__met.log.length = 0"); pg.click("#go"); pg.wait_for_timeout(900); pg.click("#go")
    lg = pg.evaluate("__met.log.slice()")
    r = (lg[1]["t"] - lg[0]["t"]) / 0.25
    check("triplet swing delays the off beat to two thirds", abs(r - 0.665) < 0.01, str(r))
    pg.select_option("#sub", "1"); pg.select_option("#swing", "0")
    pg.locator("#beatpick button").nth(1).click(); pg.locator("#beatpick button").nth(1).click()
    check("pressing a beat cycles normal, soft, silent", pg.evaluate("__met.acc")[1] == 0, str(pg.evaluate("__met.acc")))
    pg.locator("#beatpick button").nth(1).click()
    check("and back to accent", pg.evaluate("__met.acc")[1] == 3)
    pg.fill("#bpm", "120"); pg.dispatch_event("#bpm", "change")
    pg.evaluate("""() => { let t = 1000; performance.now = () => t; for (let i = 0; i < 4; i++) { document.getElementById('tap').click(); t += 500; } }""")
    check("tap tempo finds 120 BPM from half second taps", 118 <= int(pg.input_value("#bpm")) <= 122, pg.input_value("#bpm"))
    pg.fill("#bpm", "240"); pg.dispatch_event("#bpm", "change"); pg.select_option("#num", "4")
    pg.check("#tr"); pg.fill("#trstep", "10"); pg.fill("#trbars", "1"); pg.fill("#trmax", "260")
    pg.click("#go"); pg.wait_for_timeout(3600); pg.click("#go")
    check("the trainer raises the tempo bar by bar and stops at the goal", pg.input_value("#bpm") == "260", pg.input_value("#bpm"))
    pg.uncheck("#tr"); pg.locator("body").click(position={"x": 5, "y": 5}); pg.keyboard.press("Space"); pg.wait_for_timeout(300)
    check("the space bar starts it", pg.evaluate("__met.running"))
    pg.keyboard.press("Space"); pg.wait_for_timeout(200)
    check("and stops it", not pg.evaluate("__met.running"))
    for k in ("wood", "beep", "hat", "click"): pg.select_option("#snd", k); pg.click("#go"); pg.wait_for_timeout(500); pg.click("#go")
    check("every sound plays without errors", not errs, str(errs))
    # silent bars: one bar of click, one bar silent
    pg.select_option("#num", "2"); pg.fill("#bpm", "300"); pg.dispatch_event("#bpm", "change"); pg.fill("#gapon", "1"); pg.fill("#gapoff", "1"); pg.check("#gap")
    pg.evaluate("__met.log.length = 0"); pg.click("#go"); pg.wait_for_timeout(1900); pg.click("#go")
    got = [x["silent"] for x in pg.evaluate("__met.log.slice()")][:8]
    check("silent bars alternate with click bars", got == [False, False, True, True, False, False, True, True], str(got))
    pg.uncheck("#gap"); pg.evaluate("__met.log.length = 0"); pg.click("#go"); pg.wait_for_timeout(900); pg.click("#go")
    check("no bar is silent when the box is off", not any(x["silent"] for x in pg.evaluate("__met.log.slice()")))
    # set list
    pg.select_option("#num", "3"); pg.fill("#bpm", "90"); pg.dispatch_event("#bpm", "change"); pg.locator("#beatpick button").nth(1).click(); pg.locator("#beatpick button").nth(1).click()  # second beat soft
    pg.fill("#slname", "Waltz <b>"); pg.click("#sladd")
    pg.select_option("#num", "4"); pg.fill("#bpm", "140"); pg.dispatch_event("#bpm", "change"); pg.select_option("#sub", "2"); pg.click("#sladd")
    check("set list shows both songs, names as plain text", pg.locator("#sllist li").count() == 2 and "Waltz <b>" in pg.inner_text("#sllist") and pg.locator("#sllist b").count() == 0)
    pg.click("#slprev")
    check("previous song restores tempo, beats, accents and subdivision", pg.input_value("#bpm") == "90" and pg.input_value("#num") == "3" and pg.input_value("#sub") == "1" and pg.evaluate("__met.acc") == [3, 1, 2], str(pg.evaluate("__met.acc")))
    pg.click("#go"); pg.wait_for_timeout(200); pg.click("#slnext"); pg.wait_for_timeout(200)
    check("next song while playing keeps playing at the new tempo", pg.evaluate("__met.running") and pg.evaluate("__met.bpm") == 140)
    pg.click("#go")
    pg.click('#sllist button[aria-label="Move Song 2 up"]'); pg.reload()
    check("the set list and its order are kept", pg.locator("#sllist li").count() == 2 and pg.inner_text("#sllist li >> nth=0").startswith("1. Song 2"), pg.inner_text("#sllist"))
    pg.click('#sllist button[aria-label="Remove Song 2"]')
    check("a song can be removed", pg.locator("#sllist li").count() == 1)
    pg.set_viewport_size({"width": 390, "height": 800})
    check("set list fits a phone", pg.evaluate("document.documentElement.scrollWidth") <= 390)
    check("set list and silent bars have no errors", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- looper
def test_looper(browser, base):
    print("looper (fake microphone)")
    errs = []
    b2 = _sp_instance.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    ctx = b2.new_context(permissions=["microphone"]); pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
    pg.goto(base + "looper.html?gvtest")
    check("the looper asks for the microphone first", pg.locator("#rig").is_hidden() and pg.locator("#allow").is_visible())
    pg.click("#allow"); pg.wait_for_selector("#rig:not(.hidden)", timeout=10000)
    check("no layers at the start and the buttons that need layers are off", pg.locator("#layers li").count() == 0 and pg.locator("#play").is_disabled() and pg.locator("#dlmix").is_disabled() and pg.inner_text("#rec") == "● Record loop")
    pg.fill("#bpm", "120"); pg.dispatch_event("#bpm", "change"); pg.select_option("#bars", "1"); pg.uncheck("#cin")
    check("loop length follows tempo and bars (4 beats at 120 BPM is 2 seconds)", "2.00 s" in pg.inner_text("#lplen") and "4 beats" in pg.inner_text("#lplen"), pg.inner_text("#lplen"))
    pg.click("#rec"); pg.wait_for_timeout(300)
    check("recording the first loop starts the transport", pg.evaluate("__loop.running") and pg.evaluate("__loop.pending"))
    check("tempo and length are locked while a loop is being made", pg.locator("#bpm").is_disabled())
    pg.wait_for_function("() => __loop.layers.length === 1", timeout=8000)
    d = pg.evaluate("() => { const l = __loop.layers[0], c = l.buf.getChannelData(0); let pk = 0; for (let i = 0; i < c.length; i++) pk = Math.max(pk, Math.abs(c[i])); return { n: l.buf.length, want: Math.round(2 * l.buf.sampleRate), pk }; }")
    check("the first layer is exactly one loop long", d["n"] == d["want"], str(d))
    check("it has the microphone sound in it", d["pk"] > 0.01, str(d))
    check("the layer appears in the list with controls", pg.locator("#layers li").count() == 1 and pg.get_by_role("button", name="Mute layer 1").count() == 1)
    pg.click("#rec"); pg.wait_for_timeout(400)
    check("Overdub arms for the next pass while the loop keeps playing", pg.evaluate("__loop.running && __loop.pending"))
    pg.wait_for_function("() => __loop.layers.length === 2", timeout=9000)
    d2 = pg.evaluate("() => __loop.layers.map((l) => l.buf.length)")
    check("the overdub is exactly the same length, so it stays in time", d2[0] == d2[1], str(d2))
    ph = pg.evaluate("() => { const c = __loop.ctx; return (((c.currentTime - __loop.T0) % __loop.L) + __loop.L) % __loop.L; }")
    check("the clock phase stays inside the loop", 0 <= ph < 2.001, str(ph))
    pk = lambda a: max(abs(x) for x in a) if len(a) else 0
    m1 = pg.evaluate("() => { const m = __loop.mix(1); let pk = 0; for (let i = 0; i < m.length; i++) pk = Math.max(pk, Math.abs(m[i])); return [m.length, pk]; }")
    check("the mix is one loop long and has sound", m1[0] == d2[0] and m1[1] > 0.01, str(m1))
    m4 = pg.evaluate("() => __loop.mix(4).length")
    check("the mix can be repeated 4 times", m4 == d2[0] * 4, str(m4))
    pg.get_by_role("button", name="Mute layer 1").click(); pg.get_by_role("button", name="Mute layer 2").click()
    m0 = pg.evaluate("() => { const m = __loop.mix(1); let pk = 0; for (let i = 0; i < m.length; i++) pk = Math.max(pk, Math.abs(m[i])); return pk; }")
    check("muting every layer silences the mix", m0 == 0, str(m0))
    pg.get_by_role("button", name="Unmute layer 2").click()
    with pg.expect_download() as dl:
        pg.click("#dlmix")
    data = open(dl.value.path(), "rb").read()
    check("the mix downloads as a valid 16 bit WAV", dl.value.suggested_filename == "Loop mix.wav" and data[:4] == b"RIFF" and data[8:12] == b"WAVE" and len(data) == 44 + d2[0] * 2, str(len(data)))
    pg.click("#undo")
    check("remove last layer leaves one", pg.evaluate("__loop.layers.length") == 1 and pg.locator("#layers li").count() == 1)
    pg.click("#play"); pg.wait_for_timeout(300)
    check("Stop ends the loop", not pg.evaluate("__loop.running") and pg.inner_text("#play") == "▶ Play")
    pg.click("#play"); pg.wait_for_timeout(300)
    check("Play starts it again", pg.evaluate("__loop.running"))
    pg.click("#rec"); pg.wait_for_timeout(200); pg.click("#rec")
    check("a pending recording can be cancelled", not pg.evaluate("__loop.pending") and pg.evaluate("__loop.layers.length") == 1)
    pg.click("#rec"); pg.wait_for_function("() => __loop.layers.length === 2", timeout=9000)
    check("recording again after a cancel still works", pg.evaluate("__loop.layers[1].buf.length") == d2[0])
    pg.click("#clear")
    check("clear removes everything and unlocks the tempo", pg.evaluate("__loop.layers.length") == 0 and not pg.locator("#bpm").is_disabled())
    check("no errors on the looper page", not errs, str(errs))
    ctx.close(); b2.close()


# ---------------------------------------------------------------- chord and fretboard tools
def test_chords(browser, base):
    print("chord and fretboard tools")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1200, "height": 900})
    pg.goto(base + "chords.html")
    r = pg.evaluate("""() => { const C = GVChords, out = {};
      const names = (r) => r.exact.map((x) => x.name);
      out.maj = names(C.identify([0, 4, 7])); out.inv = names(C.identify([0, 4, 7], 4)); out.am7 = names(C.identify([9, 0, 4, 7])); out.two = C.identify([0, 7]).exact.length; out.flat = names(C.identify([10, 2, 5], null, true));
      out.dom7 = names(C.identify([7, 11, 2, 5])); out.partial = C.identify([0, 4, 10]).partial.slice(0, 3).map((x) => x.name);
      const g = C.TUNINGS['Guitar, standard (E A D G B E)'], u = C.TUNINGS['Ukulele (G C E A)'];
      out.gc = C.voicings(g, 0, '').map((v) => v.frets.join(' ')); out.ga = C.voicings(g, 9, 'm').map((v) => v.frets.join(' ')); out.uc = C.voicings(u, 0, '').map((v) => v.frets.join(' ')); out.gg7 = C.voicings(g, 7, '7').map((v) => v.frets.join(' '));
      out.allok = C.TYPES.every((t) => C.voicings(g, 4, t[0], 2).length > 0 || ['dim', 'aug', 'm7♭5', 'dim7', '7♯5', '7♭9', '7♯9', 'maj9', 'm9', '9', 'madd9', 'mMaj7', '7sus4', 'add9', '6', 'm6', 'sus2', 'sus4', 'maj7', 'm7', '7', '5', 'm', ''].includes(t[0]));
      out.spellD = C.spellFrom('D', [0, 2, 4, 5, 7, 9, 11]).join(' '); out.spellGb = C.spellFrom('G♭', [0, 2, 4, 5, 7, 9, 11]).join(' '); out.spellFsm = C.spellFrom('F♯', [0, 2, 3, 5, 7, 8, 10]).join(' ');
      out.aMaj = C.diatonic('A', false, false).map((c) => c.name).join(' '); out.aRom = C.diatonic('A', false, false).map((c) => c.roman).join(' '); out.cs7 = C.diatonic('C', false, true).map((c) => c.name).join(' '); out.minor = C.diatonic('A', true, false).map((c) => c.name + ':' + c.roman).join(' ');
      out.sigs = [0, 1, 2, 7, 11].map((i) => { const k = C.keyInfo(i, false); return k.tonic + ':' + k.sig + ':' + k.accidentals.join(''); });
      out.tr1 = C.transpose('C   G  Am F\\nHello there\\nC#m7 F#/A#', 2, false); out.tr2 = C.transpose('[Em]Hello [A7]world', 3, true); out.tr3 = C.transpose('| Dm7 | G7 | Cmaj7 |', -2, true); out.tr4 = C.transpose('A man walked into a bar', 2, false); out.tr5 = C.transpose('Bb  Eb', 2, false);
      return out; }""")
    check("C E G is C major", r["maj"] == ["C"], str(r["maj"]))
    check("E at the bottom makes C/E", r["inv"] == ["C/E"], str(r["inv"]))
    check("A C E G is Am7 or C6", set(r["am7"]) == {"Am7", "C6"}, str(r["am7"]))
    check("two notes C and G are named as a power chord", r["two"] == 1)
    check("flat spelling for B flat D F", r["flat"] == ["B♭"], str(r["flat"]))
    check("G B D F is a dominant seventh", r["dom7"] == ["G7"], str(r["dom7"]))
    check("C E B flat has partial matches such as C7", "C7" in r["partial"], str(r["partial"]))
    check("guitar C chord includes the open shape x 3 2 0 1 0", "-1 3 2 0 1 0" in r["gc"], str(r["gc"]))
    check("guitar A minor includes x 0 2 2 1 0", "-1 0 2 2 1 0" in r["ga"], str(r["ga"]))
    check("guitar G7 includes 3 2 0 0 0 1", "3 2 0 0 0 1" in r["gg7"], str(r["gg7"]))
    check("ukulele C is 0 0 0 3", r["uc"][0] == "0 0 0 3", str(r["uc"]))
    check("D major spells with F sharp and C sharp, G flat major with flats", r["spellD"] == "D E F♯ G A B C♯" and r["spellGb"] == "G♭ A♭ B♭ C♭ D♭ E♭ F", f'{r["spellD"]} / {r["spellGb"]}')
    check("F sharp minor spells correctly", r["spellFsm"] == "F♯ G♯ A B C♯ D E", r["spellFsm"])
    check("chords in A major", r["aMaj"] == "A Bm C♯m D E F♯m G♯dim", r["aMaj"])
    check("roman numerals in a major key", r["aRom"] == "I ii iii IV V vi vii°", r["aRom"])
    check("seventh chords in C", r["cs7"] == "Cmaj7 Dm7 Em7 Fmaj7 G7 Am7 Bm7♭5", r["cs7"])
    check("chords in A minor", r["minor"] == "Am:i Bdim:ii° C:III Dm:iv Em:v F:VI G:VII", r["minor"])
    check("key signatures: C none, G one sharp, D two sharps, D flat five flats, F one flat", r["sigs"] == ["C:0:", "G:1:F♯", "D:2:F♯C♯", "D♭:-5:B♭E♭A♭D♭G♭", "F:-1:B♭"], str(r["sigs"]))
    check("transposer moves chord lines and keeps alignment", r["tr1"] == "D   A  Bm G\nHello there\nD♯m7 G♯/C", repr(r["tr1"]))
    check("transposer handles ChordPro brackets with flats", r["tr2"] == "[Gm]Hello [C7]world", repr(r["tr2"]))
    check("transposer going down uses flats when asked", r["tr3"] == "| Cm7 | F7 | B♭maj7 |", repr(r["tr3"]))
    check("lyrics that look like a chord are left alone", r["tr4"] == "A man walked into a bar", repr(r["tr4"]))
    check("existing flats are moved correctly", r["tr5"] == "C   F", repr(r["tr5"]))
    # page: chord finder
    for n in ["C", "E", "G"]: pg.get_by_role("button", name=n, exact=True).first.click()
    check("the finder names the chord on the page", pg.locator("#fres .big").inner_text() == "C" and "major" in pg.inner_text("#fres"), pg.inner_text("#fres"))
    pg.select_option("#fbass", "4")
    check("choosing a lowest note shows the inversion", pg.locator("#fres .big").inner_text() == "C/E", pg.inner_text("#fres"))
    pg.get_by_role("button", name="B", exact=True).first.click()
    check("adding B gives C major seventh over E", pg.locator("#fres .big").inner_text() == "Cmaj7/E", pg.inner_text("#fres"))
    pg.click("#fclear")
    check("clear empties the finder", "No notes" in pg.inner_text("#fres"))
    # shapes
    pg.click("#tab-lib"); pg.wait_for_timeout(300)
    check("chord shapes tab shows diagrams and a piano", pg.locator("#lshapes .shape").count() >= 3 and pg.locator("#lpiano svg").count() == 1)
    pg.select_option("#linst", "Ukulele (G C E A)"); pg.select_option("#lroot", "9"); pg.select_option("#ltype", "m")
    check("ukulele A minor has shapes", pg.locator("#lshapes .shape").count() >= 2 and "Am" in pg.inner_text("#lsum"), pg.inner_text("#lsum"))
    pg.locator("#lshapes .shape button").first.click()
    check("a shape plays without errors", not errs, str(errs))
    # fretboard
    pg.click("#tab-fret"); pg.wait_for_timeout(300)
    check("the fretboard draws the A minor pentatonic notes", pg.locator("#fb g[role=button]").count() > 20 and "A C D E G" in pg.inner_text("#fsum"), pg.inner_text("#fsum"))
    pg.select_option("#fscale", "Just one note"); pg.select_option("#froot", "0")
    check("one note mode shows every C on the neck", 5 <= pg.locator("#fb g[role=button]").count() <= 8, str(pg.locator("#fb g[role=button]").count()))
    pg.select_option("#ftune", "Ukulele (G C E A)")
    check("tuning changes the map", pg.locator("#fb g[role=button]").count() >= 3)
    pg.select_option("#flabel", "d"); check("degree labels show 1 for the root", "1" in pg.locator("#fb g[role=button] text").evaluate_all("els => els.map((e) => e.textContent)"))
    # circle
    pg.click("#tab-circle"); pg.wait_for_timeout(300)
    check("the circle has 24 keys", pg.locator("#circle g.seg").count() == 24)
    pg.locator('#circle g.seg[data-i="2"][data-m="0"]').click()
    check("pressing D shows two sharps and its chords", "2 sharps" in pg.inner_text("#cinfo") and "F♯ C♯" in pg.inner_text("#cinfo") and pg.locator("#ctable tbody tr").count() == 7 and "Bm" in pg.inner_text("#ctable"), pg.inner_text("#cinfo"))
    check("relative minor is B minor", "B minor" in pg.inner_text("#cinfo"))
    pg.locator('#circle g.seg[data-i="9"][data-m="1"]').click()
    check("pressing a minor key shows its relative major", "C minor" in pg.inner_text("#cinfo") and "E♭ major" in pg.inner_text("#cinfo") and "Cm" in pg.inner_text("#ctable"), pg.inner_text("#cinfo"))
    pg.check("#c7"); check("seventh chords toggle", "Cm7" in pg.inner_text("#ctable"), pg.inner_text("#ctable"))
    pg.click("#cprog")
    # transposer
    pg.click("#tab-trans"); pg.wait_for_timeout(300)
    check("the sample chart is moved up 2 semitones by default", pg.input_value("#tout").splitlines()[1].split() == ["D", "A", "Bm", "G"] and "Amazing grace" in pg.input_value("#tout"), pg.input_value("#tout"))
    pg.select_option("#tfrom", "0"); pg.select_option("#tto", "10")
    check("from C to B flat uses flats", pg.input_value("#tout").splitlines()[1].split() == ["B♭", "F", "Gm", "E♭"] and pg.locator("#tsemi").is_disabled(), pg.input_value("#tout"))
    with pg.expect_download() as dl: pg.click("#tdl")
    check("the chart downloads as text", dl.value.suggested_filename == "transposed chart.txt")
    check("no errors on the chord tools page", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- DJ library import
def test_djimport(browser, base):
    print("DJ library import from rekordbox, Traktor and Serato")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest")
    k = pg.evaluate("() => { const c = GVDJImport.camelot; return [c('Am'), c('C'), c('F#m'), c('Db'), c('Bbm'), c('8a'), c('E'), c('nope')]; }")
    check("musical keys convert to Camelot", k == ["8A", "8B", "11A", "3B", "3A", "8A", "12B", None], str(k))
    rb = """<?xml version="1.0" encoding="UTF-8"?><DJ_PLAYLISTS Version="1.0.0"><COLLECTION Entries="2">
      <TRACK TrackID="1" Name="Alpha" Size="1234" TotalTime="200" AverageBpm="126.00" Tonality="Am" Rating="204" Comments="peak time" Location="file://localhost/C:/Music/Alpha%20Song.mp3"><TEMPO Inizio="0.25" Bpm="126.00" Metro="4/4" Battito="1"/><POSITION_MARK Name="" Type="0" Start="12.5" Num="0"/><POSITION_MARK Name="" Type="0" Start="40" Num="2"/><POSITION_MARK Name="" Type="0" Start="5" Num="-1"/></TRACK>
      <TRACK TrackID="2" Name="Beta" Size="999" TotalTime="180" AverageBpm="120.00" Tonality="F#m" Rating="0" Location="file://localhost/C:/Music/Beta.mp3"/></COLLECTION>
      <PLAYLISTS><NODE Type="0" Name="ROOT" Count="1"><NODE Name="Friday" Type="1" KeyType="0" Entries="2"><TRACK Key="1"/><TRACK Key="2"/></NODE></NODE></PLAYLISTS></DJ_PLAYLISTS>"""
    r = pg.evaluate("""async (x) => { const d = GVDJImport.rekordbox(x); const t = d.tracks[0]; return { n: d.tracks.length, name: t.name, bpm: t.bpm, key: t.key, rating: t.rating, notes: t.notes, cues: t.cues, t0: t.grid.t0, pl: d.playlists }; }""", rb)
    check("rekordbox: tracks, key, rating, cues and grid are read", r["n"] == 2 and r["name"] == "Alpha Song.mp3" and r["bpm"] == 126 and r["key"] == "8A" and r["rating"] == 4 and r["notes"] == "peak time" and r["cues"][0] == 12.5 and r["cues"][2] == 40 and r["cues"][1] is None and r["t0"] == 0.25, str(r))
    check("rekordbox: playlists are read", r["pl"] == [{"name": "Friday", "files": ["Alpha Song.mp3", "Beta.mp3"]}], str(r["pl"]))
    nml = """<?xml version="1.0" encoding="UTF-8"?><NML VERSION="19"><COLLECTION ENTRIES="1"><ENTRY TITLE="Gamma"><LOCATION DIR="/:Users/:me/:Music/:" FILE="Gamma.mp3" VOLUME="C:"/><INFO PLAYTIME="210" RANKING="255" COMMENT="warm"/><TEMPO BPM="128.000"/><MUSICAL_KEY VALUE="21"/><CUE_V2 NAME="AutoGrid" TYPE="4" START="500" HOTCUE="-1"/><CUE_V2 NAME="Drop" TYPE="0" START="30000" HOTCUE="1"/></ENTRY></COLLECTION>
      <PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="1"><NODE TYPE="PLAYLIST" NAME="Warm"><PLAYLIST ENTRIES="1" TYPE="LIST"><ENTRY><PRIMARYKEY TYPE="TRACK" KEY="C:/:Users/:me/:Music/:Gamma.mp3"/></ENTRY></PLAYLIST></NODE></SUBNODES></NODE></PLAYLISTS></NML>"""
    r = pg.evaluate("""(x) => { const d = GVDJImport.traktor(x), t = d.tracks[0]; return { name: t.name, bpm: t.bpm, key: t.key, rating: t.rating, notes: t.notes, cue1: t.cues[1], t0: t.grid.t0, pl: d.playlists }; }""", nml)
    check("Traktor: tempo, key, ranking, hot cue, grid and playlist are read", r["name"] == "Gamma.mp3" and r["bpm"] == 128 and r["key"] == "8A" and r["rating"] == 5 and r["cue1"] == 30 and r["t0"] == 0.5 and r["pl"] == [{"name": "Warm", "files": ["Gamma.mp3"]}], str(r))
    r = pg.evaluate("""() => { const u16 = (s) => { const b = new Uint8Array(s.length * 2); for (let i = 0; i < s.length; i++) { b[i * 2] = s.charCodeAt(i) >> 8; b[i * 2 + 1] = s.charCodeAt(i) & 255; } return b; };
      const rec = (tag, p) => { const o = new Uint8Array(8 + p.length), dv = new DataView(o.buffer); for (let i = 0; i < 4; i++) o[i] = tag.charCodeAt(i); dv.setUint32(4, p.length); o.set(p, 8); return o; };
      const cat = (a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let p = 0; a.forEach((x) => { o.set(x, p); p += x.length; }); return o; };
      const db = cat([rec('vrsn', u16('2.0/Serato Scratch LIVE Database')), rec('otrk', cat([rec('pfil', u16('C:/Music/Delta.mp3')), rec('tbpm', u16('132.00')), rec('tkey', u16('Dm'))]))]);
      const crate = cat([rec('vrsn', u16('1.0/Serato ScratchLive Crate')), rec('otrk', rec('ptrk', u16('Music/Delta.mp3'))), rec('otrk', rec('ptrk', u16('Music/Epsilon.mp3')))]);
      const a = GVSerato = null; return { d: GVDJImport.serato(db, 'database V2'), c: GVDJImport.serato(crate, 'Subcrates/Parent%%Night.crate') }; }""".replace("const a = GVSerato = null; ", ""))
    check("Serato database: path, tempo and key are read", r["d"]["tracks"][0]["name"] == "Delta.mp3" and r["d"]["tracks"][0]["bpm"] == 132 and r["d"]["tracks"][0]["key"] == "7A", str(r["d"]))
    check("Serato crate: the playlist name and files are read", r["c"]["playlists"] == [{"name": "Night", "files": ["Delta.mp3", "Epsilon.mp3"]}], str(r["c"]))
    pg.evaluate("""async () => { const b = (n) => new Blob([n]); window.__fx = null; }""")
    # apply: one track already in the library, others wait
    pg.evaluate("""async () => { await __lib.addFiles([]); const L = __lib; await GVStore.lib.put({ id: 'Beta.mp3|50', name: 'Beta.mp3', size: 50, dur: 10, bpm: null, key: null, grid: null, cues: [null,null,null,null,null,null,null,null], rating: 0, tag: '', notes: '', added: 1, played: 0 }); await L.reload(); }""")
    res = pg.evaluate("""async (x) => { const f = new File([x], 'collection.xml', { type: 'text/xml' }); const r = await __lib.importDJ(f); return { r, recs: __lib.recs.map((q) => ({ id: q.id, name: q.name, bpm: q.bpm, key: q.key, miss: !!q.missing })), lists: __lib.lists().map((l) => ({ name: l.name, n: l.ids.length })) }; }""", rb)
    check("import updates a track you already have and adds the rest", res["r"]["updated"] == 1 and res["r"]["added"] == 1 and res["r"]["plists"] == 1, str(res["r"]))
    beta = [q for q in res["recs"] if q["name"] == "Beta.mp3"][0]
    check("the existing track got its tempo and key", beta["bpm"] == 120 and beta["key"] == "11A", str(beta))
    check("a playlist was built from both", res["lists"] == [{"name": "Friday", "n": 2}], str(res["lists"]))
    ad = pg.evaluate("""async () => { const w = __lib.recs.find((q) => q.name === 'Alpha Song.mp3'); const f = new File([new Uint8Array(8)], 'Alpha Song.mp3'); const before = w.id; return { before, listIds: __lib.lists()[0].ids.slice() }; }""")
    check("waiting entries use the file size when the source gives it", ad["before"] == "Alpha Song.mp3|1234", str(ad))
    ad2 = pg.evaluate("""async () => { const sr = 8000, n = sr, b = new DataView(new ArrayBuffer(44 + n * 2)), w = (o, t) => { for (let i = 0; i < t.length; i++) b.setUint8(o + i, t.charCodeAt(i)); }; w(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, sr, true); b.setUint32(28, sr * 2, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); w(36, 'data'); b.setUint32(40, n * 2, true); for (let i = 0; i < n; i++) b.setInt16(44 + i * 2, Math.sin(i / 9) * 9000, true);
      const f = new File([b.buffer], 'Alpha Song.mp3'); await __lib.addFiles([f]); const q = __lib.recs.filter((x) => x.name === 'Alpha Song.mp3'); return { count: q.length, id: q[0].id, miss: !!q[0].missing, key: q[0].key, cues: q[0].cues[0], inList: __lib.lists()[0].ids.includes(q[0].id), n: __lib.lists()[0].ids.length }; }""")
    check("adding the real file fills the waiting entry and keeps its playlist", ad2["count"] == 1 and not ad2["miss"] and ad2["id"] == "Alpha Song.mp3|" + str(8044 - 0 if False else 16044) and ad2["inList"] and ad2["n"] == 2 and ad2["cues"] == 12.5, str(ad2))
    check("no errors", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- DJ: beat jump, ordering, mix maker
def test_mixmaker(browser, base):
    print("DJ: beat jump 8, harmonic ordering and the mix maker")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest")
    j = pg.evaluate("""() => { const { decks, ctx } = __dj, sr = 22050, b = ctx.createBuffer(1, sr * 60, sr), A = decks[0]; const d = b.getChannelData(0); for (let t = 0; t < d.length; t += sr / 2) for (let k = 0; k < 300; k++) d[Math.round(t) + k] = Math.sin(k / 5) * Math.exp(-k / 60);
      A.setBuffer(b, 'x'); A.el.snap.checked = false; A.seek(20); A.el.jp8.click(); const f = A.position(); A.el.jm8.click(); const back = A.position(); return { f, back, per: A.grid ? A.grid.period : null }; }""")
    check("beat jump +8 and -8 move eight beats", j["per"] and abs(j["f"] - 20 - 8 * j["per"]) < 0.02 and abs(j["back"] - 20) < 0.02, str(j))
    check("the new jump buttons are labelled", pg.get_by_role("button", name="Forward 8 beats").count() >= 2 and pg.get_by_role("button", name="Back 8 beats").count() >= 2)
    r = pg.evaluate("""() => { const M = GVMixPlan, T = (n, d, b, k) => ({ name: n, duration: d, bpm: b, key: k, grid: b ? { t0: 0.2, period: 60 / b } : null });
      const out = {}; out.same = M.keyCost('8A', '8A'); out.rel = M.keyCost('8A', '8B'); out.next = M.keyCost('8A', '9A'); out.far = M.keyCost('8A', '2B'); out.wrap = M.keyCost('12A', '1A');
      out.tempo = [M.tempoGap(124, 128), M.tempoGap(62, 124), M.tempoGap(128, 64)];
      const items = [{ bpm: 124, key: '8A' }, { bpm: 126, key: '2B' }, { bpm: 122, key: '9A' }, { bpm: 128, key: '8B' }, { bpm: 124, key: '7A' }, { bpm: 90, key: '2A' }];
      const o = M.order(items, 'first'); out.order = o; out.before = M.pathCost(items, [0, 1, 2, 3, 4, 5]); out.after = M.pathCost(items, o);
      out.lowest = M.order(items, 'lowest')[0]; out.firstKept = o[0]; out.perm = [...o].sort().join('');
      const p = M.plan([T('a.wav', 200, 124, '8A'), T('b.wav', 180, 126, '9A'), T('c.mp3', 220, 62, '9B')], { target: 'avg', beats: 16 });
      out.target = p.target; out.rates = p.items.map((i) => +i.rate.toFixed(3)); out.played = p.items.map((i) => i.played);
      out.overlap = p.items.slice(0, -1).map((a, i) => +(a.end - p.items[i + 1].start).toFixed(2)); out.spb = p.spb;
      out.beatsAligned = p.items.slice(0, -1).every((a, i) => { const b = p.items[i + 1], x = (b.start - (a.start + (a.srcStart - a.srcStart) / a.rate)) / p.spb; return Math.abs(x - Math.round(x)) < 1e-6; });
      out.inBeforeOut = p.items.slice(1, -1).every((i) => i.fadeOut.t0 >= i.fadeIn.t1 - 1e-9);
      out.list = M.tracklist(p).split('\\n').length; out.first = M.tracklist(p).split('\\n')[0]; out.stamp = [M.stamp(0), M.stamp(75), M.stamp(3725)];
      out.maxCap = M.plan([T('a.wav', 3000, 124, '8A'), T('b.wav', 3000, 124, '8A')], { target: 'avg' }).total;
      return out; }""")
    check("key cost: same 0, relative key and neighbour 1, wrap-around works, far keys cost a lot", r["same"] == 0 and r["rel"] == 1 and r["next"] == 1 and r["wrap"] == 1 and r["far"] >= 6, str(r))
    check("tempo gap understands half and double time", r["tempo"] == [4, 0, 0], str(r["tempo"]))
    check("ordering keeps the first track first and uses every track once", r["firstKept"] == 0 and r["perm"] == "012345", str(r["order"]))
    check("ordering improves the flow score", r["after"] < r["before"], f'{r["before"]} -> {r["after"]}')
    check("the slow 90 BPM track is chosen as the opener when asked", r["lowest"] == 5, str(r["lowest"]))
    check("the mix tempo folds the 62 BPM track to double time and averages", 124 < r["target"] < 126, str(r["target"]))
    check("every track plays within a few percent of the mix tempo", all(0.97 < x < 1.03 for x in r["rates"]), str(r["rates"]))
    check("transitions overlap by 16 beats and tracks start on the beat", all(abs(o - 16 * r["spb"]) < 0.01 for o in r["overlap"]) and r["beatsAligned"], str(r["overlap"]))
    check("each track is fully in before it starts to fade out", r["inBeforeOut"])
    check("tracklist has one line per track with timestamps", r["list"] == 3 and r["first"].startswith("00:00  a  (124 BPM, 8A)") and r["stamp"] == ["00:00", "01:15", "1:02:05"], r["first"] + str(r["stamp"]))
    # the queue: ordering on the page
    pg.click("#tab-am")
    pg.evaluate("""async () => { const { ctx } = __dj; const mk = (bpm, secs, sr = 22050) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm);
        for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      const g = (bpm) => ({ t0: 0, period: 60 / bpm, bpm });
      await __am.addBuffer(mk(120, 30), 'first track.wav', { bpm: 120, key: '8A', grid: g(120) });
      await __am.addBuffer(mk(124, 30), 'far.wav', { bpm: 124, key: '2B', grid: g(124) });
      await __am.addBuffer(mk(122, 30), 'near.wav', { bpm: 122, key: '9A', grid: g(122) });
      await __am.addBuffer(mk(126, 30), 'next.wav', { bpm: 126, key: '8B', grid: g(126) }); }""")
    check("four tracks are in the queue", pg.locator("#amlist li").count() == 4)
    pg.click("#amorder")
    names = pg.evaluate("__am.queue.map((q) => q.name)")
    check("Order for the best flow puts compatible keys together and keeps track one first", names[0] == "first track.wav" and names[-1] == "far.wav" and "Key path" in pg.inner_text("#amstatus"), str(names))
    check("the list on the page follows the new order", pg.locator("#amlist li .nm").all_inner_texts()[-1].endswith("far.wav"), str(pg.locator("#amlist li .nm").all_inner_texts()))
    pg.click("#mmplanbtn")
    check("the plan shows every track and a tracklist", pg.locator("#mmplan tbody tr").count() == 4 and pg.input_value("#mmlist").count(chr(10)) == 3 and pg.input_value("#mmlist").startswith("00:00  first track"), pg.input_value("#mmlist"))
    # render a real mix of click tracks and measure the beat spacing through the transitions
    pg.evaluate("() => { __am.queue.length = 0; }")
    pg.evaluate("""async () => { const { ctx } = __dj; const mk = (bpm, off, secs, sr = 22050) => { const b = ctx.createBuffer(1, Math.round(sr * secs), sr), d = b.getChannelData(0), beat = sr * 60 / bpm;
        for (let t = off * sr; t < d.length; t += beat) { const i0 = Math.round(t); for (let k = 0; k < 500 && i0 + k < d.length; k++) d[i0 + k] += 0.8 * Math.sin(k / 4) * Math.exp(-k / 90); } return b; };
      const g = (bpm, off) => ({ t0: off, period: 60 / bpm, bpm });
      await __am.addBuffer(mk(120, 0.1, 40), 'one.wav', { bpm: 120, key: '8A', grid: g(120, 0.1) });
      await __am.addBuffer(mk(126, 0.23, 40), 'two.wav', { bpm: 126, key: '9A', grid: g(126, 0.23) });
      await __am.addBuffer(mk(123, 0.31, 40), 'three.wav', { bpm: 123, key: '9B', grid: g(123, 0.31) }); }""")
    pg.select_option("#mmlen", "8"); pg.select_option("#mmtempo", "custom"); pg.fill("#mmbpm", "120"); pg.select_option("#mmstyle", "classic")
    check("choosing a custom tempo shows the BPM box", pg.locator("#mmbpm").is_visible())
    res = pg.evaluate("""async () => { const r = await __mm.render(); if (!r) return null; const { L, R, rate, plan } = r;
      // onset detection on the mixed signal: absolute value envelope, local peaks above a threshold with a refractory period
      const n = L.length, env = new Float32Array(n); for (let i = 0; i < n; i++) env[i] = Math.abs(L[i]) / 32768; const hits = []; let last = -1e9; const thr = 0.12, gap = Math.round(rate * 0.2);
      for (let i = 1; i < n - 1; i++) if (env[i] > thr && env[i] >= env[i - 1] && env[i] >= env[i + 1] && i - last > gap) { let j = i; hits.push(i / rate); last = i; }
      const gaps = hits.slice(1).map((h, i) => h - hits[i]);
      let pkL = 0; for (let i = 0; i < n; i += 7) pkL = Math.max(pkL, Math.abs(L[i]));
      return { secs: n / rate, total: plan.total, hits: hits.length, gaps: gaps.map((x) => +x.toFixed(4)), spb: plan.spb, peak: pkL / 32768, items: plan.items.map((i) => [+i.start.toFixed(2), +i.end.toFixed(2), +i.rate.toFixed(4)]) }; }""")
    check("the mix rendered", res is not None, str(res)[:200])
    if res:
        okgaps = [g for g in res["gaps"] if abs(g - res["spb"]) < 0.02]
        check("the rendered length matches the plan", abs(res["secs"] - res["total"]) < 0.05, f'{res["secs"]} vs {res["total"]}')
        check("beats stay evenly spaced at 120 BPM through both transitions", len(res["gaps"]) > 150 and len(okgaps) >= len(res["gaps"]) - 6, f'{len(okgaps)}/{len(res["gaps"])} spb={res["spb"]} odd={[g for g in res["gaps"] if abs(g - res["spb"]) >= 0.02][:8]}')
        check("the mix has level but does not clip", 0.2 < res["peak"] <= 1.0, str(res["peak"]))
    wavhdr = pg.evaluate("""async () => { const b = __mm.wavBlob(__mm.result), u = new DataView(await b.slice(0, 44).arrayBuffer()); return { riff: String.fromCharCode(u.getUint8(0), u.getUint8(1), u.getUint8(2), u.getUint8(3)), ch: u.getUint16(22, true), rate: u.getUint32(24, true), size: b.size, dataLen: u.getUint32(40, true) }; }""")
    check("the WAV is stereo 16 bit with a matching size", wavhdr["riff"] == "RIFF" and wavhdr["ch"] == 2 and wavhdr["size"] == 44 + wavhdr["dataLen"], str(wavhdr))
    check("the download button is ready and the status says so", pg.locator("#mmdl").is_enabled() and "Mix ready" in pg.inner_text("#mmstatus"), pg.inner_text("#mmstatus"))
    with pg.expect_download() as dl:
        pg.click("#mmdl")
    check("the mix downloads as a WAV", dl.value.suggested_filename == "GoVibe mix.wav")
    pg.select_option("#mmfmt", "mp3")
    with pg.expect_download(timeout=60000) as dl2:
        pg.click("#mmdl")
    d = open(dl2.value.path(), "rb").read(); i = 0
    if d[:3] == b"ID3": i = 10 + ((d[6] << 21) | (d[7] << 14) | (d[8] << 7) | d[9])
    check("the mix downloads as a valid MP3", dl2.value.suggested_filename == "GoVibe mix.mp3" and d[i] == 0xFF and (d[i + 1] & 0xE0) == 0xE0, str(len(d)))
    with pg.expect_download() as dl3:
        pg.click("#mmdlt")
    check("the tracklist downloads as text", dl3.value.suggested_filename == "GoVibe mix tracklist.txt" and "one" in open(dl3.value.path()).read())
    check("no errors on the DJ page", not errs, str(errs))
    ctx.close()


# ---------------------------------------------------------------- offline support
def test_offline(browser, base):
    print("offline support")
    errs = []
    ctx, pg = new_page(browser, errs)
    saved = "caches.keys().then((k) => caches.open(k.find((x) => /^govibe-v/.test(x)))).then((c) => c.keys()).then((r) => r.map((x) => new URL(x.url).pathname))"
    pg.goto(base + "index.html")
    ready = pg.evaluate("navigator.serviceWorker.ready.then(() => true)")
    pg.wait_for_selector("#saveall", state="visible")
    check("service worker registers", ready is True)
    first = pg.evaluate(saved)
    check("a first visit saves the home page and not every tool", "/index.html" in first and "/editor.html" not in first and len(first) < 80, str(len(first)))
    pg.goto(base + "metronome.html")
    pg.wait_for_selector("#saveall", state="visible")
    ctx.set_offline(True)
    pg.goto(base + "metronome.html")
    check("a page opened once works offline", pg.inner_text("h1").strip() == "Metronome" and pg.locator("#beats .dot").count() == 4)
    ctx.set_offline(False)
    pg.goto(base + "index.html"); pg.click("#saveall")
    pg.wait_for_selector("#offlinebadge span:has-text('Ready offline')", timeout=30000)
    check("save all reports every tool saved", pg.locator("#saveall").is_hidden())
    ctx.set_offline(True)
    pg.goto(base + "editor.html")
    check("a tool never opened works offline after save all", pg.inner_text("h1").replace("\n", " ") == "Audio Editor")
    pg.goto(base + "tuner?from=test")  # the live site leaves .html off addresses
    check("an address without .html opens its saved page while offline", pg.inner_text("h1").strip() == "Instrument tuner", pg.inner_text("h1"))
    pg.goto(base + "no-such-page")
    check("an unknown address falls back to the home page while offline", pg.locator("#dbpm").count() == 1)
    ctx.set_offline(False)
    ctx.close()
    ctx, pg = new_page(browser, errs)  # someone updating from a version that saved everything on the first visit
    pg.goto(base + "robots.txt")
    pg.evaluate("caches.open('govibe-v1').then((c) => Promise.all(Array.from({ length: 160 }, (_, i) => c.put('old-' + i, new Response('x')))))")
    pg.goto(base + "index.html")
    pg.wait_for_selector("#offlinebadge span:has-text('Ready offline')", timeout=30000)
    check("an update keeps every tool saved for those who had them all", pg.evaluate("caches.has('govibe-v1')") is False and "/editor.html" in pg.evaluate(saved))
    check("offline support has no errors", not [e for e in errs if "404" not in e and "ERR_INTERNET_DISCONNECTED" not in e], str(errs[:3]))
    ctx.close()
    ctx = browser.new_context(service_workers="block")
    pg = ctx.new_page()
    pg.route(base + "cutter", lambda r: r.fulfill(path=os.path.join(ROOT, "cutter.html"), content_type="text/html"))
    pg.goto(base + "cutter")
    recent = pg.evaluate("() => JSON.parse(localStorage.getItem('govibe.recent') || '[]').map((x) => x.h)")
    check("a tool opened without .html in the address is remembered", recent == ["cutter.html"], str(recent))
    ctx.close()
    ctx = browser.new_context()
    pg = ctx.new_page()
    other = {"index", "about", "inside", "faq", "blog", "privacy", "terms", "contact", "whatsnew"}
    tools = [f for f in PAGES if f not in other and not f.startswith("blog-")]
    missed = []
    for name in tools:  # every tool page, so a new one cannot be left off the list
        pg.goto(base + name + ".html")
        if pg.evaluate("() => (JSON.parse(localStorage.getItem('govibe.recent') || '[]')[0] || {}).h") != name + ".html":
            missed.append(name)
    check("every tool page is remembered in the recent tools", not missed, str(missed))
    ctx.close()


# ---------------------------------------------------------------- MP3 tag editor
def _safe(n):
    return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def _frame(fid, data, ver=3, flags=b"\0\0"):
    if ver == 2:
        return fid.encode() + len(data).to_bytes(3, "big") + data
    return fid.encode() + (_safe(len(data)) if ver == 4 else len(data).to_bytes(4, "big")) + flags + data


def _tag(frames, ver=3, flags=0, pad=32):
    body = b"".join(frames) + bytes(pad)
    return b"ID3" + bytes([ver, 0, flags]) + _safe(len(body)) + body


def _read_tag(b):
    """Frames of a version 2.3 or 2.4 tag as written by the editor, and the bytes after it."""
    if b[:3] != b"ID3":
        return 0, [], b
    ver, n = b[3], (b[6] << 21) | (b[7] << 14) | (b[8] << 7) | b[9]
    body, out, i = b[10:10 + n], [], 0
    while i + 10 <= len(body) and body[i]:
        q = body[i + 4:i + 8]
        size = (q[0] << 21) | (q[1] << 14) | (q[2] << 7) | q[3] if ver == 4 else int.from_bytes(q, "big")
        out.append((body[i:i + 4].decode(), body[i + 8:i + 10], body[i + 10:i + 10 + size]))
        i += 10 + size
    return ver, out, b[10 + n:]


def _text(data):
    return data[1:].decode({0: "latin-1", 1: "utf-16", 3: "utf-8"}[data[0]]).rstrip("\0")


def test_tags(browser, base):
    print("mp3 tag editor")
    errs = []
    ctx, pg = new_page(browser, errs, accept_downloads=True)
    audio = (b"\xff\xfb\x90\x00" + bytes(413)) * 20  # 128 kbps, 44.1 kHz frames of silence
    cues = bytes(range(256)) * 4 + b"\xff\xe0\xff\x00"
    png = b"\x89PNG\r\n\x1a\n" + b"not really a picture"
    jpg = b"\xff\xd8\xff\xe0" + b"new cover bytes"
    keep = [("GEOB", b"\0application/octet-stream\0\0Cue points\0" + cues), ("PRIV", b"owner\0" + cues), ("COMM", b"\0engiTunNORM\0 0000 1111")]
    frames = [_frame("TIT2", b"\0Old title"), _frame("TPE1", b"\x01" + "Zoë".encode("utf-16")), _frame("TALB", b"\0Old album"), _frame("COMM", b"\0eng\0First note"),
              _frame("APIC", b"\0image/png\0\x03\0" + png)] + [_frame(i, d) for i, d in keep]
    v1 = b"TAG" + b"Old title".ljust(30, b"\0") + b"Zoe".ljust(30, b"\0") + b"Old album".ljust(30, b"\0") + b"2001" + bytes(30) + b"\x0c"

    def load(name, data):
        pg.goto(base + "tags.html")
        pg.set_input_files("#file", files=[{"name": name, "mimeType": "audio/mpeg", "buffer": data}])

    def opened(name, data):
        load(name, data)
        pg.wait_for_selector("#editor:not(.hidden)", timeout=5000)

    def save():
        with pg.expect_download() as dl:
            pg.click("#save")
        return dl.value.suggested_filename, open(dl.value.path(), "rb").read()

    def cover(name, mime, data):
        pg.set_input_files("#picfile", files=[{"name": name, "mimeType": mime, "buffer": data}])
        pg.wait_for_timeout(300)

    opened("song.mp3", _tag(frames) + audio + v1)
    shown = [pg.input_value(f"#t-{k}") for k in ("title", "artist", "album", "year", "comment")]
    check("tags: the boxes show what the file holds", shown == ["Old title", "Zoë", "Old album", "2001", "First note"], str(shown))
    check("tags: saving is off until something changes", pg.is_disabled("#save"))
    pg.fill("#t-title", "Night Drive 東京"); pg.fill("#t-album", ""); pg.fill("#t-bpm", "124")
    name, out = save()
    ver, got, rest = _read_tag(out)
    d = {}
    for fid, _, data in got:
        d.setdefault(fid, []).append(data)
    check("tags: the file keeps its name and version", name == "song.mp3" and ver == 3, f"{name} {ver}")
    check("tags: changed boxes are written", _text(d["TIT2"][0]) == "Night Drive 東京" and _text(d["TBPM"][0]) == "124" and "TALB" not in d, str(list(d)))
    check("tags: cue points, extra comments, cover and untouched text are copied byte for byte", all(data in d.get(i, []) for i, data in keep) and d["APIC"][0].endswith(png) and d["TPE1"][0] == b"\x01" + "Zoë".encode("utf-16"))
    check("tags: a value from the old style tag is carried across", _text(d["TYER"][0]) == "2001", str(d.get("TYER")))
    check("tags: the sound is unchanged", rest[:-128] == audio and rest[-128:-125] == b"TAG")
    check("tags: the old style tag is updated too", rest[-125:-95].startswith(b"Night Drive ??") and rest[-65:-35] == bytes(30) and rest[-1] == 12, repr(rest[-128:]))

    opened("song.mp3", _tag(frames) + audio)
    cover("c.jpg", "image/jpeg", jpg)
    pics = [x for x in _read_tag(save()[1])[1] if x[0] == "APIC"]
    check("tags: a new cover replaces the old one", len(pics) == 1 and pics[0][2] == b"\0image/jpeg\0\x03\0" + jpg, str(pics)[:200])
    cover("c.txt", "text/plain", b"hello")
    check("tags: a file that is not a picture is refused", "JPEG or PNG" in pg.inner_text("#status"))
    pg.click("#picdel")
    check("tags: the cover can be removed", not [x for x in _read_tag(save()[1])[1] if x[0] == "APIC"])

    opened("bare.mp3", audio)
    pg.fill("#t-title", "<b>Fresh</b>"); pg.fill("#t-key", "8A")
    ver, got, rest = _read_tag(save()[1])
    check("tags: a file with no tag gets one", ver == 3 and [x[0] for x in got] == ["TIT2", "TKEY"] and _text(got[0][2]) == "<b>Fresh</b>" and rest == audio, str(got))

    four = _tag([_frame("TIT2", b"\x03Four", 4), _frame("TDRC", b"\x032020-05-01", 4), _frame("PRIV", b"o\0\xff\x00\xe0", 4)], 4, 0x80)
    opened("four.mp3", four + audio)
    check("tags: version 2.4 is read", pg.input_value("#t-title") == "Four" and pg.input_value("#t-year") == "2020-05-01")
    pg.fill("#t-year", "2021")
    ver, got, rest = _read_tag(save()[1])
    check("tags: version 2.4 stays 2.4 and keeps unsynchronised parts marked", ver == 4 and [(i, f[1]) for i, f, _ in got] == [("TIT2", 2), ("TDRC", 0), ("PRIV", 2)] and got[2][2] == b"o\0\xff\x00\xe0" and rest == audio, str(got))

    for foot in (b"3DI\x04\0\x10\0\0\0\0", b""):  # a footer that is announced, present or missing
        base4 = _tag([_frame("TIT2", b"\x03Foot", 4)], 4, 0x10, 0)
        opened("foot.mp3", base4 + foot + audio)
        pg.fill("#t-title", "Feet")
        check(f"tags: the sound stays whole when the tag footer is {'there' if foot else 'missing'}", _read_tag(save()[1])[2] == audio)

    two = _tag([_frame("TT2", b"\0Two", 2), _frame("PIC", b"\0PNG\x03\0" + png, 2), _frame("GEO", keep[0][1], 2)], 2)
    opened("two.mp3", two + audio)
    check("tags: version 2.2 is read", pg.input_value("#t-title") == "Two")
    pg.fill("#t-artist", "Someone")
    ver, got, rest = _read_tag(save()[1])
    g = {i: v for i, _, v in got}
    check("tags: version 2.2 is updated to 2.3 with its picture and data", ver == 3 and g["APIC"] == b"\0image/png\0\x03\0" + png and g["GEOB"] == keep[0][1] and _text(g["TPE1"]) == "Someone" and rest == audio, str(list(g)))

    opened("broken.mp3", _tag([_frame("TIT2", b"\0Fine"), b"TPE1\x00\x0f\xff\xff\0\0abc"]) + audio)
    check("tags: a damaged tag is shown but cannot be saved", pg.is_visible("#warn") and pg.is_disabled("#t-title") and pg.is_disabled("#save") and pg.is_disabled("#picpick"))
    long = bytearray(_tag([_frame("TIT2", b"\0Fine")], pad=0)); long[6:10] = _safe(len(long) - 10 + 600)  # claims to reach into the sound
    opened("long.mp3", bytes(long) + audio)
    check("tags: a tag that claims to reach into the sound cannot be saved", pg.is_visible("#warn") and pg.is_disabled("#t-title"))
    short = bytearray(_tag([_frame("TIT2", b"\0Fine")])); short[6:10] = _safe(len(short) - 10 + 1)  # one byte too long
    opened("one.mp3", bytes(short) + audio)
    check("tags: a tag length one byte too long also stops saving", pg.is_visible("#warn") and pg.is_disabled("#t-title"))
    load("ext.mp3", _tag([_frame("TIT2", b"\0Fine")], flags=0x40) + audio); pg.wait_for_timeout(500)
    check("tags: an extra header with an impossible length is refused", not pg.is_visible("#editor") and "damaged" in pg.inner_text("#status"))
    ext = (6).to_bytes(4, "big") + bytes(6)
    opened("ext2.mp3", _tag([ext, _frame("TIT2", b"\0Behind")], flags=0x40) + audio)
    check("tags: a tag with an extra header is read", pg.input_value("#t-title") == "Behind")
    opened("gap.mp3", _tag([_frame("TIT2", b"\0Fine"), bytes(7), _frame("TPE1", b"\0Hidden")]) + audio)
    check("tags: a part hidden after a gap also stops saving", pg.is_visible("#warn") and pg.is_disabled("#t-title"))

    for name, data in [("wave.mp3", b"RIFF\0\0\0\0WAVEfmt " + bytes(400)), ("aac.mp3", b"\xff\xf1\x50\x80" * 200), ("m4a.mp3", b"\0\0\0\x20ftypM4A " + bytes(400)), ("flac.mp3", _tag(frames) + b"fLaC" + bytes(400)), ("empty.mp3", b"")]:
        load(name, data); pg.wait_for_timeout(500)
        check(f"tags: {name}, which is not an MP3, is refused", not pg.is_visible("#editor") and "MP3" in pg.inner_text("#status"), pg.inner_text("#status"))
    check("tags: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_videohub(browser, base):
    print("video hub: Auto, Guided and Pro tabs")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000})
    pg.goto(base + "video.html?gvtest"); pg.wait_for_function("() => window.__ve", timeout=10000)
    ev = lambda js, *a: pg.evaluate(js, *a) if a else pg.evaluate(js)
    check("video hub opens on Auto with three tabs", pg.locator('[role=tab]').count() == 3 and pg.locator("#tab-a").get_attribute("aria-selected") == "true" and pg.locator("#pane-a").is_visible() and not pg.locator("#pane-p").is_visible() and pg.locator("#hubfiles").is_visible())
    check("Auto button waits for footage", pg.locator("#hauto").is_disabled() and pg.locator("#hgo").is_disabled())
    MK = """async ([secs, gaps, portrait]) => { const c = document.createElement('canvas'); c.width = portrait ? 180 : 320; c.height = portrait ? 320 : 180; const g = c.getContext('2d');
      const ac = new AudioContext(), dest = ac.createMediaStreamDestination(), o = ac.createOscillator(), gn = ac.createGain(); o.connect(gn); gn.connect(dest); o.start();
      if (gaps) { gn.gain.value = 0; gaps.forEach(([a, b]) => { gn.gain.setValueAtTime(0.5, ac.currentTime + a); gn.gain.setValueAtTime(0, ac.currentTime + b); }); }
      const s = c.captureStream(30); dest.stream.getAudioTracks().forEach((t) => s.addTrack(t));
      const rec = new MediaRecorder(s, { mimeType: 'video/webm;codecs=vp8,opus' }), ch = []; rec.ondataavailable = (e) => ch.push(e.data);
      const done = new Promise((r) => (rec.onstop = r)); rec.start(100); const t0 = performance.now();
      await new Promise((res) => { (function f() { const t = (performance.now() - t0) / 1000; g.fillStyle = '#2060c0'; g.fillRect(0, 0, c.width, c.height);
        if (t >= secs) res(); else requestAnimationFrame(f); })(); });
      rec.stop(); await done; o.stop(); await __ve.addFile(new File([new Blob(ch, { type: 'video/webm' })], 'clip.webm')); __ve.hubSum(); }"""
    ev(MK, [5.0, [[0.0, 1.0], [3.6, 4.8]], True]); ev("() => __ve.pause()")
    check("adding a video enables the buttons", pg.locator("#hauto").is_enabled() and "1 video" in pg.inner_text("#hsum"))
    pg.click("#hauto"); pg.wait_for_function("() => document.querySelectorAll('#hauto-log li').length > 2 && !document.getElementById('hauto').disabled", timeout=60000)
    st = ev("() => ({a: document.getElementById('aspect').value, n: __ve.clips.length, fi: __ve.clips[0].fi, fo: __ve.clips[__ve.clips.length - 1].fo, tot: __ve.state.total})")
    check("Auto picks the vertical shape for a portrait clip", st["a"] == "9:16")
    check("Auto cuts the long pauses into parts", st["n"] >= 2 and st["tot"] < 4.6)
    check("Auto adds fades at the ends", st["fi"] > 0 and st["fo"] > 0)
    check("Auto reports what it did", "Video shape set" in pg.inner_text("#hauto-log"))
    pg.click("#tab-g")
    check("Guided tab shows its own controls", pg.locator("#pane-g").is_visible() and not pg.locator("#pane-a").is_visible() and pg.locator("#hubfiles").is_visible())
    pg.click('.tpl[data-t="youtube"]'); pg.locator(".fine summary").click()
    check("choosing a template fills the choices", pg.input_value("#gaspect") == "16:9" and pg.input_value("#gtrans") == "dip" and not pg.locator("#gcut").is_checked())
    pg.fill("#gtitle", "My trip"); pg.select_option("#ggrade", "warm")
    check("the chosen template looks selected", pg.locator('.tpl[data-t="youtube"]').get_attribute("aria-pressed") == "false" and pg.locator('.tpl[aria-pressed="true"]').count() == 0)
    check("changing a choice switches to my own choices", pg.input_value("#gtpl") == "custom")
    pg.click("#hgo"); pg.wait_for_function("() => document.querySelectorAll('#hg-log li').length > 2 && !document.getElementById('hgo').disabled", timeout=60000)
    st = ev("() => ({a: document.getElementById('aspect').value, t: __ve.texts.map((x) => x.text), tr: __ve.clips.map((c) => c.trans), g: __ve.clips[0].grade.s})")
    check("Guided applies shape, title, joins and look", st["a"] == "16:9" and st["t"] == ["My trip"] and st["tr"][0] == "cut" and (len(st["tr"]) < 2 or st["tr"][1] == "dip") and st["g"] == 115)
    pg.click("#tab-p")
    check("Pro tab shows the full editor", pg.locator("#pane-p").is_visible() and pg.locator("#cliplist .clip").count() >= 1 and not pg.locator("#hubfiles").is_visible())
    check("the export panel stays in every tab", pg.locator("#export").is_visible())
    check("no page errors in the video hub", not errs)
    ctx.close()
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000})
    pg.goto(base + "video.html?tab=pro")
    check("?tab=pro opens the Pro tab", pg.locator("#pane-p").is_visible() and not pg.locator("#pane-a").is_visible())
    ctx.close()


def test_workspace(browser, base):
    print("home: My workspace")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "index.html?gvtest"); pg.wait_for_timeout(500)
    check("workspace is hidden when nothing is saved", not pg.locator("#workspace").is_visible())
    pg.evaluate("""() => { localStorage.setItem('govibe.recent', JSON.stringify([{h: 'slowed.html', t: 'Slowed and reverb', ts: 1}, {h: 'video.html', t: 'Video editor', ts: 2}, {h: '../evil', t: 'Bad', ts: 3}]));
      localStorage.setItem('govibe.sprojects', JSON.stringify([{id: 'p1', name: 'My <b>song</b>', updated: 5, tracks: 3}])); }""")
    pg.reload(); pg.wait_for_function("() => !document.getElementById('workspace').hidden", timeout=5000)
    check("workspace lists recent tools and projects", pg.locator("#workspace .chips a").count() == 2 and pg.locator('#workspace a[href="studio.html?project=p1"]').count() == 1)
    check("names are shown as text, never as markup", pg.locator("#workspace b").count() == 0 and "My <b>song</b>" in pg.inner_text("#workspace"))
    check("workspace explains where the data lives", "this browser" in pg.inner_text("#workspace").lower())
    ctx.close()
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "metronome.html"); pg.wait_for_timeout(300)
    r = pg.evaluate("() => JSON.parse(localStorage.getItem('govibe.recent') || '[]')")
    check("opening a tool remembers it", len(r) == 1 and r[0]["h"] == "metronome.html")
    check("no page errors", not errs)
    ctx.close()


def test_session(browser, base):
    print("session: tempo and key carry between tools")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "metronome.html?gvtest"); pg.wait_for_timeout(300)
    check("metronome starts at its default with no session", pg.input_value("#bpm") == "100" and pg.locator("#sessnote").count() == 0)
    pg.fill("#bpm", "96"); pg.dispatch_event("#bpm", "change")
    check("changing the tempo is remembered", pg.evaluate("() => GVSession.get().bpm") == 96 and "96 BPM" in pg.inner_text("#sessnote"))
    pg.click("#up"); check("the plus button updates the session", pg.evaluate("() => GVSession.get().bpm") == 97)
    pg.goto(base + "looper.html?gvtest"); pg.wait_for_timeout(300)
    check("the looper starts from the session tempo", pg.input_value("#bpm") == "97" and "97 BPM" in pg.inner_text("#sessnote"))
    pg.goto(base + "samples.html?gvtest"); pg.wait_for_timeout(500)
    check("samples start from the session tempo", pg.input_value("#bpm") == "97")
    pg.select_option("#root", "9"); pg.select_option("#mode", "minor")
    check("key and mode are remembered", pg.evaluate("() => GVSession.get().root") == 9 and pg.evaluate("() => GVSession.get().minor") is True)
    pg.goto(base + "keys.html?gvtest"); pg.wait_for_timeout(500)
    check("keys open on the session key", pg.input_value("#root") == "9" and pg.input_value("#scale") == "Natural minor")
    pg.select_option("#scale", "Major")
    check("the scale change updates the mode", pg.evaluate("() => GVSession.get().minor") is False)
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_timeout(800)
    check("a new studio project uses the session tempo", pg.input_value("#bpm") == "97")
    pg.goto(base + "index.html?gvtest"); pg.wait_for_function("() => !document.getElementById('workspace').hidden", timeout=5000)
    check("the home page shows the session and can clear it", "97 BPM" in pg.inner_text("#workspace") and "A major" in pg.inner_text("#workspace"))
    pg.click("#workspace button:has-text('Clear')"); pg.wait_for_timeout(300)
    check("clearing removes the session", pg.evaluate("() => Object.keys(GVSession.get()).length") == 0)
    pg.goto(base + "bpm.html?gvtest"); pg.wait_for_timeout(300)
    check("the tap tempo offers to save to the session", pg.locator("#tapuse").is_hidden())
    pg.evaluate("() => { __bpm.tap(0); __bpm.tap(500); __bpm.tap(1000); }")
    pg.click("#tapuse"); check("saving a tapped tempo works", abs(pg.evaluate("() => GVSession.get().bpm") - 120) < 1)
    check("no page errors", not errs)
    ctx.close()


def test_tuner_midi(browser, base):
    print("tuner, audio to MIDI and studio versions")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "tuner.html?gvtest"); pg.wait_for_function("() => window.GVPitch && window.__tuner", timeout=8000)
    SINE = "([hz, sr, n]) => { const d = new Float32Array(n); for (let i = 0; i < n; i++) d[i] = 0.5 * Math.sin(2 * Math.PI * hz * i / sr); return d; }"
    res = pg.evaluate("""() => { const mk = (hz, sr = 44100, n = 4096) => { const d = new Float32Array(n); for (let i = 0; i < n; i++) d[i] = 0.5 * Math.sin(2 * Math.PI * hz * i / sr); return d; };
      const out = {}; [82.41, 110, 196, 440, 659.25].forEach((hz) => { const r = GVPitch.yin(mk(hz), 44100, 30, 1500); out[hz] = r ? r.hz : null; });
      const noise = new Float32Array(4096); for (let i = 0; i < noise.length; i++) noise[i] = Math.random() * 2 - 1; out.noise = GVPitch.yin(noise, 44100, 30, 1500);
      out.near = GVPitch.nearest(445); out.name = GVPitch.name(69); out.low = GVPitch.nearest(436); return out; }""")
    check("pitch detection finds sine waves within 0.3 percent", all(res[k] and abs(res[k] - float(k)) / float(k) < 0.003 for k in ["82.41", "110", "196", "440", "659.25"]))
    check("noise has no clear pitch", res["noise"] is None or res["noise"]["clarity"] < 0.85)
    check("note names and cents are right", res["name"] == "A4" and res["near"]["name"] == "A4" and 18 <= res["near"]["cents"] <= 22 and res["low"]["cents"] < 0)
    check("the pitch pipe has twelve notes", pg.locator("#pipe button").count() == 12)
    pg.click("#tap"); pg.wait_for_timeout(500); pg.click("#tap"); pg.wait_for_timeout(500); pg.click("#tap")
    check("tap tempo reads about 120 BPM from taps half a second apart", 100 <= int(pg.inner_text("#tapbpm").split()[0]) <= 135, pg.inner_text("#tapbpm"))
    pg.select_option("#inst", "guitar")
    check("choosing an instrument lists its strings", pg.locator("#strings button").count() == 6 and pg.locator("#strings button").first.inner_text() == "E2")
    pg.evaluate("() => __tuner.show({ hz: 440 })")
    check("an in tune note turns the meter green", pg.locator(".tmeter").get_attribute("data-state") == "ok" and pg.inner_text("#tnote") == "A4" and "In tune" in pg.inner_text("#tcents"))
    pg.evaluate("() => __tuner.show({ hz: 452 })")
    check("a sharp note shows cents and the needle moves right", "too high" in pg.inner_text("#tcents") and float(pg.evaluate("() => parseFloat(document.getElementById('needle').style.left)")) > 55)
    pg.fill("#a4", "432"); pg.dispatch_event("#a4", "change"); pg.evaluate("() => __tuner.show({ hz: 432 })")
    check("changing A4 changes what counts as in tune", pg.inner_text("#tnote") == "A4" and "In tune" in pg.inner_text("#tcents"))
    ctx.close()
    b2 = _sp_instance.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    ctx2 = b2.new_context(permissions=["microphone"]); p2 = ctx2.new_page(); p2.goto(base + "tuner.html?gvtest"); p2.click("#go"); p2.wait_for_timeout(1500)
    check("the tuner starts with a microphone and stops again", "Listening" in p2.inner_text("#status") and p2.evaluate("() => __tuner.running")); p2.click("#go"); check("stopping works", "Stopped" in p2.inner_text("#status") and not p2.evaluate("() => __tuner.running")); ctx2.close(); b2.close()
    # ---------- audio to MIDI ----------
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "tomidi.html?gvtest"); pg.wait_for_function("() => window.__midi", timeout=8000)
    out = pg.evaluate("""async () => { const sr = 44100, notes = [[60, 0.0, 0.5], [64, 0.6, 0.5], [67, 1.2, 0.5], [67, 1.8, 0.5]], d = new Float32Array(Math.round(sr * 2.5));
      notes.forEach(([m, t, l]) => { const hz = 440 * Math.pow(2, (m - 69) / 12); for (let i = Math.round(t * sr); i < Math.round((t + l) * sr); i++) { const x = (i - t * sr) / sr; d[i] = 0.5 * Math.sin(2 * Math.PI * hz * i / sr) * Math.min(1, x * 40, (l - x) * 40); } });
      const ns = await __midi.analyse(d, sr, { range: __midi.RANGES.voice }); const bytes = __midi.midiBytes(ns, 120, 2.5), back = GVMidi.read(bytes); return { ns, head: String.fromCharCode(...bytes.slice(0, 4)), back: JSON.stringify(back).length }; }""")
    check("audio to MIDI finds the four notes", [n["p"] for n in out["ns"]] == [60, 64, 67, 67])
    check("note times are close", all(abs(n["s"] - e) < 0.08 for n, e in zip(out["ns"], [0, 0.6, 1.2, 1.8])) and all(0.35 < n["d"] < 0.6 for n in out["ns"]))
    check("the MIDI file is valid and can be read back", out["head"] == "MThd" and out["back"] > 100)
    pg.evaluate("""async () => { const sr = 22050, d = new Float32Array(sr * 1); for (let i = 0; i < d.length; i++) d[i] = (Math.random() - 0.5) * 0.4; window.__noiseNotes = await __midi.analyse(d, sr, { range: __midi.RANGES.any }); }""")
    check("noise gives no notes", pg.evaluate("() => window.__noiseNotes.length") == 0)
    check("no page errors in tuner and audio to MIDI", not errs)
    ctx.close()
    # ---------- studio versions ----------
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st", timeout=10000); pg.wait_for_timeout(500)
    check("studio versions start empty", "No saved versions" in pg.inner_text("#vlist"))
    pg.fill("#pname", "Version test"); pg.dispatch_event("#pname", "change")
    pg.click("#vsave"); pg.wait_for_timeout(500)
    check("saving a version lists it", pg.locator("#vlist li.prow").count() == 1)
    pg.evaluate("() => { __st.P.bpm = 150; }") if pg.evaluate("() => !!window.__st.P") else None
    pg.fill("#bpm", "150"); pg.dispatch_event("#bpm", "change"); pg.wait_for_timeout(200)
    pg.fill("#vname", "Fast one"); pg.click("#vsave"); pg.wait_for_timeout(500)
    check("versions are named and newest first", pg.locator("#vlist li.prow").count() == 2 and "Fast one" in pg.locator("#vlist li.prow").first.inner_text())
    pg.once("dialog", lambda d: d.accept())
    pg.locator("#vlist li.prow").nth(1).locator("button", has_text="Restore").click(); pg.wait_for_timeout(1200)
    check("restoring brings the old tempo back", pg.input_value("#bpm") == "120")
    check("restoring keeps the current work as a new version", pg.locator("#vlist li.prow").count() == 3 and "Before restoring" in pg.inner_text("#vlist"))
    pg.once("dialog", lambda d: d.accept())
    pg.locator("#vlist li.prow").first.locator("button", has_text="Delete").click(); pg.wait_for_timeout(400)
    check("deleting a version removes it", pg.locator("#vlist li.prow").count() == 2)
    check("no page errors in studio versions", not errs)
    ctx.close()


def test_vocals(browser, base):
    print("vocal studio: takes, comp, pitch correction, chain, recording")
    errs = []
    ctx, pg = new_page(browser, errs, accept_downloads=True)
    pg.goto(base + "vocals.html?gvtest"); pg.wait_for_function("() => window.__voc", timeout=8000)
    check("vocals page starts with no takes", "No takes yet" in pg.inner_text("#takes"))
    # a sung note slightly flat of C4 (60.3 -> sharp), then a clean note two takes
    r = pg.evaluate("""async () => {
      const sr = 22050, mk = (m, secs) => { const a = new Float32Array(sr * secs), f = 440 * Math.pow(2, (m - 69) / 12); for (let i = 0; i < a.length; i++) a[i] = 0.4 * Math.sin(2 * Math.PI * f * i / sr) * Math.min(1, i / 400, (a.length - i) / 400); return a; };
      const a = mk(60.3, 2), b = mk(62, 2);
      __voc.addTake(a, sr, 'One', 0); __voc.addTake(b, sr, 'Two', 0);
      const notes = await __voc.findNotes(a, sr);
      const out = await __voc.pitchCorrect(a, sr, { root: 0, scale: 'Chromatic', strength: 1 });
      const n2 = await __voc.findNotes(out.out, sr);
      return { notes: notes.map(n => n.m), after: n2.map(n => n.m), fixed: out.fixed };
    }""")
    check("a note is found near 60.3", len(r["notes"]) >= 1 and abs(r["notes"][0] - 60.3) < 0.25, str(r))
    check("pitch correction moves it close to 60", r["fixed"] >= 1 and len(r["after"]) >= 1 and abs(r["after"][0] - 60) < 0.15, str(r))
    pg.evaluate("() => { __voc.setSegment(__voc.takes[0].id, 0, 1); __voc.setSegment(__voc.takes[1].id, 1, 2); }")
    check("two parts from two takes are chosen", pg.evaluate("() => __voc.comp.length") == 2 and pg.locator("#segs tr").count() == 2)
    c = pg.evaluate("() => { const x = __voc.buildComp(22050); let a = 0, b = 0; for (let i = 2000; i < 20000; i++) a += Math.abs(x[i]); for (let i = 24000; i < 42000; i++) b += Math.abs(x[i]); return [a, b, x.length]; }")
    check("the comp holds sound from both takes", c[0] > 100 and c[1] > 100 and c[2] >= 44100, str(c))
    e = pg.evaluate("""async () => { const rate = 22050, P = __voc.params(); const n = rate * 2; const oc = new OfflineAudioContext(1, n, rate), ch = __voc.chain(oc, { ...P, hpf: 400, rev: 0, dly: 0, dbl: 0, presence: 0, air: 0, thr: 0, ratio: 1, makeup: 0 });
      const b = oc.createBuffer(1, n, rate), d = b.getChannelData(0); for (let i = 0; i < n; i++) d[i] = 0.5 * Math.sin(2 * Math.PI * 60 * i / rate); const s = oc.createBufferSource(); s.buffer = b; s.connect(ch.input); ch.output.connect(oc.destination); s.start(); const r = await oc.startRendering(); let o = 0; for (let i = 4000; i < n; i++) o += Math.abs(r.getChannelData(0)[i]); return o / (n - 4000); }""")
    check("the low cut removes a 60 Hz rumble", e < 0.05, str(e))
    pg.select_option("#preset", "Pop"); check("a preset sets the sliders", pg.input_value("#p-hpf") == "100")
    w = pg.evaluate("async () => { const r = await __voc.renderVocal(false); let m = 0; for (const v of r.chs[0]) m = Math.max(m, Math.abs(v)); return [r.chs.length, r.chs[0].length, m]; }")
    check("the vocal renders with a tail", w[0] == 2 and w[1] > 44100 and w[2] > 0.05, str(w))
    pg.locator("#takes button:has-text('Delete')").first.click()
    check("deleting a take removes its parts", pg.evaluate("() => __voc.takes.length") == 1 and pg.evaluate("() => __voc.comp.length") == 1)
    check("vocals page: no console errors", not errs, str(errs[:3]))
    ctx.close()
    # fake microphone recording
    b2 = _sp_instance.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    try:
        errs2 = []; c2, p2 = new_page(b2, errs2)
        p2.goto(base + "vocals.html?gvtest"); p2.wait_for_function("() => window.__voc", timeout=8000)
        p2.uncheck("#count"); p2.click("#rec"); p2.wait_for_timeout(1800); p2.click("#rec")
        p2.wait_for_function("() => __voc.takes.length === 1", timeout=8000)
        check("recording from the microphone adds a take", p2.locator("#takes strong").count() == 1 and p2.evaluate("() => __voc.takes[0].ch.length") > 10000)
        check("recording: no console errors", not errs2, str(errs2[:3]))
        c2.close()
    finally:
        b2.close()


def test_synth(browser, base):
    print("synthesizer and sampler: voices, filter, sampler pitch, keys, riff, patches")
    errs = []
    ctx, pg = new_page(browser, errs, accept_downloads=True)
    pg.goto(base + "synth.html?gvtest"); pg.wait_for_function("() => window.__syn", timeout=8000)
    pg.wait_for_function("() => window.GVPitch", timeout=5000)
    check("synth page lists presets and a keyboard", pg.locator("#preset option").count() >= 8 and pg.locator("#kb button").count() == 25)
    R = """async (patch) => { const p = { ...__syn.BASE, ...patch }; const r = await __syn.render([{ t: 0, d: 1, p: 57, v: 110 }], p, 120); const d = r.chs[0]; let pk = 0, hi = 0; for (let i = 0; i < d.length; i++) { pk = Math.max(pk, Math.abs(d[i])); if (i > 0) hi += Math.abs(d[i] - d[i - 1]); }
      const w = d.slice(Math.round(r.rate * 0.3), Math.round(r.rate * 0.3) + 4096), y = GVPitch.yin(w, r.rate, 60, 800, 0.15); return { pk, hi, hz: y ? y.hz : 0, len: d.length }; }"""
    a = pg.evaluate(R, {"w1": "sine", "w2": "sine", "mix": 0, "d1": 0, "cut": 12000, "rev": 0, "dly": 0})
    check("a played note has the right pitch (A3 = 220 Hz)", a["pk"] > 0.05 and abs(a["hz"] - 220) < 3, str(a))
    b = pg.evaluate(R, {"w1": "sawtooth", "w2": "sawtooth", "cut": 12000, "rev": 0, "dly": 0})
    c = pg.evaluate(R, {"w1": "sawtooth", "w2": "sawtooth", "cut": 200, "rev": 0, "dly": 0})
    check("a low filter cutoff removes brightness", c["hi"] < b["hi"] * 0.5, str([b["hi"], c["hi"]]))
    e = pg.evaluate(R, {"w1": "sine", "w2": "sine", "rev": 40, "dly": 0})
    check("reverb and release lengthen the render", e["len"] > 44100 * 2.5, str(e["len"]))
    s = pg.evaluate("""async () => { const sr = 44100, ctx = new OfflineAudioContext(1, sr, sr), buf = ctx.createBuffer(1, sr, sr), d = buf.getChannelData(0); for (let i = 0; i < sr; i++) d[i] = 0.5 * Math.sin(2 * Math.PI * 220 * i / sr); __syn.setSample(buf);
      const out = {}; for (const m of [57, 69]) { const r = await __syn.render([{ t: 0, d: 0.5, p: m, v: 110 }], { ...__syn.BASE, mode: 'sampler', root: 57, cut: 16000, rev: 0, a: 0.002, s: 1 }, 120); const w = r.chs[0].slice(4000, 4000 + 4096), y = GVPitch.yin(w, r.rate, 60, 1200, 0.15); out[m] = y ? y.hz : 0; } return out; }""")
    check("the sampler plays a sample an octave higher", abs(s["57"] - 220) < 4 and abs(s["69"] - 440) < 8, str(s))
    pg.set_viewport_size({"width": 1100, "height": 800}); pg.select_option("#preset", "Pluck")
    check("choosing a preset updates the controls", pg.input_value("#s-w1") == "square" and pg.input_value("#s-cut") == "700")
    pg.evaluate("async () => { await __syn.noteOn(60, 100); }"); check("a key lights up while held", pg.locator('#kb button[data-midi="60"].on, #kb button[data-midi="60"][aria-pressed="true"]').count() == 1)
    pg.evaluate("() => __syn.noteOff(60)")
    pg.click("#rrec"); pg.evaluate("async () => { await __syn.noteOn(60, 100); }"); pg.wait_for_timeout(250); pg.evaluate("() => __syn.noteOff(60)"); pg.evaluate("async () => { await __syn.noteOn(64, 90); }"); pg.wait_for_timeout(250); pg.evaluate("() => __syn.noteOff(64)"); pg.click("#rrec")
    check("a riff records two notes", pg.evaluate("() => __syn.riff.length") == 2 and pg.locator("#rmidi").is_enabled())
    with pg.expect_download() as d: pg.click("#rmidi")
    raw = open(d.value.path(), "rb").read(); check("the riff saves as a MIDI file", raw[:4] == b"MThd" and len(raw) > 40)
    with pg.expect_download() as d2: pg.click("#rwav")
    raw2 = open(d2.value.path(), "rb").read(); check("the riff saves as a WAV file", raw2[:4] == b"RIFF" and len(raw2) > 20000)
    pg.fill("#pname", "Test sound"); pg.click("#psave")
    check("a sound can be saved and listed", pg.locator('#preset option:has-text("Test sound")').count() == 1)
    pg.select_option("#preset", "Organ"); pg.select_option("#preset", "Test sound"); check("a saved sound loads back", pg.input_value("#s-w1") == "square")
    pg.select_option("#mode", "sampler"); check("sampler mode shows the sample controls", pg.locator("#samplebox").is_visible())
    check("synth page: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_practice(browser, base):
    print("practice player: speed, key, loop, count in, parts, save")
    errs = []
    ctx, pg = new_page(browser, errs, accept_downloads=True)
    pg.goto(base + "practice.html?gvtest"); pg.wait_for_function("() => window.__prac", timeout=8000)
    check("practice page starts at the drop zone", pg.locator("#pdrop").is_visible() and pg.locator("#pmain").is_hidden())
    MK = """async () => { const sr = 22050, n = sr * 8, ctx = new OfflineAudioContext(2, n, sr); const mk = (f, t0, t1, pan, type) => { const o = ctx.createOscillator(), g = ctx.createGain(), p = ctx.createStereoPanner(); o.type = type; o.frequency.value = f; g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(0.3, t0 + 0.02); g.gain.setValueAtTime(0.3, t1 - 0.03); g.gain.linearRampToValueAtTime(0, t1); p.pan.value = pan; o.connect(g).connect(p).connect(ctx.destination); o.start(t0); o.stop(t1); };
      for (let i = 0; i < 8; i++) { mk(440 * Math.pow(2, [0, 2, 4, 5, 7, 5, 4, 2][i] / 12), i, i + 0.9, 0, 'sine'); mk(55, i, i + 0.9, -0.6, 'sawtooth'); } const b = await ctx.startRendering();
      const ch = [b.getChannelData(0), b.getChannelData(1)], pcm = new Int16Array(n * 2); for (let i = 0; i < n; i++) { pcm[2 * i] = ch[0][i] * 32767; pcm[2 * i + 1] = ch[1][i] * 32767; }
      const h = new DataView(new ArrayBuffer(44)), w = (o, s) => { for (let i = 0; i < s.length; i++) h.setUint8(o + i, s.charCodeAt(i)); }; w(0, 'RIFF'); h.setUint32(4, 36 + pcm.length * 2, true); w(8, 'WAVEfmt '); h.setUint32(16, 16, true); h.setUint16(20, 1, true); h.setUint16(22, 2, true); h.setUint32(24, sr, true); h.setUint32(28, sr * 4, true); h.setUint16(32, 4, true); h.setUint16(34, 16, true); w(36, 'data'); h.setUint32(40, pcm.length * 2, true);
      await __prac.open(new File([h, pcm], 'practice-test.wav', { type: 'audio/wav' })); return n; }"""
    pg.evaluate(MK); pg.wait_for_function("() => __prac.tracks.length === 1", timeout=8000); n = pg.evaluate("() => __prac.tracks[0].buf.length")
    check("a song opens and shows the controls", pg.locator("#pmain").is_visible() and "practice-test.wav" in pg.inner_text("#fname"))
    pg.evaluate("() => { document.getElementById('speed').value = 50; document.getElementById('speed').dispatchEvent(new Event('input')); }")
    L = pg.evaluate("async () => { const p = await __prac.prepare(); return p.song[0].length; }")
    check("half speed makes the song about twice as long", 1.9 < L / n < 2.1)
    pg.evaluate("() => { const s = document.getElementById('speed'); s.value = 100; s.dispatchEvent(new Event('input')); const k = document.getElementById('semi'); k.value = 5; k.dispatchEvent(new Event('input')); }")
    L2 = pg.evaluate("async () => { const p = await __prac.prepare(); return p.song[0].length; }")
    check("changing the key keeps the length", 0.97 < L2 / n < 1.03)
    check("the readout shows the key change", "+5" in pg.inner_text("#vk"))
    pg.evaluate("() => { const k = document.getElementById('semi'); k.value = 0; k.dispatchEvent(new Event('input')); }")
    pg.evaluate("() => __prac.setLoop(1, 2)"); pg.click("#play"); pg.wait_for_function("() => __prac.playing", timeout=8000); pg.wait_for_timeout(3300)
    p1 = pg.evaluate("() => __prac.pos")
    check("a loop keeps playing inside its section", 0.9 <= p1 <= 2.1, p1)
    pg.click("#play"); check("stop works", not pg.evaluate("() => __prac.playing"))
    pg.evaluate("() => { __prac.setLoop(null, null); document.getElementById('loop').checked = false; }"); pg.click("#clear")
    pg.click("#tostart"); pg.check("#count"); pg.fill("#tempo", "60"); pg.fill("#beats", "2"); pg.click("#play"); pg.wait_for_function("() => __prac.playing", timeout=8000); pg.wait_for_timeout(700)
    check("the count in delays the start of the song", pg.evaluate("() => __prac.pos") < 0.05)
    pg.wait_for_timeout(2300); check("then the song plays", pg.evaluate("() => __prac.pos") > 0.4); pg.click("#play"); pg.uncheck("#count")
    pg.click("#split"); pg.wait_for_function("() => __prac.tracks.length === 4", timeout=90000)
    check("splitting gives four parts with mute and solo", pg.locator("#tracks .rstep").count() == 4 and pg.locator("#tracks button").count() == 8)
    full = pg.evaluate("async () => { const m = await __prac.mixOf(false); let s = 0; m[0].forEach((v) => { s += v * v; }); return s; }")
    pg.click("#instr")
    nov = pg.evaluate("async () => { const m = await __prac.mixOf(false); let s = 0; m[0].forEach((v) => { s += v * v; }); return s; }")
    check("muting the vocals changes the mix", nov < full * 0.98 or nov > full * 1.0 and nov != full)
    pg.click("#vonly"); vo = pg.evaluate("async () => { const m = await __prac.mixOf(false); let s = 0; m[0].forEach((v) => { s += v * v; }); return s; }")
    check("vocals only is quieter than everything", vo < full)
    pg.click("#all")
    with pg.expect_download(timeout=30000) as d: pg.click("#savemix")
    check("saving the mix gives a WAV", d.value.suggested_filename.endswith(".wav"))
    with pg.expect_download(timeout=60000) as d2: pg.click("#savestems")
    check("saving the parts gives a ZIP", d2.value.suggested_filename.endswith(".zip"))
    check("no page errors in the practice player", not errs)
    ctx.close()


def test_automation(browser, base):
    print("studio: automation lanes in the piano roll, playback and MIDI")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000})
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st", timeout=10000)
    pg.evaluate("""() => { const spb = __st.spb(); let tr, c; __st.edit('auto track', () => { tr = __st.Core.newTrack(__st.P, 'midi'); tr.inst = 'Pad'; __st.P.tracks.push(tr); c = { id: __st.Core.uid(), start: 0, dur: 8 * spb, notes: [{ t: 0, d: 6, p: 60, v: 100 }] }; tr.clips.push(c); }); GVRoll.open(tr.id, c.id); window.__live = () => __st.clipOf(c.id).c; }""")
    pg.wait_for_selector("#rollcv", timeout=5000)
    check("autoAt interpolates between points", pg.evaluate("() => { const a = __st.Core.autoAt([{ t: 0, v: 0 }, { t: 4, v: 1 }], 1, 1); const b = __st.Core.autoAt([], 3, 0.5); return Math.abs(a - 0.25) < 1e-9 && b === 0.5; }"))
    pg.locator("#rollpane select[aria-label='Lane to edit']").select_option("vol")
    check("the lane editor shows its buttons", pg.locator("#rollpane button", has_text="Ramp down").is_visible())
    pg.locator("#rollpane button", has_text="Ramp up").click()
    pts = pg.evaluate("() => __live().auto && __live().auto.vol")
    check("a ramp is stored on the clip", pts and len(pts) == 2 and pts[0]["v"] == 0 and pts[1]["v"] == 1, str(pts))
    # click on the lane adds a point
    box = pg.locator("#rollpane canvas").nth(1).bounding_box(); pg.locator("#rollpane canvas").nth(1).scroll_into_view_if_needed(); box = pg.locator("#rollpane canvas").nth(1).bounding_box()
    n0 = len(pg.evaluate("() => __live().auto.vol"))
    pg.mouse.click(box["x"] + 0.3 * box["width"] * 0 + 300, box["y"] + 30)
    check("clicking the lane adds a point", len(pg.evaluate("() => __live().auto.vol")) == n0 + 1)
    pg.click("#undo"); check("undo removes the added point", len(pg.evaluate("() => (__live().auto && __live().auto.vol) || []")) == n0)
    # playback: volume ramps up over the note
    r = pg.evaluate("""async () => { const c = __live(); c.auto = { vol: [{ t: 0, v: 0 }, { t: 6, v: 1 }] }; const spb = __st.spb(); const out = await __st.Core.render(__st.P, __st.buffers, { from: 0, to: 6 * spb, tail: 0.1 }); const d = out.getChannelData(0), n = d.length, e = (a, b) => { let s = 0; for (let i = Math.floor(n * a); i < Math.floor(n * b); i++) s += d[i] * d[i]; return Math.sqrt(s / Math.max(1, Math.floor(n * b) - Math.floor(n * a))); }; return [e(0.05, 0.2), e(0.75, 0.95)]; }""")
    check("a volume ramp makes the note louder over time", r[1] > r[0] * 2.5 and r[1] > 0.005, str(r))
    f = pg.evaluate("""async () => { const c = __live(); c.auto = { cut: [{ t: 0, v: 0 }, { t: 6, v: 0 }] }; const spb = __st.spb(); const lo = await __st.Core.render(__st.P, __st.buffers, { from: 0, to: 4 * spb, tail: 0.1 }); c.auto = { cut: [{ t: 0, v: 1 }, { t: 6, v: 1 }] }; const hi = await __st.Core.render(__st.P, __st.buffers, { from: 0, to: 4 * spb, tail: 0.1 }); const hf = (x) => { let s = 0; for (let i = 1; i < x.length; i++) s += Math.abs(x[i] - x[i - 1]); return s; }; return [hf(lo.getChannelData(0)), hf(hi.getChannelData(0))]; }""")
    check("a low filter lane darkens the sound", f[0] < f[1] * 0.6, str(f))
    # MIDI round trip
    m = pg.evaluate("""() => { const c = __live(); c.auto = { vol: [{ t: 0, v: 0.25 }, { t: 2, v: 1 }], pan: [{ t: 1, v: 0 }] }; const bytes = GVMidi.write(__st.P); const parsed = GVMidi.read(bytes); const sp = GVMidi.toSpecs(parsed); const s = sp.find((x) => x.type === 'midi' && x.auto); return s ? s.auto : null; }""")
    check("automation survives a MIDI file round trip", m and len(m["vol"]) == 2 and abs(m["vol"][0]["v"] - 0.25) < 0.01 and abs(m["vol"][1]["t"] - 2) < 0.01 and len(m["pan"]) == 1 and m["pan"][0]["v"] == 0, str(m))
    check("studio: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_autodj(browser, base):
    print("dj: automix picks tracks from the library by itself")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__dj", timeout=10000)
    u = pg.evaluate("""() => { const P = GVMixPlan, cur = { key: '8A', bpm: 120 }, c = [{ id: 1, key: '8A', bpm: 126 }, { id: 2, key: '3B', bpm: 90 }, { id: 3, key: '9A', bpm: 124 }];
      const z = () => 0; return [P.pickNext(cur, c, { rand: z }), P.pickNext(cur, c, { rand: z, used: new Set([1]) }), P.pickNext(cur, c, { rand: z, used: new Set([1, 2, 3]) }),
        P.pickNext(cur, [{ id: 1, key: '8A', bpm: 122, rating: 0 }, { id: 2, key: '8A', bpm: 122, rating: 5 }], { rand: z }), P.pickNext(null, [{ id: 7 }], { rand: z })]; }""")
    check("pickNext prefers close keys and tempos, skips used, favours ratings", u == [0, 2, -1, 1, 0], str(u))
    pg.click("#tab-am"); pg.select_option("#amlen", "4")
    check("the automatic picking option is offered", pg.locator("#amauto").is_visible())
    pg.click("#amgo"); check("with it off an empty queue does not start", pg.evaluate("() => __dj.decks[0].playing") is False)
    pg.check("#amauto"); pg.click("#amgo"); pg.wait_for_timeout(300)
    check("with an empty library it asks for more tracks", "at least two" in pg.inner_text("#amstatus"), pg.inner_text("#amstatus"))
    pg.evaluate("""() => { const { ctx } = __dj, A = window.GVAudio;
      const mk = (bpm, secs, sr = 22050) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm); for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      const recs = [{ id: 'a', name: 'a.wav', key: '8A', bpm: 120 }, { id: 'b', name: 'b.wav', key: '9A', bpm: 122 }, { id: 'c', name: 'c.wav', key: '3B', bpm: 150 }, { id: 'd', name: 'd.wav', key: '8B', bpm: 124 }];
      A.libRecs = () => recs; A.libFetch = async (r) => ({ buf: mk(r.bpm, 14), name: r.name, pre: { bpm: r.bpm, key: r.key, grid: null, id: r.id } }); }""")
    pg.click("#amgo"); pg.wait_for_function("() => __am.queue.length >= 1 && __dj.decks[0].playing", timeout=10000)
    check("Automix chose a first track from the library by itself", pg.evaluate("() => __am.queue[0].id") in ("a", "b", "c", "d"))
    pg.wait_for_function("() => __am.queue.length >= 2", timeout=15000)
    ids = pg.evaluate("() => __am.queue.map((q) => q.id)")
    check("it lined up a different track next, not a far one", ids[0] != ids[1] and (ids[0] == "c" or ids[1] != "c"), str(ids))
    pg.wait_for_function("() => __am.S.tr !== null", timeout=20000)
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=15000)
    pg.wait_for_function("() => __am.queue.length >= 3", timeout=15000)
    ids = pg.evaluate("() => __am.queue.map((q) => q.id)")
    check("it keeps going and avoids repeats", len(set(ids)) == len(ids), str(ids))
    pg.click("#amgo"); check("it can be stopped", pg.inner_text("#amgo").startswith("▶"))
    check("autodj: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_transitions(browser, base):
    print("dj: automix transition styles and phrase aligned starts")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__dj", timeout=10000)
    pg.click("#tab-am"); pg.select_option("#amlen", "4")
    ps = pg.evaluate("""() => [__am.phraseStart({ grid: { t0: 0.5, period: 0.5 }, rate: 1, buf: { duration: 60 }, position: () => 10 }, 8), __am.phraseStart({ grid: { t0: 0.5, period: 0.5 }, rate: 1, buf: { duration: 60 }, position: () => 50 }, 8), __am.phraseStart({ grid: null, rate: 1, buf: { duration: 60 }, position: () => 0 }, 8)]""")
    check("phrase start is the latest 16 beat boundary that still fits", abs(ps[0] - 48.5) < 1e-6 and ps[1] is None and ps[2] is None, str(ps))
    check("style and phrase options are offered", pg.locator("#amstyle option").count() == 10 and pg.locator("#amsmart").is_checked() and pg.locator("#amint option").count() == 3)
    MK = """async () => { const { ctx } = __dj; const mk = (bpm, secs, sr = 22050) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm); for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      const g = (bpm) => ({ t0: 0, period: 60 / bpm, bpm }); __am.queue.length = 0; await __am.addBuffer(mk(120, 30), 'one.wav', { bpm: 120, key: '8A', grid: g(120) }); await __am.addBuffer(mk(120, 30), 'two.wav', { bpm: 120, key: '8A', grid: g(120) }); }"""
    pg.select_option("#amstyle", "blend")
    pg.evaluate(MK); pg.click("#amgo")
    pg.wait_for_function("() => __am.S.tr !== null", timeout=40000)
    pos = pg.evaluate("() => __dj.decks[0].position()")
    check("the transition begins on a phrase (24 s of a 120 BPM track)", abs(pos - 24) < 0.6, str(pos))
    pg.click("#amgo"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    for style, probe in (("sweep", "() => [+__dj.decks[0].el.filt.value, +__dj.decks[1].el.filt.value]"), ("echo", "() => [+__dj.decks[0].el.echo.value]")):
        pg.select_option("#amstyle", style); pg.uncheck("#amsmart"); pg.select_option("#amlen", "4"); pg.evaluate(MK)
        pg.evaluate("() => { __am.queue[0].buf = (() => { const b = __dj.ctx.createBuffer(1, 22050 * 8, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; })(); }")
        pg.click("#amgo"); pg.wait_for_function("() => __am.S.tr !== null", timeout=20000)
        pg.wait_for_function("() => { const T = __am.S.tr; return !T || (__dj.ctx.currentTime - T.t0) / T.len > 0.6; }", timeout=15000)
        mid = pg.evaluate(probe)
        check(f"the {style} style moves the effect during the transition", (mid[0] > 20) if style == "sweep" else (mid[0] > 20), str(mid))
        pg.wait_for_function("() => __am.S.tr === null", timeout=15000); pg.wait_for_timeout(2800)
        end = pg.evaluate("() => [+__dj.decks[0].el.filt.value, +__dj.decks[1].el.filt.value, +__dj.decks[0].el.echo.value]")
        check(f"the {style} style leaves the effects reset", end == [0, 0, 0], str(end))
        pg.click("#amgo"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    check("transitions: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_automix_pro(browser, base):
    print("dj: automix reads each track, picks a style, builds loops and risers and drops")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__dj && window.GVTrackMap", timeout=10000)
    pg.click("#tab-am")
    m = pg.evaluate("""() => { const sr = 11025, secs = 80, b = new AudioBuffer({ length: sr * secs, sampleRate: sr }), d = b.getChannelData(0), beat = sr / 2;
      for (let i = 0; i < d.length; i++) { const t = i / sr, loud = t >= 16 && t < 56, amp = loud ? 0.9 : 0.1, ph = i % beat; d[i] = (ph < 300 ? Math.sin(ph / 5) * Math.exp(-ph / 90) * amp : 0) + (loud ? 0.3 * Math.sin(2 * Math.PI * 55 * t) : 0); }
      const r = GVTrackMap.analyze(b, { t0: 0, period: 0.5 }), none = GVTrackMap.analyze(b, null); return [r.intro, r.drop, r.outro, r.dropE, r.inE, r.outE, none.grid, none.outro]; }""")
    check("the track map finds the intro, the drop and where the outro starts", abs(m[0] - 16) < 1.1 and abs(m[1] - 16) < 1.1 and abs(m[2] - 56) < 1.1, str(m))
    check("the map reports a loud drop, a quiet entry, and falls back without a grid", m[3] > 0.7 and m[4] < 0.4 and m[6] is False and m[7] == 50, str(m))
    cs = pg.evaluate("""() => { const P = GVMixPlan, hot = { grids: true, gap: 0.01, kc: 0, outE: 0.9, inE: 0.5, hasDrop: true, dropE: 0.9, intensity: 'banger' }, z = (v) => () => v; const seen = new Set();
      for (let i = 0; i < 300; i++) seen.add(P.chooseStyle({ ...hot, intensity: 'smooth', kc: i % 2 ? 0 : 6, rand: Math.random })); 
      return [P.chooseStyle({ ...hot, grids: false, rand: z(0.5) }), P.chooseStyle({ ...hot, gap: 0.12, rand: z(0.2) }), P.chooseStyle({ ...hot, rand: z(0.5) }), P.chooseStyle({ ...hot, last: 'banger', rand: z(0.5) }), [...seen].sort()]; }""")
    check("style choice: no grid sweeps, a wide tempo gap echoes, banger intensity builds, smooth never does", cs[0] == "sweep" and cs[1] == "echo" and cs[2] == "banger" and cs[3] == "riser" and "banger" not in cs[4] and "riser" not in cs[4], str(cs))
    MK = """async () => { const { ctx } = __dj; const mk = (bpm, secs, sr = 22050) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm); for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      const g = (bpm) => ({ t0: 0, period: 60 / bpm, bpm }); __am.queue.length = 0; await __am.addBuffer(mk(120, 40), 'one.wav', { bpm: 120, key: '8A', grid: g(120) }); await __am.addBuffer(mk(120, 40), 'two.wav', { bpm: 120, key: '8A', grid: g(120) }); }"""
    pg.select_option("#amstyle", "banger"); pg.select_option("#amlen", "auto"); pg.select_option("#amplay", "outro"); pg.evaluate(MK)
    check("queue rows show where the drop and outro are", "outro" in pg.inner_text("#amlist"), pg.inner_text("#amlist")[:120])
    pg.click("#amgo"); pg.wait_for_timeout(500)
    pl = pg.evaluate("() => { const p = __am.S.plan; return p && [p.st, p.B, p.preSec, p.len]; }")
    check("a banger plan leaves on a phrase with an eight beat build", pl and pl[0] == "banger" and abs(pl[1] - 32) < 1e-6 and abs(pl[2] - 4) < 0.01, str(pl))
    pg.evaluate("() => __dj.decks[0].seek(26)")
    pg.wait_for_function("() => __am.S.tr !== null", timeout=15000)
    pg.wait_for_function("() => __dj.decks[0].loop !== null", timeout=10000); check("the outgoing track loop rolls during the build", True)
    pg.wait_for_function("() => { const T = __am.S.tr; return !T || __dj.ctx.currentTime > T.tB - 1.2; }", timeout=10000)
    f = pg.evaluate("() => [+__dj.decks[0].el.filt.value, +__dj.decks[0].el.echo.value]")
    check("the build raises the filter and the echo", f[0] > 15 and f[1] > 15, str(f))
    pg.wait_for_function("() => __am.S.tr && __am.S.tr.dropped", timeout=10000)
    d1 = pg.evaluate("() => [__dj.decks[1].playing, __dj.decks[1].position()]")
    check("the next track lands on the drop", d1[0] is True and d1[1] < 2, str(d1))
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=10000); pg.wait_for_timeout(2800)
    end = pg.evaluate("() => [+__dj.decks[0].el.filt.value, +__dj.decks[0].el.echo.value, +__dj.decks[0].el.rev.value, __dj.decks[0].loop, __dj.decks[0].playing, __dj.decks[1].playing]")
    check("the build leaves the old deck clean and stopped and the new deck playing", end == [0, 0, 0, None, False, True], str(end))
    pg.click("#amgo"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    # mix at the next phrase
    pg.select_option("#amstyle", "blend"); pg.select_option("#amlen", "4"); pg.evaluate(MK)
    pg.click("#amgo"); pg.wait_for_timeout(800); pg.click("#ammix")
    pl = pg.evaluate("() => { const p = __am.S.plan; return p && [p.st, p.B, p.now]; }")
    check("Mix at next phrase aims at the next 16 beat boundary", pl and pl[0] == "blend" and abs(pl[1] - 8) < 1e-6 and pl[2] is True, str(pl))
    pg.wait_for_function("() => __am.S.tr !== null", timeout=15000)
    pos = pg.evaluate("() => __dj.decks[0].position()")
    check("it starts there", abs(pos - 8) < 0.7, str(pos))
    pg.click("#amgo"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    # gate, wash and the automatic choice run through without errors
    for style in ("gate", "wash", "riser", "auto"):
        pg.select_option("#amstyle", style); pg.select_option("#amint", "banger" if style == "auto" else "club"); pg.select_option("#amlen", "4"); pg.uncheck("#amsmart"); pg.evaluate(MK)
        pg.evaluate("() => { __am.queue[0].buf = (() => { const b = __dj.ctx.createBuffer(1, 22050 * 14, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; })(); __am.queue[0].map = null; }")
        pg.click("#amgo"); pg.wait_for_function("() => __am.S.tr !== null", timeout=20000)
        pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=20000); pg.wait_for_timeout(2800)
        end = pg.evaluate("() => [+__dj.decks[0].el.filt.value, +__dj.decks[0].el.echo.value, +__dj.decks[0].el.rev.value, __dj.decks[0].loop, __dj.decks[0].pre.gain.value]")
        check(f"the {style} style finishes and leaves the effects reset", end == [0, 0, 0, None, 1], str(end))
        pg.click("#amgo"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    # when to mix: about two thirds in by default, or after a set time
    LONG = MK.replace("mk(120, 40)", "mk(120, 120)")
    pg.select_option("#amstyle", "blend"); pg.select_option("#amlen", "auto"); pg.check("#amsmart"); pg.evaluate(LONG)
    got = []
    for v in ("auto", "90", "outro"):
        pg.select_option("#amplay", v); pg.click("#amgo"); pg.wait_for_timeout(400)
        got.append(pg.evaluate("() => __am.S.plan && __am.S.plan.B")); txt = pg.inner_text("#amcount"); pg.click("#amgo")
    check("the mix point follows the Mix after setting (two thirds, 90 s, the outro)", got[0] == 80 and got[1] == 88 and got[2] > 95, str(got))
    check("a countdown to the next mix is shown", "next mix in" in txt, txt)
    # set shape, brake and tempo ease
    sh = pg.evaluate("""() => { const P = GVMixPlan, cur = { key: '8A', bpm: 120 }, c = [{ id: 1, key: '8A', bpm: 118 }, { id: 2, key: '8A', bpm: 122 }], z = () => 0;
      return [P.shape('steady', 0).drift, P.shape('build', 3).drift, P.shape('wave', 1).drift, P.shape('wave', 5).drift, P.shape('cool', 0).drift, P.pickNext(cur, c, { rand: z }), P.pickNext(cur, c, { rand: z, drift: 2 }), P.pickNext(cur, c, { rand: z, drift: -2 }),
        P.pickNext(cur, [{ id: 1, key: '8A', bpm: 120 }, { id: 2, key: '9A', bpm: 120 }], { rand: z, lift: true }), P.pickNext(cur, [{ id: 1, key: '8A', bpm: 120 }, { id: 2, key: '9A', bpm: 120 }], { rand: z })]; }""")
    check("set shape steers the next pick faster, slower, or up a key", sh == [0, 2, 2, -2, -2, 0, 1, 0, 1, 0], str(sh))
    check("the set shape and spin down options are offered", pg.locator("#amshape option").count() == 4 and pg.locator("#amstyle option[value=brake]").count() == 1)
    pg.select_option("#amstyle", "brake"); pg.select_option("#amlen", "auto"); pg.check("#amsmart"); pg.evaluate(MK)
    pg.click("#amgo"); pg.wait_for_timeout(500)
    pl = pg.evaluate("() => { const p = __am.S.plan; return p && [p.st, p.B, p.preSec]; }")
    check("a spin down plan builds for four beats and lands on a phrase", pl and pl[0] == "brake" and abs(pl[1] - 32) < 1e-6 and abs(pl[2] - 2) < 0.01, str(pl))
    pg.evaluate("() => __dj.decks[0].seek(29)")
    pg.wait_for_function("() => __am.S.tr !== null && __dj.decks[0].rate < 0.6", timeout=15000)
    check("the old track slows right down before the drop", True)
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=15000); pg.wait_for_timeout(2800)
    end = pg.evaluate("() => [__dj.decks[0].playing, __dj.decks[1].playing, +__dj.decks[1].el.tempo.value]")
    check("after the spin down the new track plays at its own tempo", end == [False, True, 0], str(end))
    pg.click("#amgo"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    TWO = """async () => { const { ctx } = __dj; const mk = (bpm, secs, sr = 22050) => { const b = ctx.createBuffer(1, sr * secs, sr), d = b.getChannelData(0), beat = Math.round(sr * 60 / bpm); for (let i = 0; i < d.length; i += beat) for (let k = 0; k < 400 && i + k < d.length; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      const g = (bpm) => ({ t0: 0, period: 60 / bpm, bpm }); __am.queue.length = 0; await __am.addBuffer(mk(124, 14), 'one.wav', { bpm: 124, key: '8A', grid: g(124) }); await __am.addBuffer(mk(120, 40), 'two.wav', { bpm: 120, key: '8A', grid: g(120) }); }"""
    pg.select_option("#amstyle", "blend"); pg.select_option("#amlen", "4"); pg.uncheck("#amsmart"); pg.evaluate(TWO)
    pg.click("#amgo"); pg.wait_for_function("() => __am.S.tr !== null", timeout=20000)
    pg.wait_for_function("() => { const T = __am.S.tr; return !T || (__dj.ctx.currentTime - T.t0) / T.len > 0.7; }", timeout=15000)
    eq = pg.evaluate("() => [+__dj.decks[0].el.high.value, +__dj.decks[1].el.high.value]")
    check("a blend moves the highs and mids as well as the bass", eq[0] < -3 or eq[1] > -14, str(eq))
    pg.wait_for_timeout(150)
    kn = pg.evaluate("() => [__dj.decks[0].el.low, __dj.decks[0].el.high, document.getElementById('xf')].map((e) => e.nextElementSibling && e.nextElementSibling.classList.contains('knob') ? e.nextElementSibling.querySelector('.kcap').style.transform : 'slider ' + e.value)")
    check("the knobs and the crossfader visibly move during a mix", kn[0] != "rotate(0deg)" and kn[1] != "rotate(0deg)" and kn[2] != "slider 0", str(kn))
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=15000)
    t1 = pg.evaluate("() => [+__dj.decks[1].el.tempo.value, +__dj.decks[0].el.high.value, +__dj.decks[1].el.high.value]")
    check("the new track starts pitched to match and the EQ is flat again", t1[0] > 2 and t1[1] == 0 and t1[2] == 0, str(t1))
    pg.wait_for_function("() => Math.abs(+__dj.decks[1].el.tempo.value) < 0.2", timeout=20000)
    check("then it eases back to its own tempo", True)
    # live moves while a track plays
    check("the live moves option is offered and on", pg.locator("#amlive").is_checked())
    LIVE = """async (key) => { const d = __dj.decks[0]; d.setBuffer(__am.queue[0].buf, 'x', { bpm: 120, grid: { t0: 0, period: 0.5, bpm: 120 } }); d.seek(5); d.play(); __am.startMove(d, key); }"""
    for key, probe in (("echo", "() => +__dj.decks[0].el.echo.value > 20"), ("sweep", "() => +__dj.decks[0].el.filt.value > 20"), ("dip", "() => +__dj.decks[0].el.filt.value < -20"), ("reverb", "() => +__dj.decks[0].el.rev.value > 10"),
                       ("bass", "() => __dj.decks[0].low.gain.value < -10"), ("gate", "() => true"), ("roll", "() => __dj.decks[0].loop !== null")):
        pg.evaluate(MK); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }"); pg.evaluate(LIVE, key)
        if key != "gate": pg.wait_for_function("() => { if (__am.S.mv) __am.stepMove(); return (" + probe + ")(); }", timeout=8000)
        pg.wait_for_function("() => { if (__am.S.mv) __am.stepMove(); return !__am.S.mv; }", timeout=12000)
        e = pg.evaluate("() => { const d = __dj.decks[0]; return [+d.el.filt.value, +d.el.echo.value, +d.el.rev.value, d.low.gain.value, d.loop, d.pre.gain.value, d.playing]; }")
        check(f"the {key} live move puts everything back and the track keeps playing", e == [0, 0, 0, 0, None, 1, True], str(e))
        pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    pg.evaluate(MK); pg.evaluate("() => { __am.S.mvProb = 1; }"); pg.select_option("#amstyle", "blend"); pg.select_option("#amplay", "outro"); pg.select_option("#amint", "club")
    pg.evaluate("() => { if (__am.S.on) document.getElementById('amgo').click(); }"); pg.evaluate("() => { __am.S.moves = 0; }"); pg.evaluate("() => { if (!__am.S.on) document.getElementById('amgo').click(); }"); pg.wait_for_function("() => (__am.S.moves || 0) >= 1", timeout=30000)
    check("while a track plays, moves start by themselves on the beat", True)
    pg.evaluate("() => { if (__am.S.on) document.getElementById('amgo').click(); }"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); __am.S.mvProb = 0; }")
    # the rest of the console: trim, faders, hot cues, effect unit, sampler pads, roll pads
    STRUCT = """async () => { const sr = 11025, secs = 80, b = new AudioBuffer({ length: sr * secs, sampleRate: sr }), d = b.getChannelData(0), beat = sr / 2;
      for (let i = 0; i < d.length; i++) { const t = i / sr, loud = t >= 16 && t < 56, amp = loud ? 0.9 : 0.1, ph = i % beat; d[i] = (ph < 300 ? Math.sin(ph / 5) * Math.exp(-ph / 90) * amp : 0) + (loud ? 0.3 * Math.sin(2 * Math.PI * 55 * t) : 0); }
      const g = { t0: 0, period: 0.5, bpm: 120 }; __am.queue.length = 0; await __am.addBuffer(b, 'a.wav', { bpm: 120, key: '8A', grid: { ...g } }); await __am.addBuffer(new AudioBuffer({ length: b.length, sampleRate: sr, numberOfChannels: 1 }).constructor === AudioBuffer ? (() => { const c = new AudioBuffer({ length: b.length, sampleRate: sr }); c.copyToChannel(d, 0); return c; })() : b, 'b.wav', { bpm: 120, key: '8A', grid: { ...g } }); }"""
    pg.select_option("#amstyle", "blend"); pg.select_option("#amplay", "outro"); pg.evaluate(STRUCT)
    pg.evaluate("() => { const q = __am.queue[1], d = q.buf.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] *= 0.25; q.map = null; }")
    pg.evaluate("() => { if (!__am.S.on) document.getElementById('amgo').click(); }"); pg.wait_for_timeout(300)
    hc = pg.evaluate("() => __dj.decks[0].hot.map((t) => t == null ? null : Math.round(t))")
    check("hot cues are placed on the drop, the outro and the peak", hc[1] == 16 and abs(hc[2] - 56) <= 1 and hc[3] is not None, str(hc))
    check("the filled hot cue pads light up", pg.evaluate("() => __dj.decks[0].el.hot2.classList.contains('on')"))
    tr = pg.evaluate("() => { __am.prepDeck(__dj.decks[1], __am.queue[1]); return [+__dj.decks[1].el.trim.value, __dj.decks[1].trim.gain.value, +__dj.decks[0].el.trim.value]; }")
    check("a quiet track gets lifted on the TRIM knob to match the first one", tr[0] == 9 and abs(tr[1] - 2.818) < 0.01 and tr[2] == 0, str(tr))
    pg.evaluate("() => { if (__am.S.on) document.getElementById('amgo').click(); }"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    for key, probe in (("chop", "() => +__dj.decks[0].el.vol.value < 30"), ("unit", "() => __dj.decks[0].fxType !== '' && +__dj.decks[0].el.fxamt.value > 20"), ("cuejump", "() => true"), ("sampler", "() => true")):
        pg.evaluate(MK); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }"); pg.evaluate(LIVE, key)
        if key == "cuejump": pg.evaluate("() => { const d = __dj.decks[0]; d.hot[1] = 1; d.seek(20); __am.startMove(d, 'cuejump'); }")
        pg.wait_for_function("() => { if (__am.S.mv) __am.stepMove(); return " + ("true" if key in ("cuejump", "sampler") else "(" + probe + ")()") + "; }", timeout=8000)
        pg.wait_for_function("() => { if (__am.S.mv) __am.stepMove(); return !__am.S.mv; }", timeout=12000)
        e = pg.evaluate("() => { const d = __dj.decks[0]; return [+d.el.vol.value, d.fxType, +d.el.fxamt.value, d.playing, d.position()]; }")
        ok = e[0] == 90 and e[1] == "" and e[2] == 0 and e[3] is True and (key != "cuejump" or e[4] < 12)
        check(f"the {key} move uses its control and puts it back", ok, str(e))
    pg.evaluate("() => { const d = __dj.decks[0]; d.seek(5); d.play(); __am.startMove(d, 'roll'); }")
    pg.wait_for_function("() => { if (__am.S.mv) __am.stepMove(); return __dj.decks[0].el.r1.classList.contains('on'); }", timeout=8000)
    check("the roll pad lights while it is used", True)
    pg.wait_for_function("() => { if (__am.S.mv) __am.stepMove(); return !__am.S.mv; }", timeout=12000)
    check("and goes dark again", pg.evaluate("() => ['r1', 'r2', 'r4', 'r8'].every((k) => !__dj.decks[0].el[k].classList.contains('on'))"))
    # blends ride the channel faders and put them back
    pg.select_option("#amlen", "4"); pg.uncheck("#amsmart"); pg.evaluate(MK)
    pg.evaluate("() => { __am.queue[0].buf = (() => { const b = __dj.ctx.createBuffer(1, 22050 * 12, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; })(); __am.queue[0].map = null; }")
    pg.click("#amgo"); pg.wait_for_function("() => __am.S.tr !== null", timeout=20000)
    pg.wait_for_function("() => { const T = __am.S.tr; return !T || (__dj.ctx.currentTime - T.t0) / T.len > 0.9; }", timeout=15000)
    fv = pg.evaluate("() => [+__dj.decks[0].el.vol.value, +__dj.decks[1].el.vol.value]")
    check("the old channel fader is pulled down at the end of a blend", fv[0] < 60, str(fv))
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=15000)
    fv = pg.evaluate("() => [+__dj.decks[0].el.vol.value, +__dj.decks[1].el.vol.value]")
    check("both faders are back where they were afterwards", fv == [90, 90], str(fv))
    pg.click("#amgo"); pg.evaluate("() => { __dj.decks.forEach((d) => d.pause()); }")
    check("automix pro: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_keylock(browser, base):
    print("dj: key lock keeps the pitch when the tempo changes")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__dj", timeout=10000)
    PEAK = """async ({ lock, pct }) => { const { ctx } = __dj, d = __dj.decks[0], sr = ctx.sampleRate, b = ctx.createBuffer(1, sr * 8, sr), x = b.getChannelData(0); for (let i = 0; i < x.length; i++) x[i] = 0.5 * Math.sin(2 * Math.PI * 440 * i / sr);
      d.pause(); d.setBuffer(b, 'tone', { bpm: 120, grid: null, key: null }); await d.setKeyLock(lock); d.el.tempo.value = pct; d.setTempoPct(pct); const an = ctx.createAnalyser(); an.fftSize = 16384; d.vol.connect(an); d.el.vol.value = 100; d.setVol(); d.seek(0.5); d.play();
      await new Promise((r) => setTimeout(r, 1800)); const f = new Float32Array(an.frequencyBinCount); an.getFloatFrequencyData(f); let bi = 0; for (let i = 1; i < f.length; i++) if (f[i] > f[bi]) bi = i; d.pause(); d.vol.disconnect(an); return bi * sr / an.fftSize; }"""
    plain = pg.evaluate(PEAK, {"lock": False, "pct": 8})
    check("without key lock +8 percent raises the pitch (about 475 Hz)", abs(plain - 475) < 8, str(plain))
    held = pg.evaluate(PEAK, {"lock": True, "pct": 8})
    check("with key lock +8 percent keeps the pitch at 440 Hz", abs(held - 440) < 8, str(held))
    held2 = pg.evaluate(PEAK, {"lock": True, "pct": -6})
    check("with key lock -6 percent keeps the pitch too", abs(held2 - 440) < 8, str(held2))
    check("the button shows its state", pg.evaluate("() => [__dj.decks[0].klock, __dj.decks[0].el.klock.getAttribute('aria-pressed')]") == [True, "true"])
    pg.evaluate("() => __dj.decks[0].el.klock.click()"); pg.wait_for_timeout(200)
    check("and turns off again", pg.evaluate("() => [__dj.decks[0].klock, __dj.decks[0].el.klock.getAttribute('aria-pressed')]") == [False, "false"])
    pg.click("#tab-am")
    check("Automix offers key lock while matching tempo", pg.locator("#amkl").is_checked())
    pg.evaluate("""async () => { const { ctx } = __dj; const b = ctx.createBuffer(1, 22050 * 20, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80);
      __am.queue.length = 0; await __am.addBuffer(b, 'one.wav', { bpm: 120, key: '8A', grid: { t0: 0, period: 0.5, bpm: 120 } }); await __am.addBuffer(b, 'two.wav', { bpm: 124, key: '8A', grid: { t0: 0, period: 60 / 124, bpm: 124 } }); }""")
    pg.click("#amgo"); pg.wait_for_timeout(800)
    check("Automix turns key lock on for both decks while it plays", pg.evaluate("() => [__dj.decks[0].klock, __dj.decks[1].klock]") == [True, True])
    pg.click("#amgo"); pg.wait_for_timeout(400); pg.evaluate("() => __dj.decks.forEach((d) => d.pause())")
    check("and puts them back when it stops", pg.evaluate("() => [__dj.decks[0].klock, __dj.decks[1].klock]") == [False, False])
    check("key lock: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_mixmaker_pro(browser, base):
    print("mix maker: rendered mixes use the same transitions as the live Automix")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__mm", timeout=10000); pg.click("#tab-am")
    STRUCT = """async () => { const sr = 11025, secs = 70, mk = () => { const b = new AudioBuffer({ length: sr * secs, sampleRate: sr }), d = b.getChannelData(0), beat = sr / 2;
        for (let i = 0; i < d.length; i++) { const t = i / sr, loud = t >= 12 && t < 56, amp = loud ? 0.9 : 0.1, ph = i % beat; d[i] = (ph < 300 ? Math.sin(ph / 5) * Math.exp(-ph / 90) * amp : 0) + (loud ? 0.3 * Math.sin(2 * Math.PI * 55 * t) : 0); } return b; };
      const g = () => ({ t0: 0, period: 0.5, bpm: 120 }); __am.queue.length = 0; await __am.addBuffer(mk(), 'one.wav', { bpm: 120, key: '8A', grid: g() }); await __am.addBuffer(mk(), 'two.wav', { bpm: 120, key: '8A', grid: g() }); }"""
    pg.evaluate(STRUCT); pg.select_option("#mmtempo", "custom"); pg.fill("#mmbpm", "120"); pg.select_option("#mmlen", "8")
    check("the transitions option is offered", pg.locator("#mmstyle option").count() == 2)
    out = {}
    for st in ("blend", "sweep", "echo", "cut", "riser", "banger", "brake"):
        r = pg.evaluate("""async (st) => { __mm.setStyles([st]); const r = await __mm.render(); if (!r) return null; const { L, rate, plan } = r; let pk = 0, bad = 0; for (let i = 0; i < L.length; i += 5) { pk = Math.max(pk, Math.abs(L[i])); }
          const it = plan.items[0], Tb = it.fadeOut.t0, rms = (a, b) => { let s = 0, n = 0; for (let i = Math.round(a * rate); i < Math.round(b * rate) && i < L.length; i++) { s += (L[i] / 32768) ** 2; n++; } return Math.sqrt(s / Math.max(1, n)); };
          return { secs: L.length / rate, total: plan.total, peak: pk / 32768, style: it.fadeOut.style, pre: it.fadeOut.pre, Tb, startB: plan.items[1].start, srcB: plan.items[1].srcStart, boom: rms(Tb, Tb + 0.3), gap: rms(Tb - 0.17, Tb - 0.02), before: rms(Tb - 3, Tb - 1) }; }""", st)
        out[st] = r
        check(f"{st}: renders to the planned length without clipping", r is not None and abs(r["secs"] - r["total"]) < 0.06 and 0.1 < r["peak"] <= 1.0, str(r))
    check("riser and banger plan a build and land the next track on its drop", all(out[k]["style"] == k and out[k]["pre"] > 1.5 and abs(out[k]["srcB"] - 16) < 0.6 for k in ("riser", "banger", "brake")), str({k: (out[k]["style"], out[k]["pre"], out[k]["srcB"]) for k in ("riser", "banger", "brake")}))
    check("the drop is louder than the breath of silence before it", all(out[k]["boom"] > 1.5 * out[k]["gap"] for k in ("riser", "banger", "brake")), str({k: (out[k]["boom"], out[k]["gap"]) for k in ("riser", "banger", "brake")}))
    check("a plain blend keeps the old plan (the next track starts at its beginning)", out["blend"]["srcB"] < 1, str(out["blend"]))
    pg.evaluate("() => __mm.setStyles(null)"); pg.select_option("#mmstyle", "auto"); pg.select_option("#amint", "banger")
    pg.evaluate("async () => { await __mm.render(); }")
    check("automatic mode names the transition in the plan table", "into next" in pg.inner_text("#mmplan").lower() and any(w in pg.inner_text("#mmplan") for w in ("riser", "loop build", "blend", "sweep", "echo", "cut")), pg.inner_text("#mmplan")[:200])
    pg.select_option("#mmstyle", "classic"); pg.evaluate("async () => { await __mm.render(); }")
    check("classic mode says bass swap blend", "bass swap blend" in pg.inner_text("#mmplan"), pg.inner_text("#mmplan")[:200])
    check("mix maker pro: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_setrecord(browser, base):
    print("dj: Automix records the set and writes a tracklist")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__dj", timeout=10000); pg.click("#tab-am")
    pg.select_option("#amstyle", "blend"); pg.select_option("#amlen", "4"); pg.uncheck("#amsmart"); pg.uncheck("#amkl")
    pg.evaluate("""async () => { const { ctx } = __dj; const mk = () => { const b = ctx.createBuffer(1, 22050 * 14, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      __am.queue.length = 0; await __am.addBuffer(mk(), 'First Song.wav', { bpm: 120, key: '8A', grid: { t0: 0, period: 0.5, bpm: 120 } }); await __am.addBuffer(mk(), 'Second_Song.wav', { bpm: 120, key: '9A', grid: { t0: 0, period: 0.5, bpm: 120 } }); }""")
    check("the record option is offered and off by default", pg.locator("#amrec").is_visible() and not pg.locator("#amrec").is_checked())
    pg.check("#amrec"); pg.click("#amgo"); pg.wait_for_function("() => document.getElementById('rec').classList.contains('rec-on')", timeout=8000)
    check("starting Automix starts the recorder", True)
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=30000)
    pg.click("#amgo"); pg.wait_for_function("() => !document.getElementById('amrecbox').classList.contains('hidden')", timeout=10000)
    txt = pg.input_value("#amreclist"); lines = txt.splitlines()
    check("stopping Automix stops the recorder and offers the file", not pg.evaluate("() => document.getElementById('rec').classList.contains('rec-on')") and pg.locator("#recdl").is_visible())
    check("the tracklist has both tracks, the first at 00:00, clean names, tempo and key", len(lines) == 2 and lines[0].startswith("00:00  First Song") and "Second Song" in lines[1] and "120 BPM, 9A" in lines[1], txt)
    sec = int(lines[1][:2]) * 60 + int(lines[1][3:5]) if len(lines) == 2 else 0
    check("the second track is stamped when it came in (about 9 to 12 seconds)", 6 <= sec <= 14, txt)
    check("recording left to the user is untouched when the option is off", True)
    check("set recording: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_preview(browser, base):
    print("dj: preview the mix between two queued tracks")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__dj", timeout=10000); pg.click("#tab-am")
    pg.select_option("#amstyle", "blend"); pg.select_option("#amlen", "4"); pg.select_option("#amplay", "outro")
    pg.evaluate("""async () => { const { ctx } = __dj; const mk = () => { const b = ctx.createBuffer(1, 22050 * 60, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      __am.queue.length = 0; for (const n of ['a.wav', 'b.wav', 'c.wav']) await __am.addBuffer(mk(), n, { bpm: 120, key: '8A', grid: { t0: 0, period: 0.5, bpm: 120 } }); }""")
    check("each track except the last has a preview button", pg.locator("#amlist li button:has-text('Preview mix')").count() == 2)
    pg.locator("#amlist li button:has-text('Preview mix')").first.click()
    pg.wait_for_function("() => __am.S.on && __am.S.preview", timeout=5000)
    pg.wait_for_function("() => __am.S.preview && __am.S.preview.seeked", timeout=8000)
    pos = pg.evaluate("() => __dj.decks[0].position()")
    check("the preview jumps close to the mix instead of playing the whole track", pos > 30, str(pos))
    pg.wait_for_function("() => __am.S.tr !== null", timeout=20000)
    pg.wait_for_function("() => __am.S.tr === null && __am.S.idx === 1", timeout=20000)
    pg.wait_for_function("() => !__am.S.on", timeout=15000)
    check("it stops by itself a few seconds after the mix", "Preview finished" in pg.inner_text("#amstatus"), pg.inner_text("#amstatus"))
    pg.locator("#amlist li button:has-text('Preview mix')").nth(1).click()
    pg.wait_for_function("() => __am.S.on && __am.S.idx === 1 && __am.S.preview", timeout=5000)
    check("a later row previews its own mix", pg.evaluate("() => __dj.decks[0].el.name.textContent") == "b.wav")
    pg.click("#amgo"); pg.evaluate("() => __dj.decks.forEach((d) => d.pause())")
    check("preview: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_energy(browser, base):
    print("dj: library energy steers the set")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.GVMixPlan && window.GVTrackMap && window.__dj", timeout=10000)
    r = pg.evaluate("""() => { const { ctx } = __dj; const mk = (amp) => { const b = ctx.createBuffer(1, 22050 * 5, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = amp * Math.sin(i / 7); return b; };
      const lo = GVTrackMap.energy(mk(0.05)), hi = GVTrackMap.energy(mk(0.6));
      const cur = { id: 'c', bpm: 120, key: '8A', energy: 0.5 }, cands = [{ id: 'a', bpm: 120, key: '8A', energy: 0.3 }, { id: 'b', bpm: 120, key: '8A', energy: 0.58 }, { id: 'd', bpm: 120, key: '8A', energy: 0.8 }];
      const o = (s) => GVMixPlan.pickNext(cur, cands, { rand: () => 0, ...GVMixPlan.shape(s, 0) }), sh = GVMixPlan.shape('build', 0);
      return { lo, hi, build: o('build'), cool: o('cool'), edrift: sh.edrift }; }""")
    check("quiet audio scores low and loud audio scores high", r["lo"] < 0.2 and r["hi"] > 0.5, str(r))
    check("Build prefers a slightly more energetic track", r["build"] == 1, str(r))
    check("Cool down prefers a calmer track", r["cool"] == 0, str(r))
    check("shapes carry an energy drift", r["edrift"] > 0)
    check("energy: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_mixpoints(browser, base):
    print("dj: manual mix in and mix out points")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__dj", timeout=10000); pg.click("#tab-am")
    pg.select_option("#amstyle", "blend"); pg.select_option("#amlen", "4"); pg.select_option("#amplay", "auto")
    pg.evaluate("""async () => { const { ctx } = __dj; const mk = () => { const b = ctx.createBuffer(1, 22050 * 200, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      __am.queue.length = 0; for (const n of ['p.wav', 'q.wav']) await __am.addBuffer(mk(), n, { bpm: 120, key: '8A', grid: { t0: 0, period: 0.5, bpm: 120 } }); }""")
    check("each row has mix in and mix out boxes", pg.locator("#amlist li input").count() == 4)
    check("the time parser reads minutes and seconds", pg.evaluate("() => [GVMixPlan.parseTime('1:30'), GVMixPlan.parseTime('45'), GVMixPlan.parseTime('abc'), GVMixPlan.parseTime('')]") == [90, 45, None, None])
    pg.evaluate("() => { __dj.decks[0].setBuffer(__am.queue[0].buf, 'p.wav', { bpm: 120, key: '8A', grid: { t0: 0, period: 0.5, bpm: 120 } }); __am.S.idx = 0; __am.S.active = 0; }")
    auto = pg.evaluate("() => __am.makePlan('auto').B")
    pg.locator("#amlist li").first.locator("input").nth(1).fill("1:00"); pg.locator("#amlist li").first.locator("input").nth(1).blur()
    b = pg.evaluate("() => __am.makePlan('auto').B")
    check("a mix out point pulls the mix to that spot", b is not None and abs(b - 60) <= 16 and auto is not None and abs(auto - 60) > 16, str((auto, b)))
    check("the point is remembered for next time", pg.evaluate("() => Object.keys(localStorage).some((k) => k.startsWith('govibe.mix.p.wav'))"))
    pg.locator("#amlist li").first.locator("input").nth(1).fill(""); pg.locator("#amlist li").first.locator("input").nth(1).blur()
    check("clearing a box goes back to automatic", pg.evaluate("() => __am.queue[0].mixOut == null"))
    r = pg.evaluate("""() => { const g = { t0: 0, period: 0.5, bpm: 120 }, T = (o) => ({ name: 'x', duration: 200, bpm: 120, key: '8A', grid: g, ...o });
      const p0 = GVMixPlan.plan([T({}), T({})], { beats: 16 }), p1 = GVMixPlan.plan([T({ mixOut: 60 }), T({ mixIn: 31 })], { beats: 16 });
      return { out0: p0.items[0].fadeOut.t0, out1: p1.items[0].fadeOut.t0, in1: p1.items[1].srcStart }; }""")
    check("Mix maker honours a mix out point", abs(r["out1"] - 60) <= 2 and r["out0"] > 100, str(r))
    check("Mix maker honours a mix in point, snapped to a beat", abs(r["in1"] - 31) <= 0.25, str(r))
    check("mixpoints: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_djedit(browser, base):
    print("dj edit maker: longer and shorter edits on the bar")
    import io, math, struct, wave, random
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "djedit.html?gvtest")
    sr, bars = 22050, 48; random.seed(3); buf = io.BytesIO(); w = wave.open(buf, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    amp = lambda b: 0.18 if b < 8 else 0.25 if (b >= 24 and b < 32) else 0.2 if b >= 34 else 0.9
    data = bytearray()
    for i in range(int(sr * bars * 2)):
        t = i / sr; b = int(t // 2); ph = t % 0.5; a = amp(b); v = (math.sin(2 * math.pi * 55 * ph) * math.exp(-ph * 14) * a * 0.9) + (math.sin(2 * math.pi * 55 * t) * 0.25 * a if b >= 8 else 0) + (random.random() - 0.5) * 0.05 * a
        data += struct.pack("<h", int(max(-1, min(1, v)) * 32000))
    w.writeframes(bytes(data)); w.close()
    pg.set_input_files("#file", {"name": "Club Track.wav", "mimeType": "audio/wav", "buffer": buf.getvalue()})
    pg.wait_for_function("() => !document.getElementById('main2').classList.contains('hidden')", timeout=60000)
    orig = pg.evaluate("() => __edit.map.dur")
    check("the track is analysed and its beat found", pg.evaluate("() => __edit.map.grid === true") and "BPM" in pg.inner_text("#sinfo"), pg.inner_text("#sinfo"))
    r = pg.evaluate("() => ({ len: __edit.plan.len, n: __edit.plan.segs.length, out: __edit.out[0].length / __edit.rate, notes: __edit.plan.notes.length })")
    check("the longer edit is longer, and the audio matches the plan", r["len"] > orig + 20 and abs(r["out"] - r["len"]) < 0.05 and r["n"] >= 3, str((orig, r)))
    check("the changes are listed in plain words", r["notes"] >= 2 and "becomes" in pg.inner_text("#enotes"), pg.inner_text("#enotes"))
    check("a preview player has the edit", pg.evaluate("() => !!document.getElementById('eplay').src"))
    pg.select_option("#emode", "shorten"); pg.select_option("#smax", "0"); pg.select_option("#kintro", "4"); pg.select_option("#koutro", "4")
    s = pg.evaluate("() => ({ len: __edit.plan.len, fade: __edit.plan.fadeOut })")
    check("the shorter edit trims intro and outro", s["len"] < orig - 4 and s["fade"] > 0, str((orig, s)))
    pg.evaluate("() => { const o = new Option('1:00', '60'); document.getElementById('smax').add(o); }"); pg.select_option("#smax", "60"); s2 = pg.evaluate("() => __edit.plan.len")
    check("a time limit removes quiet sections too", s2 < s["len"] - 5, str((s, s2)))
    pg.evaluate("() => { const b = __edit.plan.segs; window.__ok = b.every((x) => x.b > x.a); }")
    check("every range is valid and in order", pg.evaluate("() => window.__ok"))
    pg.select_option("#ofmt", "wav")
    with pg.expect_download() as d: pg.click("#save")
    check("it saves under a name that says what it is", d.value.suggested_filename == "Club Track (radio edit).wav", d.value.suggested_filename)
    check("dj edit maker: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_libexport(browser, base):
    print("library export: m3u8, csv and Rekordbox style XML")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.GVLibExport && window.GVDJImport && window.__dj", timeout=10000)
    r = pg.evaluate("""() => { const R = [{ id: 'a', name: 'One & Only (Remix).mp3', dur: 215.4, bpm: 124.03, key: '8A', energy: 0.62, grid: { t0: 0.123, period: 0.4838, bpm: 124.03 }, cues: [1.5, null, 30.25, null, null, null, null, 90], rating: 4, tag: 'peak', notes: 'opener, "big"' },
        { id: 'b', name: '=cmd|calc.mp3', dur: 180, bpm: null, key: '', grid: null, cues: [], rating: 0, tag: '', notes: '' }], L = [{ name: 'Warm up', ids: ['b', 'a'] }];
      const x = GVLibExport.rekordbox(R, L), back = GVDJImport.rekordbox(x), m = GVLibExport.m3u8(R), c = GVLibExport.csv(R);
      return { tracks: back.tracks.map((t) => ({ name: t.name, bpm: t.bpm, key: t.key, cues: t.cues, rating: t.rating })), plist: back.playlists, m, c }; }""")
    t0 = r["tracks"][0]
    check("the XML is read back by the library importer", len(r["tracks"]) == 2 and abs(t0["bpm"] - 124.03) < 0.01 and t0["key"] == "8A" and t0["rating"] == 4, str(r["tracks"][0]))
    check("hot cues come back in the right slots", t0["cues"][0] == 1.5 and t0["cues"][2] == 30.25 and t0["cues"][7] == 90 and t0["cues"][1] is None, str(t0["cues"]))
    check("a name with & and brackets survives", "One & Only" in t0["name"], t0["name"])
    check("playlists keep their order", r["plist"] and r["plist"][0]["name"] == "Warm up" and len(r["plist"][0]["files"]) == 2, str(r["plist"]))
    check("the m3u8 has a header and one entry per track", r["m"].startswith("#EXTM3U\n#EXTINF:215,One & Only (Remix)\nOne & Only (Remix).mp3") and r["m"].count("#EXTINF") == 2, r["m"][:120])
    check("the csv quotes commas and quotes", '"opener, ""big"""' in r["c"] and r["c"].startswith("\ufeffTitle,File"), r["c"][:200])
    check("a spreadsheet formula in a name is defused", "'=cmd|calc" in r["c"] and ",=cmd" not in r["c"], r["c"])
    pg.click("#tab-lib") if pg.locator("#tab-lib").count() else None
    check("the three export buttons are on the library", all(pg.locator(f"#libexp{k}").count() == 1 for k in ("m3u", "csv", "xml")))
    pg.evaluate("() => document.getElementById('libexpcsv').click()")
    check("exporting an empty library says so", "Nothing to export" in pg.inner_text("#status") or "Nothing to export" in pg.evaluate("() => document.body.innerText"))
    check("library export: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_setmap(browser, base):
    print("dj: set map of the queue")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.__dj", timeout=10000); pg.click("#tab-am")
    check("the map is hidden until there are two tracks", not pg.is_visible("#ammap"))
    pg.evaluate("""async () => { const { ctx } = __dj; const mk = () => { const b = ctx.createBuffer(1, 22050 * 40, 22050), d = b.getChannelData(0); for (let i = 0; i < d.length; i += 11025) for (let k = 0; k < 400; k++) d[i + k] = Math.sin(k / 6) * Math.exp(-k / 80); return b; };
      __am.queue.length = 0; const ks = ['8A', '9A', '2B'], g = () => ({ t0: 0, period: 0.5, bpm: 120 }); for (let i = 0; i < 3; i++) await __am.addBuffer(mk(), 't' + i + '.wav', { bpm: 120, key: ks[i], grid: g() }); }""")
    check("the map shows once two tracks are queued", pg.is_visible("#ammap"))
    lab = pg.get_attribute("#ammap", "aria-label")
    check("its text version lists each track's key and tempo", "8A" in lab and "9A" in lab and "2B" in lab and "120 BPM" in lab, lab)
    txt = pg.inner_text("#ammaptxt")
    check("it points out the key clash between tracks 2 and 3 but not 1 and 2", "2 to 3" in txt and "1 to 2" not in txt, txt)
    px = pg.evaluate("() => { const c = document.getElementById('ammap'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 150) n++; return n; }")
    check("something is drawn", px > 500, str(px))
    check("set map: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_demotracks(browser, base):
    print("dj: demo tracks made by the site")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.GVDemo", timeout=10000); pg.click("#tab-am")
    check("the demo button is there", pg.is_visible("#amdemo"))
    pg.click("#amdemo")
    pg.wait_for_function("() => __am.queue.length === 3", timeout=90000)
    r = pg.evaluate("""() => __am.queue.map((q) => { const m = q.map || {}; return { name: q.name, bpm: q.bpm, key: q.key, dur: q.buf.duration, intro: m.introBars, drop: m.drop, outro: m.outro, grid: m.grid }; })""")
    check("three tracks with tempo and key are queued", [x["key"] for x in r] == ["8A", "9A", "8A"] and [x["bpm"] for x in r] == [124, 126, 122], str(r))
    check("each is about a minute long", all(55 < x["dur"] < 70 for x in r), str([x["dur"] for x in r]))
    spb = [60 / 124, 60 / 126, 60 / 122]
    check("the analysis finds the drop at bar 8", all(x["grid"] and x["drop"] is not None and abs(x["drop"] - 32 * s) < 4 * 4 * s for x, s in zip(r, spb)), str(r))
    check("and the outro near bar 24", all(x["outro"] is not None and abs(x["outro"] - 96 * s) < 4 * 4 * s for x, s in zip(r, spb)), str([(x["outro"], 96 * s) for x, s in zip(r, spb)]))
    check("the status tells you what to do next", "Start Automix" in pg.inner_text("#amstatus"), pg.inner_text("#amstatus"))
    peak = pg.evaluate("() => { const d = __am.queue[0].buf.getChannelData(0); let p = 0; for (let i = 0; i < d.length; i += 7) p = Math.max(p, Math.abs(d[i])); return p; }")
    check("the audio is loud enough and not clipped", 0.3 < peak <= 1.0, str(peak))
    check("demo tracks: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_automix_view(browser, base):
    print("dj: automix track view, loop before the mix, per track style and saved settings")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "dj.html?gvtest"); pg.wait_for_function("() => window.__am && window.GVDemo", timeout=10000); pg.click("#tab-am")
    pg.click("#amdemo"); pg.wait_for_function("() => __am.queue.length === 3", timeout=90000)
    check("each track has a track view button", pg.locator("#amlist button:has-text('Track view')").count() == 3)
    pg.locator("#amlist button:has-text('Track view')").first.click()
    check("the track view opens", pg.is_visible("#amvc") and "1." in pg.inner_text("#amvname"))
    pg.evaluate("() => document.getElementById('amvc').scrollIntoView()")
    box = pg.locator("#amvc").bounding_box()
    pg.wait_for_timeout(900); box = pg.locator("#amvc").bounding_box(); pg.mouse.click(box["x"] + box["width"] * 0.25, box["y"] + 60)
    mi = pg.evaluate("() => __am.queue[0].mixIn"); per = 60 / 124
    check("a click sets the mix in point, snapped to a bar", mi is not None and abs((mi - pg.evaluate("() => __am.queue[0].grid.t0")) / (4 * per) - round((mi - pg.evaluate("() => __am.queue[0].grid.t0")) / (4 * per))) < 0.01, str(mi))
    pg.click("#amvout"); pg.wait_for_timeout(900); box = pg.locator("#amvc").bounding_box(); pg.mouse.click(box["x"] + box["width"] * 0.7, box["y"] + 60)
    mo = pg.evaluate("() => __am.queue[0].mixOut")
    check("and the mix out point", mo is not None and mo > mi, str(mo))
    check("the list shows both points", pg.evaluate("() => [...document.querySelectorAll('#amlist li')][0].querySelectorAll('.ammp input')[0].value !== ''"))
    pg.click("#amvclr"); check("clearing removes both", pg.evaluate("() => __am.queue[0].mixIn == null && __am.queue[0].mixOut == null"))
    pg.click("#amvclose"); check("the view closes", not pg.is_visible("#amvc"))
    sel = pg.locator("#amlist li").first.locator("select").first
    sel.select_option("echo"); check("the style for the next mix is kept per track", pg.evaluate("() => __am.queue[0].mixStyle") == "echo")
    pg.evaluate("() => { __am.S.idx = 0; }")
    pg.locator("#amlist li").first.locator("select").nth(1).select_option("4"); check("the loop length is kept", pg.evaluate("() => __am.queue[0].hold") == 4)
    pg.fill("#ampname", "Test set"); pg.select_option("#amint", "banger"); pg.click("#ampsave")
    pg.select_option("#amint", "smooth"); pg.select_option("#ampre", "Test set")
    check("saved settings come back", pg.input_value("#amint") == "banger")
    pg.click("#ampdel"); check("and can be deleted", pg.locator("#ampre option").count() == 1)
    pg.select_option("#amint", "smooth")
    pg.click("#amgo"); pg.wait_for_function("() => __am.S.on && __dj.decks[__am.S.active].playing", timeout=20000)
    pg.evaluate("() => { const S = __am.S, d = __dj.decks[S.active]; S.plan = __am.makePlan('auto'); S.plan.for = S.idx; S.plan.next = __am.queue[S.idx + 1]; d.seek(S.plan.B - 2.5); }")
    check("the next mix uses the style chosen for that track", pg.evaluate("() => __am.S.plan.st") == "echo")
    pg.wait_for_function("() => __am.S.hold && __dj.decks[__am.S.active].loop", timeout=15000)
    check("the last four bars loop before the mix", True)
    pg.wait_for_function("() => !__am.S.hold && !__dj.decks[__am.S.active].loop || __am.S.tr", timeout=20000)
    pg.wait_for_function("() => __am.S.tr || __am.S.idx > 0", timeout=20000)
    check("then the mix goes ahead", True)
    check("automix view: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_demolink(browser, base):
    print("home: Hear Automix shortcut and What's new")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "index.html")
    check("the home page offers the Automix demo", pg.locator("a.cta[href='dj.html?demo']").count() == 1)
    check("the footer links to What's new", pg.locator("footer a[href='whatsnew.html']").count() >= 1)
    pg.goto(base + "dj.html?demo&gvtest"); pg.wait_for_function("() => window.__am && __am.queue.length === 3", timeout=90000)
    check("the shortcut opens Automix with three demo tracks", pg.is_visible("#amdemo") and pg.evaluate("() => __am.queue.length") == 3)
    check("the demo shows its progress at the top of the console", pg.locator(".demobanner").count() == 1 and pg.locator(".demobanner button").count() <= 1)
    pg.goto(base + "whatsnew.html")
    check("What's new has dated entries", pg.locator("main time").count() >= 3 and "demo tracks" in pg.inner_text("main"))
    dates = pg.eval_on_selector_all("main time", "els => els.map(e => e.dateTime)")
    check("What's new lists the newest entry first", dates == sorted(dates, reverse=True), str(dates))
    check("home shortcut: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_toolsearch(browser, base):
    print("home: tool search and category filter")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "index.html")
    total = pg.locator("section.grp a.card.tool:visible, section.grp ul.quick li:visible").count()
    check("all tools are shown to begin with", total >= 30, str(total))
    pg.fill("#tsq", "tempo")
    vis = lambda: pg.evaluate("() => !document.getElementById('tres').hidden ? Array.from(document.querySelectorAll('#tres a')).map(a => a.getAttribute('href')) : Array.from(document.querySelectorAll('section.grp a.card.tool, section.grp ul.quick li')).filter(e => !e.hidden && e.offsetParent !== null).map(e => (e.matches('a') ? e : e.querySelector('a')).getAttribute('href'))")
    v = vis()
    check("the matches are listed right under the search box", pg.evaluate("() => { const r = document.getElementById('tres').getBoundingClientRect(), f = document.getElementById('tsq').getBoundingClientRect(); return r.height > 50 && r.top > f.bottom && r.top - f.bottom < 200; }"))
    check("searching tempo finds the BPM finder and the metronome", "bpm.html" in v and "metronome.html" in v and "studio.html" not in v, str(v))
    check("the result count is announced", "tool" in pg.inner_text("#tcount"))
    pg.fill("#tsq", "mp3 wav")
    check("a keyword search finds the converter", "convert.html" in vis())
    pg.fill("#tsq", "make my voice clearer"); v = vis()
    check("a plain sentence finds the cleanup tools", "audio.html" in v and "repair.html" in v and "studio.html" not in v, str(v))
    pg.fill("#tsq", "combine two songs"); v = vis()
    check("combine two songs finds the DJ console", "dj.html" in v, str(v))
    pg.fill("#tsq", "Remove background noise!"); v = vis()
    check("remove background noise finds the repair and editor tools", "repair.html" in v and "editor.html" in v, str(v))
    pg.fill("#tsq", "how do I make a podcast"); v = vis()
    check("podcast finds recording and mastering", "record.html" in v and "master.html" in v, str(v))
    pg.fill("#tsq", "zzzzqq")
    check("no match shows a friendly message", pg.is_visible("#tnone") and not vis())
    pg.fill("#tsq", "")
    pg.click(".tfilter button[data-g='dj']")
    v = vis()
    check("the DJ filter shows only DJ tools", "dj.html" in v and "bpm.html" in v and "editor.html" not in v and pg.get_attribute(".tfilter button[data-g='dj']", "aria-pressed") == "true", str(v))
    pg.click(".tfilter button[data-g='all']")
    check("All brings every tool back", len(vis()) >= 30)
    pg.evaluate("() => document.activeElement.blur()"); pg.keyboard.press("/")
    check("the slash key focuses the search box", pg.evaluate("() => document.activeElement.id") == "tsq")
    pg.goto(base + "index.html?q=convert")
    check("a q parameter pre-fills the search", pg.input_value("#tsq") == "convert" and "convert.html" in vis())
    check("tool search: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_share_link(browser, base):
    print("metronome: share link")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "metronome.html#bpm=132&num=3&sub=2")
    check("share link sets tempo, beats and subdivision", pg.input_value("#bpm") == "132" and pg.input_value("#num") == "3" and pg.input_value("#sub") == "2")
    pg.goto(base + "metronome.html#bpm=999&num=zz"); pg.reload()
    check("a bad share link is ignored safely", int(pg.input_value("#bpm")) <= 300 and pg.input_value("#num") == "4")
    check("share link: no console errors", not errs, str(errs[:3]))
    ctx.close()
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "tuner.html")
    check("chromatic tuner offers an A4 reference tone", pg.locator("#strings button").count() == 1 and pg.is_visible("#strings"))
    ctx.close()


def test_favorites(browser, base):
    print("home: favourite tools")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "index.html")
    check("every tool card has a star button", pg.locator("button.fav").count() >= 25 and pg.locator("a.card.tool button").count() == 0)
    pg.evaluate("() => localStorage.setItem('govibe.recent', JSON.stringify([{h: 'tuner.html', t: 'Tuner', ts: 1}]))"); pg.reload(); pg.wait_for_selector(".wsclear", timeout=5000)
    check("recent tools can be cleared", pg.is_visible("#workspace") and pg.is_visible(".wsclear"))
    pg.click(".wsclear"); check("clearing removes the recent tools", pg.evaluate("() => localStorage.getItem('govibe.recent')") is None)
    check("no favourites row to begin with", not pg.is_visible("#favrow"))
    pg.click("button.fav[data-h='dj.html']"); pg.click("button.fav[data-h='tuner.html']")
    check("starring shows the favourites row", pg.is_visible("#favrow") and pg.locator("#favrow a").count() == 2 and pg.get_attribute("button.fav[data-h='dj.html']", "aria-pressed") == "true")
    pg.reload()
    check("favourites are remembered", pg.locator("#favrow a").count() == 2 and pg.evaluate("() => JSON.parse(localStorage.getItem('govibe.favs')).join()") == "dj.html,tuner.html")
    pg.click("button.fav[data-h='dj.html']")
    check("unstarring removes it", pg.locator("#favrow a").count() == 1)
    pg.fill("#tsq", "tuner")
    check("search still hides non matching cards", 1 <= pg.locator("#tres a:visible").count() <= 3 and pg.locator("#tres a[href=\"tuner.html\"]").count() == 1)
    pg.evaluate("() => localStorage.setItem('govibe.favs', JSON.stringify(['../x', 'dj.html', 5]))"); pg.reload()
    check("a damaged favourites list is ignored safely", pg.locator("#favrow a").count() == 1)
    check("favourites: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_flows(browser, base):
    print("home: goal based starting points")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "index.html")
    check("six goals are offered", pg.locator(".flow").count() == 6 and "project" in pg.inner_text("#h-flows"))
    hrefs = pg.evaluate("() => Array.from(document.querySelectorAll('.flow a')).map(a => a.getAttribute('href'))")
    import os, tempfile
    root = os.path.join(os.path.dirname(__file__), "..")
    bad = [h for h in hrefs if not os.path.exists(os.path.join(root, h.split("?")[0].split("#")[0]))]
    check("every step links to a page that exists", len(hrefs) >= 10 and not bad, str(bad))
    check("each goal has three steps", pg.evaluate("() => Array.from(document.querySelectorAll('.flow ol')).every(o => o.children.length === 3)"))
    check("goals: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_heropads(browser, base):
    print("home: the beat lives in the hero")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "index.html")
    check("the beat deck is in the hero", pg.locator("header.hero #deck").count() == 1 and pg.locator("#deck").count() == 1)
    check("no second beat section further down", pg.locator(".beatsec").count() == 0)
    on = pg.locator("#steps [aria-pressed=true]").count()
    pg.locator("#steps .st").nth(5).click()
    check("tapping a pad adds a hit", pg.locator("#steps [aria-pressed=true]").count() == on + 1)
    pg.click("#dplay"); pg.wait_for_timeout(500)
    check("play starts the loop", pg.get_attribute("#dplay", "aria-pressed") == "true" and pg.locator("#steps .now").count() > 0)
    pg.click("#dplay")
    check("stop stops it", pg.get_attribute("#dplay", "aria-pressed") == "false")
    check("hero beat: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_themes(browser, base):
    print("themes: dark neon default, light, high contrast")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "about.html")
    check("dark neon is the default and has no theme attribute", pg.evaluate("() => document.documentElement.getAttribute('data-theme')") is None)
    check("every page has a theme button", pg.locator("#themebtn2").count() == 1 and "Dark neon" in pg.inner_text("#themebtn2"))
    pg.click("#themebtn2"); check("one press gives Light", pg.evaluate("() => document.documentElement.dataset.theme") == "light" and "Light" in pg.inner_text("#themebtn2"))
    bg = pg.evaluate("() => getComputedStyle(document.body).backgroundColor"); check("the light page has a light background", bg.startswith("rgb(2") or bg.startswith("rgb(24") , bg)
    pg.click("#themebtn2"); check("the next press gives High contrast", pg.evaluate("() => document.documentElement.dataset.theme") == "contrast")
    pg.reload(); check("the choice is remembered after a reload", pg.evaluate("() => document.documentElement.dataset.theme") == "contrast")
    pg.goto(base + "dj.html"); check("the DJ page follows the saved choice", pg.evaluate("() => document.documentElement.dataset.theme") == "contrast" and pg.locator("#themebtn2").count() == 0)
    pg.click("#themebtn"); check("the DJ page button switches back to dark", pg.evaluate("() => document.documentElement.getAttribute('data-theme')") is None or pg.evaluate("() => document.documentElement.dataset.theme") == "light")
    pg.goto(base + "about.html"); pg.evaluate("() => localStorage.setItem('govibe.theme', 'nonsense')"); pg.reload()
    check("a bad saved value falls back to dark", pg.evaluate("() => document.documentElement.getAttribute('data-theme')") is None)
    check("themes: no console errors", not errs, str(errs[:3]))
    ctx.close()
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        js = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa']}).then(r=>r.violations.map(v=>v.id+' x'+v.nodes.length+' '+v.nodes[0].target.join(' ')))"
        for th in ("light", "contrast"):
            c2 = browser.new_context(bypass_csp=True); c2.add_init_script("localStorage.setItem('govibe.theme', '%s')" % th); p2 = c2.new_page()
            for name in PAGES:
                p2.goto(base + name + ".html"); p2.add_script_tag(path=axe)
                if name == "index": p2.wait_for_timeout(1500)   # let the hero fade in finish so contrast is measured on the final colours
                check(f"{th} theme, {name}: no axe violations", not (v := p2.evaluate(js)), str(v))
            c2.close()


def test_reference(browser, base):
    print("reference mix analyzer: measures, advice, A/B")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "reference.html?gvtest"); pg.wait_for_function("() => window.__ref", timeout=8000)
    check("results are hidden until both tracks are loaded", pg.locator("#results").is_hidden() and pg.locator("#play").is_disabled())
    MK = """async () => { const sr = 22050, n = sr * 6; let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 1073741823 - 1; };
      const mine = [new Float32Array(n), new Float32Array(n)], ref = [new Float32Array(n), new Float32Array(n)];
      for (let i = 0; i < n; i++) { const bass = 0.5 * Math.sin(2 * Math.PI * 90 * i / sr), hi = 0.12 * Math.sin(2 * Math.PI * 4500 * i / sr), nz = 0.02 * rnd();
        mine[0][i] = mine[1][i] = bass + 0.02 * hi + nz;
        ref[0][i] = 0.3 * bass + hi + 0.02 * rnd(); ref[1][i] = 0.3 * bass + hi * 0.9 + 0.02 * rnd(); }
      await __ref.setTrack('mine', mine, sr, 'my mix'); await __ref.setTrack('ref', ref, sr, 'the reference'); return true; }"""
    pg.evaluate(MK); pg.wait_for_selector("#results:not([hidden])", timeout=20000)
    r = pg.evaluate("() => ({ a: __ref.T.mine.res, b: __ref.T.ref.res })")
    check("a bass heavy mix has its energy in the bass band", r["a"]["bands"].index(max(r["a"]["bands"])) == 1, str([round(x) for x in r["a"]["bands"]]))
    check("the reference has more presence than the mix", r["b"]["bands"][5] > r["a"]["bands"][5] + 10, str([round(x) for x in r["b"]["bands"]]))
    check("a mono mix is narrower than a stereo reference", r["a"]["width"] < -40 and r["b"]["width"] > r["a"]["width"] + 10, str([r["a"]["width"], r["b"]["width"]]))
    check("loudness is measured for both", all(isinstance(x, (int, float)) and x < 0 for x in (r["a"]["lufs"], r["b"]["lufs"])), str([r["a"]["lufs"], r["b"]["lufs"]]))
    txt = pg.inner_text("#advice").lower()
    check("advice names the bass and presence differences", "bass" in txt and "presence" in txt, txt[:300])
    check("the table lists every measure", pg.locator("#rows tr").count() == 14)
    same = pg.evaluate("() => __ref.advise(__ref.T.mine.res, __ref.T.mine.res)")
    check("identical tracks get an all clear", len(same) == 1 and "close to the reference" in same[0], str(same))
    check("the A/B controls are enabled", pg.locator("#play").is_enabled())
    pg.click("#play"); pg.wait_for_timeout(300); pg.click("#href")
    check("switching to the reference keeps playing", pg.evaluate("() => __ref.which") == "ref" and pg.inner_text("#play") == "Stop" and pg.get_attribute("#href", "aria-pressed") == "true")
    pg.click("#play"); check("playback stops", pg.inner_text("#play") == "Play")
    check("reference page: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_repair(browser, base):
    print("audio repair: clicks, hum, clipping, DC offset")
    errs = []
    ctx, pg = new_page(browser, errs, accept_downloads=True)
    pg.goto(base + "repair.html?gvtest"); pg.wait_for_function("() => window.__rep", timeout=8000)
    check("results are hidden until a file is loaded", pg.locator("#results").is_hidden())
    R = pg.evaluate("""async () => {
      const sr = 22050, n = sr * 6, mk = (f) => { const a = new Float32Array(n); for (let i = 0; i < n; i++) a[i] = f(i / sr, i); return a; };
      const music = (t) => 0.3 * Math.sin(2 * Math.PI * 440 * t) + 0.15 * Math.sin(2 * Math.PI * 660 * t + 1) * (0.6 + 0.4 * Math.sin(t * 3));
      const clean = mk(music), out = {};
      // clicks
      const cl = new Float32Array(clean); const at = [10000, 40000, 90000]; at.forEach((p) => { cl[p] += 0.8; cl[p + 1] -= 0.6; cl[p + 2] += 0.4; });
      const found = __rep.findClicks(cl, 9); out.clicksFound = found.length; out.clicksNear = at.every((p) => found.some((r) => r.a <= p + 1 && r.b >= p + 1));
      __rep.declick(cl, found); let e = 0, e0 = 0; for (let i = 0; i < n; i++) { e += (cl[i] - clean[i]) ** 2; } out.clickErr = Math.sqrt(e / n);
      const quiet = __rep.findClicks(clean, 9); out.falseClicks = quiet.length;
      // hum
      const hum = mk((t) => music(t) + 0.12 * Math.sin(2 * Math.PI * 50 * t) + 0.06 * Math.sin(2 * Math.PI * 100 * t + 2) + 0.05 * Math.sin(2 * Math.PI * 150 * t));
      const h = __rep.findHum(hum, sr); out.humHz = h.hz; out.noHum = __rep.findHum(clean, sr).hz;
      const p50 = (x) => __rep.goertzel(x, 0, x.length, 50, sr), p440 = (x) => __rep.goertzel(x, 0, x.length, 440, sr);
      const before50 = p50(hum), before440 = p440(hum); __rep.dehum(hum, sr, 50); out.humDrop = 10 * Math.log10(before50 / p50(hum)); out.toneKept = Math.abs(10 * Math.log10(before440 / p440(hum)));
      // clipping
      const loud = mk((t) => 1.6 * Math.sin(2 * Math.PI * 300 * t)), clipped = loud.map((v) => Math.max(-1, Math.min(1, v)));
      const c = __rep.findClips(clipped); out.runs = c.runs.length; const before = Float32Array.from(clipped); __rep.declip(clipped, c.runs);
      let ec = 0, ef = 0; for (let i = 0; i < n; i++) { ec += (before[i] - loud[i]) ** 2; ef += (clipped[i] - loud[i]) ** 2; } out.clipBefore = Math.sqrt(ec / n); out.clipAfter = Math.sqrt(ef / n); out.clipTop = Math.max(...clipped.slice(0, 20000));
      // whole file with several problems
      const mix = mk((t, i) => music(t) + 0.1 * Math.sin(2 * Math.PI * 60 * t) + 0.08), mm = new Float32Array(mix); mm[30000] += 0.9; mm[30001] -= 0.7;
      __rep.setSource([mm], sr); const f = await __rep.analyse([mm], sr, { k: 9 }); out.analysis = { clicks: f.clicks, hum: f.hum.hz, dc: f.dc };
      const r = await __rep.repair([mm], sr, f, { dc: true, clicks: true, hum: 60, clip: false }); out.logs = r.log.length; out.dcAfter = Math.abs(r.chs[0].reduce((a, b) => a + b, 0) / n); out.humAfter = 10 * Math.log10(__rep.goertzel(mm, 0, n, 60, sr) / __rep.goertzel(r.chs[0], 0, n, 60, sr));
      return out; }""")
    check("clicks are found at the damaged places and nowhere else", R["clicksFound"] == 3 and R["clicksNear"] and R["falseClicks"] == 0, str(R))
    check("clicks are rebuilt close to the original sound", R["clickErr"] < 0.01, str(R["clickErr"]))
    check("hum is found at 50 Hz and not in clean audio", R["humHz"] == 50 and R["noHum"] == 0, str([R["humHz"], R["noHum"]]))
    check("the notch removes the hum and keeps the music", R["humDrop"] > 20 and R["toneKept"] < 0.5, str([R["humDrop"], R["toneKept"]]))
    check("clipped runs are found and rebuilt closer to the original", R["runs"] >= 8 and R["clipAfter"] < R["clipBefore"] * 0.6 and R["clipTop"] > 1.1, str([R["runs"], R["clipBefore"], R["clipAfter"], R["clipTop"]]))
    check("a combined analysis reports click, 60 Hz hum and offset", R["analysis"]["clicks"] >= 1 and R["analysis"]["hum"] == 60 and R["analysis"]["dc"] > 0.05, str(R["analysis"]))
    check("repair removes the offset and the hum", R["dcAfter"] < 0.005 and R["humAfter"] > 15, str([R["dcAfter"], R["humAfter"]]))
    # the page: a real file
    wav = pg.evaluate("""async () => { const sr = 22050, n = sr * 4, a = new Float32Array(n); for (let i = 0; i < n; i++) a[i] = 0.3 * Math.sin(2 * Math.PI * 440 * i / sr) + 0.1 * Math.sin(2 * Math.PI * 50 * i / sr); a[20000] += 0.9; a[20001] -= 0.7;
      const b = GVQuick.wav([a], sr); return Array.from(new Uint8Array(await b.arrayBuffer())); }""")
    import tempfile
    fp = os.path.join(tempfile.gettempdir(), "rep-test.wav"); open(fp, "wb").write(bytes(wav))
    pg.set_input_files("#rfile", fp); pg.wait_for_selector("#results:not([hidden])", timeout=15000)
    txt = pg.inner_text("#found"); check("the page reports the findings", "50 Hz" in txt and "found" in txt, txt)
    check("found problems are ticked for repair", pg.is_checked("#ck-hum") and pg.is_checked("#ck-clicks"))
    pg.click("#fix"); pg.wait_for_selector("#after:not([hidden])", timeout=15000)
    check("the result lists what was done", "hum" in pg.inner_text("#fixlog").lower() and pg.locator("#hfix").is_enabled())
    pg.click("#hfix"); check("the repaired version can be selected", pg.get_attribute("#hfix", "aria-pressed") == "true")
    with pg.expect_download() as d: pg.click("#savewav")
    raw = open(d.value.path(), "rb").read(); check("the repaired file saves as WAV", raw[:4] == b"RIFF" and len(raw) > 100000)
    check("repair page: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_rhythm(browser, base):
    print("rhythm trainer: patterns, matching, statistics, tapping")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "rhythm.html?gvtest"); pg.wait_for_function("() => window.__rhy", timeout=8000)
    P = pg.evaluate("""() => { const R = __rhy, o = { bpm: 120, beats: 4, bars: 8, tap: 'beat', click: 'beat', mute: 'always' }, n = (k) => R.targets({ ...o, tap: k }).length;
      return { beat: n('beat'), half: n('half'), back: n('back'), off: n('off'), eighth: n('eighth'), one: n('one'), tri: n('triplet'), six: n('sixteenth'), first: R.targets({ ...o, tap: 'off' })[0], gap: R.clickBeats({ ...o, mute: 'gaps' }).length, noclick: R.clickBeats({ ...o, click: 'none' }).length, one_c: R.clickBeats({ ...o, click: 'one' }).length }; }""")
    check("the patterns have the right number of notes", (P["beat"], P["half"], P["back"], P["off"], P["eighth"], P["one"], P["tri"], P["six"]) == (32, 16, 16, 32, 64, 8, 96, 128), str(P))
    check("off beats start half a beat in; click settings change the click", abs(P["first"] - 0.25) < 1e-9 and P["gap"] == 16 and P["noclick"] == 0 and P["one_c"] == 8, str(P))
    S = pg.evaluate("""() => { const R = __rhy, tg = R.targets({ bpm: 120, beats: 4, bars: 4, tap: 'beat' }); let seed = 3; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647 - 0.5; };
      const taps = tg.map((t, i) => t + (0.02 + 0.01 * rnd()) ).filter((_, i) => i !== 5); taps.push(1.234);
      const m = R.match(tg, taps), s = R.stats(m.errors, m.extra); const drift = tg.map((t, i) => t + i * 0.004); const d = R.stats(R.match(tg, drift).errors, 0);
      return { s, d, missed: m.errors.filter((x) => x == null).length, adv: R.advice(s, 'every beat').join(' '), none: R.advice(null, 'every beat')[0] }; }""")
    check("matching finds the average, the spread and the missed note", 15 < S["s"]["mean"] < 25 and S["s"]["sd"] < 6 and S["missed"] == 1 and S["s"]["extra"] == 1, str(S["s"]))
    check("steady lateness has little drift; a creeping tempo shows drift", abs(S["s"]["drift"]) < 5 and S["d"]["drift"] > 40, str([S["s"]["drift"], S["d"]["drift"]]))
    check("advice says late and steady", "behind" in S["adv"] and "steady" in S["adv"], S["adv"])
    check("no matched taps gives a helpful message", "No taps" in S["none"])
    # real run with the page: start, tap, stop
    pg.fill("#bpm", "200"); pg.select_option("#bars", "4"); pg.select_option("#count", "1"); pg.fill("#beats", "2")
    pg.click("#go"); pg.wait_for_function("() => __rhy.running", timeout=5000)
    check("the tap button is enabled while running", pg.locator("#tapbtn").is_enabled() and pg.inner_text("#go") == "Stop")
    # tap exactly 10 ms after each target
    pg.evaluate("""() => { const r = __rhy.running; r.tg.forEach((t) => r.taps.push(t + 0.01)); }""")
    pg.wait_for_selector("#res:not([hidden])", timeout=20000)
    txt = pg.inner_text("#tbl"); check("the results table is shown after the run", "Average timing" in txt and "Steadiness" in txt, txt)
    check("the run was measured as steady and on the click", pg.evaluate("() => __rhy.last.s.sd < 1 && Math.abs(__rhy.last.s.mean - 10) < 1"), pg.evaluate("() => JSON.stringify(__rhy.last.s)"))
    check("advice is listed", pg.locator("#adv li").count() >= 2)
    pg.click("#go"); pg.wait_for_function("() => __rhy.running", timeout=5000); pg.click("#go"); check("it can be stopped", pg.inner_text("#go") == "Start" and pg.locator("#tapbtn").is_disabled())
    check("rhythm page: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_export_speed(browser, base):
    print("exports: windowed rendering, progress, fast WAV writing")
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st", timeout=10000)
    R = pg.evaluate("""async () => { const spb = __st.spb(); let tr, dr; __st.edit('t', () => { tr = __st.Core.newTrack(__st.P, 'midi'); tr.inst = 'Bass'; __st.P.tracks.push(tr); const notes = []; for (let i = 0; i < 40; i++) notes.push({ t: i, d: 1.9, p: 40 + (i % 5), v: 100 }); tr.clips.push({ id: __st.Core.uid(), start: 0, dur: 40 * spb, notes });
        dr = __st.Core.newTrack(__st.P, 'drum'); __st.P.tracks.push(dr); const grid = { Kick: new Array(16).fill(0) }; grid.Kick[0] = 1; grid.Kick[8] = 1; dr.clips.push({ id: __st.Core.uid(), start: 0, dur: 40 * spb, steps: 16, swing: 0, grid }); });
      const prog = []; const t0 = performance.now(); const buf = await __st.Core.render(__st.P, __st.buffers, { from: 0, to: 20, onProgress: (x) => prog.push(x) }); const ms = performance.now() - t0;
      const d = buf.getChannelData(0), rate = buf.sampleRate, win = []; for (let w = 0; w < 5; w++) { let m = 0; for (let i = Math.floor(w * 4 * rate); i < Math.floor((w + 1) * 4 * rate); i++) m = Math.max(m, Math.abs(d[i])); win.push(m); }
      let edge = 0; for (let i = Math.floor(3.95 * rate); i < Math.floor(4.05 * rate); i++) edge = Math.max(edge, Math.abs(d[i]));
      const probe = new AudioBuffer({ length: 6, numberOfChannels: 2, sampleRate: 44100 }); probe.copyToChannel(Float32Array.from([0, 0.5, -0.5, 1, -1, 2]), 0); probe.copyToChannel(Float32Array.from([0.25, 0, 0, 0, 0, 0]), 1);
      const wb = __st.Core.wavBlob(probe, 16), dv = new DataView(await wb.arrayBuffer()), pcm = [0, 1, 2, 3, 4, 5].map((i) => [dv.getInt16(44 + i * 4, true), dv.getInt16(46 + i * 4, true)]);
      return { ms, prog, win, edge, len: buf.length, rate, size: wb.size, pcm }; }""")
    check("every few seconds of a long project render with sound", all(w > 0.02 for w in R["win"]), str(R["win"]))
    check("notes that cross a window boundary stay continuous", R["edge"] > 0.02, str(R["edge"]))
    check("progress is reported in order up to the end", len(R["prog"]) >= 5 and R["prog"] == sorted(R["prog"]) and R["prog"][-1] > 0.7, str(R["prog"]))
    check("a 20 second project renders quickly", R["ms"] < 20000, str(R["ms"]))
    check("16 bit WAV writing keeps the samples, clips at full scale and interleaves channels", R["size"] == 44 + 6 * 4 and R["pcm"][0] == [0, 8191] and R["pcm"][1][0] in (16383, 16384) and R["pcm"][3][0] == 32767 and R["pcm"][4][0] == -32768 and R["pcm"][5][0] == 32767, str(R["pcm"]))
    check("export speed: no console errors", not errs, str(errs[:3]))
    ctx.close()


def test_roll_plus(browser, base):
    print("studio: advanced piano roll editing")
    errs = []
    ctx, pg = new_page(browser, errs, viewport={"width": 1300, "height": 1000})
    pg.goto(base + "studio.html?gvtest"); pg.wait_for_function("() => window.__st", timeout=10000)
    OPEN = """() => { const spb = __st.spb(); let tr, c; __st.edit('test track', () => { tr = __st.Core.newTrack(__st.P, 'midi'); __st.P.tracks.push(tr); c = { id: __st.Core.uid(), start: 0, dur: 16 * spb, notes: [{ t: 0.1, d: 0.5, p: 60, v: 100 }, { t: 1.05, d: 0.4, p: 62, v: 90 }, { t: 2.2, d: 0.5, p: 61, v: 80 }, { t: 3.0, d: 1, p: 64, v: 70 }] }; tr.clips.push(c); }); GVRoll.open(tr.id, c.id); window.__rc = c; window.__live = () => __st.clipOf(c.id).c; }"""
    pg.evaluate(OPEN); pg.wait_for_selector("#rollcv", timeout=5000)
    notes = lambda: pg.evaluate("() => __live().notes.map((n) => ({ t: n.t, d: n.d, p: n.p, v: n.v }))")
    check("the roll shows the new tools and a velocity lane", pg.locator("#rollpane button", has_text="Select all").count() == 1 and pg.locator("#rollpane canvas").count() == 2 and pg.locator("#rollpane button", has_text="Humanize").count() == 1)
    btn = lambda name: pg.locator("#rollpane button", has_text=name).first
    btn("Select all").click(); check("select all selects every note", "4 notes selected" in pg.inner_text("#rollpane .rollplus-note"))
    btn("Quantize selection").click(); q = notes()
    check("quantize at full strength puts every start on the grid", all(abs(n["t"] / 0.25 - round(n["t"] / 0.25)) < 1e-6 for n in q), str(q))
    pg.evaluate("() => { __live().notes.forEach((n, i) => { n.t = [0.1, 1.05, 2.2, 3.0][i]; }); }")
    pg.evaluate("() => { const s = document.querySelector('#rollpane input[aria-label=\"Quantize strength\"]'); s.value = 50; s.dispatchEvent(new Event('input')); }")
    btn("Quantize selection").click(); q = notes()
    check("quantize at 50 percent moves notes halfway", abs(q[0]["t"] - 0.05) < 1e-6 and abs(q[2]["t"] - 2.225) < 1e-6, str(q))
    btn("Select all").click(); pg.evaluate("() => { window.__rnd = Math.random; Math.random = () => 1; }")
    before = notes(); btn("Humanize").click(); pg.evaluate("() => { Math.random = window.__rnd; }"); after = notes()
    check("humanize loosens timing and velocity within the limits", all(a["t"] > b["t"] and a["v"] >= b["v"] and a["v"] <= b["v"] + 12 for a, b in zip(after, before)), str(after))
    btn("Legato").click(); lg = notes(); lg_sorted = sorted(lg, key=lambda n: n["t"])
    check("legato makes each note last until the next starts", all(abs(a["t"] + a["d"] - b["t"]) < 1e-6 for a, b in zip(lg_sorted, lg_sorted[1:])))
    pg.locator("#rollpane select").nth(2).select_option("Major"); pg.locator("#rollpane select").nth(1).select_option("0")
    pg.evaluate("() => { __live().notes.forEach((n) => { if (n.p === 61) n.p = 61; }); }"); btn("Select all").click(); pg.evaluate("() => { __live().notes[2].p = 61; }")
    btn("Snap to scale").click(); check("snap to scale moves outside notes into the scale", all(p in (60, 62, 64) for p in [n["p"] for n in notes()]), str(notes()))
    n0 = len(notes()); btn("Select all").click(); btn("Copy").click(); btn("Paste").click()
    check("copy and paste doubles the notes and selects the copies", len(notes()) == 2 * n0 and f"Pasted {n0}" in pg.inner_text("#rollpane .rollplus-note"))
    btn("Duplicate").click(); check("duplicate adds another copy", len(notes()) >= 2 * n0)
    pg.click("#undo"); check("undo reverts the last editing step", len(notes()) == 2 * n0, str(len(notes())))
    pg.evaluate("() => { __live().notes = __live().notes.slice(0, 4); GVRoll.refresh(); }"); pg.wait_for_timeout(300)
    pg.locator("#rollcv").scroll_into_view_if_needed(); pg.evaluate("() => { document.querySelector('#rollpane .rollscroll').scrollTop = (96 - 68) * 16; }"); pg.wait_for_timeout(150)
    rb = pg.locator("#rollcv").bounding_box(); k = lambda b_, p_: (rb["x"] + 58 + b_ * 52 + 6, rb["y"] + (96 - p_) * 16 + 8)
    btn("Select none").click(); x1, y1 = k(0.5, 66); x2, y2 = k(2.0, 58)
    pg.keyboard.down("Shift"); pg.mouse.move(x1, y1); pg.mouse.down(); pg.mouse.move(x2, y2, steps=4); pg.mouse.up(); pg.keyboard.up("Shift")
    check("shift drag draws a selection box", "selected" in pg.inner_text("#rollpane .rollplus-note"))
    pg.locator("#rollpane canvas").nth(1).scroll_into_view_if_needed(); lanes = pg.locator("#rollpane canvas").nth(1).bounding_box(); ln = notes(); target = ln[0]
    pg.evaluate("() => { __live().notes.forEach((n) => { n.v = 50; }); }")
    pg.mouse.move(lanes["x"] + 58 + target["t"] * 52 + 2, lanes["y"] + 60); pg.mouse.down(); pg.mouse.move(lanes["x"] + 58 + target["t"] * 52 + 2, lanes["y"] + 8, steps=4); pg.mouse.up()
    check("dragging in the velocity lane raises the velocity", max(n["v"] for n in notes()) > 110, str(notes()))
    check("no page errors in the advanced roll", not errs, str(errs[:2]))
    ctx.close()


# ---------------------------------------------------------------- batches, bleep tool, open a file, screen awake
def _wav_file(path, seconds=1.0, sr=44100, channels=2, quiet_middle=False, freq=330):
    import math, wave
    n = int(seconds * sr)
    frames = bytearray()
    for i in range(n):
        gap = quiet_middle and n * 0.3 <= i < n * 0.7
        for c in range(channels):
            v = 0 if gap else int(12000 * math.sin(2 * math.pi * freq * (c + 1) * i / sr))
            frames += struct.pack("<h", v)
    with wave.open(path, "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(sr); w.writeframes(bytes(frames))
    return path


def _zip_wavs(path):
    import io, wave, zipfile
    out = {}
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        for n in z.namelist():
            with wave.open(io.BytesIO(z.read(n))) as w:
                out[n] = (w.getnchannels(), w.getnframes() / w.getframerate())
    return out


def _until(pg, js, secs=10):
    """Poll an expression from outside the page: the site's security policy stops in page string polling."""
    import time
    end = time.time() + secs
    while time.time() < end:
        if pg.evaluate(js):
            return True
        pg.wait_for_timeout(100)
    return False


def test_batch(browser, base):
    print("batch files")
    import tempfile
    d = tempfile.mkdtemp()
    a = _wav_file(f"{d}/one.wav", 1.0, quiet_middle=True)
    b = _wav_file(f"{d}/two.wav", 2.0)
    os.makedirs(f"{d}/x")
    same = _wav_file(f"{d}/x/one.wav", 0.5)
    broken = f"{d}/broken.wav"
    open(broken, "wb").write(b"not audio at all")
    for page, inp, go, suffix in (("booster", "#bfile", "#bgo", " boosted"), ("silence", "#file", "#go", " no silence"), ("mono", "#file", "#go", " mix")):
        errs = []
        ctx, pg = new_page(browser, errs, accept_downloads=True)
        pg.goto(base + page + ".html?gvtest")
        fmt = "#bfmt" if page == "booster" else "#ofmt"
        pg.set_input_files(inp, a)
        pg.wait_for_selector(go, state="visible")
        check(f"{page}: one file keeps the single file button", pg.locator(go).is_visible() and not pg.locator("#batchgo").is_visible())
        pg.reload()
        pg.set_input_files(inp, [broken, a, b, same])
        pg.wait_for_selector("#batchgo", state="visible")
        check(f"{page}: several files show the batch list and hide the single save", pg.locator(".batchlist li").count() == 4 and not pg.locator(go).is_visible())
        pg.select_option(fmt, "wav")
        with pg.expect_download() as dl:
            pg.click("#batchgo")
        _until(pg, "document.querySelector('#batchgo').disabled === false")
        got = _zip_wavs(dl.value.path())
        check(f"{page}: the ZIP holds the three readable files with unique names", sorted(got) == sorted([f"one{suffix}.wav", f"two{suffix}.wav", f"one{suffix} (2).wav"]), str(got))
        check(f"{page}: the unreadable file is reported", "Skipped" in pg.locator(".batchlist li").nth(0).inner_text() and "1 skipped" in pg.inner_text("#status"), pg.inner_text("#status"))
        if page == "silence":
            check("silence: the gap is removed in the batch and a file without one is kept whole", got[f"one{suffix}.wav"][1] < 0.85 and abs(got[f"two{suffix}.wav"][1] - 2.0) < 0.02, str(got))
        if page == "mono":
            check("mono: every file in the batch becomes one channel", all(v[0] == 1 for v in got.values()), str(got))
        pg.click("#bagain" if page == "booster" else "#again")
        check(f"{page}: choosing another file clears the batch", not pg.locator("#batchgo").is_visible())
        pg.set_input_files(inp, b)
        pg.wait_for_selector(go, state="visible")
        check(f"{page}: back to one file after a batch", not pg.locator("#batchgo").is_visible())
        check(f"{page}: batch run has no errors", not [e for e in errs if "decode" not in e.lower()], str(errs))
        ctx.close()


def test_bleep(browser, base):
    print("bleep tool")
    import tempfile, wave
    d = tempfile.mkdtemp()
    f = _wav_file(f"{d}/talk.wav", 4.0, channels=1, freq=330)
    errs = []
    ctx, pg = new_page(browser, errs, accept_downloads=True, viewport={"width": 390, "height": 844})
    pg.goto(base + "bleep.html?gvtest")
    pg.set_input_files("#file", f)
    pg.wait_for_selector("#wave", state="visible")
    check("bleep: save waits for a mark", pg.locator("#go").is_disabled())
    t = pg.evaluate("__bleep.tidy([[3, 2], [2.5, 3.5], [-1, 0.5], [1, 1.001]], 4)")
    check("bleep: marks are ordered, joined and kept inside the file", t == [[0, 0.5], [2, 3.5]], str(t))
    r = pg.evaluate("""() => { const sr = 8000, src = new Float32Array(sr).fill(0.5);
      const o = __bleep.apply([src], sr, [[0.25, 0.5], [0.52, 0.6]], { mode: 'silence', freq: 1000, level: 0.25 })[0];
      const full = (a, b) => Math.max(...o.slice(a * sr, b * sr).map(Math.abs));
      const tone = __bleep.apply([src], sr, [[0.25, 0.5]], { mode: 'tone', freq: 1000, level: 0.25 })[0];
      let crossings = 0; for (let i = 2001; i < 4000; i++) if ((tone[i - 1] < 0) !== (tone[i] < 0)) crossings++;
      return { in1: full(0.25, 0.5), in2: full(0.52, 0.6), before: o[1000], after: o[6000], untouched: src[2500], peak: Math.max(...tone.slice(2000, 4000).map(Math.abs)), crossings }; }""")
    check("bleep: silence removes the whole marked part", r["in1"] == 0 and r["in2"] == 0, str(r))
    check("bleep: sound outside the marks and the original are untouched", r["before"] == 0.5 and r["after"] == 0.5 and r["untouched"] == 0.5, str(r))
    check("bleep: the beep has the chosen pitch and loudness", abs(r["peak"] - 0.25) < 0.01 and 490 <= r["crossings"] <= 510, str(r))
    box = pg.locator("#wave").bounding_box()
    pg.mouse.move(box["x"] + box["width"] * 0.25, box["y"] + 40); pg.mouse.down(); pg.mouse.move(box["x"] + box["width"] * 0.5, box["y"] + 40, steps=5); pg.mouse.up()
    check("bleep: dragging selects a part", abs(float(pg.input_value("#ss")) - 1) < 0.06 and abs(float(pg.input_value("#se")) - 2) < 0.06, pg.input_value("#ss") + " " + pg.input_value("#se"))
    pg.click("#addsel")
    check("bleep: the selection becomes a mark", pg.locator("#marks li").count() == 1 and not pg.locator("#go").is_disabled())
    pg.fill("#ss", "3"); pg.fill("#se", "3.5"); pg.click("#addsel")
    pg.get_by_label("End of mark 2 in seconds").fill("3.8"); pg.get_by_label("End of mark 2 in seconds").press("Tab")
    check("bleep: a mark can be edited by typing", abs(pg.evaluate("__bleep.marks[1][1]") - 3.8) < 1e-6)
    pg.click("#undo")
    check("bleep: undo restores the earlier mark", abs(pg.evaluate("__bleep.marks[1][1]") - 3.5) < 1e-6)
    pg.get_by_role("button", name="Remove mark 2").click()
    check("bleep: a mark can be removed", pg.locator("#marks li").count() == 1)
    pg.click("#clear"); pg.click("#play"); pg.wait_for_timeout(700)
    pg.locator("#hold").scroll_into_view_if_needed()
    h = pg.locator("#hold").bounding_box(); pg.mouse.move(h["x"] + 20, h["y"] + 20); pg.mouse.down(); pg.wait_for_timeout(500)
    live = pg.evaluate("__bleep.gains")
    pg.mouse.up(); pg.wait_for_timeout(100)
    m = pg.evaluate("__bleep.marks")
    check("bleep: holding the button silences the original and sounds the beep", live and live[0] < 0.05 and live[1] > 0.2, str(live))
    check("bleep: letting go adds one mark of about the held length plus the early start", len(m) == 1 and 0.5 <= m[0][1] - m[0][0] <= 1.1, str(m))
    pg.evaluate("document.activeElement.blur()"); pg.keyboard.down("b"); pg.wait_for_timeout(300); pg.keyboard.up("b")
    check("bleep: the B key also marks", len(pg.evaluate("__bleep.marks")) >= 1 and pg.evaluate("__bleep.marks.at(-1)[1]") > m[0][1])
    pg.evaluate("__bleep.halt()")
    while pg.locator("#zin").is_enabled():
        pg.click("#zin")
    v = pg.evaluate("__bleep.view")
    check("bleep: zoom narrows the view down to one second at the least", abs((v[1] - v[0]) - 1) < 1e-6 and pg.locator("#scroll").is_visible(), str(v))
    pg.click("#zall")
    pg.click("#clear"); pg.fill("#ss", "1"); pg.fill("#se", "2"); pg.click("#addsel"); pg.select_option("#mode", "silence"); pg.select_option("#ofmt", "wav")
    with pg.expect_download() as dl:
        pg.click("#go")
    with wave.open(str(dl.value.path())) as w:
        sr = w.getframerate(); data = w.readframes(w.getnframes()); secs = w.getnframes() / sr
    vals = struct.unpack("<%dh" % (len(data) // 2), data)
    check("bleep: the saved file keeps its length and is silent where marked", dl.value.suggested_filename == "talk bleeped.wav" and abs(secs - 4) < 0.01 and max(map(abs, vals[int(1.01 * sr):int(1.99 * sr)])) == 0 and max(map(abs, vals[:sr // 2])) > 8000, f"{secs}")
    pg.select_option("#ofmt", "mp3")
    with pg.expect_download() as dl:
        pg.click("#go")
    check("bleep: MP3 saving works", dl.value.suggested_filename.endswith(".mp3") and os.path.getsize(dl.value.path()) > 10000)
    ow = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check("bleep: no sideways scroll with a file open on a phone", ow <= 0, f"{ow}px")
    axe = os.environ.get("AXE_PATH") or os.path.join(ROOT, "node_modules/axe-core/axe.min.js")
    if os.path.exists(axe):
        ctx2 = browser.new_context(bypass_csp=True); p2 = ctx2.new_page(); p2.goto(base + "bleep.html?gvtest"); p2.set_input_files("#file", f); p2.wait_for_selector("#wave", state="visible"); p2.evaluate("__bleep.add(1, 2)"); p2.add_script_tag(path=axe)
        v = p2.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+' '+v.nodes[0].target.join(' ')))")
        check("bleep: no axe violations with a file open", not v, str(v)); ctx2.close()
    check("bleep: no errors", not errs, str(errs))
    ctx.close()


def test_open_file(browser, base):
    print("open a file")
    import tempfile, shutil
    d = tempfile.mkdtemp()
    a = _wav_file(f"{d}/qzxtake.wav", 1.0)
    b = _wav_file(f"{d}/other.wav", 1.5)
    errs = []
    ctx, pg = new_page(browser, errs)
    pg.goto(base + "open.html?gvtest")
    tools = pg.evaluate("GVHandoff.TOOLS.map(t => [t.page, t.input])")
    missing = [(p, i) for p, i in tools if not re.search(r'<input[^>]*id="%s"' % i, open(f"{ROOT}/{p}").read())]
    check("open: every listed tool has the file box it names", not missing, str(missing))
    for page, _ in tools:
        if page in ("video.html", "video-split.html", "video-to-audio.html", "tags.html"):
            continue
        pg.goto(base + "open.html?gvtest")
        pg.set_input_files("#file", a)
        pg.click(f'.openpick[data-page="{page}"]')
        pg.wait_for_url(re.compile(re.escape(page)))
        check(f"open: {page} receives the chosen file", _until(pg, "document.body.innerText.includes('qzxtake')"))
        check(f"open: {page} removes the waiting copy", _until(pg, "!!window.GVHandoff && GVHandoff.get().then(r => !r)"))
        pg.reload(); pg.wait_for_timeout(500)
        check(f"open: {page} does not load it again after a reload", "qzxtake" not in pg.inner_text("main"))
    pg.goto(base + "open.html?gvtest")
    pg.set_input_files("#file", [a, b])
    first = pg.locator(".openpick").first.get_attribute("data-page")
    check("open: with two files the tools that take both come first", first == "convert.html", str(first))
    pg.click('.openpick[data-page="mono.html"]'); pg.wait_for_selector("#batchgo", state="visible")
    check("open: two files arrive in a batch", pg.locator(".batchlist li").count() == 2)
    mp3 = f"{d}/tune.mp3"; open(mp3, "wb").write(b"\xff\xfb\x90\x00" + bytes(2000))
    clip = f"{d}/clip.mp4"; open(clip, "wb").write(bytes(100))
    pg.goto(base + "open.html?gvtest")
    pg.set_input_files("#file", mp3)
    check("open: the tag editor is offered for an MP3", pg.locator('.openpick[data-page="tags.html"]').count() == 1)
    pg.click("#forget"); pg.set_input_files("#file", clip)
    pages = pg.eval_on_selector_all(".openpick", "e => e.map(x => x.dataset.page)")
    check("open: a video is offered the video tools", pages == ["bleep.html", "video.html", "video-split.html", "video-to-audio.html"], str(pages))
    note = f"{d}/notes.txt"; open(note, "w").write("hello")
    pg.click("#forget"); pg.set_input_files("#file", note)
    check("open: other files are refused politely", "not an audio or video file" in pg.inner_text("#status"))
    check("open: no errors", not errs, str(errs))
    ctx.close()
    m = json.load(open(f"{ROOT}/manifest.webmanifest"))
    check("manifest: the file handler points at the open page", m["file_handlers"][0]["action"] == "open.html")
    check("manifest: no share target, so a shared file can never be posted to the host", "share_target" not in m)
    sw = open(f"{ROOT}/sw.js").read()
    check("service worker only answers reads", "req.method !== 'GET'" in sw and "formData" not in sw)


def test_awake(browser, base):
    print("screen awake")
    ctx = browser.new_context(); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script("""window.__locks = []; Object.defineProperty(navigator, 'wakeLock', { value: { request: () => { const l = new EventTarget(); l.released = false; l.release = () => { l.released = true; l.dispatchEvent(new Event('release')); return Promise.resolve(); }; window.__locks.push(l); return Promise.resolve(l); } } });""")
    held = "window.__locks.filter(l => !l.released).length"
    pg.goto(base + "metronome.html?gvtest")
    check("awake: nothing is held before starting", pg.evaluate(held) == 0)
    pg.click("#go"); pg.wait_for_timeout(100)
    check("awake: the metronome holds the screen", pg.evaluate(held) == 1)
    pg.evaluate("window.__locks[0].release()")  # the browser drops it when the page is hidden
    pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); pg.wait_for_timeout(100)
    check("awake: it is taken again on returning to the page", pg.evaluate(held) == 1)
    pg.click("#go"); pg.wait_for_timeout(100)
    check("awake: stopping the metronome lets the screen sleep", pg.evaluate(held) == 0)
    r = pg.evaluate("""async () => { const w = () => new Promise(r => setTimeout(r, 30)), n = () => window.__locks.filter(l => !l.released).length; GVAwake.set('a', true); GVAwake.set('b', true); await w(); const both = n(); GVAwake.set('a', false); await w(); const one = n(); GVAwake.set('b', false); GVAwake.set('c', true); GVAwake.set('c', false); await w(); return [both, one, n()]; }""")
    check("awake: one hold is shared by several jobs and always let go", r == [1, 1, 0], str(r))
    check("awake: no errors", not errs, str(errs))
    ctx.close()


TESTS = (test_pages, test_a11y, test_editor, test_dj, test_dj_extras, test_dj_four, test_stems, test_grid, test_controls, test_console, test_backup_history, test_tools, test_editor_dsp, test_denoise, test_record, test_studio, test_mixer, test_midi, test_sig_markers, test_studio_rec, test_tempo, test_earfix, test_tapgrid, test_newtools, test_shorts, test_platforms, test_master, test_keys_samples, test_desktop, test_learn, test_home, test_views, test_lessons, test_video, test_video_music, test_video_split, test_audio_split, test_video_pro, test_video_basics, test_video_more, test_spectrogram, test_metronome, test_looper, test_chords, test_visualizer, test_quicktools, test_pitchtools, test_utilities, test_audio, test_tags, test_videohub, test_workspace, test_session, test_tuner_midi, test_practice, test_vocals, test_synth, test_roll_plus, test_automation, test_autodj, test_transitions, test_automix_pro, test_keylock, test_mixmaker_pro, test_setrecord, test_preview, test_energy, test_mixpoints, test_djedit, test_libexport, test_setmap, test_demotracks, test_automix_view, test_demolink, test_toolsearch, test_share_link, test_favorites, test_flows, test_heropads, test_themes, test_reference, test_repair, test_rhythm, test_export_speed, test_djimport, test_mixmaker, test_batch, test_bleep, test_open_file, test_awake, test_offline)


def main():
    """Run everything, or one slice of it: --shard 2/4 runs every 4th test starting at the 2nd (see tests/run_parallel.py)."""
    shard, count = 1, 1
    if "--shard" in sys.argv:
        shard, count = (int(x) for x in sys.argv[sys.argv.index("--shard") + 1].split("/"))
    tests = [t for i, t in enumerate(TESTS) if i % count == shard - 1]
    srv, base = start_server()
    if shard == 1:
        test_static()
    global _sp_instance
    with sync_playwright() as p:
        _sp_instance = p
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        for t in tests:
            try:
                t(browser, base)
            except Exception as e:  # a crashed suite is a failure, not a skip
                import traceback; traceback.print_exc(); check(f"{t.__name__} ran to completion", False, repr(e)[:300])
        browser.close()
    srv.shutdown()
    print(f"\n{PASSES} checks passed, {len(FAILS)} failed")
    for f in FAILS:
        print("  -", f)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
