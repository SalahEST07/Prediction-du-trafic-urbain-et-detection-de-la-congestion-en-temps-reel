"""Traitement en continu du trafic avec Spark Structured Streaming.

Le job lit les fichiers JSON deposes par le simulateur et, pour chaque
observation :

1. reconstruit les features calendaires et meteo (le meme code que le batch) ;
2. applique le modele de prediction du volume ;
3. en deduit un niveau de congestion previsionnel (seuils appris) ;
4. calcule l'erreur par rapport au volume mesure lorsqu'il est present ;
5. agrege les resultats par fenetre glissante d'une heure.

Deux sorties console sont produites (detail par observation + synthese par
fenetre) ; un sink Parquet optionnel conserve les alertes de congestion.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from pyspark.ml import PipelineModel
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .. import config, features
from ..utils import LOGGER, banner, read_json

# Colonnes presentees dans la sortie "detail".
DETAIL_COLUMNS = [
    "event_time",
    "hour",
    "weather_main",
    "traffic_volume",
    "volume_prevu",
    "congestion_observe",
    "congestion_prevu",
    "alerte",
    "erreur_absolue",
]


def _load_model(path: Path) -> PipelineModel | None:
    if not path.exists():
        LOGGER.warning("Modele absent : %s (executer src.batch_job d'abord)", path)
        return None
    try:
        return PipelineModel.load(str(path))
    except Exception as exc:  # pragma: no cover - depend de l'environnement
        LOGGER.error("Chargement du modele impossible : %s", exc)
        return None


def build_stream(spark: SparkSession, input_dir: Path) -> DataFrame:
    """Flux brut : un fichier JSON par lot d'observations."""
    return (
        spark.readStream.schema(config.STREAM_SCHEMA)
        # Le simulateur produit un fichier toutes les 2 s ; on autorise Spark a
        # en consommer plusieurs par declenchement pour ne pas prendre de retard.
        .option("maxFilesPerTrigger", 5)
        .json(str(input_dir))
    )


def prepare_features(stream: DataFrame) -> DataFrame:
    """Nettoyage + features, identiques a l'entrainement."""
    enriched = features.add_features(stream)
    return enriched.filter(F.col("event_time").isNotNull())


def add_predictions(
    enriched: DataFrame,
    thresholds: dict[str, float],
    volume_model: PipelineModel | None,
    congestion_model: PipelineModel | None,
) -> DataFrame:
    """Ajoute volume predit, niveaux de congestion et alertes."""
    dense = float(thresholds["dense_threshold"])
    congested = float(thresholds["congested_threshold"])

    result = enriched
    if volume_model is not None:
        # PipelineModel.transform fonctionne aussi sur un DataFrame streaming.
        result = volume_model.transform(result)
        result = result.withColumn(
            "volume_prevu", F.greatest(F.col("prediction"), F.lit(0.0))
        )
        result = result.withColumn(
            "congestion_prevu",
            F.when(F.col("volume_prevu") >= congested, config.CONGESTION_LABELS[2])
            .when(F.col("volume_prevu") >= dense, config.CONGESTION_LABELS[1])
            .otherwise(config.CONGESTION_LABELS[0]),
        )
    else:
        # Mode degrade : on ne peut pas predire le volume sans modele.
        result = result.withColumn("volume_prevu", F.lit(None).cast("double"))
        result = result.withColumn("congestion_prevu", F.lit("Indisponible"))

    if congestion_model is not None:
        # Les deux pipelines embarquent leur propre preparation (StringIndexer,
        # OneHotEncoder, VectorAssembler) : sans nettoyage, la seconde tentative
        # echoue ("Output column weather_main_idx already exists"). On supprime
        # donc les colonnes intermediaires du premier modele avant d'appliquer
        # le second. Les deux modeles partagent exactement les memes features.
        intermediates = [
            "weather_main_idx",
            "weather_main_ohe",
            "features_raw",
            "features",
            "rawPrediction",
            "probability",
            "prediction",
        ]
        result = result.drop(*[c for c in intermediates if c in result.columns])
        result = congestion_model.transform(result)
        result = result.withColumn(
            "congestion_modele", features.congestion_label_from_level("prediction")
        )
    else:
        result = result.withColumn(
            "congestion_modele", F.lit("Indisponible")
        )

    # Niveau observe (verite terrain), disponible si le capteur fournit le volume.
    result = result.withColumn(
        "congestion_observe",
        F.when(F.col(config.TARGET_COL).isNull(), F.lit(None))
        .when(F.col(config.TARGET_COL) >= congested, config.CONGESTION_LABELS[2])
        .when(F.col(config.TARGET_COL) >= dense, config.CONGESTION_LABELS[1])
        .otherwise(config.CONGESTION_LABELS[0]),
    )
    result = result.withColumn(
        "erreur_absolue",
        F.when(
            F.col(config.TARGET_COL).isNull() | F.col("volume_prevu").isNull(),
            F.lit(None),
        ).otherwise(
            F.abs(F.col(config.TARGET_COL) - F.col("volume_prevu"))
        ),
    )
    result = result.withColumn(
        "alerte",
        F.when(
            F.col("congestion_prevu") == config.CONGESTION_LABELS[2], F.lit(1)
        ).otherwise(F.lit(0)),
    )
    return result


