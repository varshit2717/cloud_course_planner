# Cloud Course Planner

A FastAPI course recommendation service using a DynamoDB course catalog. The deterministic v1 service checks recorded prerequisites. The v2 service uses Amazon Bedrock Nova Lite to request catalog and eligibility tools, while Python still validates the recommendation. A gateway routes recommendation requests to v1 or v2 and can return v2 traffic to zero when correctness, error rate, or latency checks fail.

## Web UI

The gateway serves a simple course planner at `/`. Enter completed course codes and submit to `POST /courses/recommendations`. The page shows the serving version from the `X-Service-Version` response header and the current traffic split from `/canary/status`. API documentation remains at `/docs`.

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

The previously shared ECS URL is a live canary gateway: `/canary/status` returned a 100% v1 / 0% v2 split on November 23, 2026. That confirms the gateway, not a successful v2 recommendation or CloudWatch publication. Verify the running task image, service environment, v2 backend health, and CloudWatch resources in AWS before increasing v2 traffic.
