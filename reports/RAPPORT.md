# Prediction du trafic urbain et detection de la congestion en temps reel

*Projet PySpark - jeu de donnees UCI #492 (Metro Interstate Traffic Volume)*  
*Rapport genere le 14/12/2026 a 17:44*

---

## 1. Contexte et problematique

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

## 2. Jeu de donnees et qualite

Le jeu de donnees **Metro Interstate Traffic Volume** (UCI Machine Learning
Repository, identifiant 492) recense le trafic horaire de l'autoroute I-94
(Minneapolis - Saint Paul). Le fichier source utilise est
`Metro_Interstate_Traffic_Volume.csv` (48 204 lignes, 9 colonnes). Chaque
observation contient l'horodatage, le volume de vehicules, la temperature, la
pluie, la neige, la couverture nuageuse, la condition meteo et l'eventuel jour
ferie.

| Caracteristique | Valeur |
|:--|:--|
| Lignes brutes | 48 204 |
| Horodatages distincts | 40 575 |
| Doublons horaires | 7 629 |
| Periode | 2012-10-02 09:00:00 -> 2018-09-30 23:00:00 |
| Couverture horaire | 77.21 % (11 976 heures absentes) |
| Volume : min / mediane / max | 0 / 3 379 / 7 280 |
| Volume moyen (ecart-type) | 3 260 (1 987) |
| Heures a volume nul | 2 |
| Temperatures Kelvin invalides | 10 |
| Pluies aberrantes (> 60 mm/h) | 1 |

**Valeurs manquantes (hors colonne `holiday`).** La colonne `holiday` n'est
jamais manquante : la valeur `"None"` signifie "jour normal", elle a donc ete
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
correspondent a un horodatage deja present : deux conditions meteo proches
(par exemple `Rain` et `Drizzle`) sont reportees pour la meme heure, avec un
volume identique. Elles sont supprimees en conservant une ligne de facon
deterministe (ordre alphabetique de la condition meteo), ce qui evite de
compter deux fois la meme heure. Le jeu nettoye contient donc
**40 575 observations horaires**.

**Conditions meteo les plus frequentes.**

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

*Distribution du volume horaire et repartition des trois niveaux de congestion.*


La distribution est bimodale : une masse de valeurs faibles (nuit) et une
population dense autour de 3 000-5 500 vehicules/heure (journee). Les seuils de
congestion sont donc estimes sur les quantiles du train
(3 377 et
5 495 vehicules/heure),
plutot que fixes arbitrairement.

### 3.2 Profil horaire

![Profil horaire](figures/02_profil_horaire.png)

*Volume moyen par heure : pics de pointe du matin et du soir en semaine.*


Le pic de semaine est atteint a **16 h** (6 241 veh./h en moyenne), contre 303 veh./h a 2 h. Le week-end presente un profil plat, decale vers le milieu de
journee : la variable `is_weekend` et les encodages cycliques de l'heure sont
donc determinants pour le modele.

### 3.3 Saisonnalite

![Saisonnalite](figures/03_saisonnalite.png)

*Volume moyen par mois calendaire sur la periode 2012-2018.*


La saisonnalite est moderee : le volume moyen passe d'environ 3 000 vehicules/heure
en decembre a 3 400 en juin, soit une amplitude d'environ 13 %. Elle est donc
nettement moins structurante que l'heure de la journee ou le week-end.

### 3.4 Effet de la meteo

![Meteo](figures/04_meteo.png)

*Distribution du volume horaire selon la condition meteo principale.*


L'effet de la meteo n'est pas univoque. Les conditions les plus degradees
(brouillard, brume) s'accompagnent d'un volume median plus faible, mais la pluie
et la neige affichent des volumes proches des jours clairs : ces episodes
surviennent surtout en semaine, a des heures deja chargees. Le calendrier et la
meteo sont donc partiellement confondus, ce qui explique le gain limite des
variables meteorologiques dans les modeles.

### 3.5 Evolution temporelle

![Evolution du trafic](figures/05_evolution_temporelle.png)

*Volume moyen hebdomadaire et moyenne glissante sur quatre semaines.*


