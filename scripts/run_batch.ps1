# Pipeline complet : donnees -> EDA -> modeles -> rapport.
#   powershell -ExecutionPolicy Bypass -File scripts/run_batch.ps1
# Arguments supplementaires transmis au pipeline :
#   ... run_batch.ps1 --skip-eda
. "$PSScriptRoot\_env.ps1"
& $PythonExe -m src.batch_job @args
exit $LASTEXITCODE
