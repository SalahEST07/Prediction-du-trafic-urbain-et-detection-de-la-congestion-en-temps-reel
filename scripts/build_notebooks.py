"""Genere les cinq carnets Jupyter du projet dans ``notebooks/``.

Les carnets sont construits par code pour rester synchronises avec le projet :

    python scripts/build_notebooks.py
    jupyter nbconvert --to notebook --execute --inplace notebooks/*.ipynb

Chaque carnet est autonome : il detecte la racine du projet, ajoute ``src`` au
``PYTHONPATH`` et utilise les memes modules que le pipeline batch/streaming.
"""

from __future__ import annotations

import platform
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOKS = ROOT / "notebooks"
KERNEL = "trafic-py"

BOOTSTRAP = """\
# --- Bootstrap : racine du projet, imports et encodage -------------------
import os
import sys
from pathlib import Path

import pandas as pd
from pyspark.sql import functions as F

ROOT = Path.cwd().resolve()
if ROOT.name == "notebooks":
    ROOT = ROOT.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYTHONPATH", str(ROOT))

DATA_CSV = ROOT / "data" / "traffic.csv"

print("Racine du projet :", ROOT)
print("Jeu de données   :", DATA_CSV, "| présent :", DATA_CSV.exists())
"""

SPARK = """\
from src import config

# Meme configuration que le pipeline batch (8 partitions de shuffle) afin que
# les seuils approxQuantile et les metriques soient identiques au rapport.
spark = config.build_spark("trafic-notebook")
spark
"""

STYLE = """\
%matplotlib inline
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams.update({
    "figure.dpi": 110,
    "figure.facecolor": "white",
    "axes.grid": True,
    "grid.alpha": 0.3,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
})

NAVY, BLUE, GOLD, RED = "#1f3864", "#2e75b6", "#e0a800", "#c0392b"
"""


def md(text: str) -> nbf.NotebookNode:
    return nbf.v4.new_markdown_cell(text.strip("\n"))


def code(text: str) -> nbf.NotebookNode:
    return nbf.v4.new_code_cell(text.strip("\n"))


def build(cells: list) -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook(cells=cells)
    nb.metadata["kernelspec"] = {
        "display_name": "Python 3 (Trafic I-94)",
        "language": "python",
        "name": KERNEL,
    }
    nb.metadata["language_info"] = {
        "name": "python",
        "version": platform.python_version(),
    }
    return nb


