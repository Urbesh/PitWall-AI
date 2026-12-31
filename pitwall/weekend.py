"""Start a local dashboard. Credentials stay in this Python process."""
from getpass import getpass
import socket
import sys
import threading
import time
import webbrowser

import requests
import uvicorn
from pitwall.api.production import app, DIST
from pitwall.api.weekend import feed


def run():
    if not (DIST / "index.html").is_file():
        raise SystemExit("Run npm --prefix frontend ci and npm --prefix frontend run build first.")
    check = "--check" in sys.argv
    live = not check and feed.source.configured()
    if not check and not live:
        print("PitWall AI    /    Race weekend")
        print("1    Austria 2024 recorded timing (no account)")
        print("2    Live weekend with OpenF1 subscriber access")
        live = input("Select 1 or 2 [1] ").strip() == "2"
        if live:
            feed.source.username = input("OpenF1 email ").strip()
            feed.source.password = getpass("OpenF1 password (hidden) ")
            if not feed.source.configured():
                raise SystemExit("Missing sign-in details.")
    server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False))
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", 8000))
        except OSError:
            sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        ready = threading.Event()

        def open_page():
            for _ in range(600):
                if server.started:
                    try:
                        with requests.Session() as client:
                            client.trust_env = False
                            if client.get(url+"ready", timeout=3).ok:
                                page = url + ("#weekend" if live else "#weekend-demo")
                                if check:
                                    client.get(url, timeout=3).raise_for_status()
                                    data = client.get(url+"api/weekend?demo=true", timeout=5).json()
                                    if (data["state"] != "demo" or len(data["cars"]) != 20
                                            or not data.get("advice", {}).get("plan")):
                                        print("Recorded race strategy unavailable.")
                                        server.should_exit = True
                                        return
                                    server.should_exit = True
                                ready.set()
                                print("Ready", page, flush=True)
                                if not check:
                                    webbrowser.open(page)
                                return
                    except requests.RequestException:
                        pass
                time.sleep(.2)
            server.should_exit = True

        threading.Thread(target=open_page, daemon=True).start()
        server.run(sockets=[sock])
        if not ready.is_set():
            raise SystemExit("Could not start the dashboard. Check the startup messages.")


if __name__ == "__main__":
    run()
