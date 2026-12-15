"""Analyse exploratoire et controle qualite du jeu de donnees.

Les agregations sont calculees avec Spark (passage a l'echelle), puis
representees avec matplotlib cote driver. Tous les resultats chiffres sont
ecrits dans ``reports/eda_summary.json`` et les figures dans
``reports/figures/``.
"""

from __future__ import annotations

import argparse
from datetime import datetime

import matplotlib

matplotlib.use("Agg")  # pas d'affichage interactif

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from . import config, features
from .models import common
from .utils import LOGGER, banner, write_json

plt.rcParams.update(
    {
        "figure.dpi": 110,
        "savefig.dpi": 150,
        "font.size": 10,
        "axes.grid": True,
        "grid.alpha": 0.3,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.autolayout": True,
    }
)

COLOR_MAIN = "#1f4e79"
COLOR_ACCENT = "#c0504d"
COLOR_GREEN = "#4f8a5b"


# --------------------------------------------------------------------------- #
# Agregations Spark
# --------------------------------------------------------------------------- #
def data_quality(raw) -> dict:
    """Controle qualite sur les donnees brutes (avant nettoyage)."""
    total = raw.count()
    distinct_ts = raw.select(config.TIMESTAMP_COL).distinct().count()
    missing = {
        column: raw.filter(F.col(column).isNull()).count()
        for column in raw.columns
        if column != config.HOLIDAY_COL
    }
    stats = raw.agg(
        F.min(config.TARGET_COL).alias("min"),
        F.max(config.TARGET_COL).alias("max"),
        F.avg(config.TARGET_COL).alias("mean"),
        F.stddev(config.TARGET_COL).alias("std"),
        F.sum(
            F.when(F.col(config.TARGET_COL) == 0, 1).otherwise(0)
        ).alias("zeros"),
        F.sum(F.when(F.col("temp") < config.TEMP_MIN_KELVIN, 1).otherwise(0)).alias(
            "temp_invalides"
        ),
        F.sum(
            F.when(F.col("rain_1h") > config.RAIN_CLIP_MM, 1).otherwise(0)
        ).alias("pluie_aberrante"),
    ).first()

    period = raw.agg(
        F.min(config.TIMESTAMP_COL).alias("debut"),
        F.max(config.TIMESTAMP_COL).alias("fin"),
    ).first()

    start = pd.Timestamp(period["debut"])
    end = pd.Timestamp(period["fin"])
    expected_slots = int((end - start).total_seconds() // 3600) + 1
    quantiles = raw.approxQuantile(
        config.TARGET_COL, [0.0, 0.25, 0.5, 0.75, 0.85, 0.9, 0.95, 0.99, 1.0], 0.0001
    )

    return {
        "lignes_brutes": total,
        "horodatages_distincts": distinct_ts,
        "doublons_horaires": total - distinct_ts,
        "valeurs_manquantes": missing,
        "holiday_manquant_egal_non_ferie": int(
            raw.filter(F.col(config.HOLIDAY_COL).isNull()).count()
        ),
        "periode": {"debut": str(start), "fin": str(end)},
        "couverture_horaire_pct": round(100 * distinct_ts / expected_slots, 2),
        "heures_manquantes": expected_slots - distinct_ts,
        "volume": {
            "min": stats["min"],
            "max": stats["max"],
            "moyenne": round(stats["mean"], 2),
            "ecart_type": round(stats["std"], 2),
            "zeros": int(stats["zeros"]),
            "quantiles": {
                f"q{int(q * 100)}": v for q, v in zip(
                    [0.0, 0.25, 0.5, 0.75, 0.85, 0.9, 0.95, 0.99, 1.0], quantiles
                )
            },
        },
        "anomalies": {
            "temperatures_kelvin_invalides": int(stats["temp_invalides"]),
            "pluies_superieures_au_seuil": int(stats["pluie_aberrante"]),
        },
    }


def hourly_profile(cleaned) -> pd.DataFrame:
    """Volume moyen par heure, distingue semaine et week-end."""
    return (
        cleaned.groupBy("hour", "is_weekend")
        .agg(
            F.avg(config.TARGET_COL).alias("volume_moyen"),
            F.count("*").alias("observations"),
        )
        .orderBy("hour")
        .toPandas()
    )


def monthly_profile(cleaned) -> pd.DataFrame:
    """Volume moyen par mois calendaire (saisonnalite)."""
    return (
        cleaned.groupBy("month")
        .agg(F.avg(config.TARGET_COL).alias("volume_moyen"))
        .orderBy("month")
        .toPandas()
    )


def weather_profile(cleaned) -> pd.DataFrame:
    """Volume moyen par condition meteo principale."""
    return (
        cleaned.groupBy(config.CATEGORICAL_COL)
        .agg(
            F.avg(config.TARGET_COL).alias("volume_moyen"),
            F.stddev(config.TARGET_COL).alias("ecart_type"),
            F.count("*").alias("observations"),
        )
        .orderBy(F.desc("observations"))
        .toPandas()
    )


def weekly_trend(cleaned) -> pd.DataFrame:
    """Volume moyen par semaine sur toute la periode."""
    trend = (
        cleaned.withColumn(
            "semaine",
            # Formatage JVM -> chaine : evite le decalage d'une heure du au
            # fuseau du system lors de la conversion vers Python.
            F.date_format(F.trunc("event_time", "week"), "yyyy-MM-dd"),
        )
        .groupBy("semaine")
        .agg(F.avg(config.TARGET_COL).alias("volume_moyen"))
        .orderBy("semaine")
        .toPandas()
    )
    trend["semaine"] = pd.to_datetime(trend["semaine"])
    return trend


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #
def _save(fig, name: str) -> str:
    path = config.FIGURES_DIR / name
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    LOGGER.info("Figure ecrite : %s", path.name)
    return path.name


def plot_distribution(volumes: pd.Series, thresholds: dict) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    axes[0].hist(volumes, bins=60, color=COLOR_MAIN, alpha=0.85, edgecolor="white")
    for value, label, color in (
        (thresholds["dense_threshold"], "Dense", "#e0a800"),
        (thresholds["congested_threshold"], "Congestionné", COLOR_ACCENT),
    ):
        axes[0].axvline(value, color=color, linestyle="--", linewidth=1.6)
        axes[0].text(
            value, axes[0].get_ylim()[1] * 0.92, f" {label}\n {value:.0f}",
            color=color, fontsize=8, va="top",
        )
    axes[0].set_title("Distribution du volume horaire")
    axes[0].set_xlabel("Véhicules par heure")
    axes[0].set_ylabel("Nombre d'heures")

    counts = [
        int((volumes < thresholds["dense_threshold"]).sum()),
        int(
            (
                (volumes >= thresholds["dense_threshold"])
                & (volumes < thresholds["congested_threshold"])
            ).sum()
        ),
        int((volumes >= thresholds["congested_threshold"]).sum()),
    ]
    bars = axes[1].bar(
        config.CONGESTION_ORDER,
        counts,
        color=[COLOR_GREEN, "#e0a800", COLOR_ACCENT],
    )
    total = max(sum(counts), 1)
    axes[1].set_ylim(0, max(counts) * 1.18)
    for bar, count in zip(bars, counts):
        axes[1].text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height(),
            f"{count}\n({100 * count / total:.1f} %)",
            ha="center",
            va="bottom",
            fontsize=8,
        )
    axes[1].set_title("Répartition des niveaux de congestion")
    axes[1].set_ylabel("Nombre d'heures")
    return _save(fig, "01_distribution_volume.png")


