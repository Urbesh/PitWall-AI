import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pitwall.api import production as prod


class ReleaseTests(unittest.TestCase):
    def test_missing_bundle_and_broken_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with self.assertRaises(FileNotFoundError):
                list(prod.artifacts(path))
            (path / "index.html").write_text('<script src="/assets/index.js"></script>')
            (path / f"{next(iter(prod.main.REPLAYS))}.json.gz").write_bytes(b"invalid")
            with patch.object(prod, "TELEMETRY", path), self.assertRaises(OSError):
                list(prod.artifacts(path))

    def test_same_origin(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "assets").mkdir()
            js = path / "assets/app.js"
            js.write_text("console.log(1)")
            (path / "index.html").write_text('<script src="/assets/app.js"></script>')
            with TestClient(prod.create_app(path)) as c:
                for url in ("/", "/assets/app.js", "/ready", "/api/health", "/api/races"):
                    self.assertEqual(c.get(url).status_code, 200, url)
                for url in ("/health", "/api/missing", "/.env", "/%2e%2e/README.md"):
                    self.assertEqual(c.get(url).status_code, 404, url)
                self.assertEqual(c.post("/api/predict", json=dict(
                    session_key=9550, driver_number=1, lap_number=43)).status_code, 200)
                for body in (b"[" * 3000 + b"]" * 3000, b"\xff", b"9" * 7000):
                    response = c.post("/api/predict", content=body,
                                      headers={"content-type": "application/json"})
                    self.assertIn(response.status_code, (400, 422))
                self.assertEqual(c.post("/api/predict", content=b"x"*8193).status_code, 413)
                for i in range(7):
                    result = c.post("/api/simulate", json={"trials": 10},
                                    headers={"x-forwarded-for": f"192.0.2.{i}"})
                    self.assertEqual(result.status_code, 429 if i == 6 else 200)
                self.assertEqual(result.headers["retry-after"], "1")
                js.unlink()
                self.assertEqual(c.get("/ready").status_code, 503)
