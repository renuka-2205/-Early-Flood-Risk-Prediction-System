import pandas as pd

from backend import features, preprocessing

LIMITS = {"moderate_mm": 50, "high_mm": 90}


def readings(days=40, start="2000-06-01"):
    return pd.DataFrame({
        "date": pd.date_range(start, periods=days),
        "rainfall_mm": [float(i % 10) for i in range(days)],
        "humidity_pct": 70.0,
        "soil_moisture": 0.4,
        "river_discharge": [1000.0 + i for i in range(days)],
    })


def events(*pairs):
    return pd.DataFrame([(pd.Timestamp(a), pd.Timestamp(b)) for a, b in pairs],
                        columns=["start_date", "end_date"])


def test_cleaning_removes_duplicates_and_impossible_values():
    frame = readings(5)
    frame["date"] = frame["date"].dt.strftime("%Y-%m-%d")
    frame = pd.concat([frame, frame.iloc[[2]]], ignore_index=True)
    frame["humidity_pct"] = frame["humidity_pct"].astype(object)
    frame.loc[1, "humidity_pct"] = 400
    frame.loc[3, "humidity_pct"] = "s"

    clean, report = preprocessing.clean_readings(frame)

    assert len(clean) == 5
    assert report["duplicates_removed"] == 1
    assert report["impossible_values"]["humidity_pct"] == 1
    assert report["non_numeric"]["humidity_pct"] == 1
    assert clean["humidity_pct"].between(0, 100).all()


def test_gaps_are_filled_from_the_past_only():
    frame = readings(4)
    frame.loc[0, "rainfall_mm"] = None
    frame.loc[2, "rainfall_mm"] = None

    clean, report = preprocessing.clean_readings(frame)

    assert report["rows_dropped_long_gaps"] == 1  # nothing earlier to fill the first day
    assert clean.loc[1, "rainfall_mm"] == clean.loc[0, "rainfall_mm"]


def test_extreme_rainfall_is_kept():
    frame = readings(30)
    frame.loc[10, "rainfall_mm"] = 400.0

    clean, _ = preprocessing.clean_readings(frame)

    assert clean["rainfall_mm"].max() == 400.0


def test_month_first_flood_dates_are_resolved_by_duration():
    start, end = preprocessing.parse_event_dates("07-01-2017 00:00", "07-07-2017 00:00", 7)

    assert (start, end) == (pd.Timestamp("2017-07-01"), pd.Timestamp("2017-07-07"))


def test_day_first_flood_dates():
    start, end = preprocessing.parse_event_dates("02-07-1967 00:00", "08-07-1967 00:00", 7)

    assert (start, end) == (pd.Timestamp("1967-07-02"), pd.Timestamp("1967-07-08"))


def test_flood_records_with_unusable_end_or_duration():
    day = pd.Timestamp("2017-07-05")
    no_start = preprocessing.parse_event_dates(None, "07-07-2017", 3)

    assert pd.isna(no_start[0]) and pd.isna(no_start[1])
    assert preprocessing.parse_event_dates("05-07-2017", None, 3) == (day, day)
    assert preprocessing.parse_event_dates("07-01-2017", "07-07-2017", None) == (
        pd.Timestamp("2017-07-01"), pd.Timestamp("2017-07-07"))


def test_all_six_factors_are_represented():
    assert list(features.FACTOR_FEATURES) == [
        "Rainfall", "River level", "Humidity", "Historical floods", "Landslide risk",
        "Groundwater"]


def test_features_do_not_use_future_data():
    full = readings(40)
    known = events(("2000-06-05", "2000-06-07"), ("2000-07-05", "2000-07-06"))

    whole = features.build_features(full, known, LIMITS)
    cut = features.build_features(full.iloc[:20], known, LIMITS)

    pd.testing.assert_frame_equal(whole.iloc[:20], cut)


def test_target_looks_only_ahead():
    frame = features.build_features(readings(20), events(("2000-06-10", "2000-06-10")), LIMITS)

    data = features.add_target(frame, events(("2000-06-10", "2000-06-10")), horizon=3)

    labelled = [str(d.date()) for d in data.index[data["target"] == 1]]
    assert labelled == ["2000-06-07", "2000-06-08", "2000-06-09"]


def test_landslide_index_levels():
    assert list(features.landslide_index([10, 60, 120], LIMITS)) == [0, 1, 2]