# --------------------------------------------------------------------------- #
# 01 - Compréhension des données
# --------------------------------------------------------------------------- #
NB1 = [
    md(
        """
# 01 · Compréhension des données

**Projet** : prédiction du trafic horaire et détection de la congestion sur
l'autoroute I-94 (jeu UCI #492, *Metro Interstate Traffic Volume*).

Ce carnet explore le fichier brut `data/traffic.csv` : structure, période
couverte, doublons et valeurs manquantes. Il motive les règles de nettoyage
appliquées dans le carnet 02 et dans `src/features.py`.
"""
    ),
    code(BOOTSTRAP),
    code(SPARK),
    md("## 1. Chargement du fichier brut"),
    code(
        """
from pyspark.sql import functions as F

raw = spark.read.csv(str(DATA_CSV), header=True, schema=config.RAW_SCHEMA)

print(f"Lignes   : {raw.count():,}".replace(",", " "))
print(f"Colonnes : {len(raw.columns)}")
raw.printSchema()
"""
    ),
    code("display(raw.limit(5).toPandas())"),
    md(
        """
Chaque ligne décrit **une heure de comptage** : volume de véhicules, conditions
météo (température en kelvin, pluie, neige, nuages, libellé), horodatage et
jour férié éventuel. La cible est `traffic_volume`.
"""
    ),
    md("## 2. Période et doublons d'horodatage"),
    code(
        """
stats = raw.select(
    F.date_format(F.min("date_time"), "yyyy-MM-dd HH:mm").alias("debut"),
    F.date_format(F.max("date_time"), "yyyy-MM-dd HH:mm").alias("fin"),
    F.count("*").alias("lignes"),
    F.countDistinct("date_time").alias("horodatages"),
).first()

print(f"Période            : {stats['debut']} -> {stats['fin']}")
print(f"Lignes brutes      : {stats['lignes']}")
print(f"Horodatages uniques: {stats['horodatages']}")
print(f"Lignes en trop     : {stats['lignes'] - stats['horodatages']}")
"""
    ),
    code(
        """
doublons = (
    raw.groupBy("date_time")
    .count()
    .filter(F.col("count") > 1)
    .orderBy(F.col("count").desc(), "date_time")
)
print("Horodatages présents plusieurs fois :", doublons.count())
display(doublons.limit(3).toPandas())

premier = doublons.select("date_time").first()["date_time"]
display(
    raw.filter(F.col("date_time") == premier)
    .select("date_time", "weather_main", "weather_description", "traffic_volume")
    .toPandas()
)
"""
    ),
    md(
        """
**Lecture.** Un même horodatage apparaît parfois deux fois : deux conditions
météo proches (`Rain` / `Drizzle`) sont reportées pour la même heure, avec un
volume **identique**. Compter ces deux lignes doublerait l'heure dans les
statistiques et pourrait placer le même instant dans l'apprentissage et le
test. Le carnet 02 ne conserve qu'une ligne par heure, de façon déterministe.
"""
    ),
    md("## 3. Valeurs manquantes"),
    code(
        """
manquantes = (
    raw.select([
        F.sum(F.col(c).isNull().cast("int")).alias(c) for c in raw.columns
    ])
    .toPandas()
    .T
    .rename(columns={0: "valeurs_manquantes"})
)
manquantes
"""
    ),
    md(
        """
La colonne `holiday` n'est jamais vide : la chaîne `"None"` signifie
« jour normal ». Elle sera convertie en valeur nulle puis en indicateur
binaire `is_holiday`. Les autres colonnes sont complètes.
"""
    ),
    md("## 4. Distribution du volume"),
    code(
        """
display(
    raw.select("traffic_volume")
    .summary("count", "mean", "stddev", "min", "25%", "50%", "75%", "max")
    .toPandas()
)
"""
    ),
    md(
        """
La distribution est **bimodale** : une masse de valeurs faibles la nuit et une
population dense en journée. Les deux heures à volume nul seront conservées
(elles correspondent à des fermetures) mais représentent une part négligeable.
"""
    ),
    md(
        """
## 5. Synthèse

| Constat | Conséquence |
|:--|:--|
| 48 204 lignes, 9 colonnes | volume suffisant pour valider une chaîne Spark |
| 40 575 horodatages distincts | 7 629 doublons à supprimer |
| Couverture 77,2 % | trou de collecte de 10 mois (sept. 2014 – mai 2015) |
| Aucune valeur manquante hors `holiday` | pas d'imputation lourde nécessaire |
| Température en kelvin | conversion en °C dans `src/features.py` |
| 11 conditions météo | encodage one-hot |
"""
    ),
    code("spark.stop()"),
]

