import "./live-strategy.css";

export type Call = {
  driver: number;
  finish: number | null;
  scenario: string;
  loss: number;
  reason?: string;
  flag?: string;
  mode?: string;
  next_loss: number;
  lap: number;
  pace?: number;
  target?: number;
  band?: number[];
  change?: number;
  plan?: {
    box: number | null;
    window: [number, number] | null;
    feasible: number;
    stints: [string, number][];
    stability?: number;
    trials?: number;
  };
  duel?: { rival: string; gap: number; undercut: number; overcut: number };
};

function margin(seconds: number) {
  return (
    Math.abs(seconds).toFixed(2) +
    " s " +
    (seconds < 0 ? "ahead" : seconds === 0 ? "level" : "behind")
  );
}

export function LiveStrategy({
  call,
  name,
  format,
}: {
  call?: Call;
  name: string;
  format: (seconds: number) => string;
}) {
  if (!call || call.reason)
    return (
      <p role="status" className="ml-message">
        {call?.reason ?? "Updating strategy…"}
      </p>
    );
  const { plan, duel, pace, change, band } = call;
  const window = plan?.window;
  return (
    <>
      <div className="ml-cells">
        <div>
          <small>
            {name} /{" "}
            {pace == null ? "Pace model" : "Lap " + call.target + " · XGBoost"}
          </small>
          <strong>{pace == null ? "Paused" : format(pace)}</strong>
          {pace != null && band && change != null ? (
            <p>
              {change >= 0 ? "+" : ""}
              {change.toFixed(3)} s vs lap {call.lap} · Same set
              <br />
              Historical error range {format(band[0])} – {format(band[1])}
            </p>
          ) : (
            <p>Neutralised track. Tyre assumptions only.</p>
          )}
        </div>
        <div>
          <small>
            {call.mode === "CLEAR"
              ? "Green running"
              : call.mode + " · Next stop scenario"}
          </small>
          <strong className="ml-box">
            {!plan
              ? "No feasible plan"
              : plan.box
                ? "Box L" + plan.box
                : "Stay out"}
          </strong>
          {plan ? (
            <p>
              {window ? "Window L" + window.join("–") + " · " : ""}
              {plan.stints.map(([tyre, end]) => tyre + " " + end).join(" → ")}
            </p>
          ) : (
            <p>Tyre-life or stint limits rule out the available plans.</p>
          )}
        </div>
        <div>
          <small>
            {plan?.stability != null ? "Plan stability" : "Pit loss"}
          </small>
          {plan?.stability != null ? (
            <>
              <strong>{plan.stability}%</strong>
              <div className="ml-meter">
                <div style={{ width: plan.stability + "%" }} />
              </div>
              <p>
                Same {window ? "window" : "no-stop call"} in {plan.trials}{" "}
                scenarios · {plan.feasible.toLocaleString()} plans
              </p>
            </>
          ) : (
            <>
              <strong>{call.next_loss.toFixed(1)} s</strong>
              <p>If stopping next lap</p>
            </>
          )}
        </div>
      </div>
      {duel && (
        <div className="ml-duel">
          <span>
            vs {duel.rival} · {duel.gap.toFixed(2)} s behind
          </span>
          <span>
            Undercut <b>{margin(duel.undercut)}</b>
          </span>
          <span>
            Overcut <b>{margin(duel.overcut)}</b>
          </span>
        </div>
      )}
      <details>
        <summary>
          Assumptions · {call.next_loss.toFixed(1)} s pit loss next lap
        </summary>
        <p>
          The 2024 dry-race model forecasts pace change over five green laps.
          The range adds the 10th and 90th percentiles of historical errors for
          this tyre. Traffic and fuel also affect pace.
        </p>
        <p>
          Plans use one spare per compound, fixed wear limits and up to two
          stops. The window includes adjacent stop laps within 0.5 s of the
          fastest plan. Stability measures agreement under simulated
          uncertainty, not the chance of winning.
        </p>
        <p>
          SC and VSC scenarios assume 60% and 70% of normal pit loss
          respectively on the next lap only. Later stops cost {call.loss} s. The
          comparison swaps who pits first over the next two laps with fresh
          mediums, equal pit loss and no warm-up or traffic penalty.
        </p>
      </details>
    </>
  );
}
