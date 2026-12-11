
"""Data collection: public web services and files (Module 1)."""

import logging
import time
import threading
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime

import pandas as pd
import requests

from backend import config

logger = logging.getLogger(__name__)

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
RIVER_URL = "https://flood-api.open-meteo.com/v1/flood"

FLOOD_EVENTS_URL = (
    "https://zenodo.org/records/16994648/files/"
    "India_Flood_Inventory_v3.csv?download=1"
)

LANDSLIDE_URL = (
    "https://data.nasa.gov/docs/legacy/Global_Landslide_Catalog_Export/"
    "Global_Landslide_Catalog_Export_rows.csv"
)

PINCODE_URL = "https://api.postalpincode.in/pincode/{}"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

USER_AGENT = {
    "User-Agent": "EarlyFloodRiskPrediction/1.0 (academic project)",
    "Accept": "application/json",
}

RIVER_GRID_STEP = 0.05
RIVER_SEARCH_STEPS = 4

# Cache successful weather and river responses for 30 minutes.
CACHE_TTL = 30 * 60
_DATA_CACHE = {}
_CACHE_LOCK = threading.Lock()


def _cache_get(key):
    """Return cached data if it is still valid."""

    with _CACHE_LOCK:
        item = _DATA_CACHE.get(key)

        if item is None:
            return None

        saved_time, value = item

        if time.time() - saved_time > CACHE_TTL:
            del _DATA_CACHE[key]
            return None

        return value


def _cache_set(key, value):
    """Store successful data in the cache."""

    with _CACHE_LOCK:
        _DATA_CACHE[key] = (time.time(), value)


def _retry_delay(response, attempt):
    """Respect Retry-After when an API returns HTTP 429."""

    retry_after = response.headers.get("Retry-After")

    if retry_after:
        try:
            return min(max(float(retry_after), 1), 60)
        except ValueError:
            try:
                retry_date = parsedate_to_datetime(retry_after)
                delay = (
                    retry_date - datetime.now(timezone.utc)
                ).total_seconds()
                return min(max(delay, 1), 60)
            except Exception:
                pass

    return min(15 * attempt, 60)


def _get(url, params=None, attempts=4, timeout=120):
    """GET request with retries and rate-limit handling."""

    for attempt in range(1, attempts + 1):
        response = None

        try:
            response = requests.get(
                url,
                params=params,
                timeout=timeout,
            )

            logger.info(
                "API request: %s | Status: %s",
                response.url,
                response.status_code,
            )

            response.raise_for_status()
            return response

        except requests.RequestException:
            logger.exception(
                "API request failed: %s | Attempt %s/%s",
                url,
                attempt,
                attempts,
            )

            if attempt == attempts:
                raise

            if response is not None and response.status_code == 429:
                delay = _retry_delay(response, attempt)
            else:
                delay = min(5 * attempt, 30)

            logger.warning(
                "Retrying API request in %s seconds",
                delay,
            )
            time.sleep(delay)


def _get_json(url, params=None, headers=None, timeout=30):
    """GET JSON with detailed error logging."""

    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=timeout,
        )

        logger.info(
            "API request: %s | Status: %s",
            response.url,
            response.status_code,
        )

        response.raise_for_status()
        return response.json()

    except Exception:
        logger.exception(
            "External API request failed: %s",
            url,
        )
        raise


def fetch_weather_history(start, end):
    daily = _get(
        ARCHIVE_URL,
        {
            "latitude": config.CITY_LAT,
            "longitude": config.CITY_LON,
            "start_date": start,
            "end_date": end,
            "timezone": "Asia/Kolkata",
            "daily": (
                "precipitation_sum,"
                "relative_humidity_2m_mean,"
                "soil_moisture_100_to_255cm_mean"
            ),
        },
    ).json()["daily"]

    return pd.DataFrame({
        "date": daily["time"],
        "rainfall_mm": daily["precipitation_sum"],
        "humidity_pct": daily["relative_humidity_2m_mean"],
        "soil_moisture": daily[
            "soil_moisture_100_to_255cm_mean"
        ],
    })


def fetch_river_history(start, end):
    daily = _get(
        RIVER_URL,
        {
            "latitude": config.RIVER_LAT,
            "longitude": config.RIVER_LON,
            "start_date": start,
            "end_date": end,
            "daily": "river_discharge",
        },
    ).json()["daily"]

    return pd.DataFrame({
        "date": daily["time"],
        "river_discharge": daily["river_discharge"],
    })


