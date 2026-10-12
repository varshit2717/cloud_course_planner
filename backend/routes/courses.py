
from fastapi import APIRouter, HTTPException
import boto3
import logging

from boto3.dynamodb.conditions import Attr
from botocore.exceptions import (
    ClientError,
    NoCredentialsError,
    PartialCredentialsError,
    EndpointConnectionError,
)

from pydantic import BaseModel, Field
from typing import List

from backend.services.course_service import (
    get_courses_with_no_prerequisites,
    get_courses_after_completed_course,
    check_course_eligibility as check_course_eligibility_service,
)

router = APIRouter()
logger = logging.getLogger(__name__)

dynamodb = boto3.resource(
    "dynamodb",
    region_name="ca-central-1"
)
table = dynamodb.Table("Courses")


# ------------------------------
# REQUEST MODELS
# ------------------------------

class EligibilityRequest(BaseModel):
    course_id: str
    completed_courses: List[str] = Field(default_factory=list)


# ------------------------------
# ERROR HANDLING
# ------------------------------

def handle_dynamodb_error(error: Exception):
    """
    Convert AWS and DynamoDB errors into clean API responses.
    """

    if isinstance(error, HTTPException):
        raise error

    logger.error(
        "Course API error",
        exc_info=(type(error), error, error.__traceback__)
    )

    if isinstance(error, (NoCredentialsError, PartialCredentialsError)):
        raise HTTPException(
            status_code=503,
            detail="AWS credentials are not configured correctly."
        )

    if isinstance(error, EndpointConnectionError):
        raise HTTPException(
            status_code=503,
            detail="Could not connect to DynamoDB."
        )

    if isinstance(error, ClientError):
        error_code = error.response.get("Error", {}).get(
            "Code", "Unknown"
        )

        if error_code == "ResourceNotFoundException":
            raise HTTPException(
                status_code=503,
                detail="DynamoDB table was not found."
            )

        if error_code in [
            "AccessDeniedException",
            "UnrecognizedClientException",
            "ExpiredTokenException",
        ]:
            raise HTTPException(
                status_code=403,
                detail="AWS permission or credential error."
            )

        raise HTTPException(
            status_code=503,
            detail=f"DynamoDB error: {error_code}"
        )

    raise HTTPException(
        status_code=500,
        detail="Unexpected server error while reading course data."
    )


# ------------------------------
# DYNAMODB PAGINATION
# ------------------------------

def scan_all_courses(filter_expression=None):
    """
    Retrieve all courses, including additional DynamoDB pages.
    """

    scan_kwargs = {}

    if filter_expression is not None:
        scan_kwargs["FilterExpression"] = filter_expression

    courses = []

    while True:
        response = table.scan(**scan_kwargs)

        courses.extend(response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")

        if not last_key:
            break

        scan_kwargs["ExclusiveStartKey"] = last_key

    return courses


def normalize_course_ids(course_ids):
    return [
        course.strip().upper()
        for course in course_ids
    ]


def normalize_prerequisites(prerequisites):
    if not prerequisites:
        return []

    if isinstance(prerequisites, str):
        return [prerequisites.strip().upper()]

    return [
        prerequisite.strip().upper()
        for prerequisite in prerequisites
    ]


# ------------------------------
# GET ALL COURSES
# ------------------------------

@router.get("/")
def get_all_courses():
    try:
        courses = scan_all_courses()

        return {
            "count": len(courses),
            "courses": courses
        }

    except Exception as error:
        handle_dynamodb_error(error)


# ------------------------------
# GET COURSES BY DEPARTMENT
# ------------------------------

@router.get("/department/{department}")
def get_courses_by_department(department: str):
    try:
        department = department.strip().upper()

        courses = scan_all_courses(
            Attr("department").eq(department)
        )

        return {
            "department": department,
            "count": len(courses),
            "courses": courses
        }

    except Exception as error:
        handle_dynamodb_error(error)


# ------------------------------
# COURSES WITHOUT PREREQUISITES
# ------------------------------

@router.get("/recommend/no-prerequisites")
def recommend_courses_with_no_prerequisites():
    try:
        courses = get_courses_with_no_prerequisites()

        return {
            "message": "Courses with no prerequisites retrieved successfully.",
            "count": len(courses),
            "courses": courses
        }

    except Exception as error:
        handle_dynamodb_error(error)


# ------------------------------
# COURSES AFTER A COMPLETED COURSE
# ------------------------------

@router.get("/recommend/after/{course_id}")
def recommend_courses_after_completed_course(course_id: str):
    try:
        course_id = course_id.strip().upper()

        courses = get_courses_after_completed_course(course_id)

        return {
            "message": f"Courses requiring {course_id} as a prerequisite.",
            "completed_course": course_id,
            "count": len(courses),
            "courses": courses
        }

    except Exception as error:
        handle_dynamodb_error(error)


# ------------------------------
# ELIGIBILITY CHECK
# ------------------------------

@router.post("/eligibility/check")
def check_eligibility(request: EligibilityRequest):
    try:
        result = check_course_eligibility_service(
            request.course_id,
            request.completed_courses
        )

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Course not found."
            )

        return result

    except Exception as error:
        handle_dynamodb_error(error)


# ------------------------------
# ELIGIBILITY CHECK BY COURSE ID
# ------------------------------

@router.post("/{course_id}/eligibility")
def check_eligibility_by_course_id(
    course_id: str,
    request: EligibilityRequest
):
    try:
        result = check_course_eligibility_service(
            course_id,
            request.completed_courses
        )

        if result is None:
            raise HTTPException(
                status_code=404,
                detail=f"Course '{course_id}' not found."
            )

        return {
            "course_id": result["course_id"],
            "prerequisites": result["required_prerequisites"],
            "completed_courses": result["completed_courses"],
            "eligible": result["eligible"],
            "missing_prerequisites": result["missing_prerequisites"]
        }

    except Exception as error:
        handle_dynamodb_error(error)


# ------------------------------
# RECOMMEND ELIGIBLE COURSES
# ------------------------------

@router.post("/recommendations")
def recommend_courses(request: EligibilityRequest):
    try:
        courses = scan_all_courses()

        completed_courses = normalize_course_ids(
            request.completed_courses
        )

        completed_set = set(completed_courses)

        recommendations = []

        for course in courses:
            course_id = course.get(
                "course_id", ""
            ).strip().upper()

            if course_id in completed_set:
                continue

            prerequisites = normalize_prerequisites(
                course.get("prerequisites", [])
            )

            missing_prerequisites = [
                prerequisite
                for prerequisite in prerequisites
                if prerequisite not in completed_set
            ]

            if not missing_prerequisites:
                recommendations.append({
                    "course_id": course_id,
                    "course_name": (
                        course.get("course_name")
                        or course.get("name")
                        or course.get("title")
                    ),
                    "department": course.get("department"),
                    "credits": course.get("credits"),
                    "prerequisites": prerequisites
                })

        return {
            "completed_courses": completed_courses,
            "recommendation_count": len(recommendations),
            "recommended_courses": recommendations
        }

    except Exception as error:
        handle_dynamodb_error(error)


# ------------------------------
# GET COURSE BY ID
# ------------------------------

@router.get("/{course_id}")
def get_course_by_id(course_id: str):
    try:
        course_id = course_id.strip().upper()

        response = table.get_item(
            Key={"course_id": course_id}
        )

        course = response.get("Item")

        if not course:
            raise HTTPException(
                status_code=404,
                detail=f"Course '{course_id}' not found."
            )

        return course

    except Exception as error:
        handle_dynamodb_error(error)
