# Early Flood Risk Prediction System

MCA major project, Acharya Institute of Technology.

The system estimates the chance of a flood in **Guwahati, Assam** within the next three days
from six factors (rainfall, river level, humidity, flood history, landslide risk and
groundwater), shows it as **Green (Low) / Yellow (Medium) / Red (High)**, raises
notifications and suggests actions. It runs on one computer. The **pincode forecast** works
for any Indian pincode and needs internet; the Guwahati dashboard and other pages work offline.

It is an academic project and does not replace official flood warnings.

## Quick start (Windows)

Needs Python 3.13 and Node.js 20.19 or newer.

    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
    start.bat

Then open <http://127.0.0.1:5000>. Setup needs internet once, to install packages.
After that the application runs offline.

## Commands

`$py` below is `$env:LOCALAPPDATA\floodrisk\venv\Scripts\python.exe`.

| Purpose | Command |
|---------|---------|
| Download datasets | `& $py scripts\download_data.py` (add `--force` to refresh) |
| Prepare data and train | `& $py scripts\train_models.py` |
| Start the application | `& $py run.py` |
| Run tests | `& $py -m pytest` |
| Tests with coverage | `& $py -m pytest --cov=backend --cov=run --cov-branch` |
| Build the web interface | `npm run build` in `frontend/` |
| Develop the web interface | `npm run dev` in `frontend/` while `run.py` is running |

## Layout

    backend/     Flask API, data pipeline, models, alerts, SQLite access, tests
    frontend/    React application
    scripts/     Setup, download and training
    notebooks/   Analysis walkthrough
    data/        raw/ (sample CSV), external/ (public datasets), processed/
    database/    flood.db (created on first start)
    models/      Saved models (created by training)
    logs/        alerts.log
    reports/     Data summary, evaluation results and charts

## System modules

| Module | Where |
|--------|-------|
| 1. Collect data | `backend/sources.py`, `backend/pincode.py`, Pincode forecast and Data pages |
| 2. Clean data | `backend/preprocessing.py` |
| 3. Find patterns | `backend/analysis.py`, `backend/features.py`, Insights page |
| 4. Train model | `backend/modeling.py` |
| 5. Predict risk | `backend/prediction.py`, Pincode forecast, Guwahati dashboard and Predict pages |
| 6. Show alerts | `backend/alerts.py`, Notifications page |

## Using the application

- **Pincode forecast** (home page, needs internet): enter any 6-digit Indian pincode. The app
  1. finds the place with India Post (post office, district, state) and its coordinates with
     OpenStreetMap,
  2. downloads the last 7 days of weather and the next 7 days of forecast from Open-Meteo
     (rainfall, humidity, temperature, deep soil moisture),
  3. downloads river discharge for the largest river within about 20 km (GloFAS via Open-Meteo),
  4. finds past floods near the place in the India Flood Inventory (within 50 km or the same district),
  5. predicts the flood risk for today and each of the next 7 days, and shows the highest one.

  A link such as `http://127.0.0.1:5000/?pin=781001` opens with that pincode searched.
  The models were trained on Guwahati, so results for other places are an approximate guide.
- **Guwahati dashboard**: latest risk, the six factors, 90-day charts and recommended actions.
  Pick an earlier date to review it, for example 2022-06-17, then **Save and alert**.
- **Predict**: estimate risk from values you type in.
- **Notifications**: alerts, also appended to `logs/alerts.log`.
- **Data**: add readings, import CSV, record observed floods, fetch online data.
- **Settings**: online data (off by default), automatic checks, alert level, model.

## Method

- **Data**: daily weather and river series (1997 onwards) with flood records from the
  India Flood Inventory and rainfall limits derived from the NASA landslide catalogue.
  Sources and licences are listed in `data/external/README.md`.
- **Target**: a recorded flood on any of the three days after the reading.
- **Cleaning**: duplicates removed, timestamps normalised, impossible values removed,
  short gaps filled from earlier days. Extreme but real values are kept on purpose.
- **Date correction**: some inventory rows from 2017 onwards are written month-first.
  They are resolved using the inventory's duration column.
- **Models**: Logistic Regression (baseline), Random Forest, XGBoost and a TensorFlow/Keras
  network, tuned with time-ordered cross-validation.
- **Evaluation**: trained on 1997-2016, tested on 2017-2023.
- **Risk levels**: probabilities are calibrated, and the Low / Medium / High limits are
  chosen on the training years.

Current results are on the Models page and in `reports/model_report.json`.

## Limitations

- River discharge and deep soil moisture stand in for river level and groundwater level.
  All weather and river values come from global models, not local gauges.
- Flood records are far denser in recent years. Test scores are therefore much higher
  than cross-validation scores on the earlier years, so read both.
- Recent flood history is one of the strongest inputs. The inventory ends in 2023: record
  newer floods on the Data page, otherwise alerts are more cautious.
- Landslide risk is a rainfall-based index, not a slope survey.
- The 200-row sample CSV has no documented source and is used for comparison only.

## Future scope

Mobile application, multilingual interface, satellite and IoT sensors, more advanced deep
learning, further factors (temperature, wind, soil moisture at more depths), SMS and email alerts.
