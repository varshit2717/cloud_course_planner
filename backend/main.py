from fastapi import FastAPI, HTTPException
from backend.dynamodb_client import (
    get_all_courses,
    get_course_by_id,
    add_course,
    update_course,
    delete_course
)

from pydantic import BaseModel


class Course(BaseModel):
    course_id: str
    course_name: str
    credits: int
    department: str
    description: str

app = FastAPI(
    title="Cloud Course Planner API",
    description="API for course planning and AI academic advising",
    version="1.0.0"
)


@app.get("/")
def root():
    return {"message": "Cloud Course Planner API is running!"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/courses")
def courses():
    courses = get_all_courses()
    return {
        "source": "DynamoDB",
        "count": len(courses),
        "courses": courses
    }


@app.get("/courses/{course_id}")
def course_detail(course_id: str):
    course = get_course_by_id(course_id)

    if not course:
        raise HTTPException(status_code=404, detail="Course not found")

    return {
        "source": "DynamoDB",
        "course": course
    }

@app.post("/courses")
def create_course(course: Course):
    existing_course = get_course_by_id(course.course_id)

    if existing_course:
        raise HTTPException(
            status_code=409,
            detail="Course already exists"
        )

    new_course = add_course(course.model_dump())

    return {
        "message": "Course added successfully",
        "course": new_course
    }

@app.put("/courses/{course_id}")
def edit_course(course_id: str, course: Course):
    existing_course = get_course_by_id(course_id)

    if not existing_course:
        raise HTTPException(
            status_code=404,
            detail="Course not found"
        )

    updated_course = update_course(
        course_id,
        course.model_dump()
    )

    return {
        "message": "Course updated successfully",
        "course": updated_course
    }

@app.delete("/courses/{course_id}")
def remove_course(course_id: str):
    existing_course = get_course_by_id(course_id)

    if not existing_course:
        raise HTTPException(
            status_code=404,
            detail="Course not found"
        )

    deleted_course = delete_course(course_id)

    return {
        "message": "Course deleted successfully",
        "course": deleted_course
    }