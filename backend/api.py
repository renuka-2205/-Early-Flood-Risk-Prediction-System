"""Flask REST API and static hosting for the built React app."""
import csv
import io
import json
from datetime import date

import pandas as pd
from flask import Flask, Response, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from backend import config, database, monitoring, pincode
from backend.features import FACTOR_FEATURES, landslide_index, season_flood_rate
from backend.prediction import MODEL_LABELS, ModelNotTrained, predictor
from backend.preprocessing import MEASUREMENTS, VALID_RANGES, clean_readings, flood_day_series
from backend.recommendations import recommend

LATEST_DATE = "2100-12-31"
# Values a person types in; everything else is derived from them.
MANUAL_LIMITS = {
    "rainfall_mm": (0, 1000),
    "rain_3d": (0, 2000),
    "rain_7d": (0, 3000),
    "river_discharge": (0, 150000),
    "discharge_change_3d": (-100000, 100000),
    "humidity_pct": (0, 100),
    "humidity_3d": (0, 100),
    "soil_moisture": (0, 1),
    "soil_change_7d": (-1, 1),
    "floods_past_30d": (0, 30),
    "floods_past_365d": (0, 365),
}


def _json_file(path):
    if not path.exists():
        abort(503, "Not generated yet. Run: python scripts/train_models.py")
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_date(text):
    try:
        day = date.fromisoformat(str(text)).isoformat()
    except ValueError:
        abort(400, "Dates must look like YYYY-MM-DD.")
    if not config.HISTORY_START <= day <= LATEST_DATE:
        abort(400, f"Dates must be between {config.HISTORY_START} and {LATEST_DATE}.")
    return day


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "The request must be a JSON object.")
    return data


def _number(body, name, low, high):
    try:
        value = float(body[name])
    except (KeyError, TypeError, ValueError):
        abort(400, f"'{name}' must be a number.")
    if not low <= value <= high:
        abort(400, f"'{name}' must be between {low} and {high}.")
    return value


def _prediction_row(row):
    row["inputs"] = json.loads(row["inputs"])
    row["model_label"] = MODEL_LABELS.get(row["model"], row["model"])
    return row


def _described(result, values):
    index = int(values["landslide_index"])
    return {
        **result,
        "values": values,
        "factors": predictor.factor_summary(values),
        "recommendations": recommend(result["level"], index),
    }


