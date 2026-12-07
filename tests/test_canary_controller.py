import asyncio
import csv
import json
import time
import uuid
from types import SimpleNamespace

import httpx
import pytest

from backend import gateway
from scripts import run_canary_experiment as controller


def emf(namespace, stage, request, **fields):
    return {
        "_aws": {"CloudWatchMetrics": [{"Namespace": f"CloudCoursePlanner/{namespace}"}]},
        "CanaryStageId": stage, "CanaryRequestId": request, **fields,
    }


class CloudWatch:
    def __init__(self):
        self.events = []
        self.hide_cost = False
        self.fail = False

    def get_paginator(self, name):
        assert name == "filter_log_events"
        return self

    def paginate(self, **filters):
        if self.fail:
            raise OSError("mock CloudWatch failure")
        events = [
            emf("Gateway", "unrelated-stage", "other", RequestCount=1),
            *self.events,
        ]  # Include unrelated traffic even if the fake ignores the server-side filter.
        page = [{
            "eventId": str(index), "message": json.dumps(data),
        } for index, data in enumerate(events) if not (self.hide_cost and "CostType" in data)]
        yield {"events": page[:3]}
        yield {"events": page[2:]}  # A duplicate event ID must be deduplicated.


class S3:
    def __init__(self, timeline):
        self.objects = {}
        self.timeline = timeline
        self.fail_on = ""

    def put_object(self, *, Bucket, Key, Body, ServerSideEncryption):
        assert Bucket == "evidence-bucket"
        assert ServerSideEncryption == "AES256"
        name = Key.rsplit("/", 1)[-1]
        if name == self.fail_on:
            raise OSError("mock S3 failure")
        assert b"test-administrator-secret" not in Body
        self.objects[Key] = Body
        self.timeline.append(("put", name))


@pytest.fixture
def system(monkeypatch, tmp_path):
    timeline = []
    logs, s3 = CloudWatch(), S3(timeline)
    settings = SimpleNamespace(
        fault=False, hang=False, heartbeat_failure=False, release_failure=False,
        requests_started=0, requests_drained=0, wrong_results=False,
        invalid_registration_reply=False,
    )
    monkeypatch.setattr(controller, "RATE", 1200)
    monkeypatch.setattr(controller, "DURATION", .01)
    monkeypatch.setattr(controller, "PLANNED_REQUESTS", 12)
    monkeypatch.setattr(controller, "HEARTBEAT_INTERVAL", .002)
    monkeypatch.setattr(controller, "LOG_ATTEMPTS", 2)
    monkeypatch.setattr(controller, "LOG_INTERVAL", .001)
    monkeypatch.setattr(gateway, "state_lock", asyncio.Lock())
    monkeypatch.setattr(gateway, "ADMIN_TOKEN", "test-administrator-secret")
    monkeypatch.setattr(gateway, "WATCHDOG_ENABLED", True)
    monkeypatch.setattr(gateway, "ISOLATED_GATEWAY", True)
    monkeypatch.setattr(gateway, "v2_percent", 0)
    monkeypatch.setattr(gateway, "rollback_reason", None)
    monkeypatch.setattr(gateway, "active_controller_id", None)
    monkeypatch.setattr(gateway, "last_controller_heartbeat", None)
    monkeypatch.setattr(gateway.random, "random", lambda: .01)
    gateway.samples.clear()

    def gateway_metric(version, status, elapsed_seconds, *, probe_id, stage_id, injected_fault):
        logs.events.append(emf(
            "Gateway", stage_id, probe_id, Version=version, StatusCode=status, RequestCount=1,
            ErrorCount=int(status != 200), AvailabilityRequestCount=1,
            AvailabilityLatencyMs=elapsed_seconds * 1000, InjectedFault=injected_fault,
        ))

    async def backend(request):
        is_v2 = str(request.url).startswith(gateway.V2_URL)
        if is_v2 and settings.fault:
            return httpx.Response(503, headers={"X-Canary-Fault": "injected"}, json={"detail": "test fault"})
        if settings.hang:
            settings.requests_started += 1
            try:
                await asyncio.Event().wait()
            finally:
                settings.requests_drained += 1

        courses = json.loads(request.content)["completed_courses"]
        expected = dict((tuple(case), answer) for case, answer in controller.CASES)[tuple(courses)]
        if settings.wrong_results:
            expected = []
        if is_v2:
            stage, probe = request.headers["X-Canary-Stage"], request.headers["X-Canary-Request"]
            logs.events.extend([
                emf("Bedrock", stage, probe, CostType="EstimatedModelInference", ModelCostUSD=.0002,
                    ExpectedBedrockCalls=1, TotalInputTokens=10, TotalOutputTokens=5),
                emf("Bedrock", stage, probe, BedrockCalls=1, BedrockCallIndex=1, UsageComplete=True,
                    InputTokens=10, OutputTokens=5),
            ])
        return httpx.Response(200, json={
            "completed_courses": courses, "recommendation_count": len(expected),
            "recommended_courses": [{
                "course_id": course, "course_name": course, "prerequisites": [],
            } for course in expected],
        })

    monkeypatch.setattr(gateway, "record_gateway_request", gateway_metric)
    monkeypatch.setattr(gateway, "httpx", SimpleNamespace(
        AsyncClient=lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(backend), **kwargs),
        Timeout=httpx.Timeout, TimeoutException=httpx.TimeoutException, RequestError=httpx.RequestError,
    ))

    class Transport(httpx.ASGITransport):
        async def handle_async_request(self, request):
            path = request.url.path
            timeline.append((request.method, path))
            if settings.heartbeat_failure and settings.requests_started and path.endswith("/heartbeat"):
                return httpx.Response(503)
            if settings.release_failure and path.endswith("/release"):
                return httpx.Response(503)
            response = await super().handle_async_request(request)
            if settings.invalid_registration_reply and path.endswith("/register"):
                assert response.is_success
                return httpx.Response(200, json={"watchdog_enabled": False})
            return response

    client = httpx.AsyncClient(base_url="http://gateway", transport=Transport(app=gateway.app))
    experiment = controller.Experiment(
        client, logs, "fake-log-group", gateway.ADMIN_TOKEN, tmp_path / "canary-unique",
        s3, "evidence-bucket",
    )
    yield experiment, timeline, logs, s3, settings
    gateway.samples.clear()


