from datetime import date, timedelta

import pytest
import requests

from backend import config, sources


class Reply:
    def __init__(self, payload=None, content=b"", fail=False):
        self.payload, self.content, self.fail = payload, content, fail

    def raise_for_status(self):
        if self.fail:
            raise requests.HTTPError("server error")

    def json(self):
        return self.payload


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(sources.time, "sleep", lambda seconds: None)


def replies(monkeypatch, *items):
    queue, calls = list(items), []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params))
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(sources.requests, "get", fake_get)
    return calls


def test_request_is_retried_then_succeeds(monkeypatch):
    calls = replies(monkeypatch, requests.ConnectionError("down"), Reply(fail=True), Reply({}))

    assert sources._get("http://x").json() == {}
    assert len(calls) == 3


def test_request_gives_up_after_the_last_attempt(monkeypatch):
    calls = replies(monkeypatch, *[requests.ConnectionError("down")] * 2)

    with pytest.raises(requests.ConnectionError):
        sources._get("http://x", attempts=2)
    assert len(calls) == 2


def test_history_responses_become_columns(monkeypatch):
    replies(monkeypatch,
            Reply({"daily": {"time": ["2020-01-01"], "precipitation_sum": [1.5],
                             "relative_humidity_2m_mean": [80],
                             "soil_moisture_100_to_255cm_mean": [0.4]}}),
            Reply({"daily": {"time": ["2020-01-01"], "river_discharge": [900]}}))

    weather = sources.fetch_weather_history("2020-01-01", "2020-01-01")
    river = sources.fetch_river_history("2020-01-01", "2020-01-01")

    assert list(weather.columns) == ["date", "rainfall_mm", "humidity_pct", "soil_moisture"]
    assert river.loc[0, "river_discharge"] == 900


def test_recent_data_averages_soil_hours_and_drops_future_days(monkeypatch):
    today = date.today().isoformat()
    later = (date.today() + timedelta(days=1)).isoformat()
    calls = replies(
        monkeypatch,
        Reply({"daily": {"time": [today, later], "precipitation_sum": [2, 9],
                         "relative_humidity_2m_mean": [70, 71]},
               "hourly": {"time": [f"{today}T00:00", f"{today}T01:00"],
                          "soil_moisture_100_to_255cm": [0.40, 0.50]}}),
        Reply({"daily": {"time": [today], "river_discharge": [1200]}}))

    frame = sources.fetch_recent()

    assert list(frame["date"]) == [today]
    assert frame.iloc[0]["soil_moisture"] == pytest.approx(0.45)
    assert frame.iloc[0]["river_discharge"] == 1200
    # Nothing but the location and date range leaves the computer.
    assert set(calls[0][1]) == {"latitude", "longitude", "timezone", "models", "past_days",
                                "forecast_days", "daily", "hourly"}


def test_download_all_saves_skips_and_reports_failures(tmp_path, monkeypatch):
    for name in ("WEATHER_CSV", "RIVER_CSV", "FLOOD_EVENTS_CSV", "LANDSLIDE_CSV"):
        monkeypatch.setattr(config, name, tmp_path / name.lower() / "file.csv")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    config.WEATHER_CSV.parent.mkdir(parents=True)
    config.WEATHER_CSV.write_text("kept")
    monkeypatch.setattr(sources, "fetch_river_history",
                        lambda a, b: (_ for _ in ()).throw(requests.ConnectionError("down")))
    replies(monkeypatch, Reply(content=b"floods"), Reply(content=b"slides"))
    messages = []

    failed = sources.download_all(log=messages.append)

    assert failed == ["River discharge history"]
    assert config.WEATHER_CSV.read_text() == "kept"
    assert config.FLOOD_EVENTS_CSV.read_bytes() == b"floods"
    assert config.LANDSLIDE_CSV.read_bytes() == b"slides"
    assert any("already present" in m for m in messages)
