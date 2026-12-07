# Mandatory Requirements 4 and 5 compliance

On December 5, 2026, ECS reached steady state on `cloud-course-planner-canary:10` with one healthy serving target. Revision 9 remains available for recovery. The supplied CloudTrail record shows that the USD 10 monthly budget and all three actual-cost alerts were created before the earliest verified ECS deployment. Earlier project deployments remain unverified. The production gateway and both versions share one billable task.

## Requirement 4 compliance matrix

| Check | Status | Evidence |
| --- | --- | --- |
| Same recommendation API and behaviour | Satisfied | Local v1 and v2 OpenAPI documents match. A test compares the response body and headers across both services. The live gateway kept the same public operations, and version-attributed probes verified 1,200 correctly shaped and correct recommendations across both versions. |
| Microservice v1, model-driven agent v2 and Strangler gateway | Satisfied | The gateway routed to the standalone recommendation implementations within the ECS task. During demo A v1 served 767 correct responses with no model calls. V2 served 433 correct responses and Bedrock selected the catalog and eligibility tools. [CloudWatch tool selections](../evidence/aws-final-2026-12-05/demo-a-agent-tools.json) |
| Ordinary clients cannot directly identify the serving version | Satisfied | The gateway omits version headers for ordinary requests. On revision 10 the UI and script loaded, public OpenAPI exposed health and recommendations, the previous public canary path returned 404, and private canary status and metrics returned 403. [Live public checks](../evidence/aws-final-2026-12-05/public-transparency.json) |
| Maintain experimental and monitoring attribution | Satisfied | The gateway supplies version data to authenticated experiment probes. Operator status and Prometheus require authentication. CloudWatch keeps version dimensions. Recovery probes remain tied to the rolled-back stage on an isolated gateway. |
| Deploy the transparent API on AWS | Satisfied | `cloud-course-planner-canary:10` has one healthy target and one running task. [ECS and ALB evidence](../evidence/aws-final-2026-12-05/production-deployment.json) |
| CloudWatch dashboard | Satisfied | The deployed dashboard contains request, error, latency, canary weight, rollback, correctness, Bedrock token and inference estimate panels. [Dashboard readback](../evidence/aws-final-2026-12-05/dashboard.json) |
| Automatic five-stage migration with fixed workload and gates | Satisfied | The live controller passed all original gates at 0%, 10%, 25%, 50% and 100% v2, with 240 probes per stage at two requests per second over 120 seconds of offered load. [Demo A summary](../evidence/aws-final-2026-12-05/demo-a/summary.json) |
| Automatic fault rollback and successful v1 recovery | Satisfied | The isolated AWS gateway automatically restored 100% v1 after ten v2 HTTP 503s. The original error-rate reason persisted and three correct v1 recovery requests returned HTTP 200. [Fault and recovery evidence](../evidence/aws-final-2026-12-05/demo-b/fault-rollback.json) |
| CloudWatch, S3, and completion versus failure | Satisfied | The preflight and both demos persisted evidence in S3. CloudWatch recorded `controller_release` with zero rollbacks for A and `automatic_rollback` for B. [Demo A events](../evidence/aws-final-2026-12-05/demo-a-canary-events.json) · [Demo B events](../evidence/aws-final-2026-12-05/demo-b-canary-events.json) |
| Standalone task network and isolation | Satisfied | The production controller connected over HTTPS, and the isolated controller reached the healthy rollback gateway using its private IP. AWS verified peer-only experimental ingress. The administrator confirmed subnet routing and ACL settings. [Isolated preflight](../evidence/aws-final-2026-12-05/demo-b-preflight/preflight.json) |
| Existing watchdog and exclusive ownership | Satisfied | Live runs verified ownership and heartbeat. Tests cover 60-second expiry and stale operations. The separate watchdog failure scenario was outside the approved execution. |

Public transparency covers the API, UI and response metadata. Latency and operational timing can still support statistical inference. Health returns the health state. The old public canary route returns 404 in the candidate. Private status and metrics return 403 without credentials. The frontend has no administrator credential and makes no calls to operator routes.

## Requirement 5 compliance matrix

