import { Load } from "./components/Load";
import { RaceReplay } from "./replay/RaceReplay";
import { firstVisit, Guide, steps } from "./components/Guide";
import { useState, useRef, useLayoutEffect } from "react";
import { createRoot } from "react-dom/client";
import { Flag } from "lucide-react";
import { Strategy } from "./views/Strategy";
import { Duel } from "./views/Duel";
import { Backtests } from "./views/Backtests";
import { Weekend } from "./views/Weekend";
import { api, type Race } from "./services/api";
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/barlow-condensed/latin-700-italic.css";
import "./styles/style.css";
const tabs = [
  "Race strategy",
  "Race replay",
  "Duel simulator",
  "Backtests",
  "Race weekend",
];
function SeasonViews({
  preview = false,
  races,
  tab,
  id,
  change,
}: {
  preview?: boolean;
  races: Race[];
  tab: number;
  id: number;
  change: (n: number) => void;
}) {
  const race = races.find((r) => r.session_key === id) ?? races[0];
  const rounds = races.filter((r) => r.year === race.year);
  return (
    <>
      <div className="calendar">
        <label>
          Season
          <select
            aria-label="Season"
            value={race.year}
            onChange={(e) => {
              const season = races.filter(
                (r) => r.year === Number(e.target.value),
              );
              change(
                (season.find((r) => r.name === race.name) ?? season[0])
                  .session_key,
              );
            }}
          >
            {[2023, 2024, 2025].map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </label>
        <label>
          Grand Prix
          <select
            aria-label="Grand Prix"
            value={race.session_key}
            onChange={(e) => change(Number(e.target.value))}
          >
            {rounds.map((r, i) => (
              <option key={r.session_key} value={r.session_key}>
                {String(i + 1).padStart(2, "0")} · {r.name} Grand Prix
              </option>
            ))}
          </select>
        </label>
        <small>
          {rounds.length} races · {race.laps} laps ·{" "}
          {race.sensors ? "Sensor replay" : "Lap timing"}
        </small>
      </div>
      <div key={tab + "-" + race.session_key}>
        {tab === 0 ? (
          <Strategy race={race} />
        ) : tab === 1 ? (
          <RaceReplay race={race} />
        ) : tab === 2 ? (
          <Duel race={race} preview={preview} />
        ) : (
          <Backtests race={race} />
        )}
      </div>
    </>
  );
}

function App() {
  const [race, change] = useState(9550);
  const [selectedTab, setTab] = useState(
    location.hash.startsWith("#weekend") ? 4 : 0,
  );
  const [entered, setEntered] = useState(() => !firstVisit());
  const [step, go] = useState<number | null>(() => (entered ? null : 0));
  const tab = step === null ? selectedTab : steps[step][0];
  const restore = useRef<number | null>(step === null ? null : 0);
  useLayoutEffect(() => {
    if (step === null && restore.current !== null) {
      window.scrollTo(0, restore.current);
      restore.current = null;
      document.getElementById("tour-start")?.focus({ preventScroll: true });
    }
  }, [step]);
  return (
    <>
      <header>
        <div className="wrap">
          <div className="logo">
            <i />
            PitWall <em>AI</em>
          </div>
          <nav>
            {tabs.map((name, i) => (
              <button
                key={name}
                aria-pressed={tab === i}
                onClick={() => setTab(i)}
              >
                {name}
              </button>
            ))}
          </nav>
          <small>{tab === 4 ? "OPENF1" : "2023–25"}</small>
        </div>
      </header>
      <main className="wrap">
        <div className="title">
          <div className="screenTitle">
            <span aria-hidden="true">0{tab + 1}</span>
            <h1>{tabs[tab]}</h1>
          </div>
          <div className="tour-tools">
            <small>
              <Flag size={14} />{" "}
              {tab === 4
                ? "Timing monitor"
                : tab === 2
                  ? "Hypothetical duel"
                  : "Historical replay"}
            </small>
            <button
              id="tour-start"
              onClick={() => {
                restore.current = scrollY;
                go(0);
              }}
            >
              Tour
            </button>
          </div>
        </div>
        {step !== null && (
          <div id="tour-preview">
            {tab === 4 ? (
              <Weekend preview />
            ) : (
              <Load get={(s) => api<Race[]>("races?all_seasons=true", s)}>
                {(races) => (
                  <SeasonViews
                    races={races}
                    tab={tab}
                    id={9550}
                    preview
                    change={() => {}}
                  />
                )}
              </Load>
            )}
            <Guide
              index={step}
              go={go}
              close={() => {
                setEntered(true);
                go(null);
              }}
            />
          </div>
        )}
        {entered && (
          <div hidden={step !== null}>
            {selectedTab === 4 ? (
              <Weekend />
            ) : (
              <Load get={(s) => api<Race[]>("races?all_seasons=true", s)}>
                {(races) => (
                  <SeasonViews
                    races={races}
                    tab={selectedTab}
                    id={race}
                    change={change}
                  />
                )}
              </Load>
            )}
          </div>
        )}
        <footer>
          PITWALL AI　 /　 OpenF1 timing data　 /　 Experimental strategy model
        </footer>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
