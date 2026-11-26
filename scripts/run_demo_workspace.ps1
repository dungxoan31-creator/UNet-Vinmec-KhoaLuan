[CmdletBinding()]
param(
  [string]$TemporaryRoot = [System.IO.Path]::GetTempPath(),
  [ValidateRange(1, 65535)]
  [int]$Port = 8000,
  [string]$PythonPath = $env:PYTHON,
  [switch]$PreflightOnly
)

$environmentNames = @(
  "PYTHONPATH",
  "APP_SYNTHETIC_DEMO_MODE",
  "APP_DATA_DIR",
  "APP_DB_PATH",
  "DATABASE_URL",
  "APP_SYNTHETIC_DEMO_FIXTURE_DIR",
  "APP_PATIENT_PID_HMAC_SECRET",
  "APP_JWT_SECRET",
  "APP_ADMIN_EMAIL",
  "APP_CORS_ORIGINS",
  "HOST",
  "APP_DEMO_PROJECT_ROOT",
  "APP_DEMO_SEED_DIR",
  "APP_DEMO_PORT",
  "APP_DEMO_PREFLIGHT_ONLY"
)
$originalEnvironment = @{}
foreach ($name in $environmentNames) {
  $value = [System.Environment]::GetEnvironmentVariable($name, "Process")
  $originalEnvironment[$name] = [pscustomobject]@{
    IsSet = ($null -ne $value)
    Value = $value
  }
}
$originalLocation = Get-Location
$originalErrorActionPreference = $ErrorActionPreference
$runRoot = $null
$validatedTemporaryRoot = $null
$runRootPrefix = $null
$python = $null

