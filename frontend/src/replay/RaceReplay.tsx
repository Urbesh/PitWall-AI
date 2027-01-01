import {
  Instruments,
  position,
  reading,
  validateTelemetry,
  type Telemetry,
} from "./Telemetry";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Play,
  Pause,
  SkipBack,
  SkipForward,
  RotateCcw,
  Radio,
} from "lucide-react";
import {
  api,
  type Plan,
  type Race,
  type Outline,
  type Report,
} from "../services/api";
import { Load } from "../components/Load";
import { frame, paths, entryFraction, exitFraction, type Car } from "./engine";
import "./replay.css";

export function RaceReplay({ race }: { race: Race }) {
  const session = race.session_key;
  return (
    <div className="replay">
      <Load
        key={session}
        get={(s) =>
          Promise.all([
            api<Car[]>("replay?session_key=" + session, s),
            race.strategy_model
              ? null
              : api<Outline>("outline?session_key=" + session, s),
            race.strategy_model
              ? null
              : api<Report>("backtest?session_key=" + session, s),
            !race.sensors
              ? null
              : api<Telemetry>("telemetry?session_key=" + session, s)
                  .then((data) => validateTelemetry(data, session))
                  .catch(() => null),
          ])
        }
      >
        {([cars, outline, report, telemetry]) => (
          <Player
            outline={outline}
            report={report}
            telemetry={telemetry}
            cars={cars}
            session={session}
          />
        )}
      </Load>
    </div>
  );
}

const elapsed = (ms: number) => new Date(ms).toISOString().slice(11, 19);
const interval = (ms: number) =>
  ms >= 60000 ? elapsed(ms) : (ms / 1000).toFixed(1) + "s";
