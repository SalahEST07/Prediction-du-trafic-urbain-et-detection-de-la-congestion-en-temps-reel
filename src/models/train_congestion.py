"""Entrainement du classifieur de niveaux de congestion.

Le niveau de congestion est derive du volume horaire observe, avec deux seuils
issus des quantiles du train (50 % et 85 %) :

* ``Fluide``      : volume < mediane ;
* ``Dense``       : mediane <= volume < quantile 85 ;
* ``Congestionne``: volume >= quantile 85.

Trois classifieurs sont compares : regression logistique, foret aleatoire et
gradient boosting.
"""

from __future__ import annotations

import argparse
from datetime import datetime

from pyspark.ml.classification import (
    DecisionTreeClassifier,
    LogisticRegression,
    RandomForestClassifier,
)
from pyspark.sql import SparkSession

from .. import config, features
from ..utils import LOGGER, banner, chrono, write_json
from . import common


def build_models() -> dict[str, tuple[object, bool]]:
    """Classifieurs candidats et besoin de normalisation."""
    return {
        "Régression logistique": (
            LogisticRegression(
                labelCol="congestion_level",
                featuresCol="features",
                maxIter=100,
                regParam=0.05,
                elasticNetParam=0.0,
                standardization=False,
            ),
            True,
        ),
        "Arbre de décision": (
            DecisionTreeClassifier(
                labelCol="congestion_level",
                featuresCol="features",
                maxDepth=10,
                minInstancesPerNode=5,
                seed=42,
            ),
            False,
        ),
        "Forêt aléatoire": (
            RandomForestClassifier(
                labelCol="congestion_level",
                featuresCol="features",
                numTrees=80,
                maxDepth=10,
                minInstancesPerNode=5,
                subsamplingRate=0.8,
                featureSubsetStrategy="sqrt",
                seed=42,
            ),
            False,
        ),
    }


def run(spark: SparkSession | None = None, save: bool = True) -> dict:
    """Entraine les classifieurs de congestion et ecrit les metriques."""
    spark = spark or config.build_spark("trafic-congestion")
    banner("Detection des niveaux de congestion - entrainement")

    df = common.load_dataset(spark)
    train_raw, test_raw = common.temporal_split(df)

    thresholds = features.compute_congestion_thresholds(train_raw)
    write_json(thresholds, config.THRESHOLDS_JSON)
    LOGGER.info(
        "Seuils de congestion : dense >= %.0f, congestionne >= %.0f",
        thresholds["dense_threshold"],
        thresholds["congested_threshold"],
    )

    train = features.add_congestion_label(train_raw, thresholds).cache()
    test = features.add_congestion_label(test_raw, thresholds).cache()

    distribution = {
        config.CONGESTION_LABELS[int(row["congestion_level"])]: int(row["count"])
        for row in train.groupBy("congestion_level").count().collect()
    }
    LOGGER.info("Distribution des classes (train) : %s", distribution)

    results: list[dict] = []
    models: dict[str, object] = {}
    for name, (estimator, scale) in build_models().items():
        try:
            pipeline = features.build_pipeline(estimator, scale=scale)
            with chrono(f"Entrainement {name}") as info:
                model = pipeline.fit(train)
            predictions = model.transform(test).cache()
            predictions.count()
            metrics = common.classification_metrics(predictions)
            metrics["train_seconds"] = info["seconds"]
            metrics["confusion_matrix"] = common.confusion_matrix(predictions)
            metrics["per_class"] = common.per_class_report(predictions)
            predictions.unpersist()
        except Exception as exc:  # un algorithme en echec ne bloque pas les autres
            LOGGER.error("Classifieur %s en echec : %s", name, exc)
            results.append({"name": name, "error": str(exc)[:400]})
            continue
        LOGGER.info(
            "%-22s exactitude=%.3f  F1=%.3f",
            name,
            metrics["accuracy"],
            metrics["f1_macro"],
        )
        results.append({"name": name, **metrics})
        models[name] = model

    successful = [item for item in results if "f1_macro" in item]
    if not successful:
        raise RuntimeError("Aucun classifieur n'a pu etre entraine.")
    best_name = max(successful, key=lambda item: item["f1_macro"])["name"]
    best_model = models[best_name]
    LOGGER.info("Meilleur classifieur (F1 macro) : %s", best_name)

    if save:
        common.save_pipeline(best_model, config.CONGESTION_MODEL_DIR)

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "label_definition": {
            "source": config.TARGET_COL,
            "thresholds": thresholds,
            "labels": config.CONGESTION_LABELS,
        },
        "train_distribution": distribution,
        "split": {
            "cutoff": config.CUTOFF_DATE,
            "train_rows": train.count(),
            "test_rows": test.count(),
        },
        "models": results,
        "best_model": best_name,
    }
    path = write_json(payload, config.CONGESTION_METRICS_JSON)
    LOGGER.info("Metriques ecrites : %s", path)

    train.unpersist()
    test.unpersist()
    df.unpersist()
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()
    run(save=not args.no_save)


if __name__ == "__main__":
    main()
