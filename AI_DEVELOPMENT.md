# AI-Augmented Development Documentation

## 1. Project Overview

- Project: Cloud Course Planner and AI Academic Advisor
- Course: COEN 6313 - Programming on Cloud
- Semester: Fall 2026
- Cloud Provider: Amazon Web Services (AWS)
- Region: ca-central-1
- Repository: https://github.com/varshit2717/cloud_course_planner

## 2. AI Tools and Models

### Development Assistance

ChatGPT was used as an AI-assisted development tool throughout
the project lifecycle, including:

- Project planning and architecture design.
- FastAPI backend implementation.
- DynamoDB integration and data modelling.
- AWS infrastructure configuration.
- AI agent and tool-calling implementation.
- Canary routing and rollback implementation.
- Monitoring and cost accounting.
- Automated test generation.
- Debugging and regression testing.
- Technical documentation.

The exact ChatGPT model used for each historical interaction
was not consistently recorded.

### Application Models

| Component | Provider | Model |
|---|---|---|
| Academic Advisor | OpenRouter | openai/gpt-4o-mini |
| v2 Recommendation Agent | AWS Bedrock | ca.amazon.nova-lite-v1:0 |
| v1 Recommendation Service | None | Deterministic Python logic |

The academic advisor and v2 recommendation agent are separate
application components.

## 3. AI-Assisted Development Methodology

The project followed an incremental development methodology:

1. Identify the project requirement.
2. Request AI-assisted implementation guidance.
3. Review the proposed implementation.
4. Implement the code in the local development environment.
5. Execute functional and automated tests.
6. Inspect errors and provide diagnostic results.
7. Correct identified defects.
8. Repeat regression testing.
9. Commit validated changes to GitHub.
10. Deploy and verify the cloud application.

AI-generated suggestions were not considered verified until
supported by execution results or other appropriate evidence.

## 4. Representative Development Prompts

The following prompts are representative reconstructions of
development interactions, rather than a complete verbatim
export of the original conversations.

### P01 - Project Architecture

Prompt:
Design a cloud-based course planner using AWS, FastAPI,
DynamoDB, a deterministic microservice, an AI agent,
and a strangler-pattern migration gateway.

Output:
Project architecture and incremental implementation plan.

Validation:
Comparison with the mandatory project requirements.

### P02 - DynamoDB Integration

Prompt:
Connect FastAPI to the DynamoDB Courses table and implement
course retrieval, filtering, prerequisite validation,
and appropriate AWS error handling.

Output:
Course data access and API implementation.

Relevant files:
- backend/services/course_service.py
- backend/routes/courses.py

Validation:
Live database connectivity and REST API testing.

### P03 - Deterministic Recommendation Service

Prompt:
Recommend courses whose prerequisites are satisfied by
the student's completed courses. Exclude completed courses
and handle invalid course identifiers.

Output:
Deterministic v1 recommendation logic.

Relevant file:
- backend/services/recommendation_v1.py

Validation:
Known prerequisite combinations, normalization,
negative tests and expected recommendation comparisons.

### P04 - AI Recommendation Agent

Prompt:
Implement a Bedrock-powered recommendation agent using
tool calling. Preserve the v1 API contract and validate
recommendations against authoritative course data.

Output:
Nova Lite agent with course catalogue and eligibility tools.

Relevant file:
- backend/services/recommendation_v2.py

Validation:
Equivalent API responses and comparison with v1 results.

### P05 - Multi-Course Prerequisite Recommendations

Prompt:
Extract multiple completed course identifiers, exclude
completed courses, and recommend only courses whose
prerequisites have been satisfied.

Relevant file:
- backend/services/prerequisite_advisor.py

Validation:
Single-course and multiple-course eligibility tests,
course identifier normalization and invalid input tests.

### P06 - Canary Migration Gateway

Prompt:
Implement a weighted traffic gateway supporting 0%, 10%,
25%, 50% and 100% v2 traffic. Automatically restore v1
traffic if the configured acceptance criteria are violated.

Relevant file:
- backend/gateway.py

Validation:
Traffic routing tests, error-rate threshold tests,
latency threshold tests and automatic rollback testing.

### P07 - CloudWatch Monitoring

Prompt:
Implement version-specific request counts, availability
errors, p95 latency, correctness checks, canary weights
and rollback metrics using CloudWatch.

Relevant files:
- backend/monitoring/gateway_metrics.py
- monitoring/cloudwatch-dashboard.json
- monitoring/cloudwatch-alarms.json

