"""Generation automatique du rapport d'analyse (Markdown).

Le rapport est construit a partir des artefacts produits par le pipeline :
``reports/eda_summary.json``, ``reports/metrics_regression.json`` et
``reports/metrics_congestion.json``. Il reprend la structure attendue dans
l'enonce du projet (probleme, approche, etapes, choix, experimentations,
resultats, limites, perspectives) et cite les figures generees.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from . import accents, config
from .utils import read_json

REPORT_PATH = config.REPORTS_DIR / "RAPPORT.md"


# --------------------------------------------------------------------------- #
# Helpers de mise en forme
# --------------------------------------------------------------------------- #
def _fmt(value, digits: int = 1) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")
    if isinstance(value, int):
        return f"{value:,}".replace(",", " ")
    return str(value)


def _n(value: float, digits: int = 1) -> str:
    """Nombre au format francais (espace insecable de milliers, virgule)."""
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def _signe(value: float, digits: int = 1) -> str:
    """Nombre signe au format francais (+0,62 / -0,21)."""
    return f"{value:+,.{digits}f}".replace(",", " ").replace(".", ",")


def _table(headers: list[str], rows: list[list[str]], align: str | None = None) -> str:
    if not rows:
        return "_Aucune donnee disponible._\n"
    align = align or ("-" * 3)
    header = "| " + " | ".join(headers) + " |"
    separator = "| " + " | ".join(
        f":{align}:" if i else f":{align}:" for i in range(len(headers))
    ) + " |"
    body = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    return f"{header}\n{separator}\n{body}\n"


def _image(name: str, alt: str, caption: str) -> str:
    return f"![{alt}](figures/{name})\n\n*{caption}*\n"


# --------------------------------------------------------------------------- #
# Sections
# --------------------------------------------------------------------------- #
def _section_contexte() -> str:
    return """## 1. Contexte et problematique

La gestion du trafic urbain est un enjeu majeur : congestion, retards,
surconsommation de carburant et degradation de la qualite de l'air. Les donnees
de comptage routier, disponibles heure par heure, permettent de comprendre la
dynamique de la circulation et d'anticiper les situations difficiles.

**Problematique.** Comment exploiter des observations horaires de trafic
(volume, meteo, calendrier) pour (i) predire le volume de circulation et
(ii) detecter les situations de congestion, tout en integrant l'arrivee
continue de nouvelles observations ?

**Objectifs du projet.**

1. Analyser les caracteristiques du trafic (tendances, profils horaires,
   saisonnalite, effet de la meteo et des jours feries) ;
2. construire un modele de prediction du volume horaire ;
3. definir et apprendre une classification des niveaux de congestion ;
4. mettre en place une chaine de traitement en continu (Structured Streaming)
   qui applique ces modeles aux observations qui arrivent ;
5. evaluer les approches, discuter les limites et proposer des ameliorations.
"""


def _section_donnees(eda: dict | None) -> str:
    if not eda:
        return (
            "## 2. Jeu de donnees\n\n"
            "_Section a completer : executer d'abord `python -m src.eda`._\n"
        )

    quality = eda["qualite"]
    volume = quality["volume"]
    missing = quality["valeurs_manquantes"]
    missing_rows = [[col, _fmt(val, 0)] for col, val in missing.items()]

    top_weather = eda.get("meteo", [])[:5]
    weather_rows = [
        [
            row[config.CATEGORICAL_COL],
            _fmt(row["observations"], 0),
            _fmt(row["volume_moyen"], 0),
        ]
        for row in top_weather
    ]

    return f"""## 2. Jeu de donnees et qualite

Le jeu de donnees **Metro Interstate Traffic Volume** (UCI Machine Learning
Repository, identifiant 492) recense le trafic horaire de l'autoroute I-94
(Minneapolis - Saint Paul). Le fichier source utilise est
`Metro_Interstate_Traffic_Volume.csv` (48 204 lignes, 9 colonnes). Chaque
observation contient l'horodatage, le volume de vehicules, la temperature, la
pluie, la neige, la couverture nuageuse, la condition meteo et l'eventuel jour
ferie.

