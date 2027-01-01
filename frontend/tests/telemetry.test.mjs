import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

const vite = await createServer({
  server: { middlewareMode: true, hmr: false },
  appType: "custom",
  optimizeDeps: { noDiscovery: true, include: [] },
});
const { position, reading, latest, validateTelemetry } =
  await vite.ssrLoadModule("/src/replay/Telemetry.tsx");
const { frame } = await vite.ssrLoadModule("/src/replay/engine.ts");
const { validateResponse } = await vite.ssrLoadModule("/src/services/api.ts");
await vite.close();

test("position interpolates a short gap and can rewind", () => {
  const xy = [
    [100, 10, 40],
    [500, 50, 20],
  ];
  assert.deepEqual(position(xy, 500), { x: 50, y: 20 });
  assert.deepEqual(position(xy, 300), { x: 30, y: 30 });
  assert.deepEqual(position(xy, 100), { x: 10, y: 40 });
});
test("location outages do not turn into straight-line shortcuts", () => {
  const xy = [
    [0, 0, 0],
    [1500, 20, 40],
  ];
  for (const t of [-1, 500, 1501]) assert.equal(position(xy, t), null);
  assert.equal(position([], 0), null);
});
test("Austria crossing uses the earlier reading even when the next is closer", () => {
  const values = [
    [3048173, 277, 100, 0, 7, 11014],
    [3048333, 279, 100, 0, 7, 11068],
  ];
  assert.equal(latest(values, 3048318), 0);
  assert.equal(reading(values, 3048318)[1], 277);
  assert.equal(reading(values, 3048333)[1], 279);
});
test("stale and unavailable readings are blank", () => {
  assert.equal(reading([], 0), null);
  assert.equal(reading([[400, 120]], 300), null);
  assert.equal(reading([[400, 120]], 1401), null);
});

test("malformed responses are rejected before rendering", () => {
  for (const [route, value] of Object.entries({
    replay: [{ number: 1, laps: [] }],
    predict: { history: [] },
    strategy: {
      feasible_plans: 1,
      pit_cost_s: 21,
      next_stop_lap: 8,
      stints: [{ compound: "HARD", end_lap: 8 }],
    },
    simulate: { outcomes: [] },
    races: [],
    drivers: [{ driver_number: 1 }],
    backtest: {},
  }))
    assert.throws(() => validateResponse(route, value));
});
test("a bad trace is isolated and wrong sessions are rejected", () => {
  const good = { xy: [[0, 1, 1]], sensors: [[15, 100, 100, 0, 3, 6000]] };
  const data = {
    session: 9550,
    track: [
      [0, 0],
      [1, 2],
      [2, 1],
    ],
    reference: { number: 1, lap: 2 },
    cars: { 1: good, 2: { xy: [null], sensors: [] } },
  };
  assert.deepEqual(validateTelemetry(data, 9550).cars, { 1: good });
  assert.equal(validateTelemetry(data, 9480), null);
  assert.equal(validateTelemetry({ ...data, cars: {} }, 9550), null);
});
test("10,000 seeded random seeks agree with a linear search, including gaps", () => {
  let seed = 4789;
  const random = () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 2 ** 32;
  };
  let end = 0;
  const laps = Array.from({ length: 70 }, (_, i) => {
    const start = end + (i % 7 === 0 ? 500 : 0);
    end = start + 60000 + Math.floor(random() * 40000);
    return { lap: i + 1, start_ms: start, end_ms: end };
  });
  const car = { number: 1, laps };
  const xy = laps.map((l) => [l.end_ms, 10, 12]);
  for (let i = 0; i < 10000; i++) {
    const t = i < 70 ? laps[i].end_ms : Math.floor(random() * (end + 5000));
    const f = frame(car, t);
    assert.equal(
      f.active,
      laps.find((l) => l.start_ms <= t && l.end_ms > t),
    );
    assert.equal(
      f.last,
      laps.findLast((l) => l.end_ms <= t),
    );
    assert.equal(f.ended, t >= end);
    assert.ok(f.fraction >= 0 && f.fraction < 1);
    assert.equal(
      latest(xy, t),
      xy.findLastIndex((r) => r[0] <= t),
    );
  }
});
test("pit transit, stationary service and sector splits survive seeking", () => {
  const v = { lap: 1, entry: 95000, end: 115000, hold: 2400, kind: "IN PIT" };
  const car = {
    number: 11,
    retired: true,
    splits: [0.32, 0.7],
    visits: [v],
    laps: [
      { lap: 1, start_ms: 0, end_ms: 100000, sectors: [31000, 41000, 28000] },
      { lap: 2, start_ms: 100000, end_ms: 210000, out: true },
    ],
  };
  assert.equal(frame(car, 31000).fraction, 0.32);
  assert.equal(frame(car, 72000).fraction, 0.7);
  assert.equal(frame(car, 95000).lane.progress, 0);
  assert.equal(frame(car, 100000).status, "IN PIT");
  for (const t of [103800, 105000, 106199]) {
    assert.equal(frame(car, t).status, "STOPPED");
    assert.equal(frame(car, t).lane.progress, 0.5);
  }
  assert.equal(frame(car, 106200).status, "IN PIT");
  assert.equal(frame(car, 115000).status, "OUT LAP");
  assert.equal(frame(car, 210000).status, "RETIRED");
  assert.equal(frame(car, 1000).status, "ON TRACK");
  v.hold = 0;
  assert.equal(frame(car, 105000).status, "IN PIT");
});

