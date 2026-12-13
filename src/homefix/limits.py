"""Basic limits for when HomeFix is shared over a public link: an in-memory rate limiter per visitor.

Behind a Cloudflare tunnel every request reaches the API from localhost, so the visitor is taken from
Cloudflare's CF-Connecting-IP header (or X-Forwarded-For), falling back to the socket address.
In-memory = per API process, reset on restart: enough to stop accidental floods, not a security boundary.
"""
from __future__ import annotations

import collections
import threading
import time
from typing import Mapping, Optional


class RateLimited(Exception):
    def __init__(self, wait_minutes: int):
        super().__init__(f"Too many requests: please wait about {wait_minutes} minute{'s' if wait_minutes > 1 else ''} and try again.")
        self.wait_minutes = wait_minutes


class Limiter:
    def __init__(self):
        self._hits = collections.defaultdict(collections.deque)
        self._lock = threading.Lock()

    def hit(self, bucket: str, who: str, limit: int, window_s: int = 600, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits[f"{bucket}:{who}"]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                raise RateLimited(int(window_s - (now - q[0])) // 60 + 1)
            q.append(now)


def visitor(headers: Mapping[str, str], client_host: Optional[str]) -> str:
    return (headers.get("cf-connecting-ip") or headers.get("x-forwarded-for", "").split(",")[0].strip()
            or client_host or "local")