| Caracteristique | Valeur |
|:--|:--|
| Lignes brutes | {_fmt(quality['lignes_brutes'], 0)} |
| Horodatages distincts | {_fmt(quality['horodatages_distincts'], 0)} |
| Doublons horaires | {_fmt(quality['doublons_horaires'], 0)} |
| Periode | {quality['periode']['debut']} -> {quality['periode']['fin']} |
| Couverture horaire | {_n(quality['couverture_horaire_pct'], 2)} % ({_fmt(quality['heures_manquantes'], 0)} heures absentes) |
| Volume : min / mediane / max | {_fmt(volume['min'], 0)} / {_fmt(volume['quantiles']['q50'], 0)} / {_fmt(volume['max'], 0)} |
| Volume moyen (ecart-type) | {_fmt(volume['moyenne'], 0)} ({_fmt(volume['ecart_type'], 0)}) |
| Heures a volume nul | {_fmt(volume['zeros'], 0)} |
| Temperatures Kelvin invalides | {_fmt(quality['anomalies']['temperatures_kelvin_invalides'], 0)} |
| Pluies aberrantes (> {config.RAIN_CLIP_MM:.0f} mm/h) | {_fmt(quality['anomalies']['pluies_superieures_au_seuil'], 0)} |

**Valeurs manquantes (hors colonne `holiday`).** La colonne `holiday` n'est
jamais manquante : la valeur `"None"` signifie "jour normal", elle a donc ete
convertie en valeur nulle. Pour les autres colonnes :

{_table(["Colonne", "Valeurs manquantes"], missing_rows)}

**Doublons horaires.** {_fmt(quality['doublons_horaires'], 0)} lignes
correspondent a un horodatage deja present : deux conditions meteo proches
(par exemple `Rain` et `Drizzle`) sont reportees pour la meme heure, avec un
volume identique. Elles sont supprimees en conservant une ligne de facon
deterministe (ordre alphabetique de la condition meteo), ce qui evite de
compter deux fois la meme heure. Le jeu nettoye contient donc
**{_fmt(eda['lignes_apres_nettoyage'], 0)} observations horaires**.

**Conditions meteo les plus frequentes.**

{_table(["Condition", "Observations", "Volume moyen"], weather_rows)}
"""


def _section_eda(eda: dict | None) -> str:
    if not eda:
        return ""
    correlations = eda.get("correlations", {})
    ordered = sorted(correlations.items(), key=lambda kv: abs(kv[1]), reverse=True)
    corr_rows = [[name, _signe(value, 3)] for name, value in ordered]

    hourly = eda.get("profil_horaire", [])
    weekdays = [r for r in hourly if r["is_weekend"] == 0.0]
    peak = max(weekdays, key=lambda r: r["volume_moyen"]) if weekdays else None
    low = min(weekdays, key=lambda r: r["volume_moyen"]) if weekdays else None
    peak_text = (
        f"Le pic de semaine est atteint a **{int(peak['hour'])} h** "
        f"({_fmt(peak['volume_moyen'], 0)} veh./h en moyenne), contre "
        f"{_fmt(low['volume_moyen'], 0)} veh./h a {int(low['hour'])} h."
        if peak and low
        else ""
    )

    return f"""## 3. Analyse exploratoire

### 3.1 Distribution et niveaux de congestion

{_image('01_distribution_volume.png', 'Distribution du volume horaire',
        'Distribution du volume horaire et repartition des trois niveaux de congestion.')}

La distribution est bimodale : une masse de valeurs faibles (nuit) et une
population dense autour de 3 000-5 500 vehicules/heure (journee). Les seuils de
congestion sont donc estimes sur les quantiles du train
({_fmt(eda['seuils_congestion']['dense_threshold'], 0)} et
{_fmt(eda['seuils_congestion']['congested_threshold'], 0)} vehicules/heure),
plutot que fixes arbitrairement.

### 3.2 Profil horaire

