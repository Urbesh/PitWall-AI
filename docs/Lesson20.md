# Lesson 20 · Build the PitWall dashboard

The first exercise follows one click from a React dropdown to XGBoost and back to a chart. Use the full Lesson 20 project because the forecast now includes recorded lap history.

## 1. Launch two local processes

Extract the archive. Open the PitWall-AI folder in VS Code. Use Python 3.12, uv and Node.js 22.12+ or the tested Node.js 20.20.2. Run these commands in the project folder.

```powershell
uv sync --frozen
uv run python -m uvicorn pitwall.api.main:app --reload
```

Leave it running. In another terminal starting in the same folder, run

```powershell
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints, normally http://localhost:5173. Ctrl+C stops each process. If the page reports a request error, check http://127.0.0.1:8000/health and press Retry. The Vite development and preview servers forward /api to FastAPI. A separate production host would need an equivalent proxy.

## 2. Find the React entry point

Open [main.tsx](../frontend/src/main.tsx) and start at the bottom. createRoot connects App to the empty root element in [index.html](../frontend/index.html). JSX is the HTML-like syntax inside TypeScript. A component is a function that returns part of the interface.

In App, useState(0) returns the selected tab index and a setter. A button calls setTab(i). React runs App again and renders Strategy, RaceReplay, Duel or Backtests. Try clicking each tab. Switching tabs unmounts the previous view, so its controls reset.

## 3. Understand the data contract

In [api.ts](../frontend/src/services/api.ts), Point describes the JSON body. Each property is a number. TypeScript can catch a misspelled field during compilation. FastAPI validates actual incoming requests. The generic api<T> tells TypeScript what response the caller expects. The validateResponse function checks the received JSON before components use it.

Without a body fetch sends GET. Supplying a body sets POST and JSON.stringify converts the object to JSON. [vite.config.ts](../frontend/vite.config.ts) strips /api from the beginning of the URL before forwarding the request.

## 4. Follow a selection

In [Strategy.tsx](../frontend/src/views/Strategy.tsx) the selected session controls the driver request. Each driver supplies an eligible_laps array. The component falls back to the first eligible lap if a previous choice is unavailable. A native select returns text, so Select calls Number before saving it in state.

Open Chrome DevTools → Network → Fetch/XHR. Select Austria, car 1, lap 43. Look at the request payload for predict and strategy.

```json
{"session_key":9550,"driver_number":1,"lap_number":43}
```

Result uses Promise.all to start the two independent requests together. [Load](../frontend/src/components/Load.tsx) owns loading, error and retry states. The key changes with the checkpoint, so React replaces the previous panel and its effect cleanup calls abort. This keeps a slow, older response from replacing a newer selection. When reusing Load, change its key whenever the request inputs change.

## 5. Read the charts

In [api.py](../pitwall/api/main.py), startup keeps three timing columns per replay. predict filters to the selected driver and laps 34 through 43 for this example. Only positive recorded durations are returned. No later time enters the history.

Pace maps lap numbers to horizontal SVG positions. The vertical coordinate decreases for larger times because SVG starts at the top left. The scale adjusts to the displayed range. Hover over white points for exact times. The dashed segment connects the last observation to one estimate five laps ahead. The model makes no separate estimates for the intervening laps.

The raw forecast is 70.97656 seconds. The clock helper turns it into 1:10.977. The change of +0.073 seconds indicates a slower lap. The prediction assumes clear running on the same tyres.

The strategy bar uses CSS flex proportions. Hard tyres cover 50 − 43 = 7 more laps and mediums cover 71 − 50 = 21. That gives 25% and 75% of the remaining distance. The 21-second stop cost is a modelling assumption.

## 6. Test the edge cases

- Select Hungary, car 18, lap 42. The strategy request returns HTTP 409. The model can still forecast lap pace.
- In Duel simulator, move the starting gap from 1.8 seconds to 0 and run the simulation. The results caption identifies the gap used for the displayed run. The seed stays fixed. The probability refers to being ahead at lap 30 in the hypothetical Bahrain duel.
- Open Backtests. Compare prediction error with repeating the current lap. Compare fixed and adaptive F1 scores. Here F1 is the classification metric combining precision and recall.
- In [style.css](../frontend/src/styles/style.css), change the --red variable and save. Vite updates the interface. Undo to restore the palette.

## 7. Verify your changes

In frontend run `npm run build` for TypeScript checking and a production bundle. Run `npm run preview` with FastAPI still running to inspect that bundle. From the project root run `uv run python -m unittest discover` for the Python tests.

For a small coding exercise, add a fourth value in Pace that displays f.compound. Check the result on both a phone-sized window and a desktop. The tyre shown should match the first entry of the proposed strategy.
 

[Development journal](progress.md) · [Notebook index](../notebooks/README.md)
