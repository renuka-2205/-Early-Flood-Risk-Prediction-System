from conftest import HEADERS

from backend import alerts, config, database
from backend.prediction import risk_level
from backend.recommendations import recommend


def test_risk_levels_follow_thresholds():
    levels = {"medium": 0.1, "high": 0.3}

    assert [risk_level(p, levels) for p in (0.05, 0.1, 0.3)] == ["Low", "Medium", "High"]


def test_landslide_advice_is_added():
    assert len(recommend("High", 2)["community"]) == len(recommend("High", 0)["community"]) + 1


def test_alert_is_stored_logged_and_not_repeated():
    database.initialise()
    result = {"level": "High", "probability": 0.7, "forecast_days": 3}

    first = alerts.raise_alert(result, "1999-07-01", None)
    second = alerts.raise_alert(result, "1999-07-01", None)

    assert first is not None and second is None
    assert "HIGH" in (config.LOG_DIR / "alerts.log").read_text(encoding="utf-8")


def test_low_risk_raises_no_alert():
    database.initialise()
    assert alerts.raise_alert({"level": "Low", "probability": 0.01, "forecast_days": 3},
                              "1999-01-01", None) is None


def test_overview_has_six_factors_and_recommendations(client):
    body = client.get("/api/overview").get_json()

    assert len(body["prediction"]["factors"]) == 6
    assert body["prediction"]["level"] in config.RISK_LEVELS
    assert 0 <= body["prediction"]["probability"] <= 1
    assert body["prediction"]["recommendations"]["authorities"]


def test_known_flood_is_high_and_dry_season_is_low(client):
    flood = client.get("/api/overview?date=2022-06-17").get_json()
    dry = client.get("/api/overview?date=2021-01-15").get_json()

    assert flood["prediction"]["level"] == "High"
    assert dry["prediction"]["level"] == "Low"


def test_every_model_can_predict(client):
    defaults = client.get("/api/form-defaults").get_json()
    for model in defaults["models"]:
        response = client.post("/api/predict", headers=HEADERS,
                               json={**defaults["values"], "model": model})
        assert response.status_code == 200, response.get_json()
        assert response.get_json()["model"] == model


def test_replaying_a_flood_raises_a_notification(client):
    response = client.post("/api/predict/date", headers=HEADERS, json={"date": "2022-06-17"})

    assert response.status_code == 200
    titles = [n["title"] for n in client.get("/api/notifications").get_json()]
    assert any(title.startswith("High flood risk") for title in titles)


def test_bad_input_is_rejected(client):
    assert client.post("/api/predict", headers=HEADERS, json={}).status_code == 400
    assert client.get("/api/overview?date=yesterday").status_code == 400
    assert client.get("/api/overview?date=1950-01-01").status_code == 400
    assert client.get("/api/overview?date=1990-01-01").status_code == 404


def test_changes_need_the_application_header(client):
    assert client.post("/api/run").status_code == 403


def test_online_fetch_is_refused_while_offline(client):
    assert client.get("/api/settings").get_json()["online_enabled"] is False
    assert client.post("/api/data/fetch", headers=HEADERS).status_code == 400


def test_reports_are_served(client):
    for path in ("/api/models", "/api/insights", "/api/data/summary", "/api/predictions"):
        assert client.get(path).status_code == 200, path
