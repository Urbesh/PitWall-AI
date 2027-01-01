export type XY = [ms: number, x: number, y: number];
export type Reading = [
  ms: number,
  speed: number,
  throttle: number | null,
  brake: number,
  gear: number,
  rpm: number,
];
export type Trace = { xy: XY[]; sensors: Reading[] };
export type Telemetry = {
  session: number;
  reference: { number: number; lap: number };
  track: [number, number][];
  cars: Record<number, Trace>;
};

// The streams are independent. Search each by elapsed milliseconds, never by row number.
export function latest(samples: [number, ...unknown[]][], time: number) {
  let lo = 0,
    hi = samples.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (samples[mid][0] <= time) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

export function position(xy: XY[], time: number) {
  const i = latest(xy, time);
  const a = xy[i],
    b = xy[i + 1];
  if (!a) return null;
  if (a[0] === time) return { x: a[1], y: a[2] };
  if (!b || b[0] - a[0] > 1200) return null;
  const f = (time - a[0]) / (b[0] - a[0]);
  return { x: a[1] + f * (b[1] - a[1]), y: a[2] + f * (b[2] - a[2]) };
}

export function reading(samples: Reading[], time: number) {
  const r = samples[latest(samples, time)];
  return r && time - r[0] <= 1000 ? r : null;
}

export function Instruments({
  samples,
  time,
  number,
}: {
  samples: Reading[];
  time: number;
  number: number;
}) {
  const data = reading(samples, time);
  const end = latest(samples, time);
  const start = Math.max(0, latest(samples, time - 15000) + 1);
  const recent = samples.slice(start, end + 1);
  const line = recent
    .map(([ms, speed], i) => {
      const move = !i || ms - recent[i - 1][0] > 1000;
      return (
        (move ? "M" : "L") + (300 + (ms - time) / 50) + " " + (62 - speed / 6)
      );
    })
    .join(" ");
  return (
    <section className="instruments" aria-label="Car telemetry">
      <div className="signal">
        <small>#{number} · Speed</small>
        <strong>
          {data?.[1] ?? "—"} <small>km/h</small>
        </strong>
      </div>
      <div>
        <small>Gear</small>
        <strong>{data ? data[4] || "N" : "—"}</strong>
      </div>
      <div>
        <small>RPM</small>
        <strong>{data?.[5].toLocaleString("en-US") ?? "—"}</strong>
      </div>
      <div className="pedals">
        <div>
          Throttle <b>{data?.[2] == null ? "—" : data[2] + "%"}</b>
        </div>
        <div className="rail">
          <div style={{ width: (data?.[2] ?? 0) + "%" }} />
        </div>
        <div>
          Brake <b>{data ? (data[3] ? "ON" : "OFF") : "—"}</b>
        </div>
        <div className="rail">
          <div style={{ width: data?.[3] ? "100%" : "0%" }} />
        </div>
      </div>
      <div className="spark">
        <small>{data ? "Speed · Last 15 s" : "No recent sample"}</small>
        <svg viewBox="0 0 300 64" role="img" aria-label="Recent speed history">
          <path
            d="M0 31H300 M0 61H300"
            stroke="#414753"
            strokeDasharray="3 4"
          />
          <path d={line} fill="none" stroke="#ff6242" strokeWidth="2.5" />
        </svg>
      </div>
    </section>
  );
}

// Validate once on load, outside the animation loop. A damaged car trace
// must not stop the other cars or silently put a marker on the wrong map.
export function validateTelemetry(data: Telemetry, session: number) {
  if (
    data?.session !== session ||
    !Number.isInteger(data.reference?.number) ||
    !data.reference?.number ||
    !Number.isInteger(data.reference.lap) ||
    !data.reference.lap ||
    !Array.isArray(data.track) ||
    data.track.length < 3 ||
    !data.track.every(
      (p) =>
        Array.isArray(p) &&
        p.length === 2 &&
        p.every(Number.isFinite) &&
        p[0] >= 0 &&
        p[0] <= 600 &&
        p[1] >= 0 &&
        p[1] <= 350,
    ) ||
    !data.cars
  )
    return null;
  const cars: Record<number, Trace> = {};
  for (const [id, trace] of Object.entries(data.cars)) {
    if (
      !Number.isInteger(+id) ||
      +id <= 0 ||
      String(+id) !== id ||
      !Array.isArray(trace?.xy) ||
      !Array.isArray(trace?.sensors) ||
      (!trace.xy.length && !trace.sensors.length)
    )
      continue;
    if (
      !trace.xy.every(
        (r, i, a) =>
          Array.isArray(r) &&
          r.length === 3 &&
          r.every(Number.isFinite) &&
          Number.isSafeInteger(r[0]) &&
          r[1] >= 0 &&
          r[1] <= 600 &&
          r[2] >= 0 &&
          r[2] <= 350 &&
          (!i || r[0] > a[i - 1][0]),
      )
    )
      continue;
    if (
      !trace.sensors.every(
        (r, i, a) =>
          Array.isArray(r) &&
          r.length === 6 &&
          r.every((v, k) => Number.isFinite(v) || (v === null && k === 2)) &&
          Number.isSafeInteger(r[0]) &&
          r[1] >= 0 &&
          r[1] <= 450 &&
          (r[2] === null || (r[2] >= 0 && r[2] <= 100)) &&
          (r[3] === 0 || r[3] === 1) &&
          r[4] >= 0 &&
          r[4] <= 8 &&
          r[5] >= 0 &&
          r[5] <= 25000 &&
          (!i || r[0] > a[i - 1][0]),
      )
    )
      continue;
    cars[+id] = trace;
  }
  return Object.keys(cars).length ? { ...data, cars } : null;
}