{_image('02_profil_horaire.png', 'Profil horaire',
        'Volume moyen par heure : pics de pointe du matin et du soir en semaine.')}

{peak_text} Le week-end presente un profil plat, decale vers le milieu de
journee : la variable `is_weekend` et les encodages cycliques de l'heure sont
donc determinants pour le modele.

### 3.3 Saisonnalite

{_image('03_saisonnalite.png', 'Saisonnalite',
        'Volume moyen par mois calendaire sur la periode 2012-2018.')}

La saisonnalite est moderee : le volume moyen passe d'environ 3 000 vehicules/heure
en decembre a 3 400 en juin, soit une amplitude d'environ 13 %. Elle est donc
nettement moins structurante que l'heure de la journee ou le week-end.

### 3.4 Effet de la meteo

{_image('04_meteo.png', 'Meteo',
        'Distribution du volume horaire selon la condition meteo principale.')}

L'effet de la meteo n'est pas univoque. Les conditions les plus degradees
(brouillard, brume) s'accompagnent d'un volume median plus faible, mais la pluie
et la neige affichent des volumes proches des jours clairs : ces episodes
surviennent surtout en semaine, a des heures deja chargees. Le calendrier et la
meteo sont donc partiellement confondus, ce qui explique le gain limite des
variables meteorologiques dans les modeles.

### 3.5 Evolution temporelle

{_image('05_evolution_temporelle.png', 'Evolution du trafic',
        'Volume moyen hebdomadaire et moyenne glissante sur quatre semaines.')}

La serie revele un trou de collecte de dix mois (septembre 2014 a mai 2015) et
des variations saisonnieres moderees. Ce trou explique la couverture horaire de
77 % et justifie de ne pas s'appuyer sur des retards historiques pour le modele
temps reel.

### 3.6 Correlations

{_image('06_correlations.png', 'Correlations',
        'Correlations lineaires entre le volume et les variables explicatives.')}

{_table(['Variable', 'Correlation avec le volume'], corr_rows)}

Les correlations lineaires restent globalement modestes au regard de la qualite
des modeles obtenus : la relation entre l'heure de la journee et le volume est
fortement non lineaire (deux pics, un creux nocturne). La variable la plus
correlee est {_fmt(ordered[0][0]) if ordered else '-'} (r = {_signe(ordered[0][1] if ordered else 0.0, 2)}),
ce qui confirme le poids du calendrier ; la meteo joue un role secondaire mais
reel. Cette non-linearite justifie l'usage de modeles a base d'arbres.
"""


def _section_preparation() -> str:
    return """## 4. Preparation des donnees et variables

Le nettoyage et la construction des variables sont centralises dans
`src/features.py`, utilise a l'identique par le batch et le streaming.

**Nettoyage.**

- `holiday` : `"None"` -> valeur nulle, puis indicateur binaire `is_holiday` ;
- `temp` : conversion Kelvin -> Celsius ; 10 valeurs invalides (< 200 K)
  remplacees par une valeur de repli (15\u00a0°C) ;
- `rain_1h` : valeurs aberrantes plafonnees a 60 mm/h (maximum physique
  plausible, le jeu contient une valeur a 9 831 mm/h) ;
- `clouds_all` : borne dans [0, 100] ;
- `weather_main` : normalisation de la casse, categorie `Unknown` si absente ;
- doublons horaires supprimes (cf. section 2).

**Variables construites.**

| Famille | Variables |
|:--|:--|
| Calendrier | `hour`, `month`, `is_weekend`, `is_rush_hour`, `is_holiday` |
| Encodages cycliques | `hour_sin`, `hour_cos`, `dow_sin`, `dow_cos` |
| Meteo | `temp_c`, `rain_1h`, `snow_1h`, `clouds_all`, `is_raining`, `is_snowing`, `bad_weather`, `weather_main` (one-hot) |
| Historique (batch seulement) | `volume_lag_1h`, `volume_lag_24h`, `volume_lag_168h`, `volume_roll_24h` |

