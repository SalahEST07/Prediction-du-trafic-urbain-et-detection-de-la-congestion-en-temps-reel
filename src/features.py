"""Nettoyage et construction des variables explicatives.

Le module est utilise a l'identique par le pipeline batch (entrainement,
evaluation) et par le traitement en continu (Structured Streaming) : les
features calculees au temps reel sont donc rigoureusement les memes que celles
vues pendant l'apprentissage.

Deux familles de variables sont distinguees :

* ``NUMERIC_FEATURES`` : calendrier + meteo, disponibles des l'arrivee d'une
  observation (utilisables en streaming) ;
* ``HISTORY_FEATURES`` : retards et moyenne glissante du volume, uniquement
  exploitables en batch car ils supposent de connaitre le passe.
"""

from __future__ import annotations

import math

from pyspark.ml import Pipeline
from pyspark.ml.feature import (
    OneHotEncoder,
    StandardScaler,
    StringIndexer,
    VectorAssembler,
)
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from . import config

TWO_PI = 2.0 * math.pi


# --------------------------------------------------------------------------- #
# 1. Nettoyage
# --------------------------------------------------------------------------- #
def clean_raw(df: DataFrame) -> DataFrame:
    """Nettoie les colonnes brutes, sans supprimer de ligne.

    * ``holiday`` : la chaine ``"None"`` signifie "jour normal" -> NULL ;
    * ``temp`` : temperatures Kelvin invalides (< 200 K) -> NULL, puis repli sur
      une valeur climatique moyenne (15 C) ;
    * ``rain_1h`` / ``snow_1h`` : valeurs aberrantes plafonnees ;
    * ``clouds_all`` : borne dans [0, 100] ;
    * ``weather_main`` : categorie normalisee, valeur "Unknown" si absente.
    """
    has_traffic = config.TARGET_COL in df.columns

    d = (
        df.withColumn("event_time", F.to_timestamp(F.col(config.TIMESTAMP_COL)))
        .withColumn(
            "weather_main",
            F.initcap(F.trim(F.coalesce(F.col("weather_main"), F.lit("unknown")))),
        )
        .withColumn(
            "holiday",
            F.when(
                F.col("holiday").isNull() | (F.col("holiday") == "None"),
                F.lit(None),
            ).otherwise(F.col("holiday")),
        )
        .withColumn(
            "temp_k",
            F.when(
                F.col("temp") < F.lit(config.TEMP_MIN_KELVIN), F.lit(None)
            ).otherwise(F.col("temp")),
        )
        .withColumn(
            "temp_c",
            F.coalesce(
                F.col("temp_k") - F.lit(273.15), F.lit(config.TEMP_FALLBACK_C)
            ),
        )
        .withColumn(
            "rain_1h",
            F.least(
                F.greatest(F.coalesce(F.col("rain_1h"), F.lit(0.0)), F.lit(0.0)),
                F.lit(config.RAIN_CLIP_MM),
            ),
        )
        .withColumn(
            "snow_1h",
            F.greatest(F.coalesce(F.col("snow_1h"), F.lit(0.0)), F.lit(0.0)),
        )
        .withColumn(
            "clouds_all",
            F.least(
                F.greatest(F.coalesce(F.col("clouds_all"), F.lit(0)).cast("double"),
                           F.lit(0.0)),
                F.lit(100.0),
            ),
        )
    )

    if has_traffic:
        d = d.withColumn(
            config.TARGET_COL,
            F.greatest(F.col(config.TARGET_COL).cast("double"), F.lit(0.0)),
        )
    return d


def deduplicate(df: DataFrame) -> DataFrame:
    """Supprime les doublons horaires (meme horodatage, meteo decrite deux fois).

    Dans le jeu UCI, un meme horodatage apparait parfois plusieurs fois car deux
    conditions meteo proches sont reportees alors que le volume est identique.
    On conserve la premiere ligne selon un ordre deterministe.
    """
    window = Window.partitionBy("event_time").orderBy(
        F.col("weather_main"), F.col("weather_description")
    )
    return (
        df.withColumn("_rn", F.row_number().over(window))
        .filter(F.col("_rn") == 1)
        .drop("_rn")
    )


