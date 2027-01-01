import { Load } from "../components/Load";
import { Gauge, Flag } from "lucide-react";
import { api, type Scores, type Race, type Report } from "../services/api";
function Historical({ race, report: r }: { race: Race; report: Report }) {
  const hits = r.calls.filter((c) => c.predicted === c.actual).length;
  const seconds = (v: number | null) =>
    v === null ? "—" : v.toFixed(3) + " s";
  return (
    <div className="grid benchmark archive-score">
      <section>
        <h2>
          <Gauge />
          {race.name} · {race.year}
        </h2>
        <p>Five-lap forecast · Mean absolute error</p>
        <table>
          <thead>
            <tr>
              <th>Method</th>
              <th>Samples</th>
              <th>Error</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>XGBoost</td>
              <td>{r.n}</td>
              <td>{seconds(r.model)}</td>
            </tr>
            <tr>
              <td>Repeat lap</td>
              <td>{r.n}</td>
              <td>{seconds(r.repeat)}</td>
            </tr>
          </tbody>
        </table>
        <p>
          {r.n
            ? "Same-set dry laps with clear running. Lower error is better."
            : "No eligible dry windows. XGBoost was not scored."}
        </p>
        <small>Separate all-weather baseline</small>
        <h2>{seconds(r.rolling)}</h2>
        <p>
          Median of the last three laps across {r.rolling_n} same-stint windows.
          Includes wet sessions where available.
        </p>
        <small>
          Retrospective replay · Frozen 2024 model · Includes training races and
          earlier seasons. Recorded race distance is known.
        </small>
      </section>
      <section>
        <h2>
          <Flag />
          Pit within three laps
        </h2>
        {r.calls.length ? (
          <>
            <p>
              {hits} of {r.calls.length} calls matched the observed decision ·{" "}
              {((100 * hits) / r.calls.length).toFixed(0)}% agreement
            </p>
            <table>
              <thead>
                <tr>
                  <th>Lap</th>
                  <th>Car</th>
                  <th>Model</th>
                  <th>Observed</th>
                </tr>
              </thead>
              <tbody>
                {r.calls.map((c) => (
                  <tr key={c.checkpoint}>
                    <td>{c.lap}</td>
                    <td>#{c.driver}</td>
                    <td>{c.predicted ? "Box" : "Stay"}</td>
                    <td>{c.actual ? "Box" : "Stay"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p>
              One eligible driver sampled every four leader laps with 22 s
              assumed pit loss. Agreement measures how often the model matched
              the team.
            </p>
          </>
        ) : (
          <p>
            {r.stops
              ? "No eligible dry pit decisions at the sampled laps."
              : "OpenF1 pit times unavailable for this race."}
          </p>
        )}
        <small>
          {r.stops ? r.stops + " recorded pit events" : "No pit history"}
        </small>
      </section>
    </div>
  );
}
export function Backtests({ race }: { race: Race }) {
  return (
    <>
      <Load
        get={(s) => api<Report>("backtest?session_key=" + race.session_key, s)}
      >
        {(r) => <Historical race={race} report={r} />}
      </Load>
      <details className="legacy">
        <summary>Original 2024 validation benchmarks</summary>
        <Benchmarks />
      </details>
    </>
  );
}

function Benchmarks() {
  return (
    <Load get={(s) => api<Scores>("backtest", s)}>
      {(data) => (
        <div className="grid benchmark">
          <section>
            <h2>
              <Gauge />
              Five-lap forecast error
            </h2>
            <p>Mean absolute error in seconds · Lower is better</p>
            <table>
              <thead>
                <tr>
                  <th>Race</th>
                  <th>Repeat lap</th>
                  <th>XGBoost</th>
                </tr>
              </thead>
              <tbody>
                {data.pace_and_strategy.map((r) => (
                  <tr key={r.race}>
                    <td>{r.race}</td>
                    <td>{r.repeat_mae.toFixed(3)}</td>
                    <td>{r.model_mae.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <small>“New races” combines Hungary and Monza.</small>
          </section>
          <section>
            <h2>
              <Flag />
              Pit calls
            </h2>
            <p>Baku and Singapore · Higher F1 is better</p>
            <table>
              <thead>
                <tr>
                  <th>Limits</th>
                  <th>F1 score</th>
                  <th>Agreement</th>
                </tr>
              </thead>
              <tbody>
                {data.tyre_limits
                  .filter((r) => r.race === "Held out")
                  .map((r) => (
                    <tr key={r.method}>
                      <td>{r.method}</td>
                      <td>{r.f1.toFixed(3)}</td>
                      <td>{(100 * r.agreement).toFixed(1)}%</td>
                    </tr>
                  ))}
              </tbody>
            </table>
            <small>
              Agreement measures how often the model matched the team’s
              decision.
            </small>
          </section>
        </div>
      )}
    </Load>
  );
}
