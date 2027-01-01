import { Activity } from "lucide-react";
import type { Forecast } from "../services/api";
function clock(s: number) {
  const ms = Math.round(s * 1000);
  return (
    Math.floor(ms / 60000) +
    ":" +
    ((ms % 60000) / 1000).toFixed(3).padStart(6, "0")
  );
}
export function Pace({ f }: { f: Forecast }) {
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
    <section className="pace">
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
