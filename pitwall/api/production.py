"""Serve the compiled dashboard and the historical API on one origin."""
from contextlib import asynccontextmanager
import gzip
from pathlib import Path
import re

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from pitwall.api import main
from pitwall.api.limits import ApiLimits
from pitwall.paths import DATA, MODEL, ROOT, TELEMETRY

DIST = ROOT / "frontend" / "dist"


def artifacts(dist: Path):
    index = dist / "index.html"
    assets = re.findall(r'"/(assets/[^"]+)"', index.read_text(encoding="utf-8"))
    if not any(name.endswith(".js") for name in assets):
        raise RuntimeError("Build the production dashboard first")
    yield index
    yield from (dist / name for name in assets)
    yield MODEL
    folder = main.archive.DIRECTORY
    keys = {s["session_key"] for s in main.archive.catalog().values()
            if s["session_name"] == "Race" and not s["is_cancelled"]}
    if (len(keys) != 70 or set(main.archive.reports()) != keys or
            set(main.archive.outlines()) != {str(k) for k in keys}):
        raise RuntimeError("Race calendar, circuit outlines and results disagree")
    for filename in ("index.json", "scores.json", "outlines.json"):
        yield folder / filename
    for key in keys:
        yield folder / f"{key}.json.gz"
    for report in ("backtest_summary", "lifespan_scores", "hybrid_errors", "pit_control_stops"):
        yield DATA / (report + ".csv")
    for session in main.REPLAYS:
        archive = TELEMETRY / f"{session}.json.gz"
        # Read to EOF to check gzip CRC without materializing all car samples.
        with gzip.open(archive) as stream:
            if not stream.read(1):
                raise RuntimeError(f"Empty replay {session}")
            while stream.read(65536):
                pass
        yield archive


def fingerprint(paths):
    result = {}
    for path in paths:
        stat = path.stat()
        if not path.is_file() or not stat.st_size:
            raise RuntimeError(f"Invalid release file {path.name}")
        result[path] = stat.st_size, stat.st_mtime_ns
    return result


def create_app(dist=DIST):
    @asynccontextmanager
    async def lifespan(site):
        site.state.files = fingerprint(artifacts(dist))
        main.scores()
        main.simulate(main.Duel(trials=100))
        async with main.startup(main.app):
            yield

    site = FastAPI(lifespan=lifespan, openapi_url=None)
    site.add_middleware(ApiLimits)

    @site.get("/ready")
    def ready():
        try:
            if fingerprint(site.state.files) == site.state.files:
                return {"status": "ready"}
        except (OSError, RuntimeError):
            pass
        return JSONResponse({"status": "unavailable"}, status_code=503)

    site.mount("/api", main.app)
    site.mount("/", StaticFiles(directory=dist, html=True, check_dir=False))
    return site


app = create_app()
