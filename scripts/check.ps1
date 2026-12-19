# Runs lint, type check and tests. Usage: conda activate metron-csk-v2; .\scripts\check.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$Py = "python"
if ($env:CONDA_DEFAULT_ENV -ne "metron-csk-v2") {
    $envLine = conda env list | Select-String "\bmetron-csk-v2\b" | Select-Object -First 1
    if ($envLine -and ($envLine.Line -match "([A-Za-z]:\\.+?metron-csk-v2)\s*$")) {
        $Py = Join-Path $Matches[1].Trim() "python.exe"
    }
}

Write-Host "== ruff ($Py) ==" ; & $Py -m ruff check src tests packages
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "== mypy ($Py) ==" ; & $Py -m mypy
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "== pytest ($Py) ==" ; & $Py -m pytest -q
exit $LASTEXITCODE
