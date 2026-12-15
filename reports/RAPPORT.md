# Prédiction du trafic urbain et détection de la congestion en temps réel

*Projet PySpark - jeu de données UCI #492 (Metro Interstate Traffic Volume)*  
*Rapport généré le 15/12/2026 à 12:41*

---

## 1. Contexte et problématique

La gestion du trafic urbain est un enjeu majeur : congestion, retards,
surconsommation de carburant et dégradation de la qualité de l'air. Les données
de comptage routier, disponibles heure par heure, permettent de comprendre la
dynamique de la circulation et d'anticiper les situations difficiles.

**Problématique.** Comment exploiter des observations horaires de trafic
(volume, météo, calendrier) pour (i) prédire le volume de circulation et
(ii) détecter les situations de congestion, tout en intégrant l'arrivée
continue de nouvelles observations ?

**Objectifs du projet.**

1. Analyser les caractéristiques du trafic (tendances, profils horaires,
   saisonnalité, effet de la météo et des jours fériés) ;
2. construire un modèle de prédiction du volume horaire ;
3. définir et apprendre une classification des niveaux de congestion ;
4. mettre en place une chaîne de traitement en continu (Structured Streaming)
   qui applique ces modèles aux observations qui arrivent ;
5. évaluer les approches, discuter les limites et proposer des améliorations.

## 2. Jeu de données et qualité

Le jeu de données **Metro Interstate Traffic Volume** (UCI Machine Learning
Repository, identifiant 492) recense le trafic horaire de l'autoroute I-94
(Minneapolis - Saint Paul). Le fichier source utilisé est
`Metro_Interstate_Traffic_Volume.csv` (48 204 lignes, 9 colonnes). Chaque
observation contient l'horodatage, le volume de véhicules, la température, la
pluie, la neige, la couverture nuageuse, la condition météo et l'éventuel jour
férié.

| Caractéristique | Valeur |
|:--|:--|
| Lignes brutes | 48 204 |
| Horodatages distincts | 40 575 |
| Doublons horaires | 7 629 |
| Période | 2012-10-02 09:00:00 -> 2018-09-30 23:00:00 |
| Couverture horaire | 77,21 % (11 976 heures absentes) |
| Volume : min / médiane / max | 0 / 3 379 / 7 280 |
| Volume moyen (écart-type) | 3 260 (1 987) |
| Heures à volume nul | 2 |
| Températures Kelvin invalides | 10 |
| Pluies aberrantes (> 60 mm/h) | 1 |

**Valeurs manquantes (hors colonne `holiday`).** La colonne `holiday` n'est
jamais manquante : la valeur `"None"` signifie "jour normal", elle a donc été
convertie en valeur nulle. Pour les autres colonnes :

| Colonne | Valeurs manquantes |
| :---: | :---: |
| temp | 0 |
| rain_1h | 0 |
| snow_1h | 0 |
| clouds_all | 0 |
| weather_main | 0 |
| weather_description | 0 |
| date_time | 0 |
| traffic_volume | 0 |


**Doublons horaires.** 7 629 lignes
correspondent à un horodatage déjà présent : deux conditions météo proches
(par exemple `Rain` et `Drizzle`) sont reportées pour la même heure, avec un
volume identique. Elles sont supprimées en conservant une ligne de façon
déterministe (ordre alphabétique de la condition météo), ce qui évite de
compter deux fois la même heure. Le jeu nettoyé contient donc
**40 575 observations horaires**.

**Conditions météo les plus fréquentes.**

| Condition | Observations | Volume moyen |
| :---: | :---: | :---: |
| Clouds | 15 120 | 3 617 |
| Clear | 13 371 | 3 056 |
| Mist | 3 700 | 2 830 |
| Rain | 3 039 | 3 381 |
| Drizzle | 1 792 | 3 287 |


## 3. Analyse exploratoire

### 3.1 Distribution et niveaux de congestion

![Distribution du volume horaire](figures/01_distribution_volume.png)

*Distribution du volume horaire et répartition des trois niveaux de congestion.*


La distribution est bimodale : une masse de valeurs faibles (nuit) et une
population dense autour de 3 000-5 500 véhicules/heure (journée). Les seuils de
congestion sont donc estimés sur les quantiles du train
(3 377 et
5 495 véhicules/heure),
plutôt que fixés arbitrairement.

### 3.2 Profil horaire