def evidence(experiment, name):
    return json.loads((experiment.out / name).read_text())


def run(system, mode="migration"):
    experiment, *_ = system

    async def scenario():
        async with experiment.client:
            await experiment.run(mode)

    asyncio.run(scenario())


def test_full_lifecycle_accepts_stages_and_persists_before_promotion(system):
    experiment, timeline, _, s3, _ = system
    run(system)
    assert [stage["weight"] for stage in experiment.summaries] == [0, 10, 25, 50, 100]
    assert all(stage["passed"] for stage in experiment.summaries)
    assert ("POST", "/admin/canary/heartbeat") in timeline
    for current, following in zip(controller.STAGES, controller.STAGES[1:]):
        assert timeline.index(("put", f"stage-{current}-metrics.json")) < timeline.index(
            ("POST", f"/admin/canary/{following}")
        )
    baseline = experiment.summaries[0]
    assert baseline["versions"]["v1"]["requests"] == 12
    assert evidence(experiment, "summary.json")["outcome"] == "completed"
    assert evidence(experiment, "final-status.json")["rollback_reason"] is None
    assert gateway.v2_percent == 0 and gateway.active_controller_id is None
    assert all(key.startswith("canary/canary-unique/") for key in s3.objects)


def test_preflight_uploads_evidence_without_recommendations(system):
    experiment, timeline, _, s3, _ = system
    run(system, "preflight")
    assert ("POST", "/courses/recommendations") not in timeline
    assert evidence(experiment, "preflight.json")["passed"]
    assert "canary/canary-unique/preflight.json" in s3.objects
    assert evidence(experiment, "summary.json")["released_by_controller"]


def test_concurrent_controller_is_rejected_and_incumbent_is_preserved(system):
    experiment, timeline, *_ = system

    async def scenario():
        async with experiment.client as client:
            assert (await client.post("/admin/canary/register", headers={
                "X-Admin-Token": gateway.ADMIN_TOKEN, "X-Controller-ID": "incumbent",
            })).is_success
            with pytest.raises(httpx.HTTPStatusError) as error:
                await experiment.run("preflight")
            assert error.value.response.status_code == 409

    asyncio.run(scenario())
    assert gateway.active_controller_id == "incumbent"
    assert ("POST", "/courses/recommendations") not in timeline


