
import json
import os
import time
from decimal import Decimal

from backend.monitoring.bedrock_metrics import canary_probe


def estimate_cost_usd(
    input_tokens,
    output_tokens,
    input_price_per_million,
    output_price_per_million,
):
    """Calculate estimated Bedrock model inference cost."""

    input_cost = (
        Decimal(str(input_tokens))
        * Decimal(str(input_price_per_million))
        / Decimal("1000000")
    )

    output_cost = (
        Decimal(str(output_tokens))
        * Decimal(str(output_price_per_million))
        / Decimal("1000000")
    )

    return float(input_cost + output_cost)


def record_bedrock_request_cost(
    model_id,
    input_tokens,
    output_tokens,
    completed=True,
):
    """Record one completed recommendation's model cost."""

    if os.getenv(
        "CLOUDWATCH_LOGGING_ENABLED", "false"
    ).lower() != "true":
        return

    input_price = os.getenv(
        "BEDROCK_INPUT_PRICE_PER_MILLION"
    )
    output_price = os.getenv(
        "BEDROCK_OUTPUT_PRICE_PER_MILLION"
    )

    # Never publish an invented or zero-cost estimate.
    if not input_price or not output_price:
        return

    cost = estimate_cost_usd(
        input_tokens,
        output_tokens,
        input_price,
        output_price,
    )

    event = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": "CloudCoursePlanner/Bedrock",
                "Dimensions": [["Version"]],
                "Metrics": [
                    {
                        "Name": "ModelCostUSD",
                        "Unit": "None"
                    },
                    {
                        "Name": "RecommendationCount",
                        "Unit": "Count"
                    },
                    {
                        "Name": "InferenceRequestCount",
                        "Unit": "Count"
                    },
                    {
                        "Name": "FailedInferenceRequestCount",
                        "Unit": "Count"
                    }
                ]
            }]
        },
        "Version": "v2",
        "ModelId": model_id,
        "ModelCostUSD": cost,
        "RecommendationCount": int(completed),
        "InferenceRequestCount": 1,
        "FailedInferenceRequestCount": int(not completed),
        "TotalInputTokens": input_tokens,
        "TotalOutputTokens": output_tokens,
        "CostType": "EstimatedModelInference"
    }
    probe = canary_probe.get()
    if probe is not None:
        event.update(
            CanaryRequestId=probe["request_id"],
            CanaryStageId=probe["stage_id"],
            ExpectedBedrockCalls=probe["calls"],
        )

    print(json.dumps(event), flush=True)
