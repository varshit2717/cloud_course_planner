"""Generate ECS registration payloads locally from the verified recovery task definition."""

import argparse
import copy
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

import boto3

REGION = "ca-central-1"
BUCKET = "cloud-course-planner-evidence-657749620689"
CONTROLLER_ROLE = "arn:aws:iam::657749620689:role/CloudCoursePlanner-CanaryControllerRole"
REGISTER_FIELDS = {
    "family", "taskRoleArn", "executionRoleArn", "networkMode", "containerDefinitions",
    "volumes", "placementConstraints", "requiresCompatibilities", "cpu", "memory",
    "pidMode", "ipcMode", "proxyConfiguration", "inferenceAccelerators", "ephemeralStorage",
    "runtimePlatform", "enableFaultInjection", "tags",
}


def label_task(definition, component, environment):
    labels = {
        "Project": "CloudCoursePlanner", "Version": "Shared",
        "Component": component, "Environment": environment,
    }
    managed_keys = {key.casefold() for key in labels}
    definition["tags"] = [
        tag for tag in definition.get("tags", [])
        if tag["key"].casefold() not in managed_keys
    ] + [{"key": key, "value": value} for key, value in labels.items()]


def set_environment(container, **values):
    environment = {
        item["name"]: item["value"] for item in container.get("environment", [])
    }
    for key, value in values.items():
        if value is None:
            environment.pop(key, None)
        else:
            environment[key] = value
    container["environment"] = [
        {"name": name, "value": value} for name, value in sorted(environment.items())
    ]


def positive_price(value):
    try:
        price = Decimal(value)
    except (TypeError, InvalidOperation) as error:
        raise ValueError("Supply verified positive input and output prices per million tokens") from error
    if not price.is_finite() or price <= 0:
        raise ValueError("Supply verified positive input and output prices per million tokens")
    return str(price)