def create_app():
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
    monitoring.seed_database()

    @app.before_request
    def guard():
        # Only this application's own pages send the header, so other websites
        # open in the same browser cannot change data here.
        if request.method not in ("GET", "HEAD", "OPTIONS") and \
                request.headers.get("X-Requested-With") != "flood-app":
            abort(403, "Request not allowed.")

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify({"error": error.description}), error.code

    @app.errorhandler(ModelNotTrained)
    def no_model(error):
        return jsonify({"error": str(error)}), 503

    @app.errorhandler(LookupError)
    def no_data(error):
        return jsonify({"error": str(error)}), 404

    @app.get("/api/overview")
    def overview():
        day = request.args.get("date")
        day, values = monitoring.features_for(_parse_date(day) if day else None)
        result = predictor.predict(values, database.get_settings()["active_model"])
        series = monitoring.recent_readings(day, 90)
        series["date"] = series["date"].dt.strftime("%Y-%m-%d")
        flags = flood_day_series(pd.to_datetime(series["date"]), monitoring.flood_events())
        series["flood"] = flags.to_numpy()
        bounds = database.query("SELECT MIN(date) AS first, MAX(date) AS last FROM readings")[0]
        unread = database.query("SELECT COUNT(*) AS n FROM notifications WHERE is_read = 0")
        settings = database.get_settings()
        return jsonify({
            "location": config.LOCATION_NAME,
            "reading_date": day,
            "available": bounds,
            "prediction": _described(result, values),
            "series": series.to_dict("records"),
            "unread": unread[0]["n"],
            "online_enabled": settings["online_enabled"],
            "last_run": settings["last_run"],
            "last_fetch_error": settings["last_fetch_error"],
        })

    @app.get("/api/pincode/<pin>")
    def pincode_location(pin):
        try:
            return jsonify(pincode.lookup(pincode.validate(pin)))
        except pincode.InvalidPincode as exc:
            abort(400, str(exc))
        except pincode.ServiceUnavailable as exc:
            abort(502, str(exc))

    @app.get("/api/pincode/<pin>/forecast")
    def pincode_forecast(pin):
        try:
            return jsonify(pincode.forecast(pin, request.args.get("model")))
        except pincode.InvalidPincode as exc:
            abort(400, str(exc))
        except pincode.ServiceUnavailable as exc:
            abort(502, str(exc))

    @app.get("/api/form-defaults")
    def form_defaults():
        day, values = monitoring.features_for()
        return jsonify({"reading_date": day,
                        "values": {name: values[name] for name in MANUAL_LIMITS},
                        "limits": MANUAL_LIMITS,
                        "models": MODEL_LABELS,
                        "active_model": database.get_settings()["active_model"]
                        or predictor.bundle["active"]})

    @app.post("/api/predict")
    def predict_manual():
        body = _body()
        values = {name: _number(body, name, *limits) for name, limits in MANUAL_LIMITS.items()}
        for total in ("rain_3d", "rain_7d"):
            if values[total] < values["rainfall_mm"]:
                abort(400, "Rainfall totals cannot be smaller than today's rainfall.")
        day = _parse_date(body.get("date") or date.today().isoformat())
        events = monitoring.flood_events()
        flags = flood_day_series(pd.date_range(config.HISTORY_START, day), events)
        values["season_flood_rate"] = season_flood_rate(day, flags[flags == 1].index)
        values["landslide_index"] = int(landslide_index(values["rain_3d"],
                                                        monitoring.thresholds()))
        result = monitoring.store_prediction(values, None, "manual", body.get("model"))
        return jsonify(_described(result, values))

    @app.post("/api/predict/date")
    def predict_date():
        body = _body()
        day, values = monitoring.features_for(_parse_date(body.get("date")))
        result = monitoring.store_prediction(values, day, "replay", body.get("model"))
        return jsonify(_described(result, values))

    @app.post("/api/run")
    def run_now():
        return jsonify(monitoring.run_check("manual run"))

    @app.get("/api/predictions")
    def predictions():
        limit = max(1, min(request.args.get("limit", 200, type=int), 1000))
        rows = database.query("SELECT * FROM predictions ORDER BY id DESC LIMIT ?", (limit,))
        return jsonify([_prediction_row(row) for row in rows])

    @app.get("/api/predictions.csv")
    def predictions_csv():
        rows = database.query("SELECT id, created_at, reading_date, trigger, model, "
                              "probability, level FROM predictions ORDER BY id")
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "created_at", "reading_date", "trigger", "model",
                         "probability", "level"])
        writer.writerows(row.values() for row in rows)
        return Response(buffer.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=predictions.csv"})

    @app.get("/api/notifications")
    def notifications():
        rows = database.query("SELECT * FROM notifications ORDER BY id DESC LIMIT 500")
        for row in rows:
            row["actions"] = json.loads(row["actions"])
            row["is_read"] = bool(row["is_read"])
        return jsonify(rows)

    @app.get("/api/notifications/unread")
    def unread_count():
        rows = database.query("SELECT COUNT(*) AS n, MAX(id) AS latest FROM notifications "
                              "WHERE is_read = 0")
        latest = database.query("SELECT id, level, title, message FROM notifications "
                                "WHERE id = ?", (rows[0]["latest"],))
        return jsonify({"count": rows[0]["n"], "latest": latest[0] if latest else None})

    @app.post("/api/notifications/<int:notification_id>/read")
    def mark_read(notification_id):
        database.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notification_id,))
        return jsonify({"ok": True})

    @app.post("/api/notifications/read-all")
    def mark_all_read():
        database.execute("UPDATE notifications SET is_read = 1")
        return jsonify({"ok": True})

    @app.get("/api/data/summary")
    def data_summary():
        sources_in_db = database.query(
            "SELECT source, COUNT(*) AS rows, MIN(date) AS first, MAX(date) AS last "
            "FROM readings GROUP BY source ORDER BY first")
        events = database.query("SELECT * FROM flood_events ORDER BY start_date DESC LIMIT 20")
        total = database.query("SELECT COUNT(*) AS n FROM flood_events")[0]["n"]
        recent = database.query("SELECT * FROM readings ORDER BY date DESC LIMIT 30")
        summary = _json_file(config.REPORTS_DIR / "data_summary.json")
        settings = database.get_settings()
        return jsonify({"readings": sources_in_db, "recent": recent, "events": events,
                        "event_count": total, "preparation": summary,
                        "online_enabled": settings["online_enabled"],
                        "last_fetch": settings["last_fetch"],
                        "last_fetch_error": settings["last_fetch_error"]})

    @app.post("/api/data/readings")
    def add_reading():
        body = _body()
        day = _parse_date(body.get("date"))
        if day > date.today().isoformat():
            abort(400, "A reading cannot be dated in the future.")
        row = {name: _number(body, name, *VALID_RANGES[name]) for name in MEASUREMENTS}
        frame, _ = clean_readings(pd.DataFrame([{"date": day, **row}]))
        database.save_readings(frame, "manual")
        return jsonify({"saved": 1, "check": monitoring.run_check("new reading")})

    @app.post("/api/data/import")
    def import_csv():
        upload = request.files.get("file")
        if upload is None:
            abort(400, "Choose a CSV file.")
        try:
            frame = pd.read_csv(upload.stream)
        except (ValueError, UnicodeDecodeError):
            abort(400, "The file could not be read as CSV.")
        missing = [c for c in ["date", *MEASUREMENTS] if c not in frame.columns]
        if missing:
            abort(400, f"Missing columns: {', '.join(missing)}")
        # A date such as 01-12-2026 would otherwise be read as January.
        if not frame["date"].astype(str).str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
            abort(400, "Every date in the file must look like YYYY-MM-DD.")
        clean, report = clean_readings(frame[["date", *MEASUREMENTS]])
        clean = clean[clean["date"].between(pd.Timestamp(config.HISTORY_START),
                                            pd.Timestamp(date.today()))]
        if clean.empty:
            abort(400, "No usable rows were found.")
        saved = database.save_readings(clean, "import")
        return jsonify({"saved": saved, "report": report,
                        "check": monitoring.run_check("import")})

    @app.post("/api/data/fetch")
    def fetch():
        if not database.get_settings()["online_enabled"]:
            abort(400, "Online data is switched off. Turn it on in Settings.")
        saved = monitoring.fetch_online()
        if not saved:
            abort(502, database.get_settings()["last_fetch_error"] or "Nothing was received.")
        return jsonify({"saved": saved, "check": monitoring.run_check("online fetch")})

    @app.post("/api/data/floods")
    def add_flood():
        body = _body()
        start, end = _parse_date(body.get("start_date")), _parse_date(body.get("end_date"))
        if end < start or end > date.today().isoformat():
            abort(400, "The end date must be on or after the start date and not in the future.")
        database.execute("INSERT OR IGNORE INTO flood_events (start_date, end_date, source, note) "
                         "VALUES (?, ?, 'Recorded here', ?)",
                         (start, end, str(body.get("note", ""))[:300]))
        return jsonify({"ok": True})

    @app.get("/api/insights")
    def insights():
        report = _json_file(config.REPORTS_DIR / "insights.json")
        return jsonify({**report, "factors": FACTOR_FEATURES})

    @app.get("/api/models")
    def models():
        report = _json_file(config.REPORTS_DIR / "model_report.json")
        report["labels"] = MODEL_LABELS
        report["selected_model"] = (database.get_settings()["active_model"]
                                    or report["active_model"])
        return jsonify(report)

    @app.get("/api/settings")
    def get_settings():
        return jsonify({**database.get_settings(), "models": MODEL_LABELS})

    @app.put("/api/settings")
    def put_settings():
        body = _body()
        changes = {}
        for key in ("online_enabled", "auto_enabled"):
            if key in body:
                changes[key] = bool(body[key])
        if "interval_minutes" in body:
            changes["interval_minutes"] = int(_number(body, "interval_minutes", 5, 1440))
        if "notify_level" in body:
            if body["notify_level"] not in ("Medium", "High"):
                abort(400, "Notify level must be Medium or High.")
            changes["notify_level"] = body["notify_level"]
        if "active_model" in body:
            if body["active_model"] not in ("", *MODEL_LABELS):
                abort(400, "Unknown model.")
            changes["active_model"] = body["active_model"]
        database.set_settings(changes)
        return jsonify(database.get_settings())

    @app.get("/")
    @app.get("/<path:path>")
    def frontend(path="index.html"):
        if path.startswith("api/"):
            abort(404)
        if not config.FRONTEND_DIST.exists():
            abort(503, "The web interface is not built. Run: npm run build (in frontend/).")
        if not (config.FRONTEND_DIST / path).is_file():
            path = "index.html"
        return send_from_directory(config.FRONTEND_DIST, path)

    return app