| Check | Status | Evidence |
| --- | --- | --- |
| Monitor development, deployment and testing costs | Satisfied | AWS Budgets and historical Cost Explorer snapshots are recorded. The live CloudWatch dashboard has separate token and estimated inference-cost panels. Demo A records usage across all stages and preserves it in S3. [Dashboard widgets](../evidence/aws-final-2026-12-05/dashboard.json) |
| USD 10 monthly budget and actual alerts at 50%, 80% and 100% | Satisfied | The live account budget has a monthly USD 10 limit and one subscriber matched each actual percentage alert. |
| Budget and all three alerts preceded the earliest verified deployment | Satisfied | The supplied October 27 CloudTrail CreateBudget record contains the budget and its three ACTUAL percentage alerts in one request at 16:46:29 EDT, 1 hour, 1 minute and 48 seconds before the verified ECS service creation. |
| Budget and alerts existed before the first project deployment | Unverified | Configuration is confirmed at budget creation. The development principal could not inspect earlier deployment history, so an earlier project deployment has yet to be ruled out. |
| Canonical cost allocation keys | Satisfied | AWS returned Project, Version, Component and Environment as Active. |
| Resource-level export and separate billing | Partially Satisfied | Demo C gave v1 and v2 separate Fargate task ARNs and the matching active Version tags. The hourly resource-ID CUR export is delivering Parquet. Its latest object at final readback predates the split tasks, so billed attribution remains pending. [Task metadata and cost analysis](../evidence/aws-final-2026-12-05/measured-cost-analysis.json) · [Final AWS readback](../evidence/aws-final-2026-12-05/final-aws-readback.json) |
| Model usage and cost recording | Satisfied | Demo A recorded 1,291 Bedrock calls, 1,205,108 input tokens, 104,936 output tokens and USD 0.103991 estimated inference. V1 had no model calls. [CloudWatch reconciliation and stage costs](../evidence/aws-final-2026-12-05/demo-a/summary.json) |
| Total cost and per-request costs by version | Partially Satisfied | Demo A compares matched v1 and v2 stages. Demo C reports estimated dedicated compute, shared costs, inference and unit costs using measured runtimes and usage. Actual AWS charges remain pending. [Cost analysis](../evidence/aws-final-2026-12-05/measured-cost-analysis.json) |

## Live canary acceptance criteria

Each normal stage offers 240 recommendations at two requests per second over 120 seconds. The controller evaluates the gates in order across 0%, 10%, 25%, 50% and 100% v2. The gateway also monitors live v2 samples independently.

| Metric | How it is measured | Threshold | Action when violated |
| --- | --- | --- | --- |
| Offered workload | Controller count of completed probe records at the prescribed rate and duration | 240 planned requests per stage, 1,200 total | Do not promote. Release the controller and restore v1. |
| Availability and errors | Controller HTTP outcomes across offered probes. CloudWatch availability and error metrics for each serving version. Gateway window for live v2 failures. | At least 95% stage availability and per-serving-version availability. At most 5% errors among eligible gateway samples. The gateway applies the v2 gate from 10 samples. | Stop progression. The gateway automatically falls back to v1 if live v2 exceeds the error threshold. |
| Latency | Client p95 elapsed time and per-version CloudWatch p95 gateway latency | At most 30 seconds. The gateway also applies the threshold to its live v2 window. | Stop promotion or trigger the gateway fallback when the live v2 threshold is violated. |
| Correctness and consistency | Compare each HTTP 200 result with the expected courses. The gateway checks v2 against v1 on the same input. | 100% of successful probes correct. V1 and v2 normalized recommendations agree. | Stop promotion. A gateway correctness failure triggers rollback. |
| Routing sample sufficiency | Compare authenticated metadata, gateway logs and the assigned stage weight | Zero v2 probes at baseline, at least 10 v2 probes in each nonzero stage, and only v2 at 100% | Stop progression and restore v1. |
| Estimated model inference spend | Correlate Bedrock calls, input tokens, output tokens and v2 requests at configured rates | At most USD 0.001 average inference per v2 request per stage and USD 1.00 cumulative across the experiment | Stop promotion and restore v1. |
| Lease and evidence | Ownership and heartbeat, CloudWatch reconciliation, S3 uploads and observed routing state | Live lease, reconciled per-request token records, no unexpected routing change, persistence before promotion | Stop progression. The gateway also restores v1 on lease expiry. |
| Combined costs and AWS budget | Compare equal-duration baseline and full v2 estimated infrastructure plus inference. Review resource-level billing when delivered and the account-wide AWS Budget. | No separate automated combined-cost promotion gate. The account budget is USD 10 per month with actual alerts at USD 5, 8 and 10. | Record the comparison and review spend before additional workloads. Budget alerts notify the owner. |

## Budget timing and billing evidence

The read-only review on December 3, 2026 used AWS Budgets, ECS, CloudWatch, the Resource Groups Tagging API and Cost Explorer.

