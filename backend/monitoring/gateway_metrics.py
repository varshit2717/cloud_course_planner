
import json
import os
import time


NAMESPACE = "CloudCoursePlanner/Gateway"


def emit_metrics(metrics, units, dimensions=None, properties=None):

    if os.getenv(
        "CLOUDWATCH_LOGGING_ENABLED", "false"
    ).lower() != "true":
        return

    dimensions = dimensions or {}
    properties = properties or {}

    event = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [
                        list(dimensions.keys())
                    ],
                    "Metrics": [
                        {
                            "Name": name,
                            "Unit": units[name]
                        }
                        for name in metrics
                    ]
                }
            ]
        },
        **dimensions,
        **metrics,
        **properties
    }

    print(json.dumps(event), flush=True)


def record_gateway_request(
    version,
    status,
    elapsed_seconds,
    *,
    probe_id=None,
    stage_id=None,
    injected_fault=False,
):
    validation_error = status == 422
    eligible = not validation_error

    metrics = {
        "RequestCount": 1,
        "AvailabilityRequestCount": int(eligible),
        "ValidationErrorCount": int(validation_error),
        "ErrorCount": int(eligible and status != 200),
        "TimeoutCount": int(status == 504),
        "LatencyMs": round(
            elapsed_seconds * 1000, 3
        ),
    }

    units = {
        "RequestCount": "Count",
        "AvailabilityRequestCount": "Count",
        "ValidationErrorCount": "Count",
        "ErrorCount": "Count",
        "TimeoutCount": "Count",
        "LatencyMs": "Milliseconds",
    }

    # Match the canary latency evaluation population.
    if eligible:
        metrics["AvailabilityLatencyMs"] = metrics["LatencyMs"]
        units["AvailabilityLatencyMs"] = "Milliseconds"

    emit_metrics(
        metrics=metrics,
        units=units,
        dimensions={
            "Version": version
        },
        properties={
            "StatusCode": status,
            **({"CanaryRequestId": probe_id, "CanaryStageId": stage_id} if probe_id else {}),
            **({"InjectedFault": True} if injected_fault else {}),
        }
    )


def record_correctness(passed):

    emit_metrics(
        metrics={
            "CorrectnessChecks": 1,
            "CorrectnessPassed": int(passed),
            "CorrectnessFailed": int(not passed)
        },
        units={
            "CorrectnessChecks": "Count",
            "CorrectnessPassed": "Count",
            "CorrectnessFailed": "Count"
        },
        dimensions={
            "Version": "v2"
        }
    )


def record_canary_state(
    percentage,
    rollback=False,
    reason=None,
    *,
    event=None,
    controller_id=None,
    stage_id=None,
    outcome=None,
):
    emit_metrics(
        metrics={
            "CanaryWeight": percentage,
            "RollbackCount": int(rollback)
        },
        units={
            "CanaryWeight": "Percent",
            "RollbackCount": "Count"
        },
        properties={
            "RollbackReason": reason or "",
            "CanaryEvent": event or "",
            "CanaryControllerId": controller_id or "",
            "CanaryStageId": stage_id or "",
            "ControllerOutcome": outcome or "",
        }
    )