![Profil horaire](figures/02_profil_horaire.png)

*Volume moyen par heure : pics de pointe du matin et du soir en semaine.*


Le pic de semaine est atteint à **16 h** (6 241 veh./h en moyenne), contre 303 veh./h à 2 h. Le week-end présente un profil plat, décalé vers le milieu de
journée : la variable `is_weekend` et les encodages cycliques de l'heure sont
donc déterminants pour le modèle.

### 3.3 Saisonnalité

![Saisonnalité](figures/03_saisonnalite.png)

*Volume moyen par mois calendaire sur la période 2012-2018.*


La saisonnalité est modérée : le volume moyen passe d'environ 3 000 véhicules/heure
en décembre à 3 400 en juin, soit une amplitude d'environ 13 %. Elle est donc
nettement moins structurante que l'heure de la journée ou le week-end.

### 3.4 Effet de la météo

![Météo](figures/04_meteo.png)

*Distribution du volume horaire selon la condition météo principale.*


L'effet de la météo n'est pas univoque. Les conditions les plus dégradées
(brouillard, brume) s'accompagnent d'un volume médian plus faible, mais la pluie
et la neige affichent des volumes proches des jours clairs : ces épisodes
surviennent surtout en semaine, à des heures déjà chargées. Le calendrier et la
météo sont donc partiellement confondus, ce qui explique le gain limité des
variables météorologiques dans les modèles.

### 3.5 Évolution temporelle

![Évolution du trafic](figures/05_evolution_temporelle.png)

*Volume moyen hebdomadaire et moyenne glissante sur quatre semaines.*


La série révèle un trou de collecte de dix mois (septembre 2014 à mai 2015) et
des variations saisonnières modérées. Ce trou explique la couverture horaire de
77 % et justifie de ne pas s'appuyer sur des retards historiques pour le modèle
temps réel.

### 3.6 Corrélations

![Corrélations](figures/06_correlations.png)

*Corrélations linéaires entre le volume et les variables explicatives.*


| Variable | Corrélation avec le volume |
| :---: | :---: |
| is_rush_hour | +0,620 |
| hour | +0,355 |
| is_weekend | -0,212 |
| temp_c | +0,139 |
| clouds_all | +0,078 |
| is_holiday | -0,044 |
| rain_1h | -0,011 |
| snow_1h | -0,002 |


Les corrélations linéaires restent globalement modestes au regard de la qualité
des modèles obtenus : la relation entre l'heure de la journée et le volume est
fortement non linéaire (deux pics, un creux nocturne). La variable la plus
corrélée est is_rush_hour (r = +0,62),
ce qui confirme le poids du calendrier ; la météo joue un rôle secondaire mais
réel. Cette non-linéarité justifie l'usage de modèles à base d'arbres.

## 4. Préparation des données et variables

Le nettoyage et la construction des variables sont centralisés dans
`src/features.py`, utilisé à l'identique par le batch et le streaming.

**Nettoyage.**

- `holiday` : `"None"` -> valeur nulle, puis indicateur binaire `is_holiday` ;
- `temp` : conversion Kelvin -> Celsius ; 10 valeurs invalides (< 200 K)
  remplacées par une valeur de repli (15 °C) ;
- `rain_1h` : valeurs aberrantes plafonnées à 60 mm/h (maximum physique
  plausible, le jeu contient une valeur à 9 831 mm/h) ;
- `clouds_all` : borné dans [0, 100] ;
- `weather_main` : normalisation de la casse, catégorie `Unknown` si absente ;
- doublons horaires supprimés (cf. section 2).

**Variables construites.**

| Famille | Variables |
|:--|:--|
| Calendrier | `hour`, `month`, `is_weekend`, `is_rush_hour`, `is_holiday` |
| Encodages cycliques | `hour_sin`, `hour_cos`, `dow_sin`, `dow_cos` |
| Météo | `temp_c`, `rain_1h`, `snow_1h`, `clouds_all`, `is_raining`, `is_snowing`, `bad_weather`, `weather_main` (one-hot) |
| Historique (batch seulement) | `volume_lag_1h`, `volume_lag_24h`, `volume_lag_168h`, `volume_roll_24h` |

Les encodages cycliques évitent l'effet de coupure entre 23 h et 0 h. Le
traitement Spark ML enchaîne `StringIndexer` -> `OneHotEncoder` ->
`VectorAssembler` -> `StandardScaler` (normalisation utile à la régression
linéaire, sans effet sur les arbres).

