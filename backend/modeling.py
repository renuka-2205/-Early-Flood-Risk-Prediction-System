"""
Model training, tuning and evaluation (Module 4).

All choices (hyperparameters, calibration, risk thresholds, active model) are made
on the training years. The later years are only used to report performance.
"""
import json
import os
from datetime import datetime

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix,
                             precision_recall_curve, precision_recall_fscore_support,
                             recall_score, roc_auc_score)
from sklearn.model_selection import (RandomizedSearchCV, RepeatedStratifiedKFold,
                                     TimeSeriesSplit, cross_val_predict)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from backend import config

SEED = 42
FOLDS = TimeSeriesSplit(n_splits=5)
TARGET_RECALL = 0.80
NETWORK_LAYOUTS = [
    {"units": (16, 8), "dropout": 0.1},
    {"units": (32, 16), "dropout": 0.2},
    {"units": (64, 32), "dropout": 0.3},
]


def _tune(estimator, grid, x, y, iterations=12):
    search = RandomizedSearchCV(estimator, grid, n_iter=iterations, scoring="average_precision",
                                cv=FOLDS, random_state=SEED, n_jobs=-1)
    search.fit(x, y)
    return search.best_estimator_, search.best_params_


def _candidates(x, y):
    """Tuned scikit-learn and XGBoost models."""
    balance = float((y == 0).sum() / max((y == 1).sum(), 1))
    return {
        "logistic_regression": _tune(
            make_pipeline(StandardScaler(),
                          LogisticRegression(max_iter=2000, class_weight="balanced")),
            {"logisticregression__C": [0.01, 0.1, 0.3, 1, 3, 10]}, x, y, iterations=6),
        "random_forest": _tune(
            RandomForestClassifier(class_weight="balanced_subsample", random_state=SEED),
            {"n_estimators": [200, 400], "max_depth": [4, 6, 8, 12],
             "min_samples_leaf": [5, 15, 40], "max_features": ["sqrt", 0.5]}, x, y),
        "xgboost": _tune(
            XGBClassifier(eval_metric="logloss", random_state=SEED, n_jobs=1),
            {"n_estimators": [100, 200, 400], "max_depth": [2, 3, 4],
             "learning_rate": [0.01, 0.03, 0.1], "subsample": [0.7, 1.0],
             "colsample_bytree": [0.7, 1.0], "scale_pos_weight": [1, balance]}, x, y,
            iterations=16),
    }


def build_network(inputs, layout):
    from tensorflow import keras

    model = keras.Sequential([keras.layers.Input(shape=(inputs,))])
    for units in layout["units"]:
        model.add(keras.layers.Dense(units, activation="relu",
                                     kernel_regularizer=keras.regularizers.l2(1e-3)))
        model.add(keras.layers.Dropout(layout["dropout"]))
    model.add(keras.layers.Dense(1, activation="sigmoid"))
    model.compile(optimizer=keras.optimizers.Adam(1e-3), loss="binary_crossentropy")
    return model


def _fit_network(x, y, layout, epochs):
    from tensorflow import keras

    keras.utils.set_random_seed(SEED)
    scaler = StandardScaler().fit(x)
    network = build_network(x.shape[1], layout)
    balance = float((y == 0).sum() / max((y == 1).sum(), 1))
    network.fit(scaler.transform(x), np.asarray(y), epochs=epochs, batch_size=64, verbose=0,
                class_weight={0: 1.0, 1: balance})
    return scaler, network


def _network_scores(scaler, network, x):
    return network.predict(scaler.transform(x), verbose=0).ravel()


def _tune_network(x, y):
    """Pick the layout and epoch count with the best time-ordered validation score."""
    best = None
    for layout in NETWORK_LAYOUTS:
        for epochs in (15, 30):
            scores = np.full(len(x), np.nan)
            for train_index, valid_index in FOLDS.split(x):
                scaler, network = _fit_network(x.iloc[train_index], y.iloc[train_index],
                                               layout, epochs)
                scores[valid_index] = _network_scores(scaler, network, x.iloc[valid_index])
            known = ~np.isnan(scores)
            score = average_precision_score(y[known], scores[known])
            if best is None or score > best["score"]:
                best = {"score": score, "layout": layout, "epochs": epochs, "oof": scores}
    scaler, network = _fit_network(x, y, best["layout"], best["epochs"])
    return scaler, network, best


def _out_of_fold(estimator, x, y):
    """Predictions for each training row made by a model that never saw it or its future."""
    scores = np.full(len(x), np.nan)
    for train_index, valid_index in FOLDS.split(x):
        estimator.fit(x.iloc[train_index], y.iloc[train_index])
        scores[valid_index] = estimator.predict_proba(x.iloc[valid_index])[:, 1]
    estimator.fit(x, y)
    return scores


def _logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


def calibrate(calibrator, raw):
    return calibrator.predict_proba(_logit(np.asarray(raw, dtype=float)))[:, 1]


def _risk_thresholds(y, probability):
    """High = best F1 point. Medium = lower point that catches most flood periods."""
    precision, recall, thresholds = precision_recall_curve(y, probability)
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-9)
    high = float(thresholds[int(np.argmax(f1))])
    enough = thresholds[recall[:-1] >= TARGET_RECALL]
    medium = float(enough.max()) if len(enough) else high / 2
    medium = min(medium, high * 0.6)
    return {"medium": round(medium, 4), "high": round(high, 4)}


