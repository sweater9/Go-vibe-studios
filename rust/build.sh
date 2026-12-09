#!/usr/bin/env bash
# Builds rust/gvm-dsp to js/wasm/gvm-dsp.wasm and records its hash.
#   ./rust/build.sh          build and copy
#   ./rust/build.sh --check  fail if the committed binary is not what the source builds
# Needs: rustup target add wasm32-unknown-unknown   (wasm-opt from binaryen is used when present)
set -euo pipefail
cd "$(dirname "$0")/.."
cargo test --manifest-path rust/Cargo.toml --quiet
cargo build --manifest-path rust/Cargo.toml --release --target wasm32-unknown-unknown --locked 2>/dev/null || cargo build --manifest-path rust/Cargo.toml --release --target wasm32-unknown-unknown
out=rust/target/wasm32-unknown-unknown/release/gvm_dsp.wasm
if command -v wasm-opt >/dev/null; then wasm-opt -O3 "$out" -o "$out.opt" && mv "$out.opt" "$out"; fi
if [ "${1:-}" = "--check" ]; then
  cmp -s "$out" js/wasm/gvm-dsp.wasm && echo "wasm matches source" || { echo "js/wasm/gvm-dsp.wasm is out of date: run rust/build.sh"; exit 1; }
else
  cp "$out" js/wasm/gvm-dsp.wasm; sha256sum js/wasm/gvm-dsp.wasm | tee js/wasm/gvm-dsp.wasm.sha256; ls -l js/wasm/gvm-dsp.wasm
fi
