from fastapi import FastAPI

app = FastAPI(
    title="Cloud Course Planner & AI Academic Advisor"
)


@app.get("/")
def home():
    return {
        "message": "Cloud Course Planner API is running!"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }