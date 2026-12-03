"""
Automatic notifications (Module 6).

Alerts stay on this computer: they are stored in the database, shown on the
Notifications page and appended to logs/alerts.log.
"""
import json
import logging

from backend import config, database
from backend.recommendations import recommend

_logger = logging.getLogger("flood.alerts")


def _log_to_file(line):
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    target = str((config.LOG_DIR / "alerts.log").resolve())
    if not any(getattr(h, "baseFilename", None) == target for h in _logger.handlers):
        _logger.handlers.clear()
        handler = logging.FileHandler(target, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s"))
        _logger.addHandler(handler)
        _logger.setLevel(logging.INFO)
        _logger.propagate = False
    _logger.info(line)


def should_notify(level, minimum):
    return config.RISK_LEVELS.index(level) >= config.RISK_LEVELS.index(minimum)


def raise_alert(result, reading_date, prediction_id, landslide_index=0):
    """
    Create a notification for a prediction if its level calls for one.

    Only one notification is kept for the same reading date and level, so a
    repeated check does not flood the list. Returns the new id or None.
    """
    level = result["level"]
    if not should_notify(level, database.get_settings()["notify_level"]):
        return None
    existing = database.query(
        "SELECT id FROM notifications WHERE reading_date IS ? AND level = ?",
        (reading_date, level))
    if existing and reading_date is not None:
        return None

    guidance = recommend(level, landslide_index)
    when = f"readings of {reading_date}" if reading_date else "values entered by hand"
    title = f"{level} flood risk for {config.LOCATION_NAME}"
    message = (f"{result['probability']:.0%} chance of a flood within "
               f"{result['forecast_days']} days, based on {when}. {guidance['headline']}")

    notification_id = database.execute(
        "INSERT INTO notifications (created_at, reading_date, level, title, message, actions, "
        "prediction_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (database.now(), reading_date, level, title, message, json.dumps(guidance),
         prediction_id))
    _log_to_file(f"[{level.upper()}] {title} | {message}")
    return notification_id
