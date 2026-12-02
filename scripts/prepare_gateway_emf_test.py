import json
import time
from pathlib import Path

source = Path("monitoring/gateway-emf-local.jsonl")

events = []

for line in source.read_text(encoding="utf-8-sig").splitlines():
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        continue

    if event.get("Version") == "v1" and event.get("RequestCount") == 1:
        events.append(event)

if not events:
    raise SystemExit("No v1 request EMF event found")

event = events[-1]

# Use an isolated namespace for this integration test.
event["_aws"]["CloudWatchMetrics"][0]["Namespace"] = (
    "CloudCoursePlanner/EMFTest"
)

# Use a fresh timestamp for the upload.
timestamp = int(time.time() * 1000)
event["_aws"]["Timestamp"] = timestamp

payload = [{
    "timestamp": timestamp,
    "message": json.dumps(event)
}]

output = Path("monitoring/gateway-real-emf-test.json")

output.write_text(
    json.dumps(payload, indent=2),
    encoding="utf-8"
)

print("Real gateway EMF event prepared")
print("Version:", event["Version"])
print("RequestCount:", event["RequestCount"])
print("ErrorCount:", event["ErrorCount"])
print("LatencyMs:", event["LatencyMs"])
