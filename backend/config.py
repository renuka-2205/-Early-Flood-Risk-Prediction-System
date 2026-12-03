"""Paths and shared constants."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = ROOT / "data"
RAW_CSV = DATA_DIR / "raw" / "flood_data.csv"
EXTERNAL_DIR = DATA_DIR / "external"
WEATHER_CSV = EXTERNAL_DIR / "open_meteo" / "guwahati_weather_daily.csv"
RIVER_CSV = EXTERNAL_DIR / "open_meteo" / "brahmaputra_discharge_daily.csv"
FLOOD_EVENTS_CSV = EXTERNAL_DIR / "india_flood_inventory" / "India_Flood_Inventory_v3.csv"
LANDSLIDE_CSV = EXTERNAL_DIR / "nasa_landslide_catalog" / "global_landslide_catalog.csv"
PROCESSED_DIR = DATA_DIR / "processed"
DATASET_CSV = PROCESSED_DIR / "guwahati_daily.csv"

# The database, models and logs can be redirected, which the tests rely on.
DATABASE_PATH = Path(os.environ.get("FLOOD_DB", ROOT / "database" / "flood.db"))
MODELS_DIR = Path(os.environ.get("FLOOD_MODELS", ROOT / "models"))
LOG_DIR = Path(os.environ.get("FLOOD_LOGS", ROOT / "logs"))
REPORTS_DIR = ROOT / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"
FRONTEND_DIST = ROOT / "frontend" / "dist"

LOCATION_NAME = "Guwahati, Assam"
CITY_LAT, CITY_LON = 26.1445, 91.7362
# Grid cell of the global river model that lies on the Brahmaputra.
RIVER_LAT, RIVER_LON = 26.225, 91.725

HISTORY_START = "1985-01-01"
HISTORY_END = "2026-11-30"
# The flood inventory ends in 2023, so rows after this date have no label.
LABEL_END = "2023-09-30"
# Chronological split: everything from this date onwards is held out for testing.
TEST_START = "2017-01-01"
FORECAST_DAYS = 3

RISK_LEVELS = ["Low", "Medium", "High"]
