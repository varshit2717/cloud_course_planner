
import boto3
from botocore.exceptions import ClientError

REGION = "ca-central-1"
MODEL_ID = "ca.amazon.nova-lite-v1:0"

def main():
    client = boto3.client(
        "bedrock-runtime",
        region_name=REGION
    )

    try:
        response = client.converse(
            modelId=MODEL_ID,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "text": "Reply with exactly: Bedrock connection successful."
                        }
                    ]
                }
            ],
            inferenceConfig={
                "maxTokens": 50,
                "temperature": 0
            }
        )

        print("Model response:")

        for block in response["output"]["message"]["content"]:
            if "text" in block:
                print(block["text"])

        print("Token usage:", response.get("usage", {}))

    except ClientError as error:
        print(
            "Bedrock error:",
            error.response["Error"]["Code"]
        )
        print(error.response["Error"]["Message"])


if __name__ == "__main__":
    main()