# --------------------------------------------------------------------------- #
# 02 - Prétraitement et EDA
# --------------------------------------------------------------------------- #
NB2 = [
    md(
        """
# 02 · Prétraitement et analyse exploratoire

Ce carnet applique le nettoyage et construit les variables du modèle :
conversion Kelvin → Celsius, plafonnement des valeurs aberrantes, indicateurs
calendaires et météo, puis seuils de congestion appris **sur le train**.

Les figures sont également enregistrées dans `results/visualizations/`.
"""
    ),
    code(BOOTSTRAP),
    code(SPARK),
    code(STYLE),
    md("## 1. Nettoyage et dédoublonnage"),
    code(
        """
from src import features

raw = spark.read.csv(str(DATA_CSV), header=True, schema=config.RAW_SCHEMA)
print("Lignes brutes          :", raw.count())

enriched = features.add_features(raw)
clean = features.deduplicate(enriched).cache()
print("Après features         :", enriched.count())
print("Après dédoublonnage    :", clean.count())
print("Doublons supprimés     :", enriched.count() - clean.count())
"""
    ),
    code(
        """
display(
    clean.select(
        "event_time", "hour", "dayofweek", "month",
        "is_weekend", "is_rush_hour", "is_holiday", "temp_c",
    ).orderBy("event_time").limit(4).toPandas()
)
"""
    ),
    md(
        """
**Règles de nettoyage** (sans supprimer d'heures, pour ne pas casser la série) :

- températures < 200 K (10 valeurs, dont des 0 K) → repli neutre à 15 °C ;
- pluie aberrante (9 831 mm/h) → plafonnée à 60 mm/h ;
- `clouds_all` borné dans [0, 100] ;
- `holiday = "None"` → valeur nulle, puis `is_holiday` (0/1).

Les variables calendaires incluent aussi les encodages cycliques
`hour_sin/cos` et `dow_sin/cos`, qui évitent la coupure artificielle entre
23 h et 0 h.
"""
    ),
    code(
        """
display(
    clean.select("temp", "temp_k", "temp_c")
    .filter((F.col("temp") < 200) | (F.col("temp") > 315))
    .limit(5)
    .toPandas()
)
print("Jours fériés :", clean.filter(F.col("is_holiday") == 1).count())
"""
    ),
    md("## 2. Seuils de congestion appris sur le train"),
    code(
        """
from src.models import common

train_raw, test_raw = common.temporal_split(clean)
thresholds = features.compute_congestion_thresholds(train_raw)

print(f"Seuil Dense        : {thresholds['dense_threshold']:.0f} véh./h (q50)")
print(f"Seuil Congestionné : {thresholds['congested_threshold']:.0f} véh./h (q85)")
print(f"Train / test       : {train_raw.count()} / {test_raw.count()} lignes")

labeled = features.add_congestion_label(clean, thresholds).cache()
distribution = (
    labeled.groupBy("congestion_label")
    .count()
    .orderBy("count", ascending=False)
    .toPandas()
)
display(distribution)
"""
    ),
    md(
        """
Les seuils sont calculés **uniquement sur les observations antérieures au
2017-07-01** : la période de test ne participe pas à la définition des classes.
La répartition obtenue (≈ 50 / 35 / 15 %) est déséquilibrée mais reste
apprenable sans ré-échantillonnage.
"""
    ),
    md("## 3. Profil horaire"),
    code(
        """
profil = (
    labeled.groupBy("hour", "is_weekend")
    .agg(F.avg("traffic_volume").alias("volume_moyen"))
    .toPandas()
)
pivot = profil.pivot(index="hour", columns="is_weekend", values="volume_moyen")

fig, ax = plt.subplots(figsize=(9, 4))
ax.plot(pivot.index, pivot[0.0], marker="o", color=BLUE, label="Jours de semaine")
ax.plot(pivot.index, pivot[1.0], marker="o", color=RED, label="Week-end")
ax.set_title("Profil horaire du trafic : deux pics en semaine")
ax.set_xlabel("Heure de la journée")
ax.set_ylabel("Volume moyen (véh./h)")
ax.set_xticks(range(0, 24))
ax.legend(frameon=False)
plt.tight_layout()
plt.show()
"""
    ),
    md(
        """
**Lecture.** En semaine, deux pointes nettes (6–9 h et 15–18 h) encadrent un
plateau de journée ; le week-end est plat et décalé vers le milieu de journée.
Le calendrier est le signal dominant, ce qui justifie `hour`, `is_weekend` et
`is_rush_hour`.
"""
    ),
    md("## 4. Saisonnalité"),
    code(
        """
saison = (
    labeled.groupBy("month")
    .agg(F.avg("traffic_volume").alias("volume_moyen"))
    .orderBy("month")
    .toPandas()
)

fig, ax = plt.subplots(figsize=(9, 3.5))
ax.bar(saison["month"], saison["volume_moyen"], color=NAVY, width=0.7)
ax.set_xticks(range(1, 13))
ax.set_xticklabels(list("JFMAMJJASOND"))
ax.set_title("Saisonnalité du trafic")
ax.set_xlabel("Mois")
ax.set_ylabel("Volume moyen (véh./h)")
plt.tight_layout()
plt.show()
"""
    ),
    md(
        """
L'amplitude saisonnière est modérée (≈ 13 % entre décembre et juin) : très
inférieure à l'effet de l'heure ou du week-end. La variable `month` reste
utile mais secondaire.
"""
    ),
    md("## 5. Effet de la météo"),
    code(
        """
meteo = labeled.select("weather_main", "traffic_volume").toPandas()
ordre = (
    meteo.groupby("weather_main")["traffic_volume"]
    .median()
    .sort_values(ascending=False)
    .index
)
donnees = [meteo.loc[meteo["weather_main"] == w, "traffic_volume"].values for w in ordre]

fig, ax = plt.subplots(figsize=(9, 4))
ax.boxplot(donnees, showfliers=False, patch_artist=True,
           boxprops={"facecolor": "#dce6f1", "edgecolor": BLUE},
           medianprops={"color": GOLD, "linewidth": 2})
ax.set_xticks(range(1, len(ordre) + 1), list(ordre))
ax.set_title("Distribution du volume selon la condition météo")
ax.set_ylabel("Volume horaire")
ax.tick_params(axis="x", rotation=30)
plt.tight_layout()
plt.show()
"""
    ),
    md(
        """
L'effet météo n'est **pas univoque** : brouillard et brume ont des volumes
médians plus faibles, mais pluie et neige restent proches des jours clairs,
car ces épisodes surviennent surtout en semaine à des heures déjà chargées.
Calendrier et météo sont partiellement confondus : le gain des variables
météorologiques sera limité.
"""
    ),
    md("## 6. Corrélations avec le volume"),
    code(
        """
colonnes = [
    "traffic_volume", "is_rush_hour", "hour", "is_weekend", "is_holiday",
    "temp_c", "clouds_all", "rain_1h", "snow_1h",
]
corr = labeled.select(colonnes).toPandas().corr()["traffic_volume"]
corr = corr.drop("traffic_volume").sort_values()

fig, ax = plt.subplots(figsize=(8, 3.6))
couleurs = [RED if v < 0 else BLUE for v in corr.values]
ax.barh(corr.index, corr.values, color=couleurs)
ax.axvline(0, color="#555", linewidth=0.8)
ax.set_title("Corrélation linéaire avec le volume horaire")
ax.set_xlabel("Coefficient de Pearson")
plt.tight_layout()
plt.show()
"""
    ),
    code(
        """
fiche = ROOT / "results" / "visualizations" / "02_profil_horaire.png"
print("Figures de référence disponibles dans :", fiche.parent)
print(sorted(p.name for p in fiche.parent.glob("*.png")))
"""
    ),
    md(
        """
Les corrélations linéaires restent modestes (|r| < 0,63) alors que les modèles
expliquent plus de 94 % de la variance : la relation heure → volume est
fortement **non linéaire**. C'est ce qui motive l'usage d'arbres (forêt,
gradient boosting) plutôt qu'une régression linéaire seule.
"""
    ),
    code("clean.unpersist(); labeled.unpersist(); spark.stop()"),
]

