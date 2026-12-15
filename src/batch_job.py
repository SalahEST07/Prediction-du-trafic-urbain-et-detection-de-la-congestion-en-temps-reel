"""Orchestration du pipeline batch complet.

Enchainement :

1. verification / telechargement du jeu de donnees ;
2. analyse exploratoire et controle qualite ;
3. entrainement et evaluation des modeles de volume ;
4. entrainement et evaluation des classifieurs de congestion ;
5. generation du rapport d'analyse (``reports/RAPPORT.md``).

Usage :
    python -m src.batch_job
    python -m src.batch_job --skip-eda --skip-training   # rapport seul
"""

from __future__ import annotations

import argparse

from . import config, eda, ingest
from .models import train_congestion, train_volume
from .report import generate_report
from .utils import banner, chrono


def _print_regression_summary(payload: dict) -> None:
    print("\nPrediction du volume (test temporel) :")
    print(f"  {'Modele':<26}{'RMSE':>10}{'MAE':>10}{'R2':>8}")
    baseline = payload["baseline_moyenne"]
    print(
        f"  {'Reference (moyenne)':<26}{baseline['rmse']:>10.1f}"
        f"{baseline['mae']:>10.1f}{baseline['r2']:>8.3f}"
    )
    for model in payload["models"]:
        if "rmse" not in model:
            continue
        print(
            f"  {model['name']:<26}{model['rmse']:>10.1f}"
            f"{model['mae']:>10.1f}{model['r2']:>8.3f}"
        )
    history = payload.get("history_experiment")
    if history:
        print(
            f"  {'+ historique (batch)':<26}{history['rmse']:>10.1f}"
            f"{history['mae']:>10.1f}{history['r2']:>8.3f}"
        )
    print(f"  Meilleur modele : {payload['best_model']}")


def _print_congestion_summary(payload: dict) -> None:
    print("\nDetection de la congestion (test temporel) :")
    print(f"  {'Modele':<26}{'Exact.':>9}{'F1 mac.':>10}{'Prec.':>9}{'Rappel':>9}")
    for model in payload["models"]:
        if "accuracy" not in model:
            continue
        print(
            f"  {model['name']:<26}{model['accuracy']:>9.3f}"
            f"{model['f1_macro']:>10.3f}{model['precision_weighted']:>9.3f}"
            f"{model['recall_weighted']:>9.3f}"
        )
    print(f"  Meilleur classifieur : {payload['best_model']}")
    thresholds = payload["label_definition"]["thresholds"]
    print(
        "  Seuils : dense >= {:.0f} | congestionne >= {:.0f}".format(
            thresholds["dense_threshold"], thresholds["congested_threshold"]
        )
    )


def run(
    skip_eda: bool = False,
    skip_training: bool = False,
    save: bool = True,
) -> dict:
    banner("Pipeline batch - prediction du trafic I-94")

    with chrono("Verification des donnees"):
        ingest.run()

    spark = config.build_spark("trafic-batch", shuffle_partitions=8)
    report: dict = {}
    try:
        if not skip_eda:
            with chrono("Analyse exploratoire"):
                report["eda"] = eda.run(spark)

        if not skip_training:
            with chrono("Entrainement volume"):
                volume_metrics = train_volume.run(spark, save=save)
            _print_regression_summary(volume_metrics)

            with chrono("Entrainement congestion"):
                congestion_metrics = train_congestion.run(spark, save=save)
            _print_congestion_summary(congestion_metrics)

            report["volume"] = volume_metrics
            report["congestion"] = congestion_metrics
    finally:
        spark.stop()

    with chrono("Generation du rapport"):
        path = generate_report()
    print(f"\nRapport genere : {path}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-eda", action="store_true")
    parser.add_argument("--skip-training", action="store_true")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()
    run(
        skip_eda=args.skip_eda,
        skip_training=args.skip_training,
        save=not args.no_save,
    )


if __name__ == "__main__":
    main()
