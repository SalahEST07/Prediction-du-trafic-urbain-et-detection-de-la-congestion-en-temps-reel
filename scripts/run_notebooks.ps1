# ---------------------------------------------------------------------------
# Execute les cinq carnets Jupyter du projet (sorties enregistrees dans le .ipynb)
#
#   powershell -ExecutionPolicy Bypass -File scripts/run_notebooks.ps1
#   powershell -ExecutionPolicy Bypass -File scripts/run_notebooks.ps1 -Only 03
#
# Prerequis : environnement G:\trafic-venv installe (scripts/setup.ps1).
# ---------------------------------------------------------------------------
param(
    [string]$Only = "",
    [int]$Timeout = 1200
)

$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_env.ps1"

$nbconvert = Join-Path (Split-Path -Parent $PythonExe) "jupyter-nbconvert.exe"
if (-not (Test-Path $nbconvert)) {
    throw "jupyter-nbconvert introuvable : pip install nbconvert nbformat ipykernel"
}

$notebooks = Get-ChildItem "notebooks\*.ipynb" | Sort-Object Name
if ($Only) {
    $notebooks = $notebooks | Where-Object { $_.Name -like "$Only*" }
}

$failures = 0
foreach ($nb in $notebooks) {
    Write-Host "==> Execution : $($nb.Name)" -ForegroundColor Cyan
    & $nbconvert --to notebook --execute --inplace $nb.FullName `
        --ExecutePreprocessor.timeout=$Timeout
    if ($LASTEXITCODE -ne 0) {
        Write-Host "    ECHEC : $($nb.Name)" -ForegroundColor Red
        $failures++
    } else {
        Write-Host "    OK    : $($nb.Name)" -ForegroundColor Green
    }
}

if ($failures -gt 0) {
    Write-Host "$failures carnet(s) en echec." -ForegroundColor Red
    exit 1
}
Write-Host "Tous les carnets ont ete executes." -ForegroundColor Green
