"""Entrainement et evaluation des modeles de prediction du volume de trafic.

Trois algorithmes sont compares sur un decoupage temporel strict :

* regression lineaire (reference simple et interpretable) ;
* foret aleatoire (non lineaire, robuste) ;
* gradient boosting d'arbres (reference de performance sur donnees tabulaires).

Une experience complementaire mesure l'apport des variables historiques
(retards 1h/24h/168h), qui ne sont pas disponibles en temps reel.
"""

from __future__ import annotations

import argparse
from datetime import datetime

from pyspark.ml.regression import (
    GBTRegressor,
    LinearRegression,
    RandomForestRegressor,
)
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from .. import config, features
from ..utils import LOGGER, banner, chrono, write_json
from . import common


def build_models() -> dict[str, tuple[object, bool]]:
    """Modeles candidats et besoin de normalisation des features associe."""
    return {
        "Régression linéaire": (
            LinearRegression(
                labelCol=config.TARGET_COL,
                featuresCol="features",
                maxIter=50,
                regParam=0.05,
                elasticNetParam=0.0,
                standardization=False,
            ),
            True,
        ),
        "Forêt aléatoire": (
            RandomForestRegressor(
                labelCol=config.TARGET_COL,
                featuresCol="features",
                numTrees=60,
                maxDepth=8,
                minInstancesPerNode=5,
                subsamplingRate=0.8,
                featureSubsetStrategy="sqrt",
                seed=42,
            ),
            False,
        ),
        "Gradient Boosting": (
            GBTRegressor(
                labelCol=config.TARGET_COL,
                featuresCol="features",
                maxIter=80,
                maxDepth=5,
                stepSize=0.05,
                subsamplingRate=0.8,
                seed=42,
            ),
            False,
        ),
    }


def _evaluate_pipeline(
    name: str,
    estimator,
    scale: bool,
    train,
    test,
    numeric_features: list[str] | None = None,
) -> tuple[dict, object]:
    """Entraine un modele, l'evalue sur le test et renvoie (metriques, modele)."""
    pipeline = features.build_pipeline(
        estimator, numeric_features=numeric_features, scale=scale
    )
    with chrono(f"Entrainement {name}") as info:
        model = pipeline.fit(train)
    predictions = model.transform(test).cache()
    predictions.count()  # materialise une fois pour les differentes metriques
    metrics = common.regression_metrics(predictions)
    metrics["train_seconds"] = info["seconds"]
    metrics["by_segment"] = common.regression_metrics_by_segment(predictions)
    predictions.unpersist()
    LOGGER.info(
        "%-20s RMSE=%.1f  MAE=%.1f  R2=%.3f",
        name,
        metrics["rmse"],
        metrics["mae"],
        metrics["r2"],
    )
    return metrics, model


def run(spark: SparkSession | None = None, save: bool = True) -> dict:
    """Execute l'entrainement complet et renvoie le rapport de metriques."""
    spark = spark or config.build_spark("trafic-volume-regression")
    banner("Prediction du volume de trafic - entrainement")

    df = common.load_dataset(spark)
    train, test = common.temporal_split(df)
    train_rows, test_rows = train.count(), test.count()
    LOGGER.info("Train : %s lignes | Test : %s lignes", train_rows, test_rows)

    if train_rows < config.MIN_ROWS:
        raise ValueError("Pas assez de donnees d'entrainement.")

    # Seuils de congestion : calcules sur le train, reutilises partout ensuite.
    thresholds = features.compute_congestion_thresholds(train)
    write_json(thresholds, config.THRESHOLDS_JSON)

    baseline = common.train_baseline_mean(train, test)
    LOGGER.info("Reference (moyenne) : RMSE=%.1f", baseline["rmse"])

    results: list[dict] = []
    models: dict[str, object] = {}
    for name, (estimator, scale) in build_models().items():
        try:
            metrics, model = _evaluate_pipeline(
                name, estimator, scale, train, test
            )
        except Exception as exc:  # un algorithme en echec ne bloque pas les autres
            LOGGER.error("Modele %s en echec : %s", name, exc)
            results.append({"name": name, "error": str(exc)[:400]})
            continue
        results.append({"name": name, **metrics})
        models[name] = model

    successful = [item for item in results if "rmse" in item]
    if not successful:
        raise RuntimeError("Aucun modele de regression n'a pu etre entraine.")
    best_name = min(successful, key=lambda item: item["rmse"])["name"]
    best_model = models[best_name]
    LOGGER.info("Meilleur modele (RMSE) : %s", best_name)

    if save:
        common.save_pipeline(best_model, config.VOLUME_MODEL_DIR)
        common.save_predictions_sample(
            best_model.transform(test), config.REPORTS_DIR / "predictions_volume.csv"
        )

    # ------------------------------------------------------------------ #
    # Experience complementaire : apport de l'historique (batch seulement).
    # ------------------------------------------------------------------ #
    history_experiment = None
    if config.HISTORY_FEATURES:
        try:
            with chrono("Experience avec variables historiques"):
                df_hist = features.add_history_features(df).cache()
                train_h, test_h = common.temporal_split(df_hist)
                train_h = train_h.na.drop(subset=config.HISTORY_FEATURES)
                test_h = test_h.na.drop(subset=config.HISTORY_FEATURES)
                metrics_h, _ = _evaluate_pipeline(
                    "Gradient Boosting + historique",
                    build_models()["Gradient Boosting"][0],
                    scale=False,
                    train=train_h,
                    test=test_h,
                    numeric_features=config.HISTORY_FEATURES,
                )
                history_experiment = {
                    "model": "Gradient Boosting + historique",
                    "train_rows": train_h.count(),
                    "test_rows": test_h.count(),
                    **metrics_h,
                }
                df_hist.unpersist()
        except Exception as exc:  # l'experience optionnelle ne doit pas tout bloquer
            LOGGER.error("Experience historique en echec : %s", exc)

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "dataset": {
            "name": "Metro Interstate Traffic Volume (UCI #492)",
            "rows_after_cleaning": df.count(),
            # Formatage cote JVM : la conversion d'un TimestampType vers Python
            # passerait par le fuseau du system (UTC+1 ici) et decalerait
            # l'horodatage d'une heure.
            "period_start": df.select(
                F.date_format(F.min("event_time"), "yyyy-MM-dd HH:mm:ss").alias("v")
            ).first()["v"],
            "period_end": df.select(
                F.date_format(F.max("event_time"), "yyyy-MM-dd HH:mm:ss").alias("v")
            ).first()["v"],
        },
        "split": {
            "strategy": "temporel",
            "cutoff": config.CUTOFF_DATE,
            "train_rows": train_rows,
            "test_rows": test_rows,
        },
        "features": {
            "numeric": config.NUMERIC_FEATURES,
            "categorical": config.CATEGORICAL_FEATURES,
        },
        "baseline_moyenne": baseline,
        "models": results,
        "best_model": best_name,
        "history_experiment": history_experiment,
        "congestion_thresholds": thresholds,
    }
    path = write_json(payload, config.REGRESSION_METRICS_JSON)
    LOGGER.info("Metriques ecrites : %s", path)

    df.unpersist()
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-save", action="store_true", help="Ne pas sauvegarder le modele"
    )
    args = parser.parse_args()
    run(save=not args.no_save)


if __name__ == "__main__":
    main()
