
import asyncio
import hmac
import logging
import os
import random
import re
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from uuid import uuid4

from backend.monitoring.gateway_metrics import (
    record_gateway_request,
    record_correctness,
    record_canary_state,
)

import httpx
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
)
from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    CONTENT_TYPE_LATEST,
    generate_latest,
)

from backend.schemas.recommendation import (
    RecommendationRequest,
    RecommendationResponse,
)

logger = logging.getLogger("canary_gateway")
logging.basicConfig(level=logging.INFO)

V1_URL = os.getenv("V1_URL", "http://localhost:8001")
V2_URL = os.getenv("V2_URL", "http://localhost:8002")
ADMIN_TOKEN = os.getenv("CANARY_ADMIN_TOKEN", "")

v2_percent = 0

# Initial development thresholds
MIN_SAMPLES = 10
MAX_ERROR_RATE = 0.05
MAX_P95_SECONDS = 30.0

# One gateway worker for this local POC.
state_lock = asyncio.Lock()
samples = deque(maxlen=100)
rollback_reason = None

WATCHDOG_ENABLED = (
    os.getenv("CANARY_WATCHDOG_ENABLED", "false").lower()
    == "true"
)
ISOLATED_GATEWAY = os.getenv("CANARY_ISOLATED_GATEWAY") == "1"

HEARTBEAT_TIMEOUT = float(
    os.getenv("CANARY_HEARTBEAT_TIMEOUT", "60")
)

WATCHDOG_INTERVAL = 5.0

last_controller_heartbeat = None
active_controller_id = None
stage_id = uuid4().hex
faulted_lease = None
PROBE_ID = re.compile(r"[a-f0-9]{32}")


@asynccontextmanager
async def lifespan(app):
    record_canary_state(v2_percent, event="startup")
    task = asyncio.create_task(canary_watchdog()) if WATCHDOG_ENABLED else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="Cloud Course Planner Gateway", lifespan=lifespan)

REQUESTS = Counter(
    "course_requests",
    "Requests by backend version and status",
    ["version", "status"],
)

LATENCY = Histogram(
    "course_latency_seconds",
    "Backend response latency",
    ["version"],
    buckets=(
        0.1, 0.25, 0.5, 1, 2, 5,
        10, 15, 20, 30, 45, 60, 90,
    ),
)

CORRECTNESS = Counter(
    "course_correctness_checks",
    "Canary correctness comparisons",
    ["result"],
)

CANARY_WEIGHT = Gauge(
    "course_v2_traffic_percent",
    "Current v2 traffic percentage",
)

ROLLBACKS = Counter(
    "course_rollbacks",
    "Automatic and manual canary rollbacks",
)

CANARY_WEIGHT.set(v2_percent)


