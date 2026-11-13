$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$runner = Join-Path $projectRoot "scripts\run_demo_workspace.ps1"
$stdoutLog = Join-Path $projectRoot "scripts\runner_stdout.log"
$stderrLog = Join-Path $projectRoot "scripts\runner_stderr.log"

$proc = Start-Process powershell.exe -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $runner) -WorkingDirectory $projectRoot -PassThru -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog

Write-Host "Started process ID:" $proc.Id
Start-Sleep -Seconds 4
Write-Host "Process HasExited:" $proc.HasExited
if (Test-Path $stdoutLog) {
    Write-Host "--- STDOUT ---"
    Get-Content $stdoutLog
}
if (Test-Path $stderrLog) {
    Write-Host "--- STDERR ---"
    Get-Content $stderrLog
}
