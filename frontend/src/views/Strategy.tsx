import { ArchivedStrategy } from "./Weekend";
import { Load } from "../components/Load";
import { useState, type ReactNode } from "react";
import { Pace } from "./Pace";
import { ArrowRight, ChevronDown, Layers, Radio } from "lucide-react";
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
                  <span>
                    {race.name} / {race.year}
                  </span>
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

export function Strategy({ race }: { race: Race }) {
  const [number, setNumber] = useState(1);
  const [selected, setLap] = useState(0);
  const [timing, setTiming] = useState(!race.strategy_model);
  const session = race.session_key;
  if (timing)
    return (
      <>
        <ArchivedStrategy race={race} />
        {race.strategy_model && (
          <button onClick={() => setTiming(false)}>
            Return to checkpoint analysis
          </button>
        )}
      </>
    );
  return (
    <div className="controls">
      <button className="timing-switch" onClick={() => setTiming(true)}>
        Explore every lap
      </button>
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
