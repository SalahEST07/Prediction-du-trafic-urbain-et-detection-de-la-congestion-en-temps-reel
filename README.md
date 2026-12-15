# Prédiction du trafic et détection de la congestion — I-94

Projet PySpark complet sur le jeu de données **Metro Interstate Traffic Volume**
(UCI Machine Learning Repository, identifiant 492) : analyse exploratoire,
prédiction du volume horaire, détection du niveau de congestion et suivi en
temps réel avec **Spark Structured Streaming**.

Le rapport détaillé (méthodologie, figures, analyse d'erreurs, limites) est
généré automatiquement dans [`reports/RAPPORT.md`](reports/RAPPORT.md) puis mis
en page dans [`report.pdf`](report.pdf) (13 pages, sommaire et figures). Une
présentation de soutenance de 18 diapositives est également fournie
(`reports/PRESENTATION.pptx`), ainsi que cinq carnets Jupyter exécutés dans
`notebooks/`.

---

## 1. Objectifs

1. **Comprendre** la dynamique du trafic (profils horaires, saisonnalité, météo).
2. **Prédire** le volume horaire à partir du calendrier et de la météo.
3. **Détecter** le niveau de congestion (Fluide / Dense / Congestionné).
4. **Suivre** ces indicateurs en continu et émettre des alertes.
5. **Évaluer** les modèles sur une période future jamais vue et discuter les
   limites de l'approche.

## 2. Jeu de données

Le fichier utilisé est **`Metro_Interstate_Traffic_Volume.csv`** (jeu UCI #492).
S'il est présent à la racine du projet, `src/ingest.py` le copie tel quel dans
`data/raw/` et l'utilise sans téléchargement (même empreinte SHA-256) ; sinon le
CSV est extrait de l'archive officielle.

| Caractéristique | Valeur |
| :--- | :--- |
| Source | UCI ML Repository, *Metro Interstate Traffic Volume* (#492) |
| Période | 2012-10-02 09:00 → 2018-09-30 23:00 |
| Lignes brutes | 48 204 |
| Horodatages distincts | 40 575 (77,2 % de couverture horaire) |
| Doublons horaires retirés | 7 629 |
| Variables | météo (température, pluie, neige, nuages, condition) + jours fériés + volume |

Anomalies traitées : 10 températures Kelvin invalides (repli à 15 °C), une pluie
aberrante à 9 831 mm/h plafonnée à 60 mm/h, colonne `holiday` où la chaîne
`"None"` signifie « jour normal ».

## 3. Résultats

### 3.1 Prédiction du volume (test temporel après le 2017-07-01)

| Modèle | RMSE | MAE | R² |
| :--- | ---: | ---: | ---: |
| Référence : moyenne du train | 1 979,4 | 1 733,3 | −0,001 |
| Régression linéaire | 755,6 | 579,1 | 0,854 |
| Forêt aléatoire | 495,5 | 313,6 | 0,937 |
| **Gradient Boosting (retenu)** | **459,8** | **273,6** | **0,946** |
| Gradient Boosting + historique (batch) | 285,8 | 183,4 | 0,979 |

Le modèle retenu réduit le RMSE de **76,8 %** par rapport à la référence naive.
Il n'utilise que le calendrier et la météo, donc il est applicable en temps réel.
La variante « + historique » (retards 1 h / 24 h / 168 h) est nettement plus
précise mais nécessite les volumes passés : elle sert d'expérience batch et de
borne supérieure, pas de modèle de production.

Qualité par segment (Gradient Boosting) : R² = 0,95 hors pointe, 0,92 le week-end,
0,49 aux heures de pointe — là où la variabilité non observée (incidents,
travaux, événements) pèse le plus.

### 3.2 Détection de la congestion (3 classes)

Seuils appris sur le train uniquement : `Dense ≥ 3 377` véh./h et
`Congestionné ≥ 5 495` véh./h (quantiles 50 % et 85 %).

| Modèle | Exactitude | F1 macro |
| :--- | ---: | ---: |
| Régression logistique | 0,833 | 0,833 |
| Arbre de décision | 0,910 | 0,910 |
| **Forêt aléatoire (retenu)** | **0,916** | **0,916** |

Classe la plus difficile : *Congestionné* (F1 0,86 ; précision 0,81), dont les
confusions se font avec *Dense* ; *Dense* a le rappel le plus faible (0,86).

## 4. Architecture du projet

```
.
├── notebooks/                    # 5 carnets Jupyter exécutés (01 → 05)
├── data/traffic.csv              # jeu de données livré (copie du CSV UCI)
├── models/                       # PipelineModel livrés (volume + congestion)
├── results/
│   ├── visualizations/           # 6 figures PNG
│   └── metrics/                  # métriques JSON (mêmes valeurs que le rapport)
├── report.pdf                    # rapport mis en page (13 pages)
├── src/
│   ├── config.py                 # chemins, schéma, features, session Spark
│   ├── utils.py                  # logs, chronomètre, lecture/écriture JSON
│   ├── ingest.py                 # téléchargement + validation du jeu UCI
│   ├── features.py               # nettoyage, features, seuils, pipeline ML
│   ├── eda.py                    # agrégations Spark + figures matplotlib
│   ├── models/
│   │   ├── common.py             # chargement, split temporel, métriques
│   │   ├── train_volume.py       # régression (linéaire, RF, GBT)
│   │   └── train_congestion.py   # classification (logit, arbre, RF)
│   ├── streaming/
│   │   ├── simulate_stream.py    # rejoue 2018 en NDJSON par lots
│   │   └── streaming_job.py      # prédiction + fenêtres + alertes
│   ├── accents.py                # accentuation du rapport publié
│   ├── batch_job.py              # orchestration complète
│   ├── report.py                 # génère reports/RAPPORT.md
│   └── slides.py                 # génère reports/PRESENTATION.pptx
├── scripts/                      # setup / batch / streaming / carnets / PDF / tests
├── tests/                        # tests unitaires (features, accentuation)
├── data/                         # répertoires générés (raw, processed, flux)
├── artifacts/models/             # PipelineModel produits par le pipeline
└── reports/                      # rapport Markdown/Word, métriques, figures, deck
```

Les carnets suivent le déroulé du projet : `01_data_understanding`,
`02_data_preprocessing_EDA`, `03_traffic_prediction`,
`04_congestion_detection`, `05_structured_streaming`. Ils importent les mêmes
modules que le pipeline (`src/features.py`, `src/models/common.py`, job de
streaming) : le code montré est celui qui produit les résultats.

Le **même code de features** (`src/features.py`) est utilisé à l'entraînement et
en streaming : c'est la garantie qu'il n'y a pas de décalage entre les deux
mondes (*training/serving skew*).

## 5. Installation

Prérequis : Windows, PowerShell, Python 3.11 à 3.13 (PySpark n'a pas de wheel
pour 3.14), connexion Internet pour le premier lancement.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
```

Le script :

1. crée un environnement virtuel **hors du dossier du projet**, dans
   `G:\trafic-venv` (chemin sans espace, voir §7) ;
2. installe PySpark 4.3, pandas, numpy, matplotlib, pyarrow, python-pptx,
   python-docx, nbformat/nbconvert/ipykernel, pytest ;
3. télécharge un **JDK 21 portable** dans `tools/jdk-21` (Spark 4 refuse Java 24+) ;
4. télécharge `winutils.exe` et `hadoop.dll` dans `tools/hadoop/bin`
   (nécessaires aux écritures Spark sous Windows) ;
5. utilise le CSV `Metro_Interstate_Traffic_Volume.csv` placé à la racine du
   projet, ou à défaut le télécharge et l'extrait depuis l'UCI.

Les dépendances sont aussi listées dans `requirements.txt` (et
`requirements-dev.txt` pour les tests).

## 6. Utilisation

```powershell
# Pipeline complet : ingestion, EDA, entraînement, évaluation, rapport
powershell -ExecutionPolicy Bypass -File scripts/run_batch.ps1

# Rapport seul, à partir des métriques déjà calculées
python -m src.batch_job --skip-eda --skip-training

# Démonstration temps réel (simulateur + job streaming, 3 minutes)
powershell -ExecutionPolicy Bypass -File scripts/run_streaming.ps1 -Duration 180 -Parquet

# Tests unitaires
powershell -ExecutionPolicy Bypass -File scripts/run_tests.ps1

# Présentation PowerPoint (18 diapositives), à partir des mêmes métriques
python -m src.slides

# Carnets Jupyter : régénération puis exécution avec sorties enregistrées
python scripts/build_notebooks.py
powershell -ExecutionPolicy Bypass -File scripts/run_notebooks.ps1

# Rapport PDF (Markdown -> DOCX mis en page -> PDF via Word)
python -m src.report
python scripts/build_report_pdf.py
```

Sorties produites :

| Fichier | Contenu |
| :--- | :--- |
| `report.pdf` | rapport mis en page (13 pages, sommaire automatique) |
| `reports/RAPPORT.md` | source du rapport complet en français |
| `reports/RAPPORT.docx` | version Word du rapport |
| `reports/PRESENTATION.pptx` | présentation de soutenance (18 diapositives) |
| `notebooks/*.ipynb` | 5 carnets exécutés (analyse → streaming) |
| `models/volume_pipeline` | `PipelineModel` Gradient Boosting livré |
| `models/congestion_pipeline` | `PipelineModel` Forêt aléatoire livré |
| `results/visualizations/*.png` | 6 figures d'analyse exploratoire |
| `results/metrics/*.json` | métriques de référence (régression, congestion) |
| `reports/figures/*.png` | mêmes figures, référencées par le rapport |
| `reports/metrics_regression.json` | métriques des modèles de volume |
| `reports/metrics_congestion.json` | métriques + matrices de confusion |
| `reports/congestion_thresholds.json` | seuils appris |
| `reports/predictions_volume.csv` | échantillon de prédictions vs réalité |
| `artifacts/models/volume_pipeline` | modèle réentraîné par le pipeline batch |
| `artifacts/models/congestion_pipeline` | classifieur réentraîné par le pipeline |

## 7. Choix techniques

- **Spark local** (`local[*]`) : le volume de données (40 k lignes) tient sur une
  machine, mais l'objectif est de valider une chaîne Big Data reproductible et
  extensible (Spark SQL, Spark ML, Structured Streaming).
- **Split temporel** au 2017-07-01 plutôt qu'aléatoire : un découpage aléatoire
  mettrait des heures futures dans l'apprentissage et surestimerait la qualité.
- **Seuils de congestion estimés sur le train** uniquement, pour éviter toute
  fuite d'information.
- **Modèle de production sans variable retardée** : en streaming, le volume de
  l'heure précédente n'est pas garanti disponible (trou de mesure, redémarrage).
- **Modèles à base d'arbres** : la relation heure → volume est fortement non
  linéaire (deux pics, creux nocturne), ce que la régression linéaire capture mal.
- **Sorties console + Parquet** en streaming : lisibilité pour la démonstration,
  persistance pour l'analyse des alertes.
- **pandas / matplotlib / PyArrow** (outils complémentaires) : les agrégations
  lourdes restent dans Spark ; pandas et matplotlib ne servent qu'à produire les
  figures du rapport à partir de résultats déjà réduits, et PyArrow accélère les
  conversions Spark ↔ pandas et la lecture des alertes Parquet.
- **Sources en ASCII, livrable accentué** : le code reste en ASCII pour la
  console Windows (cp1252) ; `src/accents.py` accentue le rapport publié avec un
  lexique fermé, en protégeant les blocs de code, les identifiants et les
  chemins d'images.
- **Tout sur le disque G:** (environnement virtuel, caches pip, temporaires
  Spark, artefacts) pour ne pas saturer le disque système.

### Particularités Windows rencontrées

- Spark lance ses *workers* Python avec une ligne de commande qui ne protège pas
  les espaces : un chemin `G:\big data` casse le worker. L'environnement virtuel
  est donc créé dans `G:\trafic-venv`, et `src/config.py` choisit
  automatiquement un interpréteur sans espace (`PYSPARK_PYTHON`).
- Le JDK système (Java 25) provoque `getSubject is not supported` avec Spark 4 :
  un JDK 21 embarqué est utilisé à la place.
- Sans `winutils.exe`, Hadoop échoue à écrire les modèles et les fichiers Parquet.

## 8. Traitement en continu

`src/streaming/simulate_stream.py` rejoue les observations 2018 triées par
horodatage, par lots de 60, en écrivant chaque lot de façon atomique (fichier
temporaire puis renommage) afin que Spark ne lise jamais un fichier incomplet.

`src/streaming/streaming_job.py` :

1. lit le flux NDJSON avec un schéma explicite ;
2. reconstruit les features calendaires/météo (même code que le batch) ;
3. applique le `PipelineModel` de volume, puis en déduit le niveau prévisionnel ;
4. applique le classifieur de congestion (les colonnes intermédiaires du premier
   pipeline sont supprimées avant, les deux pipelines embarquant leur propre
   préparation) ;
5. calcule l'erreur par rapport au volume mesuré quand il est présent ;
6. agrège par fenêtre glissante d'une heure (pas de 15 min) avec *watermark* de
   2 h ;
7. écrit le détail et la synthèse en console, et les alertes en Parquet.

Lors de la validation, le job a tourné 62 s, consommé 30 lots (1 800
observations) et écrit 170 alertes « Congestionné » en Parquet, avec des
prévisions proches du volume mesuré (par exemple 5 732 véh./h prédits pour
6 017 observés un matin de pointe).

## 9. Limites

- **Couverture incomplète** : 77 % des heures seulement (trou de collecte de
  septembre 2014 à mai 2015), ce qui pénalise les variables historiques.
- **Variables exogènes absentes** : incidents, travaux, événements, radars ne
  sont pas dans le jeu ; ils expliquent une large part du résidu, surtout aux
  heures de pointe.
- **Stationnarité** : un modèle entraîné jusqu'en 2017 est évalué sur 2017-2018 ;
  une dérive urbaine ou un changement d'infrastructure dégraderait les scores.
- **Seuils de congestion relatifs** : définis par quantiles, ils décrivent ce
  capteur et cette période, pas une norme absolue.
- **Streaming simulé** : le flux rejoue l'historique ; la latence et les pannes
  réelles d'un capteur ne sont pas reproduites.
- **Une seule route** : les conclusions ne se généralisent pas directement à
  l'ensemble d'un réseau.

## 10. Perspectives

- Intégrer des données externes (calendrier scolaire, travaux, météo prévisionnelle)
  et un modèle par horizon (J+1, H+1).
- Modéliser les séries temporelles : SARIMAX, Gradient Boosting sur retards,
  ou deep learning (LSTM/Temporal Fusion Transformer).
- Ajouter un seuil d'alerte calibré sur le coût métier (faux négatif vs fausse
  alerte) plutôt que sur des quantiles.
- Détecter les anomalies et la dérive du modèle (monitoring de la distribution
  des features, ré-entraînement automatique).
- Passer d'un cluster local à un vrai cluster (YARN/Kubernetes) avec Kafka en
  entrée et Delta Lake en stockage.

## 11. Reproductibilité

Toutes les métriques du rapport proviennent des fichiers JSON de `reports/`
(régénérés par `scripts/run_batch.ps1`). Les modèles sont sérialisés dans
`artifacts/models/` et rechargés tels quels par le job de streaming, ce qui
garantit que les résultats affichés sont bien ceux des modèles livrés.

Les cinq carnets de `notebooks/` sont exécutés avec les sorties enregistrées :
ils recalculent les mêmes seuils (3 377 et 5 495 véh./h), réentraînent les
modèles et rejouent le flux avec `availableNow`, sans code différent du
pipeline. Le rapport PDF est produit à partir du Markdown par
`scripts/build_report_pdf.py` (mise en page Word puis export PDF), ce qui garde
une seule source de vérité pour les chiffres.