# --------------------------------------------------------------------------- #
# 03 - Prédiction du volume
# --------------------------------------------------------------------------- #
NB3 = [
    md(
        """
# 03 · Prédiction du volume horaire

Trois régresseurs sont comparés sur un **découpage temporel strict** :

| Modèle | Rôle |
|:--|:--|
| Régression linéaire | référence interprétable |
| Forêt aléatoire | non linéarité, robustesse |
| Gradient Boosting | meilleure performance attendue |

Les features sont identiques (calendrier + météo, sans historique) afin que le
modèle reste utilisable en temps réel.
"""
    ),
    code(BOOTSTRAP),
    code(SPARK),
    code(STYLE),
    md("## 1. Séparation temporelle"),
    code(
        """
from src.models import common

df = common.load_dataset(spark, DATA_CSV)
train, test = common.temporal_split(df)

print(f"Train : {train.count()} lignes | Test : {test.count()} lignes")
print(
    "Train :",
    train.select(F.date_format(F.min("event_time"), "yyyy-MM-dd").alias("v")).first()["v"],
    "->",
    train.select(F.date_format(F.max("event_time"), "yyyy-MM-dd").alias("v")).first()["v"],
)
print(
    "Test  :",
    test.select(F.date_format(F.min("event_time"), "yyyy-MM-dd").alias("v")).first()["v"],
    "->",
    test.select(F.date_format(F.max("event_time"), "yyyy-MM-dd").alias("v")).first()["v"],
)
"""
    ),
    md(
        """
Un split aléatoire placerait 10 h en apprentissage et 11 h en test : les
heures voisines étant presque identiques, les scores seraient artificiellement
optimistes. Ici, le modèle est évalué sur une période **future jamais vue**
(juillet 2017 → septembre 2018).
"""
    ),
    md("## 2. Référence naïve"),
    code(
        """
import time

baseline = common.train_baseline_mean(train, test)
print(f"Référence (moyenne du train) : RMSE = {baseline['rmse']:.1f}")
print(f"Volume moyen prédit          : {baseline['prediction_constante']:.0f} véh./h")
"""
    ),
    md("## 3. Entraînement des trois modèles"),
    code(
        """
from src import features
from src.models.train_volume import build_models

resultats = []
modeles = {}

for nom, (estimateur, normaliser) in build_models().items():
    pipeline = features.build_pipeline(estimateur, scale=normaliser)
    debut = time.perf_counter()
    modele = pipeline.fit(train)
    predictions = modele.transform(test).cache()
    predictions.count()
    metriques = common.regression_metrics(predictions)
    predictions.unpersist()
    duree = time.perf_counter() - debut

    resultats.append({
        "Modèle": nom,
        "RMSE": metriques["rmse"],
        "MAE": metriques["mae"],
        "R2": metriques["r2"],
        "Entraînement (s)": round(duree, 1),
    })
    modeles[nom] = modele
    print(f"{nom:24s} RMSE={metriques['rmse']:7.1f}  R2={metriques['r2']:.3f}  ({duree:.0f} s)")

tableau = pd.DataFrame(resultats).sort_values("RMSE").reset_index(drop=True)
display(tableau.round(3))
"""
    ),
    code(
        """
fig, ax = plt.subplots(figsize=(8, 3.5))
barres = ax.bar(tableau["Modèle"], tableau["RMSE"], color=[NAVY, BLUE, GOLD])
ax.bar_label(barres, fmt="%.0f", padding=4, fontsize=10, fontweight="bold")
ax.set_title("RMSE sur la période de test (plus bas = mieux)")
ax.set_ylabel("RMSE (véh./h)")
ax.set_ylim(0, tableau["RMSE"].max() * 1.2)
plt.tight_layout()
plt.show()
"""
    ),
    md(
        """
**Résultats attendus** (test 2017-2018) : référence ≈ 1 979, linéaire ≈ 756,
forêt ≈ 496, gradient boosting ≈ 460. Le gain du GBT atteint **−76,8 %** de
RMSE par rapport à la moyenne, avec R² ≈ 0,946.
"""
    ),
    md("## 4. Modèle retenu et sauvegarde"),
    code(
        """
meilleur_nom = tableau.loc[0, "Modèle"]
meilleur_modele = modeles[meilleur_nom]
print("Meilleur modèle :", meilleur_nom)
print("Etapes du pipeline :")
for etape in meilleur_modele.stages:
    print("  -", etape.__class__.__name__)

common.save_pipeline(meilleur_modele, ROOT / "models" / "volume_pipeline")
"""
    ),
    md(
        """
Le `PipelineModel` sérialisé contient **toute** la préparation
(`StringIndexer`, `OneHotEncoder`, `VectorAssembler`) : le streaming rejoue
exactement les mêmes transformations, sans risque de décalage
apprentissage / production.
"""
    ),
    md("## 5. Prédictions sur quelques heures de test"),
    code(
        """
display(
    meilleur_modele.transform(test)
    .select(
        "event_time",
        F.col("traffic_volume").alias("volume_mesure"),
        F.round("prediction", 0).alias("volume_prevu"),
        "weather_main",
    )
    .orderBy("event_time")
    .limit(10)
    .toPandas()
)
"""
    ),
    md(
        """
L'analyse d'erreurs détaillée (heures de pointe, week-end, météo dégradée) est
produite par `src/models/train_volume.py` et reprise dans le rapport. Le R²
local tombe à ≈ 0,49 aux heures de pointe : la variabilité non observée
(incidents, travaux) y pèse davantage.
"""
    ),
    code("df.unpersist(); spark.stop()"),
]

