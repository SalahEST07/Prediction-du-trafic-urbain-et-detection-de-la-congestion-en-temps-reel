# Demonstration du traitement en continu.
#   powershell -ExecutionPolicy Bypass -File scripts/run_streaming.ps1
# Le job lance lui-meme le simulateur de flux et s'arrete apres 3 minutes.
param(
    [int]$Duration = 180,
    [switch]$Parquet
)
. "$PSScriptRoot\_env.ps1"

$extra = @()
if ($Parquet) { $extra += "--parquet" }
& $PythonExe -m src.streaming.streaming_job --simulate --duration $Duration @extra
exit $LASTEXITCODE
