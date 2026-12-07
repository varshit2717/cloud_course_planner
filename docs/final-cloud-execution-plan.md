# Final cloud execution plan

The approved release uses the existing ECS Express service on revision 10. Revision 9 stays available for recovery. The execution order is production preflight, automatic five-stage migration, isolated v2 fault and v1 recovery, then the temporary split-task billing experiment. The operator checks the recalculated split-task estimate against USD 0.15584 before launch. [Final compliance and live execution record](final-project-compliance.md)

## Minimum owner actions

| Order | AWS Console action | Evidence or decision |
| --- | --- | --- |
| 1 | Open CloudTrail Event history as a principal with LookupEvents and check for earlier project deployments. The supplied CreateBudget record already includes all three alerts. | A redacted history export or deployment evidence for any project workload that predates the verified October 27 service. |
| 2 | When the export covers the split experiment, open the December manifest and Parquet from the existing private S3 path and match the Fargate resource IDs to the captured task ARNs. | CPU and memory usage rows with `Version=v1` and `Version=v2`, billed units, unblended cost and usage timestamp. The first Parquet delivery is confirmed. |

Both split roles and their trust and permissions were verified on December 5. The production update and tagged cleanup authorization succeeded. If the CLI update monitor fails on `ecs:ListServiceDeployments`, poll `DescribeServices` on `service/default/cloud-course-planner` and check target health before issuing another update. [December 5 deployment and preflight](final-project-compliance.md#december-5-deployment-and-preflight)

### Administrator console setup reference

1. **IAM Policy Simulator → Principal mode → Users → cloud-course-planner-dev**. Simulate the release actions and exact ECR, task-definition, cluster, service and role resources in the IAM table below. Include the ecs:cluster and iam:PassedToService context where applicable. An operator can instead confirm the same scoped access for an existing authorized deployment role and provide that role's configured profile name. The developer's direct iam:SimulatePrincipalPolicy call was denied. [IAM Policy Simulator](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_testing-policies.html)
2. **IAM → Roles**. Inspect CloudCoursePlanner-SplitV1ReadRole and CloudCoursePlanner-SplitV2ReadRole. Both allow dynamodb:Scan on arn:aws:dynamodb:ca-central-1:657749620689:table/Courses. Only v2 has the scoped CloudCoursePlanner-BedrockInvokePolicy. ECS task trust is scoped to the account and Region as in the [controller trust example](../canary-trust-policy.json). The deployer's ecs-tasks.amazonaws.com PassRole scope includes both roles.
3. **Billing → Data Exports → cloud-course-planner-cost-report**. The export is configured with hourly usage, resource IDs and Parquet. The private destination is `cloud-course-planner-billing-657749620689` under `billing-reports`. Billing activation and export creation are complete. All four canonical tag states were verified.
4. **CloudTrail → Event history → Canada (Central)**. Verify the earlier deployment history as described below. The confirmed budget event and alert configuration are already on record.

## Budget and deployment evidence

The supplied CloudTrail CreateBudget event is October 27, 2026 at 16:46:29 EDT (20:46:29 UTC), event ID a29fbe91-88e2-47ee-a794-1ab66c76aa94. The same request defines a USD 10 monthly cost budget with actual 50%, 80% and 100% greater-than alerts and one email subscriber per threshold. ECS service creation is 17:48:17 EDT, the earliest retained startup is 19:15:03 EDT, and the earliest successful health check is 19:15:06 EDT. They follow budget and alert creation by 1:01:48, 2:28:34 and 2:28:37. The development principal was denied CloudTrail event-history access, ECS ListServices and ECS ListServiceDeployments, so earlier workloads remain unverified. [CreateBudget request structure](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_CreateBudget.html)

1. In **CloudTrail → Event history → Canada (Central)**, check CreateExpressGatewayService, CreateService, UpdateService, UpdateExpressGatewayService and RunTask for this application before October 27 at 21:48:17 UTC. Include any other regions used for the project. An authorized operator can also inspect the service's **Deployments** tab. Retain event or task-start evidence for any earlier project deployment. ECR pushes and task-definition registrations support the chronology. Serving, task-start or deployment records establish a deployment.
2. Inspect older project deployment logs or exported trails if the work predates the available history. CloudTrail Event history covers the last 90 days per Region. Record the Regions and dates reviewed. If earlier project deployments cannot be corroborated or ruled out within the available history, leave the first-deployment requirement unverified. [CloudTrail Event history](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html)

If access is delegated for this check, use read-only cloudtrail:LookupEvents limited to the applicable Regions and ecs:ListServiceDeployments on the exact project service ARN. The owner can instead provide the corresponding history from existing console access.

## Canonical tags and activation

AWS returned Active for all four canonical keys. The tag activation steps and the resource normalization inventory below remain available for audit.

1. Sign in as the account's billing owner or the Organizations management account's authorized billing operator. Open **Billing and Cost Management → Cost allocation tags**.
2. Under the user-defined tags, select exactly **Project**, **Version**, **Component** and **Environment**. Choose **Activate** and confirm. Verify the four keys show **Active**. Newly applied keys can take up to 24 hours to appear and activation can take up to another 24 hours. The owner or billing operator needs ce:ListCostAllocationTags and ce:UpdateCostAllocationTagsStatus for this action. [AWS cost allocation tag activation](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/activating-tags.html)
3. Use **Cost Explorer → Cost and usage** to filter Project=CloudCoursePlanner and group by Version. For proof tied to individual Fargate task IDs, use the resource-level export below. Activate the keys before launching the temporary tasks.
4. To verify the status with the existing read access, run the following command.

~~~powershell
aws ce list-cost-allocation-tags --tag-keys Project Version Component Environment --region us-east-1 --query 'CostAllocationTags[].{Key:TagKey,Status:Status}'
~~~

| Resource | Canonical tag work after approval |
| --- | --- |
| ECS Express service and its service-propagated tasks | Keep Project=CloudCoursePlanner. Replace VERSION=SHARED, COMPONENT=APPLICATION and ENVIRONMENT=PRODUCTION with Version=Shared, Component=Application and Environment=Production. Check the next task inherits the new keys. Stop propagating old-case duplicates after confirming the new labels. |
| Candidate application, controller and isolated definitions | Existing generator emits the correct keys. New standalone tasks use TASK_DEFINITION propagation. Keep Version=Shared for the combined application and controller. Revision 9 already carries canonical keys and stays intact. Preserve older revision tags as historical evidence. |
| Evidence bucket | Currently untagged. Apply Project=CloudCoursePlanner, Version=Shared, Component=Evidence, Environment=Production. Preserve default encryption and public-access controls. |
| Express ALB | Only AmazonECSManaged was returned. Where the owner permits tagging the managed resource, add the canonical project keys with Version=Shared and Component=LoadBalancer. Preserve AWS-managed tags. |
| ECR repository, Courses table, application log group and ECS cluster | Already use the canonical keys and Version=Shared. The CloudWatch dashboard tag state could not be verified. Read it before deciding whether to add shared Monitoring tags. |
| Temporary tasks | Only the dedicated recommendation tasks get Version=v1 and Version=v2. The temporary gateway, controller and shared resources use Version=Shared. All four temporary definitions use Environment=Experiment. |

## Close the network and IAM gaps

### Network verification

AWS returned subnet-0658c05206d4b0804 as available in VPC vpc-05f1b9f0eb680fe65, zone ca-central-1b, with automatic public IPv4 enabled. The administrator confirmed route table rtb-0d657f2d725836728 uses igw-0cb6b2ef4fd24f751 for 0.0.0.0/0 and ACL acl-0a7c56ff431b65512 allows all IPv4 in both directions. The developer still lacks direct read access for those three resources. AWS returned the following security groups and rules.

| Task | Group | Inbound | Outbound |
| --- | --- | --- | --- |
| Controller | sg-01771da0336fb6673 | None | All IPv4 |
| Isolated gateway | sg-0a9b8664a47427c86 | TCP 8000 from the controller group only | All IPv4 |
| Split v1 and v2 | sg-092d082b7b88cccdc | TCP 8001–8002 from the gateway group only | All IPv4 |

The three [pinned deployment network files](../deployment/ca-central-1/) attach one verified group per task in the same subnet. Each standalone task uses public IPv4 for outbound image pulls and service API access through the configured gateway route, including execution-role CloudWatch log delivery. Inbound rules remain restricted to the peers above. Isolated controller and split backend traffic uses task private IPv4 addresses. The controller's production preflight and A use the existing Express HTTPS URL. The Express service retains its own network configuration. [Fargate task networking](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)

### IAM verification

| Action | Scope to confirm |
| --- | --- |
| ECR publish | On arn:aws:ecr:ca-central-1:657749620689:repository/cloud-course-planner, verify ecr:BatchCheckLayerAvailability, ecr:InitiateLayerUpload, ecr:UploadLayerPart, ecr:CompleteLayerUpload, ecr:PutImage, ecr:BatchGetImage and ecr:DescribeImages. ecr:GetAuthorizationToken is a separate account-level action. [ECR image push permissions](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html) |
| ECS application update | Scope ecs:UpdateExpressGatewayService to arn:aws:ecs:ca-central-1:657749620689:service/default/cloud-course-planner. Reuse arn:aws:iam::657749620689:role/service-role/ecsInfrastructureRoleForExpressServices. Check any dependent ECS action against the actual denied request before assigning additional rights. |
| Registration, launch and tagging | Scope ecs:RegisterTaskDefinition and ecs:RunTask to the named application, controller and isolated families, and the four split families only for an approved split run. Limit RunTask to cluster default with ecs:cluster. Tag-on-create may need ecs:TagResource scoped to the family ARN and tasks in that cluster with ecs:CreateAction set to RegisterTaskDefinition or RunTask as applicable. Limit StopTask to the identified canary task ARNs or approved experiment tasks in the cluster. |
| PassRole | The scoped policy covers `ecsTaskExecutionRole`, `CloudCoursePlanner-ECSTaskRole`, `CloudCoursePlanner-CanaryControllerRole`, `CloudCoursePlanner-SplitV1ReadRole` and `CloudCoursePlanner-SplitV2ReadRole` for `ecs-tasks.amazonaws.com`. The Express service keeps its existing infrastructure role. |
| Task execution and billing | Keep the existing execution role and the injected administrator secret on gateway and controller only. Controller reads the existing log group and writes to the canary evidence prefix. Billing tag activation and export settings belong to the billing operator. |

The three release families are cloud-course-planner-canary, cloud-course-planner-canary-controller and cloud-course-planner-canary-isolated. The four temporary families are cloud-course-planner-split-v1, cloud-course-planner-split-v2, cloud-course-planner-split-gateway and cloud-course-planner-split-controller. Use one task-definition ARN per permitted family in the form arn:aws:ecs:ca-central-1:657749620689:task-definition/FAMILY:*.

If the deployment principal cannot run iam:SimulatePrincipalPolicy, have an authorized operator use the IAM Policy Simulator for that principal and the exact actions, ARNs and cluster or passed-to-service context above. Existing role attachments and a simulator check support review. The authorized preflight is the end-to-end confirmation. Grant only a missing action proven necessary, or have the already-authorized operator perform it. [ECS actions and resource scopes](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecs.html) · [ECS tag-on-create access](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/supported-iam-actions-tagging.html)

## Production rollout and the two live demonstrations

1. Follow the [validated build and registration commands](canary-deployment.md#build-and-register-after-approval). Run the 101-test suite, build linux/amd64, push the approved release and pin it to the returned digest. Generate and review the three task definitions. Capture the revision 9 ARN and the current scaling JSON as recovery evidence. Keep the active service at one gateway worker and one serving task. The previously observed 100% v2 on revision 9 makes startup at 100% v1 a live user-traffic change.
2. After rollout approval, register the application and controller and update the Express service. Wait for steady state, one healthy target and HTTP 200 on health. Verify unauthenticated status and metrics are private. Run the [authenticated preflight](canary-deployment.md#preflight-and-experiment-a) to verify the ECS-injected secret, 0% v2, CloudWatch reads and encrypted S3 evidence with no recommendation traffic.
3. After approval for recommendation traffic, launch **A** once with the existing controller. Save all five accepted stages, the final 100% v1 status, a successful release event and the S3 prefix. If A is run in the approved split topology below and the course accepts isolated cloud evidence, reuse that run for both migration and billing demonstrations.
4. After fault and networking approval, use the existing [isolated rollback procedure](canary-deployment.md#b-application-rollback). Keep the production v2 fault flag disabled. Save the tagged v2 503 records, the automatic gateway rollback reason and the three successful v1 recovery responses. Stop the isolated tasks and preserve the artifacts.
5. If the rollout fails, restore the recorded revision 9 and scaling settings using the [recovery commands](canary-deployment.md#evidence-and-recovery). Keep revision 9 registered.

## Temporary split-task cost attribution

Use the same approved image and existing Strangler gateway code in a standalone isolated gateway task. It points at the private addresses of two dedicated backend tasks. Reuse the existing controller definition as the basis for a temporary Shared controller. Use one verified subnet in one Availability Zone. Each task gets a private address, and the gateway/controller send requests only over the private addresses. No extra load balancer, NAT gateway, discovery service, public application endpoint or persistent ECS service is needed. If the approved route uses an existing IGW, public IPv4 is for outbound AWS API access only.

| Temporary task | Initial Linux x86 Fargate sizing | Billing tag | Network and runtime role |
| --- | --- | --- | --- |
| Deterministic recommendation | 0.25 vCPU, 512 MiB | Version=v1 | TCP 8001 only from gateway group. Task role needs dynamodb:Scan on the Courses table for this endpoint. |
| AI recommendation | 0.5 vCPU, 1 GiB | Version=v2 | TCP 8002 only from gateway group. Use dynamodb:Scan on Courses and the existing CloudCoursePlanner-BedrockInvokePolicy for the Canadian Nova Lite profile and its ca-central-1/ca-west-1 model ARNs. |
| Existing gateway code | 0.25 vCPU, 512 MiB | Version=Shared | TCP 8000 only from controller group. One worker, watchdog enabled, injected administrator secret. A separate application task role is unnecessary. |
| Standalone controller | 0.25 vCPU, 512 MiB | Version=Shared | No inbound rules. Existing controller task role. Inject the same administrator secret. |

Confirm the backend handlers and health checks in preflight. The Nova Lite profile and its two destination model ARNs are verified. The normal shared application role has DynamoDB write permissions and is unnecessary on the temporary backends. Reuse a suitable existing restricted backend role if available. Otherwise request narrowly scoped ECS task roles for the two permission sets above after IAM approval. Their trust uses ecs-tasks.amazonaws.com, the account and Canadian ECS source conditions. Reuse one backend security group with TCP 8001–8002 scoped to the gateway security group. The gateway egress permits TCP 8001–8002 to that group and HTTPS to AWS APIs. The controller egress permits private TCP 8000 to the gateway group and HTTPS to AWS APIs. Backend egress permits AWS API HTTPS. Create or change security groups only after approval. [Fargate sizing and networking](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)

### Estimated 30-minute window

Start the clock before the first task launch. Target 20 minutes and plan for at most 30 minutes, including image pulls, preflight, recommendations, log delivery and termination. At 27 minutes, begin graceful controller shutdown and reserve the remaining three minutes for teardown. Stop idle tasks even if billing rows are still pending. If A cannot finish in the window, count the run as incomplete and retain evidence. Use actual ECS stop times for any teardown overrun.

| Cost item | Planning assumption | Estimated USD |
| --- | --- | ---: |
| v1 compute | Half an hour at 0.25 vCPU and 0.5 GiB | 0.00679 |
| v2 compute | Half an hour at 0.5 vCPU and 1 GiB | 0.01357 |
| Shared gateway and controller compute | Each at 0.25 vCPU and 0.5 GiB. Preflight and run controllers are sequential. | 0.01357 |
| Outbound public IPv4, if used | Up to four addresses for half an hour at $0.005/address-hour | 0.01000 |
| Logs and a narrow query | 0.025 GB standard log ingest, one 0.025 GB query and 0.025 GB retained for one month | 0.01471 |
| Experiment S3 evidence | 50 PUTs, 50 GETs and 0.005 GB for one month | 0.00042 |
| Bedrock inference | Archived five-stage run used $0.096773 in estimated inference. Apply the unchanged gates for a new run. | 0.09677 |
| Total at those assumptions | Includes the bounded task-hours for startup and teardown | **0.15584** |

The Canadian on-demand inputs are $0.04456 per vCPU-hour and $0.004865 per GiB-hour. Fargate bills from image download to task stop, with a one-minute minimum for Linux. The modeled fixed portion is about $0.06. Actual inference depends on routing and tokens. The controller evaluates its $1.00 inference threshold after stages, so this is not a hard spend cap. This estimate assumes same-AZ private task communication, reuse of regional AWS resources and no incremental NAT, ALB or interface endpoint. Additional billing export storage, CloudWatch retention beyond the estimate, shared infrastructure, tax and any account credits are outside the bounded estimate. Review the existing $10 budget and current forecast before approval. [Canadian Fargate rates](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECS/current/ca-central-1/index.json) · [Fargate billing](https://aws.amazon.com/fargate/pricing/) · [IPv4 pricing](https://aws.amazon.com/vpc/pricing/) · [Canadian CloudWatch rates](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCloudWatch/current/ca-central-1/index.json) · [Canadian S3 rates](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/ca-central-1/index.json)

The regional ECR pull has no in-region data transfer out charge. The Nova Lite cross-Region inference profile charges at the source Region rate without an extra routing charge. [Amazon ECR pricing](https://aws.amazon.com/ecr/pricing/) · [Amazon Bedrock cross-Region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html)

If a new billing export is needed, 10 MB of retained S3 data for one month plus 20 PUTs and 20 GETs would add roughly USD 0.00037. Actual export size and refresh activity depend on the billing view and the selected columns. [Canadian S3 rates](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/ca-central-1/index.json)

### Obtain resource-level billing evidence

1. Reuse `cloud-course-planner-cost-report`. The first December delivery is verified. Its manifest lists the resource ID, usage, unblended cost and tag columns. In **S3 → cloud-course-planner-billing-657749620689**, open `billing-reports/cloud-course-planner-cost-report/metadata/BILLING_PERIOD=2026-12`, then use the current manifest to locate its matching Parquet files under `data/BILLING_PERIOD=2026-12`. Read the Parquet locally to avoid Athena query costs. Preserve the export and bucket policy. [Observed CUR objects](../evidence/aws-final-2026-12-05/cur-delivery.json) · [Standard export configuration](https://docs.aws.amazon.com/cur/latest/userguide/dataexports-create-standard.html)
2. Record each task ARN and Version tag, its launch and stop timestamps in UTC, and the experiment identifier. Download the resource-level export after delivery and match the FargateTask billed CPU and memory rows to the v1 and v2 task ARN or task ID in line_item_resource_id. Keep line_item_usage_type, line_item_usage_amount, usage start/end, unblended cost and the Version tag. Preserve Shared gateway/controller separately. Record the billed compute and the Bedrock token-derived estimate in separate columns.
3. AWS says first export delivery can take up to 24 hours. Later refreshes and gaps between tag activation and cost-data visibility can delay the rows. Use the matching hourly periods and recheck after delivery. Keep the result unverified if the two resource IDs or version tags are missing. The tasks can stay stopped while billing data arrives. [Data Exports setup](https://docs.aws.amazon.com/cur/latest/userguide/dataexports-create.html) · [ECS task usage and billing](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/usage-reports.html)

For a local DuckDB check, download only the Parquet files listed in that manifest into a private folder and substitute the two task IDs from `demo-c-v1-task.json` and `demo-c-v2-task.json`. Keep the full-length ARN for audit. Save or capture just the matching rows. [CUR tag column formats](https://docs.aws.amazon.com/cur/latest/userguide/table-dictionary-cur2-tag-columns.html)

~~~sql
SELECT line_item_resource_id,
       coalesce(tags['resourceTags/Version'], resource_tags['user:Version']) AS version,
       line_item_usage_start_date, line_item_usage_end_date,
       line_item_usage_type, line_item_usage_amount, line_item_unblended_cost
FROM read_parquet('PRIVATE_DOWNLOAD_FOLDER/*.parquet')
WHERE regexp_extract(line_item_resource_id, '[^/]+$', 0) IN ('V1_TASK_ID', 'V2_TASK_ID')
  AND line_item_operation = 'FargateTask'
ORDER BY line_item_resource_id, line_item_usage_start_date, line_item_usage_type;
~~~

### Exact split-task launch plan after approval

Use the PowerShell session and helper functions from the [runbook preflight section](canary-deployment.md#preflight-and-experiment-a). Define Start-CanaryTask, Show-CanaryTask and Watch-CanaryTaskLogs without starting the production preflight unless approved. Use the candidate's existing application.json and controller.json, substitute the two approved role ARNs, and use the pinned network files. The first block only generates local task definition previews.

~~~powershell
$V1Role = 'arn:aws:iam::657749620689:role/CloudCoursePlanner-SplitV1ReadRole'
$V2Role = 'arn:aws:iam::657749620689:role/CloudCoursePlanner-SplitV2ReadRole'
$SplitBackendNetwork = "$ExperimentNetwork/backend-network.json"
$SplitGatewayNetwork = "$ExperimentNetwork/gateway-network.json"
$SplitControllerNetwork = "$ExperimentNetwork/controller-network.json"

$SplitApp = Get-Content -Raw "$Plan/application.json" | ConvertFrom-Json
$SplitWorker = Get-Content -Raw "$Plan/controller.json" | ConvertFrom-Json
function Write-SplitDefinition {
    param($Source, [string]$Name, [string]$Part, [string]$Version, [string]$Component, [string]$Role,
          [string]$Cpu, [string]$Memory)
    $Container = $Source.containerDefinitions | Where-Object name -eq $Name
    if (!$Container) { throw "Missing container $Name" }
    if ($Container.dependsOn -or $Container.mountPoints -or $Container.volumesFrom -or $Container.links) {
        throw "Review sidecar dependencies before splitting $Name"
    }
    $Definition = [ordered]@{
        family = "cloud-course-planner-split-$($Part.ToLowerInvariant())"
        networkMode = 'awsvpc'
        requiresCompatibilities = @('FARGATE')
        cpu = $Cpu
        memory = $Memory
        runtimePlatform = @{cpuArchitecture='X86_64'; operatingSystemFamily='LINUX'}
        executionRoleArn = $Source.executionRoleArn
        containerDefinitions = @($Container)
        tags = @(
            @{key='Project'; value='CloudCoursePlanner'},
            @{key='Version'; value=$Version},
            @{key='Component'; value=$Component},
            @{key='Environment'; value='Experiment'}
        )
    }
    if ($Role) { $Definition.taskRoleArn = $Role }
    $Definition | ConvertTo-Json -Depth 24 | Set-Content -Encoding ascii "$Plan/split-$Part.json"
}
Write-SplitDefinition $SplitApp 'v1' 'v1' 'v1' 'Recommendation' $V1Role '256' '512'
Write-SplitDefinition $SplitApp 'v2' 'v2' 'v2' 'Recommendation' $V2Role '512' '1024'
Write-SplitDefinition $SplitApp 'Main' 'Gateway' 'Shared' 'Gateway' '' '256' '512'
Write-SplitDefinition $SplitWorker 'controller' 'Controller' 'Shared' 'Controller' $SplitWorker.taskRoleArn '256' '512'
~~~

Inspect all four payloads for the pinned digest and correct task tags, runtime roles and container ports. Use the production candidate application file to derive v1/v2 because its sidecars bind the task interface. The combined isolated file binds them to loopback. Review any secrets solely by their references. Then, after approval for resources and production-independent testing, register the four definitions and start the timer before the first RunTask. Record each returned task ARN before continuing.

~~~powershell
$SplitRevisions = @{}
foreach ($Part in @('v1','v2','Gateway','Controller')) {
    $SplitRevisions[$Part] = aws ecs register-task-definition --cli-input-json "file://$Plan/split-$Part.json" --query 'taskDefinition.taskDefinitionArn' --output text --region $Region
    Assert-Command
}
$SplitStart = [DateTime]::UtcNow
$SplitStopControllerBy = $SplitStart.AddMinutes(27)
$SplitStopServingBy = $SplitStart.AddMinutes(29).AddSeconds(30)
$V1Task = Start-CanaryTask $SplitRevisions.v1 $SplitBackendNetwork
$V2Task = Start-CanaryTask $SplitRevisions.v2 $SplitBackendNetwork

function Read-SplitTask {
    param([string]$Task)
    $Raw = aws ecs describe-tasks --cluster $Cluster --tasks $Task --include TAGS --region $Region --output json
    Assert-Command
    $Info = ($Raw | ConvertFrom-Json).tasks[0]
    if (!$Info) { throw "Missing task $Task" }
    $Info
}
function Get-HealthySplitIp {
    param([string]$Task)
    do {
        if ([DateTime]::UtcNow -ge $SplitStart.AddMinutes(5)) { throw 'Startup deadline reached. Run cleanup.' }
        $Details = Read-SplitTask $Task
        if ($Details.lastStatus -eq 'STOPPED' -or $Details.healthStatus -eq 'UNHEALTHY') {
            throw "Task is unhealthy. Run cleanup for $Task"
        }
        if ($Details.healthStatus -ne 'HEALTHY') { Start-Sleep -Seconds 5 }
    } until ($Details.lastStatus -eq 'RUNNING' -and $Details.healthStatus -eq 'HEALTHY')
    $Address = ($Details.attachments.details | Where-Object name -eq 'privateIPv4Address').value
    if ($Address -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw "Missing private IP for $Task" }
    $Address
}

$V1Ip = Get-HealthySplitIp $V1Task
$V2Ip = Get-HealthySplitIp $V2Task
@{containerOverrides=@(@{name='Main'; environment=@(
    @{name='V1_URL'; value="http://$($V1Ip):8001"},
    @{name='V2_URL'; value="http://$($V2Ip):8002"},
    @{name='CANARY_ISOLATED_GATEWAY'; value='1'}
)})} | ConvertTo-Json -Depth 8 | Set-Content -Encoding ascii "$Plan/split-gateway-overrides.json"
$SplitGateway = Start-CanaryTask $SplitRevisions.Gateway $SplitGatewayNetwork "$Plan/split-gateway-overrides.json"
$SplitGatewayIp = Get-HealthySplitIp $SplitGateway
$SplitUrl = "http://$($SplitGatewayIp):8000"

function Write-SplitControllerOverrides {
    param([string]$Path, [switch]$Preflight)
    $Command = @('python','scripts/run_canary_experiment.py')
    if ($Preflight) { $Command += '--preflight' }
    @{containerOverrides=@(@{name='controller'; command=$Command; environment=@(
        @{name='CANARY_BASE_URL'; value=$SplitUrl},
        @{name='CANARY_ISOLATED_DEMO'; value='1'},
        @{name='CANARY_EVIDENCE_PREFIX'; value='canary/split-billing'}
    )})} | ConvertTo-Json -Depth 8 | Set-Content -Encoding ascii $Path
}
Write-SplitControllerOverrides "$Plan/split-preflight-overrides.json" -Preflight
$SplitPreflight = Start-CanaryTask $SplitRevisions.Controller $SplitControllerNetwork "$Plan/split-preflight-overrides.json"
Show-CanaryTask $SplitPreflight
~~~

Poll Show-CanaryTask for preflight until it exits. Confirm code 0, S3 preflight evidence and 0% v2. If startup and preflight leave insufficient time for A, clean up and review the cause. After paid experiment approval, launch the unchanged five-stage workload once. Observe logs and the 27-minute controller shutdown deadline from separate terminals, or use a timer alongside the ECS console.

~~~powershell
Write-SplitControllerOverrides "$Plan/split-run-overrides.json"
$SplitRun = Start-CanaryTask $SplitRevisions.Controller $SplitControllerNetwork "$Plan/split-run-overrides.json"
Watch-CanaryTaskLogs $SplitRun
~~~

Use cleanup on completion, startup or preflight failure, or at the shutdown deadline. Stop controllers before the gateway and backends. ECS StopTask allows normal cleanup of routing and evidence before task termination. Only use captured temporary task ARNs from this run. Preserve the tags and the evidence objects.

~~~powershell
$ControllerTasks = @($SplitRun, $SplitPreflight) | Where-Object { $_ }
$BackendTasks = @($SplitGateway, $V2Task, $V1Task) | Where-Object { $_ }
function Stop-IfRunning {
    param([string[]]$Tasks)
    foreach ($Task in $Tasks) {
        if ((Read-SplitTask $Task).lastStatus -ne 'STOPPED') {
            aws ecs stop-task --cluster $Cluster --task $Task --reason 'Bounded split cost attribution complete' --region $Region --query 'task.taskArn' --output text
            Assert-Command
        }
    }
}
Stop-IfRunning $ControllerTasks
while ([DateTime]::UtcNow -lt $SplitStopServingBy) {
    $StillRunning = @($ControllerTasks | Where-Object { (Read-SplitTask $_).lastStatus -ne 'STOPPED' })
    if (!$StillRunning.Count) { break }
    Start-Sleep -Seconds 3
}
Stop-IfRunning $BackendTasks
$AllSplitTasks = @($ControllerTasks) + @($BackendTasks)
foreach ($Task in $AllSplitTasks) {
    $Info = Read-SplitTask $Task
    $Info | Select-Object taskArn, taskDefinitionArn, lastStatus, pullStartedAt, startedAt, stoppedAt, tags
}
~~~

Confirm all show STOPPED. Download the S3 artifacts under `canary/split-billing` and save a redacted task metadata snapshot before stopped task records age out. The preconfigured security groups remain available for future authorized demos. Preserve the existing CUR export, revision 9 and evidence.
