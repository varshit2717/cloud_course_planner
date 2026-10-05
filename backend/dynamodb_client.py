import boto3
from boto3.dynamodb.conditions import Key

REGION_NAME = "ca-central-1"
TABLE_NAME = "Courses"

dynamodb = boto3.resource("dynamodb", region_name=REGION_NAME)
table = dynamodb.Table(TABLE_NAME)


def get_all_courses():
    response = table.scan()
    return response.get("Items", [])


def get_course_by_id(course_id: str):
    response = table.get_item(
        Key={
            "course_id": course_id
        }
    )
    return response.get("Item")

def add_course(course: dict):
    table.put_item(Item=course)
    return course

def update_course(course_id: str, course: dict):
    response = table.update_item(
        Key={
            "course_id": course_id
        },
        UpdateExpression="""
            SET course_name = :course_name,
                credits = :credits,
                department = :department,
                description = :description
        """,
        ExpressionAttributeValues={
            ":course_name": course["course_name"],
            ":credits": course["credits"],
            ":department": course["department"],
            ":description": course["description"]
        },
        ReturnValues="ALL_NEW"
    )

    return response.get("Attributes")

def delete_course(course_id: str):
    response = table.delete_item(
        Key={
            "course_id": course_id
        },
        ReturnValues="ALL_OLD"
    )

    return response.get("Attributes")