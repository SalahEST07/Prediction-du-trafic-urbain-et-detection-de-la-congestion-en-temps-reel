"""Tests unitaires de l'accentuation du rapport (``src/accents.py``).

Execution :
    python -m pytest tests -q
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from src.accents import accentuer


@pytest.mark.parametrize(
    "entree, attendu",
    [
        ("le modele de donnees", "le modèle de données"),
        ("Modele retenu", "Modèle retenu"),
        ("il est utilise a l'identique", "il est utilisé à l'identique"),
        ("Prediction du volume", "Prédiction du volume"),
    ],
)
def test_accentue_le_texte(entree: str, attendu: str) -> None:
    assert accentuer(entree) == attendu


def test_conserve_verbe_avoir() -> None:
    assert "elle a donc" in accentuer("elle a donc ete convertie")
    sortie = accentuer("le job a tourne 62 s")
    assert "job a tourné" in sortie
    assert "il y a" in accentuer("il y a un trou")


def test_ne_touche_pas_aux_identifiants() -> None:
    entree = (
        "Voir ![Meteo](figures/04_meteo.png) et `Metro_Interstate_Traffic_Volume.csv`\n\n"
        "```powershell\npython -m src.streaming.streaming_job --simulate\n```\n"
    )
    sortie = accentuer(entree)
    assert "figures/04_meteo.png" in sortie
    assert "Metro_Interstate_Traffic_Volume.csv" in sortie
    assert "src.streaming.streaming_job" in sortie


def test_noms_propres_proteges() -> None:
    assert accentuer("Metro Interstate Traffic Volume") == "Metro Interstate Traffic Volume"
