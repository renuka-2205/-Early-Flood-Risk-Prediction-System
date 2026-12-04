"""Cleaning, timestamp normalisation and integration (Module 2)."""
import re

import numpy as np
import pandas as pd

from backend import config

MEASUREMENTS = ["rainfall_mm", "humidity_pct", "soil_moisture", "river_discharge"]
# Physically possible ranges. Only impossible values are removed: extreme but real
# readings are exactly what a flood model has to learn from.
VALID_RANGES = {
    "rainfall_mm": (0, 1000),
    "humidity_pct": (0, 100),
    "soil_moisture": (0, 1),
    "river_discharge": (0, 150000),
}
MAX_GAP_DAYS = 7
MAX_EVENT_DAYS = 31


def clean_readings(frame):
    """Return (clean daily readings, report of everything that was changed)."""
    report = {"rows_in": int(len(frame))}
    data = frame.copy()

    data["date"] = pd.to_datetime(data["date"], errors="coerce", format="mixed")
    report["bad_timestamps"] = int(data["date"].isna().sum())
    data = data.dropna(subset=["date"])
    data["date"] = data["date"].dt.normalize()

    duplicated = data.duplicated(subset="date", keep="last")
    report["duplicates_removed"] = int(duplicated.sum())
    data = data[~duplicated].sort_values("date")

    report["non_numeric"] = {}
    report["impossible_values"] = {}
    report["extreme_values_kept"] = {}
    for column in MEASUREMENTS:
        numbers = pd.to_numeric(data[column], errors="coerce")
        report["non_numeric"][column] = int((data[column].notna() & numbers.isna()).sum())
        low, high = VALID_RANGES[column]
        impossible = numbers.notna() & ~numbers.between(low, high)
        report["impossible_values"][column] = int(impossible.sum())
        data[column] = numbers.mask(impossible)
        q1, q3 = data[column].quantile([0.25, 0.75])
        report["extreme_values_kept"][column] = int((data[column] > q3 + 1.5 * (q3 - q1)).sum())

    report["missing_before_fill"] = {c: int(data[c].isna().sum()) for c in MEASUREMENTS}
    # Fill short gaps from earlier days only, so no future value reaches a past row.
    data[MEASUREMENTS] = data[MEASUREMENTS].ffill(limit=MAX_GAP_DAYS)
    before = len(data)
    data = data.dropna(subset=MEASUREMENTS)
    report["rows_dropped_long_gaps"] = int(before - len(data))
    report["rows_out"] = int(len(data))
    return data.reset_index(drop=True), report


def _readings_of(text):
    """Both ways of reading a date such as 07-01-2017: day first, then month first."""
    options = []
    for layout in ("%d-%m-%Y", "%m-%d-%Y"):
        value = pd.to_datetime(str(text).split(" ")[0], format=layout, errors="coerce")
        if pd.notna(value) and value not in options:
            options.append(value)
    return options


def parse_event_dates(start_text, end_text, duration):
    """
    (start, end) of one inventory record.

    The inventory mixes day-first and month-first dates. The reading that agrees
    with the duration column is used; failing that, the shortest forward span,
    preferring day-first.
    """
    starts, ends = _readings_of(start_text), _readings_of(end_text)
    if not starts:
        return pd.NaT, pd.NaT
    pairs = [(s, e) for s in starts for e in ends if e >= s]
    if not pairs:
        return starts[0], starts[0]
    if pd.notna(duration):
        return min(pairs, key=lambda pair: abs((pair[1] - pair[0]).days + 1 - duration))
    return min(pairs, key=lambda pair: (pair[1] - pair[0]).days)


def load_flood_events(path=config.FLOOD_EVENTS_CSV):
    """Flood records naming Kamrup or Guwahati, with parsed start and end dates."""
    inventory = pd.read_csv(path, low_memory=False)
    places = (inventory["Districts"].astype("string").fillna("") + " "
              + inventory["Location"].astype("string").fillna(""))
    return _event_dates(inventory[places.str.contains("Kamrup|Guwahati|Gauhati", case=False)])


def distance_km(lat1, lon1, lat2, lon2):
    """Great-circle distance; works on numbers or arrays."""
    lat1, lat2 = np.radians(lat1), np.radians(lat2)
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371 * np.arcsin(np.sqrt(a))


def flood_events_near(lat, lon, districts=(), state="", radius_km=50,
                      path=config.FLOOD_EVENTS_CSV):
    """
    Flood records for any place in India.

    A record counts if its coordinates lie within `radius_km`, or if it names one of
    `districts` (whole words) in the same state.
    """
    inventory = pd.read_csv(path, low_memory=False)
    lats = pd.to_numeric(inventory["Latitude"], errors="coerce")
    lons = pd.to_numeric(inventory["Longitude"], errors="coerce")
    near = pd.Series(distance_km(lat, lon, lats, lons) <= radius_km, index=inventory.index)

    names = [str(d).strip() for d in districts if str(d).strip()]
    if names:
        places = (inventory["Districts"].astype("string").fillna("") + " "
                  + inventory["Location"].astype("string").fillna(""))
        pattern = r"\b(?:" + "|".join(map(re.escape, names)) + r")\b"
        named = places.str.contains(pattern, case=False, regex=True)
        if state:
            named &= inventory["State"].astype("string").fillna("").str.contains(
                re.escape(state), case=False, regex=True)
        near |= named
    return _event_dates(inventory[near.fillna(False)])


def _event_dates(local):
    if local.empty:
        return pd.DataFrame({"start_date": pd.Series(dtype="datetime64[ns]"),
                             "end_date": pd.Series(dtype="datetime64[ns]")})
    durations = pd.to_numeric(local["Duration(Days)"], errors="coerce")
    parsed = [parse_event_dates(s, e, d)
              for s, e, d in zip(local["Start Date"], local["End Date"], durations)]
    events = pd.DataFrame(parsed, columns=["start_date", "end_date"]).dropna()
    # Guard against season-long entries.
    limit = events["start_date"] + pd.Timedelta(days=MAX_EVENT_DAYS - 1)
    events["end_date"] = np.minimum(events["end_date"], limit)
    return events.drop_duplicates().sort_values("start_date").reset_index(drop=True)


def flood_day_series(dates, events):
    """1 for every date covered by a recorded flood, otherwise 0."""
    flags = pd.Series(0, index=pd.DatetimeIndex(dates))
    for event in events.itertuples():
        flags.loc[(flags.index >= event.start_date) & (flags.index <= event.end_date)] = 1
    return flags


def landslide_thresholds(readings, path=config.LANDSLIDE_CSV, radius_km=250):
    """
    Three-day rainfall totals seen on days with recorded landslides near the city.

    The median and the 75th percentile become the Moderate and High limits.
    """
    catalog = pd.read_csv(path, usecols=["event_date", "latitude", "longitude"]).dropna()
    nearby = catalog[distance_km(config.CITY_LAT, config.CITY_LON,
                                 catalog["latitude"], catalog["longitude"]) <= radius_km]

    days = pd.to_datetime(nearby["event_date"], errors="coerce", format="mixed").dt.normalize()
    totals = readings.set_index("date")["rainfall_mm"].rolling(3, min_periods=1).sum()
    observed = totals.reindex(days.dropna()).dropna()
    return {
        "moderate_mm": round(float(observed.quantile(0.50)), 1),
        "high_mm": round(float(observed.quantile(0.75)), 1),
        "events_used": int(len(observed)),
        "radius_km": radius_km,
    }
