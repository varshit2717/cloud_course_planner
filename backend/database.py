import boto3

dynamodb = boto3.resource(
    "dynamodb",
    region_name="ca-central-1"
)

table = dynamodb.Table("Courses")