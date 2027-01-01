"""Smoke-test a deployed host or exercise a fresh local production server."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import requests

ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def smoke(url):
    def get(path):
        r = requests.get(url + path, timeout=15)
        r.raise_for_status()
        return r

    check("assets/" in get("/").text, "Missing built dashboard")
    check(get("/ready").json()["status"] == "ready", "Not ready")
    health = get("/api/health").json()
    check(health["replay_sessions"] == 70 and 5 <= health["sensor_sessions"] <= 70, "Missing replay sessions")
    races = get("/api/races?all_seasons=true").json()
    check(sum(r["sensors"] for r in races) == health["sensor_sessions"], "Inconsistent sensor coverage")
    check(Counter(r["year"] for r in races) == {2023:22,2024:24,2025:24}, "Incomplete seasons")
    check(len(get("/api/outline?session_key=7953").json()["points"]) >= 90, "Missing circuit")
    check(get("/api/backtest?session_key=9839").json()["rolling_n"] > 0, "Missing backtest")
    for route in ("predict", "strategy"):
        r = requests.post(url + "/api/" + route, timeout=15,
                          json=dict(session_key=9550, driver_number=1, lap_number=43))
        r.raise_for_status()
        if route == "predict":
            check(r.json()["target_lap"] == 48, "Bad forecast")
        else:
            check(r.json()["feasible_plans"] > 0, "No plan")


def stress(url):
    def simulate(i):
        start = time.monotonic()
        r = requests.post(url + "/api/simulate", timeout=30,
                          json={"seed": i, "trials": 50000})
        if r.status_code == 200:
            check(r.json()["outcomes"], "Missing simulation")
        else:
            check(r.status_code in (429, 503) and "Retry-After" in r.headers,
                  f"Unexpected response {r.status_code}")
        return r.status_code, time.monotonic() - start

    time.sleep(3)
    with ThreadPoolExecutor(max_workers=16) as pool:
        batch = [pool.submit(simulate, n) for n in range(48)]
        check(requests.get(url + "/api/health", timeout=5).ok, "Health check failed")
        results = [job.result() for job in batch]
    counts = Counter(code for code, _ in results)
    check(counts[200] and counts[429], "Expected both admission and throttling")
    print("48 requests at 16 concurrent clients", counts,
          "slowest accepted (s)", max(t for code, t in results if code == 200))
    time.sleep(2)
    check(simulate(99)[0] == 200, "Did not recover")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="Only run a smoke test against this host")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--all-sensors", action="store_true", help="Require all 70 local replay packs and validate every stream")
    args = parser.parse_args()
    if args.all_sensors and (args.url or not args.browser):
        parser.error("--all-sensors requires local --browser verification")
    env = dict(os.environ, PITWALL_VERIFY_ALL_SENSORS="1" if args.all_sensors else "0")
    if args.url:
        smoke(args.url.rstrip("/"))
        return
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    url = "http://127.0.0.1:" + port
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "pitwall.api.production:app",
                             "--port", port, "--no-access-log", "--no-proxy-headers"], cwd=ROOT)
    try:
        for _ in range(180):
            check(proc.poll() is None, "Server exited during startup")
            try:
                if requests.get(url + "/ready", timeout=1).ok:
                    break
            except requests.RequestException:
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError("Startup timed out")
        smoke(url)
        if args.browser:
            subprocess.run(["node", "tests/browser.test.cjs"], cwd=ROOT / "frontend",
                           env=dict(env, PITWALL_URL=url), check=True, timeout=600 if args.all_sensors else 180)
            subprocess.run(["node", "tests/archive-motion.mjs"], cwd=ROOT / "frontend",
                           env=dict(env, PITWALL_URL=url), check=True, timeout=600 if args.all_sensors else 180)
        stress(url)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


if __name__ == "__main__":
    main()
