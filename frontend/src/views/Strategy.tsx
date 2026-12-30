import { Load } from "../components/Load";
import { useState, type ReactNode } from "react";
import { Activity, ArrowRight, ChevronDown, Layers, Radio } from "lucide-react";
import car from "../assets/car.svg";
import {
  api,
  type Race,
  type Driver,
  type Point,
  type Forecast,
  type Plan,
} from "../services/api";
function Select({
  label,
  value,
  change,
  children,
}: {
  label: string;
  value: number;
  change: (n: number) => void;
  children: ReactNode;
}) {
  return (
    <label>
      {label}
      <select value={value} onChange={(e) => change(Number(e.target.value))}>
        {children}
      </select>
      <ChevronDown size={16} />
    </label>
  );
}
function tyre(name: string) {
  return (
    <span className={"tyre " + name} title={name}>
      {name[0]}
    </span>
  );
}
function clock(s: number) {
  const ms = Math.round(s * 1000);
  return (
    Math.floor(ms / 60000) +
    ":" +
    ((ms % 60000) / 1000).toFixed(3).padStart(6, "0")
  );
}
function Pace({ f }: { f: Forecast }) {
  const values = [...f.history.map((r) => r.seconds), f.predicted_s];
  const low = Math.min(...values),
    high = Math.max(...values);
  const first = f.history[0].lap;
  const x = (lap: number) =>
    12 + (406 * (lap - first)) / (f.target_lap - first);
  const y = (s: number) => 101 - (82 * (s - low)) / Math.max(high - low, 0.001);
  const line = f.history
    .map(
      (r, i) =>
        (i && f.history[i - 1].lap + 1 === r.lap ? "L" : "M") +
        x(r.lap) +
        "," +
        y(r.seconds),
    )
    .join(" ");
  const end = x(f.target_lap - 5);
  return (
    <section>
      <h2>
        <Activity />
        Lap pace
      </h2>
      <div className="spread">
        <div>
          Current<strong>{clock(f.current_s)}</strong>
        </div>
        <div>
          Lap {f.target_lap} forecast<strong>{clock(f.predicted_s)}</strong>
        </div>
        <div>
          Change
          <strong className="accent">
            {f.delta_s > 0 ? "+" : ""}
            {f.delta_s.toFixed(3)}s
          </strong>
        </div>
      </div>
      <svg
        viewBox="0 0 430 134"
        role="img"
        aria-label="Recorded lap times and five-lap forecast in minutes and seconds"
      >
        {[20, 60, 100].map((v) => (
          <path
            key={v}
            d={"M12 " + v + "h406"}
            stroke="#30353d"
            strokeDasharray="4 4"
          />
        ))}
        <path d={line} fill="none" stroke="#dce2ed" strokeWidth="2" />
        {f.history.map((r) => (
          <circle key={r.lap} cx={x(r.lap)} cy={y(r.seconds)} r="4" fill="#fff">
            <title>
              Lap {r.lap} · {clock(r.seconds)}
            </title>
          </circle>
        ))}
        <line
          x1={end}
          y1={y(f.current_s)}
          x2="418"
          y2={y(f.predicted_s)}
          stroke="tomato"
          strokeWidth="2"
          strokeDasharray="6 4"
        />
        <circle cx="418" cy={y(f.predicted_s)} r="5" fill="tomato" />
        {[...new Set([first, f.target_lap - 5, f.target_lap])].map((l) => (
          <text
            key={l}
            x={x(l)}
            y="129"
            textAnchor="middle"
            fill="#abb2c0"
            fontSize="11"
          >
            L{l}
          </text>
        ))}
      </svg>
      <small>
        ● Recorded laps　 <span className="accent">● Forecast</span> · Same set,
        clear running
      </small>
    </section>
  );
}

