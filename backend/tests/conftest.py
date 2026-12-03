import os
import tempfile

# Must be set before the application modules read their configuration.
_scratch = tempfile.mkdtemp(prefix="flood-tests-")
os.environ["FLOOD_DB"] = os.path.join(_scratch, "test.db")
os.environ["FLOOD_LOGS"] = os.path.join(_scratch, "logs")

import pytest  # noqa: E402

from backend import config, database  # noqa: E402

HEADERS = {"X-Requested-With": "flood-app"}


def _require_setup():
    if not (config.MODELS_DIR / "bundle.joblib").exists() or not config.WEATHER_CSV.exists():
        pytest.skip("Needs the downloaded data and trained models.")


@pytest.fixture(scope="session")
def client():
    _require_setup()
    from backend.api import create_app

    return create_app().test_client()


@pytest.fixture
def empty_db(tmp_path, monkeypatch):
    """A new database and log folder for one test."""
    monkeypatch.setattr(config, "DATABASE_PATH", tmp_path / "flood.db")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
    database.initialise()
    return tmp_path


@pytest.fixture
def fresh_client(empty_db):
    """An application on its own freshly seeded database."""
    _require_setup()
    from backend.api import create_app

    return create_app().test_client()
