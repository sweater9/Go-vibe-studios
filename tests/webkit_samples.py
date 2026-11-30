#!/usr/bin/env python3
"""Temporary check: drive the loop maker in WebKit, on the current code and on the code from before the iPhone fixes."""
import functools, http.server, io, os, subprocess, sys, tarfile, tempfile, threading, time
from playwright.sync_api import sync_playwright

REPO = os.getcwd()
REVS = [("current", "origin/main"), ("before fixes", "75a5cab")]
ENGINE = os.environ.get("ENGINE", "webkit")


def serve(rev):
    d = tempfile.mkdtemp()
    data = subprocess.check_output(["git", "-C", REPO, "archive", rev])
    tarfile.open(fileobj=io.BytesIO(data)).extractall(d)

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=d))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def run(b, device, base, label):
    ctx = b.new_context(**device)
    events = []

    def page():
        pg = ctx.new_page()
        pg.on("crash", lambda *_: events.append("PAGE CRASHED"))
        pg.on("pageerror", lambda e: events.append("script error: " + str(e)[:200]))
        pg.on("console", lambda m: m.type == "error" and events.append("console: " + m.text[:200]))
        return pg

    def say(t):
        print(f"[{label}] {t}", flush=True)
        while events:
            print(f"[{label}]     {events.pop(0)}", flush=True)

    pg = page()
    try:
        for n in range(4):
            pg.goto(base + "samples.html", wait_until="load", timeout=30000)
            pg.wait_for_timeout(2500)
            say(f"open {n + 1}: {pg.locator('.loopcard').count()} cards, worker " +
                str(pg.evaluate("!!(navigator.serviceWorker && navigator.serviceWorker.controller)")))
        pg.evaluate("localStorage.setItem('govibe.session', JSON.stringify({bpm:124, root:9, minor:true}))")
        pg.reload(); pg.wait_for_timeout(1500)
        say(f"open with saved session: {pg.locator('.loopcard').count()} cards")
        pg.goto(base + "keys.html"); pg.wait_for_timeout(500); pg.go_back(); pg.wait_for_timeout(1500)
        say(f"after Back: {pg.locator('.loopcard').count()} cards")
    except Exception as e:
        say("open failed: " + str(e).splitlines()[0][:200])

    for bpm, bars, which in ((100, "4", range(15)), (60, "8", (0, 7, 11, 14))):
        for i in which:
            try:
                if pg.is_closed() or "samples" not in pg.url:
                    pg = page(); pg.goto(base + "samples.html", wait_until="load")
                pg.fill("#bpm", str(bpm)); pg.select_option("#bars", bars)
                card = pg.locator(".loopcard").nth(i)
                name = card.locator("h3").inner_text()
                btn = card.locator("button").first
                t = time.time()
                btn.click(timeout=10000)
                while time.time() - t < 90 and btn.inner_text(timeout=5000).startswith("Making"):
                    pg.wait_for_timeout(250)
                say(f"play {name} ({bpm} BPM, {bars} bars): {btn.inner_text()} in {time.time() - t:.1f}s: {pg.locator('#status').inner_text()}")
                if btn.inner_text() == "Stop":
                    btn.click()
            except Exception as e:
                say(f"play {i} ({bpm} BPM, {bars} bars) failed: " + str(e).splitlines()[0][:200])
                try: pg.close()
                except Exception: pass
                pg = page()

    try:
        pg.close(); pg = page()
        pg.goto(base + "diag-samples.html", wait_until="load")
        for _ in range(30):
            pg.click("#next", timeout=10000)
            pg.wait_for_function("() => !document.getElementById('next').disabled", timeout=60000)
            if "All steps finished" in pg.inner_text("#now") or "That step failed" in pg.inner_text("#now"):
                break
        say("check page: " + pg.inner_text("#now"))
    except Exception as e:
        say("check page stopped: " + str(e).splitlines()[0][:200])
    try:
        pg.close(); pg = page(); pg.goto(base + "diag-samples.html")
        say("check page log:\n" + pg.inner_text("#log"))
    except Exception as e:
        say("no log: " + str(e).splitlines()[0][:200])
    ctx.close()


with sync_playwright() as p:
    b = getattr(p, ENGINE).launch()
    print(ENGINE, b.version, flush=True)
    for name, rev in REVS:
        srv, base = serve(rev)
        for kind, device in (("iPhone", dict(p.devices["iPhone 13"])), ("desktop", {"viewport": {"width": 1280, "height": 800}})):
            if ENGINE != "webkit":
                device.pop("default_browser_type", None)
            run(b, device, base, f"{name}, {kind}")
        srv.shutdown()
    b.close()
