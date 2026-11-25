// The actual solver and verifier run inside the Rust WebAssembly module.
let instance;
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8', { fatal: true });

async function engine() {
  if (!instance) {
    const response = await fetch(new URL('./core.wasm', import.meta.url));
    if (!response.ok) throw new Error('Rust 引擎加载失败。请运行 scripts/build-web.sh 后重试。');
    const bytes = await response.arrayBuffer();
    const module = await WebAssembly.instantiate(bytes, {});
    instance = module.instance.exports;
  }
  return instance;
}

self.onmessage = async ({ data }) => {
  try {
    const wasm = await engine();
    const bytes = encoder.encode(JSON.stringify(data.request));
    if (bytes.length > 8 * 1024 * 1024) throw new Error('请求超过 8 MiB。');
    const input = wasm.oa_alloc(bytes.length);
    let output = 0, length = 0;
    let result;
    try {
      new Uint8Array(wasm.memory.buffer, input, bytes.length).set(bytes);
      const packed = wasm.oa_invoke(input, bytes.length);
      output = Number(packed & 0xffffffffn);
      length = Number(packed >> 32n);
      if (length > 16 * 1024 * 1024) throw new Error('引擎响应超过 16 MiB 上限。');
      result = JSON.parse(decoder.decode(new Uint8Array(wasm.memory.buffer, output, length)));
    } finally {
      wasm.oa_free(input, bytes.length);
      if (output) wasm.oa_free(output, length);
    }
    if (result.error) throw new Error(result.error);
    self.postMessage({ id: data.id, result });
  } catch (error) {
    self.postMessage({ id: data.id, error: String(error.message || error) });
  }
};
