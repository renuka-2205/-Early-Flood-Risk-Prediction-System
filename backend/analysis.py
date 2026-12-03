"""Exploratory analysis and feature selection (Module 3)."""
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_selection import mutual_info_classif

from backend import config
from backend.features import FACTOR_FEATURES, FEATURES

MIN_IMPORTANCE = 0.02


def select_features(train):
    """
    Rank features on the training period and drop the weakest ones.

    Every one of the six factors keeps at least its strongest feature, because
    the system is meant to weigh all of them together.
    """
    x, y = train[FEATURES], train["target"]
    forest = RandomForestClassifier(n_estimators=300, min_samples_leaf=10, random_state=42,
                                    class_weight="balanced_subsample", n_jobs=-1).fit(x, y)
    ranking = pd.DataFrame({
        "feature": FEATURES,
        "importance": forest.feature_importances_,
        "mutual_info": mutual_info_classif(x, y, random_state=42),
    })

    selected = set(ranking.loc[ranking["importance"] >= MIN_IMPORTANCE, "feature"])
    for names in FACTOR_FEATURES.values():
        group = ranking[ranking["feature"].isin(names)]
        selected.add(group.loc[group["importance"].idxmax(), "feature"])

    factor_of = {name: factor for factor, names in FACTOR_FEATURES.items() for name in names}
    ranking["factor"] = ranking["feature"].map(factor_of)
    ranking["selected"] = ranking["feature"].isin(selected)
    ranking = ranking.sort_values("importance", ascending=False)
    return [f for f in FEATURES if f in selected], ranking.round(4).to_dict("records")


def explore(data):
    """Summary tables used by the Insights page."""
    month = data.index.month
    year = data.index.year
    monthly = pd.DataFrame({
        "rainfall": data.groupby(month)["rainfall_mm"].mean() * 30.4,
        "discharge": data.groupby(month)["river_discharge"].mean(),
        "flood_days": data.groupby(month)["flood_today"].sum(),
    })
    yearly = pd.DataFrame({
        "rainfall": data.groupby(year)["rainfall_mm"].sum(),
        "flood_days": data.groupby(year)["flood_today"].sum(),
    })
    columns = ["rain_3d", "river_discharge", "humidity_pct", "floods_past_30d",
               "landslide_index", "soil_moisture", "target"]
    correlation = data[columns].corr().round(2)
    averages = data.groupby("target")[columns[:-1]].mean().round(3)
    return {
        "monthly": [{"month": int(m), **{k: round(float(v), 1) for k, v in row.items()}}
                    for m, row in monthly.iterrows()],
        "yearly": [{"year": int(y), **{k: round(float(v), 1) for k, v in row.items()}}
                   for y, row in yearly.iterrows()],
        "correlation": {"labels": columns, "values": correlation.values.tolist()},
        "averages": [{"feature": name,
                      "no_flood": float(averages.loc[0, name]),
                      "flood": float(averages.loc[1, name])} for name in columns[:-1]],
    }


def save_figures(data):
    """Static charts for the project report."""
    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid")

    def save(name):
        plt.tight_layout()
        plt.savefig(config.FIGURES_DIR / name, dpi=130)
        plt.close()

    plt.figure(figsize=(8, 6))
    sns.heatmap(data[FEATURES + ["target"]].corr(), cmap="vlag", center=0)
    plt.title("Feature correlation")
    save("correlation_heatmap.png")

    plt.figure(figsize=(8, 4))
    data.groupby(data.index.month)["flood_today"].sum().plot.bar(color="#2a78d6")
    plt.title("Recorded flood days by month")
    plt.xlabel("Month")
    save("flood_days_by_month.png")

    fig, axes = plt.subplots(2, 3, figsize=(12, 7))
    names = ["rain_3d", "river_discharge", "humidity_pct", "soil_moisture",
             "floods_past_30d", "season_flood_rate"]
    for axis, name in zip(axes.flat, names):
        sns.boxplot(data=data, x="target", y=name, ax=axis, color="#86b6ef")
        axis.set_xlabel("Flood within 3 days")
    fig.suptitle("Factors before flood and non-flood periods")
    save("factors_by_outcome.png")
