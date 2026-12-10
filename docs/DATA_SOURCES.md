# Real household data: candidates, decisions, downloads

Log of which real (non-synthetic) household datasets were considered for testing the
forecasters, and why. Market data (SMARD, netztransparenz) is listed in the README.

## Decision (10 Dec 2026)
Use **FeederBW** as the real-data base for Study C. Only recent data (2023 or later) is
accepted, because home PV, batteries and dynamic tariffs were rare before.

| Dataset | Period | What it is | Decision |
|---|---|---|---|
| **FeederBW** (Netze BW + KIT, Zenodo 19550073, CC BY 4.0) | Apr 2023 – Mar 2025 | 200 low-voltage feeders, 1-min active power, metadata per feeder incl. housing units, PV, battery, EV, heat-pump kW and their changes; ICON-D2 weather | **Use.** Recent, already aggregated like a supplier portfolio, battery kW grew 1,073 → 2,664 kW over the two years |
| Bielefeld MELANI (TU Braunschweig, 48 households) | Mar 2024 – Feb 2025 | 1-s load of two multi-family houses with PV, EVs, battery | Backup. Paper found (doi:10.34657/36992), data files not located yet |
| WPuQ (Hamelin, 38 houses) | 2018 – 2020 | household + heat-pump load, substation | Rejected: too old |
| OPSD Household Data (CoSSMic, Konstanz) | ~2015 – 2019 | 11 buildings (6 residential); battery only in one *industrial* building, no SoC | Rejected: too old, no home battery |
| HTW Berlin 74 households | 2010 | 1-s load | Rejected: too old |
| GEM HOUSE (955 households) | 2018 – 2020 | mostly daily totals | Rejected: too old, no quarter-hour shape |
| ElaadNL | – | Dutch, mostly public chargers | Rejected: not German households |

No dataset contains price-steered batteries under the 15-minute day-ahead price after
MiSpeL; that part stays simulated in every study.

## Downloads
| Date | File | Size | Stored at |
|---|---|---|---|
| 10 Dec 2026 | `feeder_metadata.csv` (FeederBW v1.1) | 178 kB | `data/raw/feederbw/` |
| 10 Dec 2026 | `feeder_measurement_data_041-080.zip`, md5 c9d616dc…70c2 (matches Zenodo) | 1.69 GB (2.40 GB unzipped, 40 parquet files) | unzipped to `data/raw/feederbw/feeder_measurement_data_041-080/`; zip stays in ~/Downloads |
| 10 Dec 2026 | `weather_data.parquet`, md5 6f426324…bacf (matches Zenodo) | 106 MB | `data/raw/feederbw/` |

File format (read from the parquet footers): feeder files hold `timestamp_UTC`,
`timestamp_CET_CEST`, `feeder`, `active_power_kW`, `reactive_power_kVar`, `apparent_power_kVA`,
`voltage_one_phase_V`, per-phase currents and power factors (1-min). Weather holds `feeder`,
`timestamp_UTC`, `timestamp_CET_CEST`, `air_temperature_C`, `direct_radiation_W`,
`diffuse_radiation_W`, wind, humidity, precipitation, snow height (hourly).
Conversion to 15 min: `python scripts/feederbw_prepare.py` (Mac, needs pyarrow) →
`data/raw/feederbw/feeders_15min_kW.csv`, `weather_hourly.csv`, `outputs/feederbw/feeder_quality.csv`.

## Feeder selection (`scripts/feederbw_select.py` → `outputs/feederbw/feeder_selection.csv`)
- Residential = ≥ 20 housing units and ≤ 2 commercial connections → 106 of 200 feeders.
- Ranked by battery kW per housing unit.
- Best zip: `feeder_measurement_data_041-080.zip` (1.7 GB): 26 residential feeders,
  1,238 housing units, 552 kW batteries, 1,280 kW PV, and 5 of the 10 feeders with the most
  battery per home (57, 45, 71, 46, 53). Next best: 121-160 (375 kW), 081-120 (353 kW).
- Reading the measurements needs `pip install pyarrow` (parquet).

## Planned use
1. **Study C:** replace the simulated household + noise in Study B with the sum of the
   selected real feeders; PV is measured inside the feeders; the simulated battery fleet is
   added on top.
2. **Real price-response check:** do feeders with more battery/EV kW per home show any
   response to the (hourly, 2023–25) day-ahead price, compared with feeders that have few?
   Needs hourly DE-LU day-ahead prices for Apr 2023 – Mar 2025.
