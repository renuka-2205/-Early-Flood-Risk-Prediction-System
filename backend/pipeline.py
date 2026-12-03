"""Join the external sources into one modelling dataset."""
import json

import pandas as pd

from backend import config
from backend.features import add_target, build_features
from backend.preprocessing import clean_readings, landslide_thresholds, load_flood_events


def load_source_readings():
    """Weather and river series joined on the calendar date."""
    weather = pd.read_csv(config.WEATHER_CSV)
    river = pd.read_csv(config.RIVER_CSV)
    return weather.merge(river, on="date", how="outer")


def build_dataset():
    """Run collection output through cleaning and feature engineering."""
    readings, report = clean_readings(load_source_readings())
    events = load_flood_events()
    thresholds = landslide_thresholds(readings)
    data = add_target(build_features(readings, events, thresholds), events)

    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    data.to_csv(config.DATASET_CSV, index_label="date")
    summary = {
        "cleaning": report,
        "landslide_thresholds": thresholds,
        "flood_events": int(len(events)),
        "dataset_rows": int(len(data)),
        "positive_rows": int(data["target"].sum()),
        "first_date": str(data.index.min().date()),
        "last_date": str(data.index.max().date()),
        "forecast_days": config.FORECAST_DAYS,
    }
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.REPORTS_DIR / "data_summary.json").write_text(json.dumps(summary, indent=2),
                                                          encoding="utf-8")
    return readings, events, thresholds, data, summary