def test_failed_correctness_gate_never_promotes(system):
    experiment, timeline, _, _, settings = system
    settings.wrong_results = True
    with pytest.raises(controller.ExperimentError, match="Stage acceptance failed"):
        run(system)
    assert ("POST", "/admin/canary/10") not in timeline
    assert not experiment.summaries[0]["gates"]["correctness"]
    assert gateway.active_controller_id is None


def test_s3_failure_blocks_next_stage_and_restores_v1(system):
    experiment, timeline, _, s3, _ = system
    s3.fail_on = "stage-10-metrics.json"
    with pytest.raises(OSError, match="mock S3 failure"):
        run(system)
    assert ("POST", "/admin/canary/25") not in timeline
    assert gateway.v2_percent == 0 and gateway.active_controller_id is None
    assert evidence(experiment, "failure.json")["error_type"] == "OSError"
    assert "canary/canary-unique/final-status.json" in s3.objects


def test_missing_cloudwatch_cost_records_block_promotion(system):
    experiment, timeline, logs, _, _ = system
    logs.hide_cost = True
    with pytest.raises(controller.ExperimentError, match="Stage acceptance failed"):
        run(system)
    assert not experiment.summaries[-1]["gates"]["log_and_token_reconciliation"]
    assert ("POST", "/admin/canary/25") not in timeline
    assert gateway.v2_percent == 0


def test_preflight_cloudwatch_access_failure_is_recorded(system):
    experiment, timeline, logs, _, _ = system
    logs.fail = True
    with pytest.raises(OSError, match="mock CloudWatch failure"):
        run(system)
    assert ("POST", "/admin/canary/register") not in timeline
    assert not evidence(experiment, "preflight.json")["passed"]


def test_pending_requests_drained_after_heartbeat_failure(system):
    experiment, timeline, _, _, settings = system
    settings.hang = settings.heartbeat_failure = True
    with pytest.raises(controller.HeartbeatLost):
        run(system)
    assert settings.requests_started == settings.requests_drained > 0
    assert ("POST", "/admin/canary/10") not in timeline
    assert gateway.active_controller_id is None


def test_pending_requests_drained_after_controller_cancel(system):
    experiment, _, _, _, settings = system
    settings.hang = True

    async def scenario():
        async with experiment.client:
            task = asyncio.create_task(experiment.run("migration"))
            async with asyncio.timeout(2):
                while not settings.requests_started:
                    await asyncio.sleep(.001)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task

    asyncio.run(scenario())
    assert settings.requests_started == settings.requests_drained > 0
    assert gateway.active_controller_id is None
    assert evidence(experiment, "summary.json")["outcome"] == "cancelled"
    with (experiment.out / "stage-0.csv").open(newline="") as file:
        assert any(row["error"] == "cancelled" for row in csv.DictReader(file))


def test_cleanup_failure_does_not_mask_stage_failure(system):
    experiment, _, _, _, settings = system
    settings.release_failure = settings.wrong_results = True
    with pytest.raises(controller.ExperimentError, match="Stage acceptance failed"):
        run(system)
    assert evidence(experiment, "failure.json")["cleanup_errors"] == ["HTTPStatusError"]


def test_registration_with_unusable_response_is_released(system):
    experiment, _, _, _, settings = system
    settings.invalid_registration_reply = True
    with pytest.raises(controller.ExperimentError, match="registration mismatch"):
        run(system, "preflight")
    assert gateway.active_controller_id is None
    assert evidence(experiment, "summary.json")["released_by_controller"]


def test_fault_demo_observes_automatic_rollback_and_recovers(system):
    experiment, _, _, _, settings = system
    settings.fault = True
    run(system, "fault")
    fault = evidence(experiment, "fault-rollback.json")
    assert fault["gateway_status"]["rollback_reason"] == "v2 error-rate threshold exceeded"
    assert len(fault["injected_503s"]) >= 10
    assert [row["version"] for row in fault["recovery_requests"]] == ["v1"] * 3
    assert evidence(experiment, "summary.json")["release_http_status"] == 409


