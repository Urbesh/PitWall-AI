import assert from "node:assert/strict";
import { createServer } from "vite";

const base = process.env.PITWALL_URL;
if (!base) throw Error("Set PITWALL_URL to the local production server");
const vite = await createServer({
  server: { middlewareMode: true, hmr: false },
  appType: "custom",
  optimizeDeps: { noDiscovery: true, include: [] },
});
const { frame } = await vite.ssrLoadModule("/src/replay/engine.ts");
await vite.close();
async function get(route) {
  const r = await fetch(base + "/api/" + route);
  assert.equal(r.status, 200, route);
  return r.json();
}
const races = await get("races?all_seasons=true");
assert.equal(races.length, 70);
let laps = 0,
  cars = 0,
  checks = 0,
  service = 0,
  estimated = 0,
  visits = 0;
for (const { session_key: key } of races) {
  const field = await get("replay?session_key=" + key);
  for (const car of field) {
    cars++;
    for (const lap of car.laps) {
      laps++;
      let last = -1;
      for (let i = 0; i < 21; i++) {
        const t =
          lap.start_ms + Math.floor(((lap.end_ms - lap.start_ms) * i) / 21);
        const f = frame(car, t);
        checks++;
        assert.ok(
          f.active === lap &&
            f.fraction >= 0 &&
            f.fraction < 1 &&
            (f.lane || f.fraction >= last),
          [key, car.number, lap.lap, t].join("/"),
        );
        if (!f.lane) last = f.fraction;
      }
    }
    for (const v of car.visits) {
      visits++;
      if (v.kind === "IN PIT" && v.hold)
        v.estimated_hold ? estimated++ : service++;
      const middle = (v.entry + v.end) / 2;
      for (const t of [v.entry, v.entry + 1, middle, v.end - 1]) {
        const f = frame(car, t);
        checks++;
        assert.ok(
          f.lane && f.lane.progress >= 0 && f.lane.progress <= 1,
          [key, car.number, t].join("/"),
        );
        if (t === middle && v.hold) {
          assert.equal(f.lane.progress, 0.5);
          assert.equal(f.status, v.kind === "IN PIT" ? "STOPPED" : v.kind);
        }
      }
      assert.notEqual(frame(car, v.end).visit, v);
    }
  }
}
console.log({ cars, laps, checks, service, estimated, visits });