# --------------------------------------------------------------------------- #
# 2. Variables calendaires et meteo
# --------------------------------------------------------------------------- #
def add_time_features(df: DataFrame) -> DataFrame:
    """Ajoute les variables de calendrier et leurs encodages cycliques."""
    return (
        df.withColumn("hour", F.hour("event_time"))
        .withColumn("dayofweek", F.dayofweek("event_time"))  # 1 = dimanche
        .withColumn("month", F.month("event_time"))
        .withColumn("day_of_month", F.dayofmonth("event_time"))
        .withColumn("year", F.year("event_time"))
        # week-end : samedi (7) et dimanche (1)
        .withColumn(
            "is_weekend", F.col("dayofweek").isin(1, 7).cast("double")
        )
        # heures de pointe en semaine : 6h-9h et 15h-18h
        .withColumn(
            "is_rush_hour",
            (
                F.col("dayofweek").between(2, 6)
                & (F.col("hour").between(6, 9) | F.col("hour").between(15, 18))
            ).cast("double"),
        )
        .withColumn(
            "hour_sin",
            F.sin(F.lit(TWO_PI) * F.col("hour") / F.lit(24.0)),
        )
        .withColumn(
            "hour_cos",
            F.cos(F.lit(TWO_PI) * F.col("hour") / F.lit(24.0)),
        )
        .withColumn(
            "dow_sin",
            F.sin(F.lit(TWO_PI) * (F.col("dayofweek") - F.lit(1)) / F.lit(7.0)),
        )
        .withColumn(
            "dow_cos",
            F.cos(F.lit(TWO_PI) * (F.col("dayofweek") - F.lit(1)) / F.lit(7.0)),
        )
        # Les jours feries sont une information binaire derivee de la colonne texte.
        .withColumn("is_holiday", F.col("holiday").isNotNull().cast("double"))
    )


def add_weather_features(df: DataFrame) -> DataFrame:
    """Transforme la meteo en indicateurs interpretables."""
    rainy = (
        (F.col("rain_1h") > 0)
        | F.col("weather_main").isin("Rain", "Drizzle", "Thunderstorm")
    )
    snowy = (F.col("snow_1h") > 0) | (F.col("weather_main") == "Snow")
    degraded = F.col("weather_main").isin(
        "Fog", "Mist", "Haze", "Smoke", "Squall", "Thunderstorm"
    )
    return (
        df.withColumn("is_raining", (rainy | snowy).cast("double"))
        .withColumn("is_snowing", snowy.cast("double"))
        .withColumn(
            "bad_weather", (rainy | snowy | degraded).cast("double")
        )
    )


def add_features(df: DataFrame) -> DataFrame:
    """Applique l'ensemble des transformations calendaires et meteo."""
    return add_weather_features(add_time_features(clean_raw(df)))


# --------------------------------------------------------------------------- #
# 3. Variables historiques (batch uniquement)
# --------------------------------------------------------------------------- #
def add_history_features(df: DataFrame) -> DataFrame:
    """Ajoute les retards 1h / 24h / 168h et la moyenne glissante 24h.

    Ces variables sont tres informatives mais supposent de connaitre les volumes
    precedents : elles ne sont donc utilisees que dans l'experience batch
    "avec historique", pas par le modele de production temps reel.
    """
    order = Window.orderBy("event_time")
    rolling = Window.orderBy("event_time").rowsBetween(-24, -1)
    return (
        df.withColumn(
            "volume_lag_1h", F.lag(config.TARGET_COL, 1).over(order)
        )
        .withColumn(
            "volume_lag_24h", F.lag(config.TARGET_COL, 24).over(order)
        )
        .withColumn(
            "volume_lag_168h", F.lag(config.TARGET_COL, 168).over(order)
        )
        .withColumn(
            "volume_roll_24h", F.avg(config.TARGET_COL).over(rolling)
        )
    )


