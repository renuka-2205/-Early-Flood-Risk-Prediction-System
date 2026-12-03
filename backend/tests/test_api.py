import io
from datetime import date, timedelta

import pytest
from conftest import HEADERS

from backend import api, config, database, monitoring

GOOD_READING = {"date": "2026-11-20", "rainfall_mm": 5, "humidity_pct": 80,
                "soil_moisture": 0.45, "river_discharge": 3000}
CSV_HEAD = "date,rainfall_mm,humidity_pct,soil_moisture,river_discharge\n"


def post(client, path, body=None):
    return client.post(path, json=body if body is not None else {}, headers=HEADERS)


def upload(client, text):
    return client.post("/api/data/import", headers=HEADERS, content_type="multipart/form-data",
                       data={"file": (io.BytesIO(text.encode()), "data.csv")})


@pytest.mark.parametrize("path", ["/api/predict", "/api/predict/date", "/api/data/readings",
                                  "/api/data/floods"])
@pytest.mark.parametrize("payload", ["[1, 2]", '"text"', "5", "not json"])
def test_bodies_that_are_not_objects_are_refused(client, path, payload):
    response = client.post(path, data=payload, headers=HEADERS, content_type="application/json")

    assert response.status_code == 400, payload


@pytest.mark.parametrize("day", ["9999-12-31", "0001-01-01", "1984-12-31", "07-01-2022", ""])
def test_manual_prediction_rejects_unusable_dates(client, day):
    values = client.get("/api/form-defaults").get_json()["values"]

    response = post(client, "/api/predict", {**values, "date": day or "x"})

    assert response.status_code == 400, day


@pytest.mark.parametrize("change", [
    {"rainfall_mm": -1}, {"humidity_pct": 101}, {"soil_moisture": "wet"},
    {"river_discharge": float("nan")}, {"rainfall_mm": 50, "rain_3d": 10}])
def test_manual_prediction_rejects_impossible_values(client, change):
    values = client.get("/api/form-defaults").get_json()["values"]

    assert post(client, "/api/predict", {**values, **change}).status_code == 400


def test_a_flood_dated_before_the_history_is_refused(fresh_client):
    body = {"start_date": "0001-01-01", "end_date": "0001-01-02"}

    assert post(fresh_client, "/api/data/floods", body).status_code == 400
    assert fresh_client.get("/api/overview").status_code == 200


@pytest.mark.parametrize("start, end", [
    ("2026-07-05", "2026-07-01"),
    ("2026-07-01", (date.today() + timedelta(days=3)).isoformat())])
def test_flood_dates_must_be_ordered_and_past(fresh_client, start, end):
    response = post(fresh_client, "/api/data/floods", {"start_date": start, "end_date": end})

    assert response.status_code == 400


def test_recorded_flood_raises_flood_history(fresh_client):
    before = monitoring.features_for()[1]["floods_past_365d"]

    post(fresh_client, "/api/data/floods",
         {"start_date": "2026-07-01", "end_date": "2026-07-03", "note": "n" * 900})

    assert monitoring.features_for()[1]["floods_past_365d"] == before + 3
    assert len(database.query("SELECT note FROM flood_events WHERE start_date = '2026-07-01'")
               [0]["note"]) == 300


def test_reading_is_saved_and_checked(fresh_client):
    response = post(fresh_client, "/api/data/readings", GOOD_READING)

    assert response.status_code == 200
    assert response.get_json()["check"]["level"] in config.RISK_LEVELS
    assert database.query("SELECT source FROM readings WHERE date = '2026-11-20'")[0][
        "source"] == "manual"


@pytest.mark.parametrize("change", [
    {"date": (date.today() + timedelta(days=1)).isoformat()}, {"date": "0001-01-01"},
    {"humidity_pct": 500}, {"rainfall_mm": None}])
def test_bad_readings_are_refused(fresh_client, change):
    response = post(fresh_client, "/api/data/readings", {**GOOD_READING, **change})

    assert response.status_code == 400, change


@pytest.mark.parametrize("text, message", [
    ("", "could not be read"),
    ("date,rainfall_mm\n2026-01-01,1\n", "Missing columns"),
    (CSV_HEAD + "01-12-2026,1,80,0.4,3000\n", "YYYY-MM-DD"),
    (CSV_HEAD + "20261201,1,80,0.4,3000\n", "YYYY-MM-DD"),
    (CSV_HEAD + "1970-01-01,1,80,0.4,3000\n", "No usable rows"),
    (CSV_HEAD, "No usable rows")])
