import { Pace } from "./Pace";
import { Access, ArchivePicker } from "./WeekendAccess";
import { useEffect, useState, useCallback } from "react";
import "../styles/weekend.css";
import { LiveStrategy, type Call } from "./LiveStrategy";

type Car = {
  history?: [number, number, number | null, number | null, number | null][];
  best?: number | null;
  result?: string;
  number: number;
  name: string;
  lap: number;
  position: number | null;
  gap: number | string | null;
  last: number | null;
  compound: string | null;
  age: number | null;
  stops: number | null;
  delta: number | null;
};
type Timing = {
  limit?: number;
  timed?: boolean;
  checkpoint?: number;
  finish?: number;
  session?: number;
  race?: boolean;
  advice?: Call;
  control?: string;
  state:
    | "archive"
    | "live"
    | "demo"
    | "offline"
    | "connecting"
    | "stale"
    | "waiting";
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
function Monitor({
  strategy = false,
  demo,
  archive,
  token,
  expired,
}: {
  strategy?: boolean;
  demo: boolean;
  archive?: number;
  token: string;
  expired: () => void;
}) {
  const [point, seek] = useState<number>();
  const [feed, setFeed] = useState<Timing>({ state: "connecting" });
  const [focus, select] = useState<number>();
  const [loss, setLoss] = useState(22);
  const [scenario, setScenario] = useState("AUTO");
  const [distance, setDistance] = useState<{
    session?: number;
    value: string;
  }>();
  const finish = archive
    ? (feed.finish ?? null)
    : demo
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
  if (archive) {
    params.set("archive", String(archive));
    if (point) params.set("checkpoint", String(point));
  }
  if (!archive && !demo && finish && feed.session) {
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
      const timeout = window.setTimeout(stop, token ? 38000 : 12000);
      let delay = archive ? 0 : demo ? 2500 : token ? 15000 : 5000;
      try {
        const r = await fetch("/api/weekend?" + query, {
          signal: abort.signal,
          cache: "no-store",
          redirect: "error",
          credentials: "omit",
          headers: token ? { Authorization: "Bearer " + token } : undefined,
        });
        if (control.signal.aborted) return;
        if (token && (r.status === 401 || r.status === 403)) {
          delay = 0;
          expired();
          return;
        }
        if (r.status === 429) {
          delay = 60000;
          setFeed({
            state: "stale",
            notice: "Request limit reached. Retrying in one minute.",
          });
          return;
        }
        if (!r.ok) throw Error();
        const data: Timing = await r.json();
        if (
          ![
            "live",
            "demo",
            "archive",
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
        if (archive) return;
        if (token && data.state === "waiting") delay = 60000;
        clearTimeout(stale);
        stale = window.setTimeout(
          () =>
            setFeed((old) => ({
              ...old,
              state: "stale",
              notice: "Updates paused. Check your connection.",
            })),
          delay + (token ? 41000 : 17000),
        );
      } catch {
        if (archive) delay = 10000;
        if (!control.signal.aborted)
          setFeed((old) => ({
            ...old,
            state: "stale",
            notice: "Dashboard disconnected. Retrying…",
          }));
      } finally {
        clearTimeout(timeout);
        control.signal.removeEventListener("abort", stop);
        if (!control.signal.aborted && delay)
          timer = window.setTimeout(poll, delay);
      }
    }
    timer = window.setTimeout(poll, 180);
    return () => {
      control.abort();
      clearTimeout(timer);
      clearTimeout(stale);
    };
  }, [demo, query, archive, token, expired]);
  const cars = feed.cars ?? [];
  const driver = cars.find((c) => c.number === focus) ?? cars[0];
  const active =
    (feed.state === "archive" && (!point || point === feed.checkpoint)) ||
    feed.state === "demo" ||
    feed.state === "live";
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
      {archive && feed.limit && (
        <div className="wk-board wk-access">
          <label>
            {feed.timed ? "Session progress" : "Leader lap"} ·{" "}
            {point ?? feed.checkpoint}
            {feed.timed ? "%" : " / " + feed.limit}
            <input
              type="range"
              aria-label="Archive checkpoint"
              min="1"
              max={feed.limit}
              value={point ?? feed.checkpoint}
              onChange={(e) => seek(+e.target.value)}
            />
          </label>
          {driver && (
            <label>
              Driver in focus
              <select
                aria-label="Driver in focus"
                value={driver.number}
                onChange={(e) => select(+e.target.value)}
              >
                {cars.map((c) => (
                  <option key={c.number} value={c.number}>
                    #{c.number} · {c.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <p>
            {point && point !== feed.checkpoint
              ? "Loading checkpoint…"
              : feed.checkpoint === feed.limit
                ? "Final classification · OpenF1"
                : "Recorded timing · Best observed lap so far"}
            {feed.race
              ? " · Uses recorded race distance. Historical estimates, not out-of-sample scores."
              : " · Strategy forecasts are for Grands Prix only."}
          </p>
        </div>
      )}
      {driver && active && feed.race && (
        <div className="ml-panel">
          <div className="ml-tools">
            <h2>
              Strategy · {driver.name} / L{driver.lap}
            </h2>
            {!demo && !archive && (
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
      {strategy &&
      driver?.history?.length &&
      driver.last &&
      call?.pace &&
      call.target &&
      call.change != null ? (
        <div className="archive-pace">
          <Pace
            f={{
              target_lap: call.target,
              current_s: driver.last,
              predicted_s: call.pace,
              delta_s: call.change,
              compound: driver.compound ?? "UNKNOWN",
              history: driver.history
                .slice(0, 10)
                .reverse()
                .map(([lap, seconds]) => ({ lap, seconds })),
            }}
          />
        </div>
      ) : null}
      {driver && (
        <div className="wk-layout">
          <div className="wk-board">
            <h2>
              Timing tower{" "}
              <small>
                {demo || archive ? "Recorded positions" : "Latest positions"}
              </small>
            </h2>
            <table>
              <thead>
                <tr>
                  <th>Pos</th>
                  <th>Driver</th>
                  <th>Lap</th>
                  <th>{archive ? "Best lap" : "Gap"}</th>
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
                    <td>{c.result ?? c.position ?? "—"}</td>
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
                      {archive
                        ? lap(c.best ?? null)
                        : c.position === 1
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
                    <td>{c.stops ?? "—"}</td>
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
              {archive && !!driver.history?.length && (
                <details className="wk-sectors">
                  <summary>Lap and sector times</summary>
                  <div>
                    <table>
                      <thead>
                        <tr>
                          <th>Lap</th>
                          <th>Time</th>
                          <th>S1</th>
                          <th>S2</th>
                          <th>S3</th>
                        </tr>
                      </thead>
                      <tbody>
                        {driver.history.map(([n, t, ...sectors]) => (
                          <tr key={n}>
                            <td>{n}</td>
                            <td>{lap(t)}</td>
                            {sectors.map((value, i) => (
                              <td key={i}>{value?.toFixed(2) ?? "-"}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              )}
              {feed.race && (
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
              )}
              {!archive && (
                <>
                  <p>
                    {rivals === null
                      ? "Fresh numeric gaps needed."
                      : rivals.length
                        ? "Cars inside the pit window: " +
                          rivals.map((c) => c.name).join(", ")
                        : "No measured rivals in this window."}
                  </p>
                  <small>
                    Static gap comparison only. Excludes missing and lapped
                    gaps.
                  </small>
                </>
              )}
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
        {archive
          ? "OpenF1 archive · Historical intervals are unavailable. No gap-based duel estimate."
          : demo
            ? "Historical Austria timing · Recorded positions at six times race speed."
            : "OpenF1 timing · Polling every 15 seconds plus provider delay. Tyres reflect the last completed lap."}
      </p>
    </>
  );
}
const noop = () => {};
export function ArchivedStrategy({
  race,
}: {
  race: { session_key: number; pit_data: boolean };
}) {
  return (
    <section className="weekend">
      {!race.pit_data && (
        <p className="wk-note">
          Pit timestamps unavailable. Stop counts are omitted.
        </p>
      )}
      <Monitor
        demo={false}
        strategy
        archive={race.session_key}
        token=""
        expired={noop}
      />
    </section>
  );
}
export function Weekend({ preview = false }: { preview?: boolean }) {
  const [mode, setMode] = useState(
    preview || location.hash === "#weekend-demo"
      ? "demo"
      : location.hash === "#weekend-archive"
        ? "archive"
        : "live",
  );
  const [key, choose] = useState<number>();
  const [token, setToken] = useState("");
  const [notice, setNotice] = useState("");
  const expired = useCallback(() => {
    setToken("");
    setNotice(
      "OpenF1 rejected access. Check your premium subscription or renew your token.",
    );
  }, []);
  function connect(value: string) {
    setNotice("");
    setToken(value);
  }
  function change(value: string) {
    if (mode === value) return;
    connect("");
    choose(undefined);
    setMode(value);
  }
  return (
    <section className="weekend">
      <div className="wk-options">
        {Object.entries({
          live: "Live timing",
          archive: "2023–25 archive",
          demo: "Try Austria 2024",
        }).map(([v, label]) => (
          <button key={v} aria-pressed={mode === v} onClick={() => change(v)}>
            {label}
          </button>
        ))}
      </div>
      {mode === "archive" && <ArchivePicker choose={choose} />}
      {mode === "live" && (
        <Access connected={!!token} connect={connect} notice={notice} />
      )}
      {(mode !== "archive" || key) && (
        <Monitor
          key={mode + String(key) + Boolean(token)}
          archive={mode === "archive" ? key : undefined}
          demo={mode === "demo"}
          token={token}
          expired={expired}
        />
      )}
    </section>
  );
}
