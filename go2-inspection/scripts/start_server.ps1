$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

$projectVenvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
$installerPath = Join-Path $projectRoot "scripts\install.py"
$env:YOLO_CONFIG_DIR = Join-Path $projectRoot "runtime_data"

if (-not (Test-Path -LiteralPath $projectVenvPython -PathType Leaf)) {
    throw "GPU environment not found. Run: py -3.12 scripts\install.py"
}

& $projectVenvPython -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "GO2 Inspection requires Python 3.12. Rebuild with: py -3.12 scripts\install.py --recreate-venv"
}

& $projectVenvPython $installerPath --verify
if ($LASTEXITCODE -ne 0) {
    throw "GPU environment verification failed. Repair it with: py -3.12 scripts\install.py"
}

$hostAddress = if ($env:GO2_HOST) { $env:GO2_HOST } else { "0.0.0.0" }
$port = if ($env:GO2_PORT) { $env:GO2_PORT } else { "8000" }

& $projectVenvPython -m uvicorn app.api:app --host $hostAddress --port $port