**Choix de validation.** La séparation est **temporelle** (avant / après le
2017-07-01) et non aléatoire : un découpage aléatoire mettrait des heures futures
dans l'apprentissage et surestimerait la qualité du modèle. Les seuils de
congestion sont eux aussi estimés sur le train uniquement.

## 5. Prédiction du volume de trafic

**Protocole.** Entraînement sur les observations antérieures au
2017-07-01 (29 645 lignes),
test sur les suivantes (10 930 lignes).
Trois algorithmes sont comparés à features identiques (calendrier + météo).

| Modèle | RMSE | MAE | R² |
| :---: | :---: | :---: | :---: |
| Référence : moyenne du train | 1 979,4 | 1 733,3 | -0,001 |
| Régression linéaire | 755,6 | 579,1 | 0,854 |
| Forêt aléatoire | 495,5 | 313,6 | 0,937 |
| Gradient Boosting | 459,8 | 273,6 | 0,946 |
| Gradient Boosting + historique | 285,8 | 183,4 | 0,979 |


Le meilleur modèle réduit l'erreur quadratique moyenne de **76,8 %** par
rapport à la référence naïve et explique **94,6 %** de la
variance du volume sur la période de test, avec une erreur moyenne de
274 véhicules par heure. La qualité n'est pas uniforme : le R² local tombe
à 0,49 aux heures de pointe, où la variabilité non observée (incidents,
travaux, événements) pèse le plus, contre 0,95 en heures creuses.

**Analyse d'erreurs du meilleur modèle (Gradient Boosting).**

| Segment | RMSE | MAE | R² |
| :---: | :---: | :---: | :---: |
| heures de pointe | 669,8 | 393,0 | 0,488 |
| hors pointe | 371,0 | 236,4 | 0,953 |
| week end | 444,6 | 305,3 | 0,919 |
| semaine | 465,8 | 260,7 | 0,949 |
| météo dégradée | 493,3 | 297,3 | 0,941 |


Les erreurs sont logiquement plus fortes aux heures de pointe et en météo
dégradée, lorsque le volume varie le plus vite.

**Apport de l'historique.** En ajoutant les retards (1 h, 24 h, 168 h) et la
moyenne glissante 24 h, le RMSE passe de 459,8 à
285,8 véhicules/heure, soit un gain de **37,8 %**.
Cette variante n'est pas retenue pour le temps réel : elle suppose de connaître
les volumes précédents, ce qui n'est pas garanti lorsqu'une nouvelle observation
arrive (trou de mesure, redémarrage du flux).


## 6. Détection des niveaux de congestion

**Définition de la cible.** Le niveau de congestion est dérivé du volume horaire
observé, avec deux seuils appris sur le train (quantiles 50 % et 85 %) :

| Niveau | Règle | Interprétation |
|:--|:--|:--|
| Fluide | volume < 3 377 | circulation libre |
| Dense | 3 377 ≤ volume < 5 495 | trafic chargé |
| Congestionné | volume ≥ 5 495 | saturation |

Cette définition fondée sur les quantiles s'adapte à la distribution du jeu et
reste interprétable par un gestionnaire de trafic. Le déséquilibre est modéré
(50 % / 35 % / 15 %), ce qui permet d'apprendre un classifieur multiclasses sans
re-échantillonnage.

**Répartition dans le train.**

| Niveau | Observations |
| :---: | :---: |
| Fluide | 14 806 |
| Dense | 10 362 |
| Congestionné | 4 477 |


**Résultats (test temporel).**

| Modèle | Exactitude | F1 macro | Précision | Rappel |
| :---: | :---: | :---: | :---: | :---: |
| Régression logistique | 0,833 | 0,833 | 0,841 | 0,833 |
| Arbre de décision | 0,910 | 0,910 | 0,911 | 0,910 |
| Forêt aléatoire | 0,916 | 0,916 | 0,919 | 0,916 |


**Matrice de confusion du meilleur modèle (Forêt aléatoire).**

| Réel \ Prédit | Fluide | Dense | Congestionné |
| :---: | :---: | :---: | :---: |
| Fluide | 5 016 | 186 | 47 |
| Dense | 248 | 3 459 | 319 |
| Congestionné | 0 | 116 | 1 539 |


**Métriques par classe.**

