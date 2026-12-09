# Rust and WebAssembly (experimental, branch rust-wasm)

Small Rust modules compiled to WebAssembly for heavy audio work, run in the browser only. Nothing here is loaded by any page yet and sw.js does not list it, so it cannot affect a deploy.

- `gvm-dsp/` the module. No dependencies. Plain C style exports (`gvm_alloc`, `gvm_free`, ...), no wasm-bindgen.
- `build.sh` builds to `js/wasm/gvm-dsp.wasm`; `build.sh --check` fails if the committed binary is stale.
- `js/wasm-load.js` loads a module and returns null on any failure, so tools keep their JavaScript fallback.
- `tests/test_wasm.py` loads the binary under the real CSP and checks it (skips until the binary exists).

Setup: `rustup target add wasm32-unknown-unknown`, then `./rust/build.sh`, then `python3 tests/test_wasm.py`.
Rules: crates must be MIT or Apache 2.0 and listed in js/vendor/NOTICE.txt; each module needs a JavaScript fallback; keep a module only if it is at least 2 times faster on a phone.
