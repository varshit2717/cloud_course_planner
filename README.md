# Cloud Course Planner

A FastAPI course recommendation service using a DynamoDB course catalog. The deterministic v1 service checks recorded prerequisites. The v2 service uses Amazon Bedrock Nova Lite to request catalog and eligibility tools, while Python still validates the recommendation. A gateway routes recommendation requests to v1 or v2 and can return v2 traffic to zero when correctness, error rate, or latency checks fail.

## Web UI

The gateway serves the course planner at `/`. Enter completed course codes and submit to `POST /courses/recommendations`. Both backends use the same public request and response schemas. Routing and version details are visible only through authenticated experiment and monitoring interfaces. Public API documentation is at `/docs`.

## Local run

Create a `.env` file with `CANARY_ADMIN_TOKEN` and `GRAFANA_ADMIN_PASSWORD`. The v2 service uses AWS credentials with DynamoDB read and Bedrock model invocation permissions. From the repository root:

```sh
docker compose up --build
```

The UI is at `http://localhost:8080/`; Prometheus and Grafana are bound to localhost on ports 9090 and 3000. The Compose file expects a local AWS credentials directory at `${USERPROFILE}/.aws` on Windows.

## Tests

```sh
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests -q
```

GitHub Actions runs the full `tests/` suite on pull requests to `main` and the Bedrock integration branch.

## CloudWatch

The gateway, v1, and v2 emit CloudWatch Embedded Metric Format events when `CLOUDWATCH_LOGGING_ENABLED=true`. In ECS, enable CloudWatch Logs for each container and set `CLOUDWATCH_LOG_OUTPUT=stdout`; otherwise the events stay in a local file. The metrics include request counts, errors, latency, correctness checks, canary weight, rollbacks, and Bedrock token usage and estimated model cost. Cost estimates require `BEDROCK_INPUT_PRICE_PER_MILLION` and `BEDROCK_OUTPUT_PRICE_PER_MILLION` to be set to current model prices.

Preview or publish the dashboard and three v2 alarms in `ca-central-1`:

```sh
python scripts/deploy_cloudwatch.py
python scripts/deploy_cloudwatch.py --apply
```

Publishing requires `cloudwatch:PutDashboard` and `cloudwatch:PutMetricAlarm`. The alarm definitions evaluate v2 error rate, p95 latency, and correctness failures. They currently have `ActionsEnabled=false`, so they show state in CloudWatch without sending notifications. Gateway rollback is controlled separately by its in-process checks and does not depend on these alarms.

## Deployment status

On December 5, 2026, the public [course planner](https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws/) reached steady state on ECS `cloud-course-planner-canary:10` in `ca-central-1`. The live canary passed all five gates, verified 1,200 correct requests across v1 and v2, and restored 100% v1. Revision 9 is available for ECS recovery. The [final compliance report](docs/final-project-compliance.md) contains the deployment evidence and December 7 demonstration instructions.

The November 23, 2026 revision 2 deployment served the UI and a healthy v1 recommendation with 100% v1 traffic. CloudWatch gateway EMF events were observed, and the three `CCP-v2-*` alarms had actions disabled. The retrospective found earlier ECS activity on October 27, 2026.

## Automated ECS canary controller

The standalone Fargate controller evaluates 0%, 10%, 25%, 50% and 100% v2 at 2 requests per second for 120 seconds per stage. It checks its gateway lease, reconciles tagged probes with CloudWatch, and persists evidence to S3 before promotion. The gateway independently rolls back on application failure or heartbeat expiry and restores v1 on successful controller release.

Use the [deployment and experiment runbook](docs/canary-deployment.md) for AWS verification, task definitions, IAM, preflight, automatic migration and isolated rollback. The [final cloud execution plan](docs/final-cloud-execution-plan.md) covers split-task billing and CUR verification.

The [Requirements 4 and 5 compliance report](docs/final-project-compliance.md) records the API checks, AWS budget evidence, live tag audit, version cost report, and remaining deployment and billing gaps.