Les encodages cycliques evitent l'effet de coupure entre 23 h et 0 h. Le
traitement Spark ML enchaine `StringIndexer` -> `OneHotEncoder` ->
`VectorAssembler` -> `StandardScaler` (normalisation utile a la regression
lineaire, sans effet sur les arbres).

**Choix de validation.** La separation est **temporelle** (avant / apres le
{cutoff}) et non aleatoire : un decoupage aleatoire mettrait des heures futures
dans l'apprentissage et surestimerait la qualite du modele. Les seuils de
congestion sont eux aussi estimes sur le train uniquement.
""".replace("{cutoff}", config.CUTOFF_DATE)


def _section_volume(volume: dict | None) -> str:
    if not volume:
        return (
            "## 5. Prediction du volume de trafic\n\n"
            "_Section a completer : executer `python -m src.models.train_volume`._\n"
        )

    rows = [
        [
            "Reference : moyenne du train",
            _fmt(volume["baseline_moyenne"]["rmse"]),
            _fmt(volume["baseline_moyenne"]["mae"]),
            _n(volume['baseline_moyenne']['r2'], 3),
        ]
    ]
    for model in volume["models"]:
        if "rmse" not in model:
            continue
        rows.append(
            [
                model["name"],
                _fmt(model["rmse"]),
                _fmt(model["mae"]),
                _n(model['r2'], 3),
            ]
        )
    history = volume.get("history_experiment")
    if history:
        rows.append(
            [
                "Gradient Boosting + historique",
                _fmt(history["rmse"]),
                _fmt(history["mae"]),
                _n(history['r2'], 3),
            ]
        )

    best = next(
        (m for m in volume["models"] if m["name"] == volume["best_model"]), None
    )
    segment_rows = []
    if best:
        for segment, metrics in best.get("by_segment", {}).items():
            segment_rows.append(
                [
                    segment.replace("_", " "),
                    _fmt(metrics["rmse"]),
                    _fmt(metrics["mae"]),
                    _n(metrics['r2'], 3),
                ]
            )

    gain = best_r2 = rush_r2 = offpeak_r2 = 0.0
    best_mae = "-"
    if best:
        baseline_rmse = volume["baseline_moyenne"]["rmse"]
        gain = 100 * (1 - best["rmse"] / baseline_rmse) if baseline_rmse else 0.0
        best_r2 = best["r2"]
        best_mae = _fmt(best["mae"], 0)
        segments = best.get("by_segment", {})
        rush_r2 = segments.get("heures_de_pointe", {}).get("r2", 0.0)
        offpeak_r2 = segments.get("hors_pointe", {}).get("r2", 0.0)

    history_text = ""
    if history and best:
        gain_hist = 100 * (1 - history["rmse"] / best["rmse"])
        history_text = f"""
**Apport de l'historique.** En ajoutant les retards (1 h, 24 h, 168 h) et la
moyenne glissante 24 h, le RMSE passe de {_fmt(best['rmse'])} a
{_fmt(history['rmse'])} vehicules/heure, soit un gain de **{_n(gain_hist)} %**.
Cette variante n'est pas retenue pour le temps reel : elle suppose de connaitre
les volumes precedents, ce qui n'est pas garanti lorsqu'une nouvelle observation
arrive (trou de mesure, redemarrage du flux).
"""

    return f"""## 5. Prediction du volume de trafic

**Protocole.** Entrainement sur les observations anterieures au
{volume['split']['cutoff']} ({_fmt(volume['split']['train_rows'], 0)} lignes),
test sur les suivantes ({_fmt(volume['split']['test_rows'], 0)} lignes).
Trois algorithmes sont compares a features identiques (calendrier + meteo).

{_table(['Modele', 'RMSE', 'MAE', 'R²'], rows)}

Le meilleur modele reduit l'erreur quadratique moyenne de **{_n(gain)} %** par
rapport a la reference naive et explique **{_n(best_r2 * 100)} %** de la
variance du volume sur la periode de test, avec une erreur moyenne de
{best_mae} vehicules par heure. La qualite n'est pas uniforme : le R² local tombe
a {_n(rush_r2, 2)} aux heures de pointe, ou la variabilite non observee (incidents,
travaux, evenements) pese le plus, contre {_n(offpeak_r2, 2)} en heures creuses.

