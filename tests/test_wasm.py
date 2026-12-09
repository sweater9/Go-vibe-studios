#!/usr/bin/env python3
"""Loads js/wasm/gvm-dsp.wasm through js/wasm-load.js under the real _headers CSP and checks the smoke export.
Prints SKIPPED and exits 0 when the binary has not been built yet (run rust/build.sh)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_site import start_server, ROOT
from playwright.sync_api import sync_playwright

if not os.path.exists(os.path.join(ROOT, "js/wasm/gvm-dsp.wasm")):
    print("WASM: SKIPPED (js/wasm/gvm-dsp.wasm not built)"); sys.exit(0)
srv, base = start_server()
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.goto(base + "about.html"); pg.add_script_tag(url=base + "js/wasm-load.js")
    r = pg.evaluate("""async()=>{const m=await GVWasm.load('js/wasm/gvm-dsp.wasm'); if(!m) return null;
      const a=new Float32Array([1,2,3.5]),p=m.put(a),s=m.exports.gvm_sum(p,a.length); m.free(p,a.byteLength);
      return [m.exports.gvm_version(),s,await GVWasm.load('js/wasm/missing.wasm')]}""")
    b.close()
ok = r == [1, 6.5, None] and not errs
print("WASM:", "ok" if ok else f"FAIL {r} {errs}"); sys.exit(0 if ok else 1)
