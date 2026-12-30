// Loads engine.wasm, the C++ matching engine compiled for the browser.
export async function loadEngine(bytes) {
  let wasm;
  const view = () => new DataView(wasm.memory.buffer);
  const system = {
    // The engine logs each match to the console. Accept the text and drop it.
    fd_write(fd, list, count, written) {
      const v = view();
      let total = 0;
      for (let i = 0; i < count; i++) total += v.getUint32(list + i * 8 + 4, true);
      v.setUint32(written, total, true);
      return 0;
    },
    clock_time_get(id, precision, out) {
      view().setBigUint64(out, BigInt(Math.round(performance.now() * 1e6)), true);
      return 0;
    },
    proc_exit(code) {
      throw new Error(`The engine stopped with code ${code}`);
    },
  };
  const module = await WebAssembly.compile(bytes);
  for (const { name } of WebAssembly.Module.imports(module)) system[name] ??= () => 0;
  const instance = await WebAssembly.instantiate(module, { wasi_snapshot_preview1: system });
  wasm = instance.exports;
  wasm._initialize();

  return {
    // Returns the packets for this order as [buyer, seller, price, quantity].
    place(id, price, qty, isBuy) {
      const count = wasm.place_order(id, price, qty, isBuy ? 1 : 0);
      const v = view(), start = wasm.packets(), packets = [];
      for (let i = 0; i < count; i++) {
        packets.push([0, 4, 8, 12].map((offset) => v.getUint32(start + i * 16 + offset, true)));
      }
      return packets;
    },
  };
}
