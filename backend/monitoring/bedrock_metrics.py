
import json
import os
import time
from contextvars import ContextVar


canary_probe = ContextVar("canary_probe", default=None)


def record_bedrock_usage(model_id, usage):
    """Emit CloudWatch EMF token usage for one Bedrock call."""

    if os.getenv(
        "CLOUDWATCH_LOGGING_ENABLED", "false"
    ).lower() != "true":
        return

    input_tokens = int(usage.get("inputTokens", 0))
    output_tokens = int(usage.get("outputTokens", 0))

    event = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": "CloudCoursePlanner/Bedrock",
                    "Dimensions": [["Version"]],
                    "Metrics": [
                        {
                            "Name": "BedrockCalls",
                            "Unit": "Count"
                        },
                        {
                            "Name": "InputTokens",
                            "Unit": "Count"
                        },
                        {
                            "Name": "OutputTokens",
                            "Unit": "Count"
                        }
                    ]
                }
            ]
        },
        "Version": "v2",
        "ModelId": model_id,
        "BedrockCalls": 1,
        "InputTokens": input_tokens,
        "OutputTokens": output_tokens
    }
    probe = canary_probe.get()
    if probe is not None:
        event.update(
            CanaryRequestId=probe["request_id"],
            CanaryStageId=probe["stage_id"],
            BedrockCallIndex=probe["calls"],
            UsageComplete="inputTokens" in usage and "outputTokens" in usage,
        )

    print(json.dumps(event), flush=True)