function Resolve-PhysicalPath {
  param(
    [Parameter(Mandatory = $true)]
    [string]$Path,
    [Parameter(Mandatory = $true)]
    [string]$PythonExecutable
  )

  $resolvedOutput = & $PythonExecutable -B -c 'import pathlib, sys; print(pathlib.Path(sys.argv[1]).resolve(strict=False))' $Path
  if ($LASTEXITCODE -ne 0) {
    throw "Could not resolve a launcher path safely."
  }
  $resolvedText = ($resolvedOutput | Out-String).Trim()
  if (-not $resolvedText) {
    throw "Path resolution returned an empty path."
  }
  $fullPath = [System.IO.Path]::GetFullPath($resolvedText)
  $trimmedPath = $fullPath.TrimEnd([char[]]@('\', '/'))
  $rootPath = [System.IO.Path]::GetPathRoot($fullPath)
  if ($trimmedPath -eq $rootPath.TrimEnd([char[]]@('\', '/'))) {
    return $rootPath
  }
  return $trimmedPath
}

try {
  $ErrorActionPreference = "Stop"
  $projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
  if (-not $PythonPath) {
    $PythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
  }
  if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Python executable not found: $PythonPath"
  }
  $python = (Resolve-Path -LiteralPath $PythonPath).Path

  # Path.resolve(strict=False) canonicalizes existing symlink/junction parents
  # while also resolving a not-yet-created leaf. Validate before New-Item.
  $systemTemp = Resolve-PhysicalPath ([System.IO.Path]::GetTempPath()) $python
  $requestedTempRoot = Resolve-PhysicalPath $TemporaryRoot $python
  $systemTempPrefix = $systemTemp.TrimEnd([char[]]@('\', '/')) + [System.IO.Path]::DirectorySeparatorChar
  if (
    $requestedTempRoot -ne $systemTemp -and
    -not $requestedTempRoot.StartsWith($systemTempPrefix, [System.StringComparison]::OrdinalIgnoreCase)
  ) {
    throw "TemporaryRoot must be inside the operating-system temporary directory."
  }
  $validatedTemporaryRoot = $requestedTempRoot

  $runRoot = Join-Path $validatedTemporaryRoot ("demo-workspace-" + [guid]::NewGuid().ToString("N"))
  $resolvedRunRoot = Resolve-PhysicalPath $runRoot $python
  $runRootPrefix = $validatedTemporaryRoot.TrimEnd([char[]]@('\', '/')) + [System.IO.Path]::DirectorySeparatorChar
  if (-not $resolvedRunRoot.StartsWith($runRootPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Temporary demo directory escaped TemporaryRoot."
  }

  $seedScript = Join-Path $projectRoot "scripts\seed_demo_workspace.py"
  $fixtureDir = Join-Path $projectRoot "artifacts\synthetic_fixtures"
  if (-not (Test-Path -LiteralPath $fixtureDir -PathType Container)) {
    throw "Verified synthetic demo fixtures are missing: $fixtureDir"
  }

  if (Test-Path -LiteralPath $runRoot) {
    throw "Unique temporary demo directory already exists."
  }
  New-Item -ItemType Directory -Path $runRoot -Force | Out-Null
  $resolvedRunRoot = Resolve-PhysicalPath $runRoot $python
  if (
    $resolvedRunRoot -eq $validatedTemporaryRoot -or
    -not $resolvedRunRoot.StartsWith($runRootPrefix, [System.StringComparison]::OrdinalIgnoreCase)
  ) {
    throw "Created temporary demo directory escaped TemporaryRoot."
  }
  $runRoot = $resolvedRunRoot
  $seedData = Join-Path $runRoot "seed"
  $runtimeData = Join-Path $runRoot "runtime"

  New-Item -ItemType Directory -Path $seedData | Out-Null
  New-Item -ItemType Directory -Path $runtimeData | Out-Null

  $env:PYTHONPATH = $projectRoot
  $env:APP_SYNTHETIC_DEMO_MODE = "1"
  $env:APP_DATA_DIR = $seedData
  $env:APP_DB_PATH = Join-Path $seedData "ovarian_ai.db"
  $env:DATABASE_URL = ""
  if ([string]::IsNullOrWhiteSpace($env:APP_ADMIN_EMAIL)) {
    $env:APP_ADMIN_EMAIL = "manual-demo-admin@example.test"
  }

  & $python -B $seedScript --data-dir $seedData | Out-Null
  if ($LASTEXITCODE -ne 0) {
    throw "Synthetic demo workspace seeding failed (exit $LASTEXITCODE)."
  }

  $pidSecretPath = Join-Path $seedData ".patient_pid_hmac_secret"
  $jwtSecretPath = Join-Path $seedData ".app_jwt_secret"
  $seedDatabase = Join-Path $seedData "ovarian_ai.db"
  if (-not (Test-Path -LiteralPath $seedDatabase -PathType Leaf)) {
    throw "Synthetic demo workspace database was not created."
  }
  if (-not (Test-Path -LiteralPath $pidSecretPath -PathType Leaf) -or -not (Test-Path -LiteralPath $jwtSecretPath -PathType Leaf)) {
    throw "Synthetic demo workspace credentials were not created."
  }

  $env:APP_DATA_DIR = $runtimeData
  $env:APP_DB_PATH = Join-Path $runtimeData "ovarian_ai.db"
  $env:APP_SYNTHETIC_DEMO_MODE = "1"
  $env:APP_SYNTHETIC_DEMO_FIXTURE_DIR = $fixtureDir
  $env:APP_PATIENT_PID_HMAC_SECRET = (Get-Content -LiteralPath $pidSecretPath -Raw).Trim()
  $env:APP_JWT_SECRET = (Get-Content -LiteralPath $jwtSecretPath -Raw).Trim()
  $env:APP_CORS_ORIGINS = ""
  $env:DATABASE_URL = ""
  $env:HOST = "127.0.0.1"
  $env:APP_DEMO_PROJECT_ROOT = $projectRoot
  $env:APP_DEMO_SEED_DIR = $seedData
  $env:APP_DEMO_PORT = [string]$Port
  $env:APP_DEMO_PREFLIGHT_ONLY = if ($PreflightOnly) { "1" } else { "0" }

  $bootstrapPath = Join-Path $runRoot "start_demo_workspace.py"
  $bootstrap = @'
import json
import os
import shutil
import sys
from pathlib import Path

project_root = Path(os.environ["APP_DEMO_PROJECT_ROOT"])
sys.path.insert(0, str(project_root))
runtime_dir = Path(os.environ["APP_DATA_DIR"]).resolve()
seed_dir = Path(os.environ["APP_DEMO_SEED_DIR"]).resolve()

# Validate and lock the empty runtime before placing the synthetic seed database in it.
from backend.app import config as app_config

if not app_config.SYNTHETIC_DEMO_MODE or not app_config.SYNTHETIC_DEMO_ALLOWED_UPLOAD_SHA256:
    raise RuntimeError("Synthetic demo mode did not validate its allowlisted fixtures.")

seed_database = seed_dir / "ovarian_ai.db"
runtime_database = Path(os.environ["APP_DB_PATH"]).resolve()
if not seed_database.is_file():
    raise RuntimeError("Synthetic demo seed database is missing.")
# Seeded image paths point into the staging tree, which stays isolated until the server stops.
shutil.copy2(seed_database, runtime_database)
for secret_name in (".patient_pid_hmac_secret", ".app_jwt_secret"):
    source = seed_dir / secret_name
    if not source.is_file():
        raise RuntimeError("Synthetic demo seed credentials are missing.")
    shutil.copy2(source, runtime_dir / secret_name)

if os.environ.get("APP_DEMO_PREFLIGHT_ONLY") == "1":
    print("WR013_PREFLIGHT:" + json.dumps({
        "synthetic_demo_mode": app_config.SYNTHETIC_DEMO_MODE,
        "uploads_restricted": bool(app_config.SYNTHETIC_DEMO_ALLOWED_UPLOAD_SHA256),
        "database_exists": runtime_database.is_file(),
        "sandbox_lock_exists": (runtime_dir / ".synthetic-demo.lock").is_file(),
        "runtime_path": str(runtime_dir),
    }))
    raise SystemExit(0)

import uvicorn
from backend.app.main import app

uvicorn.run(app, host="127.0.0.1", port=int(os.environ["APP_DEMO_PORT"]))
'@
  Set-Content -LiteralPath $bootstrapPath -Value $bootstrap -Encoding UTF8

  Set-Location $projectRoot
  & $python -B $bootstrapPath
  if ($LASTEXITCODE -ne 0) {
    throw "Synthetic demo workspace server exited with code $LASTEXITCODE."
  }
}
finally {
  try {
    if ($runRoot -and (Test-Path -LiteralPath $runRoot)) {
      $cleanupTarget = Resolve-PhysicalPath $runRoot $python
      if (
        $cleanupTarget -eq $validatedTemporaryRoot -or
        -not $cleanupTarget.StartsWith($runRootPrefix, [System.StringComparison]::OrdinalIgnoreCase)
      ) {
        throw "Refusing to remove a temporary demo path outside TemporaryRoot."
      }
      Remove-Item -LiteralPath $cleanupTarget -Recurse -Force
    }
  }
  finally {
    $restoreFailures = [System.Collections.Generic.List[string]]::new()
    foreach ($name in $environmentNames) {
      try {
        $saved = $originalEnvironment[$name]
        if ($saved.IsSet) {
          [System.Environment]::SetEnvironmentVariable($name, [string]$saved.Value, "Process")
        }
        else {
          [System.Environment]::SetEnvironmentVariable($name, $null, "Process")
        }
      }
      catch {
        $restoreFailures.Add("environment variable $name")
      }
    }
    try {
      Set-Location -LiteralPath $originalLocation.Path
    }
    catch {
      $restoreFailures.Add("current directory")
    }
    $ErrorActionPreference = $originalErrorActionPreference
    if ($restoreFailures.Count -gt 0) {
      throw ("Could not restore launcher state: " + ($restoreFailures -join ", "))
    }
  }
}
