# Forecasting Price-Reactive Household Fleets

DSR capstone (Nov 2026 – Jan 2027). Home batteries, EVs and heat pumps are increasingly steered by
third-party software (Tibber, 1KOMMA5° Heartbeat, car apps, evcc) that reacts to the same public
15-minute day-ahead price. The electricity supplier does not see or control these devices but pays
the imbalance price (reBAP) on every quarter-hour where its forecast is wrong. This project builds
a price-aware add-on forecaster for that hidden fleet and measures, in euros, what it changes.

**Start here: [`outputs/first_estimate_findings.md`](outputs/first_estimate_findings.md)** — current
results, corrections, and open methodological points. Every number there names the script that prints it.

## Status
Done: market data pipeline, battery fleet simulator, euro settlement, feedback of the fleet on the
system imbalance and reBAP, before/after-MiSpeL comparison, analysis of what drives the imbalance.
Done (10 Dec): mixed fleet of four strategies, virtual-fleet-battery model v0, a generic
price-feature ridge baseline, and a first comparison including a held-out-behaviour test.
Next: gradient-boosting baseline (needs scikit-learn), learning curve (how many weeks of
data), fleet-change test, Kalman-style weight updating, uncertainty bands.

## Scripts (run from the project folder)
| Script | What it does | Output |
|---|---|---|
| `scripts/compare_forecasters.py --study battery` | **Main experiment, Study A:** meter total = batteries' grid effect only; blind, 28-day average, 2-day persistence, ridge, gradient boosting (if scikit-learn), virtual battery, oracle; held-out-behaviour test | `outputs/compare_forecasters_battery.csv`, `_heldout_battery`, `virtual_battery_weights_battery` |
| `scripts/compare_forecasters.py --study household` | **Study B:** meter total = household load − rooftop PV + batteries + noise; all forecasters start from the supplier's normal load/PV forecast | same files with `_household` |
| `scripts/first_estimate.py` | Simulates a fleet on real prices; settles five forecasts at historical reBAP | `outputs/first_estimate.csv` |
| `scripts/herding_feedback.py` | Adds a national fleet's unplanned reaction to the system imbalance and shifts reBAP | `outputs/herding_feedback.csv/.png` |
| `scripts/before_after_mispel.py` | One-way (before Oct 2026) vs two-way (after) batteries | `outputs/before_after_mispel.csv` |
| `scripts/step_sensitivity.py` | Results with and without the reBAP step at zero | `outputs/step_sensitivity.csv` |
| `scripts/imbalance_sources.py` | Share of imbalance variance from load, wind, solar forecast errors and batteries | `outputs/imbalance_sources.csv/.png` |
| `scripts/solar_battery_trend.py` | Sunny-vs-cloudy evening gap per year, 2019–2026, against home-battery capacity | `outputs/solar_battery_trend.csv/.png` |
| `scripts/nrv_yearly_stats.py` | Size and time-of-day pattern of the system imbalance per year | `outputs/nrv_yearly_stats.csv` |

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
| `models.py` | Forecasters that see only totals + public inputs: virtual-fleet-battery (rolling non-negative weights) and ridge on price-rank features |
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

Downloaded via the SMARD chart-data JSON (filters 4169, 410, 411, 4067, 123, 1225, 3791, 4068, 125)
and the netztransparenz CSV export. SMARD quarter-hour values are MWh per quarter-hour (×4 = MW).

## Version control
Not yet a git repository. On your Mac, in the project folder:
`git init && git add . && git commit -m "Initial import"`. `outputs/` is tracked on purpose;
`data/raw/` is not (re-download with the steps above).

## Tests
`python -m pytest tests` (or run the functions in `tests/test_core.py` directly): clock-change days,
German number parsing, settlement sign, battery limits, per-device full cycling, aggregate energy
balance, the reBAP step at zero, non-negative weight fitting, the mixed-fleet total, missing-day
detection, and no look-ahead in the ridge and virtual-battery forecasts (removing later data must
not change earlier forecasts).

## Main limitations
One strategy for all devices (maximum herding); the unplanned share of the fleet's reaction is an
assumption; reBAP curve extended linearly beyond observed imbalances; results depend on the choice
of baseline. Details in the findings file.
