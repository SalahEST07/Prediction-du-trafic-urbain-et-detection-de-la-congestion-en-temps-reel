"""Recuperation et verification du jeu de donnees UCI #492.

Trois sources sont acceptees, par ordre de priorite :

1. le CSV ``Metro_Interstate_Traffic_Volume.csv`` depose a la racine du projet
   (il est alors copie tel quel dans ``data/raw``) ;
2. le CSV deja present dans ``data/raw`` ;
3. l'archive ZIP officielle, telechargee puis extraite.

Le fichier obtenu est ensuite valide (colonnes, nombre de lignes, periode).
"""

from __future__ import annotations

import argparse
import filecmp
import gzip
import shutil
import urllib.request
import zipfile
from pathlib import Path

from . import config
from .utils import LOGGER, banner


def use_provided_csv(force: bool = False) -> Path | None:
    """Copie le CSV fourni a la racine du projet, s'il existe.

    Le dataset officiel distribue sous le nom ``Metro_Interstate_Traffic_Volume.csv``
    est ainsi utilise directement, sans telechargement.
    """
    source = config.PROVIDED_CSV
    if not source.exists():
        return None

    config.ensure_dirs()
    if (
        not force
        and config.RAW_CSV.exists()
        and filecmp.cmp(source, config.RAW_CSV, shallow=False)
    ):
        LOGGER.info("CSV fourni deja en place : %s", config.RAW_CSV)
        return config.RAW_CSV

    shutil.copyfile(source, config.RAW_CSV)
    LOGGER.info("CSV fourni utilise : %s -> %s", source.name, config.RAW_CSV)
    return config.RAW_CSV


def download_archive(force: bool = False) -> Path:
    """Telecharge l'archive du jeu de donnees si elle n'est pas deja presente."""
    config.ensure_dirs()
    if config.RAW_ZIP.exists() and not force:
        LOGGER.info("Archive deja presente : %s", config.RAW_ZIP)
        return config.RAW_ZIP

    LOGGER.info("Telechargement de %s", config.DATASET_URL)
    with urllib.request.urlopen(config.DATASET_URL, timeout=120) as response:
        payload = response.read()
    config.RAW_ZIP.write_bytes(payload)
    LOGGER.info("Archive enregistree (%s octets)", len(payload))
    return config.RAW_ZIP


def extract_csv(force: bool = False) -> Path:
    """Prepare le CSV de travail dans ``data/raw``.

    Priorite au CSV fourni a la racine, puis au CSV deja extrait, puis a
    l'archive ZIP telechargee.
    """
    provided = use_provided_csv(force=force)
    if provided is not None:
        return provided

    config.ensure_dirs()
    if config.RAW_CSV.exists() and not force:
        LOGGER.info("CSV deja extrait : %s", config.RAW_CSV)
        return config.RAW_CSV

    archive = download_archive(force=force)
    with zipfile.ZipFile(archive) as zf:
        names = zf.namelist()
        csv_name = next((n for n in names if n.endswith(".csv")), None)
        gz_name = next((n for n in names if n.endswith(".csv.gz")), None)

        if csv_name:
            data = zf.read(csv_name)
        elif gz_name:
            data = gzip.decompress(zf.read(gz_name))
        else:
            raise RuntimeError(f"Aucun CSV trouve dans l'archive : {names}")

    text = data.decode("utf-8")
    config.RAW_CSV.write_text(text, encoding="utf-8", newline="")
    LOGGER.info("CSV ecrit : %s (%s lignes)", config.RAW_CSV, len(text.splitlines()) - 1)
    return config.RAW_CSV


def validate_csv(path: Path | None = None) -> dict:
    """Verification legere (colonnes, volume, periode) sans demarrer Spark."""
    import csv
    from datetime import datetime

    path = Path(path or config.RAW_CSV)
    if not path.exists():
        raise FileNotFoundError(path)

    rows = 0
    first = last = None
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        expected = {
            "holiday",
            "temp",
            "rain_1h",
            "snow_1h",
            "clouds_all",
            "weather_main",
            "weather_description",
            "date_time",
            "traffic_volume",
        }
        missing = expected - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Colonnes manquantes : {sorted(missing)}")
        for row in reader:
            rows += 1
            stamp = row["date_time"]
            first = stamp if first is None else min(first, stamp)
            last = stamp if last is None else max(last, stamp)

    summary = {
        "path": str(path),
        "rows": rows,
        "first_observation": first,
        "last_observation": last,
    }
    LOGGER.info(
        "Jeu de donnees valide : %s lignes du %s au %s",
        rows,
        first,
        last,
    )
    return summary


def run(force: bool = False) -> dict:
    banner("Recuperation du jeu de donnees")
    extract_csv(force=force)
    return validate_csv()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Retelecharger l'archive")
    args = parser.parse_args()
    run(force=args.force)


if __name__ == "__main__":
    main()
