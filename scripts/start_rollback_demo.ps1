# Fault injection applies only to a new isolated task, never to the production service.
. "$PSScriptRoot/demo_common.ps1"
Confirm-Demo 'Isolated fault rollback'
$gateway = $null
$preflight = $null
$run = $null
try {
    $fault = @{containerOverrides=@(@{name='v2';environment=@(@{name='CANARY_INJECT_FAULT';value='1'})})}
    $gateway = Start-DemoTask $Isolated $GatewaySG $fault
    $t = Wait-DemoTask $gateway -Healthy -Minutes 5
    $ip = @($t.attachments | ForEach-Object {$_.details} | Where-Object name -eq 'privateIPv4Address' | ForEach-Object {$_.value})
    if ($ip.Count -ne 1 -or $ip[0] -notmatch '^172\.31\.\d{1,3}\.\d{1,3}$') { throw 'Expected a single private gateway IP in the verified VPC.' }
    $url = "http://$($ip[0]):8000"
    Write-Host "Isolated gateway: $url"
    $preflight = Start-DemoTask $Controller $ControllerSG (New-ControllerOverride $url '--preflight' -Private)
    Assert-ControllerSuccess (Wait-DemoTask $preflight -Minutes 5)
    $run = Start-DemoTask $Controller $ControllerSG (New-ControllerOverride $url '--expect-fault-rollback' -Private)
    Assert-ControllerSuccess (Wait-DemoTask $run -Minutes 15)
    Write-Host 'Check summary.json for fault_rollback_verified and release HTTP 409; check fault-rollback.json for ten 503s and three correct v1 recoveries.'
} finally {
    foreach ($arn in @($run,$preflight,$gateway)) {
        if ($arn) { try { Stop-DemoTask $arn } catch { Write-Warning "Cleanup failed for $arn : $_" } }
    }
    try { Write-Host "Production health: $((Invoke-RestMethod "$Production/health" -TimeoutSec 20).status)" } catch { Write-Warning 'Production health check failed; inspect the service.' }
}