# --------------------------------------------------------------------------- #
# 4. Niveaux de congestion
# --------------------------------------------------------------------------- #
def compute_congestion_thresholds(
    df: DataFrame,
    quantiles: tuple[float, float] = config.CONGESTION_QUANTILES,
) -> dict[str, float]:
    """Calcule les seuils de congestion a partir de la distribution du volume.

    On utilise deux quantiles : la mediane separe la circulation fluide de la
    circulation dense, le quantile 0.85 isole les episodes de congestion.
    Les seuils sont estimes sur le train uniquement (pas de fuite de donnees).
    """
    low_q, high_q = quantiles
    dense, congested = df.approxQuantile(config.TARGET_COL, [low_q, high_q], 0.001)
    return {
        "dense_threshold": float(dense),
        "congested_threshold": float(congested),
        "quantiles": [float(low_q), float(high_q)],
    }


def add_congestion_label(
    df: DataFrame, thresholds: dict[str, float]
) -> DataFrame:
    """Ajoute ``congestion_level`` (0/1/2) et ``congestion_label`` (texte)."""
    dense = float(thresholds["dense_threshold"])
    congested = float(thresholds["congested_threshold"])

    level = (
        F.when(F.col(config.TARGET_COL) >= F.lit(congested), F.lit(2))
        .when(F.col(config.TARGET_COL) >= F.lit(dense), F.lit(1))
        .otherwise(F.lit(0))
    )
    label = (
        F.when(F.col(config.TARGET_COL) >= F.lit(congested), F.lit(config.CONGESTION_LABELS[2]))
        .when(F.col(config.TARGET_COL) >= F.lit(dense), F.lit(config.CONGESTION_LABELS[1]))
        .otherwise(F.lit(config.CONGESTION_LABELS[0]))
    )
    return (
        df.withColumn("congestion_level", level.cast("int"))
        .withColumn("congestion_label", label)
    )


def congestion_label_from_level(level_col: str) -> F.Column:
    """Convertit une prediction numerique (0/1/2) en libelle lisible."""
    return (
        F.when(F.col(level_col) == 2, F.lit(config.CONGESTION_LABELS[2]))
        .when(F.col(level_col) == 1, F.lit(config.CONGESTION_LABELS[1]))
        .otherwise(F.lit(config.CONGESTION_LABELS[0]))
    )


# --------------------------------------------------------------------------- #
# 5. Pipeline de preparation ML
# --------------------------------------------------------------------------- #
def build_preprocessing_stages(
    numeric_features: list[str] | None = None,
    categorical_features: list[str] | None = None,
    scale: bool = True,
) -> list:
    """Construit les etapes Spark ML de mise en forme des features.

    Les etapes sont volontairement sans etat appris autre que les indexeurs et
    l'encodeur : elles peuvent donc etre rejouees sur un flux temps reel.
    """
    numeric_features = list(numeric_features or config.NUMERIC_FEATURES)
    categorical_features = list(categorical_features or config.CATEGORICAL_FEATURES)

    stages: list = []
    encoded_cols: list[str] = []
    for column in categorical_features:
        index_col = f"{column}_idx"
        ohe_col = f"{column}_ohe"
        stages.append(
            StringIndexer(
                inputCol=column,
                outputCol=index_col,
                handleInvalid="keep",
                stringOrderType="alphabetAsc",
            )
        )
        stages.append(
            OneHotEncoder(
                inputCol=index_col,
                outputCol=ohe_col,
                handleInvalid="keep",
                dropLast=True,
            )
        )
        encoded_cols.append(ohe_col)

    stages.append(
        VectorAssembler(
            inputCols=numeric_features + encoded_cols,
            # Les arbres n'ont pas besoin de normalisation : le vecteur assemble
            # devient directement le vecteur de features.
            outputCol="features_raw" if scale else "features",
            handleInvalid="keep",
        )
    )
    if scale:
        stages.append(
            StandardScaler(
                inputCol="features_raw",
                outputCol="features",
                withMean=True,
                withStd=True,
            )
        )
    return stages


def build_pipeline(
    model,
    numeric_features: list[str] | None = None,
    categorical_features: list[str] | None = None,
    scale: bool = True,
) -> Pipeline:
    """Pipeline complet : preparation des features puis estimateur."""
    stages = build_preprocessing_stages(
        numeric_features=numeric_features,
        categorical_features=categorical_features,
        scale=scale,
    )
    return Pipeline(stages=stages + [model])
