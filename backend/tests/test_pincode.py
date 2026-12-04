"""Pincode lookup and the 7-day forecast, with every web service replaced by fakes."""
from datetime import date, timedelta

import pandas as pd
import pytest
import requests

from backend import pincode, sources
from backend.preprocessing import flood_events_near

OFFICES = [{"Name": "Fancy Bazar", "District": "Kamrup", "State": "Assam"},
           {"Name": "Pan Bazar", "District": "Kamrup", "State": "Assam"}]


@pytest.fixture(autouse=True)
def fresh_cache():
    pincode.lookup.cache_clear()
    yield
    pincode.lookup.cache_clear()


def days_around_today():
    today = date.today()
    return [(today + timedelta(days=n)).isoformat()
            for n in range(-pincode.PAST_DAYS, pincode.FORECAST_DAYS + 1)]


def fake_weather(lat, lon, past_days, forecast_days, rain=2.0):
    dates = days_around_today()
    return pd.DataFrame({"date": dates, "rainfall_mm": [rain] * len(dates),
                         "humidity_pct": [80.0] * len(dates), "temp_max": [30.0] * len(dates),
                         "temp_min": [20.0] * len(dates), "soil_moisture": [0.4] * len(dates)})


def fake_river(lat, lon, past_days, forecast_days):
    dates = days_around_today()
    return pd.DataFrame({"date": dates, "river_discharge": [3000.0] * len(dates)}), 26.2, 91.7


@pytest.mark.parametrize("text", ["", "12345", "1234567", "012345", "78100a", "78 1001"])
def test_invalid_pincodes_are_refused(text):
    with pytest.raises(pincode.InvalidPincode):
        pincode.validate(text)


def test_lookup_combines_post_office_and_map(monkeypatch):
    monkeypatch.setattr(sources, "fetch_post_offices", lambda pin: OFFICES)
    seen = {}

    def geocode(pin, fallbacks):
        seen["fallbacks"] = fallbacks
        return 26.18, 91.75, "781001, Guwahati, Kamrup Metropolitan, Assam, India", "pincode"

    monkeypatch.setattr(sources, "geocode_pincode", geocode)

    place = pincode.lookup("781001")

    assert place["place"] == "Fancy Bazar"
    assert place["district"] == "Kamrup" and place["state"] == "Assam"
    assert place["post_offices"] == ["Fancy Bazar", "Pan Bazar"]
    assert seen["fallbacks"] == ["Fancy Bazar, Kamrup, Assam", "Kamrup, Assam"]


def test_lookup_still_works_when_india_post_is_down(monkeypatch):
    def down(pin):
        raise requests.ConnectionError("reset")

    monkeypatch.setattr(sources, "fetch_post_offices", down)
    monkeypatch.setattr(sources, "geocode_pincode",
                        lambda pin, fb: (25.6, 85.1, "800001, Patna, Bihar, India", "pincode"))

    place = pincode.lookup("800001")

    assert place["state"] == "Bihar"
    assert place["district"] == ""


def test_unknown_pincode_and_offline_map_service(monkeypatch):
    monkeypatch.setattr(sources, "fetch_post_offices", lambda pin: [])
    monkeypatch.setattr(sources, "geocode_pincode", lambda pin, fb: None)
    with pytest.raises(pincode.PincodeNotFound):
        pincode.lookup("999999")

    def offline(pin, fb):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(sources, "geocode_pincode", offline)
    with pytest.raises(pincode.ServiceUnavailable):
        pincode.lookup("999998")


class Reply:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_post_office_reply_is_read(monkeypatch):
    replies = [[{"Status": "Success", "PostOffice": OFFICES}],
               [{"Status": "Error", "PostOffice": None}]]
    sent = []

    def fake_get(url, params=None, headers=None, timeout=None):
        sent.append(headers)
        return Reply(replies.pop(0))

    monkeypatch.setattr(sources.requests, "get", fake_get)

    assert sources.fetch_post_offices("781001") == OFFICES
    assert sources.fetch_post_offices("999999") == []
    # India Post refuses the default Python client name.
    assert sent[0]["User-Agent"].startswith("EarlyFloodRiskPrediction")


def test_geocoder_falls_back_to_place_names(monkeypatch):
    replies = [[], [{"lat": "25.5", "lon": "85.2", "display_name": "Patna, Bihar, India"}]]
    monkeypatch.setattr(sources.requests, "get",
                        lambda url, params=None, headers=None, timeout=None: Reply(replies.pop(0)))

    assert sources.geocode_pincode("800001", ["Patna, Bihar"]) == \
        (25.5, 85.2, "Patna, Bihar, India", "place name")


