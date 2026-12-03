"""Build the dataset, analyse it and train the models. Usage: python scripts/train_models.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import analysis, config, modeling  # noqa: E402
from backend.pipeline import build_dataset  # noqa: E402


def main():
    print("Preparing data")
    _, _, thresholds, data, summary = build_dataset()
    print(json.dumps(summary, indent=2))

    print("Analysing and selecting features")
    train = data[data.index < config.TEST_START]
    features, ranking = analysis.select_features(train)
    analysis.save_figures(data)
    (config.REPORTS_DIR / "insights.json").write_text(
        json.dumps({**analysis.explore(data), "ranking": ranking}), encoding="utf-8")

    report = modeling.train_all(data, features)
    report["landslide_thresholds"] = thresholds
    report["sample_csv"] = modeling.evaluate_sample_csv()
    modeling.save_report(report)

    print(f"\nActive model: {report['active_model']}")
    print(f"{'model':<22}{'cv PR':>8}{'PR AUC':>8}{'ROC':>7}{'recall':>8}{'prec':>7}{'new':>6}")
    for name, m in report["models"].items():
        print(f"{name:<22}{m['cv_pr_auc']:>8.3f}{m['pr_auc']:>8.3f}{m['roc_auc']:>7.3f}"
              f"{m['at_medium']['recall']:>8.3f}{m['at_medium']['precision']:>7.3f}"
              f"{m['new_flood_recall']:>6.2f}")
    active = report["models"][report["active_model"]]
    print("Risk bands on test years:", active["bands"])
    print("Thresholds:", active["levels"], "test flood share:",
          round(report["test_flood_share"], 3))


if __name__ == "__main__":
    main()
