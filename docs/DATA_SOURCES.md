# Real household data: candidates, decisions, downloads

Log of which real (non-synthetic) household datasets were considered for testing the
forecasters, and why. Market data (SMARD, netztransparenz) is listed in the README.

## Licences of the data used

Every dataset below keeps its own licence; my [`LICENSE`](../LICENSE) covers my own code,
docs and committed outputs, not the data.

| Dataset | Licence | Attribution required |
|---|---|---|
| **Weave** (Centre for AI and Climate + CEIMIA), UK smart meters at LV-feeder level | The Weave **pipeline code** is MIT; the **data** are the DNOs' own published aggregated smart-meter files, redistributed by Weave under the source DNOs' open-data terms (NGED: "NGED Shared Data Licence"; SSEN: the DNO's open-data portal terms), with a published 5+ MPAN aggregation floor under Ofgem licence conditions 10.A4/10A.5 | Yes — "Weave, Centre for AI and Climate + CEIMIA", <https://weave.energy>, and the source DNO (SSEN Distribution / National Grid Electricity Distribution) |
| **FeederBW** (Netze BW + KIT, Zenodo 19550073) | **CC BY 4.0** | Yes — cite the Zenodo record |
| **StoreNet** (Dingle, Ireland, Figshare collection 6829134) | **CC-BY** | Yes — cite the Figshare collection |
| **EKZ / ETH Zurich** (Zenodo record 21398769) | Zenodo record terms | Yes — cite the Zenodo record |
| **Fronius "Solar Charging"** (HTW Berlin) | obtained **by request**; no redistribution grant | **No derived outputs are published** — used as the negative control only, described in prose |
| **SMARD** chart data (Bundesnetzagentur) | published open data | Cite SMARD / Bundesnetzagentur |
| **netztransparenz** (reBAP, NRV-Saldo) | published open data | Cite netztransparenz |
| **Ember** European hourly wholesale price file | open | Cite Ember |

Weave is the north-star dataset (Step 19 onwards). Its raw downloads are not tracked
(`data/external/`); the derived evidence under `outputs/study_19_weave_dynamic_tariff/` and
`outputs/study_20_weave_detector/` **is** tracked and therefore inherits the source DNOs'
attribution duty. The aggregates are per-feeder and per-settlement-period counts and energies
from publicly published feeder data, with no household-level identifiers.

On privacy: the DNO data is published by the network operators under a **5+ MPAN** aggregation
floor, and the smallest portfolio in `outputs/study_20_weave_detector/portfolios.csv` aggregates
**16 meters**. Nothing below the feeder's own published aggregate is derived or published, so
there is no re-identification path from the committed outputs.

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
| Zenodo 15394961 ("Dataset for daily energy management", Lima et al., GECAD Porto; sometimes misdescribed as Monash/SwitchDin) | 2023 | one hourly PV/load/price year plus **three** 24-h battery SoC profiles | Rejected: three days of SoC, no charge power, not price-steered |
| Irish ambassador households (Sci. Data 2026) | 2021–22 | 4 homes, sonnen battery telemetry for 6–8 months, tariff records | Rejected: too small, not day-ahead steered |
| Home Assistant / EMHASS / Tibber single-home exports | varies | individual users' CSVs | Not used: one home each, no metadata |

No public dataset contains price-steered home batteries at scale (searched 10 Dec 2026). The
closest real evidence is the FeederBW battery-heavy vs battery-light comparison. No dataset contains price-steered batteries under the 15-minute day-ahead price after
MiSpeL; that part stays simulated in every study.

## Downloads
| Date | File | Size | Stored at |
|---|---|---|---|
| 10 Dec 2026 | `feeder_metadata.csv` (FeederBW v1.1) | 178 kB | `data/raw/feederbw/` |
| 10 Dec 2026 | `feeder_measurement_data_041-080.zip`, md5 c9d616dc…70c2 (matches Zenodo) | 1.69 GB (2.40 GB unzipped, 40 parquet files) | unzipped to `data/raw/feederbw/feeder_measurement_data_041-080/`; zip stays in ~/Downloads |
| 10 Dec 2026 | `smard_day_ahead_hourly_2023_2025.csv` (SMARD chart data, filter 4169, DE-LU, hourly; 107 weekly JSON files merged in the browser) | 17,544 hours, 2023-04-01 to 2025-03-31 local, no gaps | `data/raw/` |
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

## Use (done)
1. **Study C** (and D–F): replace the simulated household + noise in Study B with the sum of the
   selected real feeders; PV is measured inside the feeders; the simulated battery fleet is
   added on top.
2. **Real price-response check** (Step 8 in the findings): do feeders with more battery/EV kW per home show any
   response to the (hourly, 2023–25) day-ahead price, compared with feeders that have few?
   Needs hourly DE-LU day-ahead prices for Apr 2023 – Mar 2025.
   Also group feeders by EV-charger kW per home: in 2023–25 dynamic-tariff EV charging was the
   most likely price-aware load (pure consumption, no EEG storage rule involved). Expectation for
   batteries: small. Before the Solarspitzengesetz (25 Feb 2025) a PV home battery lost EEG
   support for stored power if it took grid power (exclusivity option, § 19 Abs. 3a EEG); the
   mixed options (§ 19 Abs. 3b/3c) and MiSpeL came later.

## Quality check of feeders 41–80 (10 Dec 2026, `outputs/feederbw/feeder_quality.csv`)
- Period 2023-04-01 to 2025-03-31 (local), 15-min means from 1-min data.
- **Sign:** positive = power drawn from the grid; PV export is negative. PV-heavy feeders
  have negative summer-noon means (e.g. feeder 47: −25.9 kW at noon vs +10.5 kW at night).
- **Coverage:** 35 of 40 feeders ≥ 95 %; lowest 88.6 % (43, commercial), 89.7 % (63),
  91.2 % (61, 72), 93.0 % (71).
- **Level:** residential feeders average 0.19–0.68 kW per home (net of PV), plausible.

## Study C feeder set (`outputs/feederbw/study_c_feeders.csv`)
All 26 residential feeders with coverage ≥ 90 %: 1,238 homes, portfolio mean 397 kW
(0.32 kW per home), range −472 to +1,091 kW. Split at 0.5 kW battery per home:

| Group | Feeders | Homes | Battery kW | PV kW | Mean kW per home |
|---|---|---|---|---|---|
| battery_light | 13 | 882 | 175 | 513 | 0.29 |
| battery_heavy | 13 | 356 | 377 | 767 | 0.46 |

Gaps: 1.24 % of feeder quarter-hour cells are missing, but because any of 26 feeders can be
missing, all 26 are present in only 80.1 % of portfolio quarter-hours (same data, different
denominators). Study C fills each feeder from its own past only (`realdata.fill_feeder_gaps`):
98.6 % from the same weekday 1–9 weeks earlier, 1.4 % from the median of earlier values.

Weather: `weather_hourly.csv` written with `--weather-only` (radiation columns are named
`.../m2` in the parquet); 40 feeders × 17,544 hours, complete. Radiation needs no time shift
(lag check on the five most PV-heavy feeders).

Result of the real price-response check: Step 8 in `outputs/first_estimate_findings.md`.