def fetch_recent(past_days=30):
    """Recent observations up to today."""

    weather = _get(
        FORECAST_URL,
        {
            "latitude": config.CITY_LAT,
            "longitude": config.CITY_LON,
            "timezone": "Asia/Kolkata",
            "models": "ecmwf_ifs025",
            "past_days": past_days,
            "forecast_days": 1,
            "daily": (
                "precipitation_sum,"
                "relative_humidity_2m_mean"
            ),
            "hourly": "soil_moisture_100_to_255cm",
        },
        attempts=3,
        timeout=30,
    ).json()

    river = _get(
        RIVER_URL,
        {
            "latitude": config.RIVER_LAT,
            "longitude": config.RIVER_LON,
            "past_days": past_days,
            "forecast_days": 1,
            "daily": "river_discharge",
        },
        attempts=3,
        timeout=30,
    ).json()["daily"]

    daily = weather["daily"]

    frame = pd.DataFrame({
        "date": daily["time"],
        "rainfall_mm": daily["precipitation_sum"],
        "humidity_pct": daily["relative_humidity_2m_mean"],
    })

    hourly = pd.DataFrame({
        "date": [
            stamp[:10]
            for stamp in weather["hourly"]["time"]
        ],
        "soil_moisture": weather["hourly"][
            "soil_moisture_100_to_255cm"
        ],
    })

    soil = hourly.groupby(
        "date",
        as_index=False,
    )["soil_moisture"].mean()

    discharge = pd.DataFrame({
        "date": river["time"],
        "river_discharge": river["river_discharge"],
    })

    frame = (
        frame.merge(soil, on="date", how="left")
        .merge(discharge, on="date", how="left")
    )

    return frame[
        frame["date"] <= date.today().isoformat()
    ]


def fetch_post_offices(pincode):
    """Fetch Indian post offices for a pincode."""

    reply = _get_json(
        PINCODE_URL.format(pincode),
        headers=USER_AGENT,
    )

    entry = (
        reply[0]
        if isinstance(reply, list) and reply
        else {}
    )

    if entry.get("Status") != "Success":
        return []

    return entry.get("PostOffice") or []


def geocode_pincode(pincode, fallbacks=()):
    """Return latitude, longitude, display name and lookup method."""

    found = _get_json(
        NOMINATIM_URL,
        {
            "postalcode": pincode,
            "country": "India",
            "format": "json",
            "limit": 1,
        },
        headers=USER_AGENT,
    )

    if found:
        return (
            float(found[0]["lat"]),
            float(found[0]["lon"]),
            found[0]["display_name"],
            "pincode",
        )

    for name in fallbacks:
        found = _get_json(
            NOMINATIM_URL,
            {
                "q": f"{name}, India",
                "countrycodes": "in",
                "format": "json",
                "limit": 1,
            },
            headers=USER_AGENT,
        )

        if found:
            return (
                float(found[0]["lat"]),
                float(found[0]["lon"]),
                found[0]["display_name"],
                "place name",
            )

    for name in fallbacks:
        result = _get_json(
            GEOCODE_URL,
            {
                "name": name.split(",")[0],
                "countryCode": "IN",
                "count": 1,
            },
        ).get("results")

        if result:
            return (
                result[0]["latitude"],
                result[0]["longitude"],
                result[0]["name"],
                "place name",
            )

    return None


def fetch_area_weather(
    lat,
    lon,
    past_days=7,
    forecast_days=8,
):
    """Fetch weather data, reusing cached results when available."""

    cache_key = (
        "weather",
        round(float(lat), 4),
        round(float(lon), 4),
        past_days,
        forecast_days,
    )

    cached = _cache_get(cache_key)

    if cached is not None:
        logger.info(
            "Using cached weather data for %.4f, %.4f",
            lat,
            lon,
        )
        return cached.copy(deep=True)

    weather = _get(
        FORECAST_URL,
        {
            "latitude": round(lat, 4),
            "longitude": round(lon, 4),
            "timezone": "Asia/Kolkata",
            "models": "ecmwf_ifs025",
            "past_days": past_days,
            "forecast_days": forecast_days,
            "daily": (
                "precipitation_sum,"
                "relative_humidity_2m_mean,"
                "temperature_2m_max,"
                "temperature_2m_min"
            ),
            "hourly": "soil_moisture_100_to_255cm",
        },
        attempts=3,
        timeout=30,
    ).json()

    daily = weather["daily"]

    frame = pd.DataFrame({
        "date": daily["time"],
        "rainfall_mm": daily["precipitation_sum"],
        "humidity_pct": daily[
            "relative_humidity_2m_mean"
        ],
        "temp_max": daily["temperature_2m_max"],
        "temp_min": daily["temperature_2m_min"],
    })

    hourly_data = weather.get("hourly")

    if not hourly_data:
        raise ValueError(
            "Weather API did not return hourly soil moisture."
        )

    hourly = pd.DataFrame({
        "date": [
            stamp[:10]
            for stamp in hourly_data["time"]
        ],
        "soil_moisture": hourly_data[
            "soil_moisture_100_to_255cm"
        ],
    })

    soil = hourly.groupby(
        "date",
        as_index=False,
    )["soil_moisture"].mean()

    result = frame.merge(
        soil,
        on="date",
        how="left",
    )

    _cache_set(cache_key, result.copy(deep=True))

    return result


