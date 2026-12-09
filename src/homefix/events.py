"""Live pipeline events for the architecture page (Server-Sent Events, with a polling fallback).

Every RAG stage endpoint publishes what it produced, tagged with
  run_id  created by stage 1 and carried in the state through every later stage, and
  client  the anonymous id of the browser that asked (sent by the app, passed along by n8n),
so several people can ask at the same time: each architecture page follows its own questions
(or everyone's) and runs never mix. The bus keeps the last MAX_RUNS runs, each separately.

A photo search happens before stage 1, so it has no run id yet; it is stored as
"photo-<client>" and attached to that same client's next question.

The stage endpoints run in FastAPI's thread pool; subscribers are asyncio queues on the
server's event loop, so publishing hops threads with call_soon_threadsafe.
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import OrderedDict
from typing import AsyncIterator, List, Optional, Set

MAX_RUNS = 10
MAX_EVENTS_PER_RUN = 12


def photo_key(client: Optional[str]) -> str:
    return f"photo-{client or 'anon'}"


class EventBus:
    def __init__(self):
        self._subs: Set[asyncio.Queue] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._lock = threading.Lock()
        self._runs: "OrderedDict[str, List[dict]]" = OrderedDict()   # run_id -> events, oldest run first

    def publish(self, run_id: str, stage: str, data: dict, ms: Optional[float] = None,
                client: Optional[str] = None) -> None:
        ev = {"run_id": run_id, "stage": stage, "t": time.time(), "ms": ms, "client": client, "data": data}
        with self._lock:
            if stage == "understand":                       # adopt this client's pending photo search
                pending = self._runs.pop(photo_key(client), None)
                if pending and time.time() - pending[0]["t"] < 180:
                    self._runs[run_id] = pending
            events = self._runs.setdefault(run_id, [])
            events.append(ev)
            del events[:-MAX_EVENTS_PER_RUN]
            self._runs.move_to_end(run_id)
            while len(self._runs) > MAX_RUNS:
                self._runs.popitem(last=False)
            subs, loop = list(self._subs), self._loop
        if loop is None:
            return
        for q in subs:
            loop.call_soon_threadsafe(q.put_nowait, ev)

    def _all(self) -> List[dict]:
        return sorted((ev for evs in self._runs.values() for ev in evs), key=lambda e: e["t"])

    def since(self, t: float) -> List[dict]:
        """Events newer than t, all runs (polling fallback for proxies that buffer SSE)."""
        with self._lock:
            return [ev for ev in self._all() if ev["t"] > t]

    async def stream(self, max_seconds: float = 60) -> AsyncIterator[str]:
        """One subscriber. Ends after max_seconds (the browser's EventSource reconnects
        after `retry`), so an open page never blocks a server reload or shutdown."""
        self._loop = asyncio.get_running_loop()
        deadline = self._loop.time() + max_seconds
        q: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._subs.add(q)
            replay = self._all()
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
