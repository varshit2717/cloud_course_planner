
import re

from backend.services.course_service import check_course_eligibility


COURSE_PATTERN = r"\b[A-Za-z]{3,5}[-\s]?\d{4}\b"

TARGET_PATTERN = (
    r"(?:can\s+i\s+(?:take|enroll(?:\s+in)?|"
    r"register(?:\s+for)?)|"
    r"(?:am\s+i\s+)?eligible(?:\s+to\s+take|\s+for))"
    rf"\s+({COURSE_PATTERN})"
)

COMPLETED_PATTERN = (
    r"\b(?:completed|passed|finished)\s+"
    rf"({COURSE_PATTERN}"
    rf"(?:\s*(?:,|\band\b|&)\s*(?:and\s+)?"
    rf"{COURSE_PATTERN})*)"
)


def normalize_course_code(code: str) -> str:
    """
    Convert supported course code formats into DEPT-1234.
    """

    match = re.fullmatch(
        r"([A-Za-z]{3,5})[-\s]?(\d{4})",
        code.strip()
    )

    if match is None:
        return code.strip().upper()

    return f"{match.group(1).upper()}-{match.group(2)}"


def extract_course_codes(text: str) -> list[str]:
    """
    Extract and normalize course codes, removing duplicates
    while preserving their original order.
    """

    codes = re.findall(COURSE_PATTERN, text)

    return list(dict.fromkeys(
        normalize_course_code(code)
        for code in codes
    ))


def answer_prerequisite_question(question: str):
    """
    Handle natural-language course eligibility questions.

    Returns None for questions outside the supported
    eligibility formats.
    """

    question_lower = question.lower()

    eligibility_phrases = [
        "can i take",
        "am i eligible",
        "can i enroll",
        "can i register",
        "eligible to take",
        "eligible for",
    ]

    if not any(
        phrase in question_lower
        for phrase in eligibility_phrases
    ):
        return None

    # Identify the course the student wants to take.
    target_matches = re.findall(
        TARGET_PATTERN,
        question,
        re.IGNORECASE
    )

    targets = list(dict.fromkeys(
        normalize_course_code(code)
        for code in target_matches
    ))

    if len(targets) != 1:
        return (
            "Please specify one course ID you want "
            "to check, such as COEN-6313."
        )

    target_course = targets[0]

    # Avoid treating explicitly negated completion
    # statements as completed courses.
    if re.search(
        r"\b(?:not|never|haven't|hasn't|didn't|"
        r"have\s+not|did\s+not)\s+"
        r"(?:completed|passed|finished)\b",
        question,
        re.IGNORECASE
    ):
        return (
            f"To check your eligibility for {target_course}, "
            "please list only the courses you have "
            "successfully completed."
        )

    # Extract all explicitly completed courses.
    completed_matches = re.findall(
        COMPLETED_PATTERN,
        question,
        re.IGNORECASE
    )

    completed_courses = []

    for completed_text in completed_matches:
        completed_courses.extend(
            extract_course_codes(completed_text)
        )

    completed_courses = list(dict.fromkeys(completed_courses))

    # Support explicit statements of no completed courses.
    no_completed_courses = re.search(
        r"\b(?:completed|passed|finished)\s+"
        r"(?:no|zero)\s+courses\b",
        question,
        re.IGNORECASE
    )

    if not completed_courses and not no_completed_courses:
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
        return (
            f"Course {target_course} was not found "
            "in the database."
        )

    course_name = result.get("course_name") or target_course

    if result["eligible"]:
        return (
            "Yes, based on the recorded prerequisites, "
            f"you are eligible to take {target_course} "
            f"({course_name}). You satisfy all listed "
            "prerequisite requirements."
        )

    missing = ", ".join(
        result["missing_prerequisites"]
    )

    return (
        "Based on the recorded prerequisites, you are "
        f"not yet eligible to take {target_course} "
        f"({course_name}). You still need to complete: "
        f"{missing}."
    )