def fetch_area_river(
    lat,
    lon,
    past_days=7,
    forecast_days=8,
):
    """Find river discharge around a pincode, using cached results."""

    cache_key = (
        "river",
        round(float(lat), 3),
        round(float(lon), 3),
        past_days,
        forecast_days,
    )

    cached = _cache_get(cache_key)

    if cached is not None:
        logger.info(
            "Using cached river data for %.4f, %.4f",
            lat,
            lon,
        )

        frame, river_lat, river_lon = cached

        return frame.copy(deep=True), river_lat, river_lon

    offsets = [
        step * RIVER_GRID_STEP
        for step in range(
            -RIVER_SEARCH_STEPS,
            RIVER_SEARCH_STEPS + 1,
        )
    ]

    cells = [
        (round(lat + dy, 3), round(lon + dx, 3))
        for dy in offsets
        for dx in offsets
    ]

    best = None
    best_mean = 0.0

    batch_size = 9

    for start in range(0, len(cells), batch_size):
        batch = cells[start:start + batch_size]

        try:
            reply = _get(
                RIVER_URL,
                {
                    "latitude": ",".join(
                        str(cell[0]) for cell in batch
                    ),
                    "longitude": ",".join(
                        str(cell[1]) for cell in batch
                    ),
                    "past_days": past_days,
                    "forecast_days": forecast_days,
                    "daily": "river_discharge",
                },
                attempts=3,
                timeout=60,
            ).json()

        except Exception:
            logger.exception(
                "River API batch failed: batch starting at %s",
                start,
            )
            continue

        items = reply if isinstance(reply, list) else [reply]

        for item in items:
            daily = item.get("daily") or {}

            flows = pd.Series(
                daily.get("river_discharge") or [],
                dtype=float,
            )

            if (
                flows.notna().any()
                and flows.mean() > best_mean
            ):
                best = item
                best_mean = float(flows.mean())

    if best is None:
        logger.warning(
            "No usable river data found near %.4f, %.4f",
            lat,
            lon,
        )
        return None, None, None

    daily = best["daily"]

    frame = pd.DataFrame({
        "date": daily["time"],
        "river_discharge": daily["river_discharge"],
    })

    _cache_set(
        cache_key,
        (
            frame.copy(deep=True),
            best["latitude"],
            best["longitude"],
        ),
    )

    return (
        frame,
        best["latitude"],
        best["longitude"],
    )


def download_file(url, path):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    response = _get(
        url,
        timeout=300,
    )

    path.write_bytes(response.content)


def download_all(force=False, log=print):
    """Download every external dataset that is not already available."""

    failures = []

    def step(path, label, action):

        if path.exists() and not force:
            log(f"{label}: already present")
            return

        try:
            path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            action()

            log(
                f"{label}: saved to "
                f"{path.relative_to(config.ROOT)}"
            )

        except Exception as exc:
            failures.append(label)

            log(
                f"{label}: FAILED ({exc})"
            )

            logger.exception(
                "Dataset download failed: %s",
                label,
            )

    step(
        config.WEATHER_CSV,
        "Weather history",
        lambda: fetch_weather_history(
            config.HISTORY_START,
            config.HISTORY_END,
        ).to_csv(
            config.WEATHER_CSV,
            index=False,
        ),
    )

    step(
        config.RIVER_CSV,
        "River discharge history",
        lambda: fetch_river_history(
            config.HISTORY_START,
            config.HISTORY_END,
        ).to_csv(
            config.RIVER_CSV,
            index=False,
        ),
    )

    step(
        config.FLOOD_EVENTS_CSV,
        "India Flood Inventory",
        lambda: download_file(
            FLOOD_EVENTS_URL,
            config.FLOOD_EVENTS_CSV,
        ),
    )

    step(
        config.LANDSLIDE_CSV,
        "NASA Global Landslide Catalog",
        lambda: download_file(
            LANDSLIDE_URL,
            config.LANDSLIDE_CSV,
        ),
    )

    return failures
