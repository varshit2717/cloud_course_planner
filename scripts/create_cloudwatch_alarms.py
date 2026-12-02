
import json
from pathlib import Path

REGION = "ca-central-1"
NAMESPACE = "CloudCoursePlanner/Gateway"
OUTPUT = Path("monitoring/cloudwatch-alarms.json")

VERSION = [{"Name": "Version", "Value": "v2"}]


def metric_query(metric_id, name, stat="Sum"):
    return {
        "Id": metric_id,
        "MetricStat": {
            "Metric": {
                "Namespace": NAMESPACE,
                "MetricName": name,
                "Dimensions": VERSION,
            },
            "Period": 60,
            "Stat": stat,
        },
        "ReturnData": False,
    }


def base_alarm(name, description, threshold):
    return {
        "AlarmName": name,
        "AlarmDescription": description,
        "ComparisonOperator": "GreaterThanThreshold",
        "Threshold": threshold,
        "EvaluationPeriods": 1,
        "DatapointsToAlarm": 1,
        "TreatMissingData": "notBreaching",
        "ActionsEnabled": False,
    }


# Alarm 1: v2 HTTP error rate
error_alarm = base_alarm(
    "CCP-v2-HighErrorRate",
    "v2 error rate exceeds 5% with at least 10 requests",
    5.0,
)

error_alarm["Metrics"] = [
    metric_query("errors", "ErrorCount"),
    metric_query("requests", "AvailabilityLatencyMs"),
    {
        "Id": "errorrate",
        "Expression": "IF(requests>=10,100*errors/requests,0)",
        "Label": "v2 error rate (%)",
        "ReturnData": True,
    },
]


# Alarm 2: v2 p95 response latency
latency_alarm = base_alarm(
    "CCP-v2-HighP95Latency",
    "v2 p95 response latency exceeds 30000 ms",
    30000.0,
)

latency_alarm.update({
    "Namespace": NAMESPACE,
    "MetricName": "AvailabilityLatencyMs",
    "Dimensions": VERSION,
    "ExtendedStatistic": "p95",
    "Period": 60,
    "EvaluateLowSampleCountPercentile": "ignore",
})


# Alarm 3: incorrect v2 responses
correctness_alarm = base_alarm(
    "CCP-v2-CorrectnessFailure",
    "At least one v2 correctness comparison failed",
    0.0,
)

correctness_alarm.update({
    "Namespace": NAMESPACE,
    "MetricName": "CorrectnessFailed",
    "Dimensions": VERSION,
    "Statistic": "Sum",
    "Period": 60,
})


alarms = [
    error_alarm,
    latency_alarm,
    correctness_alarm,
]

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(
    json.dumps(alarms, indent=2),
    encoding="utf-8",
)

print(f"Created {OUTPUT}")
print(f"Alarms: {len(alarms)}")
for alarm in alarms:
    print("-", alarm["AlarmName"])
