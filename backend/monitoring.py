"""Collect, predict and alert, on demand or on a timer."""
import json
import logging
import threading
import time
from datetime import datetime, timedelta

import pandas as pd

from backend import alerts, config, database, sources
from backend.features import build_features
from backend.pipeline import load_source_readings
from backend.prediction import ModelNotTrained, predictor
from backend.preprocessing import clean_readings, landslide_thresholds, load_flood_events

_run_lock = threading.Lock()
HISTORY_DAYS = 420


def seed_database():
    """Load the downloaded history the first time the application starts."""
    database.initialise()
    if database.query("SELECT 1 FROM readings LIMIT 1"):
        return
    if not (config.WEATHER_CSV.exists() and config.RIVER_CSV.exists()):
        return
    readings, _ = clean_readings(load_source_readings())
    database.save_readings(readings, "history")
    if config.FLOOD_EVENTS_CSV.exists():
        database.save_flood_events(load_flood_events(), "India Flood Inventory")
    if config.LANDSLIDE_CSV.exists():
        limits = landslide_thresholds(readings)
        database.set_settings({"landslide_moderate_mm": limits["moderate_mm"],
                               "landslide_high_mm": limits["high_mm"]})


def flood_events():
    rows = database.query("SELECT start_date, end_date FROM flood_events ORDER BY start_date")
    frame = pd.DataFrame(rows, columns=["start_date", "end_date"])
    return frame.apply(pd.to_datetime)


def thresholds():
    settings = database.get_settings()
    return {"moderate_mm": settings["landslide_moderate_mm"],
            "high_mm": settings["landslide_high_mm"]}


def recent_readings(end_date=None, days=HISTORY_DAYS):
    rows = database.query(
        "SELECT * FROM readings WHERE date <= ? ORDER BY date DESC LIMIT ?",
        (end_date or "9999-12-31", days))
    frame = pd.DataFrame(rows[::-1])
    if not frame.empty:
        frame["date"] = pd.to_datetime(frame["date"])
    return frame


def features_for(date=None):
    """(reading date, feature values) for a stored day; latest day if none given."""
    readings = recent_readings(date)
    if readings.empty:
        raise LookupError("There are no readings yet.")
    last = readings["date"].iloc[-1].strftime("%Y-%m-%d")
    if date and last != date:
        raise LookupError(f"There is no reading for {date}.")
    features = build_features(readings.drop(columns="source"), flood_events(), thresholds())
    return last, {k: round(float(v), 4) for k, v in features.iloc[-1].items()}


def store_prediction(values, reading_date, trigger, model_name=None):
    model_name = model_name or database.get_settings()["active_model"]
    result = predictor.predict(values, model_name)
    result["id"] = database.execute(
        "INSERT INTO predictions (created_at, reading_date, trigger, model, probability, level, "
        "inputs) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (database.now(), reading_date, trigger, result["model"], result["probability"],
         result["level"], json.dumps(values)))
    result["reading_date"] = reading_date
    result["notification_id"] = alerts.raise_alert(
        result, reading_date, result["id"], int(values.get("landslide_index", 0)))
    return result


def fetch_online():
    """Pull the last month of observations and store them. Returns rows saved."""
    try:
        readings, _ = clean_readings(sources.fetch_recent())
        saved = database.save_readings(readings, "online")
        database.set_settings({"last_fetch": database.now(), "last_fetch_error": ""})
        return saved
    except Exception as exc:
        logging.getLogger("flood").warning("Online fetch failed: %s", exc)
        database.set_settings({"last_fetch_error":
                               "Could not reach the data service. Using stored readings."})
        return 0


def run_check(trigger="auto"):
    """One monitoring cycle."""
    with _run_lock:
        if database.get_settings()["online_enabled"]:
            fetch_online()
        date, values = features_for()
        database.set_settings({"last_run": database.now()})

        model_name = database.get_settings()["active_model"] or predictor.bundle["active"]
        previous = database.query(
            "SELECT * FROM predictions WHERE reading_date = ? AND model = ? "
            "ORDER BY id DESC LIMIT 1", (date, model_name))
        if previous and json.loads(previous[0]["inputs"]) == values:
            return {"new": False, "reading_date": date, "level": previous[0]["level"],
                    "probability": previous[0]["probability"]}
        return {"new": True, **store_prediction(values, date, trigger)}


def _due(settings):
    if not settings["auto_enabled"]:
        return False
    if not settings["last_run"]:
        return True
    last = datetime.fromisoformat(settings["last_run"])
    return datetime.now() - last >= timedelta(minutes=settings["interval_minutes"])


def start_scheduler(poll_seconds=30):
    def loop():
        while True:
            try:
                if _due(database.get_settings()):
                    run_check()
            except (LookupError, ModelNotTrained) as exc:
                logging.getLogger("flood").warning("Monitoring skipped: %s", exc)
            except Exception:
                logging.getLogger("flood").exception("Monitoring failed")
            time.sleep(poll_seconds)

    thread = threading.Thread(target=loop, name="flood-monitor", daemon=True)
    thread.start()
    return thread