**Analyse d'erreurs du meilleur modele ({volume['best_model']}).**

{_table(['Segment', 'RMSE', 'MAE', 'R²'], segment_rows)}

Les erreurs sont logiquement plus fortes aux heures de pointe et en meteo
degradee, lorsque le volume varie le plus vite.
{history_text}
"""


def _section_congestion(congestion: dict | None) -> str:
    if not congestion:
        return (
            "## 6. Detection de la congestion\n\n"
            "_Section a completer : executer `python -m src.models.train_congestion`._\n"
        )

    thresholds = congestion["label_definition"]["thresholds"]
    labels = {
        int(key): value
        for key, value in congestion["label_definition"]["labels"].items()
    }
    distribution = congestion.get("train_distribution", {})
    dist_rows = [
        [labels[key], _fmt(distribution.get(labels[key], 0), 0)]
        for key in sorted(labels)
    ]

    rows = []
    for model in congestion["models"]:
        if "accuracy" not in model:
            continue
        rows.append(
            [
                model["name"],
                _n(model['accuracy'], 3),
                _n(model['f1_macro'], 3),
                _n(model['precision_weighted'], 3),
                _n(model['recall_weighted'], 3),
            ]
        )

    best = next(
        (m for m in congestion["models"] if m["name"] == congestion["best_model"]),
        None,
    )
    matrix_md = ""
    per_class_md = ""
    if best:
        matrix = best["confusion_matrix"]
        matrix_rows = []
        for actual in range(3):
            row = [labels[actual]]
            row.extend(_fmt(matrix[str(actual)][str(pred)], 0) for pred in range(3))
            matrix_rows.append(row)
        matrix_md = _table(
            ["Reel \\ Predit", labels[0], labels[1], labels[2]], matrix_rows
        )
        per_class = best["per_class"]
        per_class_md = _table(
            ["Niveau", "Support", "Precision", "Rappel", "F1"],
            [
                [
                    name,
                    _fmt(per_class["support"].get(name, 0), 0),
                    _n(per_class['precision'].get(name, 0), 3),
                    _n(per_class['recall'].get(name, 0), 3),
                    _n(per_class['f1'].get(name, 0), 3),
                ]
                for name in config.CONGESTION_ORDER
            ],
        )

    return f"""## 6. Detection des niveaux de congestion

**Definition de la cible.** Le niveau de congestion est derive du volume horaire
observe, avec deux seuils appris sur le train (quantiles 50 % et 85 %) :

| Niveau | Regle | Interpretation |
|:--|:--|:--|
| Fluide | volume < {_fmt(thresholds['dense_threshold'], 0)} | circulation libre |
| Dense | {_fmt(thresholds['dense_threshold'], 0)} ≤ volume < {_fmt(thresholds['congested_threshold'], 0)} | trafic charge |
| Congestionne | volume ≥ {_fmt(thresholds['congested_threshold'], 0)} | saturation |

Cette definition fondee sur les quantiles s'adapte a la distribution du jeu et
reste interpretable par un gestionnaire de trafic. Le desequilibre est modere
(50 % / 35 % / 15 %), ce qui permet d'apprendre un classifieur multiclasses sans
re-echantillonnage.

**Repartition dans le train.**

{_table(['Niveau', 'Observations'], dist_rows)}

**Resultats (test temporel).**

{_table(['Modele', 'Exactitude', 'F1 macro', 'Precision', 'Rappel'], rows)}

**Matrice de confusion du meilleur modele ({congestion['best_model']}).**

{matrix_md}

**Metriques par classe.**

{per_class_md}