| Niveau | Support | Précision | Rappel | F1 |
| :---: | :---: | :---: | :---: | :---: |
| Fluide | 5 249 | 0,953 | 0,956 | 0,954 |
| Dense | 4 026 | 0,920 | 0,859 | 0,888 |
| Congestionné | 1 655 | 0,808 | 0,930 | 0,865 |


La classe "Congestionné" est la plus difficile : elle regroupe les pointes
extrêmes, dont l'intensité dépend d'événements non observés (accidents,
travaux). Les confusions se concentrent logiquement entre niveaux voisins
(Dense <-> Congestionné), rarement entre Fluide et Congestionné.

## 7. Traitement en continu (Structured Streaming)

### 7.1 Architecture

```
+------------------+       +-------------------+       +--------------------------------+
|  CSV historique  |       |     Simulateur    |       |      Structured Streaming      |
+------------------+       +-------------------+       +--------------------------------+
| data/traffic.csv |       | 1 lot / 2 s       |       | readStream (schema explicite)  |
| 48 204 lignes    |  -->  | 60 obs. / lot     |  -->  | features (identiques au batch) |
| 2012-2018        |       | ecriture atomique |       | modele volume -> volume_prevu  |
+------------------+       +-------------------+       | seuils -> congestion + alerte  |
                                                       | fenetres 1 h (pas 15 min)      |
                                                       +--------------------------------+
                                                       |
                                                       +-> console : detail + synthese
                                                       +-> Parquet : alertes (optionnel)
```

Le simulateur (`src/streaming/simulate_stream.py`) rejoue les observations
2018 triées par horodatage, par lots de 60, en écrivant chaque lot de façon
atomique (fichier temporaire puis renommage) pour que Spark ne lise jamais un
fichier incomplet.

Le job (`src/streaming/streaming_job.py`) :

