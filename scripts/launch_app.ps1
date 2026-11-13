# Launch script for Ovarian Ultrasound AI System
$ErrorActionPreference = "SilentlyContinue"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $projectRoot

function Test-PortListening([string]$hostAddress, [int]$portNumber) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect($hostAddress, $portNumber, $null, $null)
        $success = $iar.AsyncWaitHandle.WaitOne(400, $false)
        if ($success) {
            $client.EndConnect($iar)
            $client.Close()
            return $true
        }
        $client.Close()
        return $false
    } catch {
        return $false
    }
}

$isListening = Test-PortListening "127.0.0.1" 8000

if (-not $isListening) {
    $runner = Join-Path $projectRoot "scripts\run_demo_workspace.ps1"
    Start-Process powershell.exe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$runner`"" -WindowStyle Minimized

    $attempts = 0
    while (-not (Test-PortListening "127.0.0.1" 8000) -and $attempts -lt 40) {
        Start-Sleep -Milliseconds 500
        $attempts++
    }
}

# Open the workstation in the user's default browser
Start-Process "http://127.0.0.1:8000"
