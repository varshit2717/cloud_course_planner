
import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from backend import gateway


ADMIN_HEADERS = {
    "X-Admin-Token": "test-admin-token"
}

CONTROLLER_HEADERS = {
    **ADMIN_HEADERS,
    "X-Controller-ID": "controller-001"
}

SECOND_CONTROLLER_HEADERS = {
    **ADMIN_HEADERS,
    "X-Controller-ID": "controller-002"
}


@pytest.fixture(autouse=True)
def reset_watchdog_state(monkeypatch):

    monkeypatch.setattr(
        gateway, "ADMIN_TOKEN", "test-admin-token"
    )

    monkeypatch.setattr(
        gateway, "WATCHDOG_ENABLED", True
    )

    monkeypatch.setattr(
        gateway, "HEARTBEAT_TIMEOUT", 60.0
    )

    monkeypatch.setattr(
        gateway, "state_lock", asyncio.Lock()
    )

    monkeypatch.setenv(
        "CLOUDWATCH_LOGGING_ENABLED", "false"
    )

    reset_state()

    yield

    reset_state()


def reset_state():

    gateway.v2_percent = 0
    gateway.rollback_reason = None
    gateway.last_controller_heartbeat = None
    gateway.active_controller_id = None
    gateway.samples.clear()
    gateway.CANARY_WEIGHT.set(0)


def register(client, headers=CONTROLLER_HEADERS):

    response = client.post(
        "/admin/canary/register",
        headers=headers
    )

    assert response.status_code == 200

    return response


def test_promotion_without_registration():

    with TestClient(gateway.app) as client:

        response = client.post(
            "/admin/canary/10",
            headers=CONTROLLER_HEADERS
        )

        assert response.status_code == 409
        assert gateway.v2_percent == 0


def test_controller_registration():

    with TestClient(gateway.app) as client:

        response = register(client)

        assert response.json()["status"] == "registered"

        assert gateway.active_controller_id == (
            "controller-001"
        )


def test_registration_without_controller_id():

    with TestClient(gateway.app) as client:

        response = client.post(
            "/admin/canary/register",
            headers=ADMIN_HEADERS
        )

        assert response.status_code == 400


def test_second_controller_rejected():

    with TestClient(gateway.app) as client:

        register(client)

        response = client.post(
            "/admin/canary/register",
            headers=SECOND_CONTROLLER_HEADERS
        )

        assert response.status_code == 409


def test_authenticated_heartbeat():

    with TestClient(gateway.app) as client:

        register(client)

        response = client.post(
            "/admin/canary/heartbeat",
            headers=CONTROLLER_HEADERS
        )

        assert response.status_code == 200

        assert response.json()["status"] == "accepted"

        assert gateway.last_controller_heartbeat is not None


def test_unauthorized_heartbeat():

    with TestClient(gateway.app) as client:

        response = client.post(
            "/admin/canary/heartbeat",
            headers={
                "X-Admin-Token": "invalid-token",
                "X-Controller-ID": "controller-001"
            }
        )

        assert response.status_code == 403


def test_wrong_controller_heartbeat():

    with TestClient(gateway.app) as client:

        register(client)

        response = client.post(
            "/admin/canary/heartbeat",
            headers=SECOND_CONTROLLER_HEADERS
        )

        assert response.status_code == 409


def test_promotion_with_valid_controller():

    with TestClient(gateway.app) as client:

        register(client)

        for percentage in (10, 25, 50, 100):

            response = client.post(
                f"/admin/canary/{percentage}",
                headers=CONTROLLER_HEADERS
            )

            assert response.status_code == 200

            assert gateway.v2_percent == percentage


def test_wrong_controller_cannot_promote():

    with TestClient(gateway.app) as client:

        register(client)

        response = client.post(
            "/admin/canary/25",
            headers=SECOND_CONTROLLER_HEADERS
        )

        assert response.status_code == 409

        assert gateway.v2_percent == 0


def test_expired_heartbeat_triggers_rollback():

    gateway.v2_percent = 50

    gateway.active_controller_id = "controller-001"

    gateway.last_controller_heartbeat = (
        time.monotonic() - 61
    )

    result = asyncio.run(
        gateway.check_controller_heartbeat()
    )

    assert result is True
    assert gateway.v2_percent == 0

    assert gateway.rollback_reason == (
        "Controller heartbeat expired"
    )

    assert gateway.last_controller_heartbeat is None
    assert gateway.active_controller_id is None


def test_valid_heartbeat_prevents_rollback():

    gateway.v2_percent = 50
    gateway.active_controller_id = "controller-001"

    gateway.last_controller_heartbeat = time.monotonic()

    result = asyncio.run(
        gateway.check_controller_heartbeat()
    )

    assert result is False
    assert gateway.v2_percent == 50


def test_no_rollback_when_v1_only():

    result = asyncio.run(
        gateway.check_controller_heartbeat()
    )

    assert result is False

    assert gateway.v2_percent == 0

    assert gateway.rollback_reason is None


