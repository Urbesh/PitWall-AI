# Race weekend

Race weekend applies the frozen 2024 XGBoost model to the selected driver's completed laps. It never trains on the incoming feed. Windows users can run `Race-Weekend.cmd` from the project folder.

## Archive and personal live access

Open **Race weekend** and select **2023-25 archive**. Choose the season, Grand Prix and session, then move the slider and choose a driver. The clock represents the first completed crossing of the selected leader lap for a race, or elapsed percentage for practice and qualifying. The final view uses OpenF1 results. Expand **Lap and sector times** for completed laps. Best observed laps may include deleted times.

The archive contains 350 sessions from 70 held weekends, plus cancellation metadata for Imola 2023. Azerbaijan qualifying in 2025 has results but no OpenF1 lap stream. The last view falls back to published qualifying segment times for that session. Run `python scripts/build_weekends.py` at the repository root to rebuild from [OpenF1](https://openf1.org/docs/). The ignored .weekend-cache directory holds the downloaded batches. The app reads compressed sessions on demand and caches two. This timing archive omits high-frequency car telemetry and historical intervals. The five animated telemetry replays remain separate. Archived decisions use the recorded race length and the existing model, with traffic gaps marked missing. They are illustrative and do not constitute independent backtests.

For **Live timing**, use a temporary [OpenF1 bearer token](https://openf1.org/auth.html) or switch to username and password. The browser sends the password directly to OpenF1 over HTTPS. Each personal timing request carries the token to PitWall in the Authorization header, and a request-local client fetches the data. Keep access headers out of logs and use HTTPS or localhost. Disconnect, change timing source or reload to clear tab access. Disconnect does not revoke the provider token. Sign in again on expiry. Never configure shared OpenF1 environment credentials on a public deployment.

Personal requests use GET /api/weekend. The server identifies the current session and requests fresh timing. Polls are spaced 15 seconds after responses, or a minute outside sessions or after throttling. Timing also depends on provider latency and availability. Check the session title, then enter scheduled laps and select a driver. Practice, qualifying and sprints display timing only. No credentials are needed for the archive or Austria demonstration.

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

In local shared-feed mode without a personal token, the dashboard requests /api/weekend every five seconds. A worker starts one shared refresh when the last one completed at least 15 seconds ago. There is no permanent polling job. Actual latency includes provider delay and response time. The current session comes from [OpenF1](https://openf1.org/docs/) sessions with session_key=latest. Outside scheduled times it checks once a minute when the tab is open. A delayed session can outlast its published window. Pit and interval data are requested in races only.

A stale snapshot disables pit comparisons. A disconnected browser retries. The server waits longer after authentication failures, provider rate limits and outages. If the password is incorrect, restart the launcher. If the provider is unavailable, try the recording explicitly.

The recording uses data/raw/races/9550 and data/processed/austria_timing.json. The additional fields are the driver number and acronym from OpenF1 drivers, plus driver number, UTC timestamp and rank from position, both filtered to session 9550. The API uses completed lap times and time-filtered observations. It does not import the final classification.

## Verification

Run `uv run python -m unittest discover` and `uv run python scripts/verify_release.py --browser` with Chrome installed. Run `uv run python -m pitwall.weekend --check` for a local offline startup check. The authentication tests use mock responses. During a real session, verify that the session name matches the broadcast, timestamps advance and the feed recovers after a network interruption before relying on it.