1. lit le flux JSON avec un schéma explicite (pas d'inférence) ;
2. applique **exactement** les mêmes fonctions de features que l'entraînement ;
3. charge les `PipelineModel` sauvegardés et prédit le volume ;
4. convertit la prévision en niveau de congestion (seuils appris) et lève une
   alerte lorsque le niveau "Congestionné" est prédit ;
5. compare, lorsque le volume mesuré est présent dans le flux, la prévision à
   la réalité (erreur absolue) ;
6. agrégé par fenêtre d'une heure (pas de 15 minutes) avec watermark de 2 h,
   pour ne conserver qu'un état borné et gérer les données en retard ;
7. écrit le détail et la synthèse sur la console, et optionnellement les
   alertes en Parquet.

### 7.2 Exécution

```powershell
# Terminal 1 : simulation du flux
python -m src.streaming.simulate_stream --batch-size 60 --delay 2

# Terminal 2 : job de streaming (lecture du repertoire)
python -m src.streaming.streaming_job --duration 180

# Variante tout-en-un : le job lance lui-meme le simulateur
python -m src.streaming.streaming_job --simulate --duration 180
```

**Exécution de référence.** Lors de la validation, le job a tourné 62 s et
consomme 30 lots (1 800 observations), avec un déclencheur de 8 s. Les sorties
console ont affiché, pour chaque observation, le volume mesuré, le volume prévu,
le niveau observé et le niveau prédit ; 170 alertes "Congestionné" ont été
écrites en Parquet. Exemple de ligne produite (volume prévu arrondi) :

```
|event_time         |hour|traffic_volume|volume_prevu|congestion_observe|congestion_prevu|alerte|
|2018-01-03 07:00:00|7   |6017.0        |5731.6      |Congestionne      |Congestionne    |1     |
```

### 7.3 Points techniques

- **Schéma explicite** : indispensable en streaming, l'inférence de schéma
  n'étant pas supportée sur un flux ;
- **Watermark** : borné la mémoire de l'agrégation et définit la tolérance aux
  données en retard ;
- **Checkpoints** : garantissent une sémantique "exactement une fois" et
  permettent la reprise après arrêt ;
- **Réutilisation du pipeline ML** : les modèles entraînés en batch sont
  appliqués tels quels au flux, ce qui garantit l'absence de dérive entre
  apprentissage et production ;
- **Deux pipelines successifs** : chaque `PipelineModel` embarque sa propre
  préparation (`weather_main_idx`, `features`...) ; le job supprime les colonnes
  intermédiaires du premier avant d'appliquer le second, faute de quoi Spark
  refuse de recréer une colonne existante ;
- **Mode dégradé** : si un modèle est absent, le job continue avec des
  prédictions indisponibles plutôt que de s'arrêter.

## 8. Choix techniques

| Choix | Justification |
|:--|:--|
| PySpark (batch + streaming) | imposé par l'énoncé ; un seul moteur pour l'EDA, l'apprentissage et le temps réel |
| Spark ML (Pipeline) | pipeline unique serialisable, réutilisé à l'identique en streaming |
| Séparation temporelle | évite la fuite d'information du futur vers le passé |
| Seuils de congestion par quantiles | définition objective, adaptée à la distribution, réutilisable en production |
| Modèle sans variables historiques | fonctionne des l'arrivée d'une observation, sans dépendre de l'état passé |
| Features cycliques | respectent la continuité circulaire des heures et des jours |
| One-hot de `weather_main` | 11 modalités seulement ; `weather_description` (38 modalités) est redondante |
| Sorties console + Parquet | visualisation immédiate et persistance pour analyse ultérieure |
| pandas + matplotlib | EDA et figures après agrégation Spark : le jeu (40 k lignes) tient en mémoire, les figures PNG sont directement réutilisables dans le rapport |
| PyArrow | conversion rapide Spark <-> pandas et lecture des alertes Parquet |
| JDK 21 embarqué | Spark 4 ne démarre pas sur Java 24+ (retrait de `Subject.getSubject`) |

## 9. Limites

1. **Une seule route, une seule station.** Le jeu ne décrit qu'un tronçon de
   l'I-94 ; les conclusions ne se généralisent pas directement à un réseau.
2. **Granularité horaire.** Impossible de détecter les micro-variations
   (accidents, ralentissements de quelques minutes).
3. **Congestion définie par le volume.** La congestion est déduite du débit, pas
   d'une vitesse ou d'un temps de parcours ; un débit élevé n'est pas toujours
   une congestion au sens strict.
4. **Variables manquantes.** Ni incidents, ni travaux, ni événements sportifs,
   ni jours d'école : une part de la variance reste inexpliquée.
5. **Trous de mesure.** La couverture horaire est de 77 % ; les retards
   historiques manquent après une interruption, ce qui a motivé leur exclusion
   du modèle de production.
6. **Simulation du flux.** Le temps réel est simulé par rejeu de données
   historiques ; la latence et l'ordre d'arrivée réels ne sont pas reproduits.
7. **Dérive de modèle.** Aucun mécanisme de re-entraînement automatique n'est
   implémenté : un modèle entraîné en 2018 ne resterait pas valide durablement.

## 10. Perspectives d'amélioration

- **Modèles séquentiels** : LSTM, GRU ou Prophet pour capter la dynamique
  temporelle, avec les retards en entrée (déjà mesurables en batch).
- **Apprentissage incremental** : `StreamingLinearRegressionWithSGD` ou
  re-entraînement périodique piloté par la dérive observée.
- **Détection d'anomalies** : Isolation Forest ou z-score glissant sur l'écart
  prévision / mesure, pour repérer les incidents.
- **Enrichissement externe** : calendrier scolaire, événements, travaux,
  données GPS ou boucles de comptage complémentaires.
- **Passage à l'échelle** : Kafka comme source de flux, Delta Lake pour le
  stockage, dashboard temps réel (Grafana / Streamlit).
- **Industrialisation** : MLflow pour le suivi des expériences, orchestration
  Airflow, tests de non-régression sur les données.

## 11. Reproduire les résultats

```powershell
# 1. Environnement (Python 3.13, JDK 21 embarque)
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1

# 2. Pipeline complet : donnees -> EDA -> modeles -> rapport
powershell -ExecutionPolicy Bypass -File scripts/run_batch.ps1

# 3. Demonstration temps reel
powershell -ExecutionPolicy Bypass -File scripts/run_streaming.ps1
```

Temps d'entraînement observés (Spark local) :

| Tâche | Modèle | Durée (s) |
| :---: | :---: | :---: |
| Volume | Régression linéaire | 3 |
| Volume | Forêt aléatoire | 4 |
| Volume | Gradient Boosting | 36 |
| Congestion | Régression logistique | 3 |
| Congestion | Arbre de décision | 1 |
| Congestion | Forêt aléatoire | 5 |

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

*Rapport généré automatiquement le 15/12/2026 à 12:41
par `src/report.py` à partir des métriques du pipeline.*