Validation:
CloudWatch dashboard inspection and production
metric ingestion verification.

### P08 - Bedrock Cost Monitoring

Prompt:
Record Bedrock input tokens, output tokens, inference
requests and estimated model cost, including unsuccessful
requests for which token usage is available.

Relevant file:
- backend/monitoring/bedrock_cost.py

Validation:
Automated tests and production token reconciliation.

### P09 - Production Canary Experiment

Prompt:
Create a reproducible fixed-load canary experiment with
240 requests at each stage, predefined acceptance criteria,
CloudWatch evidence reconciliation and safe restoration
of v1 traffic after the experiment.

Relevant file:
- scripts/run_canary_experiment.py

Validation:
Five-stage production experiment and recorded evidence.

### P10 - Automatic Rollback Demonstration

Prompt:
Enable local v2 fault injection, generate controlled
HTTP 503 failures, verify automatic rollback after
10 samples and confirm successful v1 recovery.

Validation:
10 injected failures, automatic traffic restoration
and three successful recovery requests.

## 5. Runtime AI Configuration

| Parameter | Configuration |
|---|---|
| AI provider | AWS Bedrock |
| Model identifier | ca.amazon.nova-lite-v1:0 |
| API | Bedrock Converse API |
| Temperature | 0 |
| Maximum output tokens per call | 350 |
| Maximum agent iterations | 4 |
| Agent tool | get_course_catalog |
| Agent tool | find_eligible_courses |
| Input price used for estimation | USD 0.064 per million tokens |
| Output price used for estimation | USD 0.256 per million tokens |

The prices above are the configured experimental rates.
Estimated inference costs are not authoritative AWS invoices.

The AI agent can select tools, while the application
controls tool execution and validates eligibility using
deterministic prerequisite logic.

## 6. Development and Deployment Environment

- Python 3.11
- FastAPI
- Uvicorn
- Boto3
- Pydantic
- HTTPX
- Pytest
- Docker and Docker Compose
- Git and GitHub
- GitHub Actions
- AWS CLI
- Visual Studio Code

Dependency versions are recorded in requirements.txt and
requirements-dev.txt.

The cloud environment uses ECS Fargate, ECR, DynamoDB,
Bedrock, IAM, Secrets Manager and CloudWatch.

The validated production deployment used the application
image built from Git commit 5ac53ef and ECS task revision 9.

## 7. Reproducible Verification

### Dependency Installation

    python -m pip install -r requirements.txt
    python -m pip install -r requirements-dev.txt

### Automated Testing

    python -m pytest -q

### Dependency Consistency

    python -m pip check

### Docker Configuration Validation

    docker compose config --quiet

### Local Application Execution

Configure the required environment variables and AWS
credentials securely before starting the containers.

    docker compose up -d --build v1 v2 gateway

The local gateway is available at:

    http://127.0.0.1:8080

The production canary experiment requires an operational
AWS deployment, authorized AWS credentials, CloudWatch
log access, and the production canary administrator token.

### Production Experiment Preflight

    python scripts/run_canary_experiment.py --preflight

### Production Canary Experiment

    python scripts/run_canary_experiment.py

The production experiment generates paid Bedrock inference
requests. It should only be executed with authorization,
sufficient budget and no conflicting recommendation traffic.

## 8. Canary Acceptance Criteria

| Metric | Acceptance Criterion |
|---|---|
| Traffic stages | 0%, 10%, 25%, 50%, 100% v2 |
| Offered workload | 240 requests per stage |
| Request rate | 2 requests per second |
| Load duration | 120 seconds per stage |
| Minimum availability | 95% |
| Maximum error rate | 5% |
| Maximum p95 latency | 30 seconds |
| Successful response correctness | 100% |
| Minimum v2 samples | 10 |
| Maximum average v2 inference cost | USD 0.001 |
| Total experiment inference cost limit | USD 1 |
| Token reconciliation | Required |

Operational error, latency and correctness checks are
implemented in the gateway. Cost acceptance is evaluated
by the external experiment script between stages.

## 9. Validation Evidence

The final production experiment produced:

- Total requests: 1200
- Successful responses: 1199
- Correct successful responses: 1199
- Overall availability: 99.9167%
- Successful-response correctness: 100%
- v1 routed requests: 745
- v2 routed requests: 455
- Bedrock calls: 1249
- Input tokens: 1093424
- Output tokens: 104665
- Estimated inference cost: USD 0.096773376
- Successful canary stages: 5 out of 5

