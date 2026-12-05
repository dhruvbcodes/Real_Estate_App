"""What gets as far as a route: a small request body, and only so many requests at once.

Routes run on the framework's thread pool (40 threads by default), and a request waiting for a
computation holds a thread. Without a cap, a flood queues for threads with no time limit and
/health waits behind it. The excess waits here instead, holding no thread, and is turned away
if no place comes free in a moment.
"""
from __future__ import annotations

import threading

import anyio
from fastapi.responses import JSONResponse

MAX_BODY_BYTES = 64 * 1024  # the largest plot the tool accepts, with its road sides, is under 20 KB
MAX_IN_FLIGHT = 32  # below the thread pool's size, so /health always finds a thread
QUEUE_WAIT_S = 2.0  # long enough to ride out a burst of ordinary plots
QUEUE_POLL_S = 0.02


def error_response(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status, headers=headers)


class Guard:
    def __init__(self, app, max_in_flight: int = MAX_IN_FLIGHT, queue_wait_s: float = QUEUE_WAIT_S,
                 max_body_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.queue_wait_s = queue_wait_s
        self.max_body_bytes = max_body_bytes
        self.slots = threading.BoundedSemaphore(max_in_flight)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        body = bytearray()
        more = True
        while more:  # counted as it arrives: a declared length can be missing or wrong
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > self.max_body_bytes:
                refusal = error_response(413, "too_large", "The request is too large.")
                return await refusal(scope, receive, send)
        if not await self._place():
            refusal = error_response(503, "busy", "The server is busy. Try again in a moment.", {"Retry-After": "2"})
            return await refusal(scope, receive, send)
        unread = [{"type": "http.request", "body": bytes(body), "more_body": False}]

        async def replay():
            return unread.pop() if unread else await receive()

        try:
            await self.app(scope, replay, send)
        finally:
            self.slots.release()

    async def _place(self) -> bool:
        """Take a place, waiting on the event loop. Polled, because the semaphore is not tied to one loop."""
        give_up = anyio.current_time() + self.queue_wait_s
        while not self.slots.acquire(blocking=False):
            if anyio.current_time() >= give_up:
                return False
            await anyio.sleep(QUEUE_POLL_S)
        return True