def build_definitions(source, image, url, input_price=None, output_price=None):
    if not re.fullmatch(r"\S+@sha256:[0-9a-f]{64}", image):
        raise ValueError("Supply the published ECR image by digest")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        raise ValueError("Supply the verified production HTTPS URL")
    if source.get("networkMode") != "awsvpc" or "FARGATE" not in source.get("requiresCompatibilities", []):
        raise ValueError("Recovery task definition must support Fargate with awsvpc")
    runtime = source.get("runtimePlatform") or {}
    if runtime.get("cpuArchitecture", "X86_64") != "X86_64" or runtime.get("operatingSystemFamily", "LINUX") != "LINUX":
        raise ValueError("This release requires Linux x86_64")
    app = copy.deepcopy({key: value for key, value in source.items() if key in REGISTER_FIELDS})
    containers = {item["name"]: item for item in app["containerDefinitions"]}
    if set(containers) != {"Main", "v1", "v2"}:
        raise ValueError("Review the recovery task: expected Main, v1 and v2 containers")
    gateway, v1, v2 = (containers[name] for name in ("Main", "v1", "v2"))
    token_ref = next((item for item in gateway.get("secrets", []) if item["name"] == "CANARY_ADMIN_TOKEN"), None)
    if not token_ref or not token_ref["valueFrom"].startswith(f"arn:aws:secretsmanager:{REGION}:657749620689:secret:"):
        raise ValueError("The recovery task must reference the existing administrator secret")
    app_logs = gateway["logConfiguration"]
    if app_logs["logDriver"] != "awslogs" or app_logs["options"]["awslogs-region"] != REGION:
        raise ValueError("The gateway must publish logs to CloudWatch in the experiment region")
    group = app_logs["options"]["awslogs-group"]
    for container in containers.values():
        if any(item["name"] == "CANARY_ADMIN_TOKEN" for item in container.get("environment", [])):
            raise ValueError("An administrator token was found in plaintext ECS configuration")
        container["image"] = image
        set_environment(
            container, CANARY_WATCHDOG_ENABLED=None, CANARY_HEARTBEAT_TIMEOUT=None,
            CANARY_ISOLATED_GATEWAY=None,
            CLOUDWATCH_LOGGING_ENABLED="true", CLOUDWATCH_LOG_OUTPUT="stdout",
        )
    if v2["logConfiguration"]["options"]["awslogs-group"] != group:
        raise ValueError("Gateway and v2 must publish to the controller's CloudWatch log group")
    gateway_command = gateway.get("command", [])

    if (
        "backend.gateway:app" not in gateway_command
        or "--reload" in gateway_command
    ):
        raise ValueError(
            "Review the gateway command before configuring a single worker"
        )

    worker_settings = []

    for index, value in enumerate(gateway_command):
        if value == "--workers":
            if index + 1 >= len(gateway_command):
                raise ValueError("Missing gateway worker count")

            worker_settings.append(gateway_command[index + 1])

        elif value.startswith("--workers="):
            worker_settings.append(value.split("=", 1)[1])

    if not worker_settings:
        gateway["command"] = [
            *gateway_command, "--workers", "1"
        ]

    elif worker_settings == ["1"]:
        gateway["command"] = gateway_command

    else:
        raise ValueError(
            "Gateway must have exactly one explicit worker setting "
            "with a value of 1"
        )
    set_environment(gateway, CANARY_WATCHDOG_ENABLED="true", CANARY_HEARTBEAT_TIMEOUT="60", V2_PERCENT=None)
    old_v2_env = {item["name"]: item["value"] for item in v2["environment"]}
    set_environment(
        v2, CANARY_INJECT_FAULT="0",
        BEDROCK_INPUT_PRICE_PER_MILLION=positive_price(input_price or old_v2_env.get("BEDROCK_INPUT_PRICE_PER_MILLION")),
        BEDROCK_OUTPUT_PRICE_PER_MILLION=positive_price(output_price or old_v2_env.get("BEDROCK_OUTPUT_PRICE_PER_MILLION")),
    )

    worker = {
        "name": "controller", "image": image, "essential": True,
        "command": ["python", "scripts/run_canary_experiment.py"], "stopTimeout": 120,
        "secrets": [copy.deepcopy(token_ref)],
        "logConfiguration": {
            "logDriver": "awslogs",
            "options": {
                "awslogs-group": group, "awslogs-region": REGION, "awslogs-stream-prefix": "canary",
            },
        },
    }
    set_environment(
        worker, AWS_REGION=REGION, CANARY_LOG_GROUP=group, CANARY_BASE_URL=url,
        CANARY_NON_INTERACTIVE="1", CANARY_EVIDENCE_BUCKET=BUCKET,
        CANARY_EVIDENCE_PREFIX="canary",
    )
    controller = {
        "family": "cloud-course-planner-canary-controller", "networkMode": "awsvpc",
        "requiresCompatibilities": ["FARGATE"], "cpu": "256", "memory": "512",
        "runtimePlatform": {"cpuArchitecture": "X86_64", "operatingSystemFamily": "LINUX"},
        "executionRoleArn": app["executionRoleArn"], "taskRoleArn": CONTROLLER_ROLE,
        "containerDefinitions": [worker],
    }

    isolated = copy.deepcopy(app)
    isolated["family"] = "cloud-course-planner-canary-isolated"
    for container in isolated["containerDefinitions"]:
        container["logConfiguration"]["options"]["awslogs-stream-prefix"] = "canary-isolated"
        if container["name"] == "Main":
            set_environment(container, CANARY_ISOLATED_GATEWAY="1")
        else:
            command = container["command"]
            command[command.index("--host") + 1] = "127.0.0.1"
            container["portMappings"] = []
    label_task(app, "Application", "Production")
    label_task(controller, "Controller", "Experiment")
    label_task(isolated, "Application", "Experiment")
    return {"application": app, "controller": controller, "isolated": isolated}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recovery", default="cloud-course-planner-canary:9")
    parser.add_argument("--out", type=Path, default=Path(".canary-deploy"))
    parser.add_argument("--image", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--input-price")
    parser.add_argument("--output-price")
    args = parser.parse_args()
    ecs = boto3.client("ecs", region_name=REGION)
    description = ecs.describe_task_definition(taskDefinition=args.recovery, include=["TAGS"])
    task = description["taskDefinition"]
    if task["status"] != "ACTIVE":
        raise SystemExit("Recovery task definition is not active")
    task["tags"] = description.get("tags", [])
    definitions = build_definitions(task, args.image, args.base_url, args.input_price, args.output_price)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, definition in definitions.items():
        with (args.out / f"{name}.json").open("x", encoding="utf-8") as file:
            json.dump(definition, file, indent=2)
    print(f"Generated three registration payloads in {args.out}")
    print(f"Recovery task definition {task['taskDefinitionArn']}")


if __name__ == "__main__":
    main()