# --------------------------------------------------------------------------- #
# 04 - Détection de la congestion
# --------------------------------------------------------------------------- #
NB4 = [
    md(
        """
# 04 · Détection des niveaux de congestion

La cible est dérivée du volume horaire observé, avec deux seuils appris sur le
train (quantiles 50 % et 85 %) :

| Niveau | Règle | Interprétation |
|:--|:--|:--|
| Fluide | volume < q50 | circulation libre |
| Dense | q50 ≤ volume < q85 | trafic chargé |
| Congestionné | volume ≥ q85 | saturation |

Trois classifieurs sont comparés : régression logistique, arbre de décision et
forêt aléatoire.
"""
    ),
    code(BOOTSTRAP),
    code(SPARK),
    code(STYLE),
    md("## 1. Étiquetage des observations"),
    code(
        """
from src import features
from src.models import common

df = common.load_dataset(spark, DATA_CSV)
train_raw, test_raw = common.temporal_split(df)

thresholds = features.compute_congestion_thresholds(train_raw)
print(f"q50 (Dense)        : {thresholds['dense_threshold']:.0f} véh./h")
print(f"q85 (Congestionné) : {thresholds['congested_threshold']:.0f} véh./h")

train = features.add_congestion_label(train_raw, thresholds).cache()
test = features.add_congestion_label(test_raw, thresholds).cache()

display(train.groupBy("congestion_label").count().orderBy("count", ascending=False).toPandas())
"""
    ),
    md(
        """
Les seuils sont estimés **sur le train uniquement** : aucune information de la
période de test ne participe à la définition des classes. La définition par
quantiles s'adapte à la distribution du capteur et reste interprétable pour un
gestionnaire de trafic.
"""
    ),
    md("## 2. Entraînement des classifieurs"),
    code(
        """
import time

from src.models.train_congestion import build_models

resultats = []
modeles = {}
matrices = {}

for nom, (estimateur, normaliser) in build_models().items():
    pipeline = features.build_pipeline(estimateur, scale=normaliser)
    debut = time.perf_counter()
    modele = pipeline.fit(train)
    predictions = modele.transform(test).cache()
    predictions.count()
    metriques = common.classification_metrics(predictions)
    matrice = common.confusion_matrix(predictions)
    par_classe = common.per_class_report(predictions)
    predictions.unpersist()
    duree = time.perf_counter() - debut

    resultats.append({
        "Modèle": nom,
        "Exactitude": metriques["accuracy"],
        "F1 macro": metriques["f1_macro"],
        "Entraînement (s)": round(duree, 1),
    })
    modeles[nom] = modele
    matrices[nom] = matrice
    print(f"{nom:24s} exactitude={metriques['accuracy']:.3f}  F1={metriques['f1_macro']:.3f}  ({duree:.0f} s)")

tableau = pd.DataFrame(resultats).sort_values("F1 macro", ascending=False).reset_index(drop=True)
display(tableau.round(3))
"""
    ),
    md("## 3. Matrice de confusion du meilleur modèle"),
    code(
        """
meilleur_nom = tableau.loc[0, "Modèle"]
meilleur_modele = modeles[meilleur_nom]
matrice = matrices[meilleur_nom]
labels = [config.CONGESTION_LABELS[i] for i in range(3)]

valeurs = np.array([[matrice[str(r)][str(c)] for c in range(3)] for r in range(3)])

fig, ax = plt.subplots(figsize=(5.6, 4.4))
image = ax.imshow(valeurs, cmap="Blues")
for r in range(3):
    for c in range(3):
        ax.text(c, r, f"{valeurs[r, c]:,}".replace(",", " "),
                ha="center", va="center", fontsize=11,
                color="white" if valeurs[r, c] > valeurs.max() * 0.45 else "#333")
ax.set_xticks(range(3), labels)
ax.set_yticks(range(3), labels)
ax.set_xlabel("Prédit")
ax.set_ylabel("Réel")
ax.set_title(f"Matrice de confusion — {meilleur_nom}")
plt.tight_layout()
plt.show()

print("Meilleur modèle :", meilleur_nom)
"""
    ),
    md(
        """
Les confusions se concentrent entre niveaux **voisins** (Dense ↔ Congestionné),
rarement entre Fluide et Congestionné. La classe Congestionné a la précision la
plus faible (≈ 0,81) mais un bon rappel (≈ 0,93) : le modèle manque peu de
saturations, au prix de quelques fausses alertes.
"""
    ),
    md("## 4. Métriques par classe"),
    code(
        """
predictions = meilleur_modele.transform(test).cache()
predictions.count()
rapport = common.per_class_report(predictions)
display(pd.DataFrame(rapport).T)
predictions.unpersist()
"""
    ),
    md("## 5. Sauvegarde du classifieur"),
    code(
        """
common.save_pipeline(meilleur_modele, ROOT / "models" / "congestion_pipeline")
print("Classifieur sauvegardé dans models/congestion_pipeline")
"""
    ),
    md(
        """
Le classifieur est un `PipelineModel` autonome (indexation, one-hot,
assemblage, forêt aléatoire). En production, le flux est étiqueté en continu
par ce modèle dans le carnet 05.
"""
    ),
    code("train.unpersist(); test.unpersist(); df.unpersist(); spark.stop()"),
]

