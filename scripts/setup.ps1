# Installation de l'environnement du projet (Windows).
#   powershell -ExecutionPolicy Bypass -File scripts/setup.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# Chemins sans espace a la racine du disque (Spark / workers Python).
$Drive = (Get-Item $Root).PSDrive.Name
$TmpDir = "$($Drive):\trafic-spark-tmp"
$VenvDir = "$($Drive):\trafic-venv"
$PipCache = "$($Drive):\trafic-pip-cache"
New-Item -ItemType Directory -Force $TmpDir, $PipCache | Out-Null
$env:TMP = $TmpDir
$env:TEMP = $TmpDir

# Python 3.11 - 3.13 (PySpark ne fournit pas de wheel pour 3.14).
$BasePython = $null
foreach ($candidate in @("py -3.13", "py -3.12", "py -3.11", "python")) {
    try {
        $exe = Invoke-Expression "$candidate -c `"import sys; print(sys.executable)`""
        if ($LASTEXITCODE -eq 0 -and $exe) {
            $BasePython = $exe.Trim()
            break
        }
    } catch { }
}
if (-not $BasePython) {
    throw "Aucun Python 3.11-3.13 trouve. Installez Python 3.13 puis relancez."
}
Write-Host "Python de base : $BasePython"

if (-not (Test-Path $VenvDir)) {
    Write-Host "Creation de l'environnement virtuel $VenvDir ..."
    & $BasePython -m venv $VenvDir
}

$python = Join-Path $VenvDir "Scripts\python.exe"
& $python -m pip install --upgrade pip --cache-dir $PipCache
& $python -m pip install -r requirements.txt --cache-dir $PipCache
& $python -m pip install -r requirements-dev.txt --cache-dir $PipCache

# JDK 21 portable (le JDK systeme peut etre trop recent pour Spark 4).
$JdkDir = Join-Path $Root "tools\jdk-21"
if (-not (Test-Path (Join-Path $JdkDir "bin\java.exe"))) {
    Write-Host "Telechargement du JDK 21 (Temurin) ..."
    New-Item -ItemType Directory -Force (Join-Path $Root "tools") | Out-Null
    $zip = Join-Path $TmpDir "jdk21.zip"
    Invoke-WebRequest -UseBasicParsing -OutFile $zip `
        -Uri "https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jdk/hotspot/normal/eclipse?project=jdk"
    $extract = Join-Path $TmpDir "jdk21"
    Expand-Archive -Path $zip -DestinationPath $extract -Force
    $inner = Get-ChildItem $extract -Directory | Select-Object -First 1
    Move-Item $inner.FullName $JdkDir
    Remove-Item $zip -Force
}

# Binaires Hadoop natifs pour Windows (indispensables aux ecritures Spark).
$HadoopBin = Join-Path $Root "tools\hadoop\bin"
if (-not (Test-Path (Join-Path $HadoopBin "winutils.exe"))) {
    Write-Host "Telechargement de winutils.exe / hadoop.dll ..."
    New-Item -ItemType Directory -Force $HadoopBin | Out-Null
    $base = "https://github.com/cdarlint/winutils/raw/master/hadoop-3.3.6/bin"
    Invoke-WebRequest -UseBasicParsing -OutFile (Join-Path $HadoopBin "winutils.exe") -Uri "$base/winutils.exe"
    Invoke-WebRequest -UseBasicParsing -OutFile (Join-Path $HadoopBin "hadoop.dll") -Uri "$base/hadoop.dll"
}

$env:JAVA_HOME = $JdkDir
$env:PATH = "$JdkDir\bin;$HadoopBin;$env:PATH"
$env:HADOOP_HOME = Join-Path $Root "tools\hadoop"
& "$JdkDir\bin\java.exe" -version

Write-Host "Telechargement / verification du jeu de donnees ..."
& $python -m src.ingest

Write-Host ""
Write-Host "Installation terminee."
Write-Host "  Pipeline complet : powershell -ExecutionPolicy Bypass -File scripts/run_batch.ps1"
Write-Host "  Temps reel       : powershell -ExecutionPolicy Bypass -File scripts/run_streaming.ps1"