La serie revele un trou de collecte de dix mois (septembre 2014 a mai 2015) et
des variations saisonnieres moderees. Ce trou explique la couverture horaire de
77 % et justifie de ne pas s'appuyer sur des retards historiques pour le modele
temps reel.

### 3.6 Correlations

![Correlations](figures/06_correlations.png)

*Correlations lineaires entre le volume et les variables explicatives.*


| Variable | Correlation avec le volume |
| :---: | :---: |
| is_rush_hour | +0.620 |
| hour | +0.355 |
| is_weekend | -0.212 |
| temp_c | +0.139 |
| clouds_all | +0.078 |
| is_holiday | -0.044 |
| rain_1h | -0.011 |
| snow_1h | -0.002 |


Les correlations lineaires restent globalement modestes au regard de la qualite
des modeles obtenus : la relation entre l'heure de la journee et le volume est
fortement non lineaire (deux pics, un creux nocturne). La variable la plus
correlee est is_rush_hour (r = +0.62),
ce qui confirme le poids du calendrier ; la meteo joue un role secondaire mais
reel. Cette non-linearite justifie l'usage de modeles a base d'arbres.

## 4. Preparation des donnees et variables

Le nettoyage et la construction des variables sont centralises dans
`src/features.py`, utilise a l'identique par le batch et le streaming.

**Nettoyage.**

- `holiday` : `"None"` -> valeur nulle, puis indicateur binaire `is_holiday` ;
- `temp` : conversion Kelvin -> Celsius ; 10 valeurs invalides (< 200 K)
  remplacees par une valeur de repli (15 C) ;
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
2017-07-01) et non aleatoire : un decoupage aleatoire mettrait des heures futures
dans l'apprentissage et surestimerait la qualite du modele. Les seuils de
congestion sont eux aussi estimes sur le train uniquement.

## 5. Prediction du volume de trafic

**Protocole.** Entrainement sur les observations anterieures au
2017-07-01 (29 645 lignes),
test sur les suivantes (10 930 lignes).
Trois algorithmes sont compares a features identiques (calendrier + meteo).

| Modele | RMSE | MAE | R2 |
| :---: | :---: | :---: | :---: |
| Reference : moyenne du train | 1 979.4 | 1 733.3 | -0.001 |
| Régression linéaire | 755.6 | 579.1 | 0.854 |
| Forêt aléatoire | 495.5 | 313.6 | 0.937 |
| Gradient Boosting | 459.8 | 273.6 | 0.946 |
| Gradient Boosting + historique | 285.8 | 183.4 | 0.979 |


Le meilleur modele reduit l'erreur quadratique moyenne de **76.8 %** par
rapport a la reference naive et explique **94.6 %** de la
variance du volume sur la periode de test, avec une erreur moyenne de
274 vehicules par heure. La qualite n'est pas uniforme : le R2 local tombe
a 0.49 aux heures de pointe, ou la variabilite non observee (incidents,
travaux, evenements) pese le plus, contre 0.95 en heures creuses.

**Analyse d'erreurs du meilleur modele (Gradient Boosting).**

| Segment | RMSE | MAE | R2 |
| :---: | :---: | :---: | :---: |
| heures de pointe | 669.8 | 393.0 | 0.488 |
| hors pointe | 371.0 | 236.4 | 0.953 |
| week end | 444.6 | 305.3 | 0.919 |
| semaine | 465.8 | 260.7 | 0.949 |
| meteo degradee | 493.3 | 297.3 | 0.941 |


Les erreurs sont logiquement plus fortes aux heures de pointe et en meteo
degradee, lorsque le volume varie le plus vite.

**Apport de l'historique.** En ajoutant les retards (1 h, 24 h, 168 h) et la
moyenne glissante 24 h, le RMSE passe de 459.8 a
285.8 vehicules/heure, soit un gain de **37.8 %**.
Cette variante n'est pas retenue pour le temps reel : elle suppose de connaitre
les volumes precedents, ce qui n'est pas garanti lorsqu'une nouvelle observation
arrive (trou de mesure, redemarrage du flux).


## 6. Detection des niveaux de congestion

**Definition de la cible.** Le niveau de congestion est derive du volume horaire
observe, avec deux seuils appris sur le train (quantiles 50 % et 85 %) :

