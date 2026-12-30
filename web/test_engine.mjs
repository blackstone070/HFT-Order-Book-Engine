// Run with: node web/test_engine.mjs
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { loadEngine } from "../docs/engine.mjs";

const bytes = await readFile(new URL("../docs/engine.wasm", import.meta.url));
const BUY = true, SELL = false;

// Best price first, then the oldest order, with partial fills
{
  const engine = await loadEngine(bytes);
  assert.deepEqual(engine.place(10, 101, 30, SELL), [[10, 2, 101, 30]]);
  assert.deepEqual(engine.place(11, 101, 20, SELL), [[11, 2, 101, 20]]);
  assert.deepEqual(engine.place(12, 102, 40, SELL), [[12, 2, 102, 40]]);
  assert.deepEqual(engine.place(13, 102, 60, BUY), [[13, 10, 101, 30], [13, 11, 101, 20], [13, 12, 102, 10]]);
  assert.deepEqual(engine.place(14, 99, 25, BUY), [[14, 1, 99, 25]]);
  assert.deepEqual(engine.place(15, 98, 30, SELL), [[14, 15, 99, 25], [15, 2, 98, 5]]);
}

// Random orders must give the same packets as a simple, slow matcher
{
  const engine = await loadEngine(bytes);
  let seed = 7, resting = [], trades = 0;
  const random = (n) => (seed = (seed * 48271) % 2147483647) % n;
  const slowMatch = (id, price, qty, isBuy) => {
    const packets = [];
    while (qty > 0) {
      const matches = resting.filter((o) => o.isBuy !== isBuy && (isBuy ? o.price <= price : o.price >= price));
      if (!matches.length) break;
      const best = matches.reduce((a, b) => ((isBuy ? b.price < a.price : b.price > a.price) ? b : a));
      const fill = Math.min(qty, best.qty);
      packets.push(isBuy ? [id, best.id, best.price, fill] : [best.id, id, best.price, fill]);
      qty -= fill;
      best.qty -= fill;
      trades++;
      if (!best.qty) resting = resting.filter((o) => o !== best);
    }
    if (qty > 0) {
      resting.push({ id, price, qty, isBuy });
      packets.push([id, isBuy ? 1 : 2, price, qty]);
    }
    return packets;
  };
  for (let id = 100; id < 20100; id++) {
    const order = [id, 90 + random(21), 1 + random(100), random(2) === 0];
    assert.deepEqual(engine.place(...order), slowMatch(...order));
  }
  assert.ok(trades > 5000);
  console.log(`OK: 20,000 random orders and ${trades.toLocaleString("en-US")} trades match`);
}
