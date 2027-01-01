export type Race = {
  year: number;
  sensors: boolean;
  strategy_model: boolean;
  pit_data: boolean;
  session_key: number;
  name: string;
  laps: number;
  replay_available: boolean;
};
export type Driver = { driver_number: number; eligible_laps: number[] };
export type Point = {
  session_key: number;
  driver_number: number;
  lap_number: number;
};
export type Forecast = {
  history: { lap: number; seconds: number }[];
  current_s: number;
  predicted_s: number;
  target_lap: number;
  delta_s: number;
  compound: string;
};
export type Plan = {
  feasible_plans: number;
  pit_cost_s: number;
  next_stop_lap: number | null;
  stints: { compound: string; end_lap: number }[];
};
export type DuelDriver = {
  compound: string;
  lap: number;
  number: number;
  name: string;
  code: string;
  team: string;
  age: number;
};
export type Simulation = {
  recommended_lap: number;
  outcomes: {
    box_lap: number;
    ahead_pct: number;
    mean_gap_s: number;
    mc_se_pp: number;
  }[];
};
export type Scores = {
  pace_and_strategy: {
    race: string;
    model_mae: number;
    repeat_mae: number;
    pace_n: number;
  }[];
  tyre_limits: {
    race: string;
    method: string;
    f1: number;
    agreement: number;
  }[];
};

export async function api<T>(
  path: string,
  signal: AbortSignal,
  body?: object,
): Promise<T> {
  const response = await fetch("/api/" + path, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]),
    ...(body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Request failed. Check FastAPI on port 8000.",
    );
  }
  const data = await response.json();
  try {
    validateResponse(
      path.split("?")[0] === "simulate" && !body ? "duel-grid" : path,
      data,
    );
  } catch {
    throw new Error(
      "Incomplete " + path.split("?")[0] + " data. Check the local race cache.",
    );
  }
  return data;
}

import type { Car } from "../replay/engine";

// Guard the response boundary before rendering arrays or formatting numbers.
export function validateResponse(path: string, data: unknown) {
  const list = Array.isArray(data) ? data : [];
  const key = path.split("?")[0];
  const positive = (n: number) => Number.isInteger(n) && n > 0;
  let valid = false;
  switch (key) {
    case "races":
      valid =
        list.some((r) => r?.replay_available) &&
        list.every(
          (r: Race) =>
            positive(r.session_key) &&
            positive(r.laps) &&
            typeof r.name === "string",
        );
      break;
    case "drivers":
      valid =
        Array.isArray(data) &&
        list.every(
          (d: Driver) =>
            positive(d.driver_number) &&
            Array.isArray(d.eligible_laps) &&
            d.eligible_laps.every(positive),
        );
      break;
    case "replay":
      valid =
        list.length > 0 &&
        list.every(
          (c: Car) =>
            positive(c.number) &&
            (c.visits === undefined ||
              (Array.isArray(c.visits) &&
                c.visits.every(
                  (v, i, a) =>
                    Number.isSafeInteger(v.entry) &&
                    v.entry >= 0 &&
                    Number.isSafeInteger(v.end) &&
                    v.end > v.entry &&
                    Number.isSafeInteger(v.hold) &&
                    v.hold >= 0 &&
                    v.hold < v.end - v.entry &&
                    (v.arrival === undefined ||
                      (Number.isSafeInteger(v.arrival) &&
                        v.arrival > v.entry &&
                        v.arrival + v.hold < v.end)) &&
                    (!i || a[i - 1].end <= v.entry),
                ))) &&
            Array.isArray(c.laps) &&
            c.laps.length > 0 &&
            c.laps.every(
              (l, i, a) =>
                positive(l.lap) &&
                Number.isInteger(l.start_ms) &&
                l.start_ms >= 0 &&
                positive(l.end_ms) &&
                l.end_ms > l.start_ms &&
                typeof l.compound === "string" &&
                (!i || (a[i - 1].end_ms <= l.start_ms && a[i - 1].lap < l.lap)),
            ),
        );
      break;
    case "strategy": {
      const p = data as Plan;
      valid =
        positive(p.feasible_plans) &&
        Number.isFinite(p.pit_cost_s) &&
        Array.isArray(p.stints) &&
        p.stints.length > 0 &&
        p.stints.every(
          (s, i, a) =>
            typeof s.compound === "string" &&
            positive(s.end_lap) &&
            (!i || a[i - 1].end_lap < s.end_lap),
        ) &&
        p.next_stop_lap === (p.stints.length > 1 ? p.stints[0].end_lap : null);
      break;
    }
    case "predict": {
      const f = data as Forecast;
      valid =
        [f.delta_s, f.current_s, f.predicted_s].every(Number.isFinite) &&
        positive(f.target_lap) &&
        Array.isArray(f.history) &&
        f.history.length > 0 &&
        f.history.every((r) => positive(r.lap) && Number.isFinite(r.seconds)) &&
        f.history.at(-1)?.lap === f.target_lap - 5;
      break;
    }
    case "duel-grid":
      valid =
        list.length >= 2 &&
        list.every(
          (d) =>
            positive(d.number) &&
            typeof d.name === "string" &&
            typeof d.team === "string" &&
            typeof d.code === "string" &&
            positive(d.age) &&
            positive(d.lap) &&
            typeof d.compound === "string",
        ) &&
        new Set(list.map((d) => d.number)).size === list.length;
      break;
    case "simulate": {
      const d = data as Simulation;
      valid =
        Array.isArray(d.outcomes) &&
        d.outcomes.length === 4 &&
        d.outcomes.every(
          (o) => Number.isFinite(o.ahead_pct) && positive(o.box_lap),
        ) &&
        d.outcomes.some((o) => o.box_lap === d.recommended_lap);
      break;
    }
    case "outline":
      valid =
        Array.isArray((data as Outline).points) &&
        (data as Outline).points.length >= 90 &&
        (data as Outline).points.every(
          (p) => p.length === 2 && p.every(Number.isFinite),
        );
      break;
    case "backtest": {
      if (path.includes("session_key=")) {
        const d = data as Report;
        valid =
          positive(d.laps) &&
          Array.isArray(d.calls) &&
          d.n >= 0 &&
          positive(d.rolling_n) &&
          Number.isFinite(d.rolling) &&
          (!d.n || (Number.isFinite(d.model) && Number.isFinite(d.repeat)));
        break;
      }
      const b = data as Scores;
      valid =
        Array.isArray(b.pace_and_strategy) &&
        b.pace_and_strategy.length > 0 &&
        b.pace_and_strategy.every(
          (r) =>
            typeof r.race === "string" &&
            Number.isFinite(r.model_mae) &&
            Number.isFinite(r.repeat_mae),
        ) &&
        Array.isArray(b.tyre_limits) &&
        b.tyre_limits.some((r) => r.race === "Held out") &&
        b.tyre_limits.every(
          (r) =>
            typeof r.method === "string" &&
            Number.isFinite(r.f1) &&
            Number.isFinite(r.agreement),
        );
      break;
    }
    case "telemetry":
      return; // Validated against the expected session by validateTelemetry.
  }
  if (!valid)
    throw new Error("Incomplete " + key + " data. Check the local race cache.");
}

export type Outline = {
  points: [number, number][];
  driver: number;
  lap: number;
};
export type Report = {
  laps: number;
  n: number;
  model: number | null;
  repeat: number | null;
  rolling: number;
  rolling_n: number;
  stops: number | null;
  calls: {
    checkpoint: number;
    driver: number;
    lap: number;
    box: number | null;
    predicted: boolean;
    actual: boolean;
  }[];
};
