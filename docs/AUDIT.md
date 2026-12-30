# PitWall AI reliability audit

This records the audit before the package reorganization. Commands below reflect the current layout. See [verification](reproduction.md) for the current checks.

This build keeps the existing forecasting model, pit-cost assumptions and replay data. It focuses on incorrect inputs, incomplete data, playback, UI legibility and reproducibility.

## Results

| Check | Observed result |
| --- | --- |
| Python unittest discovery | 91 passed |
| TypeScript and Vite production build | Passed after a clean npm ci |
| Frontend unit tests | 7 passed, including 10,000 deterministic random seeks checked against linear search |
| Replay race checkpoints | All 419 returned a forecast. 401 returned a valid plan. 18 reported HTTP 409 for an infeasible strategy. |
| Other generated cases | 100 small races checked against brute force, 40 Monte Carlo scenarios and 25 circuit projections |
| Historical replay | All five compressed telemetry files rebuilt from cached raw windows and matched the bundled JSON byte for byte after decompression |
| Lesson material | Code cells from 16 notebooks executed with a noninteractive plotting backend. 20 offline analysis scripts ran in an isolated workspace. |
| Chrome | Four views checked at 320, 360, 375, 414, 480, 599, 721, 800, 951, 1024 and 1330 CSS pixels. Browser tests exercised real responses and injected failures. |

Python statement coverage measured with coverage.py was 63% from unit tests alone. Combining the unit runs with the offline script runs and rebuilding the five telemetry files exercised 2,211 of 2,290 production Python statements (97% rounded). This excludes tests, frontend code and notebooks. The combined measurement is not branch coverage or a claim that every value was verified.

## Faults addressed

- The API returned HTTP 500 on NaN and overflowing JSON numbers because validation errors echoed invalid inputs. Errors now return HTTP 422 without copying the untrusted value. Strings and booleans no longer pass as probabilities.
- Simulation and inventory inputs now reject invalid counts, duplicate cost overrides, non-finite wear and costs, and impossible driving times. Single-pass race sequences are materialised before checking calendar order.
- Absent report and simulation inputs have actionable service errors. Cache writes use a same-directory temporary file and atomic replacement. The telemetry downloader checks cached responses before reuse and reports failure when retries run out.
- Replay guards damaged driver series and session mismatches, falls back to the labelled schematic when necessary and pauses in hidden tabs. The lap chart breaks across missing observations.
- Empty driver lists leave the race selector usable. Response validation guards number formatting and array access. Superseded requests are cancelled. The duel button reruns identical settings with the same reproducible seed.
- The race strategy layout separates the selected car and recommendation. Compact mobile navigation, readable timing columns, visible keyboard focus, and labelled gaps keep the data visible on small screens.

## How to rerun

Use Python 3.12, uv, Node.js and npm. The audit used Node 20.20.2. Run the following from the extracted PitWall-AI directory.

```powershell
uv sync --frozen
uv run python -m unittest discover
uv run python -m uvicorn pitwall.api.main:app --port 8000
```

Open another terminal in the project directory.

```powershell
cd frontend
npm ci
npm test
npm run build
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Visit http://127.0.0.1:5173 or run `npm run test:browser` from a third terminal inside frontend with both servers running and Google Chrome installed. Optional screenshots go into an existing directory specified by SCREENSHOT_DIR. The test uses Playwright to open local Chrome and intercept sample failures in that browser only. Stop both servers with Ctrl+C.

## Remaining limits

- Seventy-nine Python statements were not observed in the combined run. Live OpenF1 outages, changing external schemas, all possible corrupt files, operating systems, assistive technologies, and real mobile devices were not exhaustively tested.
- The API needs the core historical inputs and model to start. Restore those from the full archive if missing. A source checkout alone excludes data. The compressed files contain processed telemetry. Rebuilding the raw windows separately needs OpenF1 access.
- Browser width checks use desktop Chrome. For screenshots, see the previews accompanying the archive. Playback is approximate, markers may overlap and the historical forecasts do not establish an objectively fastest strategy.
- The current Starlette test client emits an httpx deprecation warning. The pinned versions passed. Recheck client compatibility on dependency upgrades.
