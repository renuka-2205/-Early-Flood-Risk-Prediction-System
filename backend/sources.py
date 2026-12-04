"""Data collection: public web services and files (Module 1)."""
import time
from datetime import date

import pandas as pd
import requests

from backend import config

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
RIVER_URL = "https://flood-api.open-meteo.com/v1/flood"
FLOOD_EVENTS_URL = ("https://zenodo.org/records/16994648/files/"
                    "India_Flood_Inventory_v3.csv?download=1")
LANDSLIDE_URL = ("https://data.nasa.gov/docs/legacy/Global_Landslide_Catalog_Export/"
                 "Global_Landslide_Catalog_Export_rows.csv")


def _get(url, params=None, attempts=4, timeout=120):
    """GET with retries and a growing pause between attempts."""
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(url, params=params, timeout=timeout)
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt == attempts:
                raise
            time.sleep(5 * attempt)


def fetch_weather_history(start, end):
    daily = _get(ARCHIVE_URL, {
        "latitude": config.CITY_LAT, "longitude": config.CITY_LON,
        "start_date": start, "end_date": end, "timezone": "Asia/Kolkata",
        "daily": "precipitation_sum,relative_humidity_2m_mean,soil_moisture_100_to_255cm_mean",
    }).json()["daily"]
    return pd.DataFrame({
        "date": daily["time"],
        "rainfall_mm": daily["precipitation_sum"],
        "humidity_pct": daily["relative_humidity_2m_mean"],
        "soil_moisture": daily["soil_moisture_100_to_255cm_mean"],
    })


def fetch_river_history(start, end):
    daily = _get(RIVER_URL, {
        "latitude": config.RIVER_LAT, "longitude": config.RIVER_LON,
        "start_date": start, "end_date": end, "daily": "river_discharge",
    }).json()["daily"]
    return pd.DataFrame({"date": daily["time"], "river_discharge": daily["river_discharge"]})


def fetch_recent(past_days=30):
    """Recent observations up to today, used by the online refresh."""
    weather = _get(FORECAST_URL, {
        "latitude": config.CITY_LAT, "longitude": config.CITY_LON,
        "timezone": "Asia/Kolkata", "models": "ecmwf_ifs025",
        "past_days": past_days, "forecast_days": 1,
        "daily": "precipitation_sum,relative_humidity_2m_mean",
        "hourly": "soil_moisture_100_to_255cm",
    }, attempts=2, timeout=30).json()
    river = _get(RIVER_URL, {
        "latitude": config.RIVER_LAT, "longitude": config.RIVER_LON,
        "past_days": past_days, "forecast_days": 1, "daily": "river_discharge",
    }, attempts=2, timeout=30).json()["daily"]

    daily = weather["daily"]
    frame = pd.DataFrame({
        "date": daily["time"],
        "rainfall_mm": daily["precipitation_sum"],
        "humidity_pct": daily["relative_humidity_2m_mean"],
    })
    hourly = pd.DataFrame({
        "date": [stamp[:10] for stamp in weather["hourly"]["time"]],
        "soil_moisture": weather["hourly"]["soil_moisture_100_to_255cm"],
    })
    soil = hourly.groupby("date", as_index=False)["soil_moisture"].mean()
    discharge = pd.DataFrame({"date": river["time"], "river_discharge": river["river_discharge"]})
    frame = frame.merge(soil, on="date", how="left").merge(discharge, on="date", how="left")
    return frame[frame["date"] <= date.today().isoformat()]


PINCODE_URL = "https://api.postalpincode.in/pincode/{}"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
# Nominatim asks every client to identify itself. Nothing personal is sent.
USER_AGENT = {"User-Agent": "EarlyFloodRiskPrediction/1.0 (academic project)",
              "Accept": "application/json"}
# Spacing of the global river model grid, and how far to look for the main river.
RIVER_GRID_STEP = 0.05
RIVER_SEARCH_STEPS = 4


def _get_json(url, params=None, headers=None, timeout=30):
    response = requests.get(url, params=params, headers=headers, timeout=timeout)
    response.raise_for_status()
    return response.json()


def fetch_post_offices(pincode):
    """Post offices for an Indian pincode from India Post; [] if the pincode is unknown."""
    # India Post drops connections from the default Python client name.
    reply = _get_json(PINCODE_URL.format(pincode), headers=USER_AGENT)
    entry = reply[0] if isinstance(reply, list) and reply else {}
    if entry.get("Status") != "Success":
        return []
    return entry.get("PostOffice") or []


