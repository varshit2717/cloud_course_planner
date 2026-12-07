import boto3

def main():
    # Connect to DynamoDB in the same region as our table
    dynamodb = boto3.resource(
        "dynamodb",
        region_name="ca-central-1"
    )

    # Connect to the Courses table
    table = dynamodb.Table("Courses")

    # Retrieve our test course
    response = table.get_item(
        Key={
            "course_id": "COEN-6313"
        }
    )

    course = response.get("Item")

    if course:
        print("Course found!")
        print(course)
    else:
        print("Course not found.")


if __name__ == "__main__":
    main()
