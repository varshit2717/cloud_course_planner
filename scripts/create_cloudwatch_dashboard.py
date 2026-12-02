
import json
from pathlib import Path

REGION = "ca-central-1"
GATEWAY = "CloudCoursePlanner/Gateway"
BEDROCK = "CloudCoursePlanner/Bedrock"


def widget(title, metrics, x, y, statistic="Sum", axis=None):
    properties = {
        "title": title,
        "region": REGION,
        "view": "timeSeries",
        "stacked": False,
        "period": 60,
        "stat": statistic,
        "metrics": metrics,
    }

    if axis:
        properties["yAxis"] = {"left": axis}

    return {
        "type": "metric",
        "x": x,
        "y": y,
        "width": 12,
        "height": 6,
        "properties": properties,
    }


widgets = [
    # Total client requests by backend version
    widget(
        "Request Count: v1 vs v2",
        [
            [GATEWAY, "RequestCount", "Version", "v1"],
            [GATEWAY, "RequestCount", "Version", "v2"],
        ],
        0, 0,
    ),

    # HTTP errors divided by total requests
        # Service errors divided by eligible requests
    widget(
        "Service Error Rate (%)",
        [
            [GATEWAY, "ErrorCount", "Version", "v1",
             {"id": "e1", "visible": False}],

            [GATEWAY, "AvailabilityRequestCount",
             "Version", "v1",
             {"id": "r1", "visible": False}],

            [GATEWAY, "ErrorCount", "Version", "v2",
             {"id": "e2", "visible": False}],

            [GATEWAY, "AvailabilityRequestCount",
             "Version", "v2",
             {"id": "r2", "visible": False}],

            [{"expression": "IF(r1>0,100*e1/r1)",
              "label": "v1 Error Rate", "id": "m1"}],

            [{"expression": "IF(r2>0,100*e2/r2)",
              "label": "v2 Error Rate", "id": "m2"}],
        ],
        12, 0,
        axis={"min": 0, "max": 100},
    ),

    # End-to-end gateway p95
    widget(
        "p95 Response Latency (ms)",
        [
            [GATEWAY, "AvailabilityLatencyMs", "Version", "v1"],
            [GATEWAY, "AvailabilityLatencyMs", "Version", "v2"],
        ],
        0, 6,
        statistic="p95",
    ),

    # Current configured canary weight
    widget(
        "Canary Traffic Weight (%)",
        [[GATEWAY, "CanaryWeight"]],
        12, 6,
        statistic="Maximum",
        axis={"min": 0, "max": 100},
    ),

    widget(
        "Rollback Events",
        [[GATEWAY, "RollbackCount"]],
        0, 12,
    ),

    widget(
        "Bedrock Token Consumption",
        [
            [BEDROCK, "InputTokens", "Version", "v2"],
            [BEDROCK, "OutputTokens", "Version", "v2"],
        ],
        12, 12,
    ),

    widget(
        "Estimated Bedrock Model Cost (USD)",
        [[BEDROCK, "ModelCostUSD", "Version", "v2"]],
        0, 18,
    ),

    widget(
        "Correctness Checks",
        [
            [GATEWAY, "CorrectnessPassed", "Version", "v2"],
            [GATEWAY, "CorrectnessFailed", "Version", "v2"],
        ],
        12, 18,
    ),
]

dashboard = {"widgets": widgets}

output = Path("monitoring/cloudwatch-dashboard.json")
output.parent.mkdir(parents=True, exist_ok=True)

output.write_text(
    json.dumps(dashboard, indent=2),
    encoding="utf-8"
)

print(f"Created {output}")
print(f"Dashboard widgets: {len(widgets)}")
