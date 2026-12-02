"""Rate limiter behaviour."""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import rate_limit
from app.rate_limit import MemoryStore, RateLimiter, rate_limit as limit
from app.security import create_access_token
import uuid


def make_client():
    app = FastAPI()

    @app.post("/login", dependencies=[Depends(limit("auth", 3, 60))])
    def login():
        return {"ok": True}

    @app.post("/register", dependencies=[Depends(limit("auth", 3, 60))])
    def register():
        return {"ok": True}

    @app.post("/sync", dependencies=[Depends(limit("sync", 2, 3600, per="user"))])
    def sync():
        return {"ok": True}

    @app.get("/open")
    def unlimited():
        return {"ok": True}

    return TestClient(app)


def bearer():
    return {"Authorization": f"Bearer {create_access_token(uuid.uuid4())}"}


def test_allows_requests_up_to_the_limit_then_returns_429():
    client = make_client()
    assert [client.post("/login").status_code for _ in range(3)] == [200, 200, 200]
    blocked = client.post("/login")
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Too many requests. Please try again later."}
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60


def test_routes_with_the_same_scope_share_one_allowance():
    client = make_client()
    for _ in range(3):
        assert client.post("/login").status_code == 200
    assert client.post("/register").status_code == 429


def test_different_scopes_and_unlimited_routes_are_unaffected():
    client = make_client()
    for _ in range(4):
        client.post("/login")
    assert client.post("/sync", headers=bearer()).status_code == 200
    assert all(client.get("/open").status_code == 200 for _ in range(20))


def test_per_user_limits_count_each_user_separately():
    client = make_client()
    alice, bob = bearer(), bearer()
    assert [client.post("/sync", headers=alice).status_code for _ in range(3)] == [200, 200, 429]
    assert client.post("/sync", headers=bob).status_code == 200


def test_per_user_limits_fall_back_to_the_address_without_a_valid_token():
    client = make_client()
    forged = {"Authorization": "Bearer not-a-real-token"}
    codes = [client.post("/sync", headers=forged).status_code for _ in range(2)]
    codes.append(client.post("/sync").status_code)
    assert codes == [200, 200, 429]


def test_a_forwarded_for_header_does_not_buy_a_new_allowance():
    client = make_client()
    codes = [
        client.post("/login", headers={"X-Forwarded-For": f"10.0.0.{n}"}).status_code
        for n in range(4)
    ]
    assert codes == [200, 200, 200, 429]


def test_the_window_resets():
    now = [1000.0]
    store = MemoryStore(clock=lambda: now[0])
    assert [store.hit("k", 60)[0] for _ in range(3)] == [1, 2, 3]
    now[0] += 59
    count, remaining = store.hit("k", 60)
    assert count == 4 and remaining == pytest.approx(1)
    now[0] += 2
    assert store.hit("k", 60)[0] == 1


def test_the_limit_lifts_once_the_window_has_passed(monkeypatch):
    now = [1000.0]
    limiter = RateLimiter(redis_url=None)
    limiter.memory = MemoryStore(clock=lambda: now[0])
    monkeypatch.setattr(rate_limit, "limiter", limiter)
    client = make_client()
    for _ in range(3):
        client.post("/login")
    assert client.post("/login").status_code == 429
    now[0] += 61
    assert client.post("/login").status_code == 200


def test_can_be_switched_off_in_settings(monkeypatch):
    monkeypatch.setattr(rate_limit.settings, "rate_limit_enabled", False, raising=False)
    client = make_client()
    assert all(client.post("/login").status_code == 200 for _ in range(10))


def test_falls_back_to_in_process_counting_when_redis_is_down():
    # Nothing listens on this port, so every Redis call fails.
    limiter = RateLimiter(redis_url="redis://127.0.0.1:1/0")
    assert [limiter.hit("k", 60)[0] for _ in range(3)] == [1, 2, 3]


def test_uses_redis_when_it_is_available(monkeypatch):
    class FakeRedisStore:
        def __init__(self):
            self.keys = []

        def hit(self, key, window_seconds):
            self.keys.append(key)
            return len(self.keys), float(window_seconds)

    fake = FakeRedisStore()
    limiter = RateLimiter(redis_url="redis://example.invalid/0")
    limiter._redis = fake
    monkeypatch.setattr(rate_limit, "limiter", limiter)
    client = make_client()
    assert [client.post("/login").status_code for _ in range(4)] == [200, 200, 200, 429]
    assert len(set(fake.keys)) == 1 and fake.keys[0].startswith("ratelimit:auth:")


def test_rejects_an_unknown_per_value():
    with pytest.raises(ValueError):
        limit("x", 1, 1, per="session")
