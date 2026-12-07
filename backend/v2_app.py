import os
import logging

from fastapi import FastAPI, HTTPException, Request

from backend.monitoring.cloudwatch import CloudWatchMiddleware
from backend.monitoring.bedrock_metrics import canary_probe

from backend.schemas.recommendation import (
    RecommendationRequest,
    RecommendationResponse,
)

from backend.services.recommendation_v2 import (
    recommend_courses_v2,
)
from backend.services.recommendation_v1 import (
    UnknownCompletedCoursesError,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="Course Recommendations")
app.add_middleware(CloudWatchMiddleware, version="v2")


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post(
    "/courses/recommendations",
    response_model=RecommendationResponse,
)
def recommendations(
    request: RecommendationRequest,
    http_request: Request,
):
    # ----------------------------------------
    # CANARY FAULT INJECTION
    # ----------------------------------------
    # Used only for testing automatic rollback.
    # When enabled, the service returns HTTP 503
    # without making any paid LLM requests.

    if os.getenv("CANARY_INJECT_FAULT", "0") == "1":
        logger.warning(
            "CANARY TEST: Injected v2 service failure"
        )

        raise HTTPException(
            status_code=503,
            detail="Course recommendation service unavailable.",
            headers={"X-Canary-Fault": "injected"},
        )

    # ----------------------------------------
    # NORMAL AI AGENT EXECUTION
    # ----------------------------------------

    request_id = http_request.headers.get("X-Canary-Request")
    stage_id = http_request.headers.get("X-Canary-Stage")
    context = canary_probe.set(
        {"request_id": request_id, "stage_id": stage_id, "calls": 0}
        if request_id and stage_id else None
    )
    try:
        return recommend_courses_v2(
            request.completed_courses
        )

    except UnknownCompletedCoursesError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "AI recommendation service failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Course recommendation service unavailable."
        )
    finally:
        canary_probe.reset(context)
