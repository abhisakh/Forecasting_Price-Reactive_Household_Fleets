# Forecasting Price-Reactive Household Fleets

DSR capstone (Nov 2026 – Jan 2027). Home batteries, EVs and heat pumps are increasingly steered by
third-party software (Tibber, 1KOMMA5° Heartbeat, car apps, evcc) that reacts to the same public
15-minute day-ahead price. The electricity supplier does not see or control these devices but pays
the imbalance price (reBAP) on every quarter-hour where its forecast is wrong. This project builds
a price-aware add-on forecaster for that hidden fleet and measures, in euros, what it changes.

**Start here:** [`outputs/first_estimate_findings.md`](outputs/first_estimate_findings.md) for results,
corrections and open methodological points (every number names the script that prints it), and
[`docs/STUDIES.md`](docs/STUDIES.md) for the catalogue of studies: question, command, outputs, status.

## Status
Done – market context: data pipeline, one-strategy battery simulator, euro settlement, feedback of
a national fleet on the system imbalance and reBAP, before/after-MiSpeL comparison, analysis of
what drives the imbalance (2019–2026).
Done – forecasters (10 Dec): four-strategy mixed fleet; Study A (battery effect only) and Study B
(household load − rooftop PV + batteries + noise); forecasters blind, 28-day average, 2-day
persistence, ridge, gradient boosting, virtual battery, and two hybrids; held-out-behaviour test.
**Current best model: hybrid B** (virtual battery + gradient boosting on curves and raw features):
0.095 kW per home in Study A, 0.132 in Study B, robust when a behaviour is missing.
Done – real data (10 Dec): FeederBW, 26 residential Netze BW feeders (1,238 homes, 2023–25).
No measurable price response in 2023–25 (Step 8). **Study C** (real feeders + simulated
price-steered layer, Mac run with all 13 forecasters): **joint hybrid B** (the supplier's
regression extended by the virtual-battery curves, then gradient boosting on its remaining
error) removes 85–90 % of the herd's accuracy cost (0.065 kW/home with 30 % of homes steered vs
0.184 for the normal forecast). Placebo on real feeders without a herd: the joint virtual
battery stays harmless (learns 1.7 batteries), but 6 of 13 forecasters, including all boosted
ones, are worse than the plain normal forecast, so boosting should switch on only once a herd
is detected.
**Study D** (herd from evcc/EMHASS-style rules the model does not know): the original three
curves remove only 7 % of the herd cost (the home advantage was real); an extended library of
representative fleets per software family, with its own assumed settings, removes 59 % (61 % with boosting; method
ceiling with the herd's true settings 68 %, predictability bound 78 %), does no harm without a
herd, and loses 0–23 points when one family is unknown.
**Study E** (one improvement at a time, ledger in `docs/STUDIES.md`, Step 11 in the findings):
learning the settings from the meters lifts the foreign herd from 59 % to 68 % (the method
ceiling); gating removes boosting's harm without a herd; day-dependent counts and Kalman-style
forgetting bring nothing; after a sudden herd the virtual battery adapts within 2–3 weeks while
generic gradient boosting barely helps even after months. Recommended model: settings library,
boosting optional.
Next: plausibility check of herd sizes against published fleet numbers, decision on Bayesian /
reinforcement-learning extensions, uncertainty bands, dashboard.

## Scripts (run from the project folder)
| Script | What it does | Output |
|---|---|---|
| `scripts/study_a_battery.py` | **Study A:** meter total = batteries' grid effect only; all forecasters incl. hybrids (with scikit-learn); held-out test | `outputs/study_a/` |
| `scripts/study_b_household.py` | **Study B:** household load − rooftop PV + batteries + noise | `outputs/study_b/` |
| `scripts/study_e_improvements.py` | **Study E:** one improvement at a time vs the Study D baseline (`--step settings`, `--step gating`) | `outputs/study_e/` |
| `scripts/study_d_foreign_herd.py` | **Study D:** herd from foreign control logic, original curves | `outputs/study_d/` |
| `scripts/study_d_library.py` | **Study D:** extended library, held-out families, placebo | `outputs/study_d/library_*` |
| `scripts/study_c_real_feeders.py` | **Study C:** real FeederBW feeders + simulated price-steered layer | `outputs/study_c/` |
| `scripts/first_estimate.py` | Simulates a fleet on real prices; settles five forecasts at historical reBAP | `outputs/first_estimate.csv` |
| `scripts/herding_feedback.py` | Adds a national fleet's unplanned reaction to the system imbalance and shifts reBAP | `outputs/herding_feedback.csv/.png` |
| `scripts/before_after_mispel.py` | One-way (before Oct 2026) vs two-way (after) batteries | `outputs/before_after_mispel.csv` |
| `scripts/step_sensitivity.py` | Results with and without the reBAP step at zero | `outputs/step_sensitivity.csv` |
| `scripts/imbalance_sources.py` | Share of imbalance variance from load, wind, solar forecast errors and batteries | `outputs/imbalance_sources.csv/.png` |
| `scripts/solar_battery_trend.py` | Sunny-vs-cloudy evening gap per year, 2019–2026, against home-battery capacity | `outputs/solar_battery_trend.csv/.png` |
| `scripts/nrv_yearly_stats.py` | Size and time-of-day pattern of the system imbalance per year | `outputs/nrv_yearly_stats.csv` |
| `scripts/feederbw_select.py` | Rank the 200 FeederBW feeders, pick residential ones | `outputs/feederbw/feeder_selection.csv` |
| `scripts/feederbw_prepare.py` | 1-min parquet → 15-min CSV + hourly weather (Mac, needs pyarrow) | `data/raw/feederbw/*.csv`, `outputs/feederbw/feeder_quality.csv` |
| `scripts/feeder_price_response.py` | Did real feeders respond to the day-ahead price in 2023–25? | `outputs/feederbw/price_response_*` |

Real-data call for the first estimate (it has no default paths):
`python scripts/first_estimate.py --da data/raw/smard_day_ahead.csv --rebap data/raw/rebap.csv`.
`python scripts/first_estimate.py --synthetic` runs on made-up prices to check the code without data.
Gradient boosting needs scikit-learn (`pip install -r requirements.txt` in your `.venv`).
Superseded outputs from earlier versions are kept in `outputs/archive/`.

## Code (`src/fleetcast/`)
| Module | Contents |
|---|---|
| `data.py` | Loaders for SMARD and netztransparenz CSVs (German number format, clock changes, UTC), quarter-hour checks, synthetic test prices |
| `simulator.py` | Battery fleet: each device plans one full, energy-neutral cycle per day (cheapest-N charging, dearest-M selling); `max_export_kw` for one-way batteries before MiSpeL |
| `settlement.py` | `cost = (actual − bought) × 0.25 h × (reBAP − day-ahead)` |
| `experiment.py` | Forecast baselines: blind, 28-day average, same time 2 days earlier (`lag2`, realistic), same time yesterday (`lag1`, optimistic), oracle |
| `strategies.py` | Mixed fleet: cheapest-N, threshold, staggered VPP, solar self-consumption on shared battery physics; representative "virtual battery" responses |
| `evaluation.py` | Shared study machinery: load data and simulated fleet, run all forecasters, score, held-out test, save to `outputs/<study>/` |
| `improvements.py` | Study E candidates: gated boosting, settings library (several fleets per family) |
| `foreign.py` | Study D herd: evcc battery limits, EMHASS-style optimiser, evcc car plans, random settings; `causal=True` for forecast curves |
| `library.py` | Extended behaviour library: default devices, settings grid, or representative fleets with the library's own assumed settings |
| `realstudy.py` | Study C: gap-filled real total, price layer, the supplier's normal forecast learned from meters, joint models (normal regression + virtual-battery curves or price features), boosting on their residual |
| `realdata.py` | Loaders for FeederBW feeders, hourly prices, weather, BW holidays/day types |
| `models.py` | Forecasters that see only totals + public inputs: virtual-fleet-battery (rolling non-negative weights), ridge on price-rank features, gradient boosting (scikit-learn), and hybrids A (VB + boosting on the VB curves) and B (VB + boosting on curves + raw price/PV/time features) |
| `balancing.py` | reBAP spread as a function of the system imbalance, fitted separately for long and short grid (keeps the step at zero); counterfactual spread |

## Data (`data/raw/`, not in version control)
| File | Source | Period |
|---|---|---|
| `smard_day_ahead.csv` | SMARD chart data, day-ahead price DE-LU, 15 min | Oct 2025 – Dec 2026 |
| `rebap.csv` | netztransparenz, reBAP | Oct 2025 – Oct 2026 |
| `nrv_saldo.csv` | netztransparenz, NRV-Saldo quality-checked, 15 min | Oct 2025 – Oct 2026 |
| `nrv_saldo_2019_2026.csv` | netztransparenz, NRV-Saldo, merged yearly downloads | Jan 2019 – Oct 2026 |
| `smard_forecast_vs_actual_15min.csv` | SMARD, load, wind on/offshore, solar: day-ahead forecast and actual | Oct 2025 – Oct 2026 |
| `smard_solar_load_2019_2025.csv` | SMARD, load and solar: day-ahead forecast and actual | Jan 2019 – Sep 2025 |
| `smard_day_ahead_hourly_2023_2025.csv` | SMARD chart data, day-ahead price DE-LU, hourly (before the 15-min market) | Apr 2023 – Mar 2025 |
| `feederbw/feeder_metadata.csv` | FeederBW (Netze BW + KIT), metadata of 200 low-voltage feeders | Apr 2023 – Mar 2025 |
| `feederbw/feeder_measurement_data_041-080/` | FeederBW, 1-min feeder measurements, feeders 41–80 (parquet) | Apr 2023 – Mar 2025 |
| `feederbw/feeders_15min_kW.csv`, `weather_hourly.csv` | made by `scripts/feederbw_prepare.py` | Apr 2023 – Mar 2025 |

Downloaded via the SMARD chart-data JSON (filters 4169, 410, 411, 4067, 123, 1225, 3791, 4068, 125)
and the netztransparenz CSV export. Real household data: see `docs/DATA_SOURCES.md`. SMARD quarter-hour values are MWh per quarter-hour (×4 = MW).

## Version control
Git repository (commits on the Mac; the shared workspace cannot delete git lock files).
`outputs/` is tracked on purpose, as the evidence behind every number; `data/raw/` is not
(re-download with the steps above). After a run: `git add . && git commit -m "..."`.

## Tests
`python -m pytest tests` (or run the functions in `tests/test_core.py` directly): clock-change days,
German number parsing, settlement sign, battery limits, per-device full cycling, aggregate energy
balance, the reBAP step at zero, non-negative weight fitting, the mixed-fleet total, missing-day
detection, no look-ahead in the ridge, virtual-battery and both hybrid forecasts and in Study C's
normal and joint models and in the behaviour library, recovery of a known herd by the joint
virtual battery, and energy losses of the simulated price layer (removing
later data must not change earlier forecasts; the hybrid test needs scikit-learn and is skipped
without it).

## Main limitations
The market analyses use one strategy for all devices (maximum herding); the forecaster studies use
a four-strategy mix whose behaviours are also the building blocks of the virtual battery (home
advantage, addressed by the held-out test and hybrid B). The unplanned share of the fleet's
reaction is an assumption; the reBAP curve is extended linearly beyond observed imbalances;
settlement results depend on the choice of baseline and, at historical reBAP, can favour less
accurate forecasts. Meter data is simulated; household shape and noise are approximations.
Details in the findings file.
