"""In-memory rate limits for the AI agent.

Every agent question costs money, so the agent is limited per visitor (per session)
and in total (per server). A sliding window counts requests over the last N seconds.

This keeps state in the API process, which is right for one backend container.
With several backend replicas, the counters would move to a shared store such as Redis.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    name: str
    limit: int
    window_seconds: int
    per_session: bool  # False = one shared budget for the whole server


class RateLimited(Exception):
    def __init__(self, rule: Rule, retry_after: int):
        self.rule = rule
        self.retry_after = max(1, retry_after)
        super().__init__(rule.name)


class AgentRateLimiter:
    def __init__(self, per_session_per_minute: int, per_session_per_day: int, global_per_day: int,
                 clock=time.monotonic):
        self.rules = [
            Rule("per-minute limit", per_session_per_minute, 60, True),
            Rule("daily limit", per_session_per_day, 86400, True),
            Rule("server-wide daily limit", global_per_day, 86400, False),
        ]
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def check_and_record(self, session: str) -> None:
        """Raise RateLimited if any rule is exhausted; otherwise count this request."""
        now = self._clock()
        with self._lock:
            windows = []
            for rule in self.rules:
                key = (rule.name, session if rule.per_session else "*")
                hits = self._hits.setdefault(key, deque())
                while hits and hits[0] <= now - rule.window_seconds:
                    hits.popleft()
                if len(hits) >= rule.limit:
                    raise RateLimited(rule, int(hits[0] + rule.window_seconds - now) + 1)
                windows.append(hits)
            # Only count the request once every rule has room, so a refused request costs nothing.
            for hits in windows:
                hits.append(now)
            self._prune(now)

    def _prune(self, now: float) -> None:
        # Drop sessions whose windows are empty so memory doesn't grow forever.
        if len(self._hits) > 10000:
            longest = max(r.window_seconds for r in self.rules)
            for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - longest]:
                del self._hits[key]
