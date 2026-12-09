"""Live pipeline events for the architecture page (Server-Sent Events).

Every RAG stage endpoint publishes what it produced, tagged with the run id that
stage 1 creates and every later stage carries in its state. The architecture page
(`/architecture` in the frontend) subscribes to GET /rag/events, so a question
asked anywhere (the app, n8n, curl) is shown stage by stage as it happens.

The stage endpoints run in FastAPI's thread pool; subscribers are asyncio queues on
the server's event loop, so publishing hops threads with call_soon_threadsafe.
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import AsyncIterator, List, Optional, Set


class EventBus:
    def __init__(self, keep: int = 12):
        self._subs: Set[asyncio.Queue] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._lock = threading.Lock()
        self._last: List[dict] = []          # events of the most recent run (replayed to new subscribers)
        self._keep = keep

    def publish(self, run_id: str, stage: str, data: dict, ms: Optional[float] = None) -> None:
        ev = {"run_id": run_id, "stage": stage, "t": time.time(), "ms": ms, "data": data}
        with self._lock:
            # A new question starts with "image" (photo attached) or "understand" (no photo).
            # "understand" right after "image" belongs to the same question.
            starts_run = stage == "image" or (stage == "understand" and not (self._last and self._last[-1]["stage"] == "image"))
            self._last = ([] if starts_run else self._last) + [ev]
            self._last = self._last[-self._keep:]
            subs, loop = list(self._subs), self._loop
        if loop is None:
            return
        for q in subs:
            loop.call_soon_threadsafe(q.put_nowait, ev)

    def since(self, t: float) -> List[dict]:
        """Events of the current run newer than t (polling fallback for proxies that buffer SSE)."""
        with self._lock:
            return [ev for ev in self._last if ev["t"] > t]

    async def stream(self, max_seconds: float = 60) -> AsyncIterator[str]:
        """One subscriber. Ends after max_seconds (the browser's EventSource reconnects
        after `retry`), so an open page never blocks a server reload or shutdown."""
        self._loop = asyncio.get_running_loop()
        deadline = self._loop.time() + max_seconds
        q: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._subs.add(q)
            replay = list(self._last)
        try:
            yield "retry: 2000\n\n"
            for ev in replay:
                yield f"data: {json.dumps({**ev, 'replay': True})}\n\n"
            while (left := deadline - self._loop.time()) > 0:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=min(15, left))
                    yield f"data: {json.dumps(ev)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            with self._lock:
                self._subs.discard(q)


bus = EventBus()
