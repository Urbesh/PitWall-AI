import asyncio
import unittest
from pitwall.api.limits import ApiLimits, Buckets


class RateTests(unittest.TestCase):
    def test_capacity_and_refill(self):
        now = [0]
        pool = Buckets(2, 1, capacity=2, clock=lambda: now[0])
        self.assertEqual([pool.allow("a") for _ in range(3)], [True, True, False])
        self.assertTrue(pool.allow("b"))
        for i in range(10000):
            self.assertFalse(pool.allow(i))
        self.assertEqual(len(pool.clients), 2)
        now[0] = 1
        self.assertTrue(pool.allow("a"))
        now[0] = 2
        self.assertTrue(pool.allow("c"))


class AdmissionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.gate = asyncio.Event()

        async def app(scope, receive, send):
            await self.gate.wait()
            await send({"status": 200})

        self.limit = ApiLimits(app, max_jobs=1, timeout=0.05)

    async def call(self, chunks=(b"{}",), path="simulate", ip="a"):
        output = []
        items = list(chunks)

        async def receive():
            if not items:
                await asyncio.sleep(2)
            chunk = items.pop(0)
            if chunk is None:
                return {"type": "http.disconnect"}
            return {"type": "http.request", "body": chunk, "more_body": bool(items)}

        async def send(message):
            if "status" in message:
                output.append(message["status"])

        await self.limit({"type": "http", "method": "POST",
                          "path": "/api/" + path, "client": (ip, 1)}, receive, send)
        return output

    async def test_streaming_and_timeout(self):
        self.gate.set()
        self.assertEqual(await self.call([b"x"*8192]), [200])
        self.assertEqual(await self.call([b"x"*8192, b"y"]), [413])
        self.assertEqual(await self.call([]), [408])
        self.assertEqual(await self.call([None]), [])
        self.assertEqual((self.limit.active, self.limit.running), (0, 0))

    async def test_contention_cancel_and_recovery(self):
        first = asyncio.create_task(self.call())
        await asyncio.sleep(0)
        self.assertEqual(await self.call(ip="b"), [503])
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        self.gate.set()
        self.assertEqual([await self.call() for _ in range(6)], [[200]]*5 + [[429]])
        self.assertEqual(await self.call(path="health"), [200])
        self.assertEqual(await self.call(ip="c"), [200])
        self.assertEqual((self.limit.active, self.limit.running), (0, 0))
