"""Configuration centrale du projet.

Le projet etudie le volume de trafic horaire de l'autoroute I-94 (Metro Interstate
Traffic Volume, UCI #492) et poursuit deux objectifs :

1. predire le volume de trafic a partir du calendrier et de la meteo ;
2. detecter / categoriser le niveau de congestion (batch) et le suivre en continu
   (Structured Streaming).

Toutes les constantes partagees entre l'analyse exploratoire, l'entrainement et
le traitement en continu sont definies ici, afin que les features utilisees au
temps reel soient exactement celles vues pendant l'apprentissage.
"""

from __future__ import annotations

import glob
import logging
import os
import sys
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)

# --------------------------------------------------------------------------- #
# Chemins
# --------------------------------------------------------------------------- #
PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
STREAM_INPUT_DIR = DATA_DIR / "stream_input"
STREAM_OUTPUT_DIR = DATA_DIR / "stream_output"

REPORTS_DIR = PROJECT_ROOT / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"

ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
MODELS_DIR = ARTIFACTS_DIR / "models"
CHECKPOINTS_DIR = ARTIFACTS_DIR / "checkpoints"
WAREHOUSE_DIR = ARTIFACTS_DIR / "warehouse"

#: Repertoire temporaire Spark / JVM. Il doit etre sur le meme disque que le
#: projet mais SANS espace dans le chemin : le lanceur Spark sous Windows
#: coupe les chemins contenant un espace.
SPARK_TMP_DIR = Path(
    os.environ.get("SPARK_TMP_DIR", str(PROJECT_ROOT.parent / "trafic-spark-tmp"))
)

#: JDK embarque (Temurin 21) : Spark 4 ne demarre pas sur Java 24+.
TOOLS_DIR = PROJECT_ROOT / "tools"

RAW_CSV = RAW_DIR / "Metro_Interstate_Traffic_Volume.csv"
RAW_ZIP = RAW_DIR / "metro_interstate_traffic_volume.zip"

#: CSV eventuellement fourni a la racine du projet (jeu UCI brut) : s'il est
#: present, il est prefere au telechargement de l'archive.
PROVIDED_CSV = PROJECT_ROOT / "Metro_Interstate_Traffic_Volume.csv"

#: Jeu de donnees officiel (UCI Machine Learning Repository, identifiant 492).
DATASET_ID = 492
DATASET_URL = (
    "https://archive.ics.uci.edu/static/public/492/"
    "metro+interstate+traffic+volume.zip"
)

# --------------------------------------------------------------------------- #
# Colonnes du jeu de donnees
# --------------------------------------------------------------------------- #
TIMESTAMP_COL = "date_time"
TARGET_COL = "traffic_volume"
HOLIDAY_COL = "holiday"
CATEGORICAL_COL = "weather_main"

#: Schema des fichiers bruts (CSV historique et flux JSON temps reel).
RAW_SCHEMA = StructType(
    [
        StructField("holiday", StringType(), True),
        StructField("temp", DoubleType(), True),  # Kelvin
        StructField("rain_1h", DoubleType(), True),  # mm sur l'heure
        StructField("snow_1h", DoubleType(), True),  # mm sur l'heure
        StructField("clouds_all", IntegerType(), True),  # % de couverture
        StructField("weather_main", StringType(), True),
        StructField("weather_description", StringType(), True),
        StructField(TIMESTAMP_COL, StringType(), True),
        StructField(TARGET_COL, IntegerType(), True),
    ]
)

#: Le flux temps reel transporte la meteo et le calendrier, ainsi que le volume
#: mesure lorsqu'il est disponible (verite terrain utilisee pour le suivi de
#: l'erreur, jamais comme variable d'entree du modele).
STREAM_SCHEMA = RAW_SCHEMA

# --------------------------------------------------------------------------- #
# Nettoyage / metier
# --------------------------------------------------------------------------- #
#: Seuil physique au-dela duquel une hauteur de pluie horaire est aberrante.
RAIN_CLIP_MM = 60.0
#: Temperature de repli (15 C) si la mesure Kelvin est invalide.
TEMP_FALLBACK_C = 15.0
#: Temperature Kelvin minimale plausible (0 K = 10 valeurs corrompues du jeu).
TEMP_MIN_KELVIN = 200.0

#: Date de coupure pour la validation temporelle (train avant / test apres).
CUTOFF_DATE = "2017-07-01"

#: Quantiles definissant les trois niveaux de congestion.
CONGESTION_QUANTILES = (0.50, 0.85)
CONGESTION_LABELS = {
    0: "Fluide",
    1: "Dense",
    2: "Congestionné",
}
CONGESTION_ORDER = ["Fluide", "Dense", "Congestionné"]

# --------------------------------------------------------------------------- #
# Variables explicatives
# --------------------------------------------------------------------------- #
#: Variables disponibles au moment de la prediction (calendrier + meteo).
#: Ce sont les seules utilisables en temps reel sans attendre d'historique.
NUMERIC_FEATURES = [
    "temp_c",
    "rain_1h",
    "snow_1h",
    "clouds_all",
    "hour",
    "month",
    "is_weekend",
    "is_rush_hour",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "is_raining",
    "is_snowing",
    "bad_weather",
    "is_holiday",
]

CATEGORICAL_FEATURES = [CATEGORICAL_COL]

#: Variables historiques (retards) : uniquement exploitables en batch, car
#: elles necessitent l'etat des observations precedentes.
HISTORY_FEATURES = NUMERIC_FEATURES + [
    "volume_lag_1h",
    "volume_lag_24h",
    "volume_lag_168h",
    "volume_roll_24h",
]

#: Nombre minimum d'observations pour un entrainement credible.
MIN_ROWS = 1000