# --------------------------------------------------------------------------- #
# 05 - Streaming structuré
# --------------------------------------------------------------------------- #
NB5 = [
    md(
        """
# 05 · Traitement en continu avec Structured Streaming

Le job de production (`src/streaming/streaming_job.py`) lit un répertoire de
fichiers JSON déposés par un simulateur, applique **les mêmes** features et
**les mêmes** `PipelineModel` que le batch, puis écrit les prédictions.

Ce carnet reproduit ce mécanisme sur un micro-lot : un flux de fichiers est lu
par `readStream`, enrichi, prédit, puis matérialisé dans un *memory sink* pour
affichage. Aucun code spécifique au temps réel n'est nécessaire : seules les
sources et les sinks changent.

Schéma :

```
data/traffic.csv (2018) --écriture JSON--> data/stream_demo/
        |
        v
readStream (schéma explicite) -> features -> PipelineModel volume
        -> niveau de congestion + alerte -> memory sink (affichage)
        -> agrégats par fenêtre (watermark 2 h)
```
"""
    ),
    code(BOOTSTRAP),
    code(SPARK),
    code(STYLE),
    md("## 1. Chargement des modèles et des seuils"),
    code(
        """
import json
import shutil

from pyspark.ml import PipelineModel
from src.streaming.streaming_job import (
    add_predictions,
    build_stream,
    prepare_features,
    windowed_monitoring,
)

thresholds = json.loads(
    (ROOT / "reports" / "congestion_thresholds.json").read_text(encoding="utf-8")
)
volume_model = PipelineModel.load(str(ROOT / "models" / "volume_pipeline"))
congestion_model = PipelineModel.load(str(ROOT / "models" / "congestion_pipeline"))

print("Seuil Dense        :", round(thresholds["dense_threshold"]))
print("Seuil Congestionné :", round(thresholds["congested_threshold"]))
print("Modèles chargés    : volume + congestion")
"""
    ),
    md("## 2. Simulation d'un flux (fichiers JSON)"),
    code(
        """
raw = spark.read.csv(str(DATA_CSV), header=True, schema=config.RAW_SCHEMA)

# On rejoue 120 heures de 2018, comme le fait le simulateur de démonstration.
flux = (
    raw.filter(F.col("date_time") >= F.lit("2018-01-01").cast("timestamp"))
    .orderBy("date_time")
    .limit(120)
)

demo_dir = ROOT / "data" / "stream_demo"
shutil.rmtree(demo_dir, ignore_errors=True)
flux.write.mode("overwrite").json(str(demo_dir))

fichiers = sorted(p.name for p in demo_dir.glob("*.json"))
print("Observations envoyées :", flux.count())
print("Fichiers JSON produits :", len(fichiers))
print(fichiers[:3])
"""
    ),
    md(
        """
En production, `src/streaming/simulate_stream.py` écrit un fichier toutes les
2 secondes (60 observations) de façon **atomique** (`.tmp` puis renommage),
pour que Spark ne lise jamais un fichier incomplet.
"""
    ),
    md("## 3. Lecture du flux, features et prédictions"),
    code(
        """
stream = build_stream(spark, demo_dir)
enriched = prepare_features(stream)
predictions = add_predictions(enriched, thresholds, volume_model, congestion_model)

print("Colonnes produites :")
print([c for c in predictions.columns if c in {
    "event_time", "traffic_volume", "volume_prevu",
    "congestion_observe", "congestion_prevu", "alerte",
}])
"""
    ),
    code(
        """
query = (
    predictions.writeStream
    .format("memory")
    .queryName("predictions_demo")
    .outputMode("append")
    .trigger(availableNow=True)
    .start()
)
query.awaitTermination()
print(query.status)
"""
    ),
    md("### Résultat du micro-lot"),
    code(
        """
display(spark.sql('''
    SELECT
        event_time,
        hour,
        weather_main,
        traffic_volume AS volume_mesure,
        ROUND(volume_prevu, 0) AS volume_prevu,
        congestion_observe,
        congestion_prevu,
        alerte
    FROM predictions_demo
    ORDER BY event_time
    LIMIT 12
''').toPandas())
"""
    ),
    code(
        """
spark.sql('''
    SELECT
        COUNT(*) AS observations,
        ROUND(AVG(erreur_absolue), 1) AS erreur_absolue_moyenne,
        SUM(alerte) AS alertes
    FROM predictions_demo
''').show()
"""
    ),
    md(
        """
Chaque ligne associe le volume mesuré (quand il est présent), le volume prévu,
le niveau observé et le niveau prédit. L'alerte vaut 1 lorsque le niveau prévu
est **Congestionné**.
"""
    ),
    md("## 4. Agrégats par fenêtre glissante"),
    code(
        """
fenetres = windowed_monitoring(predictions)
query_fenetres = (
    fenetres.writeStream
    .format("memory")
    .queryName("fenetres_demo")
    .outputMode("update")
    .trigger(availableNow=True)
    .start()
)
query_fenetres.awaitTermination()
print(query_fenetres.status)
"""
    ),
    code(
        """
display(spark.sql('''
    SELECT
        debut_fenetre,
        fin_fenetre,
        congestion_prevu,
        observations,
        volume_prevu_moyen,
        volume_observe_moyen,
        mae,
        alerte
    FROM fenetres_demo
    ORDER BY debut_fenetre
    LIMIT 12
''').toPandas())
"""
    ),
    md(
        """
Fenêtres d'une heure avec un pas de 15 minutes et un watermark de 2 heures :
l'état reste borné et les données légèrement en retard sont acceptées.
"""
    ),
    md(
        """
## 5. Démonstration complète (ligne de commande)

```powershell
# Tout-en-un : le job lance le simulateur, 30 lots de 60 observations
powershell -ExecutionPolicy Bypass -File scripts/run_streaming.ps1 -Duration 180 -Parquet

# Variante manuelle, deux terminaux
python -m src.streaming.simulate_stream --batch-size 60 --delay 2
python -m src.streaming.streaming_job --duration 180
```

Résultat de référence : **62 s**, **30 lots**, **1 800 observations**,
**170 alertes** « Congestionné » écrites en Parquet, sans erreur.
"""
    ),
    code("spark.stop()"),
]


def main() -> None:
    NOTEBOOKS.mkdir(parents=True, exist_ok=True)
    notebooks = {
        "01_data_understanding.ipynb": NB1,
        "02_data_preprocessing_EDA.ipynb": NB2,
        "03_traffic_prediction.ipynb": NB3,
        "04_congestion_detection.ipynb": NB4,
        "05_structured_streaming.ipynb": NB5,
    }
    for name, cells in notebooks.items():
        path = NOTEBOOKS / name
        nbf.write(build(cells), path)
        print(f"écrit : {path} ({len(cells)} cellules)")


if __name__ == "__main__":
    main()
