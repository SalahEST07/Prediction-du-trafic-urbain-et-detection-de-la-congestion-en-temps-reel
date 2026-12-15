"""Accentuation du rapport publie.

Les sources du projet restent en ASCII pour la console Windows (cp1252) ; le
rapport destine a la lecture (Markdown et PDF) est accentue, car il constitue un
livrable. La transformation est **fermee et deterministe** : pas de dictionnaire
externe, donc resultat reproductible et verifiable par diff.

Trois etapes, dans cet ordre :

1. **exceptions** : phrases ou un mot ASCII doit rester tel quel (``elle a donc``,
   ``le job a tourne``) ; elles sont protegees puis restituees telles quelles ;
2. **regles de contexte** : mots dont l'accent depend de la fonction
   grammaticale (``a`` preposition -> ``à``, ``ou`` relatif -> ``où``,
   ``passe`` -> ``passé``) ;
3. **lexique** mot -> mot accentue, avec conservation de la casse.

Ne sont jamais modifies : les blocs de code (```...```), le code inline
(`...`) et les cibles de liens Markdown (chemins d'images, URL), qui doivent
rester des identifiants valides.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------- #
# 1. Exceptions : formes verbales du verbe "avoir" et tournures figees
# --------------------------------------------------------------------------- #
EXCEPTIONS: tuple[tuple[str, str], ...] = (
    (r"elle a donc ete convertie", "elle a donc été convertie"),
    (r"le job a tourne", "le job a tourné"),
    (r"ce qui a motive", "ce qui a motivé"),
)

# --------------------------------------------------------------------------- #
# 2. Regles de contexte
# --------------------------------------------------------------------------- #
REGLES_CONTEXTE: tuple[tuple[str, str], ...] = (
    (r"\ba\b", "à"),
    (r"\bpointe, ou la\b", "pointe, où la"),
    (r"\bvers le passe\b", "vers le passé"),
    (r"\bl'etat passe\b", "l'état passé"),
    (r"\best derive du\b", "est dérivé du"),
    (r"\babsence de derive\b", "absence de dérive"),
    (r"\bDerive de modele\b", "Dérive de modèle"),
    (r"\bderive entre\b", "dérive entre"),
    (r"\bla derive observee\b", "la dérive observée"),
    (r"\btrafic charge\b", "trafic chargé"),
    (r"\bvolume mesure\b", "volume mesuré"),
    (r"\bJDK 21 embarque\b", "JDK 21 embarqué"),
)

# --------------------------------------------------------------------------- #
# 3. Corrections appliquees apres le lexique (formes verbales du verbe avoir)
# --------------------------------------------------------------------------- #
CORRECTIONS: tuple[tuple[str, str], ...] = (
    ("elle à donc", "elle a donc"),
    ("n'à ", "n'a "),
    ("y à ", "y a "),
    ("il à ", "il a "),
)

# --------------------------------------------------------------------------- #
# 4. Lexique (formes ASCII rencontrees dans le rapport)
# --------------------------------------------------------------------------- #
LEXIQUE: dict[str, str] = {
    "adaptee": "adaptée",
    "affiche": "affiché",
    "agrege": "agrégé",
    "agregation": "agrégation",
    "aleatoire": "aléatoire",
    "aleatoires": "aléatoires",
    "alphabetique": "alphabétique",
    "amelioration": "amélioration",
    "ameliorations": "améliorations",
    "anterieures": "antérieures",
    "apres": "après",
    "appliques": "appliqués",
    "arret": "arrêt",
    "arreter": "arrêter",
    "arrivee": "arrivée",
    "borne": "borné",
    "caracteristique": "caractéristique",
    "caracteristiques": "caractéristiques",
    "categorie": "catégorie",
    "centralises": "centralisés",
    "chaine": "chaîne",
    "chargees": "chargées",
    "compares": "comparés",
    "complementaires": "complémentaires",
    "congestionne": "congestionné",
    "connaitre": "connaître",
    "continuite": "continuité",
    "correlation": "corrélation",
    "correlations": "corrélations",
    "correlee": "corrélée",
    "debit": "débit",
    "decembre": "décembre",
    "declencheur": "déclencheur",
    "decoupage": "découpage",
    "decrit": "décrit",
    "decale": "décalé",
    "deduite": "déduite",
    "defini": "défini",
    "definie": "définie",
    "definir": "définir",
    "definit": "définit",
    "definition": "définition",
    "definitions": "définitions",
    "degrade": "dégradé",
    "degradee": "dégradée",
    "degradees": "dégradées",
    "degradation": "dégradation",
    "deja": "déjà",
    "demarre": "démarre",
    "depend": "dépend",
    "dependre": "dépendre",
    "desequilibre": "déséquilibre",
    "detail": "détail",
    "detecter": "détecter",
    "detection": "détection",
    "determinants": "déterminants",
    "deterministe": "déterministe",
    "donnees": "données",
    "duree": "durée",
    "echantillonnage": "échantillonnage",
    "echelle": "échelle",
    "ecart": "écart",
    "ecole": "école",
    "ecrit": "écrit",
    "ecrites": "écrites",
    "ecrivant": "écrivant",
    "eleve": "élevé",
    "enchaine": "enchaîne",
    "enonce": "énoncé",
    "entraine": "entraîné",
    "entraines": "entraînés",
    "entrainement": "entraînement",
    "entrainements": "entraînements",
    "entree": "entrée",
    "episodes": "épisodes",
    "estimes": "estimés",
    "etant": "étant",
    "etat": "état",
    "ete": "été",
    "evaluer": "évaluer",
    "evenement": "événement",
    "evenements": "événements",
    "eventuel": "éventuel",
    "evite": "évite",
    "evitent": "évitent",
    "evolution": "évolution",
    "execution": "exécution",
    "experiences": "expériences",
    "facon": "façon",
    "fenetre": "fenêtre",
    "fenetres": "fenêtres",
    "ferie": "férié",
    "feries": "fériés",
    "fixes": "fixés",
    "fondee": "fondée",
    "frequentes": "fréquentes",
    "generalisent": "généralisent",
    "genere": "généré",
    "gerer": "gérer",
    "granularite": "granularité",
    "impose": "imposé",
    "implemente": "implémenté",
    "immediate": "immédiate",
    "inexpliquee": "inexpliquée",
    "inference": "inférence",
    "integrant": "intégrant",
    "intensite": "intensité",
    "intermediaires": "intermédiaires",
    "interpretable": "interprétable",
    "interpretation": "interprétation",
    "journee": "journée",
    "leve": "lève",
    "limite": "limité",
    "lineaire": "linéaire",
    "lineaires": "linéaires",
    "linearite": "linéarité",
    "mecanisme": "mécanisme",
    "mediane": "médiane",
    "median": "médian",
    "meme": "même",
    "memes": "mêmes",
    "memoire": "mémoire",
    "meteo": "météo",
    "meteorologiques": "météorologiques",
    "metrique": "métrique",
    "metriques": "métriques",
    "modalites": "modalités",
    "modele": "modèle",
    "modeles": "modèles",
    "moderee": "modérée",
    "moderees": "modérées",
    "modere": "modéré",
    "motive": "motivé",
    "naive": "naïve",
    "nettoye": "nettoyé",
    "observe": "observé",
    "observes": "observés",
    "observee": "observée",
    "observees": "observées",
    "ou": "ou",
    "periode": "période",
    "periodes": "périodes",
    "periodique": "périodique",
    "pese": "pèse",
    "pilote": "piloté",
    "plafonnees": "plafonnées",
    "plutot": "plutôt",
    "precision": "précision",
    "precedents": "précédents",
    "prediction": "prédiction",
    "predictions": "prédictions",
    "predit": "prédit",
    "predire": "prédire",
    "preparation": "préparation",
    "presente": "présente",
    "present": "présent",
    "prevision": "prévision",
    "previsions": "prévisions",
    "prevu": "prévu",
    "problematique": "problématique",
    "qualite": "qualité",
    "realite": "réalité",
    "recreer": "recréer",
    "redemarrage": "redémarrage",
    "reduit": "réduit",
    "reel": "réel",
    "reels": "réels",
    "reference": "référence",
    "references": "références",
    "regle": "règle",
    "regression": "régression",
    "remplacees": "remplacées",
    "repartition": "répartition",
    "reperer": "repérer",
    "reportees": "reportées",
    "reseau": "réseau",
    "resultat": "résultat",
    "resultats": "résultats",
    "reutilisation": "réutilisation",
    "reutilisable": "réutilisable",
    "reutilisables": "réutilisables",
    "reutilise": "réutilisé",
    "revele": "révèle",
    "role": "rôle",
    "saisonnieres": "saisonnières",
    "saisonnalite": "saisonnalité",
    "sauvegardes": "sauvegardés",
    "schema": "schéma",
    "semantique": "sémantique",
    "separation": "séparation",
    "sequentiels": "séquentiels",
    "serie": "série",
    "simule": "simulé",
    "supprimes": "supprimés",
    "supprimees": "supprimées",
    "supportee": "supportée",
    "synthese": "synthèse",
    "tache": "tâche",
    "temperature": "température",
    "temperatures": "températures",
    "tolerance": "tolérance",
    "tourne": "tourné",
    "triees": "triées",
    "troncon": "tronçon",
    "ulterieure": "ultérieure",
    "utilise": "utilisé",
    "variabilite": "variabilité",
    "vehicule": "véhicule",
    "vehicules": "véhicules",
}

# Mots a ne jamais accentuer (noms propres, outils, anglicismes).
PROTEGES = frozenset(
    {
        "metro",
        "interstate",
        "spark",
        "pyspark",
        "parquet",
        "python",
        "jupyter",
        "hadoop",
        "powershell",
        "docker",
        "keras",
    }
)

_CODE = re.compile(r"```.*?```", re.S)
_INLINE = re.compile(r"`[^`\n]*`")
_LIEN = re.compile(r"\]\([^)\s]*\)")
_FICHIER = re.compile(
    r"[\w./\\-]+\.(?:png|jpg|jpeg|svg|json|csv|ipynb|py|ps1|psm1|md|txt|zip|parquet)"
)
_MOT = re.compile(r"[A-Za-z]+")

_PH = "\u0001"
_PH_EXC = "\u0002"


def _mot_a_remplacer(mot: str) -> str:
    """Renvoie le remplacement d'un mot en conservant sa casse."""
    cle = mot.lower()
    if cle in PROTEGES or cle not in LEXIQUE:
        return mot
    valeur = LEXIQUE[cle]
    if valeur == cle:
        return mot
    if mot.isupper():
        return valeur.upper()
    if mot[0].isupper():
        return valeur[0].upper() + valeur[1:]
    return valeur