function Player({
  outline,
  report,
  cars,
  session,
  telemetry,
}: {
  outline: Outline | null;
  report: Report | null;
  cars: Car[];
  session: number;
  telemetry: Telemetry | null;
}) {
  const [number, focus] = useState(cars[0].number);
  const car = cars.find((c) => c.number === number)!;
  const duration = Math.max(...cars.map((c) => c.laps.at(-1)!.end_ms));
  const decisions = useMemo(
    () =>
      report?.calls
        .map((c) => ({
          ...c,
          time: Math.min(
            ...cars.flatMap((d) =>
              d.laps.filter((l) => l.lap === c.checkpoint).map((l) => l.end_ms),
            ),
          ),
        }))
        .filter((c) => Number.isFinite(c.time)) ?? [],
    [cars, report],
  );
  const [time, setTime] = useState(
    () =>
      car.laps.find((l) => l.checkpoint)?.end_ms ??
      (outline ? Math.round(duration * 0.25) : 0),
  );
  const [playing, play] = useState(false);
  const [speed, setSpeed] = useState(10);
  useEffect(() => {
    if (!playing) return;
    let id = 0,
      previous = performance.now();
    function tick(now: number) {
      const delta = Math.max(0, now - previous) * speed;
      previous = now;
      setTime((t) => Math.min(duration, t + delta));
      id = requestAnimationFrame(tick);
    }
    id = requestAnimationFrame(tick);
    function pauseHidden() {
      if (document.hidden) play(false);
    }
    document.addEventListener("visibilitychange", pauseHidden);
    return () => {
      cancelAnimationFrame(id);
      document.removeEventListener("visibilitychange", pauseHidden);
    };
  }, [playing, speed, duration]);
  useEffect(() => {
    if (time >= duration) play(false);
  }, [time, duration]);
  function seek(t: number) {
    play(false);
    setTime(t);
  }
  const frames = cars.map((c) => {
    const f = frame(c, time);
    const sample =
      telemetry &&
      f.visit &&
      reading(telemetry.cars[c.number]?.sensors ?? [], time);
    if (sample && f.visit?.kind === "IN PIT" && f.visit.arrival === undefined)
      f.status = sample[1] === 0 ? "STOPPED" : "IN PIT";
    return f;
  });
  const selected = frames.find((f) => f.car === car)!;
  const completed = selected.last?.lap ?? 0;
  const previous = car.laps.filter((l) => l.end_ms < time).at(-1);
  const next = car.laps.find((l) => l.end_ms > time);
  const checkpoints = useMemo(
    () => car.laps.filter((l) => l.checkpoint),
    [car],
  );
  const call = checkpoints.filter((l) => l.end_ms <= time).at(-1);
  const stops = (car.visits ?? []).filter((v) => v.kind !== "RED FLAG");
  const latestStop = stops.filter((v) => v.entry <= time).at(-1);
  return (
    <>
      {telemetry && (
        <Instruments
          number={number}
          time={time}
          samples={
            selected.active ? (telemetry.cars[number]?.sensors ?? []) : []
          }
        />
      )}
      <div className="replayGrid">
        <section className="map">
          <div className="mapTop">
            <b>
              #{number} ·{" "}
              {selected.active
                ? "Lap " + selected.active.lap
                : selected.ended
                  ? "Timing ended"
                  : "Awaiting timing"}
            </b>
            <small>
              {elapsed(time)} / {elapsed(duration)}
            </small>
          </div>
          <div className="motionState" data-status={selected.status}>
            {selected.status}
            {selected.visit && (
              <>
                {" "}
                · {interval(selected.visit.end - time)} remaining
                {selected.visit.arrival !== undefined ? (
                  <>
                    {" · "}
                    {(selected.visit.hold / 1000).toFixed(2)}s
                    {selected.visit.estimated_hold
                      ? " estimated stop"
                      : " recorded stop"}
                    {selected.visit.estimated ? " · aligned clock" : ""}
                  </>
                ) : selected.visit.estimated ||
                  selected.visit.estimated_hold ||
                  selected.visit.kind !== "IN PIT" ? (
                  " · estimated"
                ) : selected.visit.hold && selected.visit.kind === "IN PIT" ? (
                  " · " + (selected.visit.hold / 1000).toFixed(1) + "s service"
                ) : (
                  ""
                )}
              </>
            )}
          </div>
          <Circuit
            outline={outline}
            time={time}
            telemetry={telemetry}
            frames={frames}
            number={number}
            session={session}
            focus={focus}
          />
          {telemetry && !telemetry.cars[number] && (
            <p role="status">No telemetry for car #{number}.</p>
          )}
          <small>
            {telemetry ? (
              <>
                OpenF1 · Approximate positions · Track from #
                {telemetry.reference.number}, lap {telemetry.reference.lap}
                {" · Dashed markers use lap timing"}
              </>
            ) : outline ? (
              "OpenF1 track · Car #" +
              outline.driver +
              ", lap " +
              outline.lap +
              " · Positions interpolated from sectors and laps"
            ) : (
              "Telemetry unavailable · Schematic lap estimates"
            )}
          </small>
          {!telemetry && (
            <small className="motionNote">
              {outline && "Sensor trace unavailable. "}
              Dashed lane is schematic. Service placement is estimated. Missing
              tyre-change times use 2.5s. Use 1× to watch stops.
            </small>
          )}
          <input
            aria-label="Race time"
            type="range"
            min={0}
            max={duration}
            step={1}
            value={Math.round(time)}
            onChange={(e) => seek(+e.target.value)}
          />
          <div className="transport">
            <button aria-label="Restart" onClick={() => seek(0)}>
              <RotateCcw />
            </button>
            <button
              aria-label="Previous lap"
              onClick={() => seek(previous?.end_ms ?? 0)}
            >
              <SkipBack />
            </button>
            <button
              className="go"
              aria-label={playing ? "Pause" : "Play"}
              onClick={() => {
                if (time >= duration) setTime(0);
                play(!playing);
              }}
            >
              {playing ? <Pause /> : <Play />}
            </button>
            <button
              aria-label="Next lap"
              disabled={!next}
              onClick={() => next && seek(next.end_ms)}
            >
              <SkipForward />
            </button>
            <select
              aria-label="Playback speed"
              value={speed}
              onChange={(e) => setSpeed(+e.target.value)}
            >
              {[1, 5, 10, 30, 60].map((n) => (
                <option key={n} value={n}>
                  {n}×
                </option>
              ))}
            </select>
          </div>
        </section>
        <section className="roster">
          <h2>Follow a driver</h2>
          <div>
            {frames.map((f) => {
              const tyre = f.active?.compound;
              return (
                <button
                  key={f.car.number}
                  aria-pressed={f.car === car}
                  onClick={() => focus(f.car.number)}
                >
                  <b title={f.status}>{f.car.code ?? "#" + f.car.number}</b>
                  <small>
                    {f.status === "RETIRED"
                      ? "RET"
                      : f.status === "STOPPED"
                        ? "BOX"
                        : f.status === "IN GARAGE"
                          ? "GAR"
                          : f.status === "RED FLAG"
                            ? "RED"
                            : f.visit
                              ? "PIT"
                              : f.status === "OUT LAP"
                                ? "OUT"
                                : f.active
                                  ? "L" + f.active.lap
                                  : f.ended
                                    ? "End"
                                    : "—"}
                  </small>
                  <span className={"tyre " + tyre} title={tyre}>
                    {tyre?.[0] ?? "–"}
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      </div>
      <div className="grid replayNotes">
        <section>
          {report ? (
            <>
              <h2>
                <Radio />
                Race checkpoints
              </h2>
              <div className="jump">
                {decisions.map((c) => (
                  <button
                    key={c.checkpoint}
                    onClick={() => {
                      focus(c.driver);
                      seek(c.time);
                    }}
                  >
                    L{c.checkpoint} · #{c.driver}
                  </button>
                ))}
              </div>
              <p>
                {(() => {
                  const c = decisions.filter((c) => c.time <= time).at(-1);
                  return c
                    ? "At leader lap " +
                        c.checkpoint +
                        ", car #" +
                        c.driver +
                        " was advised to " +
                        (c.box ? "pit on lap " + c.box : "stay out") +
                        "."
                    : decisions.length
                      ? "Select a checkpoint to follow its driver."
                      : "No qualifying dry strategy calls.";
                })()}
              </p>
            </>
          ) : (
            <>
              <h2>
                <Radio />
                Strategy checkpoints · #{number}
              </h2>
              <div className="jump">
                {checkpoints.map((l) => (
                  <button
                    key={l.lap}
                    aria-pressed={l === call}
                    onClick={() => seek(l.end_ms)}
                  >
                    L{l.lap}
                  </button>
                ))}
              </div>
              {call ? (
                <Load
                  key={number + "-" + call.lap}
                  get={(s) =>
                    api<Plan>("strategy", s, {
                      session_key: session,
                      driver_number: number,
                      lap_number: call.lap,
                    })
                  }
                >
                  {(plan) => (
                    <p>
                      At lap {call.lap} the model recommended{" "}
                      <b>
                        {plan.next_stop_lap
                          ? "boxing on lap " +
                            plan.next_stop_lap +
                            " for " +
                            plan.stints[1].compound
                          : "staying out to the finish"}
                      </b>
                      .
                    </p>
                  )}
                </Load>
              ) : (
                <p>
                  {checkpoints.length
                    ? "Jump to a completed checkpoint to see its strategy call."
                    : "No eligible strategy checkpoints."}
                </p>
              )}
            </>
          )}
        </section>
        <section>
          <h2>Pit visits · #{number}</h2>
          {report && !report.stops && !stops.length ? (
            <p>OpenF1 pit timestamps unavailable.</p>
          ) : (
            <>
              <div className="jump">
                {stops.map((l) => (
                  <button
                    key={l.lap}
                    aria-pressed={latestStop === l}
                    onClick={() => {
                      seek(l.entry);
                      setSpeed(1);
                    }}
                  >
                    {l.estimated ? "Est. " : ""}Pit L{l.lap} ·{" "}
                    {interval(l.end - l.entry)}
                  </button>
                ))}
              </div>
              <p>
                {completed} laps completed ·{" "}
                {stops.filter((l) => l.end <= time).length} stops so far
              </p>
              <small>
                Pit shortcuts pause at entry at 1×. Tyres update at lap
                boundaries.
              </small>
            </>
          )}
        </section>
      </div>
    </>
  );
}

function Circuit({
  outline,
  time,
  telemetry,
  frames,
  number,
  session,
  focus,
}: {
  time: number;
  telemetry: Telemetry | null;
  outline: Outline | null;
  frames: ReturnType<typeof frame>[];
  number: number;
  session: number;
  focus: (n: number) => void;
}) {
  const shape = useMemo(
    () =>
      telemetry
        ? "M" + telemetry.track.join(" L") + " Z"
        : outline
          ? "M" + outline.points.join(" L") + " Z"
          : paths[session],
    [telemetry, session, outline],
  );
  const path = useRef<SVGPathElement>(null);
  const [points, setPoints] = useState<DOMPoint[]>([]);
  useEffect(() => {
    const track = path.current!,
      length = track.getTotalLength();
    setPoints(
      Array.from({ length: 2000 }, (_, i) =>
        track.getPointAtLength((length * i) / 2000),
      ),
    );
  }, [shape]);
  const start = points[0];
  const lane = useMemo(() => {
    if (!points.length) return null;
    const from = points[Math.floor(points.length * entryFraction)],
      to = points[Math.floor(points.length * exitFraction)];
    const dx = to.x - from.x,
      dy = to.y - from.y,
      len = Math.hypot(dx, dy) || 1;
    const side = (300 - start.x) * -dy + (175 - start.y) * dx < 0 ? -1 : 1;
    const mid = {
      x: start.x - (side * dy * 50) / len,
      y: start.y + (side * dx * 50) / len,
    };
    const point = (t: number) => ({
      x: from.x * (1 - t) ** 2 + 2 * t * (1 - t) * mid.x + t * t * to.x,
      y: from.y * (1 - t) ** 2 + 2 * t * (1 - t) * mid.y + t * t * to.y,
    });
    return {
      point,
      d:
        "M" +
        from.x +
        " " +
        from.y +
        " Q" +
        mid.x +
        " " +
        mid.y +
        " " +
        to.x +
        " " +
        to.y,
    };
  }, [points, start]);
  return (
    <svg viewBox="0 0 600 350" aria-label="Estimated car positions">
      <path
        d={shape}
        stroke="#687485"
        strokeWidth="15"
        fill="none"
        strokeLinejoin="round"
      />
      <path
        ref={path}
        d={shape}
        stroke="#262e39"
        strokeWidth="12"
        strokeLinejoin="round"
        fill="none"
      />
      <path d={shape} stroke="#65707e" strokeDasharray="6 7" fill="none" />
      {lane && !telemetry && (
        <g aria-label="Estimated pit lane">
          <path d={lane.d} fill="none" stroke="#142129" strokeWidth="9" />
          <path
            d={lane.d}
            fill="none"
            stroke="#ffbf63"
            strokeDasharray="4 3"
            strokeWidth="2"
          />
          <rect
            x={lane.point(0.5).x - 4}
            y={lane.point(0.5).y - 4}
            width="8"
            height="8"
            fill="#ffbf63"
          />
        </g>
      )}
      {start && (
        <path
          transform={
            "rotate(" +
            (Math.atan2(points[10].y - start.y, points[10].x - start.x) * 180) /
              Math.PI +
            " " +
            start.x +
            " " +
            start.y +
            ")"
          }
          d={"M" + start.x + " " + (start.y - 12) + "v24"}
          stroke="white"
          strokeWidth="4"
        />
      )}
      {frames
        .filter((f) => f.active)
        .sort(
          (a, b) =>
            Number(a.car.number === number) - Number(b.car.number === number),
        )
        .map((f) => {
          // Anchor the marker through a supported stop to avoid GPS drift.
          const clock =
            f.lane?.still &&
            f.visit &&
            (f.visit.arrival !== undefined || f.visit.kind !== "IN PIT")
              ? f.lane.arrival + f.visit.hold / 2
              : time;
          const measured =
            telemetry &&
            position(telemetry.cars[f.car.number]?.xy ?? [], clock);
          const p =
            measured ??
            (f.lane && lane
              ? lane.point(f.lane.progress)
              : points[Math.floor(f.fraction * points.length)]);
          if (!p) return null;
          const n = f.car.number,
            hot = n === number;
          return (
            <g
              key={n}
              data-car={n}
              data-position={measured ? "sensor" : "estimated"}
              data-status={f.status}
              transform={"translate(" + p.x + " " + p.y + ")"}
              onClick={() => focus(n)}
              style={{ cursor: "pointer" }}
            >
              <title>
                Car {n} · {f.status} · Lap {f.active!.lap} ·{" "}
                {f.active!.compound}
              </title>
              {telemetry && !measured && (
                <circle
                  r={hot ? 19 : 14}
                  stroke="#ffbf63"
                  strokeWidth="2"
                  strokeDasharray="4 3"
                  fill="none"
                />
              )}
              {hot && <circle r="21" fill="#ff563b55" />}
              <circle
                r={hot ? 15 : 10}
                fill={hot ? "#ff563b" : f.visit ? "#ffbf63" : "#dce4f2"}
                stroke="#10141a"
                strokeWidth="2"
              />
              <text
                textAnchor="middle"
                y="4"
                fill="#080b10"
                fontSize={hot ? 14 : 10}
                fontWeight="bold"
              >
                {n}
              </text>
            </g>
          );
        })}
    </svg>
  );
}
