"""Feature engineering for the six flood factors (Module 3)."""
import numpy as np
import pandas as pd

from backend import config
from backend.preprocessing import flood_day_series

FACTOR_FEATURES = {
    "Rainfall": ["rainfall_mm", "rain_3d", "rain_7d"],
    "River level": ["river_discharge", "discharge_change_3d"],
    "Humidity": ["humidity_pct", "humidity_3d"],
    "Historical floods": ["floods_past_30d", "floods_past_365d", "season_flood_rate"],
    "Landslide risk": ["landslide_index"],
    "Groundwater": ["soil_moisture", "soil_change_7d"],
}
FEATURES = [name for names in FACTOR_FEATURES.values() for name in names]
SEASON_WINDOW = 15


def landslide_index(rain_3d, thresholds):
    """0 = low, 1 = moderate, 2 = high."""
    values = np.asarray(rain_3d, dtype=float)
    return ((values >= thresholds["moderate_mm"]).astype(int)
            + (values >= thresholds["high_mm"]).astype(int))


def season_flood_rate(day, flood_days):
    """
    Share of earlier years that had a flood within two weeks of this calendar day.

    `flood_days` is a DatetimeIndex of recorded flood days. Only years before
    `day` that the flood inventory covers are counted.
    """
    day = pd.Timestamp(day)
    first_year = pd.Timestamp(config.HISTORY_START).year
    years = range(first_year, min(day.year, pd.Timestamp(config.LABEL_END).year + 1))
    if not len(years) or not len(flood_days):
        return 0.0
    hits = 0
    window = pd.Timedelta(days=SEASON_WINDOW)
    for year in years:
        centre = day + pd.DateOffset(years=year - day.year)
        left = flood_days.searchsorted(centre - window)
        right = flood_days.searchsorted(centre + window, side="right")
        hits += right > left
    return hits / len(years)


def build_features(readings, events, thresholds):
    """
    Features describing what is known at the end of each day.

    `readings` must be clean, one row per day at most. Windows are measured in
    calendar days, so missing days are never replaced by older ones.
    """
    data = readings.set_index("date").sort_index()
    out = pd.DataFrame(index=data.index)
    rain = data["rainfall_mm"]

    out["rainfall_mm"] = rain
    out["rain_3d"] = rain.rolling("3D").sum()
    out["rain_7d"] = rain.rolling("7D").sum()
    out["river_discharge"] = data["river_discharge"]
    out["discharge_change_3d"] = _change(data["river_discharge"], 3)
    out["humidity_pct"] = data["humidity_pct"]
    out["humidity_3d"] = data["humidity_pct"].rolling("3D").mean()

    # Flood history is counted over the full calendar, even if only recent readings
    # were passed in.
    start = min(pd.Timestamp(config.HISTORY_START), data.index.min())
    flags = flood_day_series(pd.date_range(start, data.index.max()), events)
    out["floods_past_30d"] = flags.rolling(30, min_periods=1).sum().reindex(data.index)
    out["floods_past_365d"] = flags.rolling(365, min_periods=1).sum().reindex(data.index)
    flood_days = pd.DatetimeIndex(flags[flags == 1].index)
    out["season_flood_rate"] = [season_flood_rate(day, flood_days) for day in data.index]

    out["landslide_index"] = landslide_index(out["rain_3d"], thresholds)
    out["soil_moisture"] = data["soil_moisture"]
    out["soil_change_7d"] = _change(data["soil_moisture"], 7)
    return out[FEATURES]


def _change(series, days):
    """Difference from the value `days` calendar days earlier; 0 if there is none."""
    earlier = series.reindex(series.index - pd.Timedelta(days=days))
    return (series - earlier.to_numpy()).fillna(0)


def add_target(features, events, horizon=config.FORECAST_DAYS, label_end=config.LABEL_END):
    """
    Label each day 1 if a flood is recorded on any of the following `horizon` days.

    Days whose outcome is not covered by the flood inventory are removed.
    """
    flags = flood_day_series(features.index, events)
    future = pd.concat([flags.shift(-step) for step in range(1, horizon + 1)], axis=1)
    data = features.copy()
    data["flood_today"] = flags
    data["target"] = future.max(axis=1)
    last_labelled = pd.Timestamp(label_end) - pd.Timedelta(days=horizon)
    data = data[(data.index <= last_labelled) & data["target"].notna()]
    data["target"] = data["target"].astype(int)
    return data
