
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

        status = client.get("/canary/status").json()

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
