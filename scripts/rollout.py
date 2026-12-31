"""Run on the deployment host over SSH. Requires Python 3.10+ and Docker."""
import json
import re
import subprocess
import sys
import time
from urllib.request import urlopen


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=90).strip()


def wait_ready(port):
    for _ in range(60):
        try:
            with urlopen(f"http://127.0.0.1:{port}/ready", timeout=2) as response:
                if json.load(response).get("status") == "ready":
                    return
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError("New release failed readiness")


def deploy(image):
    if not re.fullmatch(r"pitwall:[0-9a-f]{40}", image):
        raise ValueError("Expected a commit-tagged image")
    current = "pitwall"
    backup = "pitwall-previous"
    args = ["--read-only", "--tmpfs", "/tmp:rw,size=128m", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit=256"]
    names = docker("ps", "-a", "--format", "{{.Names}}").splitlines()
    if backup in names:
        raise RuntimeError("Inspect the previous interrupted rollout before retrying")
    previous = current in names
    if previous:
        docker("rename", current, backup)
    try:
        if previous:
            docker("stop", backup)
        docker("run", "-d", "--name", current, "--restart", "unless-stopped",
               "-p", "127.0.0.1:8000:8000", *args, image)
        wait_ready(8000)
    except BaseException:
        if current in docker("ps", "-a", "--format", "{{.Names}}").splitlines():
            docker("rm", "-f", current)
        if previous:
            docker("rename", backup, current)
            docker("start", current)
            wait_ready(8000)
        raise
    if previous:
        docker("rm", backup)


if __name__ == "__main__":
    deploy(sys.argv[1])
