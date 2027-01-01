export type Lap = {
  lap: number;
  start_ms: number;
  end_ms: number;
  compound: string;
  pit: boolean;
  sectors?: number[] | null;
  out?: boolean;
  checkpoint: boolean;
};

export type Visit = {
  lap: number;
  entry: number;
  end: number;
  hold: number;
  kind: "IN PIT" | "IN GARAGE" | "RED FLAG";
  estimated: boolean;
  estimated_hold?: boolean;
  arrival?: number;
  clock_source?: "recovered" | "realigned" | "agreement" | "open_only";
  sampling?: "high" | "medium";
};
export type Car = {
  code?: string;
  number: number;
  laps: Lap[];
  splits?: number[];
  visits?: Visit[];
  retired?: boolean;
};

export function phase(v: Visit, time: number) {
  const hold =
    Number.isFinite(v.hold) && v.hold > 0 && v.hold < v.end - v.entry
      ? v.hold
      : 0;
  const arrival =
    v.arrival !== undefined && v.arrival > v.entry && v.arrival + hold < v.end
      ? v.arrival
      : v.entry + (v.end - v.entry - hold) / 2;
  const departure = arrival + hold;
  const still = time >= arrival && time < departure;
  const progress =
    time <= v.entry
      ? 0
      : time >= v.end
        ? 1
        : time < arrival
          ? (time - v.entry) / (2 * (arrival - v.entry))
          : still
            ? 0.5
            : 0.5 + (time - departure) / (2 * (v.end - departure));
  return { progress, still, arrival };
}

// Estimate a position between known sector boundaries. Pit transit is timed
// separately, so it cannot stretch the racing part of an in-lap or out-lap.
export const entryFraction = 0.975,
  exitFraction = 0.035;
function distance(car: Car, l: Lap, time: number) {
  const incoming = car.visits?.find(
    (v) => v.lap === l.lap - 1 && v.end > l.start_ms,
  );
  const outgoing = car.visits?.find(
    (v) => v.lap === l.lap && v.entry < l.end_ms,
  );
  const a = incoming?.end ?? l.start_ms,
    b = outgoing?.entry ?? l.end_ms;
  const lo = incoming ? exitFraction : 0,
    hi = outgoing ? entryFraction : 1;
  const s = l.sectors,
    d = car.splits;
  let t = a,
    x = lo;
  if (s && d?.length === 2) {
    const times = [l.start_ms + s[0], l.end_ms - s[2]];
    for (let i = 0; i < 2; i++) {
      const u = times[i];
      if (u <= t || u >= b) continue;
      if (time < u) return x + ((d[i] - x) * (time - t)) / (u - t);
      t = u;
      x = d[i];
    }
  }
  return x + ((hi - x) * (time - t)) / (b - t);
}

// Locate the first crossing strictly after the replay clock.
export function frame(car: Car, time: number) {
  let left = 0,
    right = car.laps.length;
  while (left < right) {
    const mid = Math.floor((left + right) / 2);
    if (car.laps[mid].end_ms <= time) left = mid + 1;
    else right = mid;
  }
  const next: Lap | undefined = car.laps[left];
  const active = next && next.start_ms <= time ? next : undefined;
  const last: Lap | undefined = car.laps[left - 1];
  const visit = active
    ? car.visits?.find((v) => v.entry <= time && time < v.end)
    : undefined;
  const lane = visit ? phase(visit, time) : undefined;
  const fraction = active && !visit ? distance(car, active, time) : 0;
  const status = visit
    ? lane?.still
      ? visit.kind === "IN PIT"
        ? "STOPPED"
        : visit.kind
      : "IN PIT"
    : active
      ? active.out || car.visits?.some((v) => v.lap === active.lap - 1)
        ? "OUT LAP"
        : "ON TRACK"
      : !next
        ? car.retired
          ? "RETIRED"
          : "TIMING ENDED"
        : "AWAITING TIMING";
  return { car, active, last, fraction, ended: !next, visit, lane, status };
}

// Schematic loops. The first point of each path is the timing line.
export const paths: Record<number, string> = {
  9550: "M255 300 L490 300 Q514 300 515 276 L525 206 Q526 192 511 185 L400 138 L252 41 Q231 28 210 45 L61 164 Q43 181 63 197 L123 237 Q145 249 171 224 L226 175 Q242 160 266 174 L332 214 Q352 230 332 244 L232 264 Q196 270 185 285 Q175 300 203 300 Z",
  9566: "M290 308 L490 308 Q555 301 510 247 L453 190 Q426 158 400 195 L418 228 Q427 254 391 247 L331 211 L312 148 L337 111 Q343 94 324 87 L164 38 Q143 34 133 50 L56 138 Q41 166 78 177 L111 157 L134 173 L101 227 Q83 262 120 272 L164 238 Q211 193 245 222 Q262 247 215 267 Q187 309 248 308 Z",
  9590: "M294 281 L459 281 L471 266 L491 266 Q574 228 518 165 L418 80 L399 87 L350 51 L293 51 L262 77 L265 114 Q257 133 234 128 L163 93 Q132 79 111 106 L105 143 L130 171 L103 192 Q22 221 63 268 Q78 281 114 281 Z",
  9598: "M297 309 L538 309 L538 203 L408 203 L408 89 L363 89 L363 143 L292 143 L292 113 L251 113 L251 83 L187 83 L174 60 L151 60 L141 40 L74 40 L74 134 L107 175 L97 226 L147 268 L236 268 L261 309 Z",
  9606: "M303 295 L474 295 L527 246 L496 224 L530 176 L510 144 L476 144 L460 77 L357 47 L335 98 L245 76 L165 45 L112 100 L144 126 L71 203 L127 246 L189 181 L263 210 L295 152 L374 168 L344 223 L280 223 L248 274 Z",
};
