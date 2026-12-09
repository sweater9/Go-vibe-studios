/* Loads a GoVibeMix WebAssembly module from this site. Works on a page or in a worker.
   GVWasm.load('js/wasm/gvm-dsp.wasm') resolves to { exports, put(f32array), free(ptr, bytes) } or null when the
   module is missing or cannot start, so callers always keep their JavaScript version as the fallback. */
(function (g) {
  const cache = {};
  g.GVWasm = {
    load(url) {
      return cache[url] || (cache[url] = (async () => {
        try {
          if (!g.WebAssembly) return null;
          const r = await fetch(url); if (!r.ok) return null;
          const { instance } = await WebAssembly.instantiate(await r.arrayBuffer(), {});
          const e = instance.exports;
          return {
            exports: e,
            put(a) { const p = e.gvm_alloc(a.byteLength); new a.constructor(e.memory.buffer, p, a.length).set(a); return p; },
            free(p, bytes) { e.gvm_free(p, bytes); },
          };
        } catch (_) { return null; }
      })());
    },
  };
})(typeof self !== 'undefined' ? self : this);