def windowed_monitoring(enriched: DataFrame) -> DataFrame:
    """Synthese glissante : fenetres d'une heure, pas de 15 minutes."""
    return (
        enriched.withWatermark("event_time", "2 hours")
        .groupBy(
            F.window("event_time", "1 hour", "15 minutes"),
            "congestion_prevu",
        )
        .agg(
            F.count("*").alias("observations"),
            F.round(F.avg("volume_prevu"), 0).alias("volume_prevu_moyen"),
            F.round(F.avg(config.TARGET_COL), 0).alias("volume_observe_moyen"),
            F.round(F.avg("erreur_absolue"), 0).alias("mae"),
            F.max("alerte").alias("alerte"),
        )
        .select(
            F.col("window.start").alias("debut_fenetre"),
            F.col("window.end").alias("fin_fenetre"),
            "congestion_prevu",
            "observations",
            "volume_prevu_moyen",
            "volume_observe_moyen",
            "mae",
            "alerte",
        )
    )


def _reset_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)


def run(
    input_dir: Path | None = None,
    duration: int = 120,
    trigger: str = "8 seconds",
    simulate: bool = False,
    parquet_sink: bool = False,
    fresh: bool = True,
    batch_size: int = 60,
    delay: float = 2.0,
) -> None:
    banner("Surveillance du trafic en temps reel (Structured Streaming)")
    config.configure_console()

    input_dir = Path(input_dir or config.STREAM_INPUT_DIR)
    input_dir.mkdir(parents=True, exist_ok=True)

    thresholds = read_json(config.THRESHOLDS_JSON)
    if thresholds is None:
        LOGGER.warning(
            "Seuils absents : calcul par defaut (executer src.batch_job pour les seuils appris)."
        )
        thresholds = {"dense_threshold": 3400.0, "congested_threshold": 5500.0}

    spark = config.build_spark("trafic-streaming", shuffle_partitions=4)
    volume_model = _load_model(config.VOLUME_MODEL_DIR)
    congestion_model = _load_model(config.CONGESTION_MODEL_DIR)

    checkpoint_root = config.CHECKPOINTS_DIR / "streaming"
    if fresh:
        _reset_dir(checkpoint_root)
        # Le repertoire d'entree doit etre vide AVANT le demarrage des requetes :
        # sinon Spark ouvre les anciens fichiers et le simulateur ne peut plus
        # les supprimer (fichier verrouille sous Windows).
        if simulate and input_dir == config.STREAM_INPUT_DIR:
            _reset_dir(input_dir)
    if parquet_sink:
        _reset_dir(config.STREAM_OUTPUT_DIR / "alertes")

    stream = build_stream(spark, input_dir)
    enriched = prepare_features(stream)
    predictions = add_predictions(
        enriched, thresholds, volume_model, congestion_model
    )

    detail_query = (
        predictions.select(*[c for c in DETAIL_COLUMNS if c in predictions.columns])
        .writeStream.format("console")
        .option("truncate", False)
        .option("numRows", 25)
        .outputMode("append")
        .trigger(processingTime=trigger)
        .option("checkpointLocation", str(checkpoint_root / "detail"))
        .queryName("detail_trafic")
        .start()
    )

    window_query = (
        windowed_monitoring(predictions)
        .writeStream.format("console")
        .option("truncate", False)
        .option("numRows", 30)
        .outputMode("append")
        .trigger(processingTime=trigger)
        .option("checkpointLocation", str(checkpoint_root / "fenetres"))
        .queryName("synthese_fenetres")
        .start()
    )

    queries = [detail_query, window_query]

    if parquet_sink:
        alerts = predictions.filter(F.col("alerte") == 1).select(
            "event_time",
            "volume_prevu",
            "congestion_prevu",
            "congestion_observe",
            "weather_main",
        )
        queries.append(
            alerts.writeStream.format("parquet")
            .outputMode("append")
            .option("path", str(config.STREAM_OUTPUT_DIR / "alertes"))
            .trigger(processingTime=trigger)
            .option("checkpointLocation", str(checkpoint_root / "alertes"))
            .queryName("alertes_parquet")
            .start()
        )

    simulator: subprocess.Popen | None = None
    if simulate:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(config.PROJECT_ROOT)
        env["PYTHONIOENCODING"] = "utf-8"
        env.setdefault("TMP", str(config.SPARK_TMP_DIR))
        env.setdefault("TEMP", env["TMP"])
        LOGGER.info("Demarrage du simulateur de flux...")
        simulator = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "src.streaming.simulate_stream",
                "--batch-size",
                str(batch_size),
                "--delay",
                str(delay),
                "--max-batches",
                str(max(1, duration // max(1, int(delay)))),
            ],
            cwd=str(config.PROJECT_ROOT),
            env=env,
        )

    started = time.time()
    deadline = started + duration
    LOGGER.info("Job demarre : duree maximale %s s, declencheur %s", duration, trigger)
    try:
        # awaitTermination est bloquant : on partage l'echeance entre les
        # requetes pour que la duree totale respecte ``duration`` (et non
        # ``duration`` par requete).
        for query in queries:
            remaining = max(1.0, deadline - time.time())
            query.awaitTermination(remaining)
    except KeyboardInterrupt:  # pragma: no cover
        LOGGER.info("Arret demande par l'utilisateur.")
    finally:
        for query in queries:
            if query.isActive:
                query.stop()
        if simulator is not None:
            simulator.terminate()
            try:
                simulator.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover
                simulator.kill()
        elapsed = time.time() - started
        LOGGER.info("Job arrete apres %.1f s.", elapsed)
        spark.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument(
        "--duration", type=int, default=120, help="Duree du job (secondes)"
    )
    parser.add_argument(
        "--trigger", default="8 seconds", help="Intervalle de declenchement Spark"
    )
    parser.add_argument(
        "--simulate", action="store_true", help="Lancer aussi le simulateur de flux"
    )
    parser.add_argument(
        "--parquet", action="store_true", help="Ecrire les alertes en Parquet"
    )
    parser.add_argument(
        "--no-fresh", action="store_true", help="Conserver les checkpoints existants"
    )
    parser.add_argument("--batch-size", type=int, default=60)
    parser.add_argument("--delay", type=float, default=2.0)
    args = parser.parse_args()

    run(
        input_dir=args.input,
        duration=args.duration,
        trigger=args.trigger,
        simulate=args.simulate,
        parquet_sink=args.parquet,
        fresh=not args.no_fresh,
        batch_size=args.batch_size,
        delay=args.delay,
    )


if __name__ == "__main__":
    main()