La classe "Congestionne" est la plus difficile : elle regroupe les pointes
extrêmes, dont l'intensite depend d'evenements non observes (accidents,
travaux). Les confusions se concentrent logiquement entre niveaux voisins
(Dense <-> Congestionne), rarement entre Fluide et Congestionne.
"""


def _boite(titre: str, lignes: list[str]) -> list[str]:
    """Dessine une boite ASCII de largeur fixe (alignement garanti)."""
    contenu = max(len(titre), *(len(ligne) for ligne in lignes))
    largeur = contenu + 4
    bord = "+" + "-" * (largeur - 2) + "+"
    return [
        bord,
        "| " + titre.center(contenu) + " |",
        bord,
        *("| " + ligne.ljust(contenu) + " |" for ligne in lignes),
        bord,
    ]


def _schema_streaming() -> str:
    """Schema d'architecture du flux, aligne par calcul des largeurs."""
    source = _boite("CSV historique", ["data/traffic.csv", "48 204 lignes", "2012-2018"])
    simu = _boite("Simulateur", ["1 lot / 2 s", "60 obs. / lot", "ecriture atomique"])
    spark = _boite(
        "Structured Streaming",
        [
            "readStream (schema explicite)",
            "features (identiques au batch)",
            "modele volume -> volume_prevu",
            "seuils -> congestion + alerte",
            "fenetres 1 h (pas 15 min)",
        ],
    )

    hauteur = max(len(source), len(simu), len(spark))
    for boite in (source, simu, spark):
        boite.extend([" " * len(boite[0])] * (hauteur - len(boite)))

    fleche = "  -->  "
    vide = " " * len(fleche)
    millieu = hauteur // 2
    lignes = [
        f"{g}{fleche if index == millieu else vide}{m}{fleche if index == millieu else vide}{d}".rstrip()
        for index, (g, m, d) in enumerate(zip(source, simu, spark))
    ]

    retrait = " " * (len(source[0]) + len(fleche) + len(simu[0]) + len(fleche))
    lignes.append(retrait + "|")
    lignes.append(retrait + "+-> console : detail + synthese")
    lignes.append(retrait + "+-> Parquet : alertes (optionnel)")
    return "\n".join(lignes)


def _section_streaming() -> str:
    return f"""## 7. Traitement en continu (Structured Streaming)

### 7.1 Architecture

```
{_schema_streaming()}
```

Le simulateur (`src/streaming/simulate_stream.py`) rejoue les observations
2018 triees par horodatage, par lots de 60, en ecrivant chaque lot de facon
atomique (fichier temporaire puis renommage) pour que Spark ne lise jamais un
fichier incomplet.

Le job (`src/streaming/streaming_job.py`) :

1. lit le flux JSON avec un schema explicite (pas d'inference) ;
2. applique **exactement** les memes fonctions de features que l'entrainement ;
3. charge les `PipelineModel` sauvegardes et predit le volume ;
4. convertit la prevision en niveau de congestion (seuils appris) et leve une
   alerte lorsque le niveau "Congestionne" est predit ;
5. compare, lorsque le volume mesure est present dans le flux, la prevision a
   la realite (erreur absolue) ;
6. agrege par fenetre d'une heure (pas de 15 minutes) avec watermark de 2 h,
   pour ne conserver qu'un etat borne et gerer les donnees en retard ;
7. ecrit le detail et la synthese sur la console, et optionnellement les
   alertes en Parquet.

### 7.2 Execution

```powershell
# Terminal 1 : simulation du flux
python -m src.streaming.simulate_stream --batch-size 60 --delay 2

# Terminal 2 : job de streaming (lecture du repertoire)
python -m src.streaming.streaming_job --duration 180

# Variante tout-en-un : le job lance lui-meme le simulateur
python -m src.streaming.streaming_job --simulate --duration 180
```

**Execution de reference.** Lors de la validation, le job a tourne 62 s et
consomme 30 lots (1 800 observations), avec un declencheur de 8 s. Les sorties
console ont affiche, pour chaque observation, le volume mesure, le volume prevu,
le niveau observe et le niveau predit ; 170 alertes "Congestionne" ont ete
ecrites en Parquet. Exemple de ligne produite (volume prevu arrondi) :

```
|event_time         |hour|traffic_volume|volume_prevu|congestion_observe|congestion_prevu|alerte|
|2018-01-03 07:00:00|7   |6017.0        |5731.6      |Congestionne      |Congestionne    |1     |
```

### 7.3 Points techniques

- **Schema explicite** : indispensable en streaming, l'inference de schema
  n'etant pas supportee sur un flux ;
- **Watermark** : borne la memoire de l'agregation et definit la tolerance aux
  donnees en retard ;
- **Checkpoints** : garantissent une semantique "exactement une fois" et
  permettent la reprise apres arret ;
- **Reutilisation du pipeline ML** : les modeles entraines en batch sont
  appliques tels quels au flux, ce qui garantit l'absence de derive entre
  apprentissage et production ;
- **Deux pipelines successifs** : chaque `PipelineModel` embarque sa propre
  preparation (`weather_main_idx`, `features`...) ; le job supprime les colonnes
  intermediaires du premier avant d'appliquer le second, faute de quoi Spark
  refuse de recreer une colonne existante ;
- **Mode degrade** : si un modele est absent, le job continue avec des
  predictions indisponibles plutot que de s'arreter.
"""