def test_unusable_imports_are_explained(fresh_client, text, message):
    response = upload(fresh_client, text)

    assert response.status_code == 400
    assert message in response.get_json()["error"]


def test_import_without_a_file_is_refused(client):
    assert client.post("/api/data/import", headers=HEADERS).status_code == 400


def test_oversized_upload_is_refused(client):
    assert upload(client, "x" * (6 * 1024 * 1024)).status_code == 413


def test_import_saves_clean_rows(fresh_client):
    text = CSV_HEAD + "2026-11-21,1,80,0.4,3000\n2026-11-21,2,81,0.4,3000\n"

    body = upload(fresh_client, text).get_json()

    assert body["saved"] == 1 and body["report"]["duplicates_removed"] == 1


def test_online_fetch_success_and_failure(fresh_client, monkeypatch):
    database.set_settings({"online_enabled": True})
    monkeypatch.setattr(monitoring, "fetch_online", lambda: 0)
    assert post(fresh_client, "/api/data/fetch").status_code == 502

    monkeypatch.setattr(monitoring, "fetch_online", lambda: 31)
    assert post(fresh_client, "/api/data/fetch").get_json()["saved"] == 31


@pytest.mark.parametrize("body", [
    {"interval_minutes": 1}, {"interval_minutes": "often"}, {"notify_level": "Low"},
    {"active_model": "other"}, {"active_model": ["xgboost"]}])
def test_bad_settings_are_refused(fresh_client, body):
    response = fresh_client.put("/api/settings", json=body, headers=HEADERS)

    assert response.status_code == 400, body


def test_settings_are_saved_and_used(fresh_client):
    body = {"auto_enabled": False, "interval_minutes": 15, "notify_level": "Medium",
            "active_model": "xgboost"}

    saved = fresh_client.put("/api/settings", json=body, headers=HEADERS).get_json()

    assert {k: saved[k] for k in body} == body
    assert fresh_client.get("/api/overview").get_json()["prediction"]["model"] == "xgboost"
    assert fresh_client.get("/api/models").get_json()["selected_model"] == "xgboost"


def test_medium_risk_alerts_when_asked_for(fresh_client):
    fresh_client.put("/api/settings", json={"notify_level": "Medium"}, headers=HEADERS)

    result = post(fresh_client, "/api/predict/date", {"date": "2022-05-14"}).get_json()

    assert result["level"] == "Medium" and result["notification_id"]


def test_notifications_can_be_read(fresh_client):
    for day in ("2022-06-17", "2020-07-01"):
        post(fresh_client, "/api/predict/date", {"date": day})
    first = fresh_client.get("/api/notifications").get_json()[0]

    post(fresh_client, f"/api/notifications/{first['id']}/read")
    assert fresh_client.get("/api/notifications/unread").get_json()["count"] == 1
    post(fresh_client, "/api/notifications/read-all")

    assert fresh_client.get("/api/notifications/unread").get_json() == {"count": 0,
                                                                        "latest": None}


def test_history_exports_as_csv_and_limits_rows(fresh_client):
    post(fresh_client, "/api/run")
    post(fresh_client, "/api/predict/date", {"date": "2021-01-15"})

    export = fresh_client.get("/api/predictions.csv")

    assert export.mimetype == "text/csv"
    assert len(export.get_data(as_text=True).strip().splitlines()) == 3
    assert len(fresh_client.get("/api/predictions?limit=1").get_json()) == 1
    assert len(fresh_client.get("/api/predictions?limit=-5").get_json()) == 1


def test_missing_report_and_model_are_reported(client, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path)
    assert client.get("/api/models").status_code == 503

    from backend.prediction import Predictor

    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(api, "predictor", Predictor())
    response = client.get("/api/overview")
    assert response.status_code == 503 and "train_models" in response.get_json()["error"]


def test_pages_fall_back_to_the_app_and_stay_inside_it(client, tmp_path, monkeypatch):
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<p>app</p>")
    (tmp_path / "secret.txt").write_text("private")
    monkeypatch.setattr(config, "FRONTEND_DIST", tmp_path / "dist")

    assert b"app" in client.get("/notifications").data
    assert b"private" not in client.get("/../secret.txt").data
    assert b"private" not in client.get("/%2e%2e/secret.txt").data
    assert client.get("/api/unknown").status_code == 404


def test_unbuilt_interface_says_how_to_build(client, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FRONTEND_DIST", tmp_path / "nothing")

    response = client.get("/")

    assert response.status_code == 503 and "npm run build" in response.get_json()["error"]
