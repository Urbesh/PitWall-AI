# Lesson 22 · Reconstruct a circuit from recorded car positions

## 1. Start with the dashboard

Extract the archive and open PitWall-AI in VS Code. Use Python 3.12 with uv and Node.js with npm. In the first terminal run

```powershell
uv sync --frozen
uv run python -m uvicorn pitwall.api.main:app --reload
```

In a second terminal starting in the project folder run

```powershell
cd frontend
npm ci
npm run dev
```

Open the Vite URL and choose **Race replay → Austria → #1 → L43**. The replay opens at the end of lap 43, so the lap counter has advanced to 44. Set playback to 1×. Watch the speed trace as throttle drops and braking begins. Pause, then switch drivers without moving the clock. The 15-second chart uses the newly selected driver's history.

## 2. Read the two data streams

The [OpenF1 documentation](https://openf1.org/docs/) describes the location and car_data channels. See [fetch_telemetry.py](../pitwall/data/fetch_telemetry.py). The public API limits response sizes, so windows divides each race into ten-minute periods. Each window includes its start and excludes its end. The cache lets you resume after an interrupted download.

The archive already contains the processed data. To rebuild from OpenF1, use the following optional commands from the project root. They require network access for missing windows and space for several hundred MB of raw data.

```powershell
uv run python -m pitwall.data.fetch_telemetry
uv run python -m pitwall.data.telemetry
```

The first script stores raw windows in .telemetry-cache. The second reads them and writes one data/telemetry/SESSION_KEY.json.gz file per session. Run `uv run python -m pitwall.data.telemetry 9550` to rebuild only Austria. Restart the application and refresh the browser after rebuilding.

## 3. Put every driver on the same clock

In [telemetry.py](../pitwall/data/telemetry.py), build finds the earliest recorded lap start for the session. This matches the origin used by timeline in api.py. read_streams converts UTC dates to elapsed milliseconds and indexes each channel by driver number and timestamp. Repeated timestamps keep the last row. The arrays are sorted for binary search.

| Stream | Stored row |
| --- | --- |
| xy | elapsed ms, screen x, screen y |
| sensors | elapsed ms, km/h, throttle %, brake flag, gear, rpm |

Location and car data arrive at independent times. Matching row 500 to row 500 would put unrelated moments together. Values outside 0–100 for throttle display as missing. Brake is a binary indicator. The bar cannot measure pedal pressure.

## 4. Draw a real lap

In reference_lap we try laps in order of lap duration. We skip opening laps, pit entries and out-laps. We require at least 100 samples, no time gap over 1.2 seconds and no segment longer than 2.5% of the total sampled path, including the closing segment. These are quality filters chosen for this lesson. The selected car and lap appear below each map.

In project we try rotations from 0 to 180 degrees. For each orientation we compute how much we can enlarge the route while keeping it inside a 530 by 285 area. The smaller of the width and height scale factors preserves the shape. We flip the vertical axis for SVG, centre the result and apply exactly the same transform to every driver. Only display coordinates are saved in the processed file.

The rotation is chosen for screen fit. The displayed orientation may differ from broadcast maps. The reference lap is an offline visual layer and can come from later in the race. No reference coordinates or future sensor readings enter the XGBoost or strategy inputs.

## 5. Synchronise the animation

Open [Telemetry.tsx](../frontend/src/replay/Telemetry.tsx). latest uses binary search to find the last sample at or before the replay time. position interpolates between nearby recorded points for smooth movement. For a timestamp halfway between two samples, the marker is halfway between their projected coordinates. We hide it if the gap exceeds 1.2 seconds. The previous replay's lap coverage still controls when a car appears or ends.

For sensor readings we only look backwards. At Austria's lap 43 crossing the elapsed time is 3,048,318 ms.

| Car 1 sample | Speed | Use it? |
| --- | --- | --- |
| 3,048,173 ms | 277 km/h | Yes, 145 ms earlier |
| 3,048,333 ms | 279 km/h | No, 15 ms later |

The dashboard shows 277 km/h, gear 7, 11,014 RPM, 100% throttle and brake off. A sample older than one second goes blank. The speed trace breaks across gaps over one second.

## 6. Follow the request and test it

[api.py](../pitwall/api/main.py) serves GET /telemetry?session_key=9550 as gzip-compressed JSON. [RaceReplay.tsx](../frontend/src/replay/RaceReplay.tsx) fetches the session alongside the lap data. The browser decompresses the payload and updates the display locally. When a telemetry request fails the earlier schematic replay is labelled and the sensor panel is hidden.

From the project root run `uv run python -m unittest discover`. From frontend run `npm test` and `npm run build`. Try changing the 15-second chart to 30 seconds. Update the lookback, x-axis divisor and text together. The test for the Austria checkpoint should still pass.

OpenF1 positions are approximate. Use these views to study progress and changes in speed. They cannot resolve exact lateral placement, racing lines or contact between cars. The model remains a historical checkpoint model.
 

[Development journal](progress.md) · [Notebook index](../notebooks/README.md)