- AWS Budgets identifies CloudCoursePlanner-Budget as an account-wide USD 10 monthly cost budget with no project filter. The actual percentage alerts use GREATER_THAN, equivalent to above USD 5, 8 and 10. At every threshold one subscriber matched the PERCENTAGE lookup and zero matched ABSOLUTE_VALUE. Subscriber addresses are omitted. [AWS Budgets notification model](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-budgets-budget-notification.html)
- TimePeriod.Start was October 1, 2026 at 00:00 UTC. The spend snapshot was updated December 3 and returned USD 0.00 actual and USD 64.29 forecast. Budget history returned USD 0.00 actual for October and November. The forecast is account-wide and exceeds the budget. A configured period start and an updated-spend timestamp do not establish the creation dates. [AWS describe-budget fields](https://docs.aws.amazon.com/cli/latest/reference/budgets/describe-budget.html)
- The supplied CloudTrail CreateBudget event for CloudCoursePlanner-Budget is October 27, 2026 at 16:46:29 EDT (20:46:29 UTC), event ID a29fbe91-88e2-47ee-a794-1ab66c76aa94 in us-east-1. The request created a monthly USD 10 cost budget using UnblendedCost. NotificationsWithSubscribers contains ACTUAL, PERCENTAGE, GREATER_THAN thresholds of 50, 80 and 100 with one email subscriber each. The original record and current AWS Budgets configuration agree. [CreateBudget request structure](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_CreateBudget.html)
- ECS reports service creation that day at 17:48:17 EDT, 1 hour, 1 minute and 48 seconds after budget creation. The earliest retained startup is 19:15:03 EDT, 2 hours, 28 minutes and 34 seconds later. The first retained successful health probe follows at 19:15:06 EDT, 2 hours, 28 minutes and 37 seconds after budget creation. That running deployment predates the November 23 revision 2 entry in README.
- AWS denied the development principal's CloudTrail lookup again on December 5. The ECS ListServices and ListServiceDeployments reads were also unavailable. The October 27 CloudWatch stream establishes the earliest deployment verified so far. An authorized operator still needs to check for earlier project workloads, including deleted or short-lived ones. [Earlier deployment evidence](final-cloud-execution-plan.md#budget-and-deployment-evidence)
- One Cost Explorer query covered October and November account-level unblended costs for relevant AWS service categories. All returned amounts rounded to USD 0.00 at cent precision. This query was grouped by service and did not assign any charges to the project or versions. The invoice is the final amount owed. AWS publishes a USD 0.01 API charge for a request using the primary billing view. [Cost Explorer and invoice comparison](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/differences-billing-data-cost-explorer-data.html) · [Cost Explorer pricing](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/)

Read-only reviewer commands. The notification command returns settings only.

~~~powershell
$Account = aws sts get-caller-identity --query Account --output text
aws budgets describe-budget --account-id $Account --budget-name CloudCoursePlanner-Budget --region us-east-1
aws budgets describe-notifications-for-budget --account-id $Account --budget-name CloudCoursePlanner-Budget --region us-east-1 --query 'Notifications'
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=CreateBudget --region us-east-1 --query 'Events[].{time:EventTime,resources:Resources}'
aws ce list-cost-allocation-tags --tag-keys Project Version Component Environment VERSION COMPONENT ENVIRONMENT --region us-east-1 --query 'CostAllocationTags[].{key:TagKey,status:Status}'
~~~

## Live resource tags

| Resource | Status | Tags observed |
| --- | --- | --- |
| Express ECS application service and running task | Partially Satisfied | The production tag audit found Project=CloudCoursePlanner plus legacy VERSION=SHARED, COMPONENT=APPLICATION and ENVIRONMENT=PRODUCTION. Service tags propagate to its task. |
| ECS cluster | Satisfied | Project=CloudCoursePlanner, Version=Shared, Component=Application, Environment=Production. |
| ECS task definitions | Partially Satisfied | Revision 9 carries Project=CloudCoursePlanner, Version=Shared, Component=CanaryDeployment and Environment=Production. Active revision 2 has no tags. Candidate application, controller and isolated definitions now emit canonical labels. |
| ECR repository | Satisfied | Project=CloudCoursePlanner, Version=Shared, Component=ContainerRegistry, Environment=Production. |
| DynamoDB Courses table | Satisfied | Project=CloudCoursePlanner, Version=Shared, Component=Database, Environment=Production. |
| CloudWatch application log group | Satisfied | Project=CloudCoursePlanner, Version=Shared, Component=Monitoring, Environment=Production, plus AmazonECSManaged. |
| CloudWatch dashboard | Unverified | The direct tag read was denied and the tagging API returned no dashboard record. |
| Private S3 evidence bucket | Not Satisfied | The bucket returned NoSuchTagSet. |
| Express application load balancer | Partially Satisfied | The tag lookup returned AmazonECSManaged=true and no project or version label. |
| Canonical billing activation | Satisfied | Project, Version, Component and Environment are all Active by AWS readback. Production resources still include legacy uppercase tags. |

Use canonical casing. Keep Version=Shared on the gateway, combined application, controller, ECR, database, monitoring, evidence bucket and load balancer. Use Version=v1 or Version=v2 only for separately deployed recommendation workloads. Candidate standalone tasks inherit the normalized labels from their definitions. The live Express task inherits the service tags, so an approved retag must cover the service. Billing activation is separate from applying a tag. [AWS ECS tagging and billing](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/ecs-using-tags.html) · [AWS cost allocation tags](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost02-bp01.html)

## Version cost report

The [archived December 2 run](../evidence/canary-20261202T220151Z/summary.json) has 1,200 routed requests over a 631.647-second observation window. Gateway counts exclude secondary v1 correctness lookups on v2 routes. The estimate uses the revision 9 task size of 0.5 vCPU and 2 GiB. It assigns task compute by the configured 128:256:128 CPU shares for v1, v2 and the gateway. It allocates gateway compute by routed volume. Per-container CPU and memory measurements are unavailable for this run. Bedrock amounts come from the archived per-request estimates and reconciled token records.

| Metric | v1 | v2 | Classification |
| --- | ---: | ---: | --- |
| Routed requests | 745 | 455 | Measured gateway events |
| Successful requests | 745 | 454 | Measured HTTP 200 events |
| Bedrock API calls | 0 | 1,249 | Measured token log records |
| Input tokens | 0 | 1,093,424 | Measured from Bedrock usage |
| Output tokens | 0 | 104,665 | Measured from Bedrock usage |
| Workload compute allocation | $0.001404 | $0.002808 | Estimated reservation-based allocation |
| Gateway compute allocation | $0.000872 | $0.000532 | Estimated shared allocation |
| Other shared AWS costs, including ALB, DynamoDB, ECR, logs, S3 and networking | Unknown | Unknown | No scoped billing records |
| Bedrock inference | $0.000000 | $0.096773 | Estimated from observed tokens |
| Fargate controller overhead | $0.000000 | $0.000000 | Historical external runner, local resources excluded |
| Known estimated subtotal | $0.002276 | $0.100114 | Workload, gateway and inference estimates |
| Known subtotal per routed request | $0.000003055 | $0.000220031 | Subtotal / measured routed count |
| Known subtotal per successful request | $0.000003055 | $0.000220515 | Subtotal / measured success count |
| Independently billed compute or full attributable total | Unavailable | Unavailable | Shared task and missing scoped billing data |

The known subtotal across versions is about USD 0.102390. Shared application compute for the observation window is estimated at USD 0.005616. A future standalone controller is estimated at USD 0.0135725 per task-hour, or about USD 0.00226 for ten minutes before startup, drain, ingestion waits and uploads. Use the billed duration from image pull through termination to calculate this overhead for a real run. [Canadian ECS regional Price List](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECS/current/ca-central-1/index.json) · [Fargate pricing and duration](https://aws.amazon.com/fargate/pricing/)

Recreate the report from the repo root. For a new run, replace the directory and controller duration. Supply other shared charges only when scoped to the same window and exclusive of app and controller compute.

~~~powershell
.\.venv\Scripts\python.exe scripts/report_canary_costs.py evidence/canary-20261202T220151Z --vcpu-hour 0.04456 --gib-hour 0.004865 --controller-seconds 0
~~~

## Feasibility and minimum architecture change

Fargate meters provisioned task CPU and memory. Each dedicated backend task has its own billable identity, and CUR can expose its Fargate resource ID and cost. The production task bundles the gateway and both backends into one billable unit. Its tags apply to that whole task. The administrator reported a Healthy hourly CUR 2.0 export and the December 5 delivery was confirmed in S3. [ECS usage records](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/usage-reports.html) · [Export configuration](https://docs.aws.amazon.com/cur/latest/userguide/dataexports-create-standard.html)

For the temporary cost experiment, use the same Strangler gateway with separate version-tagged Fargate tasks and private IPs. Reuse ECR, CloudWatch, the encrypted S3 evidence bucket and the scoped backend roles. Match the resource IDs against the task ARNs, account for Shared gateway and controller costs, and keep token-derived inference estimates in their own column. [Temporary topology](final-cloud-execution-plan.md#temporary-split-task-cost-attribution)

| On-demand sizing in ca-central-1 | Compute per hour | Compute per 730-hour month | Difference from current |
| --- | ---: | ---: | ---: |
| Current single task, 0.5 vCPU and 2 GiB | $0.032010 | $23.37 | — |
| Three minimum-size tasks, each 0.25 vCPU and 0.5 GiB | $0.040718 | $29.72 | $6.36 |
| Gateway and v1 at minimum size, v2 at 0.5 vCPU and 1 GiB | $0.054290 | $39.63 | $16.26 |

List prices omit credits, tax, ALB, logs, storage, datastore, registry, inference, IP, NAT and data transfer charges. Even the minimum continuous topology exceeds the existing USD 10 budget at list price. Demo C uses the bounded topology with temporary Fargate tasks.

## Deployment, evidence and outstanding decisions

Use the [exact PowerShell deployment and preflight commands](canary-deployment.md#build-and-register-after-approval). Preserve revision 9 for recovery, publish by digest, then preflight with the ECS-injected secret. After approval for recommendation traffic, launch [experiment A](canary-deployment.md#preflight-and-experiment-a). After verified isolated networking and fault approval, launch [experiment B](canary-deployment.md#b-application-rollback). The public health endpoint and authenticated controller artifacts are the post-deployment checks. [CloudWatch and S3 evidence and service recovery](canary-deployment.md#evidence-and-recovery)

The [final cloud execution plan](final-cloud-execution-plan.md) records the scoped IAM, approved rollout sequence, temporary version-specific billing demonstration and billing verification procedure.

## December 4 AWS execution record

| Activity | Result |
| --- | --- |
| Validated application candidate | 101 tests passed in 3.53 seconds. A fresh Linux/amd64 image passed the API transparency and v1 startup smoke test with container networking disabled. The image is locally tagged cloud-course-planner:final-aws-candidate. |
| Recovery and production baseline | Revision cloud-course-planner-canary:9 is ACTIVE. Express reports one running, healthy target, zero pending tasks and scaling min/max of one. The old public gateway reports 100% v2. The recovery image and scaling are preserved in the [readiness evidence](../evidence/aws-execution-2026-12-04/readiness.json). |
| Budget and history | Budgets reports a USD 10 monthly limit, USD 0.00 actual and USD 64.29 forecast. The supplied CloudTrail CreateBudget record and October 27 retained startup and healthy response corroborate the reported chronology. CloudTrail and ECS deployment history reads were denied for the development principal. An earlier deployment remains unverified. |
| Activate canonical billing keys | AWS returned Project, Version, Component and Environment as Active after the administrator changes. The [initial denied write](../evidence/aws-execution-2026-12-04/readiness.json) remains archived. |
| Equivalent CUR 2.0 export | The administrator reports cloud-course-planner-cost-report Healthy, hourly, resource IDs enabled and Parquet. First delivery is pending. The developer's bcm-data-exports:ListExports call was denied. |
| Route, ACL and security groups | AWS verified the selected subnet and all three peer-only ingress configurations. The administrator confirmed the attached internet gateway route and permissive subnet ACL. The developer still lacks direct route, gateway and ACL API reads. |
| Task ports and network payloads | Three release task definitions and four split definitions validated locally. Gateway TCP 8000, v1 TCP 8001 and v2 TCP 8002 match the peer rules. The combined isolated v1/v2 containers are loopback-only. The controller has no listener. |
| Deployment IAM | Direct IAM simulation was denied. The existing PassRole policy names only the execution and controller roles. Confirm effective application-role passing and the scoped ECR and ECS release actions. Both proposed split roles returned NoSuchEntity. |
| Cloud preflight and demonstrations | Preflight, automatic rollout A, isolated fault rollback B and the split-task run remain pending. The S3 evidence bucket was confirmed private and encrypted. End-to-end writes and authentication from the new ECS task remain unverified. |
| Actual independent billing | No new v1/v2 task billing records are available. The archived point estimate above remains separate from future resource-level billed usage. |

Using the published Canada Central rates and validated task sizes, the planned 30-minute split run remains USD 0.15584 for the pinned internet-gateway configuration. The estimate includes USD 0.03393 Fargate compute, USD 0.01000 for four outbound IPv4 addresses, USD 0.01471 logging, USD 0.00042 S3 evidence and USD 0.09677 in archived-model inference. An export stored for one month at 10 MB with 20 PUTs and 20 GETs is about USD 0.00037. Download and inspect the delivered Parquet locally to avoid Athena query fees. These are estimates of future usage. [Split cost assumptions](final-cloud-execution-plan.md#estimated-30-minute-window) · [AWS Data Exports S3 charges](https://docs.aws.amazon.com/cur/latest/userguide/dataexports-s3-bucket.html) · [Athena query pricing](https://aws.amazon.com/athena/pricing/)

The [follow-up readiness evidence](../evidence/aws-execution-2026-12-04/network-billing-verification.json) distinguishes direct AWS verification from administrator-confirmed route, ACL and export settings. No tasks were launched or production settings changed during this review.

For the final screenshots, capture the CloudTrail budget and alert settings with subscriber details masked, the ECS task revision and target health, CloudWatch stage and rollback events, the S3 run object listing, the four Active billing keys, and matching CUR v1/v2 task rows. Capture the last four categories after their respective work is verified. [CloudWatch and S3 evidence checklist](canary-deployment.md#evidence-and-recovery) · [Resource-level billing evidence](final-cloud-execution-plan.md#obtain-resource-level-billing-evidence)

## Source and validation

- Gateway and backend changes are in backend/gateway.py, backend/v1_app.py and backend/v2_app.py. The recommendation schemas and CloudWatch version dimensions were retained.
- Student UI changes are in frontend/index.html, frontend/app.js, frontend/styles.css and frontend/dashboard.css. Public API changes are in docs/openapi.json. Prometheus authentication is configured in docker-compose.yml and monitoring/prometheus.yml.
- Controller and deployment changes are in scripts/run_canary_experiment.py and scripts/prepare_canary_deployment.py. The cost calculation is in scripts/report_canary_costs.py.
- Coverage changed in tests/test_gateway.py, tests/test_canary_watchdog.py and tests/test_canary_controller.py. tests/test_canary_cost_report.py covers allocations, unknown charges and incomplete logs. Historical evidence was preserved.
- README.md, AI_DEVELOPMENT.md and docs/canary-deployment.md describe the updated behaviour and operating instructions.

All 94 existing tests were retained. The suite passed all 101 tests again on December 5 in 2.40 seconds. Python syntax, Compose configuration, Linux/amd64 build, network-disabled container smoke tests, OpenAPI parity, controller compatibility and cost calculations passed. The AWS CLI validated the three release payloads and four temporary payloads before registration.

## December 5 deployment and preflight

Open the [live course planner](https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws/) and [health endpoint](https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws/health). The release is `cloud-course-planner-canary:10`. The standalone controller is `cloud-course-planner-canary-controller:1`. [Release digest and recovery revision](../evidence/aws-final-2026-12-05/release.json)

The no-load preflight acquired its controller lease at 100% v1, tested heartbeat and CloudWatch access, and released cleanly at 100% v1. ECS confirmed `Project=CloudCoursePlanner` and `Environment=Experiment` before `StopTask` was exercised. The controller exited successfully. A separate ordinary recommendation on v1 returned HTTP 200, the expected fields, and no `X-Service-Version` header. [Preflight evidence](../evidence/aws-final-2026-12-05/preflight/summary.json) · [Cleanup authorization](../evidence/aws-final-2026-12-05/cleanup-authorization.json) · [Public recommendation evidence](../evidence/aws-final-2026-12-05/public-recommendation.json)

The December 5 CUR manifest and Parquet object were last modified at 08:11:54 EST, before the final execution window. The administrator reports an active hourly export with resource IDs. Billing tags were active in the AWS readback. [Observed CUR deliveries](../evidence/aws-final-2026-12-05/cur-delivery.json)

The December 5 account-wide budget snapshot recorded USD 0.00 actual and USD 61.889 forecast against USD 10. The forecast exceeds the budget. It does not give the cost of the project's December 5 tests. [AWS Budget snapshot](../evidence/aws-final-2026-12-05/budget-observed.json)

### Demo A automatic migration on the public AWS service

The standalone controller passed all five gates and uploaded the per-stage request, gateway and Bedrock records before promotion. The offered load was 2 requests per second for 120 seconds at every stage. Each stage's recorded wall time was about 131 seconds, including CloudWatch reconciliation after the offered load. [Demo A controller log](../evidence/aws-final-2026-12-05/demo-a-controller.log) · [S3 run prefix](../evidence/aws-final-2026-12-05/demo-a-evidence.json)

| V2 weight | V1 / v2 routed | HTTP 200 / offered | Correct / HTTP 200 | Client p95 | Bedrock calls | Input / output tokens | Estimated inference | Gate |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0% | 240 / 0 | 240 / 240 | 240 / 240 | 30.441 ms | 0 | 0 / 0 | $0.000000 | Passed |
| 10% | 211 / 29 | 240 / 240 | 240 / 240 | 1,728.126 ms | 87 | 81,190 / 7,157 | $0.007028 | Passed |
| 25% | 178 / 62 | 240 / 240 | 240 / 240 | 1,742.741 ms | 185 | 172,721 / 15,076 | $0.014914 | Passed |
| 50% | 138 / 102 | 240 / 240 | 240 / 240 | 1,724.191 ms | 306 | 286,057 / 25,149 | $0.024746 | Passed |
| 100% | 0 / 240 | 240 / 240 | 240 / 240 | 1,793.269 ms | 713 | 665,140 / 57,554 | $0.057303 | Passed |

Every stage had 100% availability, 0% errors and 100% correctness. The matched 240-request baseline and full-v2 stages had backend p95 of 26.495 ms and 1,789.227 ms. Across all stages, v1 backend p95 was 26.562 ms over 767 requests and v2 backend p95 was 1,791.788 ms over 433 requests. The normal release returned HTTP 200 and restored 100% v1. CloudWatch recorded `controller_release`, `ControllerOutcome=completed` and `RollbackCount=0`. [CloudWatch stage and release events](../evidence/aws-final-2026-12-05/demo-a-canary-events.json)

V2's full-stage inference estimate was about USD 0.000239 per request, below the USD 0.001 mean gate. Its USD 0.103991 total inference estimate was below the USD 1.00 run gate and represents about 1.04% of the USD 10 monthly budget. For the matched 120-second stages, modeled application and controller compute, controller IPv4 and inference totaled about USD 0.001686 for v1 and USD 0.058989 for v2, or USD 0.00000703 and USD 0.00024579 per request. V2's matched-stage subtotal was roughly 0.59% of the monthly budget. Another public IPv4 on the production ENI would add USD 0.00000069 per request. The ENI association was unavailable to the deployer. These subtotals exclude shared ALB, data, log and storage charges. [Cost calculations](../evidence/aws-final-2026-12-05/measured-cost-analysis.json)

The live v1 public sample, matched local responses, and authenticated v2 production probes cover public compatibility and version attribution. No extra ordinary v2 probe was added to the fixed experimental workload. CloudWatch recorded `get_course_catalog` and `find_eligible_courses` as tools selected by Bedrock during the live run. [AI agent tool-call sample](../evidence/aws-final-2026-12-05/demo-a-agent-tools.json)

### Demo B AWS rollback and v1 recovery

The healthy isolated gateway passed preflight and accepted its 240-probe v1 baseline. After the controller moved to 10% v2, the gateway recorded ten tagged v2 HTTP 503 responses, a 100% v2 error rate in its ten-sample window. That exceeded the 5% threshold about 59 seconds into the stage and the gateway automatically restored 100% v1. The 10% stage recorded 119 probe rows before interruption. The controller confirmed `v2 error-rate threshold exceeded`, and its later release received HTTP 409 because rollback had already revoked the lease. The fault returned before Bedrock invocation and the run recorded zero estimated inference cost. [Demo B summary](../evidence/aws-final-2026-12-05/demo-b/summary.json) · [CloudWatch rollback](../evidence/aws-final-2026-12-05/demo-b-canary-events.json) · [S3 run prefix](../evidence/aws-final-2026-12-05/demo-b-evidence.json)

| Recovery request ID | Serving version | HTTP status | Correct | Client latency |
| --- | --- | ---: | --- | ---: |
| `e88d71ec5e0a4b7d870b5a87a7980cd6` | v1 | 200 | Yes | 21.330 ms |
| `aaec4dfdfddb4e12b80e309138cf9e4e` | v1 | 200 | Yes | 21.577 ms |
| `01d0e85b889c450bb767a721c79d8a8f` | v1 | 200 | Yes | 53.104 ms |

### Demo C split-task cost attribution

Using the verified regional rates, task sizes and measured Demo A token usage, the bounded 30-minute launch estimate was USD 0.163056. It covers USD 0.033931 for Fargate, USD 0.010000 for outbound IPv4, USD 0.015135 for logs and evidence, and USD 0.103991 estimated inference. The USD 0.007216 increase from USD 0.15584 was treated as immaterial. [Pre-launch cost calculation](../evidence/aws-final-2026-12-05/split-launch-estimate.json) · [Regional price evidence](../evidence/aws-final-2026-12-05/price-snapshot.json)

The temporary Strangler gateway reached the two dedicated backends on private IPs. The split run passed all five original gates under the same fixed load and restored 100% v1 on normal release. V1 served 762 and v2 served 438 of the 1,200 probes. All returned correct HTTP 200 responses. V2 made 1,304 Bedrock calls with 1,217,354 input and 107,005 output tokens. The configured Nova Lite rates were USD 0.064 per million input tokens and USD 0.256 per million output tokens. [Split summary](../evidence/aws-final-2026-12-05/demo-c/summary.json) · [CloudWatch stage events](../evidence/aws-final-2026-12-05/demo-c-canary-events.json) · [S3 run prefix](../evidence/aws-final-2026-12-05/demo-c-evidence.json)

| Task | Version tag | vCPU / GiB | Start / stop on December 5 EST | Estimated compute |
| --- | --- | ---: | --- | ---: |
| [V1 backend](../evidence/aws-final-2026-12-05/demo-c-v1-task.json) | `v1` | 0.25 / 0.5 | 13:08:52 / 13:24:26 | $0.003551 |
| [V2 backend](../evidence/aws-final-2026-12-05/demo-c-v2-task.json) | `v2` | 0.50 / 1.0 | 13:08:59 / 13:24:29 | $0.007065 |
| [Gateway](../evidence/aws-final-2026-12-05/demo-c-gateway-task.json) | `Shared` | 0.25 / 0.5 | 13:09:58 / 13:24:34 | $0.003325 |
| [Preflight controller](../evidence/aws-final-2026-12-05/demo-c-preflight-task.json) | `Shared` | 0.25 / 0.5 | 13:11:15 / 13:11:41 | $0.000226 |
| [Run controller](../evidence/aws-final-2026-12-05/demo-c-task.json) | `Shared` | 0.25 / 0.5 | 13:12:08 / 13:23:34 | $0.002620 |

| Metric | V1 | V2 |
| --- | ---: | ---: |
| Routed / successful / correct | 762 / 762 / 762 | 438 / 438 / 438 |
| Backend p95 | 32.200 ms | 1,814.362 ms |
| Client p95 | 37.134 ms | 1,817.490 ms |
| Error rate | 0% | 0% |
| Bedrock API calls | 0 | 1,304 |
| Bedrock input / output tokens | 0 / 0 | 1,217,354 / 107,005 |
| Estimated version task compute | $0.003551 | $0.007065 |
| Allocated estimated gateway and controller compute | $0.003919 | $0.002253 |
| Allocated estimated public IPv4 | $0.003101 | $0.001782 |
| Allocated modeled logging and S3 evidence | $0.009610 | $0.005524 |
| Estimated inference | $0.000000 | $0.105304 |
| **Estimated attributable subtotal** | **$0.020182** | **$0.121928** |
| Estimated subtotal per routed request | $0.00002649 | $0.00027838 |
| Estimated subtotal per successful request | $0.00002649 | $0.00027838 |
| Actual billed Fargate usage | Pending CUR | Pending CUR |

The known estimated subtotal was USD 0.142110 for the split experiment, about 1.42% of the monthly budget. The wall time from first ECS task creation to last termination was 16 minutes and 1 second. Compute uses each observed pull-to-stop interval with the Linux Fargate one-minute minimum. IPv4 uses the same windows as an estimate. Shared compute, networking, logging and evidence charges are allocated by routed request count. The v1 task's compute includes any consistency reads triggered by v2; only primary gateway routes count in the per-request denominator. Logging and S3 use the planning volumes. Unscoped DynamoDB, ECR, other account charges, credits and tax are outside the subtotal. [Measured timings and estimated costs](../evidence/aws-final-2026-12-05/measured-cost-analysis.json)

### Final AWS state and remaining evidence

At 13:25 EST AWS reported revision 10 completed, one healthy production task, zero pending tasks and a public health response of HTTP 200. Production was restored to 100% v1 by Demo A. Revision 9 remains ACTIVE for infrastructure recovery. All ten temporary preflight and demo tasks reached STOPPED. The USD 10 monthly budget stayed in place. [Final ECS, health and CUR readback](../evidence/aws-final-2026-12-05/final-aws-readback.json)

1. For actual version-level Fargate charges, use the first CUR refresh that covers the split run. The newest object at final readback was still the delivery from 08:11:54 EST, about five hours before the split launched. Match the two backend task IDs, CPU and memory usage rows and canonical Version tags. The task ARNs and billing query are ready for this check. [CUR verification steps](final-cloud-execution-plan.md#obtain-resource-level-billing-evidence)
2. To close the first-deployment chronology, open CloudTrail Event history in Canada Central with an authorized operator. Check `CreateExpressGatewayService`, `CreateService`, `UpdateService`, `UpdateExpressGatewayService` and `RunTask` for this project before October 27 at 21:48:17 UTC. Include other project Regions and older logs when applicable. The supplied budget event places all three alerts at 20:46:29 UTC. The developer principal could not verify earlier history. [Historical evidence and AWS Console steps](final-cloud-execution-plan.md#budget-and-deployment-evidence)

## Monday, December 7 live demonstration

Use two PowerShell windows from the repository root. Keep one open for task control and the other for CloudWatch or log streaming. Start with the live application and confirm that the health endpoint returns HTTP 200. In **ECS → Clusters → default → Services → cloud-course-planner**, show revision 10, one running task and zero pending. Keep deployments and scaling changes outside both demonstrations.

~~~powershell
$Region = 'ca-central-1'
$Cluster = 'default'
$Group = '/aws/ecs/default/cloud-course-planner-5700'
$Url = 'https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws'
$ExperimentNetwork = 'deployment/ca-central-1'
$Plan = '.canary-deploy/final-2026-12-05'
New-Item -ItemType Directory -Path $Plan -Force | Out-Null
$ControllerRevision = (Get-Content 'evidence/aws-final-2026-12-05/controller-revision.txt' -Raw).Trim()
function Assert-Command { if ($LASTEXITCODE) { throw "AWS CLI exit code $LASTEXITCODE" } }
~~~

1. Load the helper functions and run the no-load preflight in [Preflight and experiment A](canary-deployment.md#preflight-and-experiment-a). After ECS exit 0 and S3 confirms a release at 0% v2, run `$ExperimentA = Start-CanaryTask $ControllerRevision $ControllerNetwork` once. Print `$ExperimentA` to copy the ARN. In the second window set `$Group` and `$Region` as above, load `Watch-CanaryTaskLogs`, and pass the copied task ARN to it. Show the automatic move from 0% to 10% and the later gates. Allow ten minutes of offered load plus AWS startup and evidence collection to show the full run. Stop the log viewer with Ctrl+C when the task finishes. Capture `controller_release` at 0% v2 with `RollbackCount=0`.
2. For rollback, load `Get-PrivateGatewayUrl` from [Isolated Fargate gateway for experiment B](canary-deployment.md#isolated-fargate-gateway-for-experiment-b). Set `$IsolatedRevision = (Get-Content 'evidence/aws-final-2026-12-05/isolated-revision.txt' -Raw).Trim()` and `$IsolatedGatewayNetwork = "$ExperimentNetwork/gateway-network.json"`. Follow the [fault procedure](canary-deployment.md#b-application-rollback) using those values. Wait for the isolated gateway's health, obtain its private IP and verify the isolated no-load preflight. Start the fault controller once. Show the initial 120-second baseline, 10% v2, the automatic fallback and three HTTP 200 v1 recoveries. After evidence is written, stop the isolated gateway and confirm ECS reports all demo tasks stopped. If preflight or the experiment fails, stop any active fault controller first and then stop the gateway. Confirm production `/health` again.
3. In [CloudWatch Dashboards](https://ca-central-1.console.aws.amazon.com/cloudwatch/home?region=ca-central-1#dashboards/dashboard/CloudCoursePlanner-Monitoring), open `CloudCoursePlanner-Monitoring`, set the range to the demo window and capture request/error rates, p95 and routing. In **CloudWatch → Log groups → /aws/ecs/default/cloud-course-planner-5700**, filter gateway events by the controller ID from each S3 `summary.json` to capture automatic stage transitions and the rollback reason. In **S3 → cloud-course-planner-evidence-657749620689 → canary**, open the logged run prefix and capture the objects for that specific run. [CloudWatch and S3 query and screenshot steps](canary-deployment.md#evidence-and-recovery)
4. For Requirement 5, capture **Billing and Cost Management → Budgets → CloudCoursePlanner-Budget** and its 50%, 80% and 100% actual alerts. Capture the four **Active** billing tags and the export configuration. Use the split-task evidence to locate the matching CUR rows after delivery. Earlier history, forecast and actual charges have separate evidence. [CUR verification steps](final-cloud-execution-plan.md#obtain-resource-level-billing-evidence)
