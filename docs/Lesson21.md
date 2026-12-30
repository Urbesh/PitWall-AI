# Lesson 21 · One clock, twenty cars

The schematic replay described here is the fallback when telemetry is unavailable. [Lesson 22](Lesson22.md) explains the current primary map.

## 1. Run the app

Extract the entire project and open PitWall-AI in VS Code. Use Python 3.12, uv and Node with npm as in Lesson 20. In the first terminal run

```powershell
uv sync --frozen
uv run python -m uvicorn pitwall.api.main:app --reload
```

Open a second terminal in the same folder and run

```powershell
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints, usually http://localhost:5173. Choose **Race replay**. The replay opens paused at the first available model checkpoint for the first car. Press Restart for the beginning. Use Ctrl+C in both terminals to stop.

## 2. Follow a real timing record

Open [the Austria response](http://127.0.0.1:8000/replay?session_key=9550) and [api.py](../pitwall/api/main.py). Find timeline. Each session uses the earliest lap start as time zero. The end of each completed lap becomes an integer number of milliseconds from that origin. Car 1 finishes Austria lap 43 at 3,048,318 ms. The clock displays 00:50:48 and the car is entering lap 44. The strategy model can now see lap 43.

A recorded start and the previous finish can disagree by fractions of a second. For consecutive laps we use the previous finish to keep one continuous timeline. Incomplete laps are omitted. A car disappears when no timed lap covers the current instant. Timing ended does not establish why a car stopped recording laps.

## 3. Convert time into a marker

Open [engine.ts](../frontend/src/replay/engine.ts). In frame, left and right narrow the search for the first lap ending after the clock. This binary search lets dragging backwards work without undoing events. At the exact finish, the <= comparison moves the previous lap into the completed set.

```ts
const fraction = (time - active.start_ms) / (active.end_ms - active.start_ms)
```

For a 70-second lap, 35 seconds after its start gives 0.5. In [RaceReplay.tsx](../frontend/src/replay/RaceReplay.tsx), Circuit samples 2,000 points along the SVG loop once per circuit. A fraction of 0.5 selects point 1,000. The selected driver draws last so its marker stays visible. Closely spaced markers can overlap. Use the roster to select any driver.

We assume constant progress over a lap. A pit lap spreads its delay across the loop. The paths are hand-drawn schematics. Use the display to study timing and strategy. It cannot establish an exact corner location, overtake or race order.

## 4. Animate the whole field

In Player, requestAnimationFrame supplies a timestamp. Subtract the previous timestamp and multiply by the speed setting. At 10×, 16 milliseconds advance the race by 160 milliseconds. Every car reads the same clock. Selecting another driver leaves the clock alone. The effect cancels the old animation on pause, speed changes and unmount.

Try 1× and 60×. Drag the slider to pause and seek. The arrow buttons jump to the previous or next recorded finish for the selected car. Play at the end starts over.

## 5. Rewind a tyre change

Select Austria and car 1. Click Pit L23. The next lap uses H for hard. Press Previous lap and the roster returns to M for medium. The pit shortcuts show the entering and following compounds. A question mark indicates missing following timing. Tyres are assigned at lap boundaries, so these changes approximate the moment of service.

## 6. Compare a prediction with a recorded stop

Select L43. The model recommended lap 50 for mediums. The next recorded stop is lap 51. The difference is one lap. This comparison alone cannot tell us which strategy would have been faster.

Checkpoints are filtered by end_ms <= time. The last completed eligible checkpoint selects the strategy request. Its key includes the driver and checkpoint so animation frames do not repeatedly call XGBoost. Rewind before L43 and the call disappears. Each displayed call is a historical snapshot. Pit and checkpoint shortcuts intentionally reveal future navigation targets. The strategy request sends only session, driver and completed lap.

## 7. Check your work

From the project root run `uv run python -m unittest discover`. The replay tests check the five sessions, chronological boundaries, checkpoint eligibility, unsupported sessions and Austria's lap 43 timestamp. In frontend run `npm run build` to type-check and bundle.

Exercise: Add 20 to the speed array in Player. Verify that five seconds of playback advances roughly 100 seconds on the race clock. Then switch drivers during playback and check that the clock continues.
 

[Development journal](progress.md) · [Notebook index](../notebooks/README.md)