The controlled local rollback demonstration produced:

- Injected HTTP 503 failures: 10
- Observed v2 error rate: 100%
- Automatic rollback: Successful
- Final traffic distribution: 100% v1
- Successful recovery requests: 3 out of 3

Automated regression tests: 55 passed.

GitHub Actions workflow run 20 successfully completed
for commit bd466f8.

Evidence locations:

- evidence/canary-20261202T220151Z/
- evidence/local-rollback-20261202T222614Z.json

## 10. AI-Assisted Debugging

AI-assisted diagnostic guidance was used to investigate:

- Course prerequisite data consistency.
- Course identifier normalization.
- Multiple completed-course extraction.
- Empty and invalid advisor questions.
- Validation errors incorrectly affecting availability.
- CloudWatch metric classification.
- Failed inference cost accounting.
- Experiment observation-window boundaries.
- Historical rollback reasons affecting baseline validation.

Corrections were verified using local execution, automated
tests and production evidence where applicable.

The earlier incomplete experiments were retained locally.
The successful experiment and rollback evidence were
committed to GitHub.

## 11. Security and Human Oversight

- Credentials are excluded through .gitignore.
- Production administrative secrets use AWS Secrets Manager.
- IAM permissions restrict access to required AWS services.
- Administrative gateway operations require authentication.
- AI-generated implementation suggestions are tested.
- Course eligibility is validated against database records.
- Invalid student input is rejected.
- Targeted credential scans are performed before commits.
- Production experiments require budget awareness.
- Fault injection was performed locally to avoid disrupting
  the production application.

The targeted credential scans are not a comprehensive
security or Git history audit.

## 12. Known Limitations

1. The v2 model introduces additional inference latency
   and cost compared with deterministic v1.

2. During the successful production experiment, one v2
   request returned HTTP 503 because Bedrock reached
   the configured maximum output token limit.

3. The max_tokens stop reason is not currently handled
   as a recoverable agent completion condition.

4. The course catalogue is a limited project dataset.

5. Canary routing state is maintained in gateway memory.

6. Shared ECS infrastructure prevents direct billing
   attribution to individual v1 and v2 containers.

7. Bedrock cost estimates exclude shared infrastructure.

8. Automatic fault-induced rollback was demonstrated
   locally, whereas gradual migration was demonstrated
   in AWS production.

9. CloudWatch alarm actions are disabled. The application
   gateway performs automatic operational rollback.

10. GitHub Actions performs automated testing but does
    not automatically deploy the application to AWS.

11. The AWS monthly cost forecast exceeds the configured
    budget and requires continued cost management.

12. Historical development prompts are represented by
    reconstructed examples rather than complete chat exports.

## Standalone ECS canary controller

The historical experiments above used the earlier external runner. This release prepares a standalone ECS controller with exclusive gateway ownership, 10-second heartbeats, a 60-second lease, and single-worker routing. The gateway fences late responses by stage. Promotion requires correlated gateway and Bedrock evidence and S3 persistence. Controller release and automatic rollback have separate CloudWatch events.

The [AWS runbook](docs/canary-deployment.md) covers the exact workload, acceptance gates, ECS task definitions, IAM, successful migration, fault rollback, watchdog recovery, evidence collection, and the single-gateway constraint. Deployment and the live demonstrations await approval.

Local validation produced `94 passed in 3.03s` from `python -m pytest -q`. The suite includes six release tests and mocked controller lifecycle, telemetry, S3, fault and watchdog scenarios. Python compilation, Docker Compose configuration, a Linux/amd64 image build, controller CLI and gateway container smoke tests, and the public OpenAPI comparison passed. AWS CLI schema validation passed for application, controller and isolated task definition payloads generated from revision 9. No ECS tasks or paid recommendation probes ran during validation.

The read-only AWS review confirmed the active revision 9, one healthy serving gateway, the existing roles and log group, the ECR repository, and the private AES256 evidence bucket. The public gateway reported 100% v2 on December 3, 2026. Live preflight, isolated network routing and effective deployment permissions remain unverified.

## Mandatory requirements 4 and 5

The compliance release removes routing and version details from the student UI and ordinary API responses. The gateway retains authenticated experiment probes and private Prometheus and status endpoints. Both recommendation services still use the same schemas. The [compliance matrices and cost audit](docs/final-project-compliance.md) record the AWS budget dates and tags, the archived version-cost calculation, and the proposal for independently billable v1 and v2 tasks. The live rollout and AWS demonstrations remain pending.