def test_river_search_picks_the_largest_nearby_river(monkeypatch):
    stream = {"latitude": 26.18, "longitude": 91.75,
              "daily": {"time": ["2026-12-01"], "river_discharge": [0.2]}}
    river = {"latitude": 26.17, "longitude": 91.52,
             "daily": {"time": ["2026-12-01"], "river_discharge": [2900]}}
    empty = {"latitude": 26.3, "longitude": 91.8, "daily": {"time": ["2026-12-01"],
                                                           "river_discharge": [None]}}
    calls = []

    def fake_get(url, params=None, attempts=4, timeout=120):
        calls.append(params)
        return Reply([stream, river, empty])

    monkeypatch.setattr(sources, "_get", fake_get)

    frame, lat, lon = sources.fetch_area_river(26.18, 91.75)

    assert (lat, lon) == (26.17, 91.52)
    assert frame.loc[0, "river_discharge"] == 2900
    assert len(calls[0]["latitude"].split(",")) == (2 * sources.RIVER_SEARCH_STEPS + 1) ** 2


def test_flood_records_are_found_by_distance_or_district(tmp_path):
    path = tmp_path / "inventory.csv"
    pd.DataFrame({
        "Start Date": ["01-07-2020 00:00", "05-08-2019 00:00", "10-07-2018 00:00"],
        "End Date": ["03-07-2020 00:00", "06-08-2019 00:00", "12-07-2018 00:00"],
        "Duration(Days)": [3, 2, 3],
        "Location": ["", "", ""],
        "Districts": ["", "Patna", "Patna"],
        "State": ["Bihar", "Bihar", "Maharashtra"],
        "Latitude": [25.61, None, None],
        "Longitude": [85.14, None, None],
    }).to_csv(path, index=False)

    events = flood_events_near(25.6, 85.15, ["Patna"], "Bihar", path=path)

    # The near one by coordinates and the Bihar Patna by name, not the other state's.
    assert sorted(events["start_date"].dt.year) == [2019, 2020]
    assert flood_events_near(10.0, 77.0, [], "", path=path).empty


def test_forecast_gives_a_risk_for_today_and_each_forecast_day(client, monkeypatch):
    monkeypatch.setattr(sources, "fetch_post_offices", lambda pin: OFFICES)
    monkeypatch.setattr(sources, "geocode_pincode",
                        lambda pin, fb: (26.18, 91.75, "Guwahati, Assam, India", "pincode"))
    monkeypatch.setattr(sources, "fetch_area_weather", fake_weather)
    monkeypatch.setattr(sources, "fetch_area_river", fake_river)

    response = client.get("/api/pincode/781001/forecast")
    data = response.get_json()

    assert response.status_code == 200
    kinds = [d["kind"] for d in data["days"]]
    assert kinds.count("past") == pincode.PAST_DAYS
    assert kinds.count("today") == 1
    assert kinds.count("forecast") == pincode.FORECAST_DAYS
    assert all("level" in d for d in data["days"] if d["kind"] != "past")
    assert data["today"] == date.today().isoformat()
    assert data["peak"]["probability"] >= data["now"]["probability"]
    assert data["location"]["district"] == "Kamrup"
    assert data["river"]["distance_km"] >= 0


def test_forecast_reports_service_problems(client, monkeypatch):
    monkeypatch.setattr(sources, "fetch_post_offices", lambda pin: OFFICES)
    monkeypatch.setattr(sources, "geocode_pincode",
                        lambda pin, fb: (12.97, 77.59, "Bengaluru, Karnataka, India", "pincode"))

    def offline(*args):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(sources, "fetch_area_weather", offline)

    assert client.get("/api/pincode/560001/forecast").status_code == 502
    assert client.get("/api/pincode/012345/forecast").status_code == 400


def test_no_river_nearby_is_explained(client, monkeypatch):
    monkeypatch.setattr(sources, "fetch_post_offices", lambda pin: [])
    monkeypatch.setattr(sources, "geocode_pincode",
                        lambda pin, fb: (27.0, 71.0, "Jaisalmer, Rajasthan, India", "pincode"))
    monkeypatch.setattr(sources, "fetch_area_weather", fake_weather)
    monkeypatch.setattr(sources, "fetch_area_river", lambda *a: (None, None, None))

    data = client.get("/api/pincode/345001/forecast").get_json()

    assert data["river"] is None
    assert any("No river" in note for note in data["notes"])
    assert any("Guwahati data" in note for note in data["notes"])
