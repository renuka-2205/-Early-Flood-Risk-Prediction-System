"""SQLite storage."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from backend import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    date TEXT PRIMARY KEY,
    rainfall_mm REAL NOT NULL,
    humidity_pct REAL NOT NULL,
    soil_moisture REAL NOT NULL,
    river_discharge REAL NOT NULL,
    source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS flood_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    source TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    UNIQUE (start_date, end_date)
);
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    reading_date TEXT,
    trigger TEXT NOT NULL,
    model TEXT NOT NULL,
    probability REAL NOT NULL,
    level TEXT NOT NULL,
    inputs TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    reading_date TEXT,
    level TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    actions TEXT NOT NULL,
    prediction_id INTEGER REFERENCES predictions (id),
    is_read INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "online_enabled": False,
    "auto_enabled": True,
    "interval_minutes": 60,
    "notify_level": "High",
    "active_model": "",
    "landslide_moderate_mm": 0.0,
    "landslide_high_mm": 0.0,
    "last_run": "",
    "last_fetch": "",
    "last_fetch_error": "",
}


def now():
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def connect():
    config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.DATABASE_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialise():
    with connect() as db:
        db.executescript(SCHEMA)
        db.executemany("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                       [(k, json.dumps(v)) for k, v in DEFAULT_SETTINGS.items()])


def query(sql, parameters=()):
    with connect() as db:
        return [dict(row) for row in db.execute(sql, parameters).fetchall()]


def execute(sql, parameters=()):
    with connect() as db:
        cursor = db.execute(sql, parameters)
        return cursor.lastrowid


def get_settings():
    stored = {row["key"]: json.loads(row["value"]) for row in query("SELECT * FROM settings")}
    return {**DEFAULT_SETTINGS, **stored}


def set_settings(values):
    with connect() as db:
        db.executemany("INSERT INTO settings (key, value) VALUES (?, ?) "
                       "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                       [(k, json.dumps(v)) for k, v in values.items()])


def save_readings(frame, source):
    """
    Insert or update daily readings from a cleaned DataFrame.

    Online values never replace a reading that was typed in or imported.
    """
    rows = [(r.date.strftime("%Y-%m-%d"), float(r.rainfall_mm), float(r.humidity_pct),
             float(r.soil_moisture), float(r.river_discharge), source)
            for r in frame.itertuples()]
    keep_local = (" WHERE readings.source NOT IN ('manual', 'import')"
                  if source == "online" else "")
    with connect() as db:
        db.executemany(
            "INSERT INTO readings VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (date) DO UPDATE SET "
            "rainfall_mm = excluded.rainfall_mm, humidity_pct = excluded.humidity_pct, "
            "soil_moisture = excluded.soil_moisture, "
            "river_discharge = excluded.river_discharge, source = excluded.source" + keep_local,
            rows)
    return len(rows)


def save_flood_events(frame, source):
    rows = [(r.start_date.strftime("%Y-%m-%d"), r.end_date.strftime("%Y-%m-%d"), source)
            for r in frame.itertuples()]
    with connect() as db:
        db.executemany("INSERT OR IGNORE INTO flood_events (start_date, end_date, source) "
                       "VALUES (?, ?, ?)", rows)
