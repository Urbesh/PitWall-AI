import { useLayoutEffect, useRef } from "react";
import "./guide.css";

const key = "pitwall.guide.v1";
export function firstVisit() {
  try {
    return !localStorage.getItem(key);
  } catch {
    return true;
  }
}

export const steps = [
  [
    0,
    ".screenTitle",
    "Welcome to PitWall AI",
    "When should a driver stop for fresh tyres? Stopping costs time, but better grip can help a car go faster. Follow a recorded race to see how PitWall weighs that trade-off.",
  ],
  [
    0,
    ".calendar",
    "Choose a race",
    "A Grand Prix is a race. Pick a season and a Grand Prix here. A lap is one trip around the track. The lap count tells you how far the drivers have to go.",
  ],
  [
    0,
    ".controls > label:last-of-type",
    "Freeze the race",
    "Choose a driver and a checkpoint. Think of it as pausing at the end of a lap to decide what to do next. Explore every lap opens the detailed timing view.",
  ],
  [
    0,
    ".hero",
    "Read the team’s call",
    "“Box on lap 20” means come into the pit lane for new tyres at the end of lap 20. “Stay out” means keep racing. This is the model’s advice. The real team may have chosen differently.",
  ],
  [
    0,
    ".track",
    "Follow the tyre plan",
    "Read left to right. Each block is a stint, a run on one set of tyres. Wider blocks mean more laps. Red is soft, yellow is medium and white is hard. Softer tyres generally grip better but wear sooner.",
  ],
  [
    0,
    ".pace",
    "Is the car getting faster?",
    "Each white dot is a lap time. Read left to right. Lower means faster. The dashed line leads to the red prediction five laps ahead on the same tyres. A change of +0.5s means half a second slower.",
  ],
  [
    1,
    ".map > svg",
    "Watch the race unfold",
    "Each marker follows a car around the circuit. Dashed markers use estimates from lap times. After the tour, press play or drag the timeline and choose a driver to follow.",
  ],
  [
    1,
    ".instruments .spark",
    "Read the speed trace",
    "The line shows the last 15 seconds. Here, higher means faster. Look for speed dipping as the driver brakes for a turn. Throttle shows how much they press the accelerator. Gaps mean missing readings.",
  ],
  [
    2,
    ".duel-controls",
    "Set up a duel",
    "Pick two drivers and choose whose chances you want to study. The starting gap is the time between them. Run the simulation to try different stopping laps thousands of times.",
  ],
  [
    2,
    ".duel-results:has(.winner)",
    "Compare the bars",
    "Each bar tries a different stop lap. In this saved simulation, stopping on lap 59 put Norris ahead of Verstappen by lap 63 in about 3 out of 10 runs. The longest bar gives Norris his best chance.",
  ],
  [
    3,
    ".archive-score table",
    "Check the predictions",
    "Backtests compare forecasts with recorded laps. Error is the average miss in seconds. Lower is better. Compare XGBoost, the model, with Repeat lap, a simple guess that the lap time stays the same.",
  ],
  [
    3,
    ".archive-score > section:nth-child(2)",
    "Did the team agree?",
    "Compare the model’s call with what the driver actually did in the next three laps. High agreement means they often made the same choice. It can’t tell us whether a different choice would have been faster.",
  ],
  [
    4,
    ".wk-layout .wk-board",
    "Follow race day",
    "This is a recorded demo. The timing tower lists drivers in running order. P1 is the leader. Gap shows how far behind a car is. Tyre age counts laps since that set went on. Select a driver to see more.",
  ],
  [
    4,
    ".ml-cells",
    "How steady is the plan?",
    "The pit window is a range of good laps to stop. If stability is 80%, eight in ten simulated scenarios kept the same window or stay-out call. This measures how often the advice holds up.",
  ],
  [
    4,
    ".wk-options",
    "Take the controls",
    "Try Austria 2024 for a practice run, open the archive for past events, or choose Live timing during a session. Finish to return to your dashboard. You can restart this tour anytime with Tour.",
  ],
] as const;