function Result({ point, race }: { point: Point; race: Race }) {
  const lap = point.lap_number;
  return (
    <Load
      get={(s) =>
        Promise.all([
          api<Forecast>("predict", s, point),
          api<Plan>("strategy", s, point).catch((e: Error) => e),
        ])
      }
    >
      {([f, plan]) => {
        if (plan instanceof Error)
          return (
            <div className="grid">
              <section role="alert">
                <h2>Plan unavailable</h2>
                {plan.message}
              </section>
              <Pace f={f} />
            </div>
          );
        const stop = plan.next_stop_lap;
        return (
          <>
            <section className="hero">
              <div className="drawing" aria-hidden="true">
                <div className="drawingHead">
                  <span>{race.name} / 2024</span>
                  <span>
                    CAR {String(point.driver_number).padStart(2, "0")}
                  </span>
                </div>
                <img src={car} alt="" />
                <div className="ruler" />
              </div>
              <div className="eyebrow">
                <Radio size={16} /> Strategy call · Lap {lap}
              </div>
              <h1>
                {stop ? (
                  <>
                    Box on lap <em>{stop}</em>
                  </>
                ) : (
                  <>
                    Stay <em>out</em>
                  </>
                )}
              </h1>
              <div className="compounds">
                {plan.stints.map(({ compound, end_lap }, i) => (
                  <span key={end_lap}>
                    {i > 0 && <ArrowRight size={17} />}
                    {tyre(compound)} {compound.toLowerCase()}
                  </span>
                ))}
              </div>
              <small>
                {stop
                  ? (stop - lap === 1 ? "1 lap" : stop - lap + " laps") +
                    " to pit entry"
                  : "Run to the finish"}{" "}
                · {plan.feasible_plans.toLocaleString()} feasible{" "}
                {plan.feasible_plans === 1 ? "plan" : "plans"}
              </small>
            </section>
            <div className="grid">
              <section>
                <h2>
                  <Layers />
                  Tyre strategy{" "}
                  <small>
                    Lap {lap} / {race.laps}
                  </small>
                </h2>
                <div className="track">
                  {plan.stints.map(({ compound, end_lap }, i) => {
                    const start = plan.stints[i - 1]?.end_lap ?? lap;
                    return (
                      <div
                        className={compound}
                        key={end_lap}
                        style={{ flex: end_lap - start }}
                      >
                        {end_lap - start}L
                      </div>
                    );
                  })}
                </div>
                <div className="ends">
                  <span>Now · L{lap}</span>
                  <span>Finish · L{race.laps}</span>
                </div>
                {plan.stints.map(({ compound, end_lap }, i) => (
                  <div className="row" key={end_lap}>
                    {tyre(compound)} {compound.toLowerCase()}
                    <small>
                      L{(plan.stints[i - 1]?.end_lap ?? lap) + 1} – L{end_lap}
                    </small>
                    <b>
                      {i === plan.stints.length - 1
                        ? "Finish"
                        : "Pit L" + end_lap}
                    </b>
                  </div>
                ))}
                <small>
                  Assumed pit loss · {plan.pit_cost_s.toFixed(1)}s per stop
                </small>
              </section>
              <Pace f={f} />
            </div>
          </>
        );
      }}
    </Load>
  );
}

export function Strategy({ races }: { races: Race[] }) {
  const [session, setSession] = useState(races[0].session_key);
  const [number, setNumber] = useState(1);
  const [selected, setLap] = useState(0);
  const race = races.find((r) => r.session_key === session)!;
  const chooser = (
    <Select
      label="Grand Prix"
      value={session}
      change={(n) => {
        setSession(n);
        setLap(0);
      }}
    >
      {races.map((r) => (
        <option key={r.session_key} value={r.session_key}>
          {r.name} · 2024
        </option>
      ))}
    </Select>
  );
  return (
    <div className="controls">
      {chooser}
      <Load
        key={session}
        get={(s) => api<Driver[]>("drivers?session_key=" + session, s)}
      >
        {(all) => {
          const drivers = all.filter((d) => d.eligible_laps.length);
          if (!drivers.length)
            return (
              <div className="notice" role="status">
                No eligible drivers. Choose another race.
              </div>
            );
          const driver =
            drivers.find((d) => d.driver_number === number) ?? drivers[0];
          const lap = driver.eligible_laps.includes(selected)
            ? selected
            : driver.eligible_laps[0];
          const point = {
            session_key: session,
            driver_number: driver.driver_number,
            lap_number: lap,
          };
          return (
            <>
              <Select
                label="Driver"
                value={driver.driver_number}
                change={setNumber}
              >
                {drivers.map((d) => (
                  <option key={d.driver_number} value={d.driver_number}>
                    Car #{d.driver_number}
                  </option>
                ))}
              </Select>
              <Select label="Checkpoint" value={lap} change={setLap}>
                {driver.eligible_laps.map((n) => (
                  <option key={n} value={n}>
                    Lap {n} of {race.laps}
                  </option>
                ))}
              </Select>
              <div className="response">
                <Result key={JSON.stringify(point)} point={point} race={race} />
              </div>
            </>
          );
        }}
      </Load>
    </div>
  );
}
