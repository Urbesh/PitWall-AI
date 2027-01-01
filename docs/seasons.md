# Three seasons of PitWall AI

Select **Season** and **Grand Prix** above any analysis screen. Switching tabs carries the selection over. Switching seasons keeps the same event where possible, otherwise the first race is selected. Race Weekend has its own live feed and practice, qualifying, sprint and race archive. Cancelled events do not enter the race lists.

## What the screens measure

- **Race Strategy** uses the archive timing tower. Choose a leader lap, focus driver, assumed pit loss and flag scenario. The five original telemetry races also offer the original checkpoint analysis. Use **Explore every lap** to switch to archive mode. The frozen model needs recent clean laps on dry tyres. The clock, field position, weather, pit events and tyre state are limited to the selected time. The recorded race length is known. Historical traffic gaps are unavailable.
- **Race Replay** uses 70 race timelines. Austria, Hungary, Monza, Baku and Singapore in 2024 have archived car telemetry. For the remaining 65 races, OpenF1 positions from a single flying lap trace the circuit. The animation uses the reference lap to estimate sector distances, interpolates between valid sector boundaries and falls back to lap times. It cannot reconstruct exact braking, overtakes or GPS. Missing timing can leave gaps. A driver marked DNF in results is shown as retired after their last completed lap. Exact retirement time may differ.

### Pit visits and suspensions

Choose a pit visit to pause at entry and reset speed to 1×. For Japan 2023, select Pérez, pit lap 13, then seek to 00:30:00. He remains in the garage until near 01:09:11, returns to the circuit and later retires.

The five sensor replays retain measured positions and use fresh speed readings for stationary status. Other races use a dashed illustrative pit lane from 97.5% to 3.5% of the lap. Pit exit timestamps and durations define visits where available. Missing visits inferred from out-laps use an estimated window from six seconds before the crossing to sixteen seconds after. Six early 2023 races lack pit timestamps. Partial or inconsistent records can be omitted.

The box is placed halfway through simulated transit. When a tyre stint changes and no service time exists, the simulation allows an illustrative 2.5 seconds for visits lasting at least 15 seconds. Other visits with no recorded service can pass straight through. Visits longer than three minutes reserve ten seconds on each side for movement. Nearby track red flags distinguish suspensions from garage stays. Long interrupted laps with incomplete pit feeds reserve two minutes for driving. These are playback assumptions and do not modify predictions or recorded lap times.

Run the production verification with the --browser option after building the frontend. It includes Chrome checks and a sweep of all race responses through the TypeScript replay engine.

- **Duel Simulator** finds a common four-lap window with broad same-set coverage, preferring a window near midrace. The original 2024 Bahrain target is lap 25. Only drivers with sufficient observations are selectable. The simulator removes assumed tyre wear and fresh-compound offsets from the median pace, then applies the observed tyre ages and a hypothetical stop for mediums. The wet 2024 São Paulo race uses intermediates with an illustrative wear rate. Pit variability uses the whole event's centred pit durations clipped to three seconds, falling back to ±0.5 seconds or zero when fewer than four observations exist. Both cars incur the same base pit cost. Changes in driver focus preserve the physical starting gap. This is a retrospective scenario with shared assumptions, not a predicted race result.
- **Backtests** samples the race every four leader laps starting at lap eight. It compares the frozen model with repeating the last lap where five further laps are observable on the same tyres, without intervening rain, pit stops or flagged periods. An independent calculation compares a rolling three-lap median against the lap five laps ahead on continuous stints in any weather. The two sample sets differ. At most one eligible driver per checkpoint contributes to the pit-call comparison. A box call means a stop within three laps under a 22-second loss assumption. Staying out is common, so high agreement alone does not demonstrate good strategy. The scores cover 62 races with eligible XGBoost samples, 57 with pit comparisons, and all 70 with rolling baselines. Missing scores are not zeroes.

The original 2024 model and validation benchmarks remain unchanged. Some races contributed to model development and 2023 precedes training. These are retrospective checks, not a multi-season walk-forward evaluation.

## Reproduction and endpoints

Use Python 3.12 and the locked environment from the repository root. Data from [OpenF1](https://openf1.org/docs/) is bundled for offline browsing. The scripts below rebuild the source batches, missing outlines, and reports respectively. Keep the downloaded batches outside version control. Only the first two steps need network access.

~~~powershell
uv run python -m scripts.build_weekends
uv run python -m scripts.build_outlines
uv run python -m scripts.score_weekends
uv run python -m unittest discover
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
uv run python scripts/verify_release.py --browser
~~~

The production service mounts paths below under /api. Use GET /races?all_seasons=true for the shared calendar. GET /races retains the original lesson schedule. Use GET /weekend?archive=7953&checkpoint=30 for recorded strategy. GET /replay, /outline, /backtest and /simulate accept session_key. POST /simulate accepts session_key, focus, opponent, gap_ms, trials and seed. The original /predict and /strategy checkpoint endpoints and /telemetry remain limited to the five sensor replays. The release check verifies both replay counts.
