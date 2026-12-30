import { Load } from "../components/Load";
import { useState } from "react";
import { Timer } from "lucide-react";
import { api, type Simulation } from "../services/api";
export function Duel() {
  const [gap, setGap] = useState(1800);
  const [run, setRun] = useState(1800);
  const [trial, setTrial] = useState(0);
  return (
    <section className="duel">
      <h2>
        <Timer />
        Bahrain · Norris vs Verstappen
      </h2>
      <p>
        Which pit lap gives Norris the best chance of leading this duel after
        lap 30?
      </p>
      <label>
        Starting gap · {(gap / 1000).toFixed(1)}s behind
        <input
          type="range"
          min="0"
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
      <Load
        key={trial}
        get={(s) =>
          api<Simulation>("simulate", s, {
            gap_ms: run,
            trials: 10000,
            seed: 42,
          })
        }
      >
        {(data) => (
          <>
            <h1>
              Box on lap <em>{data.recommended_lap}</em>
            </h1>
            <p>
              Chance of finishing ahead · {(run / 1000).toFixed(1)}s starting
              gap · Seed 42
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
          </>
        )}
      </Load>
    </section>
  );
}