def test_manual_restore_clears_ownership():

    with TestClient(gateway.app) as client:

        register(client)

        response = client.post(
            "/admin/canary/50",
            headers=CONTROLLER_HEADERS
        )

        assert response.status_code == 200

        response = client.post(
            "/admin/canary/0",
            headers=ADMIN_HEADERS
        )

        assert response.status_code == 200

        assert gateway.v2_percent == 0

        assert gateway.active_controller_id is None

        assert gateway.last_controller_heartbeat is None


def test_stale_controller_cannot_promote_after_rollback():

    with TestClient(gateway.app) as client:

        register(client)

        response = client.post(
            "/admin/canary/50",
            headers=CONTROLLER_HEADERS
        )

        assert response.status_code == 200

        gateway.rollback("Test automatic rollback")

        heartbeat = client.post(
            "/admin/canary/heartbeat",
            headers=CONTROLLER_HEADERS
        )

        assert heartbeat.status_code == 409

        promotion = client.post(
            "/admin/canary/100",
            headers=CONTROLLER_HEADERS
        )

        assert promotion.status_code == 409

        assert gateway.v2_percent == 0


def test_background_watchdog_triggers_rollback(
    monkeypatch
):

    monkeypatch.setattr(
        gateway, "WATCHDOG_INTERVAL", 0.01
    )

    async def scenario():

        gateway.v2_percent = 50

        gateway.active_controller_id = "controller-001"

        gateway.last_controller_heartbeat = (
            time.monotonic() - 61
        )

        task = asyncio.create_task(
            gateway.canary_watchdog()
        )

        try:

            for _ in range(100):

                if gateway.v2_percent == 0:
                    break

                await asyncio.sleep(0.01)

            assert gateway.v2_percent == 0

            assert gateway.rollback_reason == (
                "Controller heartbeat expired"
            )

            assert gateway.active_controller_id is None

        finally:

            task.cancel()

            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(scenario())


def test_release_controller_restores_v1():
    with TestClient(gateway.app) as client:
        register(client)
        assert client.post("/admin/canary/50", headers=CONTROLLER_HEADERS).is_success
        assert client.post("/admin/canary/release", headers=CONTROLLER_HEADERS).is_success
        assert client.get("/admin/canary/status", headers=ADMIN_HEADERS).json()["v1_percent"] == 100
        assert gateway.active_controller_id is None
        assert gateway.last_controller_heartbeat is None
        assert gateway.rollback_reason is None


def test_wrong_controller_cannot_release():
    with TestClient(gateway.app) as client:
        register(client)
        assert client.post("/admin/canary/50", headers=CONTROLLER_HEADERS).is_success
        assert client.post("/admin/canary/release", headers=SECOND_CONTROLLER_HEADERS).status_code == 409
        assert gateway.v2_percent == 50
        assert gateway.active_controller_id == "controller-001"


def test_unauthorized_controller_release():
    with TestClient(gateway.app) as client:
        register(client)
        headers = {**CONTROLLER_HEADERS, "X-Admin-Token": "invalid"}
        assert client.post("/admin/canary/release", headers=headers).status_code == 403
        assert gateway.active_controller_id == "controller-001"


def test_release_preserves_automatic_rollback_reason():
    with TestClient(gateway.app) as client:
        register(client)
        assert client.post("/admin/canary/50", headers=CONTROLLER_HEADERS).is_success
        for _ in range(gateway.MIN_SAMPLES):
            asyncio.run(gateway.record_v2(success=False, latency=0.05))
        assert client.post("/admin/canary/release", headers=CONTROLLER_HEADERS).status_code == 409
        assert gateway.rollback_reason == "v2 error-rate threshold exceeded"


def test_new_controller_after_release():
    with TestClient(gateway.app) as client:
        register(client)
        assert client.post("/admin/canary/release", headers=CONTROLLER_HEADERS).is_success
        register(client, SECOND_CONTROLLER_HEADERS)
        assert gateway.active_controller_id == "controller-002"


def test_released_controller_cannot_promote():
    with TestClient(gateway.app) as client:
        register(client)
        assert client.post("/admin/canary/release", headers=CONTROLLER_HEADERS).is_success
        assert client.post("/admin/canary/25", headers=CONTROLLER_HEADERS).status_code == 409


def test_expired_baseline_lease_is_cleared_without_rollback():
    with TestClient(gateway.app) as client:
        register(client)
        gateway.last_controller_heartbeat = time.monotonic() - 61
        assert client.post("/admin/canary/heartbeat", headers=CONTROLLER_HEADERS).status_code == 409
        assert gateway.active_controller_id is None
        assert gateway.rollback_reason is None
        register(client, SECOND_CONTROLLER_HEADERS)


def test_inflight_v2_failure_cannot_rollback_new_stage():
    with TestClient(gateway.app) as client:
        register(client)
        previous = client.post("/admin/canary/10", headers=CONTROLLER_HEADERS).json()["stage_id"]
        assert client.post("/admin/canary/25", headers=CONTROLLER_HEADERS).is_success
        asyncio.run(gateway.record_v2(
            success=False, latency=0.1, reason="v2 correctness mismatch", request_stage=previous,
        ))
        assert gateway.v2_percent == 25
        assert len(gateway.samples) == 0
