
import json
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

REGION = "ca-central-1"

alarms_path = Path("monitoring/cloudwatch-alarms.json")

alarms = json.loads(
    alarms_path.read_text(encoding="utf-8")
)

cloudwatch = boto3.client(
    "cloudwatch",
    region_name=REGION
)

for alarm in alarms:
    name = alarm["AlarmName"]

    # Safety: prevent alarm actions during this POC stage.
    alarm["ActionsEnabled"] = False
    alarm["AlarmActions"] = []
    alarm["OKActions"] = []
    alarm["InsufficientDataActions"] = []

    try:
        cloudwatch.put_metric_alarm(**alarm)
        print(f"CREATED: {name}")

    except ClientError as error:
        print(f"FAILED: {name}")
        print(error)
        raise SystemExit(1)

print("CloudWatch alarm deployment completed.")
