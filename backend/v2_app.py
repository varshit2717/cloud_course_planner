# import os
# from fastapi import FastAPI, HTTPException, Response

# from backend.schemas.recommendation import (
#     RecommendationRequest,
#     RecommendationResponse,
# )
# from backend.services.recommendation_v2 import (
#     recommend_courses_v2,
# )

# app = FastAPI(title="Course Recommendations v2")


# @app.get("/health")
# def health():
#     return {"status": "healthy", "version": "v2"}


# @app.post(
#     "/courses/recommendations",
#     response_model=RecommendationResponse,
# )
# def recommendations(
#     request: RecommendationRequest,
#     response: Response,
# ):
#     response.headers["X-Service-Version"] = "v2"

#     try:
#         return recommend_courses_v2(request.completed_courses)
#     except Exception:
#         raise HTTPException(
#             status_code=503,
#             detail="AI recommendation service unavailable.",
#         )

import os
import logging

from fastapi import FastAPI, HTTPException, Response

from backend.schemas.recommendation import (
    RecommendationRequest,
    RecommendationResponse,
)

from backend.services.recommendation_v2 import (
    recommend_courses_v2,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="Course Recommendations v2")


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "version": "v2"
    }


@app.post(
    "/courses/recommendations",
    response_model=RecommendationResponse,
)
def recommendations(
    request: RecommendationRequest,
    response: Response,
):
    response.headers["X-Service-Version"] = "v2"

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
            detail="Injected failure for canary testing"
        )

    # ----------------------------------------
    # NORMAL AI AGENT EXECUTION
    # ----------------------------------------

    try:
        return recommend_courses_v2(
            request.completed_courses
        )

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "AI recommendation service failed"
        )

        raise HTTPException(
            status_code=503,
            detail="AI recommendation service unavailable."
        )
