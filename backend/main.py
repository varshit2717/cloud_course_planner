from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List

app = FastAPI(
    title="Cloud Course Planner & AI Academic Advisor"
)


# Temporary course data
# Later, this data will come from AWS DynamoDB
courses = [
    {
        "course_id": "COEN6313",
        "course_name": "Programming on Cloud",
        "credits": 4
    },
    {
        "course_id": "COEN6861",
        "course_name": "Higher Layer Telecommunications Protocols",
        "credits": 4
    },
    {
        "course_id": "ENGR6971",
        "course_name": "Project and Report 1",
        "credits": 4
    }
]

class CoursePlan(BaseModel):
    student_id: str
    semester: str
    course_ids: List[str]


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


@app.get("/courses")
def get_courses():
    return {
        "courses": courses
    }

@app.get("/courses/{course_id}")
def get_course(course_id: str):
    for course in courses:
        if course["course_id"].lower() == course_id.lower():
            return course

    raise HTTPException(
        status_code=404,
        detail="Course not found"
    )

@app.post("/plans")
def create_plan(plan: CoursePlan):
    selected_courses = []

    for course_id in plan.course_ids:
        course = next(
            (
                course for course in courses
                if course["course_id"].lower() == course_id.lower()
            ),
            None
        )

        if course is None:
            raise HTTPException(
                status_code=404,
                detail=f"Course {course_id} not found"
            )

        selected_courses.append(course)

    return {
        "student_id": plan.student_id,
        "semester": plan.semester,
        "courses": selected_courses,
        "total_credits": sum(
            course["credits"] for course in selected_courses
        )
    }