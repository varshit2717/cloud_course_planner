
from fastapi import FastAPI, HTTPException, Response
from backend.monitoring.cloudwatch import CloudWatchMiddleware

from backend.schemas.recommendation import (
    RecommendationRequest,
    RecommendationResponse,
)
from backend.services.recommendation_v1 import (
    UnknownCompletedCoursesError,
    recommend_courses_v1,
)

app = FastAPI(title="Course Recommendations v1")
app.add_middleware(CloudWatchMiddleware, version="v1")


@app.get("/health")
def health():
    return {"status": "healthy", "version": "v1"}


@app.post(
    "/courses/recommendations",
    response_model=RecommendationResponse,
)
def recommendations(
    request: RecommendationRequest,
    response: Response,
):
    response.headers["X-Service-Version"] = "v1"

    try:
        return recommend_courses_v1(request.completed_courses)
    except UnknownCompletedCoursesError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Course recommendation service unavailable.",
        )
