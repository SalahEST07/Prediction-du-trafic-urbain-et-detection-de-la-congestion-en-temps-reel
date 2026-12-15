"""Simulation de l'arrivee continue des observations de trafic.

Le fichier historique est rejoue en temps reel : chaque lot de N observations
est depose dans un repertoire surveille par Spark Structured Streaming, sous
forme de fichiers JSON (un enregistrement par ligne).

Le volume mesure (``traffic_volume``) est inclus dans le flux : il joue le role
de mesure "terrain" disponible en fin d'heure, ce qui permet de comparer en
direct la prevision et la realite. Le modele, lui, ne l'utilise pas en entree.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

from .. import config
from ..utils import LOGGER, banner

FIELDS = [
    "holiday",
    "temp",
    "rain_1h",
    "snow_1h",
    "clouds_all",
    "weather_main",
    "weather_description",
    "date_time",
    "traffic_volume",
]


def prepare_output(directory: Path, clean: bool = True) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if clean:
        for item in directory.iterdir():
            if item.is_file():
                # Sous Windows, un fichier encore ouvert par un autre processus
                # (Spark, antivirus) ne peut pas etre supprime immediatement :
                # on reessaie brievement avant d'abandonner.
                for _ in range(10):
                    try:
                        item.unlink()
                        break
                    except PermissionError:
                        time.sleep(0.3)
                else:
                    LOGGER.warning("Fichier verrouille, ignore : %s", item.name)
            else:
                shutil.rmtree(item, ignore_errors=True)
    return directory


def load_observations(
    csv_path: Path, start_date: str | None = None, limit: int | None = None
) -> list[dict]:
    df = pd.read_csv(csv_path)
    df["date_time"] = pd.to_datetime(df["date_time"])
    if start_date:
        df = df[df["date_time"] >= pd.Timestamp(start_date)]
    df = df.sort_values("date_time")
    if limit:
        df = df.head(limit)
    df = df[FIELDS].where(pd.notna(df[FIELDS]), None)
    records = df.to_dict(orient="records")
    for record in records:
        record["date_time"] = record["date_time"].strftime("%Y-%m-%d %H:%M:%S")
        for key in ("temp", "rain_1h", "snow_1h"):
            value = record.get(key)
            record[key] = None if value is None or pd.isna(value) else float(value)
        for key in ("clouds_all", "traffic_volume"):
            value = record.get(key)
            record[key] = None if value is None or pd.isna(value) else int(value)
    return records


def write_batch(records: list[dict], directory: Path, index: int) -> Path:
    """Ecrit un lot de facon atomique (fichier temporaire puis renommage)."""
    final_path = directory / f"batch_{index:05d}.json"
    temp_path = directory / f".batch_{index:05d}.json.tmp"
    with temp_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    os.replace(temp_path, final_path)
    return final_path


def run(
    input_csv: Path | None = None,
    output_dir: Path | None = None,
    batch_size: int = 60,
    delay: float = 2.0,
    limit: int | None = None,
    start_date: str | None = "2018-01-01",
    max_batches: int | None = None,
    clean: bool = True,
) -> int:
    banner("Simulation du flux temps reel")
    config.configure_console()

    input_csv = Path(input_csv or config.RAW_CSV)
    output_dir = prepare_output(Path(output_dir or config.STREAM_INPUT_DIR), clean=clean)
    records = load_observations(input_csv, start_date=start_date, limit=limit)
    if not records:
        raise SystemExit("Aucune observation a rejouer (verifier --start-date).")

    total_batches = (len(records) + batch_size - 1) // batch_size
    if max_batches:
        total_batches = min(total_batches, max_batches)

    LOGGER.info(
        "%s observations a rejouer en %s lots de %s vers %s",
        len(records),
        total_batches,
        batch_size,
        output_dir,
    )

    sent = 0
    try:
        for index in range(total_batches):
            batch = records[index * batch_size : (index + 1) * batch_size]
            if not batch:
                break
            write_batch(batch, output_dir, index)
            sent += len(batch)
            LOGGER.info(
                "Lot %s/%s envoye : %s observations (jusqu'a %s)",
                index + 1,
                total_batches,
                len(batch),
                batch[-1]["date_time"],
            )
            if index < total_batches - 1:
                time.sleep(delay)
    except KeyboardInterrupt:  # pragma: no cover - arret manuel
        LOGGER.info("Simulation interrompue par l'utilisateur.")
    finally:
        LOGGER.info("Fin de la simulation : %s observations envoyees.", sent)
    return sent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--batch-size", type=int, default=60)
    parser.add_argument(
        "--delay", type=float, default=2.0, help="Pause entre deux lots (secondes)"
    )
    parser.add_argument("--limit", type=int, default=6000)
    parser.add_argument("--start-date", default="2018-01-01")
    parser.add_argument("--max-batches", type=int, default=None)
    parser.add_argument(
        "--keep-existing", action="store_true", help="Ne pas vider le repertoire"
    )
    args = parser.parse_args()

    run(
        input_csv=args.input,
        output_dir=args.output,
        batch_size=args.batch_size,
        delay=args.delay,
        limit=args.limit,
        start_date=args.start_date,
        max_batches=args.max_batches,
        clean=not args.keep_existing,
    )


if __name__ == "__main__":
    sys.exit(main())
