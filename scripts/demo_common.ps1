# Shared helpers for Windows PowerShell 5.1+; no AWS credentials stored here.
$ErrorActionPreference = 'Stop'
$Region = 'ca-central-1'
$Cluster = 'default'
$Controller = 'cloud-course-planner-canary-controller:2'
$Isolated = 'cloud-course-planner-canary-isolated:2'
$Production = 'https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws'
$Subnet = 'subnet-0658c05206d4b0804'
$ControllerSG = 'sg-01771da0336fb6673'
$GatewaySG = 'sg-0a9b8664a47427c86'
function Invoke-AwsJson {
    param([string[]]$Arguments)
    $raw = & aws @Arguments --region $Region --output json --no-cli-pager
    if ($LASTEXITCODE -ne 0) { throw "AWS CLI failed: $($Arguments[0..1] -join ' ')" }
    return ($raw | Out-String | ConvertFrom-Json)
}
function Confirm-Demo {
    param([string]$Mode)
    $identity = Invoke-AwsJson @('sts','get-caller-identity')
    if ($identity.Account -ne '657749620689') { throw 'Wrong AWS account.' }
    $health = Invoke-RestMethod "$Production/health" -TimeoutSec 20
    if ($health.status -ne 'healthy') { throw 'Production is not healthy.' }
    Write-Host "Mode: $Mode. AWS account and production health verified."
    Write-Host 'Review AWS Budgets first. New tasks incur charges. Ensure no other demo controller is active.'
    if ((Read-Host 'Type RUN to confirm the budget review and launch') -cne 'RUN') { throw 'Launch cancelled.' }
}
function Start-DemoTask {
    param([string]$Definition,[string]$SecurityGroup,[hashtable]$Override)
    $network = @{awsvpcConfiguration=@{subnets=@($Subnet);securityGroups=@($SecurityGroup);assignPublicIp='ENABLED'}}
    $payload = @{cluster=$Cluster;taskDefinition=$Definition;launchType='FARGATE';platformVersion='LATEST';count=1;enableECSManagedTags=$true;propagateTags='TASK_DEFINITION';networkConfiguration=$network;overrides=$Override}
    $tmp = [IO.Path]::GetTempFileName()
    try {
        $payload | ConvertTo-Json -Depth 12 -Compress | Set-Content -LiteralPath $tmp -Encoding ascii
        $r = Invoke-AwsJson @('ecs','run-task','--cli-input-json',"file://$tmp")
        if (@($r.failures).Count -gt 0 -or @($r.tasks).Count -ne 1 -or !$r.tasks[0].taskArn) { throw "ECS task launch failed: $($r.failures | ConvertTo-Json -Compress)" }
        $arn = $r.tasks[0].taskArn
        Write-Host "Launched: $arn"
        Write-Host "Logs: https://ca-central-1.console.aws.amazon.com/ecs/v2/clusters/default/tasks/$($arn.Split('/')[-1])/logs?region=ca-central-1"
        return $arn
    } finally { Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }
}
function Get-DemoTask {
    param([string]$Arn)
    $r = Invoke-AwsJson @('ecs','describe-tasks','--cluster',$Cluster,'--tasks',$Arn)
    if (@($r.failures).Count -gt 0 -or !$r.tasks[0]) { throw "Cannot describe $Arn" }
    return $r.tasks[0]
}
function Wait-DemoTask {
    param([string]$Arn,[switch]$Healthy,[int]$Minutes=25)
    $deadline = (Get-Date).AddMinutes($Minutes)
    do {
        $t = Get-DemoTask $Arn
        if ($Healthy) {
            if ($t.lastStatus -eq 'STOPPED' -or $t.healthStatus -eq 'UNHEALTHY') { throw 'Isolated gateway failed health check.' }
            if ($t.lastStatus -eq 'RUNNING' -and $t.healthStatus -eq 'HEALTHY') { return $t }
        } elseif ($t.lastStatus -eq 'STOPPED') { return $t }
        Start-Sleep -Seconds 5
    } while ((Get-Date) -lt $deadline)
    throw "Timed out waiting for $Arn"
}
function Assert-ControllerSuccess {
    param($Task)
    $c = @($Task.containers | Where-Object name -eq 'controller')
    if ($c.Count -ne 1 -or $null -eq $c[0].exitCode -or $c[0].exitCode -ne 0) { throw "Controller failed: $($Task.stoppedReason)" }
    Write-Host 'Controller stopped with exit code 0. Verify its S3 summary for the experiment outcome.'
}
function Stop-DemoTask {
    param([string]$Arn)
    if (!$Arn) { return }
    $t = Get-DemoTask $Arn
    if ($t.lastStatus -ne 'STOPPED') {
        $null = Invoke-AwsJson @('ecs','stop-task','--cluster',$Cluster,'--task',$Arn,'--reason','CourseCloud demo cleanup')
        $null = Wait-DemoTask $Arn -Minutes 5
    }
    Write-Host "Stopped: $Arn"
}
function New-ControllerOverride {
    param([string]$Url,[string]$Mode,[switch]$Private)
    $cmd = @('python','scripts/run_canary_experiment.py')
    if ($Mode) { $cmd += $Mode }
    $envs = @(@{name='CANARY_BASE_URL';value=$Url},@{name='CANARY_NON_INTERACTIVE';value='1'},@{name='CANARY_ISOLATED_DEMO';value=$(if ($Private) {'1'} else {'0'})})
    return @{containerOverrides=@(@{name='controller';command=$cmd;environment=$envs})}
}
