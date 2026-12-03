# External datasets

Fetched by `python scripts/download_data.py`. If a download fails, get the file by hand
and save it under the name shown.

| File | Source | Licence | Used for |
|------|--------|---------|----------|
| `open_meteo/guwahati_weather_daily.csv` | [Open-Meteo Historical Weather](https://open-meteo.com/en/docs/historical-weather-api), 26.1445 N 91.7362 E | CC BY 4.0 | Rainfall, humidity, deep soil moisture |
| `open_meteo/brahmaputra_discharge_daily.csv` | [Open-Meteo Flood API](https://open-meteo.com/en/docs/flood-api) (GloFAS), 26.225 N 91.725 E | CC BY 4.0 | River level indicator |
| `india_flood_inventory/India_Flood_Inventory_v3.csv` | [India Flood Inventory, Zenodo 16994648](https://zenodo.org/records/16994648) | See record page | Flood history and training labels |
| `nasa_landslide_catalog/global_landslide_catalog.csv` | [NASA Global Landslide Catalog](https://data.nasa.gov/dataset/global-landslide-catalog-export) | NASA open data | Landslide rainfall thresholds |

## What the values are

- Weather values are model reanalysis for the grid cell, not rain-gauge readings.
- River discharge (m³/s) comes from a global river model. It stands in for river water level,
  because daily gauge levels are not openly downloadable.
- Deep soil moisture (100-255 cm) stands in for groundwater level for the same reason.
- Flood records are compiled from India Meteorological Department reports. Reporting is far
  denser from 2021 onwards than in earlier decades.

## Citations

- Saharia, M. et al. (2021). India flood inventory. *Natural Hazards*. doi:10.1007/s11069-021-04698-6
- Kirschbaum, D., Stanley, T., Zhou, Y. (2015). *Geomorphology*, 249, 4-15. doi:10.1016/j.geomorph.2015.03.016
