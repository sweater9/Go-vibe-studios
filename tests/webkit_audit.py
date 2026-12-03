"""Temporary: load a real file into each tool in WebKit at iPhone size and press its main button."""
import math, os, struct, sys, tempfile, wave
sys.path.insert(0, os.path.dirname(__file__))
from playwright.sync_api import sync_playwright
from test_site import start_server

path = os.path.join(tempfile.mkdtemp(), "song.wav")
with wave.open(path, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100)
    for i in range(44100 * 12):
        t = i / 44100
        v = int(9000 * math.sin(2 * math.pi * 440 * t) * (1 if (t % 0.5) < 0.1 else 0.3))
        w.writeframes(struct.pack("<hh", v, v))

FILE_PAGES = ["editor", "cutter", "booster", "silence", "mono", "bleep", "convert", "audio", "audio-split", "slowed", "pitch", "bpm", "keys", "tags", "check", "repair", "master", "visualizer", "djedit", "tomidi", "practice", "reference", "dj", "studio"]
srv, base = start_server()
with sync_playwright() as p:
    b = p.webkit.launch()
    dev = p.devices["iPhone 13"]
    for name in FILE_PAGES:
        ctx = b.new_context(**dev); pg = ctx.new_page(); ev = []
        pg.on("crash", lambda *_: ev.append("PAGE CRASHED"))
        pg.on("pageerror", lambda e: ev.append("script: " + str(e)[:200]))
        pg.on("console", lambda m: m.type == "error" and ev.append("console: " + m.text[:200]))
        try:
            pg.goto(base + name + ".html", timeout=30000); pg.wait_for_timeout(800)
            inputs = pg.locator("input[type=file]")
            accept = [inputs.nth(i).get_attribute("accept") or "" for i in range(inputs.count())]
            pick = next((i for i, a in enumerate(accept) if "audio" in a or ".wav" in a or not a), None)
            if pick is None:
                print(f"{name}: no audio file input {accept}", flush=True)
            else:
                inputs.nth(pick).set_input_files(path); pg.wait_for_timeout(6000)
                texts = [t.strip() for t in pg.locator(".status, [role=status]").all_inner_texts() if t.strip()]
                print(f"{name}: {' | '.join(texts)[:260]}", flush=True)
        except Exception as e:
            print(f"{name}: FAILED {str(e).splitlines()[0][:200]}", flush=True)
        for x in ev[:5]: print("     ", x, flush=True)
        ctx.close()
    # loop maker: describe and play
    ctx = b.new_context(**dev); pg = ctx.new_page(); ev = []
    pg.on("crash", lambda *_: ev.append("PAGE CRASHED")); pg.on("pageerror", lambda e: ev.append(str(e)[:200]))
    pg.goto(base + "samples.html?gvtest"); pg.wait_for_timeout(1000)
    for words in ("chill lofi beat 80 bpm", "sad in D minor", "trap 8 bars"):
        try:
            pg.fill("#desc", words); pg.tap("#dgo"); pg.wait_for_timeout(8000)
            print("samples", repr(words), "playing:", pg.evaluate("__sm.playing"), "|", pg.inner_text("#status"), flush=True)
        except Exception as e:
            print("samples FAILED", str(e).splitlines()[0][:200])
    for x in ev: print("     ", x)
    b.close()
