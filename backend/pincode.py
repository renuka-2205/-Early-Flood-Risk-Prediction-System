
"""
Flood risk for any Indian pincode.

Pincode -> place and coordinates -> last 7 days and next 7 days of weather and river
flow -> the flood risk for today and each forecast day.
"""

import functools
import logging
import re
from datetime import datetime

import pandas as pd
import requests

from backend import config, database, monitoring, sources
from backend.features import build_features
from backend.prediction import MODEL_LABELS, predictor
from backend.preprocessing import clean_readings, distance_km, flood_events_near
from backend.recommendations import recommend

PINCODE_PATTERN = re.compile(r"[1-9][0-9]{5}")
PAST_DAYS = 7
FORECAST_DAYS = 7

CITY_RADIUS_KM = 30
FLOOD_RADIUS_KM = 50


class InvalidPincode(ValueError):
    pass


class PincodeNotFound(LookupError):
    pass


class ServiceUnavailable(RuntimeError):
    pass


def validate(pincode):
    pincode = str(pincode).strip()

    if not PINCODE_PATTERN.fullmatch(pincode):
        raise InvalidPincode(
            "A pincode has 6 digits and does not start with 0."
        )

    return pincode


@functools.lru_cache(maxsize=256)
def lookup(pincode):
    """Place names and coordinates for a pincode."""

    pincode = validate(pincode)

    try:
        offices = sources.fetch_post_offices(pincode)
    except (requests.RequestException, ValueError) as exc:
        logging.exception("India Post lookup failed: %s", exc)
        offices = []

    district = offices[0].get("District", "") if offices else ""
    state = offices[0].get("State", "") if offices else ""

    names = list(
        dict.fromkeys(
            office.get("Name", "")
            for office in offices
            if office.get("Name")
        )
    )

    fallbacks = []

    if names:
        fallbacks.append(f"{names[0]}, {district}, {state}")

    if district:
        fallbacks.append(f"{district}, {state}")

    try:
        point = sources.geocode_pincode(pincode, fallbacks)

    except (requests.RequestException, ValueError) as exc:
        logging.exception("Location lookup failed: %s", exc)

        raise ServiceUnavailable(
            "Could not reach the location service. Please try again later."
        ) from exc

    if point is None:
        raise PincodeNotFound(
            f"No place was found for pincode {pincode}."
        )

    lat, lon, display, method = point

    if not state:
        parts = [part.strip() for part in display.split(",")]
        state = parts[-2] if len(parts) >= 2 else ""

    return {
        "pincode": pincode,
        "place": names[0] if names else display.split(",")[0].strip(),
        "post_offices": names,
        "district": district,
        "state": state,
        "display_name": display,
        "latitude": round(float(lat), 4),
        "longitude": round(float(lon), 4),
        "found_by": method,
    }


def _flood_events(place):

    near_city = distance_km(
        place["latitude"],
        place["longitude"],
        config.CITY_LAT,
        config.CITY_LON,
    ) <= CITY_RADIUS_KM

    if near_city:
        return monitoring.flood_events()

    if not config.FLOOD_EVENTS_CSV.exists():
        return pd.DataFrame({
            "start_date": pd.Series(dtype="datetime64[ns]"),
            "end_date": pd.Series(dtype="datetime64[ns]"),
        })

    districts = [place["district"]] if place["district"] else []

    return flood_events_near(
        place["latitude"],
        place["longitude"],
        districts,
        place["state"],
        FLOOD_RADIUS_KM,
    )


def _fetch(place):
    """
    Fetch weather and river data independently.

    If river data is unavailable, continue with zero river discharge.
    Weather data is required for the forecast.
    """

    lat = place["latitude"]
    lon = place["longitude"]

    # 1. Fetch weather data
    try:
        weather = sources.fetch_area_weather(
            lat,
            lon,
            PAST_DAYS,
            FORECAST_DAYS + 1,
        )

        if weather is None or weather.empty:
            raise ServiceUnavailable(
                "Weather service returned no data."
            )

    except Exception as exc:
        logging.exception(
            "Pincode weather API failed: %s",
            exc,
        )

        raise ServiceUnavailable(
            "Could not download weather data. Please try again later."
        ) from exc

    # 2. Fetch river data separately
    river = None
    river_lat = None
    river_lon = None

    try:
        river, river_lat, river_lon = sources.fetch_area_river(
            lat,
            lon,
            PAST_DAYS,
            FORECAST_DAYS + 1,
        )

    except Exception as exc:
        logging.exception(
            "Pincode river API failed: %s",
            exc,
        )

        river = None

    # 3. Combine available data
    if river is None:

        data = weather.assign(
            river_discharge=0.0
        )

        river_info = None

    else:

        data = weather.merge(
            river,
            on="date",
            how="left",
        )

        data["river_discharge"] = (
            data["river_discharge"].fillna(0.0)
        )

        river_info = {
            "latitude": river_lat,
            "longitude": river_lon,
            "distance_km": round(
                float(
                    distance_km(
                        lat,
                        lon,
                        river_lat,
                        river_lon,
                    )
                ),
                1,
            ),
        }

    return data, river_info


