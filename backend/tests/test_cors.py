"""L5: only named origins may call the API from a browser."""
from fastapi.testclient import TestClient

from app.main import app, cors_allowed_origins


def _preflight(origin, method="POST", headers="authorization,content-type"):
    return TestClient(app).options(
        "/auth/me",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        },
    )


def test_localhost_frontends_are_allowed():
    for origin in ("http://localhost:3000", "http://localhost:3001", "http://127.0.0.1:3000"):
        response = _preflight(origin)
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin


def test_every_method_the_apps_use_is_allowed():
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        assert _preflight("http://localhost:3000", method).status_code == 200


def test_unlisted_private_network_origin_is_refused():
    for origin in ("http://192.168.1.50:3000", "http://10.0.0.7:3001", "http://172.16.4.2:3000"):
        response = _preflight(origin)
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers


def test_unlisted_origin_gets_no_cors_headers_on_a_real_request():
    response = TestClient(app).get("/health", headers={"Origin": "http://192.168.1.50:3000"})
    assert "access-control-allow-origin" not in response.headers


def test_unexpected_request_header_is_refused():
    assert _preflight("http://localhost:3000", headers="x-custom").status_code == 400


def test_allowlist_is_built_from_settings():
    origins = cors_allowed_origins(
        "https://money.example.com/",
        "http://192.168.1.20:3000, http://192.168.1.20:3001/ ,",
    )
    assert "http://localhost:3000" in origins
    assert "https://money.example.com" in origins
    assert "http://192.168.1.20:3000" in origins and "http://192.168.1.20:3001" in origins


def test_wildcards_and_non_origins_are_ignored():
    origins = cors_allowed_origins("http://localhost:3000", "*, http://*.example.com, ftp://x, nonsense")
    assert origins == [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
    ]
