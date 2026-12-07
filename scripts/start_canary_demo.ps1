
# Launch the existing AWS-hosted canary controller.
. "$PSScriptRoot/demo_common.ps1"

Confirm-Demo 'Production canary (no injected faults)'

$preflight = $null
$run = $null

try {
    Write-Host "`nStarting cloud preflight..." -ForegroundColor Cyan

    $preflight = Start-DemoTask `
        $Controller `
        $ControllerSG `
        (New-ControllerOverride $Production '--preflight')

    $preflightResult = Wait-DemoTask $preflight -Minutes 5

    Assert-ControllerSuccess $preflightResult

    Write-Host "`nPreflight successful." -ForegroundColor Green

    Write-Host "`nLaunching automatic canary rollout..." `
        -ForegroundColor Cyan

    $run = Start-DemoTask `
        $Controller `
        $ControllerSG `
        (New-ControllerOverride $Production '')

    Write-Host "`nCanary controller launched successfully." `
        -ForegroundColor Green

    Write-Host "Task ARN: $run"

    Write-Host "`nThe experiment is executing on AWS."

    Write-Host "Monitor the rollout using ECS Logs and CloudWatch."

    Write-Host "Closing this launcher will not stop the cloud task."

    Write-Host "`nExpected stages: 0%, 10%, 25%, 50%, 100% v2."

    Write-Host "After completion, verify summary.json and final-status.json."
}
catch {
    Write-Host "`nLauncher error: $_" -ForegroundColor Red

    if ($run) {
        Write-Warning "Controller may still be active: $run"
        Write-Warning "Check ECS before launching another controller."
    }

    exit 1
}
