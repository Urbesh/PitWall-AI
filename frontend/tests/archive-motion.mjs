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
const { validateTelemetry, position, reading } = await vite.ssrLoadModule(
  "/src/replay/Telemetry.tsx",
);
const { validateResponse } = await vite.ssrLoadModule("/src/services/api.ts");
await vite.close();
async function get(route) {
  const r = await fetch(base + "/api/" + route);
  assert.equal(r.status, 200, route);
  return r.json();
}
const races = await get("races?all_seasons=true");
assert.equal(races.length, 70);
let sensorSessions = 0,
  aligned = 0,
  samples = 0,
  sensorCars = 0;
const full = process.env.PITWALL_VERIFY_ALL_SENSORS === "1";
let laps = 0,
  cars = 0,
  checks = 0,
  service = 0,
  estimated = 0,
  visits = 0;
for (const { session_key: key } of races) {
  const field = await get("replay?session_key=" + key);
  validateResponse("replay", field);
  if (full) {
    const raw = await get("telemetry?session_key=" + key);
    const data = validateTelemetry(raw, key);
    assert.ok(data, "Unusable sensor file " + key);
    assert.equal(
      Object.keys(data.cars).length,
      Object.keys(raw.cars).length,
      "Rejected trace " + key,
    );
    sensorSessions++;
    for (const car of field) {
      const trace = data.cars[car.number];
      if (!trace) continue;
      const { xy, sensors } = trace;
      if (xy.length && sensors.length) sensorCars++;
      samples += xy.length + sensors.length;
      for (const stream of [xy, sensors]) {
        if (!stream.length) continue;
        for (const i of [0, Math.floor(stream.length / 2), stream.length - 1]) {
          const row = stream[i];
          if (stream === xy)
            assert.deepEqual(position(xy, row[0]), { x: row[1], y: row[2] });
          else assert.equal(reading(sensors, row[0]), row);
        }
      }
    }
    console.log("Validated telemetry", key, sensorSessions);
  }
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
      if (v.arrival !== undefined) {
        assert.equal(
          frame(car, v.arrival).status,
          "STOPPED",
          key + "/" + car.number + "/" + v.lap,
        );
        assert.equal(frame(car, v.arrival + v.hold - 1).lane.progress, 0.5);
        assert.equal(frame(car, v.arrival + v.hold).lane.still, false);
        if (v.clock_source === "realigned") aligned++;
      }
      if (v.kind === "IN PIT" && v.hold)
        v.estimated_hold ? estimated++ : service++;
      const middle =
        v.arrival === undefined
          ? (v.entry + v.end) / 2
          : v.arrival + v.hold / 2;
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
if (full) {
  assert.equal(sensorSessions, 70);
  assert.equal(aligned, 3);
  console.log({ sensorSessions, sensorCars, samples, aligned });
}
console.log({ cars, laps, checks, service, estimated, visits });
