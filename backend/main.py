from fastapi import FastAPI

from backend.routes.courses import router as courses_router

from backend.routes.advisor import router as advisor_router


app = FastAPI(
    title="Cloud Course Planner API"
)

app.include_router(
    courses_router,
    prefix="/courses",
    tags=["Courses"]
)

app.include_router(
    advisor_router,
    prefix="/advisor",
    tags=["Academic Advisor"]
)


@app.get("/")
def root():
    return {
        "message": "Cloud Course Planner API is running!"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }