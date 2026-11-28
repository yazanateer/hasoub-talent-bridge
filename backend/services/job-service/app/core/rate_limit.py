"""A per-address request limit for the public job routes (public-job-board 4.5).

A fixed one-minute window per client address, held in process memory. With
several tasks the limit applies per task; a global limit, if needed, belongs to
the load balancer (infra-baseline). The table is bounded: windows older than the
current minute are dropped whenever the minute changes.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from app.core.clock import Clock, utcnow

UNKNOWN_CLIENT = "unknown"


def client_address(peer: str | None, forwarded_for: str | None, trusted_hops: int) -> str:
    """The caller's address: the socket peer, or with ``trusted_hops`` proxies in
    front, the address that many hops back in ``X-Forwarded-For``."""
    if trusted_hops > 0 and forwarded_for:
        hops: Sequence[str] = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        if len(hops) >= trusted_hops:
            return hops[-trusted_hops]
    return peer or UNKNOWN_CLIENT


@dataclass
class RateLimiter:
    limit_per_minute: int
    clock: Clock = utcnow
    _minute: int = -1
    _counts: dict[str, int] = field(default_factory=dict)

    def hit(self, key: str) -> int | None:
        """Count one request; None when allowed, else the seconds to wait."""
        now: datetime = self.clock()
        minute = int(now.timestamp() // 60)
        if minute != self._minute:
            self._minute = minute
            self._counts = {}
        count = self._counts.get(key, 0) + 1
        self._counts[key] = count
        if count > self.limit_per_minute:
            return max(1, 60 - int(now.timestamp() % 60))
        return None

    @property
    def tracked(self) -> int:
        return len(self._counts)
