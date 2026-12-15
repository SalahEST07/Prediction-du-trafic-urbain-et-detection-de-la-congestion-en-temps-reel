"""Petites fonctions utilitaires partagees (JSON, chronometrage, journal)."""

from __future__ import annotations

import json
import logging
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import numpy as np


def get_logger(name: str = "trafic") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


LOGGER = get_logger()


def _to_builtin(value: Any) -> Any:
    """Convertit les types numpy / Spark en types serialisables en JSON."""
    if isinstance(value, dict):
        return {str(k): _to_builtin(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_builtin(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if np.isnan(value) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.ndarray,)):
        return [_to_builtin(v) for v in value.tolist()]
    return value


def write_json(payload: Any, path: Path) -> Path:
    """Ecrit un fichier JSON lisible (UTF-8, indente)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_to_builtin(payload), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def read_json(path: Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def chrono(label: str) -> Iterator[dict]:
    """Mesure la duree d'un bloc et l'expose via le dict renvoye."""
    info: dict[str, float] = {}
    start = time.perf_counter()
    try:
        yield info
    finally:
        info["seconds"] = round(time.perf_counter() - start, 2)
        LOGGER.info("%s termine en %.1f s", label, info["seconds"])


def banner(title: str) -> None:
    line = "=" * min(78, max(30, len(title) + 4))
    print(f"\n{line}\n  {title}\n{line}")
