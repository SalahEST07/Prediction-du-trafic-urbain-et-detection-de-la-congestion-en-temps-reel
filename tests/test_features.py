"""Tests unitaires des transformations de ``src/features.py``.

Execution :
    python -m pytest tests -q
    python tests/test_features.py      # sans pytest
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from pyspark.sql import functions as F

from src import config, features

ROWS = [
    # holiday, temp, rain, snow, clouds, weather_main, description, date_time, volume
    ("None", 300.0, 0.0, 0.0, 40, "Clouds", "broken clouds",
     "2016-01-04 06:00:00", 1000),
    ("Christmas Day", 271.15, 2.5, 0.0, 90, "Rain", "light rain",
     "2016-12-25 15:00:00", 7000),
    (None, 0.0, 9831.3, 0.0, 150, "snow", "heavy snow",
     "2016-07-04 03:00:00", 0),
    # doublon horaire de la premiere ligne (autre description meteo)
    ("None", 300.0, 0.0, 0.0, 40, "Clouds", "scattered clouds",
     "2016-01-04 06:00:00", 1000),
]


@pytest.fixture(scope="module")
def spark():
    session = config.build_spark(
        "tests-features", master="local[1]", shuffle_partitions=1
    )
    yield session
    session.stop()


@pytest.fixture(scope="module")
def df(spark):
    return spark.createDataFrame(ROWS, schema=config.RAW_SCHEMA)


def test_clean_raw(df) -> None:
    cleaned = features.clean_raw(df).collect()

    first = cleaned[0]
    assert first["holiday"] is None
    assert first["temp_c"] == pytest.approx(300.0 - 273.15, abs=1e-6)

    rain_row = cleaned[2]
    assert rain_row["temp_c"] == pytest.approx(config.TEMP_FALLBACK_C)
    assert rain_row["rain_1h"] == pytest.approx(config.RAIN_CLIP_MM)
    assert rain_row["clouds_all"] == pytest.approx(100.0)
    assert rain_row["weather_main"] == "Snow"  # casse normalisee


def test_time_features(df) -> None:
    enriched = {row["date_time"]: row for row in features.add_features(df).collect()}

    monday = enriched["2016-01-04 06:00:00"]
    assert monday["is_holiday"] == 0.0
    assert monday["is_rush_hour"] == 1.0
    assert monday["is_weekend"] == 0.0
    assert monday["hour_sin"] == pytest.approx(1.0, abs=1e-6)
    assert monday["hour_cos"] == pytest.approx(0.0, abs=1e-6)

    sunday = enriched["2016-12-25 15:00:00"]
    assert sunday["is_holiday"] == 1.0
    assert sunday["is_weekend"] == 1.0
    assert sunday["is_rush_hour"] == 0.0


def test_weather_features(df) -> None:
    enriched = {row["date_time"]: row for row in features.add_features(df).collect()}

    rainy = enriched["2016-12-25 15:00:00"]
    assert rainy["is_raining"] == 1.0
    assert rainy["bad_weather"] == 1.0

    snowy = enriched["2016-07-04 03:00:00"]
    assert snowy["is_snowing"] == 1.0


def test_deduplicate(df) -> None:
    cleaned = features.clean_raw(df)
    deduped = features.deduplicate(cleaned)
    assert deduped.count() == 3
    assert deduped.select("event_time").distinct().count() == 3


def test_congestion_labels(df) -> None:
    enriched = features.add_features(df)
    thresholds = {"dense_threshold": 3000.0, "congested_threshold": 5500.0}
    labelled = features.add_congestion_label(enriched, thresholds)

    mapping = {
        row["date_time"]: (row["congestion_level"], row["congestion_label"])
        for row in labelled.collect()
    }
    assert mapping["2016-01-04 06:00:00"] == (0, "Fluide")
    assert mapping["2016-12-25 15:00:00"] == (2, "Congestionné")
    assert mapping["2016-07-04 03:00:00"] == (0, "Fluide")


def test_thresholds_from_quantiles(spark) -> None:
    volumes = [(v,) for v in [0, 100, 200, 300, 400, 500, 600, 700, 800, 900]]
    data = spark.createDataFrame(volumes, ["traffic_volume"]).withColumn(
        "event_time", F.current_timestamp()
    )
    thresholds = features.compute_congestion_thresholds(data)
    assert thresholds["dense_threshold"] == pytest.approx(450.0, abs=60)
    assert thresholds["congested_threshold"] == pytest.approx(765.0, abs=120)


def test_preprocessing_stages() -> None:
    scaled = features.build_preprocessing_stages(scale=True)
    raw = features.build_preprocessing_stages(scale=False)
    assert scaled[-1].__class__.__name__ == "StandardScaler"
    assert raw[-1].__class__.__name__ == "VectorAssembler"
    assert raw[-1].getOutputCol() == "features"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
