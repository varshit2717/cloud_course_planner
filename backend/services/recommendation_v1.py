
from backend.services.course_service import (
    get_all_courses,
    normalize_prerequisites
)

import re


class UnknownCompletedCoursesError(ValueError):
    """Raised when a completed course is absent from the catalog."""

    def __init__(self, course_ids: list[str]):
        self.course_ids = course_ids
        super().__init__(
            "Unknown completed course(s): " + ", ".join(course_ids)
        )


def normalize_course_code(course_id: str) -> str:
    """
    Convert COEN 6313, coen6313, and COEN-6313
    into the standardized COEN-6313 format.
    """
    value = course_id.strip().upper()

    match = re.fullmatch(r"([A-Z]{3,5})[\s-]?(\d{4})", value)

    if match:
        return f"{match.group(1)}-{match.group(2)}"

    return value


def normalize_and_validate_completed_courses(
    completed_courses: list[str],
    courses: list[dict],
) -> list[str]:
    normalized = list(dict.fromkeys(
        normalize_course_code(course)
        for course in completed_courses
    ))

    catalog_ids = {
        normalize_course_code(course.get("course_id", ""))
        for course in courses
        if course.get("course_id")
    }
    unknown = [
        course_id
        for course_id in normalized
        if course_id not in catalog_ids
    ]
    if unknown:
        raise UnknownCompletedCoursesError(unknown)

    return normalized


def recommend_courses_v1(completed_courses: list[str]) -> dict:
    """
    Deterministic recommendation service (v1).

    Rules:
    1. Retrieve courses from DynamoDB.
    2. Exclude already completed courses.
    3. Check all listed prerequisites.
    4. Recommend only eligible courses.
    5. Return a consistent API response.
    """

    courses = get_all_courses()
    normalized_completed = normalize_and_validate_completed_courses(
        completed_courses,
        courses,
    )

    completed_set = set(normalized_completed)

    recommended_courses = []

    for course in courses:
        course_id = normalize_course_code(
            course.get("course_id", "")
        )

        if not course_id or course_id in completed_set:
            continue

        prerequisites = [
            normalize_course_code(prerequisite)
            for prerequisite in normalize_prerequisites(
                course.get("prerequisites", [])
            )
        ]

        missing_prerequisites = [
            prerequisite
            for prerequisite in prerequisites
            if prerequisite not in completed_set
        ]

        if missing_prerequisites:
            continue

        recommended_courses.append({
            "course_id": course_id,
            "course_name": (
                course.get("course_name")
                or course.get("name")
                or course.get("title")
                or course_id
            ),
            "department": course.get("department"),
            "credits": int(course["credits"])
                if course.get("credits") is not None
                else None,
            "prerequisites": prerequisites
        })

    recommended_courses.sort(
        key=lambda course: course["course_id"]
    )

    return {
        "completed_courses": normalized_completed,
        "recommendation_count": len(recommended_courses),
        "recommended_courses": recommended_courses
    }