def _section_choix() -> str:
    return """## 8. Choix techniques

| Choix | Justification |
|:--|:--|
| PySpark (batch + streaming) | impose par l'enonce ; un seul moteur pour l'EDA, l'apprentissage et le temps reel |
| Spark ML (Pipeline) | pipeline unique serialisable, reutilise a l'identique en streaming |
| Separation temporelle | evite la fuite d'information du futur vers le passe |
| Seuils de congestion par quantiles | definition objective, adaptee a la distribution, reutilisable en production |
| Modele sans variables historiques | fonctionne des l'arrivee d'une observation, sans dependre de l'etat passe |
| Features cycliques | respectent la continuite circulaire des heures et des jours |
| One-hot de `weather_main` | 11 modalites seulement ; `weather_description` (38 modalites) est redondante |
| Sorties console + Parquet | visualisation immediate et persistance pour analyse ulterieure |
| pandas + matplotlib | EDA et figures apres agregation Spark : le jeu (40 k lignes) tient en memoire, les figures PNG sont directement reutilisables dans le rapport |
| PyArrow | conversion rapide Spark <-> pandas et lecture des alertes Parquet |
| JDK 21 embarque | Spark 4 ne demarre pas sur Java 24+ (retrait de `Subject.getSubject`) |
"""


def _section_limites() -> str:
    return """## 9. Limites

1. **Une seule route, une seule station.** Le jeu ne decrit qu'un troncon de
   l'I-94 ; les conclusions ne se generalisent pas directement a un reseau.
2. **Granularite horaire.** Impossible de detecter les micro-variations
   (accidents, ralentissements de quelques minutes).
3. **Congestion definie par le volume.** La congestion est deduite du debit, pas
   d'une vitesse ou d'un temps de parcours ; un debit eleve n'est pas toujours
   une congestion au sens strict.
4. **Variables manquantes.** Ni incidents, ni travaux, ni evenements sportifs,
   ni jours d'ecole : une part de la variance reste inexpliquee.
5. **Trous de mesure.** La couverture horaire est de 77 % ; les retards
   historiques manquent apres une interruption, ce qui a motive leur exclusion
   du modele de production.
6. **Simulation du flux.** Le temps reel est simule par rejeu de donnees
   historiques ; la latence et l'ordre d'arrivee reels ne sont pas reproduits.
7. **Derive de modele.** Aucun mecanisme de re-entrainement automatique n'est
   implemente : un modele entraine en 2018 ne resterait pas valide durablement.
"""


