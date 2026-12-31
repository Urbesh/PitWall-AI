# Race weekend

Race weekend applies the frozen 2024 XGBoost model to the selected driver's completed laps. It never trains on the incoming feed. Windows users can run `Race-Weekend.cmd` from the project folder.

## Using the prediction

In a live Grand Prix, enter the scheduled lap count in **Scheduled laps**. This is required once per session because the timing feed does not reliably provide race distance. Update it if the race is shortened. The Austria recording uses 71. Select a driver, set the assumed normal pit loss, and leave **Pit scenario** on Auto to follow race control.

- **Pace** shows lap n+5 if the driver stays on the current dry set under green conditions. The signed change includes traffic and fuel effects. The displayed range adds the 10th and 90th percentiles of same-compound validation residuals. These are historical errors, with no guarantee of coverage in a new season.
- **Box** is the first stop of the lowest expected time plan. The window extends to adjacent first stops within 0.5 s of that time. Plans allow up to two future stops, one assumed spare of each dry compound, two compounds across the race, and fixed wear and life assumptions. After lap n+5 the simulator extrapolates wear. A recommendation may be unavailable if no plan fits.
- **Stability** is the percentage of 256 paired scenarios in which the winning plan uses that window or agrees on a no-stop finish. Each scenario varies the five-lap error, fresh-tyre pace and pit loss. These percentages describe sensitivity to assumptions. They do not predict victory or a team's actual stop.
- **Undercut and overcut** compare projected gaps after two laps against the car directly ahead on the same lap. Both drivers stop once on consecutive laps with equal pit losses and fresh mediums. No traffic, warm-up penalty or defensive reaction is modeled.
- **SC / VSC** assume 60% / 70% of normal pit loss for the next lap only. During a real neutralisation the pace model and stability calculation pause, leaving only a tyre-cost comparison. Manual scenarios under green running retain the green pace assumption. Red or yellow flags, stale timing, wet or unknown conditions, early stints and short remaining distances suppress the ML forecast.

The monitor reads `GET /api/weekend` with driver, loss, scenario, session and finish query parameters. The backend validates the session before using the supplied distance. In demo mode use `/api/weekend?demo=true&driver=4&loss=22&scenario=AUTO`. The advice object is omitted on stale or offline timing. The browser discards superseded calls as inputs change.

## Run locally

From the repository root, install dependencies and build once. Rebuild after frontend changes.

~~~powershell
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
uv run python -m pitwall.weekend
~~~

Select 1 for Austria 2024 at 6× speed. This loops a 30-minute window starting at 13:36 UTC. Select 2 to sign in locally with a live-enabled [OpenF1 account](https://openf1.org/auth.html). The password prompt hides typed characters. Keep the console open and press Ctrl+C to stop. The launcher binds only to loopback and uses another local port if 8000 is busy.

The server can alternatively read OPENF1_USERNAME and OPENF1_PASSWORD from the process environment to renew short-lived tokens. OPENF1_TOKEN alone requires manual replacement and a restart when expired. No .env loader is installed. Never commit credentials or place them in frontend settings. Use the live feature locally. Anyone who can reach the server can view its timing endpoint. Check your data access terms before sharing or deploying a live feed.

## During a session

Select a driver to see the median of their last three laps minus the preceding three. A positive difference means slower recent laps. It requires six consecutive completed laps on a set without pit or out laps. Flags and traffic can distort the result. Tyre age counts through the most recently completed lap.

Adjust assumed pit loss to highlight rivals whose numeric gap behind the selected car is smaller than that loss. This simple check ignores future traffic, pit queueing, weather and opponents' reactions. It cannot predict an optimal stop. Missing or lapped gaps are excluded. Recorded timing is labeled separately and never substitutes for a failed live connection.

## Data flow

The dashboard requests /api/weekend every five seconds. A worker starts one shared refresh when the last one completed at least 15 seconds ago. There is no permanent polling job. Actual latency includes provider delay and response time. The current session comes from [OpenF1](https://openf1.org/docs/) sessions with session_key=latest. Outside scheduled times it checks once a minute when the tab is open. A delayed session can outlast its published window. Pit and interval data are requested in races only.

A stale snapshot disables pit comparisons. A disconnected browser retries. The server waits longer after authentication failures, provider rate limits and outages. If the password is incorrect, restart the launcher. If the provider is unavailable, try the recording explicitly.

The recording uses data/raw/races/9550 and data/processed/austria_timing.json. The additional fields are the driver number and acronym from OpenF1 drivers, plus driver number, UTC timestamp and rank from position, both filtered to session 9550. The API uses completed lap times and time-filtered observations. It does not import the final classification.

## Verification

Run `uv run python -m unittest discover` and `uv run python scripts/verify_release.py --browser` with Chrome installed. Run `uv run python -m pitwall.weekend --check` for a local offline startup check. The authentication tests use mock responses. During a real session, verify that the session name matches the broadcast, timestamps advance and the feed recovers after a network interruption before relying on it.