| Niveau | Regle | Interpretation |
|:--|:--|:--|
| Fluide | volume < 3 377 | circulation libre |
| Dense | 3 377 <= volume < 5 495 | trafic charge |
| Congestionne | volume >= 5 495 | saturation |

Cette definition fondee sur les quantiles s'adapte a la distribution du jeu et
reste interpretable par un gestionnaire de trafic. Le desequilibre est modere
(50 % / 35 % / 15 %), ce qui permet d'apprendre un classifieur multiclasses sans
re-echantillonnage.

**Repartition dans le train.**

| Niveau | Observations |
| :---: | :---: |
| Fluide | 14 806 |
| Dense | 10 362 |
| Congestionné | 4 477 |


**Resultats (test temporel).**

| Modele | Exactitude | F1 macro | Precision | Rappel |
| :---: | :---: | :---: | :---: | :---: |
| Régression logistique | 0.833 | 0.833 | 0.841 | 0.833 |
| Arbre de décision | 0.910 | 0.910 | 0.911 | 0.910 |
| Forêt aléatoire | 0.916 | 0.916 | 0.919 | 0.916 |


**Matrice de confusion du meilleur modele (Forêt aléatoire).**

| Reel \ Predit | Fluide | Dense | Congestionné |
| :---: | :---: | :---: | :---: |
| Fluide | 5 016 | 186 | 47 |
| Dense | 248 | 3 459 | 319 |
| Congestionné | 0 | 116 | 1 539 |


**Metriques par classe.**

| Niveau | Support | Precision | Rappel | F1 |
| :---: | :---: | :---: | :---: | :---: |
| Fluide | 5 249 | 0.953 | 0.956 | 0.954 |
| Dense | 4 026 | 0.920 | 0.859 | 0.888 |
| Congestionné | 1 655 | 0.808 | 0.930 | 0.865 |


La classe "Congestionne" est la plus difficile : elle regroupe les pointes
extrêmes, dont l'intensite depend d'evenements non observes (accidents,
travaux). Les confusions se concentrent logiquement entre niveaux voisins
(Dense <-> Congestionne), rarement entre Fluide et Congestionne.

## 7. Traitement en continu (Structured Streaming)

### 7.1 Architecture

```
 CSV historique                Simulateur                    Spark Structured Streaming
+------------------+     +----------------------+     +--------------------------------------+
| 48 204 lignes    | --> | rejeu en lots JSON   | --> | lecture du repertoire (file source)  |
| UCI #492         |     | 1 fichier / 2 s      |     | -> features (meme code que le batch) |
+------------------+     +----------------------+     | -> modele volume (PipelineModel)     |
                                                       | -> niveau de congestion + alerte     |
                                                       | -> agregats par fenetre glissante    |
                                                       +------------------+-------------------+
                                                                          |
                                                          console (detail + synthese)
                                                          Parquet optionnel (alertes)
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
ecrites en Parquet. Exemple de ligne produite :

```
|event_time         |hour|traffic_volume|volume_prevu     |congestion_observe|congestion_prevu|alerte|
|2018-01-03 07:00:00|7   |6017.0        |5731.562208123305|Congestionne      |Congestionne    |1     |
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

## 8. Choix techniques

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

## 9. Limites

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

## 10. Perspectives d'amelioration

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

## 11. Reproduire les resultats

```powershell
# 1. Environnement (Python 3.13, JDK 21 embarque)
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1

# 2. Pipeline complet : donnees -> EDA -> modeles -> rapport
powershell -ExecutionPolicy Bypass -File scripts/run_batch.ps1

# 3. Demonstration temps reel
powershell -ExecutionPolicy Bypass -File scripts/run_streaming.ps1
```

Temps d'entrainement observes (Spark local) :

| Tache | Modele | Duree (s) |
| :---: | :---: | :---: |
| Volume | Régression linéaire | 3 |
| Volume | Forêt aléatoire | 4 |
| Volume | Gradient Boosting | 35 |
| Congestion | Régression logistique | 3 |
| Congestion | Arbre de décision | 2 |
| Congestion | Forêt aléatoire | 6 |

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

*Rapport genere automatiquement le 14/12/2026 a 17:44
par `src/report.py` a partir des metriques du pipeline.*
