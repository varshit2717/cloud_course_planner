
import json
import time
from pathlib import Path

timestamp = int(time.time() * 1000)

event = {
    "_aws": {
        "Timestamp": timestamp,
        "CloudWatchMetrics": [{
            "Namespace": "CloudCoursePlanner/EMFTest",
            "Dimensions": [["Version"]],
            "Metrics": [
                {"Name": "RequestCount", "Unit": "Count"},
                {"Name": "ErrorCount", "Unit": "Count"},
                {"Name": "LatencyMs", "Unit": "Milliseconds"}
            ]
        }]
    },
    "Version": "v2",
    "RequestCount": 1,
    "ErrorCount": 0,
    "LatencyMs": 125.0,
    "TestType": "SyntheticIngestion"
}

payload = [{
    "timestamp": timestamp,
    "message": json.dumps(event)
}]

output = Path("monitoring/cloudwatch-test-events.json")
output.write_text(
    json.dumps(payload, indent=2),
    encoding="utf-8"
)

print(f"Created {output}")
print("Synthetic EMF event prepared")
