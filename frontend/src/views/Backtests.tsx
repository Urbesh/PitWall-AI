import { Load } from "../components/Load";
import { Gauge, Flag } from "lucide-react";
import { api, type Scores } from "../services/api";
export function Backtests() {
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
