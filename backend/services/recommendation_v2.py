
import json
import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from backend.monitoring.bedrock_metrics import canary_probe, record_bedrock_usage

from backend.monitoring.bedrock_cost import (
    record_bedrock_request_cost,
)

from backend.services.course_service import get_all_courses
from backend.services.recommendation_v1 import (
    recommend_courses_v1,
    normalize_and_validate_completed_courses,
)

AWS_REGION = os.getenv("AWS_REGION", "ca-central-1")
MODEL_ID = os.getenv(
    "BEDROCK_MODEL_ID",
    "ca.amazon.nova-lite-v1:0",
)

bedrock = boto3.client(
    "bedrock-runtime",
    region_name=AWS_REGION,
)

# Amazon Bedrock Converse tool definitions
TOOLS = [
    {
        "toolSpec": {
            "name": "get_course_catalog",
            "description": (
                "Retrieve the current available course "
                "catalog from DynamoDB."
            ),
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {},
                }
            },
        }
    },
    {
        "toolSpec": {
            "name": "find_eligible_courses",
            "description": (
                "Evaluate completed courses against the "
                "DynamoDB catalog and return only eligible "
                "course recommendations."
            ),
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "completed_courses": {
                            "type": "array",
                            "items": {"type": "string"},
                        }
                    },
                    "required": ["completed_courses"],
                }
            },
        }
    },
]


def to_json_value(value):
    """
    Convert DynamoDB Decimal values and other
    non-standard types into JSON-compatible data.
    """
    return json.loads(json.dumps(value, default=str))



def recommend_courses_v2(completed_courses: list[str]) -> dict:
    """
    Bedrock AI Agent v2.

    - Nova Lite selects backend tools.
    - Python executes the requested tools.
    - Eligibility is validated using v1 rules.
    - Student input remains authoritative.
    - The public response matches v1.
    - Observed inference costs are recorded on success or failure.
    """

    normalized = normalize_and_validate_completed_courses(
        completed_courses,
        get_all_courses(),
    )

    system_prompt = [
        {
            "text": (
                "You are an academic course recommendation "
                "AI agent. Use the available tools to find "
                "courses a student is eligible to take. "
                "You must call find_eligible_courses before "
                "completing the request. You may call "
                "get_course_catalog to inspect the courses. "
                "Never invent courses or override "
                "prerequisite rules."
            )
        }
    ]

    messages = [
        {
            "role": "user",
            "content": [
                {
                    "text": (
                        "Find eligible courses for a student "
                        "who completed: "
                        f"{json.dumps(normalized)}"
                    )
                }
            ],
        }
    ]

    validated_result = None
    total_input_tokens = 0
    total_output_tokens = 0

    completed = False
    usage_observed = False

    try:
        for iteration in range(4):

            # Allow initial model-driven tool selection.
            # Require eligibility evaluation on later turns.
            if validated_result is None and iteration > 0:
                tool_choice = {
                    "tool": {"name": "find_eligible_courses"}
                }
            elif validated_result is None:
                tool_choice = {"any": {}}
            else:
                tool_choice = {"auto": {}}

            try:
                response = bedrock.converse(
                    modelId=MODEL_ID,
                    system=system_prompt,
                    messages=messages,
                    toolConfig={
                        "tools": TOOLS,
                        "toolChoice": tool_choice,
                    },
                    inferenceConfig={
                        "maxTokens": 1024,
                        "temperature": 0,
                    },
                )

            except (ClientError, BotoCoreError) as error:
                raise RuntimeError(
                    f"Bedrock AI agent request failed: "
                    f"{type(error).__name__}"
                ) from error

            usage = response.get("usage", {})
            probe = canary_probe.get()
            if probe is not None:
                probe["calls"] += 1

            if (
                "inputTokens" in usage
                and "outputTokens" in usage
            ):
                usage_observed = True

            total_input_tokens += usage.get(
                "inputTokens", 0
            )
            total_output_tokens += usage.get(
                "outputTokens", 0
            )

            record_bedrock_usage(
                model_id=MODEL_ID,
                usage=usage,
            )

            print(
                f"BEDROCK MODEL: {MODEL_ID}",
                flush=True,
            )
            print(
                f"BEDROCK STOP REASON: "
                f"{response.get('stopReason')}",
                flush=True,
            )
            print(
                f"INPUT TOKENS THIS CALL: "
                f"{usage.get('inputTokens', 0)}",
                flush=True,
            )
            print(
                f"OUTPUT TOKENS THIS CALL: "
                f"{usage.get('outputTokens', 0)}",
                flush=True,
            )

            assistant_message = response["output"]["message"]
            stop_reason = response.get("stopReason")

            if stop_reason == "end_turn":
                if validated_result is None:
                    raise RuntimeError(
                        "AI agent finished without running "
                        "the eligibility tool."
                    )

                completed = True
                return validated_result

            if stop_reason != "tool_use":
                raise RuntimeError(
                    f"Unexpected Bedrock stop reason: "
                    f"{stop_reason}"
                )

            messages.append(assistant_message)

            tool_results = []

            for block in assistant_message["content"]:

                if "toolUse" not in block:
                    continue

                tool_use = block["toolUse"]

                tool_name = tool_use["name"]
                tool_use_id = tool_use["toolUseId"]

                print(
                    f"BEDROCK SELECTED TOOL: {tool_name}",
                    flush=True,
                )

                if tool_name == "get_course_catalog":

                    result = get_all_courses()

                elif tool_name == "find_eligible_courses":

                    # Student input remains authoritative.
                    result = recommend_courses_v1(normalized)
                    validated_result = result

                else:
                    raise RuntimeError(
                        f"Unknown AI agent tool: {tool_name}"
                    )

                # Bedrock toolResult JSON must be an object.
                if isinstance(result, list):
                    tool_output = {
                        "courses": to_json_value(result)
                    }
                else:
                    tool_output = to_json_value(result)

                tool_results.append({
                    "toolResult": {
                        "toolUseId": tool_use_id,
                        "content": [
                            {"json": tool_output}
                        ],
                        "status": "success",
                    }
                })

            if not tool_results:
                raise RuntimeError(
                    "Bedrock requested tool use but "
                    "returned no valid tool calls."
                )

            messages.append({
                "role": "user",
                "content": tool_results,
            })

        if validated_result is None:
            raise RuntimeError(
                "Bedrock agent failed to evaluate eligibility."
            )

        # Preserve the existing behavior when the agent
        # reaches its iteration limit with a validated result.
        completed = True
        return validated_result

    finally:
        if usage_observed:

            print(
                f"TOTAL INPUT TOKENS: {total_input_tokens}",
                flush=True,
            )

            print(
                f"TOTAL OUTPUT TOKENS: {total_output_tokens}",
                flush=True,
            )

            print(
                f"AI REQUEST COMPLETED: {completed}",
                flush=True,
            )

            try:
                record_bedrock_request_cost(
                    model_id=MODEL_ID,
                    input_tokens=total_input_tokens,
                    output_tokens=total_output_tokens,
                    completed=completed,
                )

            except Exception as metric_error:
                # Monitoring failures must not replace
                # the original application outcome.
                print(
                    "BEDROCK COST METRIC ERROR: "
                    f"{type(metric_error).__name__}",
                    flush=True,
                )