def _section_perspectives() -> str:
    return """## 10. Perspectives d'amelioration

- **Modeles sequentiels** : LSTM, GRU ou Prophet pour capter la dynamique
  temporelle, avec les retards en entree (deja mesurables en batch).
- **Apprentissage incremental** : `StreamingLinearRegressionWithSGD` ou
  re-entrainement periodique pilote par la derive observee.
- **Detection d'anomalies** : Isolation Forest ou z-score glissant sur l'ecart
  prevision / mesure, pour reperer les incidents.
- **Enrichissement externe** : calendrier scolaire, evenements, travaux,
  donnees GPS ou boucles de comptage complementaires.
- **Passage a l'echelle** : Kafka comme source de flux, Delta Lake pour le
  stockage, dashboard temps reel (Grafana / Streamlit).
- **Industrialisation** : MLflow pour le suivi des experiences, orchestration
  Airflow, tests de non-regression sur les donnees.
"""


def _section_reproduction(volume: dict | None, congestion: dict | None) -> str:
    rows = []
    for label, payload in (("Volume", volume), ("Congestion", congestion)):
        if not payload:
            continue
        for model in payload.get("models", []):
            seconds = model.get("train_seconds")
            rows.append([label, model["name"], _fmt(seconds, 0) if seconds else "-"])
    timing_md = ""
    if rows:
        timing_md = (
            "\nTemps d'entrainement observes (Spark local) :\n\n"
            + _table(["Tache", "Modele", "Duree (s)"], rows)
        )

    return f"""## 11. Reproduire les resultats

```powershell
# 1. Environnement (Python 3.13, JDK 21 embarque)
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1

# 2. Pipeline complet : donnees -> EDA -> modeles -> rapport
powershell -ExecutionPolicy Bypass -File scripts/run_batch.ps1

# 3. Demonstration temps reel
powershell -ExecutionPolicy Bypass -File scripts/run_streaming.ps1
```
{timing_md}
**Arborescence du projet.**

```
src/
  config.py              configuration, session Spark, chemins
  ingest.py              telechargement et validation du jeu de donnees
  features.py            nettoyage, variables, seuils de congestion
  eda.py                 analyse exploratoire + figures
  batch_job.py           orchestration du pipeline batch
  report.py              generation de ce rapport
  models/
    common.py            chargement, separation, metriques, persistance
    train_volume.py      regression du volume (3 modeles + historique)
    train_congestion.py  classification des niveaux de congestion
  streaming/
    simulate_stream.py   rejeu du jeu de donnees en flux JSON
    streaming_job.py     job Structured Streaming (predictions + agregats)
reports/                 figures, metriques JSON, ce rapport
artifacts/               modeles entraines, checkpoints, entrepots Spark
data/                    donnees brutes, flux simule, sorties
```

---

*Rapport genere automatiquement le {datetime.now().strftime('%d/%m/%Y a %H:%M')}
par `src/report.py` a partir des metriques du pipeline.*
"""


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def generate_report(output: Path | None = None) -> Path:
    """Assemble le rapport Markdown a partir des artefacts disponibles."""
    eda = read_json(config.EDA_SUMMARY_JSON)
    volume = read_json(config.REGRESSION_METRICS_JSON)
    congestion = read_json(config.CONGESTION_METRICS_JSON)

    parts = [
        "# Prediction du trafic urbain et detection de la congestion en temps reel",
        "",
        f"*Projet PySpark - jeu de donnees UCI #492 (Metro Interstate Traffic Volume)*  ",
        f"*Rapport genere le {datetime.now().strftime('%d/%m/%Y a %H:%M')}*",
        "",
        "---",
        "",
        _section_contexte(),
        _section_donnees(eda),
        _section_eda(eda),
        _section_preparation(),
        _section_volume(volume),
        _section_congestion(congestion),
        _section_streaming(),
        _section_choix(),
        _section_limites(),
        _section_perspectives(),
        _section_reproduction(volume, congestion),
    ]

    path = Path(output or REPORT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Les sources restent en ASCII (console cp1252) ; le livrable publie est
    # accentue par un lexique ferme, sans jamais toucher aux blocs de code.
    path.write_text(accents.accentuer("\n".join(parts)), encoding="utf-8")
    return path


def main() -> None:
    path = generate_report()
    print(f"Rapport ecrit : {path}")


if __name__ == "__main__":
    main()
