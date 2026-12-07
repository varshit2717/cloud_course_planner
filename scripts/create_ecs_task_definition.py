
import json
from pathlib import Path

ACCOUNT = "657749620689"
REGION = "ca-central-1"

TASK_ROLE = (
    f"arn:aws:iam::{ACCOUNT}:role/"
    "CloudCoursePlanner-ECSTaskRole"
)

EXECUTION_ROLE = (
    f"arn:aws:iam::{ACCOUNT}:role/"
    "ecsTaskExecutionRole"
)

LOG_GROUP = "/aws/ecs/default/cloud-course-planner-5700"

# Proposed image tags.
# These must be built and pushed to ECR before deployment.
ECR = (
    f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/"
    "cloud-course-planner"
)


def environment(values):
    return [
        {"name": name, "value": str(value)}
        for name, value in values.items()
    ]


def container(name, image, module, port, cpu, env):
    return {
        "name": name,
        "image": image,
        "essential": True,
        "cpu": cpu,
        "command": [
            "uvicorn",
            module,
            "--host", "0.0.0.0",
            "--port", str(port),
        ],
        "portMappings": [
            {
                "name": f"{name.lower()}-{port}-tcp",
                "containerPort": port,
                "protocol": "tcp",
            }
        ],
        "environment": environment(env),
        "healthCheck": {
            "command": [
                "CMD-SHELL",
                (
                    "python -c \"import urllib.request; "
                    f"urllib.request.urlopen('http://127.0.0.1:{port}/health', "
                    "timeout=3).read()\""
                ),
            ],
            "interval": 30,
            "timeout": 5,
            "retries": 3,
            "startPeriod": 60,
        },
        "logConfiguration": {
            "logDriver": "awslogs",
            "options": {
                "awslogs-group": LOG_GROUP,
                "awslogs-region": REGION,
                "awslogs-stream-prefix": name,
            },
        },
    }


gateway = container(
    name="Main",
    image=f"{ECR}:canary-gateway-v1",
    module="backend.gateway:app",
    port=8000,
    cpu=128,
    env={
        "V1_URL": "http://127.0.0.1:8001",
        "V2_URL": "http://127.0.0.1:8002",
        "V2_PERCENT": "0",
        "CLOUDWATCH_LOGGING_ENABLED": "true",
    },
)

gateway["secrets"] = [
    {
        "name": "CANARY_ADMIN_TOKEN",
        "valueFrom": "arn:aws:secretsmanager:ca-central-1:657749620689:secret:cloud-course-planner/canary-admin-token-LQN1q1",
    }
]

v1 = container(
    name="v1",
    image=f"{ECR}:canary-v1-r1",
    module="backend.v1_app:app",
    port=8001,
    cpu=128,
    env={
        "AWS_DEFAULT_REGION": REGION,
        "CLOUDWATCH_LOGGING_ENABLED": "true",
        "CLOUDWATCH_LOG_OUTPUT": "stdout",
    },
)

v2 = container(
    name="v2",
    image=f"{ECR}:canary-v2-r1",
    module="backend.v2_app:app",
    port=8002,
    cpu=256,
    env={
        "AWS_DEFAULT_REGION": REGION,
        "AWS_REGION": REGION,
        "BEDROCK_MODEL_ID": "ca.amazon.nova-lite-v1:0",
        "CANARY_INJECT_FAULT": "0",
        "CLOUDWATCH_LOGGING_ENABLED": "true",
        "CLOUDWATCH_LOG_OUTPUT": "stdout",
    },
)

task_definition = {
    "family": "cloud-course-planner-canary",
    "networkMode": "awsvpc",
    "requiresCompatibilities": ["FARGATE"],
    "cpu": "512",
    "memory": "2048",
    "runtimePlatform": {
        "cpuArchitecture": "X86_64",
        "operatingSystemFamily": "LINUX",
    },
    "taskRoleArn": TASK_ROLE,
    "executionRoleArn": EXECUTION_ROLE,
    "containerDefinitions": [
        gateway,
        v1,
        v2,
    ],
}

output = Path(
    "monitoring/ecs-task-definition-cloudwatch.json"
)

output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(
    json.dumps(task_definition, indent=2),
    encoding="utf-8",
)

print(f"Created: {output}")
print("Containers: gateway, v1, v2")
print("CPU: 512")
print("Memory: 2048 MiB")
print("AWS resources modified: none")