def plot_hourly(profile: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(9, 4.2))
    for is_weekend, label, color in (
        (0.0, "Jours de semaine", COLOR_MAIN),
        (1.0, "Week-end", COLOR_ACCENT),
    ):
        subset = profile[profile["is_weekend"] == is_weekend]
        ax.plot(
            subset["hour"], subset["volume_moyen"],
            marker="o", markersize=4, label=label, color=color,
        )
    ax.axvspan(6, 9, color="#e0a800", alpha=0.12)
    ax.axvspan(15, 18, color="#e0a800", alpha=0.12)
    ax.set_xticks(range(0, 24))
    ax.set_xlabel("Heure de la journée")
    ax.set_ylabel("Volume moyen (véh./h)")
    ax.set_title("Profil horaire du trafic : deux pics en semaine")
    ax.legend()
    return _save(fig, "02_profil_horaire.png")


def plot_monthly(profile: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    ax.bar(profile["month"], profile["volume_moyen"], color=COLOR_MAIN, alpha=0.85)
    ax.set_xticks(range(1, 13))
    ax.set_xticklabels(
        ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
    )
    ax.set_xlabel("Mois")
    ax.set_ylabel("Volume moyen (véh./h)")
    ax.set_title("Saisonnalité du trafic")
    return _save(fig, "03_saisonnalite.png")


def plot_weather(profile: pd.DataFrame, volumes: pd.DataFrame) -> str:
    frequent = profile[profile["observations"] >= 100]
    top = frequent.head(10)[config.CATEGORICAL_COL].tolist()
    data = [
        volumes.loc[volumes[config.CATEGORICAL_COL] == condition, config.TARGET_COL]
        for condition in top
    ]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.boxplot(data, showfliers=False, patch_artist=True,
               boxprops={"facecolor": "#cddcec", "edgecolor": COLOR_MAIN})
    ax.set_xticks(range(1, len(top) + 1))
    ax.set_xticklabels(top)
    ax.set_ylabel("Volume horaire")
    ax.set_title("Impact des conditions météo principales")
    ax.tick_params(axis="x", rotation=25)
    return _save(fig, "04_meteo.png")


def plot_trend(trend: pd.DataFrame) -> str:
    # Reechantillonnage hebdomadaire complet : les semaines sans mesure
    # apparaissent en NaN, ce qui interrompt la courbe au lieu de relier
    # artificiellement les deux extremites d'un trou de collecte.
    series = (
        trend.set_index("semaine")["volume_moyen"]
        .asfreq("W-MON")
    )
    rolling = series.rolling(4, min_periods=4).mean()

    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.plot(series.index, series.values, color=COLOR_MAIN, linewidth=0.9,
            label="Volume moyen hebdomadaire")
    ax.plot(rolling.index, rolling.values, color=COLOR_ACCENT, linewidth=2.0,
            label="Moyenne glissante 4 semaines")
    ax.set_ylabel("Volume moyen (véh./h)")
    ax.set_title("Évolution du trafic sur la période 2012-2018")
    ax.legend(loc="upper left", fontsize=8)
    fig.autofmt_xdate()
    return _save(fig, "05_evolution_temporelle.png")


def plot_correlations(volumes: pd.DataFrame) -> str:
    columns = [
        config.TARGET_COL,
        "temp_c",
        "rain_1h",
        "snow_1h",
        "clouds_all",
        "hour",
        "is_weekend",
        "is_rush_hour",
        "is_holiday",
    ]
    corr = volumes[columns].corr()
    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    im = ax.imshow(corr, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(columns)))
    ax.set_xticklabels(columns, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(len(columns)))
    ax.set_yticklabels(columns, fontsize=8)
    for i in range(len(columns)):
        for j in range(len(columns)):
            ax.text(j, i, f"{corr.iloc[i, j]:.2f}", ha="center", va="center",
                    fontsize=7, color="black" if abs(corr.iloc[i, j]) < 0.6 else "white")
    ax.grid(False)
    ax.set_title("Corrélations linéaires (volume et variables explicatives)")
    fig.colorbar(im, ax=ax, shrink=0.8)
    return _save(fig, "06_correlations.png")


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def run(spark: SparkSession | None = None) -> dict:
    """Execute l'EDA complete et renvoie le resume ecrit sur disque."""
    spark = spark or config.build_spark("trafic-eda")
    banner("Analyse exploratoire et qualite des donnees")

    raw = spark.read.csv(str(config.RAW_CSV), header=True, schema=config.RAW_SCHEMA)
    quality = data_quality(raw)
    LOGGER.info(
        "Lignes brutes : %s | horodatages distincts : %s | couverture : %.1f %%",
        quality["lignes_brutes"],
        quality["horodatages_distincts"],
        quality["couverture_horaire_pct"],
    )

    cleaned = common.load_dataset(spark)
    train, _ = common.temporal_split(cleaned)
    thresholds = features.compute_congestion_thresholds(train)
    cleaned = features.add_congestion_label(cleaned, thresholds).cache()

    volumes = cleaned.select(
        config.TARGET_COL,
        config.CATEGORICAL_COL,
        "temp_c",
        "rain_1h",
        "snow_1h",
        "clouds_all",
        "hour",
        "is_weekend",
        "is_rush_hour",
        "is_holiday",
        "congestion_label",
    ).toPandas()

    hourly = hourly_profile(cleaned)
    monthly = monthly_profile(cleaned)
    weather = weather_profile(cleaned)
    trend = weekly_trend(cleaned)

    figures = {
        "distribution": plot_distribution(volumes[config.TARGET_COL], thresholds),
        "profil_horaire": plot_hourly(hourly),
        "saisonnalite": plot_monthly(monthly),
        "meteo": plot_weather(weather, volumes),
        "evolution": plot_trend(trend),
        "correlations": plot_correlations(volumes),
    }

    congestion_counts = {
        row["congestion_label"]: int(row["count"])
        for row in cleaned.groupBy("congestion_label").count().collect()
    }

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "qualite": quality,
        "lignes_apres_nettoyage": int(cleaned.count()),
        "seuils_congestion": thresholds,
        "repartition_congestion": congestion_counts,
        "profil_horaire": hourly.to_dict(orient="records"),
        "saisonnalite": monthly.to_dict(orient="records"),
        "meteo": weather.to_dict(orient="records"),
        "correlations": {
            column: round(float(volumes[[config.TARGET_COL, column]].corr().iloc[0, 1]), 4)
            for column in [
                "temp_c", "rain_1h", "snow_1h", "clouds_all", "hour",
                "is_weekend", "is_rush_hour", "is_holiday",
            ]
        },
        "figures": {name: str(config.FIGURES_DIR / file) for name, file in figures.items()},
    }
    path = write_json(summary, config.EDA_SUMMARY_JSON)
    LOGGER.info("Resume EDA ecrit : %s", path)

    cleaned.unpersist()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    run()


if __name__ == "__main__":
    main()
