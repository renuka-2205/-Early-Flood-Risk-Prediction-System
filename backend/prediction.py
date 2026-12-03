"""Flood risk prediction from the saved models (Module 5)."""
import bisect
import os
import threading

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

import joblib
import pandas as pd

from backend import config
from backend.features import FACTOR_FEATURES
from backend.modeling import calibrate

MODEL_LABELS = {
    "logistic_regression": "Logistic Regression",
    "random_forest": "Random Forest",
    "xgboost": "XGBoost",
    "neural_network": "TensorFlow Neural Network",
}


class ModelNotTrained(RuntimeError):
    pass


class Predictor:
    def __init__(self):
        self._lock = threading.Lock()
        self._bundle = None
        self._network = None

    @property
    def bundle(self):
        with self._lock:
            if self._bundle is None:
                path = config.MODELS_DIR / "bundle.joblib"
                if not path.exists():
                    raise ModelNotTrained(
                        "No trained model found. Run: python scripts/train_models.py")
                self._bundle = joblib.load(path)
        return self._bundle

    def _load_network(self):
        with self._lock:
            if self._network is None:
                from tensorflow import keras
                self._network = keras.models.load_model(
                    config.MODELS_DIR / "neural_network.keras")
        return self._network

    def predict(self, values, model_name=None):
        """
        `values` maps feature name to number.

        Returns the probability of a flood within the forecast window and the
        Low / Medium / High level for it.
        """
        bundle = self.bundle
        name = model_name if model_name in bundle["models"] else bundle["active"]
        model = bundle["models"][name]
        row = pd.DataFrame([[float(values[f]) for f in bundle["features"]]],
                           columns=bundle["features"])

        if name == "neural_network":
            network = self._load_network()
            raw = network(model["scaler"].transform(row), training=False).numpy().ravel()
        else:
            raw = model["estimator"].predict_proba(row)[:, 1]
        probability = float(calibrate(model["calibrator"], raw)[0])

        return {
            "probability": probability,
            "level": risk_level(probability, model["levels"]),
            "levels": model["levels"],
            "model": name,
            "model_label": MODEL_LABELS[name],
            "forecast_days": config.FORECAST_DAYS,
        }

    def factor_summary(self, values):
        """How unusual each factor is compared with the training years (0-100)."""
        quantiles = self.bundle["quantiles"]
        summary = []
        for factor, names in FACTOR_FEATURES.items():
            ranks = [bisect.bisect_left(quantiles[n], float(values[n]))
                     for n in names if n in quantiles]
            summary.append({"factor": factor, "percentile": min(max(ranks, default=0), 100)})
        return summary


def risk_level(probability, levels):
    if probability >= levels["high"]:
        return "High"
    if probability >= levels["medium"]:
        return "Medium"
    return "Low"


predictor = Predictor()
