"""Fonctions partagees par les deux entrainements (volume et congestion)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.evaluation import (
    MulticlassClassificationEvaluator,
    RegressionEvaluator,
)
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .. import config, features
from ..utils import LOGGER


# --------------------------------------------------------------------------- #
# Chargement
# --------------------------------------------------------------------------- #
def load_dataset(spark: SparkSession, csv_path: Path | None = None) -> DataFrame:
    """Charge, nettoie et dedoublonne le jeu de donnees historique.

    Le resultat contient les colonnes brutes, les features calendaires / meteo
    et ``event_time`` (timestamp). Il est mis en cache car reutilise par l'EDA
    et les deux entrainements.
    """
    path = Path(csv_path or config.RAW_CSV)
    if not path.exists():
        raise FileNotFoundError(
            f"Jeu de donnees introuvable : {path}\n"
            "Lancez d'abord `python -m src.ingest`."
        )

    raw = spark.read.csv(str(path), header=True, schema=config.RAW_SCHEMA)
    enriched = features.add_features(raw)
    enriched = enriched.filter(F.col("event_time").isNotNull())

    before = enriched.count()
    enriched = features.deduplicate(enriched)
    after = enriched.count()
    if before != after:
        LOGGER.info(
            "Dedoublonnage horaire : %s -> %s lignes (%s doublons retires)",
            before,
            after,
            before - after,
        )

    df = enriched.cache()
    df.count()  # materialise le cache
    return df


def temporal_split(
    df: DataFrame, cutoff: str = config.CUTOFF_DATE
) -> tuple[DataFrame, DataFrame]:
    """Separation temporelle train / test (aucun melange du futur dans le passe)."""
    cutoff_ts = F.lit(cutoff).cast("timestamp")
    train = df.filter(F.col("event_time") < cutoff_ts)
    test = df.filter(F.col("event_time") >= cutoff_ts)
    return train, test


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #
def regression_metrics(predictions: DataFrame) -> dict[str, float]:
    """RMSE, MAE et R2 sur un DataFrame de predictions."""
    evaluator_rmse = RegressionEvaluator(
        labelCol=config.TARGET_COL, predictionCol="prediction", metricName="rmse"
    )
    evaluator_mae = RegressionEvaluator(
        labelCol=config.TARGET_COL, predictionCol="prediction", metricName="mae"
    )
    evaluator_r2 = RegressionEvaluator(
        labelCol=config.TARGET_COL, predictionCol="prediction", metricName="r2"
    )
    return {
        "rmse": float(evaluator_rmse.evaluate(predictions)),
        "mae": float(evaluator_mae.evaluate(predictions)),
        "r2": float(evaluator_r2.evaluate(predictions)),
    }


def regression_metrics_by_segment(predictions: DataFrame) -> dict[str, dict]:
    """Qualite du modele selon le moment de la journee (analyse d'erreurs)."""
    segments = {
        "heures_de_pointe": F.col("is_rush_hour") == 1.0,
        "hors_pointe": F.col("is_rush_hour") == 0.0,
        "week_end": F.col("is_weekend") == 1.0,
        "semaine": F.col("is_weekend") == 0.0,
        "meteo_degradee": F.col("bad_weather") == 1.0,
    }
    out: dict[str, dict] = {}
    for name, condition in segments.items():
        subset = predictions.filter(condition)
        if subset.isEmpty():
            continue
        out[name] = regression_metrics(subset)
    return out


def classification_metrics(predictions: DataFrame) -> dict:
    """Metriques multiclasses : exactitude, F1 macro, precision/rappel ponderes."""
    def _evaluate(metric: str) -> float:
        evaluator = MulticlassClassificationEvaluator(
            labelCol="congestion_level",
            predictionCol="prediction",
            metricName=metric,
        )
        return float(evaluator.evaluate(predictions))

    return {
        "accuracy": _evaluate("accuracy"),
        "f1_macro": _evaluate("f1"),
        "precision_weighted": _evaluate("weightedPrecision"),
        "recall_weighted": _evaluate("weightedRecall"),
    }


def confusion_matrix(predictions: DataFrame) -> dict:
    """Matrice de confusion 3x3 (lignes = verite, colonnes = prediction)."""
    rows = (
        predictions.groupBy("congestion_level", "prediction")
        .count()
        .collect()
    )
    matrix = {str(i): {str(j): 0 for j in range(3)} for i in range(3)}
    for row in rows:
        matrix[str(int(row["congestion_level"]))][str(int(row["prediction"]))] = int(
            row["count"]
        )
    return matrix


def per_class_report(predictions: DataFrame) -> dict:
    """Precision / rappel / F1 par niveau de congestion."""
    total = predictions.count()
    report: dict = {"support": {}, "precision": {}, "recall": {}, "f1": {}}
    if total == 0:
        return report

    counts = {
        int(r["congestion_level"]): int(r["count"])
        for r in predictions.groupBy("congestion_level").count().collect()
    }
    tp = {
        int(r["congestion_level"]): int(r["count"])
        for r in predictions.filter(
            F.col("congestion_level") == F.col("prediction")
        )
        .groupBy("congestion_level")
        .count()
        .collect()
    }
    predicted = {
        int(r["prediction"]): int(r["count"])
        for r in predictions.groupBy("prediction").count().collect()
    }
    for level in range(3):
        n = counts.get(level, 0)
        hits = tp.get(level, 0)
        n_pred = predicted.get(level, 0)
        precision = hits / n_pred if n_pred else 0.0
        recall = hits / n if n else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall)
            else 0.0
        )
        name = config.CONGESTION_LABELS[level]
        report["support"][name] = n
        report["precision"][name] = round(precision, 4)
        report["recall"][name] = round(recall, 4)
        report["f1"][name] = round(f1, 4)
    return report


# --------------------------------------------------------------------------- #
# Persistance
# --------------------------------------------------------------------------- #
def save_pipeline(pipeline: PipelineModel, destination: Path) -> bool:
    """Sauvegarde un PipelineModel Spark (au format MLlib) sur disque."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        pipeline.write().overwrite().save(str(destination))
        LOGGER.info("Modele sauvegarde : %s", destination)
        return True
    except Exception as exc:  # pragma: no cover - depend de l'environnement
        LOGGER.error(
            "Sauvegarde du modele impossible (%s). Le modele reste utilisable "
            "dans cette session.",
            exc,
        )
        return False


def load_pipeline(path: Path) -> PipelineModel:
    """Recharge un PipelineModel sauvegarde."""
    return PipelineModel.load(str(path))


def save_predictions_sample(
    predictions: DataFrame, path: Path, n: int = 300
) -> None:
    """Ecrit un echantillon de predictions en CSV pour inspection / rapport."""
    columns = [
        "event_time",
        "hour",
        "dayofweek",
        "weather_main",
        "temp_c",
        "is_holiday",
        config.TARGET_COL,
        "prediction",
    ]
    available = [c for c in columns if c in predictions.columns]
    pdf = (
        predictions.select(*available)
        .orderBy(F.rand(seed=42))
        .limit(n)
        .toPandas()
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf.to_csv(path, index=False, encoding="utf-8")
    LOGGER.info("Echantillon de predictions ecrit : %s", path)


def train_baseline_mean(train: DataFrame, test: DataFrame) -> dict[str, float]:
    """Reference naive : predire la moyenne du train pour toutes les heures."""
    mean_volume = train.agg(F.avg(config.TARGET_COL)).first()[0]
    predictions = test.withColumn(
        "prediction", F.lit(float(mean_volume))
    )
    metrics = regression_metrics(predictions)
    metrics["prediction_constante"] = float(mean_volume)
    return metrics
