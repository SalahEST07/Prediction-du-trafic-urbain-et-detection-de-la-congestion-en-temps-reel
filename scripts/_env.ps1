# Environnement commun aux scripts PowerShell (a dot-sourcer).
#   . "$PSScriptRoot\_env.ps1"

$Root = Split-Path -Parent $PSScriptRoot

# L'environnement virtuel est place a la racine du disque, dans un chemin SANS
# espace : sous Windows, Spark lance ses workers Python avec une ligne de
# commande non protegee, et un chemin comme "G:\big data" casserait le worker.
$Drive = (Get-Item $Root).PSDrive.Name
$VenvDir = "$($Drive):\trafic-venv"
if (-not (Test-Path $VenvDir)) {
    $VenvDir = Join-Path $Root ".venv"   # repli (cf. src/config.py)
}
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    throw "Environnement virtuel introuvable : lancer d'abord scripts/setup.ps1"
}

# Repertoire temporaire sans espace sur le meme disque que le projet : le
# lanceur Spark sous Windows coupe les chemins contenant un espace.
$TmpDir = "$($Drive):\trafic-spark-tmp"
New-Item -ItemType Directory -Force $TmpDir | Out-Null
$env:TMP = $TmpDir
$env:TEMP = $TmpDir
$env:SPARK_TMP_DIR = $TmpDir

$env:PYTHONPATH = $Root
$env:PYTHONIOENCODING = "utf-8"
if ($PythonExe -notmatch '\s') { $env:PYSPARK_PYTHON = $PythonExe }

# JDK embarque (Temurin 21) : Spark 4 refuse Java 24+.
$Jdk = Get-ChildItem (Join-Path $Root "tools") -Directory -Filter "jdk*" -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($Jdk) {
    $env:JAVA_HOME = $Jdk.FullName
    $env:PATH = "$($Jdk.FullName)\bin;$env:PATH"
}

# Binaires Hadoop natifs Windows (ecriture des modeles, Parquet, checkpoints).
$HadoopHome = Join-Path $Root "tools\hadoop"
if (Test-Path (Join-Path $HadoopHome "bin\winutils.exe")) {
    $env:HADOOP_HOME = $HadoopHome
    $env:HADOOP_HOME_WARN_SUPPRESS = "1"
    $env:PATH = "$($HadoopHome)\bin;$env:PATH"
}

Set-Location $Root