test("10,000 asymmetric holds freeze and release at the measured boundaries", () => {
  let seed = 701;
  const draw = (n) => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed % n;
  };
  for (let i = 0; i < 10000; i++) {
    const entry = 1000 + draw(90000),
      arrival = entry + 1 + draw(40000);
    const hold = 1 + draw(60000),
      end = arrival + hold + 1 + draw(30000);
    const v = { lap: 1, entry, end, arrival, hold, kind: "IN PIT" };
    const car = {
      number: 1,
      laps: [{ lap: 1, start_ms: 0, end_ms: end + 1 }],
      visits: [v],
    };
    let last = 0;
    for (const t of [
      entry,
      arrival - 1,
      arrival,
      arrival + hold - 1,
      arrival + hold,
      end - 1,
    ]) {
      const f = frame(car, t);
      assert.ok(f.lane.progress >= last && f.lane.progress <= 1);
      assert.equal(f.lane.still, t >= arrival && t < arrival + hold);
      if (f.lane.still) assert.equal(f.lane.progress, 0.5);
      last = f.lane.progress;
    }
    assert.equal(frame(car, end).visit, undefined);
    assert.equal(frame(car, arrival).status, "STOPPED");
  }
});
test("impossible pit windows fail validation", () => {
  const car = {
    number: 1,
    laps: [{ lap: 1, start_ms: 0, end_ms: 12000, compound: "SOFT" }],
  };
  const visit = { entry: 500, end: 10500, hold: 2100, arrival: 3500 };
  const check = (visits) => validateResponse("replay", [{ ...car, visits }]);
  check([visit]);
  for (const bad of [
    { hold: -1 },
    { hold: 10000 },
    { arrival: 400 },
    { arrival: 10000 },
    { end: Infinity },
    { entry: NaN },
  ]) {
    assert.throws(() => check([{ ...visit, ...bad }]));
  }
  assert.throws(() => check([visit, visit]));
});
test("malformed car samples are isolated without losing the entire map", () => {
  const valid = { xy: [[0, 20, 35]], sensors: [[0, 0, null, 0, 0, 0]] };
  const packet = {
    session: 1,
    track: [
      [0, 0],
      [100, 150],
      [200, 0],
    ],
    reference: { number: 1, lap: 2 },
  };
  for (const bad of [
    { xy: [[0, 601, 50]] },
    {
      xy: [
        [0, 5, 5],
        [0, 6, 6],
      ],
    },
    { xy: [[0.5, 10, 10]] },
    { sensors: [[0, 451, null, 1, 5, 9000]] },
    { sensors: [[0, 10, 101, 1, 2, 12000]] },
    { sensors: [[0, 0, 0, 2, 0, 0]] },
    { sensors: [[0, 0, 0, 1, -1, 0]] },
    { sensors: [[0, 0, 0, 1, 0, Infinity]] },
  ]) {
    const value = validateTelemetry(
      { ...packet, cars: { 1: valid, 2: { ...valid, ...bad } } },
      1,
    );
    assert.deepEqual(value.cars, { 1: valid });
  }
});
