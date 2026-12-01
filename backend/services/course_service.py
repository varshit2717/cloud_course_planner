import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Attr

AWS_REGION = "ca-central-1"
TABLE_NAME = "Courses"

dynamodb = boto3.resource(
    "dynamodb",
    region_name=AWS_REGION
)

table = dynamodb.Table(TABLE_NAME)


def normalize_course_id(course_id):
    return course_id.strip().upper()


def normalize_prerequisites(prerequisites):
    if prerequisites is None:
        return []

    if isinstance(prerequisites, list):
        return [normalize_course_id(course) for course in prerequisites if course]

    if isinstance(prerequisites, str):
        if prerequisites.strip() == "":
            return []
        return [normalize_course_id(prerequisites)]

    return []


def scan_all_courses():
    try:
        response = table.scan()
        courses = response.get("Items", [])

        while "LastEvaluatedKey" in response:
            response = table.scan(
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            courses.extend(response.get("Items", []))

        return courses

    except ClientError as e:
        raise Exception(f"DynamoDB scan failed: {e.response['Error']['Message']}")


def get_all_courses():
    return scan_all_courses()


def get_course_by_id(course_id):
    try:
        response = table.get_item(
            Key={
                "course_id": normalize_course_id(course_id)
            }
        )

        return response.get("Item")

    except ClientError as e:
        raise Exception(f"DynamoDB get_item failed: {e.response['Error']['Message']}")


def get_courses_by_department(department):
    try:
        response = table.scan(
            FilterExpression=Attr("department").eq(department.upper())
        )

        courses = response.get("Items", [])

        while "LastEvaluatedKey" in response:
            response = table.scan(
                FilterExpression=Attr("department").eq(department.upper()),
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            courses.extend(response.get("Items", []))

        return courses

    except ClientError as e:
        raise Exception(f"DynamoDB department filter failed: {e.response['Error']['Message']}")


def create_course(course):
    try:
        course["course_id"] = normalize_course_id(course["course_id"])

        if "department" in course:
            course["department"] = course["department"].upper()

        course["prerequisites"] = normalize_prerequisites(
            course.get("prerequisites", [])
        )

        table.put_item(Item=course)

        return course

    except ClientError as e:
        raise Exception(f"DynamoDB put_item failed: {e.response['Error']['Message']}")


def update_course(course_id, course):
    try:
        course_id = normalize_course_id(course_id)

        existing_course = get_course_by_id(course_id)

        if not existing_course:
            return None

        course["course_id"] = course_id

        if "department" in course:
            course["department"] = course["department"].upper()

        course["prerequisites"] = normalize_prerequisites(
            course.get("prerequisites", [])
        )

        table.put_item(Item=course)

        return course

    except ClientError as e:
        raise Exception(f"DynamoDB update failed: {e.response['Error']['Message']}")


def delete_course(course_id):
    try:
        course_id = normalize_course_id(course_id)

        existing_course = get_course_by_id(course_id)

        if not existing_course:
            return False

        table.delete_item(
            Key={
                "course_id": course_id
            }
        )

        return True

    except ClientError as e:
        raise Exception(f"DynamoDB delete_item failed: {e.response['Error']['Message']}")


def get_courses_with_no_prerequisites():
    courses = scan_all_courses()

    recommended_courses = []

    for course in courses:
        prerequisites = normalize_prerequisites(course.get("prerequisites", []))

        if len(prerequisites) == 0:
            recommended_courses.append(course)

    return recommended_courses


def get_courses_after_completed_course(completed_course_id):
    completed_course_id = normalize_course_id(completed_course_id)

    courses = scan_all_courses()

    recommended_courses = []

    for course in courses:
        prerequisites = normalize_prerequisites(course.get("prerequisites", []))

        if completed_course_id in prerequisites:
            recommended_courses.append(course)

    return recommended_courses


def check_course_eligibility(course_id, completed_courses):
    course_id = normalize_course_id(course_id)
    completed_courses = [
        normalize_course_id(course)
        for course in completed_courses
    ]

    course = get_course_by_id(course_id)

    if not course:
        return None

    prerequisites = normalize_prerequisites(course.get("prerequisites", []))

    missing_prerequisites = [
        prerequisite
        for prerequisite in prerequisites
        if prerequisite not in completed_courses
    ]

    eligible = len(missing_prerequisites) == 0

    if eligible:
        message = f"You are eligible to take {course_id}."
    else:
        message = (
            f"You are not eligible to take {course_id} yet. "
            f"Missing prerequisites: {', '.join(missing_prerequisites)}."
        )

    return {
        "course_id": course_id,
        "course_name": 
        (
            course.get("course_name")
            or course.get("name")
            or course.get("title")
        ),
        "required_prerequisites": prerequisites,
        "completed_courses": completed_courses,
        "missing_prerequisites": missing_prerequisites,
        "eligible": eligible,
        "message": message
    }

def retrieve_relevant_courses(question: str, limit: int = 5):
    """
    Retrieve courses relevant to a student's question.
    Used by the AI Academic Advisor.
    """
    import re

    courses = get_all_courses()

    # Extract important keywords from the question
    stop_words = {
        "the", "a", "an", "is", "are", "me", "my",
        "show", "find", "recommend", "suggest",
        "course", "courses", "which", "what",
        "can", "i", "take", "for", "in", "on",
        "to", "and", "of", "with", "about"
    }

    keywords = set(
        re.findall(r"[a-z0-9]+", question.lower())
    ) - stop_words

    ranked_courses = []

    for course in courses:
        searchable_text = " ".join(
            str(course.get(field, ""))
            for field in [
                "course_id",
                "name",
                "course_name",
                "title",
                "description",
                "department"
            ]
        ).lower()

        course_words = set(
            re.findall(r"[a-z0-9]+", searchable_text)
        )

        score = len(keywords.intersection(course_words))

        if score > 0:
            ranked_courses.append((score, course))

    # Sort by relevance
    ranked_courses.sort(
        key=lambda item: item[0],
        reverse=True
    )

    return [
        course
        for score, course in ranked_courses[:limit]
    ]