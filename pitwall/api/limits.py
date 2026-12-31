"""Single-process admission control. Run one event loop per worker."""
import asyncio
from collections import OrderedDict
from time import monotonic

from starlette.responses import JSONResponse


class Buckets:
    """Bound memory and reject new identities when all entries are active."""

    def __init__(self, burst, rate, capacity=4096, clock=monotonic):
        self.burst, self.rate = burst, rate
        self.capacity, self.clock = capacity, clock
        self.clients = OrderedDict()

    def allow(self, key):
        now = self.clock()
        while self.clients:
            _, last = next(iter(self.clients.values()))
            if now - last < self.burst / self.rate:
                break
            self.clients.popitem(last=False)
        if key not in self.clients and len(self.clients) >= self.capacity:
            return False
        tokens, last = self.clients.pop(key, (self.burst, now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        accepted = tokens >= 1
        self.clients[key] = (tokens - int(accepted), now)
        return accepted


class ApiLimits:
    def __init__(self, app, max_active=16, max_jobs=2, timeout=5):
        self.app = app
        self.requests = Buckets(120, 10)
        self.jobs = Buckets(6, 1)
        self.plans = Buckets(16, 2)
        self.active = self.running = 0
        self.max_active, self.max_jobs, self.timeout = max_active, max_jobs, timeout

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"].rstrip("/")
        if not path.startswith("/api/") or path == "/api/health":
            return await self.app(scope, receive, send)

        async def reject(status, reason):
            headers = {"Retry-After": "1"} if status in (429, 503) else {}
            await JSONResponse({"detail": reason}, status, headers)(scope, receive, send)

        client = (scope.get("client") or ("unknown",))[0]
        job = path in ("/api/simulate", "/api/strategy", "/api/weekend")
        budget = self.jobs if path == "/api/simulate" else self.plans
        if not self.requests.allow(client) or (job and not budget.allow(client)):
            return await reject(429, "Request limit reached. Retry shortly.")
        if self.active >= self.max_active or (job and self.running >= self.max_jobs):
            return await reject(503, "Server busy. Retry shortly.")
        self.active += 1
        self.running += job
        try:
            if scope["method"] == "POST":
                body = bytearray()
                try:
                    async with asyncio.timeout(self.timeout):
                        while True:
                            event = await receive()
                            if event["type"] == "http.disconnect":
                                return
                            chunk = event.get("body", b"")
                            if len(body) + len(chunk) > 8192:
                                return await reject(413, "Request exceeds 8192 bytes.")
                            body.extend(chunk)
                            if not event.get("more_body"):
                                break
                except TimeoutError:
                    return await reject(408, "Request timed out.")

                original = receive
                pending = True

                async def replay():
                    nonlocal pending
                    if pending:
                        pending = False
                        return {"type": "http.request", "body": bytes(body)}
                    return await original()

                receive = replay
            await self.app(scope, receive, send)
        finally:
            self.active -= 1
            self.running -= job
