import { useEffect, useState } from "react";
import "../styles/weekend.css";
import { LiveStrategy, type Call } from "./LiveStrategy";

type Car = {
  number: number;
  name: string;
  lap: number;
  position: number | null;
  gap: number | string | null;
  last: number | null;
  compound: string | null;
  age: number | null;
  stops: number;
  delta: number | null;
};
type Timing = {
  session?: number;
  race?: boolean;
  advice?: Call;
  control?: string;
  state: "live" | "demo" | "offline" | "connecting" | "stale" | "waiting";
  notice?: string;
  title?: string;
  clock?: number;
  cars?: Car[];
  temperature?: number | null;
  rain?: number | null;
  events?: { time: string; message: string; flag?: string }[];
};

function lap(seconds: number | null) {
  if (seconds == null) return "—";
  const ms = Math.round(seconds * 1000);
  return (
    Math.floor(ms / 60000) +
    ":" +
    ((ms % 60000) / 1000).toFixed(3).padStart(6, "0")
  );
}
function gap(c: Car) {
  if (c.position === 1) return 0;
  return typeof c.gap === "number" ? c.gap : null;
}
function utc(ms: number) {
  return new Date(ms).toISOString().slice(11, 19);
}
function Monitor({ demo }: { demo: boolean }) {
  const [feed, setFeed] = useState<Timing>({ state: "connecting" });
  const [focus, select] = useState<number>();
  const [loss, setLoss] = useState(22);
  const [scenario, setScenario] = useState("AUTO");
  const [distance, setDistance] = useState<{
    session?: number;
    value: string;
  }>();
  const finish = demo
    ? 71
    : distance &&
        distance.session === feed.session &&
        /^(?:[5-9]|[1-9][0-9]|100)$/.test(distance.value)
      ? Number(distance.value)
      : null;
  const params = new URLSearchParams({
    demo: String(demo),
    loss: String(loss),
    scenario,
  });
  if (focus) params.set("driver", String(focus));
  if (!demo && finish && feed.session) {
    params.set("finish", String(finish));
    params.set("session", String(feed.session));
  }
  const query = params.toString();
  useEffect(() => {
    const control = new AbortController();
    let timer: number;
    let stale: number;
    async function poll() {
      const abort = new AbortController();
      const stop = () => abort.abort();
      control.signal.addEventListener("abort", stop);
      const timeout = window.setTimeout(stop, 8000);
      try {
        const r = await fetch("/api/weekend?" + query, {
          signal: abort.signal,
          cache: "no-store",
        });
        if (!r.ok) throw Error();
        const data: Timing = await r.json();
        if (
          ![
            "live",
            "demo",
            "offline",
            "connecting",
            "waiting",
            "stale",
          ].includes(data.state) ||
          (data.cars && !Array.isArray(data.cars))
        )
          throw Error();
        if (control.signal.aborted) return;
        setFeed(data);
        clearTimeout(stale);
        stale = window.setTimeout(
          () =>
            setFeed((old) => ({
              ...old,
              state: "stale",
              notice: "Updates paused. Check your connection.",
            })),
          22000,
        );
      } catch {
        if (!control.signal.aborted)
          setFeed((old) => ({
            ...old,
            state: "stale",
            notice: "Dashboard disconnected. Retrying…",
          }));
      } finally {
        clearTimeout(timeout);
        control.signal.removeEventListener("abort", stop);
        if (!control.signal.aborted)
          timer = window.setTimeout(poll, demo ? 2500 : 5000);
      }
    }
    timer = window.setTimeout(poll, 180);
    return () => {
      control.abort();
      clearTimeout(timer);
      clearTimeout(stale);
    };
  }, [demo, query]);
  const cars = feed.cars ?? [];
  const driver = cars.find((c) => c.number === focus) ?? cars[0];
  const active = feed.state === "demo" || feed.state === "live";
  const call =
    active &&
    feed.advice &&
    feed.advice.driver === driver?.number &&
    feed.advice.finish === finish &&
    feed.advice.loss === loss &&
    feed.advice.scenario === scenario
      ? feed.advice
      : undefined;
  const nextLoss = call?.next_loss ?? loss;
  const behind = driver && gap(driver);
  const rivals =
    driver && behind != null && (feed.state === "live" || feed.state === "demo")
      ? cars.filter(
          (c) =>
            c.number !== driver.number &&
            gap(c) != null &&
            gap(c)! > behind &&
            gap(c)! < behind + nextLoss,
        )
      : null;
  return (
    <>
      <div className="wk-top">
        <div>
          <span className={"wk-tag " + feed.state}>
            {feed.state === "demo" ? "RECORDED · 6×" : feed.state}
          </span>
          <h2>{feed.title ?? "Race timing"}</h2>
        </div>
        {feed.clock && (
          <div className="wk-clock">
            {utc(feed.clock * 1000)} UTC
            <small>
              Track {feed.temperature ?? "—"} °C ·{" "}
              {feed.rain == null ? "Rain unknown" : feed.rain ? "Rain" : "Dry"}
            </small>
          </div>
        )}
      </div>
      {feed.notice && (
        <p className="wk-note" role="status">
          {feed.notice}
        </p>
      )}
      {driver && active && feed.race && (
        <div className="ml-panel">
          <div className="ml-tools">
            <h2>
              Strategy · {driver.name} / L{driver.lap}
            </h2>
            {!demo && (
              <label>
                Scheduled laps
                <input
                  type="number"
                  min="5"
                  max="100"
                  placeholder="Laps"
                  value={
                    distance?.session === feed.session
                      ? (distance?.value ?? "")
                      : ""
                  }
                  onChange={(e) =>
                    setDistance({
                      session: feed.session,
                      value: e.target.value,
                    })
                  }
                />
              </label>
            )}
            <label>
              Pit scenario
              <select
                value={scenario}
                onChange={(e) => setScenario(e.target.value)}
              >
                <option value="AUTO">Auto · {feed.control}</option>
                <option value="SC">Safety car</option>
                <option value="VSC">Virtual safety car</option>
              </select>
            </label>
          </div>
          <LiveStrategy call={call} name={driver.name} format={lap} />
        </div>
      )}
      {driver && (
        <div className="wk-layout">
          <div className="wk-board">
            <h2>
              Timing tower{" "}
              <small>{demo ? "Recorded positions" : "Latest positions"}</small>
            </h2>
            <table>
              <thead>
                <tr>
                  <th>Pos</th>
                  <th>Driver</th>
                  <th>Lap</th>
                  <th>Gap</th>
                  <th>Last lap</th>
                  <th>Tyre / age</th>
                  <th>Stops</th>
                </tr>
              </thead>
              <tbody>
                {cars.map((c) => (
                  <tr
                    key={c.number}
                    className={driver.number === c.number ? "selected" : ""}
                    onClick={() => select(c.number)}
                  >
                    <td>{c.position ?? "—"}</td>
                    <td>
                      <button
                        onClick={() => select(c.number)}
                        aria-pressed={driver.number === c.number}
                      >
                        {c.name}
                      </button>
                    </td>
                    <td>{c.lap || "—"}</td>
                    <td>
                      {c.position === 1
                        ? "LEADER"
                        : typeof c.gap === "number"
                          ? "+" + c.gap.toFixed(2)
                          : (c.gap ?? "—")}
                    </td>
                    <td>{lap(c.last)}</td>
                    <td>
                      <b data-compound={c.compound}>{c.compound?.[0] ?? "—"}</b>{" "}
                      {c.age ?? "—"}
                    </td>
                    <td>{c.stops}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <aside>
            <div>
              <small>DRIVER FOCUS</small>
              <h2>
                {driver.name} · {driver.compound ?? "No tyre data"}
              </h2>
              <strong>
                {driver.delta == null
                  ? "Collecting laps"
                  : (driver.delta > 0 ? "+" : "") +
                    driver.delta.toFixed(3) +
                    " s"}
              </strong>
              <p>
                Median of the last three laps vs the previous three on this
                stint. Excludes pit laps. Traffic and flags affect pace.
              </p>
              <label>
                Assumed pit loss · {loss} s
                <input
                  aria-label="Assumed pit loss"
                  type="range"
                  min="5"
                  max="40"
                  value={loss}
                  onChange={(e) => setLoss(Number(e.target.value))}
                />
              </label>
              <p>
                {rivals === null
                  ? "Fresh numeric gaps needed."
                  : rivals.length
                    ? "Cars inside the pit window: " +
                      rivals.map((c) => c.name).join(", ")
                    : "No measured rivals in this window."}
              </p>
              <small>
                Static gap comparison only. Excludes missing and lapped gaps.
              </small>
            </div>
            <div>
              <h2>Race control</h2>
              {feed.events?.length ? (
                feed.events.map((e, i) => (
                  <p key={i}>
                    <time>{utc(Date.parse(e.time))}</time> {e.message}
                  </p>
                ))
              ) : (
                <p>Waiting for messages.</p>
              )}
            </div>
          </aside>
        </div>
      )}
      <p className="wk-caption">
        {demo
          ? "Historical Austria timing · Recorded positions at six times race speed."
          : "OpenF1 timing · Polling every 15 seconds plus provider delay. Tyres reflect the last completed lap."}
      </p>
    </>
  );
}
export function Weekend() {
  const [demo, setDemo] = useState(location.hash === "#weekend-demo");
  return (
    <section className="weekend">
      <div className="wk-options">
        <button aria-pressed={!demo} onClick={() => setDemo(false)}>
          Live timing
        </button>
        <button aria-pressed={demo} onClick={() => setDemo(true)}>
          Try Austria 2024
        </button>
      </div>
      <Monitor key={String(demo)} demo={demo} />
    </section>
  );
}