def _evaluate(y, probability, levels, flood_today):
    result = {
        "roc_auc": roc_auc_score(y, probability),
        "pr_auc": average_precision_score(y, probability),
        "brier": brier_score_loss(y, probability),
    }
    for name in ("medium", "high"):
        predicted = probability >= levels[name]
        precision, recall, f1, _ = precision_recall_fscore_support(
            y, predicted, average="binary", zero_division=0)
        result[f"at_{name}"] = {
            "precision": precision, "recall": recall, "f1": f1,
            "accuracy": float((predicted == y).mean()),
            "confusion": confusion_matrix(y, predicted, labels=[0, 1]).tolist(),
        }
    # Warning ahead of a flood: only days on which no flood had been recorded yet.
    quiet = flood_today == 0
    result["new_flood_recall"] = recall_score(
        y[quiet], probability[quiet] >= levels["medium"], zero_division=0)

    bands = np.where(probability >= levels["high"], "High",
                     np.where(probability >= levels["medium"], "Medium", "Low"))
    result["bands"] = [{
        "level": level,
        "days": int((bands == level).sum()),
        "flood_share": float(y[bands == level].mean()) if (bands == level).any() else 0.0,
    } for level in config.RISK_LEVELS]
    return result


def train_all(data, features, log=print):
    """Train every model and write the bundle to the models folder."""
    train = data[data.index < config.TEST_START]
    test = data[data.index >= config.TEST_START]
    x, y = train[features], train["target"]
    x_test, y_test = test[features], test["target"].to_numpy()
    flood_today = test["flood_today"].to_numpy()

    log(f"Training rows: {len(train)} ({int(y.sum())} before floods)")
    log(f"Test rows: {len(test)} ({int(y_test.sum())} before floods)")

    fitted = {}
    for name, (estimator, params) in _candidates(x, y).items():
        log(f"Tuned {name}")
        oof = _out_of_fold(estimator, x, y)
        fitted[name] = {"estimator": estimator, "params": params, "oof": oof,
                        "test_raw": estimator.predict_proba(x_test)[:, 1]}

    log("Training TensorFlow network")
    scaler, network, best = _tune_network(x, y)
    fitted["neural_network"] = {
        "estimator": None, "scaler": scaler,
        "params": {**best["layout"], "epochs": best["epochs"]}, "oof": best["oof"],
        "test_raw": _network_scores(scaler, network, x_test),
    }

    models, metrics = {}, {}
    for name, item in fitted.items():
        known = ~np.isnan(item["oof"])
        calibrator = LogisticRegression().fit(_logit(item["oof"][known]), y[known])
        oof_probability = calibrate(calibrator, item["oof"][known])
        levels = _risk_thresholds(y[known], oof_probability)
        models[name] = {"estimator": item["estimator"], "scaler": item.get("scaler"),
                        "calibrator": calibrator, "levels": levels}
        metrics[name] = _evaluate(y_test, calibrate(calibrator, item["test_raw"]),
                                  levels, flood_today)
        metrics[name]["cv_pr_auc"] = average_precision_score(y[known], item["oof"][known])
        metrics[name]["params"] = {k: str(v) for k, v in item["params"].items()}
        metrics[name]["levels"] = levels

    active = max(metrics, key=lambda name: metrics[name]["cv_pr_auc"])
    created = datetime.now().isoformat(timespec="seconds")

    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    network.save(config.MODELS_DIR / "neural_network.keras")
    quantiles = x.quantile(np.linspace(0, 1, 101))
    joblib.dump({
        "created_at": created, "features": features, "models": models, "active": active,
        "quantiles": {name: quantiles[name].tolist() for name in features},
    }, config.MODELS_DIR / "bundle.joblib")

    return {
        "created_at": created,
        "active_model": active,
        "features": features,
        "train_period": [str(train.index.min().date()), str(train.index.max().date())],
        "test_period": [str(test.index.min().date()), str(test.index.max().date())],
        "test_flood_share": float(y_test.mean()),
        "models": metrics,
    }


def evaluate_sample_csv():
    """Three-class comparison on the 200-row sample file."""
    data = pd.read_csv(config.RAW_CSV)
    columns = ["Rainfall_Intensity_mm", "River_Water_Level_m", "Humidity_percent",
               "Historical_Flood", "Landslide_Risk", "Groundwater_Level_m"]
    x = data[columns].apply(pd.to_numeric, errors="coerce")
    y = data["Flood_Risk"].map({level: i for i, level in enumerate(config.RISK_LEVELS)})
    splitter = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)

    estimators = {
        "logistic_regression": make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                             LogisticRegression(max_iter=2000)),
        "random_forest": make_pipeline(SimpleImputer(strategy="median"),
                                       RandomForestClassifier(n_estimators=200,
                                                              random_state=SEED)),
        "xgboost": make_pipeline(SimpleImputer(strategy="median"),
                                 XGBClassifier(n_estimators=100, max_depth=3, n_jobs=1,
                                               random_state=SEED)),
    }
    results = {}
    for name, estimator in estimators.items():
        scores = []
        folds = list(splitter.split(x, y))
        for repeat in range(3):
            predicted = cross_val_predict(estimator, x, y, cv=folds[repeat * 5:(repeat + 1) * 5])
            _, recall, f1, _ = precision_recall_fscore_support(
                y, predicted, labels=[0, 1, 2], zero_division=0)
            scores.append([(predicted == y).mean(), f1.mean(), *recall])
        mean = np.mean(scores, axis=0)
        results[name] = {"accuracy": mean[0], "macro_f1": mean[1],
                         "recall": dict(zip(config.RISK_LEVELS, mean[2:]))}
    return {"rows": int(len(data)),
            "class_counts": data["Flood_Risk"].value_counts().to_dict(),
            "models": results}


def save_report(report):
    def plain(value):
        return value.item() if isinstance(value, np.generic) else str(value)

    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.REPORTS_DIR / "model_report.json").write_text(
        json.dumps(report, indent=2, default=plain), encoding="utf-8")
