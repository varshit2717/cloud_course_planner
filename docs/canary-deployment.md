# Deploy and demonstrate the ECS canary

The standalone Fargate controller acquires a gateway lease, sends a heartbeat every 10 seconds, and submits tagged recommendation probes. The gateway checks the 60-second lease every 5 seconds. A gateway restart starts at 100% v1. Use one gateway worker and one serving ECS task.

The stages are 0%, 10%, 25%, 50%, and 100% v2. Each offers 240 representative recommendations at 2 requests/sec for 120 seconds, then drains and evaluates the requests. The gates require at least 95% availability, at most 5% errors, p95 of at most 30 seconds, 100% correctness among successful responses and at least 10 v2 samples for nonzero stages. Correlated gateway records, per-call token records and per-request costs must reconcile. Average v2 inference cost must stay at or below USD 0.001 per request and cumulative estimated inference cost at or below USD 1.00. Promotion also requires valid ownership, unchanged routing and S3 persistence. Successful completion releases ownership and restores v1 without incrementing the rollback counter. Infrastructure, networking, logging and storage are separate AWS charges. Review the existing USD 10 monthly budget before approving a run.

## Read-only verification

Run from the repository root in PowerShell with the project AWS CLI profile. Set AWS_PROFILE if it is not the default. Deployment, production routing changes, paid recommendation traffic and isolated fault injection require separate explicit authorization before execution.