export function Guide({
  index,
  go,
  close,
}: {
  index: number;
  go: (index: number) => void;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const ring = useRef<HTMLDivElement>(null);
  const [, selector, title, body] = steps[index];
  useLayoutEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    return () => modal.close();
  }, []);
  useLayoutEffect(() => {
    const panel = card.current!,
      mark = ring.current!;
    panel.scrollTop = 0;
    panel.querySelector("h2")!.focus({ preventScroll: true });
    const scope = document.querySelector("#tour-preview")!;
    function place() {
      const target = (index === 0 ? document : scope).querySelector(selector);
      const h = innerHeight,
        w = innerWidth,
        ch = panel.offsetHeight,
        cw = panel.offsetWidth;
      const space = h - ch - 44;
      const note = panel.querySelector<HTMLElement>(".tour-note")!;
      note.hidden = !!target;
      if (!target || space < 65) {
        mark.hidden = true;
        panel.style.left = (w - cw) / 2 + "px";
        panel.style.top = Math.max(8, (h - panel.offsetHeight) / 2) + "px";
        return;
      }
      const box = target.getBoundingClientRect();
      // Keep the start of tall tables visible, even on a small phone.
      const height = Math.min(box.height, space);
      window.scrollTo({
        top: scrollY + box.top - 14 - (space - height) / 2,
        behavior: "instant",
      });
      const rect = target.getBoundingClientRect();
      const x = Math.max(6, rect.left - 5),
        y = Math.max(6, rect.top - 5);
      mark.hidden = false;
      Object.assign(mark.style, {
        left: x + "px",
        top: y + "px",
        width: Math.min(w - x - 6, rect.width + 10) + "px",
        height: height + 10 + "px",
      });
      const left = Math.max(
        8,
        Math.min(w - cw - 8, rect.left + rect.width / 2 - cw / 2),
      );
      const below = y + height + 24;
      panel.style.left = left + "px";
      panel.style.top =
        (below + ch <= h - 8 ? below : Math.max(8, y - ch - 14)) + "px";
    }
    const observer = new ResizeObserver(place);
    observer.observe(scope);
    observer.observe(panel);
    const changes = new MutationObserver(place);
    changes.observe(scope, { childList: true, subtree: true });
    window.addEventListener("resize", place);
    place();
    return () => {
      observer.disconnect();
      changes.disconnect();
      window.removeEventListener("resize", place);
    };
  }, [selector, index]);
  function finish() {
    try {
      localStorage.setItem(key, "seen");
    } catch {
      /* Storage may be disabled. */
    }
    close();
  }
  return (
    <dialog
      className="tour"
      ref={dialog}
      aria-labelledby="tour-heading"
      aria-describedby="tour-body"
      onCancel={(e) => {
        e.preventDefault();
        finish();
      }}
    >
      <div className="tour-ring" ref={ring} hidden />
      <div className="tour-card" ref={card}>
        <div className="tour-line">
          <strong>
            PITWALL / {index + 1} OF {steps.length}
          </strong>
          <button onClick={finish}>Skip tour</button>
        </div>
        <div className="tour-progress">
          <div style={{ width: ((index + 1) / steps.length) * 100 + "%" }} />
        </div>
        <h2 id="tour-heading" tabIndex={-1}>
          {title}
        </h2>
        <p id="tour-body">{body}</p>
        <div className="tour-note" hidden>
          Waiting for the example. You can still continue.
        </div>
        <div className="tour-line">
          <button disabled={!index} onClick={() => go(index - 1)}>
            Previous
          </button>
          <button
            className="tour-next"
            onClick={() =>
              index === steps.length - 1 ? finish() : go(index + 1)
            }
          >
            {index === steps.length - 1 ? "Finish" : "Next"}
          </button>
        </div>
      </div>
    </dialog>
  );
}
