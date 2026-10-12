
import re

from backend.services.course_service import check_course_eligibility


def answer_prerequisite_question(question: str):
    """
    Handle questions asking about eligibility for a course.

    Returns None when the question is not a supported
    eligibility question, allowing the normal AI Advisor
    to handle it.
    """

    question_lower = question.lower()

    eligibility_phrases = [
        "can i take",
        "am i eligible",
        "can i enroll",
        "can i register",
        "eligible to take",
    ]

    if not any(
        phrase in question_lower
        for phrase in eligibility_phrases
    ):
        return None

    # Extract course IDs, for example COEN-6313
    course_ids = re.findall(
        r"\b[A-Za-z]{3,5}[-\s]?\d{4}\b",
        question
    )

    course_ids = [
        re.sub(r"\s", "-", code.upper())
        for code in course_ids
    ]

    if not course_ids:
        return (
            "Please specify the course ID you want "
            "to check, such as COEN-6313."
        )

    target_course = course_ids[0]

    # Determine whether the student explicitly
    # stated any completed courses.
    completed_courses = []

    completed_match = re.search(
        r"(?:completed|passed|finished)\s+"
        r"([A-Za-z]{3,5}[-\s]?\d{4})",
        question,
        re.IGNORECASE
    )

    if completed_match:
        completed_id = re.sub(
            r"\s",
            "-",
            completed_match.group(1).upper()
        )
        completed_courses.append(completed_id)

    # Avoid assuming that an unmentioned
    # prerequisite has not been completed.
    if not completed_match:
        return (
            f"To check your eligibility for {target_course}, "
            "please tell me which courses you have completed. "
            f"For example: Can I take {target_course} if I have "
            "completed COMP-6481?"
        )

    result = check_course_eligibility(
        target_course,
        completed_courses
    )

    if result is None:
        return f"Course {target_course} was not found in the database."

    course_name = result.get("course_name") or target_course

    if result["eligible"]:
        return (
            f"Yes, based on the recorded prerequisites, "
            f"you are eligible to take {target_course} "
            f"({course_name}). You have completed the "
            "required prerequisite courses."
        )

    missing = ", ".join(
        result["missing_prerequisites"]
    )

    return (
        f"Based on the recorded prerequisites, you are "
        f"not yet eligible to take {target_course} "
        f"({course_name}). You still need to complete: "
        f"{missing}."
    )
