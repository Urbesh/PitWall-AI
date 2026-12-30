import { Load } from "./components/Load";
import { RaceReplay } from "./replay/RaceReplay";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { Flag } from "lucide-react";
import { Strategy } from "./views/Strategy";
import { Duel } from "./views/Duel";
import { Backtests } from "./views/Backtests";
import { api, type Race } from "./services/api";
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/barlow-condensed/latin-700-italic.css";
import "./styles/style.css";
const tabs = ["Race strategy", "Race replay", "Duel simulator", "Backtests"];
function App() {
  const [tab, setTab] = useState(0);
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
          <small>2024 SEASON</small>
        </div>
      </header>
      <main className="wrap">
        <div className="title">
          <div className="screenTitle">
            <span aria-hidden="true">0{tab + 1}</span>
            <h1>{tabs[tab]}</h1>
          </div>
          <small>
            <Flag size={14} />{" "}
            {tab === 2 ? "Hypothetical duel" : "Historical replay"}
          </small>
        </div>
        {tab === 0 ? (
          <Load key={tab} get={(s) => api<Race[]>("races", s)}>
            {(races) => (
              <Strategy races={races.filter((r) => r.replay_available)} />
            )}
          </Load>
        ) : tab === 1 ? (
          <Load key={tab} get={(s) => api<Race[]>("races", s)}>
            {(races) => (
              <RaceReplay races={races.filter((r) => r.replay_available)} />
            )}
          </Load>
        ) : tab === 2 ? (
          <Duel />
        ) : (
          <Backtests />
        )}
        <footer>
          PITWALL AI　 /　 OpenF1 timing data　 /　 Experimental strategy model
        </footer>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
