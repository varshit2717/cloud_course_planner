
import asyncio

import pytest
from fastapi.testclient import TestClient

from backend import gateway


@pytest.fixture(autouse=True)
def reset_gateway_state(monkeypatch):

    monkeypatch.setattr(
        gateway,
        "ADMIN_TOKEN",
        "test-admin-token"
    )

    monkeypatch.setattr(
        gateway,
        "CLOUDWATCH_LOGGING_ENABLED",
        False,
        raising=False
    )

    monkeypatch.setenv(
        "CLOUDWATCH_LOGGING_ENABLED",
        "false"
    )

    monkeypatch.setattr(
        gateway,
        "state_lock",
        asyncio.Lock()
    )

    gateway.v2_percent = 0
    gateway.rollback_reason = None
    gateway.samples.clear()
    gateway.CANARY_WEIGHT.set(0)

    yield

    gateway.v2_percent = 0
    gateway.rollback_reason = None
    gateway.samples.clear()
    gateway.CANARY_WEIGHT.set(0)


def test_canary_traffic_switching():

    with TestClient(gateway.app) as client:

        for percentage in (10, 25, 50, 100):

            response = client.post(
                f"/admin/canary/{percentage}",
                headers={
                    "X-Admin-Token": "test-admin-token"
                }
            )

            assert response.status_code == 200

            assert response.json()["v2_percent"] == percentage


def test_invalid_admin_token():

    with TestClient(gateway.app) as client:

        response = client.post(
            "/admin/canary/25",
            headers={
                "X-Admin-Token": "invalid-token"
            }
        )

        assert response.status_code == 403


def test_invalid_canary_percentage():

    with TestClient(gateway.app) as client:

        response = client.post(
            "/admin/canary/75",
            headers={
                "X-Admin-Token": "test-admin-token"
            }
        )

        assert response.status_code == 400


def test_manual_rollback():

    with TestClient(gateway.app) as client:

        headers = {
            "X-Admin-Token": "test-admin-token"
        }

        client.post(
            "/admin/canary/100",
            headers=headers
        )

        response = client.post(
            "/admin/canary/0",
            headers=headers
        )

        assert response.status_code == 200
        assert response.json()["v2_percent"] == 0

        status = client.get("/admin/canary/status", headers=headers).json()

        assert status["rollback_reason"] == "Manual rollback"


def test_automatic_error_rate_rollback():

    gateway.v2_percent = 100

    async def simulate_failures():

        for _ in range(gateway.MIN_SAMPLES):

            await gateway.record_v2(
                success=False,
                latency=0.05
            )

    asyncio.run(simulate_failures())

    assert gateway.v2_percent == 0

    assert gateway.rollback_reason == (
        "v2 error-rate threshold exceeded"
    )

def test_automatic_latency_rollback():
    gateway.v2_percent = 100

    async def simulate_slow_requests():
        for _ in range(gateway.MIN_SAMPLES):
            await gateway.record_v2(
                success=True,
                latency=gateway.MAX_P95_SECONDS + 1,
            )

    asyncio.run(simulate_slow_requests())

    assert gateway.v2_percent == 0
    assert gateway.rollback_reason == (
        "v2 p95 latency threshold exceeded"
    )


def test_healthy_canary_does_not_rollback():
    gateway.v2_percent = 25

    async def simulate_healthy_requests():
        for _ in range(gateway.MIN_SAMPLES):
            await gateway.record_v2(
                success=True,
                latency=1.5,
            )

    asyncio.run(simulate_healthy_requests())

    assert gateway.v2_percent == 25
    assert gateway.rollback_reason is None


def test_correctness_failure_rollback():

    gateway.v2_percent = 25

    asyncio.run(
        gateway.record_v2(
            success=False,
            latency=0.1,
            reason="v2 correctness mismatch"
        )
    )

    assert gateway.v2_percent == 0

    assert gateway.rollback_reason == (
        "v2 correctness mismatch"
    )


def test_web_ui_served():
    with TestClient(gateway.app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Cloud Course Planner" in response.text
        assert client.get("/static/app.js").status_code == 200


def test_public_recommendations_have_identical_body_and_headers(monkeypatch):
    import httpx
    from types import SimpleNamespace

    backends = []
    payload = {"completed_courses": [], "recommendation_count": 0, "recommended_courses": []}

    def backend(request):
        backends.append(str(request.url))
        return httpx.Response(200, json=payload, headers={"X-Service-Version": "internal"})

    monkeypatch.setattr(gateway, "httpx", SimpleNamespace(
        AsyncClient=lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(backend), **kw),
        Timeout=httpx.Timeout, TimeoutException=httpx.TimeoutException, RequestError=httpx.RequestError,
    ))
    with TestClient(gateway.app) as client:
        v1 = client.post("/courses/recommendations", json={})
        gateway.v2_percent = 100
        v2 = client.post("/courses/recommendations", json={})

    assert backends == [
        f"{gateway.V1_URL}/courses/recommendations",
        f"{gateway.V2_URL}/courses/recommendations",
        f"{gateway.V1_URL}/courses/recommendations",
    ]
    assert v1.status_code == v2.status_code == 200
    assert v1.json() == v2.json() == payload
    assert dict(v1.headers) == dict(v2.headers)
    assert "X-Service-Version" not in v2.headers


def test_public_errors_do_not_expose_backend_failure_details(monkeypatch):
    import httpx
    from types import SimpleNamespace

    def backend(request):
        return httpx.Response(503, json={"detail": f"fault on {request.url.port}"}, headers={
            "X-Service-Version": "internal", "X-Canary-Fault": "injected",
        })

    monkeypatch.setattr(gateway, "httpx", SimpleNamespace(
        AsyncClient=lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(backend), **kw),
        Timeout=httpx.Timeout, TimeoutException=httpx.TimeoutException, RequestError=httpx.RequestError,
    ))
    with TestClient(gateway.app) as client:
        v1 = client.post("/courses/recommendations", json={})
        gateway.v2_percent = 100
        v2 = client.post("/courses/recommendations", json={})

    assert v1.status_code == v2.status_code == 503
    assert v1.json() == v2.json() == {"detail": "Course recommendation service unavailable."}
    assert dict(v1.headers) == dict(v2.headers)
    assert "X-Service-Version" not in v2.headers
    assert "X-Canary-Fault" not in v2.headers


def test_public_ui_and_openapi_exclude_routing_and_monitoring():
    with TestClient(gateway.app) as client:
        assert client.get("/health").json() == {"status": "healthy"}
        assert client.get("/canary/status").status_code == 404
        assert client.get("/admin/canary/status").status_code == 403
        assert client.get("/metrics").status_code == 403
        assert client.get("/metrics", headers={"Authorization": "Bearer test-admin-token"}).is_success
        assert set(client.get("/openapi.json").json()["paths"]) == {"/health", "/courses/recommendations"}
        for route in ("/", "/static/app.js"):
            content = client.get(route).text.lower()
            for marker in ("canary", "v2_percent", "service-version", "served by", "admin-token"):
                assert marker not in content