# --------------------------------------------------------------------------- #
# Fichiers generes
# --------------------------------------------------------------------------- #
EDA_SUMMARY_JSON = REPORTS_DIR / "eda_summary.json"
REGRESSION_METRICS_JSON = REPORTS_DIR / "metrics_regression.json"
CONGESTION_METRICS_JSON = REPORTS_DIR / "metrics_congestion.json"
THRESHOLDS_JSON = REPORTS_DIR / "congestion_thresholds.json"
DATA_QUALITY_JSON = REPORTS_DIR / "data_quality.json"

VOLUME_MODEL_DIR = MODELS_DIR / "volume_pipeline"
CONGESTION_MODEL_DIR = MODELS_DIR / "congestion_pipeline"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def ensure_dirs() -> None:
    """Cree l'arborescence de travail si elle n'existe pas."""
    for directory in (
        RAW_DIR,
        PROCESSED_DIR,
        STREAM_INPUT_DIR,
        STREAM_OUTPUT_DIR,
        REPORTS_DIR,
        FIGURES_DIR,
        MODELS_DIR,
        CHECKPOINTS_DIR,
        WAREHOUSE_DIR,
        SPARK_TMP_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)


def configure_console() -> None:
    """Force une sortie UTF-8 pour les accents dans la console Windows."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover - console exotique
            pass


def find_local_jdk() -> Path | None:
    """Renvoie le chemin du JDK embarque dans ``tools/`` s'il existe."""
    if not TOOLS_DIR.exists():
        return None
    for candidate in sorted(glob.glob(str(TOOLS_DIR / "jdk*"))):
        if (Path(candidate) / "bin" / "java.exe").exists():
            return Path(candidate)
        if (Path(candidate) / "bin" / "java").exists():
            return Path(candidate)
    return None


def worker_python() -> str:
    """Interpreteur utilise par les workers Python de Spark.

    Sous Windows, Spark lance le worker avec une ligne de commande qui ne
    protege pas les espaces : un chemin comme ``G:\\big data`` est coupe et le
    worker ne demarre jamais ("Python worker failed to connect back"). On
    cherche donc un interpreteur equivalent dont le chemin ne contient pas
    d'espace : chemin resolu du venv courant, puis Python de base.
    """
    executable = sys.executable
    if os.name != "nt" or " " not in executable:
        return executable

    candidates = [
        os.environ.get("TRAFIC_WORKER_PYTHON", ""),
        str(Path(executable).resolve()),
        str(Path(sys.base_prefix) / "python.exe"),
    ]
    for candidate in candidates:
        if candidate and " " not in candidate and Path(candidate).exists():
            return candidate

    logging.getLogger("trafic").warning(
        "Aucun interpreteur sans espace trouve : les UDF Python risquent "
        "d'echouer (les transformations Spark ML restent utilisables)."
    )
    return executable


def setup_environment() -> None:
    """Prepare l'environnement d'execution Spark.

    * utilise le JDK 21 embarque (Spark 4 refuse Java 24+) ;
    * place les fichiers temporaires sur un chemin sans espace : lanceur
      Spark et JVM interpretent mal les chemins contenant un espace sous
      Windows ;
    * homogeneise l'encodage des sorties Python.
    """
    configure_console()

    jdk = find_local_jdk()
    if jdk is not None:
        os.environ["JAVA_HOME"] = str(jdk)
        java_bin = str(jdk / "bin")
        path_parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
        if java_bin not in path_parts:
            os.environ["PATH"] = os.pathsep.join([java_bin, *path_parts])

    # Hadoop natif pour Windows (winutils.exe + hadoop.dll) : necessaire pour
    # que Spark puisse ecrire des fichiers (modeles, Parquet, checkpoints).
    hadoop_home = TOOLS_DIR / "hadoop"
    if os.name == "nt" and (hadoop_home / "bin" / "winutils.exe").exists():
        os.environ["HADOOP_HOME"] = str(hadoop_home)
        os.environ["HADOOP_HOME_WARN_SUPPRESS"] = "1"
        hadoop_bin = str(hadoop_home / "bin")
        path_parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
        if hadoop_bin not in path_parts:
            os.environ["PATH"] = os.pathsep.join([hadoop_bin, *path_parts])

    ensure_dirs()
    # Fichiers temporaires par defaut dans le projet : chemin sans espace et
    # sur le meme disque que les donnees (C: peut etre sature).
    for variable in ("TMP", "TEMP"):
        os.environ[variable] = str(SPARK_TMP_DIR)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def build_spark(
    app_name: str = "trafic-i94",
    master: str | None = None,
    shuffle_partitions: int = 8,
) -> SparkSession:
    """Cree (ou recupere) la session Spark locale du projet."""
    setup_environment()

    os.environ["PYSPARK_PYTHON"] = worker_python()
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

    builder = (
        SparkSession.builder.appName(app_name)
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.streaming.schemaInference", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.warehouse.dir", str(WAREHOUSE_DIR))
        .config("spark.local.dir", str(SPARK_TMP_DIR / "spark"))
        .config("spark.python.worker.faulthandler.enabled", "true")
        .config("spark.driver.memory", "3g")
    )
    if master:
        builder = builder.master(master)

    if os.name == "nt":
        # Sur Windows, Spark ecrit via Hadoop. Si les binaires natifs
        # (winutils.exe / hadoop.dll) sont absents, on force l'implementation
        # locale "raw" (pas de fichiers .crc) en secours.
        hadoop_home = Path(os.environ.get("HADOOP_HOME", ""))
        if not (hadoop_home / "bin" / "winutils.exe").exists():
            builder = builder.config(
                "spark.hadoop.fs.file.impl",
                "org.apache.hadoop.fs.RawLocalFileSystem",
            ).config("spark.hadoop.fs.file.impl.disable.cache", "true")

    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark
