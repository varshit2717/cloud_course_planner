[CmdletBinding()]
param(
    [string]$Region = 'ca-central-1',
    [string]$Cluster = 'default',
    [string]$Service = 'cloud-course-planner',
    [string]$Recovery = 'cloud-course-planner-canary:9',
    [string]$Bucket = 'cloud-course-planner-evidence-657749620689',
    [string]$LogGroup = '/aws/ecs/default/cloud-course-planner-5700',
    [ValidateSet('ENABLED', 'DISABLED')]
    [string]$AssignPublicIp
)

$ErrorActionPreference = 'Stop'
function Read-Aws {
    param([string[]]$Arguments)
    $AwsOutput = & aws @Arguments --region $Region --no-cli-pager --output json
    if ($LASTEXITCODE -ne 0) { throw "AWS read failed for $($Arguments[0..1] -join ' ')" }
    $AwsOutput | ConvertFrom-Json
}

$Caller = Read-Aws @('sts', 'get-caller-identity')
if ($Caller.Account -ne '657749620689') { throw 'Select the project AWS account before proceeding' }

$ServiceResult = Read-Aws @('ecs', 'describe-services', '--cluster', $Cluster, '--services', $Service)
$App = $ServiceResult.services[0]
if (!$App -or $App.status -ne 'ACTIVE') { throw 'ECS service is missing or inactive' }
$Express = Read-Aws @('ecs', 'describe-express-gateway-service', '--service-arn', $App.serviceArn, '--query',
    'service.{status:status,currentDeployment:currentDeployment,revisions:activeConfigurations[].{task:taskDefinitionArn,scaling:scalingTarget,ingress:ingressPaths,network:networkConfiguration}}')
$Primary = @($App.deployments | Where-Object status -eq 'PRIMARY')
if ($Primary.Count -ne 1) { throw 'Expected exactly one primary ECS deployment' }
$CurrentTask = $Primary[0].taskDefinition
$Revision = @($Express.revisions | Where-Object task -eq $CurrentTask)
if ($Revision.Count -ne 1) { throw 'Could not identify the current Express revision' }
$RecoveryTask = Read-Aws @('ecs', 'describe-task-definition', '--task-definition', $Recovery, '--query',
    'taskDefinition.{status:status,arn:taskDefinitionArn,executionRole:executionRoleArn,taskRole:taskRoleArn,containers:containerDefinitions[].{name:name,logOptions:logConfiguration.options,secretRefs:secrets[].{name:name,reference:valueFrom}}}')
if ($RecoveryTask.status -ne 'ACTIVE') { throw 'Recovery task definition is not ACTIVE' }
$Gateway = $RecoveryTask.containers | Where-Object name -eq 'Main'
$Secret = $Gateway.secretRefs | Where-Object name -eq 'CANARY_ADMIN_TOKEN'
if (!$Secret -or $Gateway.logOptions.'awslogs-group' -ne $LogGroup) { throw 'Recovery task is missing the expected secret reference or log group' }

