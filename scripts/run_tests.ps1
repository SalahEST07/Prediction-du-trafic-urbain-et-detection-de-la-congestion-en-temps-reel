# Tests unitaires des transformations (Spark local).
. "$PSScriptRoot\_env.ps1"
& $PythonExe -m pytest tests -q
exit $LASTEXITCODE