def forecast(pincode, model_name=None):
    """Everything the pincode page shows."""

    place = lookup(validate(pincode))

    raw, river = _fetch(place)

    today = raw["date"].iloc[PAST_DAYS]

    measurements = [
        "date",
        "rainfall_mm",
        "humidity_pct",
        "soil_moisture",
        "river_discharge",
    ]

    readings, report = clean_readings(
        raw[measurements]
    )

    if readings.empty or today not in set(
        readings["date"].dt.strftime("%Y-%m-%d")
    ):
        raise ServiceUnavailable(
            "The weather service returned incomplete data. Try again."
        )

    events = _flood_events(place)

    features = build_features(
        readings,
        events,
        monitoring.thresholds(),
    )

    model_name = (
        model_name
        if model_name in MODEL_LABELS
        else database.get_settings()["active_model"]
        or predictor.bundle["active"]
    )

    extras = raw.set_index("date")[
        ["temp_max", "temp_min"]
    ]

    by_date = readings.set_index("date")

    days = []
    outlook = []

    for stamp, row in features.iterrows():

        day = stamp.strftime("%Y-%m-%d")

        source = by_date.loc[stamp]

        entry = {
            "date": day,
            "kind": (
                "past"
                if day < today
                else "today"
                if day == today
                else "forecast"
            ),
            "rainfall_mm": round(
                float(source["rainfall_mm"]), 2
            ),
            "humidity_pct": round(
                float(source["humidity_pct"]), 1
            ),
            "soil_moisture": round(
                float(source["soil_moisture"]), 4
            ),
            "river_discharge": round(
                float(source["river_discharge"]), 2
            ),
            "temp_max": _number(
                extras["temp_max"].get(day)
            ),
            "temp_min": _number(
                extras["temp_min"].get(day)
            ),
            "rain_3d": round(
                float(row["rain_3d"]), 1
            ),
            "landslide_index": int(
                row["landslide_index"]
            ),
        }

        if day >= today:

            values = {
                key: round(float(value), 4)
                for key, value in row.items()
            }

            result = predictor.predict(
                values,
                model_name,
            )

            entry.update(
                probability=result["probability"],
                level=result["level"],
            )

            outlook.append(
                (day, values, result)
            )

        days.append(entry)

    if not outlook:
        raise ServiceUnavailable(
            "No forecast days were returned. Please try again."
        )

    def described(item):

        day, values, result = item

        return {
            **result,
            "date": day,
            "values": values,
            "factors": predictor.factor_summary(values),
            "recommendations": recommend(
                result["level"],
                int(values["landslide_index"]),
            ),
        }

    today_item = outlook[0]

    peak_item = max(
        outlook,
        key=lambda item: item[2]["probability"],
    )

    return {
        "location": place,
        "river": river,
        "generated_at": datetime.now().isoformat(
            timespec="seconds"
        ),
        "today": today,
        "days": days,
        "now": described(today_item),
        "peak": described(peak_item),
        "model": model_name,
        "model_label": MODEL_LABELS[model_name],
        "models": MODEL_LABELS,
        "flood_records_found": int(len(events)),
        "notes": _notes(
            place,
            river,
            events,
            report,
        ),
    }


def _number(value):

    return (
        None
        if value is None or pd.isna(value)
        else round(float(value), 1)
    )


def _notes(place, river, events, report):

    notes = []

    if distance_km(
        place["latitude"],
        place["longitude"],
        config.CITY_LAT,
        config.CITY_LON,
    ) > CITY_RADIUS_KM:

        notes.append(
            "The models learnt from Guwahati data. "
            "For other places the result is an approximate guide only."
        )

    if river is None:

        notes.append(
            "No river data was available, so river flow is taken as zero. "
            "This may underestimate flood risk."
        )

    if events.empty:

        notes.append(
            "No past floods are recorded near this place in the India Flood Inventory."
        )

    filled = sum(
        report["missing_before_fill"].values()
    )

    if filled:

        notes.append(
            f"{filled} missing values in the downloaded data "
            "were filled from the previous day."
        )

    notes.append(
        "Weather and river values come from global forecast models "
        "(Open-Meteo), not local gauges. Follow official warnings."
    )

    return notes