$Controller = Read-Aws @('iam', 'get-role', '--role-name', 'CloudCoursePlanner-CanaryControllerRole')
$Access = Read-Aws @('iam', 'get-role-policy', '--role-name', 'CloudCoursePlanner-CanaryControllerRole', '--policy-name', 'CanaryControllerAccess')
$Attached = Read-Aws @('iam', 'list-attached-role-policies', '--role-name', 'CloudCoursePlanner-CanaryControllerRole')
$Inline = Read-Aws @('iam', 'list-role-policies', '--role-name', 'CloudCoursePlanner-CanaryControllerRole')
$PassRole = Read-Aws @('iam', 'get-policy', '--policy-arn', "arn:aws:iam::$($Caller.Account):policy/CloudCoursePlanner-CanaryPassRole")
$PassRoleVersion = Read-Aws @('iam', 'get-policy-version', '--policy-arn', $PassRole.Policy.Arn, '--version-id', $PassRole.Policy.DefaultVersionId)
$Repository = Read-Aws @('ecr', 'describe-repositories', '--repository-names', 'cloud-course-planner')
$Log = Read-Aws @('logs', 'describe-log-groups', '--log-group-name-prefix', $LogGroup)
if ($LogGroup -notin $Log.logGroups.logGroupName) { throw 'CloudWatch log group was not found' }
$Block = (Read-Aws @('s3api', 'get-public-access-block', '--bucket', $Bucket)).PublicAccessBlockConfiguration
if (!$Block.BlockPublicAcls -or !$Block.IgnorePublicAcls -or !$Block.BlockPublicPolicy -or !$Block.RestrictPublicBuckets) {
    throw 'The evidence bucket is missing public access blocks'
}
$Sse = Read-Aws @('s3api', 'get-bucket-encryption', '--bucket', $Bucket)
if ('AES256' -notin $Sse.ServerSideEncryptionConfiguration.Rules.ApplyServerSideEncryptionByDefault.SSEAlgorithm) {
    throw 'The evidence bucket does not default to AES256'
}
$Scaling = Read-Aws @('application-autoscaling', 'describe-scalable-targets', '--service-namespace', 'ecs', '--resource-ids', "service/$Cluster/$Service")
$Network = $Revision[0].network
$Subnets = Read-Aws (@('ec2', 'describe-subnets', '--subnet-ids') + @($Network.subnets))
$Groups = Read-Aws (@('ec2', 'describe-security-groups', '--group-ids') + @($Network.securityGroups))
$VpcId = $Subnets.Subnets[0].VpcId
$LoadBalancers = Read-Aws @('elbv2', 'describe-load-balancers')
$Targets = foreach ($LoadBalancer in $LoadBalancers.LoadBalancers | Where-Object VpcId -eq $VpcId) {
    $TargetGroups = Read-Aws @('elbv2', 'describe-target-groups', '--load-balancer-arn', $LoadBalancer.LoadBalancerArn)
    foreach ($TargetGroup in $TargetGroups.TargetGroups) {
        $Health = Read-Aws @('elbv2', 'describe-target-health', '--target-group-arn', $TargetGroup.TargetGroupArn)
        [ordered]@{ TargetGroupArn = $TargetGroup.TargetGroupArn; Health = $Health.TargetHealthDescriptions }
    }
}
$TaskList = Read-Aws @('ecs', 'list-tasks', '--cluster', $Cluster, '--service-name', $Service)
$RunningTasks = if ($TaskList.taskArns.Count) {
    $TaskDetails = Read-Aws (@('ecs', 'describe-tasks', '--cluster', $Cluster, '--query',
        'tasks[].{arn:taskArn,task:taskDefinitionArn,health:healthStatus,attachments:attachments[].details}', '--tasks') + @($TaskList.taskArns))
    foreach ($Task in $TaskDetails) {
        [ordered]@{
            Arn = $Task.arn; TaskDefinition = $Task.task; Health = $Task.health
            PrivateIp = ($Task.attachments | ForEach-Object { $_ } | Where-Object name -eq 'privateIPv4Address').value
        }
    }
}
$ControllerNetwork = if ($AssignPublicIp) {
    @{ awsvpcConfiguration = @{
        subnets = @($Network.subnets)
        securityGroups = @($Network.securityGroups)
        assignPublicIp = $AssignPublicIp
    } }
}

[ordered]@{
    Account = $Caller.Account
    ServiceArn = $App.serviceArn
    TaskDefinition = $CurrentTask
    Counts = @{ Desired = $App.desiredCount; Running = $App.runningCount; Pending = $App.pendingCount }
    Deployments = @($App.deployments | Select-Object status, rolloutState, taskDefinition, runningCount)
    ExpressRevisions = $Express.revisions
    Recovery = $RecoveryTask
    Repository = $Repository.repositories[0] | Select-Object repositoryUri, imageTagMutability
    ExpressNetwork = $Network
    Network = $ControllerNetwork
    RunningTasks = @($RunningTasks)
    Vpc = $Subnets.Subnets | Select-Object SubnetId, VpcId, AvailabilityZone, MapPublicIpOnLaunch
    SecurityGroups = $Groups.SecurityGroups | Select-Object GroupId, VpcId, IpPermissions, IpPermissionsEgress
    TargetHealth = $Targets
    Scaling = $Scaling.ScalableTargets | Select-Object MinCapacity, MaxCapacity, SuspendedState
    ControllerTrust = $Controller.Role.AssumeRolePolicyDocument
    ControllerPolicy = $Access.PolicyDocument
    ControllerAttachedPolicies = $Attached.AttachedPolicies
    ControllerInlinePolicies = $Inline.PolicyNames
    PassRolePolicy = $PassRoleVersion.PolicyVersion.Document
    LogGroup = $LogGroup
    EvidenceBucket = $Bucket
    BucketPublicAccessBlock = $Block
    BucketEncryption = $Sse.ServerSideEncryptionConfiguration
} | ConvertTo-Json -Depth 30
