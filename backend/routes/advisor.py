import re
import boto3

dynamodb = boto3.resource("dynamodb", region_name="ca-central-1")
courses_table = dynamodb.Table("Courses")

from typing import Annotated
from botocore.exceptions import ClientError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from backend.services.llm_service import (
    ask_academic_advisor
)

from backend.services.course_service import (
    retrieve_relevant_courses
)

from backend.services.prerequisite_advisor import answer_prerequisite_question

router = APIRouter()


class AdvisorQuestion(BaseModel):
    question: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1
        )
    ]


class AdvisorResponse(BaseModel):
    question: str
    answer: str


@router.post(
    "/ask",
    response_model=AdvisorResponse
)
def ask_advisor(
    request: AdvisorQuestion
):

    try:
        question = request.question

        # Check prerequisite-based eligibility
        eligibility_answer = answer_prerequisite_question(question)

        if eligibility_answer is not None:
            return {
            "question": question,
            "answer": eligibility_answer
            }

        # Extract specific course code
        course_code = extract_course_code(question)

        if course_code:

            print("DIRECT COURSE LOOKUP:", course_code, flush=True)

            # Retrieve the exact course from DynamoDB
            course = get_course_by_code(course_code)

            if not course:
                return {
                    "question": question,
                    "answer": (
                        f"I could not find {course_code} "
                        "in the course database."
                    )
                }

            print(
                "COURSE FOUND IN DYNAMODB:",
                course,
                flush=True
            )

            # Answer directly using DynamoDB data
            return {
                "question": question,
                "answer": answer_course_code_question(
                    question,
                    course
                )
            }

        # Existing course filtering
        courses = retrieve_relevant_courses(question)

        if not courses:
            return {
                "question": question,
                "answer": (
                    "I couldn't find any courses matching your request "
                    "in the current course database."
                )
            }

        # Existing LLM Academic Advisor
        answer = ask_academic_advisor(
            question=request.question,
            courses=courses
        )

        return {
            "question": request.question,
            "answer": answer
        }

    except HTTPException:
        raise

    except RuntimeError as e:
        raise HTTPException(
            status_code=503,
            detail=str(e)
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

def extract_course_code(question: str) -> str | None:
    """
    Extract course codes like:
    COEN 6313
    COEN-6313
    coen6313
    coen 6313
    coen-6313
    Coen 6313
    Coen-6313
    Coen6313


    Returns normalized format: COEN-6313
    """
    pattern = r"\b([A-Za-z]{3,4})[-\s]?(\d{4})\b"
    match = re.search(pattern, question)

    if not match:
        return None

    department = match.group(1).upper()
    number = match.group(2)

    return f"{department}-{number}"

def get_course_by_code(course_code: str):
    try:
        response = courses_table.get_item(
            Key={"course_id": course_code}
        )
        return response.get("Item")

    except ClientError as e:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve course data from DynamoDB."
        ) from e

def answer_course_code_question(question: str, course: dict) -> str:
    question_lower = question.lower()

    course_id = course.get("course_id", "Unknown course")
    title = course.get("course_name") or course.get("name") or course.get("title") or "No title available"
    credits = course.get("credits", "Not specified")
    description = course.get("description", "No description available")
    prerequisites = course.get("prerequisites", [])

    if "prerequisite" in question_lower or "prereq" in question_lower:
        if prerequisites:
            prereq_text = ", ".join(prerequisites)
            return f"The prerequisites for {course_id} - {title} are: {prereq_text}."
        else:
            return f"{course_id} - {title} does not have any listed prerequisites."

    if "credit" in question_lower or "credits" in question_lower:
        return f"{course_id} - {title} is worth {credits} credits."

    return (
        f"{course_id} - {title}\n\n"
        f"Credits: {credits}\n"
        f"Description: {description}\n"
        f"Prerequisites: {', '.join(prerequisites) if prerequisites else 'None listed'}"
    )