$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$TaskName = "AI Infrastructure Daily Collection V6.6"
$BatchPath = Join-Path $ProjectDir "run_robust_daily_pipeline.bat"

$Action = New-ScheduledTaskAction -Execute $BatchPath
$Trigger = New-ScheduledTaskTrigger -Daily -At 7:00AM
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 35)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Daily AI infrastructure collection. Weekly Monday report, monthly first-business-day review, immediate failure alerts." `
    -Force

Write-Host "Installed: $TaskName"
Write-Host "Daily collection: 7:00 AM"
Write-Host "Weekly email: Monday"
Write-Host "Monthly email: first business day"