def percentile95(values):
    ordered = sorted(values)
    index = max(0, (len(ordered) * 95 + 99) // 100 - 1)
    return ordered[index]


def summarize():
    count = len(samples)
    errors = sum(not s["success"] for s in samples)

    return {
        "samples": count,
        "error_rate": errors / count if count else 0,
        "p95_seconds": percentile95(
            [s["latency"] for s in samples]
        ) if count else 0,
    }


def canonical(data):
    """Ignore harmless ordering differences."""
    return {
        "completed_courses": sorted(
            data["completed_courses"]
        ),
        "recommendation_count": data[
            "recommendation_count"
        ],
        "recommended_courses": sorted(
            [
                {
                    **course,
                    "prerequisites": sorted(
                        course["prerequisites"]
                    ),
                }
                for course in data["recommended_courses"]
            ],
            key=lambda course: course["course_id"],
        ),
    }


def clear_lease():
    global active_controller_id, last_controller_heartbeat, stage_id
    active_controller_id = None
    last_controller_heartbeat = None
    stage_id = uuid4().hex


def rollback(reason, *, event="automatic_rollback"):
    global v2_percent, rollback_reason, faulted_lease
    controller_id = active_controller_id
    rolled_back_stage = stage_id
    faulted_lease = (
        (controller_id, rolled_back_stage)
        if event == "automatic_rollback" and controller_id and ISOLATED_GATEWAY
        else None
    )
    v2_percent = 0
    rollback_reason = reason
    clear_lease()

    CANARY_WEIGHT.set(0)
    ROLLBACKS.inc()
    record_canary_state(
        0, rollback=True, reason=reason, event=event,
        controller_id=controller_id, stage_id=rolled_back_stage,
    )
    logger.error("CANARY ROLLBACK: %s", reason)


def expire_lease():
    """Called with the state lock held; invalidate expired baseline leases too."""
    if not WATCHDOG_ENABLED:
        return False
    expired = (
        last_controller_heartbeat is None
        or time.monotonic() - last_controller_heartbeat >= HEARTBEAT_TIMEOUT
    )
    if expired and v2_percent > 0:
        rollback("Controller heartbeat expired")
        return True
    if expired and active_controller_id is not None:
        clear_lease()
    return False


def require_owner(controller_id, expected_stage=None):
    if not controller_id or controller_id != active_controller_id:
        raise HTTPException(409, "Controller does not own the active lease")
    if expected_stage is not None and expected_stage != stage_id:
        raise HTTPException(409, "Canary stage changed")


async def record_v2(success, latency, reason=None, request_stage=None):
    async with state_lock:
        if v2_percent == 0 or (request_stage is not None and request_stage != stage_id):
            return

        samples.append({
            "success": success,
            "latency": latency,
        })

        if reason:
            rollback(reason)
            return

        summary = summarize()

        if summary["samples"] < MIN_SAMPLES:
            return

        if summary["error_rate"] > MAX_ERROR_RATE:
            rollback("v2 error-rate threshold exceeded")

        elif summary["p95_seconds"] > MAX_P95_SECONDS:
            rollback("v2 p95 latency threshold exceeded")


def require_admin(token):
    if not ADMIN_TOKEN or not hmac.compare_digest(token.encode(), ADMIN_TOKEN.encode()):
        raise HTTPException(
            status_code=403,
            detail="Invalid admin token",
        )


@app.post("/admin/canary/release", include_in_schema=False)
async def release_controller(
    x_admin_token: str = Header(default=""),
    x_controller_id: str = Header(default=""),
    x_canary_outcome: str = Header(default="stopped"),
):
    global v2_percent
    require_admin(x_admin_token)
    if x_canary_outcome not in ("completed", "failed", "cancelled", "preflight", "stopped"):
        raise HTTPException(400, "Invalid controller outcome")

    async with state_lock:
        require_owner(x_controller_id)
        expire_lease()
        require_owner(x_controller_id)
        released_stage = stage_id
        v2_percent = 0
        clear_lease()
        samples.clear()
        CANARY_WEIGHT.set(0)
        record_canary_state(
            0, event="controller_release", controller_id=x_controller_id,
            stage_id=released_stage, outcome=x_canary_outcome,
        )
        return {"status": "released", "v2_percent": 0, "v1_percent": 100}


@app.get("/health")
def health():
    return {"status": "healthy"}


async def check_controller_heartbeat():
    async with state_lock:
        return expire_lease()


async def canary_watchdog():
    while True:
        await asyncio.sleep(WATCHDOG_INTERVAL)
        await check_controller_heartbeat()


@app.post("/admin/canary/register", include_in_schema=False)
async def register_controller(
    x_admin_token: str = Header(default=""),
    x_controller_id: str = Header(default=""),
):
    global active_controller_id, last_controller_heartbeat, rollback_reason, stage_id, faulted_lease
    require_admin(x_admin_token)
    if not x_controller_id.strip():
        raise HTTPException(400, "Controller ID required")

    async with state_lock:
        expire_lease()
        if v2_percent != 0:
            raise HTTPException(409, "Registration requires 100% v1")
        if active_controller_id is not None:
            raise HTTPException(409, "Another controller is active")

        active_controller_id = x_controller_id
        last_controller_heartbeat = time.monotonic()
        rollback_reason = None
        faulted_lease = None
        samples.clear()
        stage_id = uuid4().hex

        return {
            "status": "registered",
            "controller_id": active_controller_id,
            "watchdog_enabled": WATCHDOG_ENABLED,
            "isolated_gateway": ISOLATED_GATEWAY,
            "stage_id": stage_id,
        }


@app.post("/admin/canary/heartbeat", include_in_schema=False)
async def controller_heartbeat(
    x_admin_token: str = Header(default=""),
    x_controller_id: str = Header(default=""),
):
    global last_controller_heartbeat
    require_admin(x_admin_token)

    async with state_lock:
        require_owner(x_controller_id)
        expire_lease()
        require_owner(x_controller_id)
        last_controller_heartbeat = time.monotonic()
        return {
            "status": "accepted",
            "watchdog_enabled": WATCHDOG_ENABLED,
            "timeout_seconds": HEARTBEAT_TIMEOUT,
            "v2_percent": v2_percent,
            "stage_id": stage_id,
        }


@app.get("/admin/canary/status", include_in_schema=False)
async def canary_status(x_admin_token: str = Header(default="")):
    require_admin(x_admin_token)
    async with state_lock:
        return {
            "v1_percent": 100 - v2_percent,
            "v2_percent": v2_percent,
            "metrics": summarize(),
            "rollback_reason": rollback_reason,
        }


@app.post("/admin/canary/{percentage}", include_in_schema=False)
async def set_canary(
    percentage: int,
    x_admin_token: str = Header(default=""),
    x_controller_id: str = Header(default=""),
    x_canary_stage: str | None = Header(default=None),
):
    global v2_percent, rollback_reason, stage_id
    require_admin(x_admin_token)
    if percentage not in (0, 10, 25, 50, 100):
        raise HTTPException(400, "Allowed percentages: 0, 10, 25, 50, 100")

    async with state_lock:
        if x_controller_id:
            require_owner(x_controller_id, x_canary_stage)
        expire_lease()
        if x_controller_id or (percentage > 0 and (WATCHDOG_ENABLED or active_controller_id)):
            require_owner(x_controller_id, x_canary_stage)
            if percentage == 0 and v2_percent != 0:
                raise HTTPException(409, "Use controller release to restore v1")
        elif percentage == 0:
            if v2_percent != 0:
                rollback("Manual rollback", event="manual_rollback")
            elif active_controller_id is not None:
                clear_lease()
            return {"v1_percent": 100, "v2_percent": 0, "stage_id": stage_id}

        if percentage != v2_percent:
            samples.clear()
            stage_id = uuid4().hex
            rollback_reason = None
        v2_percent = percentage
        CANARY_WEIGHT.set(percentage)
        record_canary_state(
            percentage, event="stage", controller_id=active_controller_id, stage_id=stage_id,
        )
        return {"v1_percent": 100 - percentage, "v2_percent": percentage, "stage_id": stage_id}


@app.get("/metrics", include_in_schema=False)
def metrics(authorization: str = Header(default="")):
    scheme, _, token = authorization.partition(" ")
    require_admin(token if scheme.lower() == "bearer" else "")
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


@app.post(
    "/courses/recommendations",
    response_model=RecommendationResponse,
)
async def recommendations(
    request: RecommendationRequest,
    response: Response,
    http_request: Request,
):
    probe_id = http_request.headers.get("X-Canary-Request")
    probe_stage = http_request.headers.get("X-Canary-Stage")
    controller_id = http_request.headers.get("X-Controller-ID")
    recovery = http_request.headers.get("X-Canary-Recovery")
    async with state_lock:
        if any(value is not None for value in (probe_id, probe_stage, controller_id, recovery)):
            require_admin(http_request.headers.get("X-Admin-Token", ""))
            if not probe_id or not PROBE_ID.fullmatch(probe_id) or not probe_stage:
                raise HTTPException(400, "Invalid canary probe")
            if recovery is not None:
                if (
                    recovery != "1" or not ISOLATED_GATEWAY or active_controller_id is not None
                    or v2_percent != 0 or faulted_lease != (controller_id, probe_stage)
                ):
                    raise HTTPException(409, "Isolated recovery probe unavailable")
            else:
                require_owner(controller_id, probe_stage)
                expire_lease()
                require_owner(controller_id, probe_stage)
        else:
            expire_lease()
        request_stage = stage_id
        version = (
            "v2"
            if random.random() < v2_percent / 100
            else "v1"
        )

    url = V2_URL if version == "v2" else V1_URL
    start = time.perf_counter()
    status = 503
    failure_reason = None
    result = None
    injected_fault = False
    backend_headers = (
        {"X-Canary-Request": probe_id, "X-Canary-Stage": request_stage}
        if probe_id and version == "v2" else {}
    )
    probe_headers = (
        {"X-Service-Version": version, "Cache-Control": "no-store"} if probe_id else {}
    )

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=5.0)
        ) as client:
            backend = await client.post(
                f"{url}/courses/recommendations",
                json=request.model_dump(),
                **({"headers": backend_headers} if backend_headers else {}),
            )

            status = backend.status_code

            if status != 200:
                injected_fault = (
                    version == "v2" and status == 503
                    and backend.headers.get("X-Canary-Fault") == "injected"
                )
                detail = "Course recommendation service unavailable."
                if status < 500:
                    try:
                        detail = backend.json().get("detail", "Recommendation request failed.")
                    except (ValueError, AttributeError):
                        detail = "Recommendation request failed."
                raise HTTPException(
                    status_code=status,
                    detail=detail,
                    headers=probe_headers,
                )

            result = RecommendationResponse.model_validate(
                backend.json()
            ).model_dump()

            # Verify every successful v2 result against v1.
            if version == "v2":
                reference = await client.post(
                    f"{V1_URL}/courses/recommendations",
                    json=request.model_dump(),
                )

                if reference.status_code != 200:
                    failure_reason = "Reference v1 unavailable"
                else:
                    expected = RecommendationResponse.model_validate(
                        reference.json()
                    ).model_dump()

                    if canonical(result) != canonical(expected):
                        failure_reason = "v2 correctness mismatch"

                CORRECTNESS.labels(
                    result=(
                        "pass"
                        if failure_reason is None
                        else "fail"
                    )
                ).inc()

                record_correctness(
                    passed=(failure_reason is None)
                    )

                if failure_reason:
                    status = 503
                    raise HTTPException(
                        status_code=503,
                        detail="Course recommendation service unavailable.",
                        headers=probe_headers,
                    )

            response.headers.update(probe_headers)
            return result

    except asyncio.CancelledError:
        status = 503
        raise

    except httpx.TimeoutException:
        status = 504
        raise HTTPException(
            status_code=504,
            detail="Backend timeout",
            headers=probe_headers,
        )

    except httpx.RequestError:
        status = 503
        raise HTTPException(
            status_code=503,
            detail="Backend unavailable",
            headers=probe_headers,
        )

    except (ValueError, KeyError, TypeError):
        status = 502
        raise HTTPException(
            status_code=502,
            detail="Invalid backend response",
            headers=probe_headers,
        )

    finally:
        elapsed = time.perf_counter() - start

        REQUESTS.labels(
            version=version,
            status=str(status),
        ).inc()

        LATENCY.labels(version=version).observe(elapsed)

        record_gateway_request(
            version=version,
            status=status,
            elapsed_seconds=elapsed,
            probe_id=probe_id,
            stage_id=request_stage if probe_id else None,
            injected_fault=injected_fault,
        )

        # Exclude expected client validation errors
        # from canary availability calculations.
        if version == "v2" and status != 422:
            await record_v2(
                success=(status == 200),
                latency=elapsed,
                reason=failure_reason,
                request_stage=request_stage,
            )

        logger.info(
            "version=%s status=%s latency_ms=%.1f",
            version,
            status,
            elapsed * 1000,
        )


FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND_DIR / "index.html")

app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