def geocode_pincode(pincode, fallbacks=()):
    """
    (latitude, longitude, display name, how it was found), or None.

    Tries the pincode itself on OpenStreetMap, then each fallback place name.
    """
    found = _get_json(NOMINATIM_URL, {"postalcode": pincode, "country": "India",
                                      "format": "json", "limit": 1}, USER_AGENT)
    if found:
        return float(found[0]["lat"]), float(found[0]["lon"]), found[0]["display_name"], "pincode"
    for name in fallbacks:
        found = _get_json(NOMINATIM_URL, {"q": f"{name}, India", "countrycodes": "in",
                                          "format": "json", "limit": 1}, USER_AGENT)
        if found:
            return (float(found[0]["lat"]), float(found[0]["lon"]),
                    found[0]["display_name"], "place name")
    for name in fallbacks:
        found = _get_json(GEOCODE_URL, {"name": name.split(",")[0], "countryCode": "IN",
                                        "count": 1}).get("results")
        if found:
            return found[0]["latitude"], found[0]["longitude"], found[0]["name"], "place name"
    return None


def fetch_area_weather(lat, lon, past_days=7, forecast_days=8):
    """
    Daily weather from `past_days` ago up to `forecast_days - 1` days ahead.

    The row at position `past_days` is today.
    """
    weather = _get(FORECAST_URL, {
        "latitude": round(lat, 4), "longitude": round(lon, 4),
        "timezone": "Asia/Kolkata", "models": "ecmwf_ifs025",
        "past_days": past_days, "forecast_days": forecast_days,
        "daily": "precipitation_sum,relative_humidity_2m_mean,temperature_2m_max,"
                 "temperature_2m_min",
        "hourly": "soil_moisture_100_to_255cm",
    }, attempts=2, timeout=30).json()
    daily = weather["daily"]
    frame = pd.DataFrame({
        "date": daily["time"],
        "rainfall_mm": daily["precipitation_sum"],
        "humidity_pct": daily["relative_humidity_2m_mean"],
        "temp_max": daily["temperature_2m_max"],
        "temp_min": daily["temperature_2m_min"],
    })
    hourly = pd.DataFrame({
        "date": [stamp[:10] for stamp in weather["hourly"]["time"]],
        "soil_moisture": weather["hourly"]["soil_moisture_100_to_255cm"],
    })
    soil = hourly.groupby("date", as_index=False)["soil_moisture"].mean()
    return frame.merge(soil, on="date", how="left")


def fetch_area_river(lat, lon, past_days=7, forecast_days=8):
    """
    Daily discharge of the largest river near a point, with that grid cell.

    The cell nearest a postcode is often a small stream, while the model learnt
    from the main river, so every cell within about 20 km is checked.
    Returns (frame or None, cell latitude, cell longitude).
    """
    offsets = [step * RIVER_GRID_STEP for step in range(-RIVER_SEARCH_STEPS, RIVER_SEARCH_STEPS + 1)]
    cells = [(round(lat + dy, 3), round(lon + dx, 3)) for dy in offsets for dx in offsets]
    reply = _get(RIVER_URL, {
        "latitude": ",".join(str(c[0]) for c in cells),
        "longitude": ",".join(str(c[1]) for c in cells),
        "past_days": past_days, "forecast_days": forecast_days, "daily": "river_discharge",
    }, attempts=2, timeout=60).json()
    best, best_mean = None, 0.0
    for item in reply if isinstance(reply, list) else [reply]:
        flows = pd.Series(item.get("daily", {}).get("river_discharge") or [], dtype=float)
        if flows.notna().any() and flows.mean() > best_mean:
            best, best_mean = item, float(flows.mean())
    if best is None:
        return None, None, None
    frame = pd.DataFrame({"date": best["daily"]["time"],
                          "river_discharge": best["daily"]["river_discharge"]})
    return frame, best["latitude"], best["longitude"]


def download_file(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    response = _get(url, timeout=300)
    path.write_bytes(response.content)


def download_all(force=False, log=print):
    """Download every external dataset that is not already on disk."""
    failures = []

    def step(path, label, action):
        if path.exists() and not force:
            log(f"{label}: already present")
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            action()
            log(f"{label}: saved to {path.relative_to(config.ROOT)}")
        except Exception as exc:  # keep going so one outage does not block the rest
            failures.append(label)
            log(f"{label}: FAILED ({exc})")

    step(config.WEATHER_CSV, "Weather history",
         lambda: fetch_weather_history(config.HISTORY_START, config.HISTORY_END)
         .to_csv(config.WEATHER_CSV, index=False))
    step(config.RIVER_CSV, "River discharge history",
         lambda: fetch_river_history(config.HISTORY_START, config.HISTORY_END)
         .to_csv(config.RIVER_CSV, index=False))
    step(config.FLOOD_EVENTS_CSV, "India Flood Inventory",
         lambda: download_file(FLOOD_EVENTS_URL, config.FLOOD_EVENTS_CSV))
    step(config.LANDSLIDE_CSV, "NASA Global Landslide Catalog",
         lambda: download_file(LANDSLIDE_URL, config.LANDSLIDE_CSV))
    return failures