def _accentuer_segment(texte: str) -> str:
    exceptions: list[str] = []

    def garder(match: re.Match) -> str:
        exceptions.append(match.expand(remplacement))
        return f"{_PH_EXC}{len(exceptions) - 1}{_PH_EXC}"

    for motif, remplacement in EXCEPTIONS:
        texte = re.sub(motif, garder, texte)

    for motif, remplacement in REGLES_CONTEXTE:
        texte = re.sub(motif, remplacement, texte)

    texte = _MOT.sub(lambda m: _mot_a_remplacer(m.group(0)), texte)
    for motif, remplacement in CORRECTIONS:
        texte = texte.replace(motif, remplacement)
    return re.sub(
        rf"{_PH_EXC}(\d+){_PH_EXC}", lambda m: exceptions[int(m.group(1))], texte
    )


def accentuer(texte: str) -> str:
    """Accentue un document Markdown sans corrompre code, liens et chemins."""
    gardes: list[str] = []

    def garder(match: re.Match) -> str:
        gardes.append(match.group(0))
        return f"{_PH}{len(gardes) - 1}{_PH}"

    for motif in (_CODE, _INLINE, _LIEN, _FICHIER):
        texte = motif.sub(garder, texte)

    texte = _accentuer_segment(texte)
    return re.sub(rf"{_PH}(\d+){_PH}", lambda m: gardes[int(m.group(1))], texte)
