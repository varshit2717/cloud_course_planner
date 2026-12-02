
import asyncio
import logging
import os
import random
import time
from collections import deque
from pathlib import Path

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

app = FastAPI(title="Cloud Course Planner Gateway")

V1_URL = os.getenv("V1_URL", "http://localhost:8001")
V2_URL = os.getenv("V2_URL", "http://localhost:8002")
ADMIN_TOKEN = os.getenv("CANARY_ADMIN_TOKEN", "")

v2_percent = int(os.getenv("V2_PERCENT", "0"))
if not 0 <= v2_percent <= 100:
    raise ValueError("Invalid V2_PERCENT")

# Initial development thresholds
MIN_SAMPLES = 10
MAX_ERROR_RATE = 0.05
MAX_P95_SECONDS = 30.0

# One gateway worker for this local POC.
state_lock = asyncio.Lock()
samples = deque(maxlen=100)
rollback_reason = None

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

record_canary_state(v2_percent)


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


def rollback(reason):
    global v2_percent, rollback_reason

    v2_percent = 0
    rollback_reason = reason

    CANARY_WEIGHT.set(0)
    ROLLBACKS.inc()

    record_canary_state(
        percentage=0,
        rollback=True,
        reason=reason
    )

    logger.error(
        "CANARY ROLLBACK: %s",
        reason
    )


async def record_v2(success, latency, reason=None):
    async with state_lock:
        if v2_percent == 0:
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
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        raise HTTPException(
            status_code=403,
            detail="Invalid admin token",
        )


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/canary/status")
async def canary_status():
    async with state_lock:
        return {
            "v1_percent": 100 - v2_percent,
            "v2_percent": v2_percent,
            "metrics": summarize(),
            "rollback_reason": rollback_reason,
        }



@app.post("/admin/canary/{percentage}")
async def set_canary(
    percentage: int,
    x_admin_token: str = Header(default=""),
):
    global v2_percent, rollback_reason

    require_admin(x_admin_token)

    if percentage not in (0, 10, 25, 50, 100):
        raise HTTPException(
            status_code=400,
            detail="Allowed percentages: 0, 10, 25, 50, 100",
        )

    async with state_lock:

        # Determine rollback before changing traffic.
        is_rollback = (
            percentage == 0 and v2_percent != 0
        )

        # Reset samples when changing canary stages.
        if percentage != v2_percent:
            samples.clear()
            rollback_reason = None

        # Record manual rollback.
        if is_rollback:
            ROLLBACKS.inc()
            rollback_reason = "Manual rollback"

        # Update traffic distribution.
        v2_percent = percentage
        CANARY_WEIGHT.set(percentage)

        # Emit CloudWatch EMF metrics.
        record_canary_state(
            percentage=percentage,
            rollback=is_rollback,
            reason=rollback_reason
        )

    return {
        "v1_percent": 100 - percentage,
        "v2_percent": percentage,
    }



@app.get("/metrics")
def metrics():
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
):
    async with state_lock:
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

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=5.0)
        ) as client:
            backend = await client.post(
                f"{url}/courses/recommendations",
                json=request.model_dump(),
            )

            status = backend.status_code

            if status != 200:
                try:
                    detail = backend.json().get(
                        "detail",
                        "Backend failed",
                    )
                except (ValueError, AttributeError):
                    detail = "Backend failed"
                raise HTTPException(
                    status_code=status,
                    detail=detail,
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
                        detail="Canary correctness check failed",
                    )

            response.headers["X-Service-Version"] = version
            return result

    except httpx.TimeoutException:
        status = 504
        raise HTTPException(
            status_code=504,
            detail="Backend timeout",
        )

    except httpx.RequestError:
        status = 503
        raise HTTPException(
            status_code=503,
            detail="Backend unavailable",
        )

    except (ValueError, KeyError, TypeError):
        status = 502
        raise HTTPException(
            status_code=502,
            detail="Invalid backend response",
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
            elapsed_seconds=elapsed
        )

        # Exclude expected client validation errors
        # from canary availability calculations.
        if version == "v2" and status != 422:
            await record_v2(
                success=(status == 200),
                latency=elapsed,
                reason=failure_reason,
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
