from datetime import datetime, timedelta

import pandas as pd
import pytest

from backend import config, database, features, monitoring
from backend.prediction import ModelNotTrained, Predictor, predictor

LIMITS = {"moderate_mm": 50, "high_mm": 90}


def frame(dates, rain=10.0, discharge=1000.0):
    return pd.DataFrame({"date": pd.to_datetime(dates), "rainfall_mm": rain,
                         "humidity_pct": 80.0, "soil_moisture": 0.45,
                         "river_discharge": discharge})


def stored(day):
    return database.query("SELECT * FROM readings WHERE date = ?", (day,))[0]


def test_totals_follow_the_calendar_when_days_are_missing():
    readings = frame(["2000-06-01", "2000-06-02", "2000-06-20"])
    readings["river_discharge"] = [1000.0, 2000.0, 9000.0]
    events = pd.DataFrame(columns=["start_date", "end_date"])

    last = features.build_features(readings, events, LIMITS).iloc[-1]

    assert last["rain_3d"] == 10.0
    assert last["rain_7d"] == 10.0
    assert last["discharge_change_3d"] == 0


def test_features_before_any_reading_is_an_error(empty_db):
    with pytest.raises(LookupError):
        monitoring.features_for()


def test_asking_for_a_day_without_a_reading_is_an_error(empty_db):
    database.save_readings(frame(["2020-06-01"]), "history")

    with pytest.raises(LookupError):
        monitoring.features_for("2020-06-05")


def test_seeding_without_downloads_leaves_the_database_empty(empty_db, monkeypatch):
    monkeypatch.setattr(config, "WEATHER_CSV", empty_db / "missing.csv")

    monitoring.seed_database()

    assert database.query("SELECT COUNT(*) AS n FROM readings")[0]["n"] == 0


def test_seeding_runs_only_once(empty_db, monkeypatch):
    database.save_readings(frame(["2020-06-01"]), "manual")
    monkeypatch.setattr(monitoring, "load_source_readings",
                        lambda: pytest.fail("must not reload"))

    monitoring.seed_database()


def test_online_values_do_not_replace_typed_or_imported_readings(empty_db, monkeypatch):
    database.save_readings(frame(["2020-06-01"], rain=11.0), "manual")
    database.save_readings(frame(["2020-06-02"], rain=22.0), "import")
    database.save_readings(frame(["2020-06-03"], rain=33.0), "history")
    monkeypatch.setattr(monitoring.sources, "fetch_recent",
                        lambda: frame(["2020-06-01", "2020-06-02", "2020-06-03"], rain=1.0))

    monitoring.fetch_online()

    assert stored("2020-06-01")["rainfall_mm"] == 11.0
    assert stored("2020-06-02")["rainfall_mm"] == 22.0
    assert stored("2020-06-03")["rainfall_mm"] == 1.0
    assert database.get_settings()["last_fetch"]


def test_failed_fetch_is_recorded_and_stored_data_kept(empty_db, monkeypatch):
    def down():
        raise OSError("no network")

    monkeypatch.setattr(monitoring.sources, "fetch_recent", down)

    assert monitoring.fetch_online() == 0
    assert "Could not reach" in database.get_settings()["last_fetch_error"]


def test_check_predicts_once_until_the_readings_change(fresh_client):
    first = monitoring.run_check()
    second = monitoring.run_check()

    assert first["new"] is True and second["new"] is False
    assert first["level"] == second["level"]
    assert database.get_settings()["last_run"]


def test_check_fetches_only_when_online_is_enabled(fresh_client, monkeypatch):
    calls = []
    monkeypatch.setattr(monitoring, "fetch_online", lambda: calls.append(1))

    monitoring.run_check()
    database.set_settings({"online_enabled": True})
    monitoring.run_check()

    assert calls == [1]


def test_schedule_respects_switch_and_interval():
    base = {"auto_enabled": True, "interval_minutes": 60, "last_run": ""}
    recent = datetime.now().isoformat()
    old = (datetime.now() - timedelta(hours=2)).isoformat()

    assert monitoring._due(base)
    assert not monitoring._due({**base, "auto_enabled": False})
    assert not monitoring._due({**base, "last_run": recent})
    assert monitoring._due({**base, "last_run": old})


class Stop(BaseException):
    pass


@pytest.mark.parametrize("outcome", [None, LookupError("empty"), ModelNotTrained("none"),
                                     RuntimeError("boom")])
def test_scheduler_survives_failures(empty_db, monkeypatch, outcome):
    calls = []

    def check():
        calls.append(1)
        if outcome:
            raise outcome

    def sleep(seconds):
        if len(calls) >= 2:
            raise Stop

    class Inline:
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            with pytest.raises(Stop):
                self.target()

    monkeypatch.setattr(monitoring, "run_check", check)
    monkeypatch.setattr(monitoring.time, "sleep", sleep)
    monkeypatch.setattr(monitoring.threading, "Thread", Inline)

    monitoring.start_scheduler()

    assert len(calls) == 2


def test_untrained_project_reports_what_to_run(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)

    with pytest.raises(ModelNotTrained, match="train_models"):
        Predictor().bundle


def test_unknown_model_name_falls_back_to_the_active_one(fresh_client):
    _, values = monitoring.features_for()

    assert predictor.predict(values, "nonsense")["model"] == predictor.bundle["active"]
