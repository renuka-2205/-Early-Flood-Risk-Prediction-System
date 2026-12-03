import json

import numpy as np
import pandas as pd
import pytest

from backend import analysis, config, modeling, pipeline
from backend.features import FACTOR_FEATURES, FEATURES
from backend.prediction import Predictor


def synthetic(days=900, seed=1):
    """Daily rows in which heavy, wet days tend to be followed by floods."""
    rng = np.random.default_rng(seed)
    index = pd.date_range("2015-06-01", periods=days)
    data = pd.DataFrame(rng.random((days, len(FEATURES))), columns=FEATURES, index=index)
    score = data["rain_3d"] + data["river_discharge"] + rng.normal(0, 0.2, days)
    data["target"] = (score > 1.4).astype(int)
    data["flood_today"] = data["target"].shift(1, fill_value=0)
    return data


def test_every_factor_survives_feature_selection():
    selected, ranking = analysis.select_features(synthetic())

    assert all(set(names) & set(selected) for names in FACTOR_FEATURES.values())
    assert {row["feature"] for row in ranking} == set(FEATURES)


def test_exploration_tables_and_figures(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FIGURES_DIR", tmp_path)
    data = synthetic()

    tables = analysis.explore(data)
    analysis.save_figures(data)

    assert len(tables["monthly"]) == 12
    assert sum(row["flood_days"] for row in tables["yearly"]) == data["flood_today"].sum()
    assert len(list(tmp_path.glob("*.png"))) == 3


def test_risk_thresholds_are_ordered_and_catch_floods():
    rng = np.random.default_rng(3)
    y = rng.integers(0, 2, 500)
    probability = np.clip(y * 0.4 + rng.random(500) * 0.5, 0, 1)

    levels = modeling._risk_thresholds(y, probability)

    assert levels["medium"] < levels["high"]
    assert ((probability >= levels["medium"]) & (y == 1)).sum() / y.sum() >= 0.8


def test_evaluation_counts_add_up():
    y = np.array([0, 0, 1, 1, 0, 1])
    probability = np.array([0.05, 0.2, 0.8, 0.3, 0.1, 0.9])

    result = modeling._evaluate(y, probability, {"medium": 0.15, "high": 0.5},
                                np.array([0, 0, 0, 1, 0, 1]))

    assert sum(band["days"] for band in result["bands"]) == 6
    assert np.sum(result["at_medium"]["confusion"]) == 6
    assert result["new_flood_recall"] == 1.0


def test_training_writes_models_that_all_predict(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(config, "TEST_START", "2017-01-01")
    monkeypatch.setattr(modeling, "NETWORK_LAYOUTS", [{"units": (8,), "dropout": 0.0}])
    tune = modeling._tune
    monkeypatch.setattr(modeling, "_tune", lambda *a, **k: tune(*a, iterations=2))
    data = synthetic()

    report = modeling.train_all(data, FEATURES, log=lambda message: None)

    assert report["train_period"][1] < config.TEST_START <= report["test_period"][0]
    assert report["active_model"] == max(
        report["models"], key=lambda n: report["models"][n]["cv_pr_auc"])
    trained = Predictor()
    for name in report["models"]:
        result = trained.predict(data.iloc[-1].to_dict(), name)
        assert 0 <= result["probability"] <= 1, name

    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path)
    modeling.save_report({**report, "extra": np.float32(0.5)})
    assert json.loads((tmp_path / "model_report.json").read_text())["extra"] == 0.5


def test_sample_file_comparison_reports_each_class():
    result = modeling.evaluate_sample_csv()

    assert result["rows"] == 200
    for scores in result["models"].values():
        assert set(scores["recall"]) == set(config.RISK_LEVELS)


def test_dataset_build_matches_what_the_models_saw(tmp_path, monkeypatch):
    if not (config.WEATHER_CSV.exists() and config.DATASET_CSV.exists()):
        pytest.skip("Needs the downloaded data and a training run.")
    previous = pd.read_csv(config.DATASET_CSV)
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(config, "DATASET_CSV", tmp_path / "daily.csv")
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path)

    summary = pipeline.build_dataset()[-1]

    assert summary["dataset_rows"] == len(previous)
    pd.testing.assert_frame_equal(pd.read_csv(tmp_path / "daily.csv"), previous,
                                  check_dtype=False, atol=1e-6)
