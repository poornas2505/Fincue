"""Request rate limiting.

Use ``rate_limit`` as a route dependency::

    @router.post("/login", dependencies=[Depends(rate_limit("auth", 5, 60))])

Counts are kept in Redis so every API process shares them. If Redis cannot be
reached the limiter falls back to counting in this process, so a Redis outage
never takes the API down and never switches the limits off.
"""
import hashlib
import logging
import math
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from fastapi import HTTPException, Request

from app.config import settings

logger = logging.getLogger(__name__)

# How long to leave Redis alone after it fails, before trying it again.
REDIS_RETRY_SECONDS = 30
# The in-process store is cleared of finished windows once it holds this many keys.
MEMORY_SWEEP_THRESHOLD = 10_000

# Adds one to the counter and starts the window on the first hit, in one step.
_INCREMENT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
  redis.call('PEXPIRE', KEYS[1], ARGV[1])
end
local ttl = redis.call('PTTL', KEYS[1])
if ttl < 0 then
  redis.call('PEXPIRE', KEYS[1], ARGV[1])
  ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""


class MemoryStore:
    """Fixed-window counters held in this process."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: Dict[str, Tuple[int, float]] = {}

    def hit(self, key: str, window_seconds: int) -> Tuple[int, float]:
        """Count one request. Returns (requests in this window, seconds until it resets)."""
        now = self._clock()
        with self._lock:
            count, resets_at = self._windows.get(key, (0, 0.0))
            if now >= resets_at:
                if len(self._windows) >= MEMORY_SWEEP_THRESHOLD:
                    self._windows = {k: v for k, v in self._windows.items() if v[1] > now}
                count, resets_at = 0, now + window_seconds
            count += 1
            self._windows[key] = (count, resets_at)
            return count, resets_at - now

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


class RedisStore:
    """Fixed-window counters held in Redis, shared by every API process."""

    def __init__(self, url: str):
        import redis

        self._client = redis.Redis.from_url(
            url, socket_connect_timeout=0.25, socket_timeout=0.25
        )
        self._script = self._client.register_script(_INCREMENT_SCRIPT)

    def hit(self, key: str, window_seconds: int) -> Tuple[int, float]:
        count, ttl_ms = self._script(keys=[key], args=[window_seconds * 1000])
        return int(count), int(ttl_ms) / 1000


class RateLimiter:
    """Counts requests in Redis when it is reachable, otherwise in this process."""

    def __init__(self, redis_url: Optional[str] = None):
        self._redis_url = redis_url
        self._redis: Optional[RedisStore] = None
        self._redis_retry_at = 0.0
        self.memory = MemoryStore()

    def hit(self, key: str, window_seconds: int) -> Tuple[int, float]:
        store = self._redis_store()
        if store is not None:
            try:
                return store.hit(key, window_seconds)
            except Exception as exc:
                logger.warning(
                    "Rate limiter cannot reach Redis (%s). Counting in this process for %ss.",
                    type(exc).__name__,
                    REDIS_RETRY_SECONDS,
                )
                self._redis_retry_at = time.monotonic() + REDIS_RETRY_SECONDS
        return self.memory.hit(key, window_seconds)

    def _redis_store(self) -> Optional[RedisStore]:
        if not self._redis_url or time.monotonic() < self._redis_retry_at:
            return None
        if self._redis is None:
            try:
                self._redis = RedisStore(self._redis_url)
            except Exception as exc:
                logger.warning("Rate limiter cannot set up Redis (%s).", type(exc).__name__)
                self._redis_retry_at = time.monotonic() + REDIS_RETRY_SECONDS
                return None
        return self._redis


limiter = RateLimiter(settings.redis_url)


def client_ip(request: Request) -> str:
    """The address the connection came from.

    X-Forwarded-For is not read here: any caller can set it, so trusting it
    would let them pick a new identity for every request. uvicorn does apply
    the header when the connection comes from this machine (its default
    --forwarded-allow-ips), which is how scripts/lan-https-proxy.js passes on
    the real address; that proxy overwrites whatever the caller sent. Any other
    reverse proxy in front of the API must overwrite the header too, and be
    listed in --forwarded-allow-ips.
    """
    return request.client.host if request.client else "unknown"


def _user_or_ip(request: Request) -> str:
    """The signed-in user when the request carries a valid token, otherwise the address."""
    from app.security import decode_access_token

    authorization = request.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        user_id = decode_access_token(authorization[len("Bearer "):].strip())
        if user_id:
            return f"user:{user_id}"
    return f"ip:{client_ip(request)}"


def check_rate_limit(scope: str, identity: str, limit: int, window_seconds: int) -> None:
    """Count one request for ``identity`` and raise 429 once it is over ``limit``.

    For limits that depend on something inside the request body, such as the
    email address being signed in to. Routes normally use ``rate_limit``.
    """
    if not settings.rate_limit_enabled:
        return
    # Hashed so the key has a fixed size and no caller-chosen characters.
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
    count, retry_after = limiter.hit(f"ratelimit:{scope}:{digest}", window_seconds)
    if count > limit:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )


def rate_limit(scope: str, limit: int, window_seconds: int, per: str = "ip"):
    """Build a dependency that allows ``limit`` requests per ``window_seconds``.

    ``scope`` names the bucket. Routes that share a scope share one allowance.
    ``per`` is "ip" to count by caller address, or "user" to count by signed-in
    user (falling back to the address when there is no valid token).
    """
    if per not in ("ip", "user"):
        raise ValueError("per must be 'ip' or 'user'")

    def dependency(request: Request) -> None:
        identity = _user_or_ip(request) if per == "user" else f"ip:{client_ip(request)}"
        check_rate_limit(scope, identity, limit, window_seconds)

    return dependency