def test_stale_controller_cannot_send_probe_or_restore_new_experiment(system):
    experiment, _, logs, _, _ = system

    async def scenario():
        async with experiment.client as client:
            first = (await client.post("/admin/canary/register", headers=experiment.headers)).json()
            assert (await client.post("/admin/canary/release", headers=experiment.headers)).is_success
            current = {**experiment.headers, "X-Controller-ID": "current"}
            assert (await client.post("/admin/canary/register", headers=current)).is_success
            assert (await client.post("/admin/canary/25", headers=current)).is_success
            assert (await client.post("/admin/canary/0", headers=experiment.headers)).status_code == 409
            response = await client.post("/courses/recommendations", headers={
                **experiment.headers, "X-Canary-Stage": first["stage_id"],
                "X-Canary-Request": uuid.uuid4().hex,
            }, json={"completed_courses": []})
            assert response.status_code == 409
            assert gateway.v2_percent == 25
            assert gateway.active_controller_id == "current"

    asyncio.run(scenario())
    assert logs.events == []


def test_probe_from_previous_stage_is_rejected_under_same_lease(system):
    experiment, _, logs, _, _ = system

    async def scenario():
        async with experiment.client as client:
            first = (await client.post("/admin/canary/register", headers=experiment.headers)).json()
            assert (await client.post("/admin/canary/25", headers=experiment.headers)).is_success
            stale_headers = {**experiment.headers, "X-Canary-Stage": first["stage_id"]}
            assert (await client.post("/admin/canary/50", headers=stale_headers)).status_code == 409
            assert (await client.post("/courses/recommendations", headers={
                **stale_headers, "X-Canary-Request": uuid.uuid4().hex,
            }, json={"completed_courses": []})).status_code == 409
            assert gateway.v2_percent == 25

    asyncio.run(scenario())
    assert logs.events == []


def test_watchdog_probe_observes_expiry_before_stale_promotion(system, monkeypatch):
    experiment, timeline, _, _, _ = system
    original_status = experiment.status

    async def status():
        if experiment.heartbeat_task and experiment.heartbeat_task.done() and gateway.v2_percent:
            gateway.last_controller_heartbeat = time.monotonic() - 61
            await gateway.check_controller_heartbeat()
        return await original_status()

    monkeypatch.setattr(experiment, "status", status)
    run(system, "watchdog")
    result = evidence(experiment, "watchdog-rollback.json")
    assert result["gateway_status"]["rollback_reason"] == "Controller heartbeat expired"
    assert result["stale_promotion_status"] == 409
    assert timeline.index(("POST", "/admin/canary/25")) < timeline.index(("POST", "/admin/canary/release"))


def test_noninteractive_auth_failure_does_not_prompt(monkeypatch):
    monkeypatch.delenv("CANARY_ADMIN_TOKEN", raising=False)
    monkeypatch.setattr(controller.getpass, "getpass", lambda _: pytest.fail("unexpected prompt"))
    with pytest.raises(controller.ExperimentError, match="CANARY_ADMIN_TOKEN is required"):
        controller.admin_token(True)


def test_version_header_requires_authenticated_active_probe(system):
    experiment, _, _, _, _ = system

    async def scenario():
        async with experiment.client as client:
            registered = (await client.post("/admin/canary/register", headers=experiment.headers)).json()
            probe = {
                "X-Canary-Stage": registered["stage_id"], "X-Canary-Request": uuid.uuid4().hex,
                "X-Controller-ID": experiment.controller_id,
            }
            denied = await client.post("/courses/recommendations", headers=probe, json={})
            assert denied.status_code == 403
            assert "X-Service-Version" not in denied.headers
            probe["X-Admin-Token"] = gateway.ADMIN_TOKEN
            accepted = await client.post("/courses/recommendations", headers=probe, json={})
            assert accepted.status_code == 200 and accepted.headers["X-Service-Version"] == "v1"
            assert accepted.headers["Cache-Control"] == "no-store"
            assert (await client.post("/admin/canary/release", headers=experiment.headers)).is_success
            denied = await client.post("/courses/recommendations", headers=probe, json={})
            assert denied.status_code == 409
            assert "X-Service-Version" not in denied.headers

    asyncio.run(scenario())