~~~powershell
$Region = 'ca-central-1'
$Cluster = 'default'
$Service = 'cloud-course-planner'
$Recovery = 'cloud-course-planner-canary:9'
$Url = 'https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws'
$Group = '/aws/ecs/default/cloud-course-planner-5700'
$Bucket = 'cloud-course-planner-evidence-657749620689'
$Python = '.\.venv\Scripts\python.exe'
$ExperimentNetwork = 'deployment/ca-central-1'
function Assert-Command { if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE" } }
$State = (powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify_canary_aws.ps1 | Out-String) | ConvertFrom-Json
if (!$State -or !$State.ServiceArn) { throw 'AWS verification failed' }
if ($State.TaskDefinition -ne "arn:aws:ecs:${Region}:657749620689:task-definition/$Recovery") {
    throw "The current revision differs from the verified recovery revision $Recovery"
}
$State | ConvertTo-Json -Depth 30
Invoke-RestMethod "$Url/health"
~~~

Confirm the active Express revision points to the expected endpoint and healthy recovery revision. Check the log group, task roles, bucket encryption, network, and scaling. Verify that the controller network can reach the HTTPS application, ECR/S3, CloudWatch Logs and Secrets Manager. Check the routes and outbound security-group rules for an applicable public IP and internet gateway, private subnet NAT or appropriate VPC endpoints. Schedule a deployment window without other canary controllers. The December 3 read-only check found 100% v2 on revision 9. If still true, approval for the application rollout must explicitly cover changing live traffic to v1 when the new gateway starts.

The verifier uses read-only operations and names the failed operation if the principal lacks access. The controller task role needs only logs:FilterLogEvents for the log group and s3:PutObject for arn:aws:s3:::cloud-course-planner-evidence-657749620689/canary/*. The existing execution role needs ECR pull, CloudWatch stream creation/write and secretsmanager:GetSecretValue on the injected administrator secret. It needs kms:Decrypt on the specific key only if the secret uses a customer-managed key. Keep DynamoDB and Bedrock access on the existing application role. The deployer needs scoped ECR push, ECS registration/update/run permissions and iam:PassRole for the roles it assigns with iam:PassedToService=ecs-tasks.amazonaws.com. ECR login requires ecr:GetAuthorizationToken. An evidence reviewer needs prefix-scoped S3 ListBucket/GetObject and CloudWatch read access.

The current controller role trusts ECS tasks without source conditions. The proposed [controller trust document](../canary-trust-policy.json) scopes it to the project account and regional ECS ARN. The administrator confirmed the subnet route and ACL, and AWS returned the expected experimental security group rules. The development principal cannot run IAM policy simulation. Confirm effective release permissions with an authorized operator before launch. [ECS task IAM roles](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-iam-roles.html)

Use the [final cloud execution plan](final-cloud-execution-plan.md#close-the-network-and-iam-gaps) for the recorded subnet and security-group checks and the owner's console steps.

## Build and register after approval

Build and test a committed revision locally. Publish a unique release tag and pin all ECS containers by digest. The generator clones the verified recovery definition, reuses its secret reference and execution role, enables the watchdog on Main, configures one worker, disables the fault in v2 and creates a separate controller definition plus an optional private demonstration definition. It writes registration payloads locally and makes no AWS writes. Keep generated payloads in the ignored .canary-deploy directory.

~~~powershell
& $Python -m pytest -q
Assert-Command
$Repository = $State.Repository.repositoryUri
$Registry = $Repository.Split('/')[0]
$Release = "canary-$(git rev-parse --short=12 HEAD)-$([DateTime]::UtcNow.ToString('yyyyMMddHHmmss'))"
docker build --platform linux/amd64 --tag "${Repository}:${Release}" .
Assert-Command
aws ecr get-login-password --region $Region | docker login --username AWS --password-stdin $Registry
Assert-Command
docker push "${Repository}:${Release}"
Assert-Command
$Digest = aws ecr describe-images --repository-name cloud-course-planner --image-ids "imageTag=$Release" --query 'imageDetails[0].imageDigest' --output text --region $Region
Assert-Command
$Plan = ".canary-deploy/$Release"
& $Python scripts/prepare_canary_deployment.py --recovery $Recovery --image "$Repository@$Digest" --base-url $Url --out $Plan
Assert-Command
~~~

If the recovery definition lacks Bedrock prices, add --input-price and --output-price to the generator with verified on-demand prices in USD per million tokens for the deployed Nova Lite profile. Review the generated payloads for the digest, roles, secret reference, watchdog and disabled production fault flag before running the registration commands.

~~~powershell
$AppRevision = aws ecs register-task-definition --cli-input-json "file://$Plan/application.json" --query 'taskDefinition.taskDefinitionArn' --output text --region $Region
Assert-Command
$ControllerRevision = aws ecs register-task-definition --cli-input-json "file://$Plan/controller.json" --query 'taskDefinition.taskDefinitionArn' --output text --region $Region
Assert-Command
$Active = @($State.ExpressRevisions | Where-Object task -eq $State.TaskDefinition)
if ($Active.Count -ne 1 -or !$Active[0].scaling) { throw 'Capture the current healthy Express scaling configuration' }
$Active[0].scaling | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$Plan/recovery-scaling.json"
$State.TaskDefinition | Set-Content -Encoding ascii "$Plan/recovery-task.txt"
$ServiceArn = $State.ServiceArn
aws ecs update-express-gateway-service --service-arn $ServiceArn --task-definition-arn $AppRevision --scaling-target 'minTaskCount=1,maxTaskCount=1' --region $Region
Assert-Command
aws ecs wait services-stable --cluster $Cluster --services $Service --region $Region
Assert-Command
$Deployed = (powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify_canary_aws.ps1 | Out-String) | ConvertFrom-Json
$Deployed | Select-Object TaskDefinition, Counts, Deployments, Scaling, RunningTasks, TargetHealth | ConvertTo-Json -Depth 12
Invoke-RestMethod "$Url/health"
foreach ($Check in @(
    @{path='/canary/status'; code='404'},
    @{path='/admin/canary/status'; code='403'},
    @{path='/metrics'; code='403'}
)) {
    $HttpCode = curl.exe --silent --show-error --output NUL --write-out '%{http_code}' "$Url$($Check.path)"
    Assert-Command
    if ($HttpCode -ne $Check.code) { throw "Unexpected public response on $($Check.path): $HttpCode" }
}
~~~

Wait for the intended revision, one deployment, one healthy serving target matching the running task's private IP, one running task and zero pending tasks. Require scaling pinned to one task. Use the authenticated preflight below to confirm 0% v2. Keep deployments and scaling changes out of the experiment window. The Express update API accepts a custom Fargate task definition. [AWS Express service updates](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/express-service-update-full.html)

## Preflight and experiment A

Use the pinned standalone controller network in [controller-network.json](../deployment/ca-central-1/controller-network.json). It selects subnet subnet-0658c05206d4b0804 and the controller group sg-01771da0336fb6673, which has zero inbound rules. The subnet's administrator-confirmed internet gateway path makes public IPv4 necessary for outbound image pulls, AWS API calls and use of the existing production HTTPS URL. Preflight tests secret injection, registration, heartbeat, CloudWatch read access, S3 evidence writes and release without recommendation traffic. [Fargate networking](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)

~~~powershell
$ControllerNetwork = "$ExperimentNetwork/controller-network.json"
function Start-CanaryTask {
    param([string]$Revision, [string]$NetworkFile, [string]$OverridesFile)
    $Arguments = @('ecs','run-task','--cluster',$Cluster,'--launch-type','FARGATE','--count','1',
        '--task-definition',$Revision,'--network-configuration',"file://$NetworkFile",
        '--propagate-tags','TASK_DEFINITION','--tags',
        'key=Project,value=CloudCoursePlanner','key=Environment,value=Experiment',
        '--region',$Region,'--output','json','--no-cli-pager')
    if ($OverridesFile) { $Arguments += @('--overrides',"file://$OverridesFile") }
    $Response = aws @Arguments
    Assert-Command
    $Result = $Response | ConvertFrom-Json
    if ($Result.failures.Count -or $Result.tasks.Count -ne 1) { throw 'ECS did not start exactly one task' }
    $Result.tasks[0].taskArn
}
function Write-ControllerOverrides {
    param([string]$Path, [string]$Destination, [string]$Mode)
    $Container = @{name='controller'; command=@('python','scripts/run_canary_experiment.py',$Mode)}
    if ($Destination) {
        $Container.environment = @(
            @{name='CANARY_BASE_URL'; value=$Destination},
            @{name='CANARY_ISOLATED_DEMO'; value='1'}
        )
    }
    @{containerOverrides=@($Container)} | ConvertTo-Json -Depth 8 -Compress | Set-Content -Encoding ascii $Path
}
function Show-CanaryTask {
    param([string]$Task)
    aws ecs describe-tasks --cluster $Cluster --tasks $Task --region $Region --query 'tasks[0].{status:lastStatus,reason:stoppedReason,containers:containers[].{name:name,status:lastStatus,exit:exitCode,reason:reason}}'
}
function Watch-CanaryTaskLogs {
    param([string]$Task)
    aws logs tail $Group --log-stream-name-prefix "canary/controller/$($Task.Split('/')[-1])" --since 1h --follow --region $Region
}
Write-ControllerOverrides "$Plan/preflight.json" '' '--preflight'
$PreflightTask = Start-CanaryTask $ControllerRevision $ControllerNetwork "$Plan/preflight.json"
aws ecs wait tasks-stopped --cluster $Cluster --tasks $PreflightTask --region $Region
Show-CanaryTask $PreflightTask
~~~

Confirm exit code 0, a summary with outcome preflight, and preflight.json and final-status.json reporting 0% v2 in the S3 run prefix. The controller checks private routing status through ECS-injected authentication. Locate the prefix in the controller stream with Watch-CanaryTaskLogs or the CloudWatch console. Then launch the paid experiment once after approval.

~~~powershell
$ExperimentA = Start-CanaryTask $ControllerRevision $ControllerNetwork
Watch-CanaryTaskLogs $ExperimentA
Show-CanaryTask $ExperimentA
~~~

Follow until ECS reports the task stopped. The five stages need ten minutes of offered load plus drain, reconciliation and uploads. Expect five accepted stages, exit 0, outcome completed, and final 0% v2. CloudWatch should show controller_release with ControllerOutcome=completed and RollbackCount=0.

## Isolated Fargate gateway for experiment B

Use a fresh standalone application task for the fault demonstration with [gateway-network.json](../deployment/ca-central-1/gateway-network.json) and the same pinned controller configuration used for preflight. The isolated gateway has no load balancer and accepts TCP 8000 only from the controller security group. Its backends bind loopback. The controller uses the gateway task's private IPv4 for the authenticated hop. The public IPv4 addresses provide outbound AWS connectivity for image pulls, logs and AWS API requests. Attach only the one security group named in each configuration.

~~~powershell
$IsolatedRevision = aws ecs register-task-definition --cli-input-json "file://$Plan/isolated.json" --query 'taskDefinition.taskDefinitionArn' --output text --region $Region
Assert-Command
$IsolatedGatewayNetwork = "$ExperimentNetwork/gateway-network.json"
function Get-PrivateGatewayUrl {
    param([string]$Task)
    aws ecs wait tasks-running --cluster $Cluster --tasks $Task --region $Region
    Assert-Command
    $Deadline = (Get-Date).AddMinutes(3)
    do {
        $Response = aws ecs describe-tasks --cluster $Cluster --tasks $Task --region $Region --output json --no-cli-pager
        Assert-Command
        $Details = ($Response | ConvertFrom-Json).tasks[0]
        if ($Details.lastStatus -eq 'STOPPED' -or $Details.healthStatus -eq 'UNHEALTHY') {
            throw 'The isolated gateway did not become healthy'
        }
        if ($Details.healthStatus -eq 'HEALTHY') { break }
        Start-Sleep -Seconds 5
    } while ((Get-Date) -lt $Deadline)
    if ($Details.healthStatus -ne 'HEALTHY') { throw 'Timed out waiting for isolated gateway health' }
    $Ip = ($Details.attachments.details | Where-Object name -eq 'privateIPv4Address').value
    if ($Ip -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw 'Could not determine gateway private IP' }
    "http://${Ip}:8000"
}
~~~

### B. Application rollback

The existing v2 fault returns HTTP 503 before invoking Bedrock. The override applies to this isolated task. The 0% baseline runs first. At 10% v2 the gateway independently rolls back when its sample threshold is reached. The controller checks at least ten tagged injected 503s and verifies three subsequent correct HTTP 200 v1 recommendations.

~~~powershell
@{containerOverrides=@(@{name='v2';environment=@(@{name='CANARY_INJECT_FAULT';value='1'})})} |
    ConvertTo-Json -Depth 8 -Compress | Set-Content -Encoding ascii "$Plan/fault-app.json"
$FaultGateway = Start-CanaryTask $IsolatedRevision $IsolatedGatewayNetwork "$Plan/fault-app.json"
$FaultUrl = Get-PrivateGatewayUrl $FaultGateway
Write-ControllerOverrides "$Plan/fault-preflight.json" $FaultUrl '--preflight'
$FaultPreflight = Start-CanaryTask $ControllerRevision $ControllerNetwork "$Plan/fault-preflight.json"
aws ecs wait tasks-stopped --cluster $Cluster --tasks $FaultPreflight --region $Region
Show-CanaryTask $FaultPreflight
# After confirming preflight exit 0 and S3 evidence
Write-ControllerOverrides "$Plan/fault-controller.json" $FaultUrl '--expect-fault-rollback'
$ExperimentB = Start-CanaryTask $ControllerRevision $ControllerNetwork "$Plan/fault-controller.json"
Watch-CanaryTaskLogs $ExperimentB
Show-CanaryTask $ExperimentB
# After the controller stops and evidence is captured
aws ecs stop-task --cluster $Cluster --task $FaultGateway --reason 'Isolated fault demonstration complete' --region $Region
aws ecs wait tasks-stopped --cluster $Cluster --tasks $FaultGateway --region $Region
Invoke-RestMethod "$Url/health"
~~~

Require outcome fault_rollback_verified, original reason v2 error-rate threshold exceeded, release HTTP 409, and fault-rollback.json with the injected failures and three v1 recoveries. A release or manual restoration before rollback invalidates the demonstration. Stopping the isolated task retires the fault override. Production keeps its healthy definition.

### Heartbeat loss (optional diagnostic)

The controller obtains a lease, enables 10% v2 on a fresh isolated gateway, then abruptly halts its heartbeat sender with no recommendation traffic. The observer polls status without releasing the lease. Once it sees the independent watchdog restore v1 with reason Controller heartbeat expired, it verifies that a stale promotion returns HTTP 409.

~~~powershell
$WatchdogGateway = Start-CanaryTask $IsolatedRevision $IsolatedGatewayNetwork
$WatchdogUrl = Get-PrivateGatewayUrl $WatchdogGateway
Write-ControllerOverrides "$Plan/watchdog-controller.json" $WatchdogUrl '--watchdog-probe'
$ExperimentC = Start-CanaryTask $ControllerRevision $ControllerNetwork "$Plan/watchdog-controller.json"
Watch-CanaryTaskLogs $ExperimentC
Show-CanaryTask $ExperimentC
# After the controller stops and evidence is captured
aws ecs stop-task --cluster $Cluster --task $WatchdogGateway --reason 'Isolated watchdog demonstration complete' --region $Region
aws ecs wait tasks-stopped --cluster $Cluster --tasks $WatchdogGateway --region $Region
~~~

Require outcome watchdog_rollback_verified, watchdog-rollback.json with the rejected stale promotion, and a CloudWatch automatic_rollback event. This simulates abrupt loss of heartbeats while keeping an observer. ECS StopTask sends SIGTERM and can trigger normal cleanup before the watchdog, so its success alone does not demonstrate watchdog recovery.

## Evidence and recovery

Record the controller task ID, application revision, experiment UTC bounds and run directory. The controller stream prints the S3 keys. Download the run into its own directory.

~~~powershell
$ExperimentDirectory = 'canary-REPLACE_WITH_RUN_DIRECTORY_FROM_CONTROLLER_LOGS'
aws s3 ls "s3://$Bucket/canary/$ExperimentDirectory/" --region $Region
aws s3 sync "s3://$Bucket/canary/$ExperimentDirectory/" "evidence/$ExperimentDirectory/" --region $Region
~~~

CloudWatch screenshot checklist for the mandatory demonstrations

- Last healthy ECS deployment with one serving application task, and the standalone controller task's exit status.
- Controller stream showing the experiment identity, preflight, stage acceptances or interruption, and evidence uploads.
- Experiment A's five weights and final controller_release at 0% with RollbackCount=0.
- Experiment B's tagged v2 HTTP 503s, automatic_rollback with the original reason, and three recovered v1 requests.
- The temporary split-task experiment's stopped backend tasks and their canonical `Version=v1` and `Version=v2` tags. Capture matching CUR Fargate CPU and memory rows when they arrive.
- The per-run S3 prefix with preflight, stage CSV/JSON, summary, final status and any failure or rollback evidence. Keep secrets and credentials out of screenshots.

Logs Insights query for gateway state events

~~~text
fields @timestamp, CanaryControllerId, CanaryEvent, CanaryWeight, RollbackCount, RollbackReason, ControllerOutcome
| filter CanaryControllerId = "COPY_CONTROLLER_ID_FROM_SUMMARY"
| filter ispresent(CanaryWeight)
| sort @timestamp asc
~~~

For deployment recovery, stop the active controller, check v1 restoration, and restore the recorded healthy revision and scaling settings. Keep all task definitions and evidence.

On December 5 the update was accepted, then AWS CLI's built-in monitor was denied `ecs:ListServiceDeployments`. If this occurs, inspect the primary task definition with `aws ecs describe-services --cluster $Cluster --services $Service --region $Region --query 'services[0].deployments'`. If the intended revision is primary, continue observing that deployment through `DescribeServices` and target health. The old target can remain visible while it drains.

~~~powershell
$RecoveryEvidence = 'evidence/aws-final-2026-12-05'
$PreviousTask = (Get-Content "$RecoveryEvidence/recovery-task.txt" -Raw).Trim()
aws ecs update-express-gateway-service --service-arn $ServiceArn --task-definition-arn $PreviousTask --scaling-target "file://$RecoveryEvidence/recovery-scaling.json" --region $Region
$Primary = aws ecs describe-services --cluster $Cluster --services $Service --region $Region --query 'services[0].deployments[?status==`PRIMARY`].taskDefinition | [0]' --output text
Assert-Command
if ($Primary -ne $PreviousTask) { throw 'ECS does not report the intended recovery revision as primary' }
aws ecs wait services-stable --cluster $Cluster --services $Service --region $Region
Assert-Command
Invoke-RestMethod "$Url/health"
~~~

## Limits

- Leases, samples and rollback status live in gateway memory. A restart resets to v1 and revokes prior leases. Use CloudWatch and S3 for history. Multiple serving tasks or workers require shared routing and ownership state.
- Cancelling the controller drains its local request coroutines. AWS or a backend can finish already accepted requests and incur charges. Stage fencing prevents those results from influencing a later stage. The inference cost estimate accounts for observed tokens.
- Log delays, missing token or cost records, a randomly small v2 sample, and failed S3 uploads fail the gate. Keep the original workload and thresholds when investigating.
- A hard task crash or unavailable S3 can leave some evidence only in the ephemeral filesystem. Gateway rollback remains independent of evidence persistence.
