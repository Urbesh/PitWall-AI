import { Load } from "../components/Load";
import { useState } from "react";
import { Timer } from "lucide-react";
import {
  api,
  type Simulation,
  type DuelDriver,
  type Race,
} from "../services/api";

// Recorded from /simulate with the default pair (4 vs 1), gap 1800 ms,
// seed 42, 10,000 trials at session 9550. Tours consume no simulation quota.
const sample: Simulation = {
  recommended_lap: 59,
  outcomes: [
    {
      box_lap: 59,
      ahead_pct: 30.349999999999998,
      mean_gap_s: 1.2590199999999991,
      mc_se_pp: 0.45976923559542343,
    },
    {
      box_lap: 60,
      ahead_pct: 23.94,
      mean_gap_s: 1.760018300000001,
      mc_se_pp: 0.42671728345592,
    },
    {
      box_lap: 61,
      ahead_pct: 16.520000000000003,
      mean_gap_s: 2.461222599999996,
      mc_se_pp: 0.37136095648304224,
    },
    {
      box_lap: 62,
      ahead_pct: 9.790000000000001,
      mean_gap_s: 3.36261729999999,
      mc_se_pp: 0.29717939026789864,
    },
  ],
};
export function Duel({
  race,
  preview = false,
}: {
  race: Race;
  preview?: boolean;
}) {
  return (
    <section className="duel">
      <Load
        get={(s) =>
          api<DuelDriver[]>("simulate?session_key=" + race.session_key, s)
        }
      >
        {(grid) => <Match grid={grid} race={race} preview={preview} />}
      </Load>
    </section>
  );
}

function Match({
  grid,
  race,
  preview,
}: {
  grid: DuelDriver[];
  race: Race;
  preview: boolean;
}) {
  const lap = grid[0].lap;
  const preferred = [4, 1, ...grid.map((d) => d.number)].filter(
    (id, i, ids) => ids.indexOf(id) === i && grid.some((d) => d.number === id),
  );
  const [pair, setPair] = useState(preferred.slice(0, 2));
  const [focus, setFocus] = useState(0);
  const [gap, setGap] = useState(1800);
  const [run, setRun] = useState(1800);
  const [trial, setTrial] = useState(0);
  const drivers = pair.map((id) => grid.find((d) => d.number === id)!);
  const a = drivers[focus],
    b = drivers[1 - focus];
  const format = (ms: number) =>
    ms === 0
      ? "level"
      : (Math.abs(ms) / 1000).toFixed(1) + "s " + (ms > 0 ? "behind" : "ahead");
  function refocus(i: number) {
    if (i === focus) return;
    setFocus(i);
    setGap(-gap);
    setRun(-gap);
  }
  return (
    <>
      <div className="duel-controls">
        <h2>
          <Timer /> {race.name} · Lap {lap}
        </h2>
        {drivers.map((driver, i) => (
          <label key={i}>
            Driver {i === 0 ? "A" : "B"}
            <select
              aria-label={i === 0 ? "Driver A" : "Driver B"}
              value={driver.number}
              onChange={(e) => {
                const id = Number(e.target.value);
                if (id !== pair[1 - i]) {
                  setPair(pair.map((v, j) => (i === j ? id : v)));
                  setRun(gap);
                }
              }}
            >
              {grid.map((d) => (
                <option
                  key={d.number}
                  value={d.number}
                  disabled={d.number === pair[1 - i]}
                >
                  #{d.number} · {d.name}
                </option>
              ))}
            </select>
            <small>
              {driver.team} · {driver.compound} · {driver.age} laps
            </small>
          </label>
        ))}
        <div role="group" aria-label="Driver in focus">
          Driver in focus
          <div className="focus-toggle">
            {drivers.map((d, i) => (
              <button
                key={i}
                aria-pressed={i === focus}
                onClick={() => refocus(i)}
              >
                {d.code}
              </button>
            ))}
          </div>
        </div>
        <label>
          Starting gap · {a.code} {format(gap)}
          <input
            aria-label="Starting gap"
            type="range"
            min="-5000"
            max="5000"
            step="100"
            value={gap}
            onChange={(e) => setGap(+e.target.value)}
          />
        </label>
        <button
          onClick={() => {
            setRun(gap);
            setTrial((t) => t + 1);
          }}
        >
          Simulate 10,000 trials
        </button>
      </div>
      <div className="duel-results" aria-live="polite">
        <small>
          {a.code} vs {b.code} · End of lap {lap + 5}
        </small>
        <Load
          key={[a.number, b.number, trial, run].join(":")}
          get={(s) =>
            preview
              ? Promise.resolve(sample)
              : api<Simulation>("simulate", s, {
                  session_key: race.session_key,
                  focus: a.number,
                  opponent: b.number,
                  gap_ms: run,
                  trials: 10000,
                  seed: 42,
                })
          }
        >
          {(data) => (
            <>
              <h1>
                {a.code} · Box on lap <em>{data.recommended_lap}</em>
              </h1>
              <p>
                Chance of {a.name} leading {b.name} after lap {lap + 5} ·{" "}
                {(Math.abs(run) / 1000).toFixed(1)}s starting gap{" "}
                {run === 0 ? "" : run > 0 ? "behind" : "ahead"}
              </p>
              {data.outcomes.map((o) => (
                <div
                  className={
                    o.box_lap === data.recommended_lap ? "row winner" : "row"
                  }
                  key={o.box_lap}
                >
                  Lap {o.box_lap}
                  <div className="bar">
                    <div style={{ width: o.ahead_pct + "%" }} />
                  </div>
                  {o.ahead_pct.toFixed(2)}%
                </div>
              ))}
              {gap !== run && (
                <p role="status">Simulate to apply the new gap.</p>
              )}
              <p className="duel-foot">
                {race.name} {race.year} · Eligible drivers have four timed laps
                on the same set from lap {lap - 3} to {lap}. Hypothetical stop
                for fresh{" "}
                {a.compound === "INTERMEDIATE" ? "intermediates" : "mediums"} on
                laps {lap + 1}–{lap + 4}. Equal base pit loss and illustrative
                wear rates. {race.pit_data ? "" : "Pit variability is assumed."}
              </p>
            </>
          )}
        </Load>
      </div>
    </>
  );
}
