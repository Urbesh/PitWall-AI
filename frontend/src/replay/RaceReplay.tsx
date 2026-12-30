import {
  Instruments,
  position,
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
import { api, type Plan, type Race } from "../services/api";
import { Load } from "../components/Load";
import { frame, paths, type Car } from "./engine";
import "./replay.css";

export function RaceReplay({ races }: { races: Race[] }) {
  const [session, setSession] = useState(races[0].session_key);
  return (
    <div className="replay">
      <div className="raceTabs">
        {races.map((r) => (
          <button
            key={r.session_key}
            aria-pressed={session === r.session_key}
            onClick={() => setSession(r.session_key)}
          >
            {r.name}
          </button>
        ))}
      </div>
      <Load
        key={session}
        get={(s) =>
          Promise.all([
            api<Car[]>("replay?session_key=" + session, s),
            api<Telemetry>("telemetry?session_key=" + session, s)
              .then((data) => validateTelemetry(data, session))
              .catch(() => null),
          ])
        }
      >
        {([cars, telemetry]) => (
          <Player telemetry={telemetry} cars={cars} session={session} />
        )}
      </Load>
    </div>
  );
}

const elapsed = (ms: number) => new Date(ms).toISOString().slice(11, 19);
function Player({
  cars,
  session,
  telemetry,
}: {
  cars: Car[];
  session: number;
  telemetry: Telemetry | null;
}) {
  const [number, focus] = useState(cars[0].number);
  const car = cars.find((c) => c.number === number)!;
  const duration = Math.max(...cars.map((c) => c.laps.at(-1)!.end_ms));
  const [time, setTime] = useState(
    () => car.laps.find((l) => l.checkpoint)?.end_ms ?? 0,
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
  const frames = cars.map((c) => frame(c, time));
  const selected = frames.find((f) => f.car === car)!;
  const completed = selected.last?.lap ?? 0;
  const previous = car.laps.filter((l) => l.end_ms < time).at(-1);
  const next = car.laps.find((l) => l.end_ms > time);
  const checkpoints = useMemo(
    () => car.laps.filter((l) => l.checkpoint),
    [car],
  );
  const call = checkpoints.filter((l) => l.end_ms <= time).at(-1);
  const stops = useMemo(() => car.laps.filter((l) => l.pit), [car]);
  const latestStop = stops.filter((l) => l.end_ms <= time).at(-1);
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
          <Circuit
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
              </>
            ) : (
              "Telemetry unavailable · Schematic lap estimates"
            )}
          </small>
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
                  <b>#{f.car.number}</b>
                  <small>
                    {f.active ? "L" + f.active.lap : f.ended ? "Ended" : "—"}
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
        </section>
        <section>
          <h2>Recorded stops · #{number}</h2>
          <div className="jump">
            {stops.map((l) => (
              <button
                key={l.lap}
                aria-pressed={latestStop === l}
                onClick={() => seek(l.end_ms)}
              >
                Pit L{l.lap} · {l.compound[0]} →{" "}
                {car.laps.find((r) => r.lap === l.lap + 1)?.compound[0] ?? "?"}
              </button>
            ))}
          </div>
          <p>
            {completed} laps completed ·{" "}
            {stops.filter((l) => l.end_ms <= time).length} stops so far
          </p>
          <small>
            Replay shortcuts include future stops. Tyres update at lap
            boundaries.
          </small>
        </section>
      </div>
    </>
  );
}

function Circuit({
  time,
  telemetry,
  frames,
  number,
  session,
  focus,
}: {
  time: number;
  telemetry: Telemetry | null;
  frames: ReturnType<typeof frame>[];
  number: number;
  session: number;
  focus: (n: number) => void;
}) {
  const shape = useMemo(
    () =>
      telemetry ? "M" + telemetry.track.join(" L") + " Z" : paths[session],
    [telemetry, session],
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
          const p = telemetry
            ? position(telemetry.cars[f.car.number]?.xy ?? [], time)
            : points[Math.floor(f.fraction * points.length)];
          if (!p) return null;
          const n = f.car.number,
            hot = n === number;
          return (
            <g
              key={n}
              transform={"translate(" + p.x + " " + p.y + ")"}
              onClick={() => focus(n)}
              style={{ cursor: "pointer" }}
            >
              <title>
                Car {n} · Lap {f.active!.lap} · {f.active!.compound}
              </title>
              {hot && <circle r="21" fill="#ff563b55" />}
              <circle
                r={hot ? 15 : 10}
                fill={hot ? "#ff563b" : "#dce4f2"}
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
