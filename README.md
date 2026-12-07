# CourseCloud — Cloud Course Planner & AI Advisor

**Cloud-native course recommendations with an AI agent, automated canary releases, and safe rollback on AWS.**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white) ![AWS](https://img.shields.io/badge/AWS-ECS%20%7C%20Bedrock%20%7C%20DynamoDB-FF9900) ![Docker](https://img.shields.io/badge/Docker-Containers-2496ED?logo=docker&logoColor=white) ![Tests](https://img.shields.io/badge/Tests-101%20passed-brightgreen) ![Release](https://img.shields.io/badge/Release-v1.0.0-blue)

**Concordia University · COEN 6313 — Programming on Cloud · Fall 2026 · Group Strawhats**

[Live application](https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws) · [Final release](https://github.com/varshit2717/cloud_course_planner/tree/v1.0.0) · [Deployment guide](docs/canary-deployment.md) · [OpenAPI specification](docs/openapi.json)

## Overview

CourseCloud helps students identify courses for which they satisfy the recorded prerequisites. Beyond academic planning, the project investigates how an existing deterministic cloud service can be migrated to an AI-driven implementation without changing its client-facing recommendation API.

Two independently implemented recommendation services run behind a Strangler Gateway. An automated controller progressively shifts traffic toward the AI service, evaluates measurable acceptance criteria and restores the traditional service if a safety threshold is violated. AWS monitoring and cost telemetry make the performance, reliability and economic trade-offs observable.

## Key features

- Course catalogue and prerequisite data stored in Amazon DynamoDB.
- **v1:** deterministic, rule-based prerequisite eligibility.
- **v2:** Amazon Bedrock Nova Lite agent with model-selected tool calls and validated recommendations.
- Version-neutral recommendation API and browser-based interface.
- Automated five-stage canary experiment with fixed offered workload.
- Automatic rollback, exclusive controller ownership and heartbeat watchdog.
- CloudWatch telemetry for request counts, failures, latency, correctness, model calls, tokens and estimated inference costs.
- Isolated fault-injection experiment, S3 evidence archival and AWS budget alerts.
- Automated regression tests and reproducible deployment tooling.

## Architecture

```mermaid
flowchart TD
    UI[Student web interface] --> ALB[AWS managed HTTPS endpoint]
    ALB --> GW[Strangler Gateway :8000]
    GW --> V1[v1 Traditional :8001]
    GW --> V2[v2 AI Agent :8002]
    V1 --> DB[(DynamoDB Courses)]
    V2 --> DB
    V2 <--> BR[Amazon Bedrock Nova Lite]
    CTRL[Standalone ECS canary controller] -->|Authenticated traffic control| GW
    GW --> CW[Amazon CloudWatch]
    V1 --> CW
    V2 --> CW
    CW --> CTRL
    CTRL --> S3[(S3 experiment evidence)]
```

The production application runs on Amazon ECS Express Mode with Fargate in `ca-central-1`. The gateway and both recommendation services share one application task; internal recommendation traffic uses loopback connections. The gateway uses one worker to maintain consistent in-memory routing and controller state. The experiment controller runs as a separate ECS task. Fault injection runs in a separate isolated application task rather than deliberately disrupting the public application.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | HTML, CSS, JavaScript |
| Backend | Python 3.11, FastAPI, Uvicorn, Pydantic |
| Database | Amazon DynamoDB, Boto3 |
| AI | Amazon Bedrock, Amazon Nova Lite, Converse API tool calling |
| Gateway | FastAPI, HTTPX, Strangler pattern |
| Containerization | Docker, Docker Compose, Amazon ECR |
| Deployment | Amazon ECS Express Mode, AWS Fargate |
| Monitoring | Amazon CloudWatch, Embedded Metric Format, Prometheus |
| Security | AWS IAM, Secrets Manager, security groups, HTTPS |
| Evidence and billing | Amazon S3, AWS Budgets, Cost Explorer |
| Automation and testing | Python, PowerShell, AWS CLI, pytest, Git/GitHub |

## Recommendation implementations

| Aspect | v1 — Traditional | v2 — AI agent |
| --- | --- | --- |
| Decision mechanism | Deterministic prerequisite rules | Model-selected catalogue and eligibility tools |
| Model dependency | None | Amazon Nova Lite |
| Data source | DynamoDB | DynamoDB through tools |
| Output | Eligible course records | Validated eligible course records |
| API | `POST /courses/recommendations` | Same API contract |
| Inference cost | None | Token-based estimate |

The v2 agent uses model ID `ca.amazon.nova-lite-v1:0`. It can select `get_course_catalog` and `find_eligible_courses` to obtain grounded results. The service returns validated tool results, rather than trusting free-form generated course information. The gateway additionally checks v2 recommendation correctness against v1. Incomplete or invalid agent execution fails safely.

## API usage

The public client uses the same recommendation endpoint regardless of the serving implementation.

```http
POST /courses/recommendations
Content-Type: application/json
```

```json
{
  "completed_courses": ["COEN-6311", "ELEC-6851"]
}
```

PowerShell example:

```powershell
$BaseUrl = "https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws"
$Body = @{ completed_courses = @("COEN-6311", "ELEC-6851") } | ConvertTo-Json
Invoke-RestMethod "$BaseUrl/courses/recommendations" -Method Post -ContentType "application/json" -Body $Body
```

Example response (from a live agent validation; catalogue contents may change):

```json
{
  "completed_courses": ["COEN-6311", "ELEC-6851"],
  "recommendation_count": 4,
  "recommended_courses": [
    {"course_id": "COEN-6731", "course_name": "Distributed Software Systems", "department": "COEN", "credits": 4, "prerequisites": ["COEN-6311", "ELEC-6851"]},
    {"course_id": "COEN-6841", "course_name": "Internet of Things", "department": "COEN", "credits": 4, "prerequisites": ["ELEC-6851"]},
    {"course_id": "COEN-6861", "course_name": "Higher Layer Telecommunications Protocols", "department": "COEN", "credits": 4, "prerequisites": ["ELEC-6851"]},
    {"course_id": "COMP-6481", "course_name": "Programming and Problem Solving", "department": "COMP", "credits": 4, "prerequisites": []}
  ]
}
```

`GET /health` checks the public application health. See [OpenAPI](docs/openapi.json) for the public contract. Ordinary recommendation responses do not expose backend-version headers; authenticated experiment probes and operator telemetry retain version attribution. Timing differences may still permit statistical inference of the serving version.

## Automated canary migration

| Stage | v1 traffic weight | v2 traffic weight | Offered requests | Load duration |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 100% | 0% | 240 | 120 s |
| Canary 1 | 90% | 10% | 240 | 120 s |
| Canary 2 | 75% | 25% | 240 | 120 s |
| Canary 3 | 50% | 50% | 240 | 120 s |
| Full exposure | 0% | 100% | 240 | 120 s |

The controller offers two requests per second, for 1,200 planned requests over ten minutes of load. Actual routed counts can differ from the configured percentages because routing is probabilistic. Startup, verification and evidence persistence add to total elapsed time.

### Acceptance criteria

| Metric | Threshold | Action on violation |
| --- | --- | --- |
| Availability | ≥95% | Stop promotion and restore baseline |
| v2 error rate | ≤5% | Roll back |
| p95 latency | ≤30 seconds | Stop promotion and restore baseline |
| Correctness | 100% of successful recommendations | Stop promotion and restore baseline |
| Mean v2 inference cost | ≤$0.001 per request | Stop promotion and restore baseline |
| Cumulative inference budget | ≤$1 per experiment | Stop experiment and restore baseline |

The gateway also monitors rolling v2 samples independently of the controller. Controller heartbeats run every ten seconds, with a 60-second ownership timeout. Stage evidence and correlated CloudWatch metrics are checked before promotion. Normal completion releases ownership and restores 100% v1 traffic; this is a bounded migration experiment, not a permanent production cutover.

### Automatic rollback

```mermaid
flowchart LR
    A[Baseline v1] --> B[10% v2 exposure]
    B --> C[Injected HTTP 503]
    C --> D[Error threshold exceeded]
    D --> E[Automatic rollback]
    E --> F[100% v1]
```

The isolated rollback demonstration deliberately enables v2 fault injection. The gateway detects unhealthy responses and restores the baseline without requiring a manual routing command. The December 7, 2026 isolated run recorded `automatic_rollback`, `RollbackCount: 1`, `CanaryWeight: 0`, and reason `v2 error-rate threshold exceeded`.

## Experimental results

### Successful full migration — December 5, 2026

| Metric | Observed result |
| --- | ---: |
| Requests | 1,200 |
| Successful, correct responses | 1,199 |
| v1 successes | 767 / 767 |
| v2 successes | 432 / 433 |
| Overall availability | 99.92% |
| Accepted traffic stages | 0%, 10%, 25%, 50%, 100% v2 |
| Estimated Bedrock inference cost | $0.10473 |

All stages passed the configured gates in this run. These figures describe the December 5 rehearsal, not a newly measured revision 11 full migration.

### Version-specific cost experiment — December 5, 2026

A separate experiment with independently provisioned backend tasks measured 1,200 successful requests and estimated infrastructure allocations and inference costs over the observation window.

| Metric | v1 | v2 |
| --- | ---: | ---: |
| Routed requests | 762 | 438 |
| Successful requests | 762 | 438 |
| Backend p95 latency | 32.2 ms | 1,814.36 ms |
| Estimated inference cost | $0 | $0.10530 |
| Estimated attributable subtotal | $0.02018 | $0.12193 |
| Estimated cost per routed request | $0.00002649 | $0.00027838 |

In that experiment, v2 had approximately **10.51× the estimated unit cost** and **56.35× the backend p95 latency** of v1. These estimates include allocated shared overhead and measured token usage, but exclude unscoped charges. They are not finalized invoice totals. The automated cost gate measures inference, not every infrastructure expense.

### Reliability improvement

A later canary run exposed a `max_tokens` stop reason with the original 350-token limit. The application correctly returned HTTP 503 and automatically rolled back. The limit was increased to 1,024, all 101 regression tests passed, and the previously failing input completed in a live Bedrock validation. The corrected application was deployed as ECS revision 11. The latest isolated rollback was verified, while a complete revision 11 normal-canary result is not asserted here without its final evidence.

## Monitoring and cost controls

CloudWatch captures version-specific recommendation metrics, canary weight, rollback events, model invocations, token counts and inference estimates. Experiment artifacts are archived in private S3 storage. The project uses an account-wide monthly AWS budget of **USD 10**, with actual-spend alerts above 50%, 80% and 100% (USD 5, 8 and 10). These alerts are notifications, not a hard spending cap.

## Getting started

### Prerequisites

- Python 3.11 and Git
- Docker Desktop or Docker Engine with Compose
- AWS CLI and authorized credentials for the configured region
- DynamoDB course catalogue and permission to invoke the configured Bedrock model for live requests

Clone the project and install dependencies (PowerShell):

```powershell
git clone https://github.com/varshit2717/cloud_course_planner.git
cd cloud_course_planner
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Use your own authorized AWS profile or role. Review the environment settings in `docker-compose.yml` and the deployment guide; never commit credentials or administrator tokens.

```powershell
docker compose config --quiet
docker compose up --build
```

The gateway listens on port 8000 inside its container. Check the Compose port mapping for the local browser address. Stop the local stack with `docker compose down` when finished.

### Run automated tests

```powershell
python -m pytest tests/ -q
```

Final recorded result: **101 passed**. These tests cover gateway routing, watchdog behaviour, controller lifecycle and cost reporting, among other functionality. Live AWS experiments are separate from the regression suite and may incur charges.

## AWS deployment and demonstrations

Follow the [deployment runbook](docs/canary-deployment.md) to configure IAM, networking, Secrets Manager, ECR, ECS, monitoring and evidence storage. Published images are pinned by digest. The final verified application revision was 11, with controller and isolated task definitions at revision 2.

The following launchers target the project's provisioned AWS environment; they are not portable one-command infrastructure installers. Review account-specific settings and confirm authorization, healthy deployment, budget and absence of active experiments before running.

```powershell
# Normal canary migration
powershell -ExecutionPolicy Bypass -File .\scripts\start_canary_demo.ps1

# Isolated rollback (only after the normal experiment finishes)
powershell -ExecutionPolicy Bypass -File .\scripts\start_rollback_demo.ps1
```

Verify that temporary controller and isolated tasks stop after evidence is saved. Do not enable fault injection on the public application.

## Repository structure

```text
cloud_course_planner/
├── backend/                    # API, gateway, recommendation services
│   ├── gateway.py
│   ├── v1_app.py
│   ├── v2_app.py
│   ├── services/
│   └── monitoring/
├── frontend/                   # Student-facing web application
├── deployment/                 # Environment-specific network configuration
├── monitoring/                 # Prometheus configuration
├── scripts/                    # Deployment, experiments and cost reporting
│   ├── run_canary_experiment.py
│   ├── prepare_canary_deployment.py
│   ├── report_canary_costs.py
│   ├── start_canary_demo.ps1
│   └── start_rollback_demo.ps1
├── tests/                      # Automated regression tests
├── docs/                       # API specification and deployment documentation
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

Raw experiment evidence, billing records, generated deployment payloads and credentials are excluded from source control.

## Limitations and future work

- The shared production task does not provide independent infrastructure invoices for each backend; the separate-task experiment supports estimated cost comparison.
- Model outputs can vary in length, latency and reliability even with low temperature. Validation and rollback remain necessary.
- The controller demonstrates bounded full exposure and restores baseline after completion. Permanent promotion requires a separate operational decision.
- The application uses the recorded course catalogue and prerequisites, not a complete official degree audit or guarantee of registration eligibility.
- Future work includes scalable shared routing state, improved model output efficiency, broader catalogue coverage and billing reconciliation by task.

## Academic context

Developed by **Group Strawhats** for **COEN 6313 — Programming on Cloud**, Concordia University, Fall 2026.

The project demonstrates cloud-native application development, agentic AI integration, service modernization, automated release safety, observability and cost-aware engineering.
