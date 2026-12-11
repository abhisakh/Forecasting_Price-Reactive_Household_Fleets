# Studies and analyses — catalogue

One entry per study or analysis: the question, the command, where the results go, and its
status. Shared code lives in `src/fleetcast/`; each entry below has its own script with a
documented header. Results and their interpretation are in
[`outputs/first_estimate_findings.md`](../outputs/first_estimate_findings.md).

Common to all: real market data (SMARD day-ahead prices, netztransparenz reBAP and NRV-Saldo,
SMARD PV/load forecasts and actuals), 1 Oct 2025 – 31 Oct 2026 unless stated; settlement over
the 366 days from 31 Oct 2025 (first 30 days are warm-up); EUR per battery/home per year,
positive = cost to the supplier.

## Forecaster studies (the core of the project)

Shared machinery: `src/fleetcast/evaluation.py` (load data, run forecasters, score, held-out
test, save). A new study only defines what the meters show (`y`) and the supplier's normal
forecast (`base_fc`) — copy `scripts/study_a_battery.py` as a template.

| Study | Question | Command | Results | Status |
|---|---|---|---|---|
| **A – battery effect only** | How well does each forecaster predict a hidden mixed fleet if household load and PV were forecast perfectly? Cleanest comparison of the forecasters. | `python scripts/study_a_battery.py` | `outputs/study_a/` | done (incl. GBM and hybrids, Mac run 10 Dec) |
| **B – realistic meter totals** | Does the ranking survive inside household load − rooftop PV + batteries + noise? Floor set by the PV forecast (oracle ≈ 0.08 kW/home). | `python scripts/study_b_household.py` | `outputs/study_b/` | done (incl. GBM and hybrids, Mac run 10 Dec) |

Forecasters in both: blind, 28-day average, 2-day persistence, ridge on price features,
virtual battery, oracle; with scikit-learn also gradient boosting and hybrid A (VB + GBM on the
virtual-battery curves only) and hybrid B (VB + GBM on curves + raw price/PV/time features).
Held-out test: each virtual battery removed from the model in turn.
Current best model: hybrid B (Study A 0.095, Study B 0.132 kW per home; robust when a behaviour
is missing). See Step 7 in the findings.

Study C (real feeders): `python scripts/study_c_real_feeders.py` → `outputs/study_c/`.
Real household load, PV, noise and self-consumption batteries from 26 FeederBW feeders
(2023–25); only the price-steered layer is simulated (scenarios: existing battery kW switches to
price mode = 80 batteries; the same with seasonal headroom, 85 % free in winter, 25 % in summer;
30 % of homes = 371). Stage 1 = real only (baseline and placebo),
stage 2 = with herd. The supplier's normal forecast is learned from meters, so models are also
fitted jointly with it ("joint: …"). Status: done (Mac run with all 13 forecasters, 10 Dec;
best: joint hybrid B, 85–90 % of the herd cost removed). Full run 15+ minutes; `--quick` skips
the held-out test. Data: `docs/DATA_SOURCES.md`; result: Step 9 in
the findings.

Study D (foreign herd): `python scripts/study_d_foreign_herd.py` (original 3 curves) and
`python scripts/study_d_library.py` (extended behaviour library, held-out families, placebo) →
`outputs/study_d/`. Same real feeders; the herd follows evcc/EMHASS-style rules with random
settings. Mac run 10 Dec: original curves remove 7 % of the herd cost; a library
of representative fleets with its own assumed settings removes 59 % (method ceiling with the herd's true settings 68 %;
predictability bound 78 %), 36–59 % with one family held out, and does no harm without a herd. Result: Step 10.

## Study E – stepwise improvements to the learning (ledger)
`python scripts/study_e_improvements.py --step <name>` → `outputs/study_e/<name>_results.csv`.
Each step changes ONE thing against the same baseline (Study D: joint virtual battery with the
fleet library, 8 curves, the library's own guessed settings) on the same real feeders and herds.
Steps are not stacked; combining the useful ones is a separate, final step. MAE kW per home
(no herd, no model: 0.0426); % = share of the normal forecast's herd cost removed.

| Step | Idea | Placebo (no herd) | Own herd (30 %) | Foreign herd (30 %) | Status |
|---|---|---|---|---|---|
| baseline | Study D fleet library, joint VB | 0.0427 | 0.0719 / 79 % | 0.0536 / 59 % | Mac, 10 Dec |
| baseline | same + gradient boosting (hybrid B) | 0.0442 | 0.0648 / 84 % | 0.0530 / 61 % | Mac, 10 Dec |
| settings (idea 1) | several fleets per family covering different settings (21 curves): settings learned from meters | 0.0428 | 0.0718 / 79 % | **0.0511 / 68 %** | Mac, 11 Dec |
| gating (idea 2) | hybrid B, but boosting only on days where the VB sees a herd (herd signal > 0.01 kW/home) | **0.0427** (always boosted: 0.0442) | 0.0648 / 84 % | 0.0530 / 61 % | Mac, 11 Dec |
| daytype (idea 4) | separate counts for workdays and weekends/holidays; car counts grow with heating degrees (19 curves) | 0.0427 | 0.0721 / 79 % | 0.0539 / 58 % | Mac, 11 Dec |
| kalman (idea 3) | exponential forgetting = Kalman filter with random-walk counts; tau 7 / 21 days, 112-day window | Mac run pending | Mac run pending | tau 21: 0.0542 (tau 7 worse) | workspace preview 11 Dec |
| cost (idea 5) | train on reBAP-weighted error | – | – | – | later (needs reBAP for 2023–25) |

Step "kalman" notes (workspace preview; GBM comparison and placebo follow on the Mac). Adaptation
test: the foreign herd (30 % of homes) switches on suddenly on day 365 (jump) or grows from 0 to
30 % between days 300 and 420 (ramp). MAE kW per home in windows after the change:

| Jump on day 365 | whole period | days 0–7 | days 15–25 | days 35–55 | settled (120–240) |
|---|---|---|---|---|---|
| normal forecast | 0.0580 | 0.0639 | 0.0679 | 0.0792 | 0.0737 |
| baseline (flat 56-day window) | **0.0491** | **0.0630** | 0.0622 | 0.0644 | 0.0582 |
| forgetting tau 7 d | 0.0618 | 0.0944 | 0.0632 | 0.0657 | 0.0660 |
| forgetting tau 21 d | 0.0495 | 0.0716 | **0.0580** | **0.0606** | **0.0565** |

| Ramp days 300–420 | whole period | during ramp | days 420–480 | settled |
|---|---|---|---|---|
| normal forecast | 0.0575 | 0.0539 | 0.0687 | 0.0737 |
| baseline | **0.0485** | 0.0488 | **0.0554** | 0.0582 |
| forgetting tau 21 d | 0.0490 | 0.0488 | 0.0573 | **0.0565** |

- **No net gain.** tau 21 is better 2–8 weeks after a jump and in the settled period, but worse in
  the first week (it over-reacts to the first few herd days) and slightly worse with a constant
  herd (0.0542 vs 0.0536); over the whole period it ties or loses. tau 7 is too nervous everywhere,
  even before any change.
- **The baseline already adapts quickly:** after a sudden jump it gains nothing in the first week
  (no herd data yet: day D only sees meters up to D−2), but by days 15–25 it has most of its
  advantage over the normal forecast (0.0622 vs 0.0679), and it follows a gradual ramp without lag.
- Measured as MAE in fixed windows; a "days to recover" measure was dropped because it compares
  each model with its own settled level, which makes a model that settles lower look slower.

Step "daytype" notes: no gain, slight loss (0.0536 → 0.0539 foreign, 0.0719 → 0.0721 own).
Even on a herd CONSTRUCTED to have the effect (cars plug in on 50 % instead of 70 % of weekend
nights and need up to 40 % more energy in winter; `foreign_daytype_herd`), the step does not help:
0.0550 baseline vs 0.0552 (it does see fewer weekend cheapest-plan cars, 25 vs 29, but this
brings no accuracy). Reason: the joint model already contains the supplier's calendar terms
(quarter-hour × day type) and heating-degree terms, fitted together with the curves, so the
weekend and winter level of the herd is already absorbed there; the extra columns only add
estimation noise. Consequence: not worth combining. (The ordinary herds have no day dependence,
so there it could only show harm, which it does slightly.)

Step "gating" notes: removes the placebo harm of boosting completely (0.0442 → 0.0427, the
plain VB level) and keeps every gain where there is a herd (identical to always-boosted). The
gate opens on 14 % of placebo days (with a negligible correction) and on 96 % of herd days (the
rest is the warm-up). Gating is a safety switch, not an accuracy gain: it makes hybrid B safe to
deploy before a herd exists.

Step "settings" notes: reaches the method ceiling measured in Study D with the herd's TRUE
settings (68 %) while only using setting bands that are wider than the herd's; learned bands are
sensible (battery limits mostly 50–110 EUR/MWh, true 40–110; car limits mostly 60–90, true
50–100). Placebo: 38 devices learned, mostly the fixed "continuous car" clock pattern
(plausibly real EVs), error +0.0002. No effect on the own herd (it has none of these families).

Planned next studies (same template): learning curve (2–12 weeks of data), fleet change half
way through, uncertainty bands.

## Market analyses (context and motivation)

| Analysis | Question | Command | Results |
|---|---|---|---|
| First estimate | Imbalance volume and settlement of one-strategy fleet vs four baselines at historical reBAP | `python scripts/first_estimate.py --da data/raw/smard_day_ahead.csv --rebap data/raw/rebap.csv` | `outputs/first_estimate.csv` |
| Herding feedback | When does an unplanned national fleet turn the supplier's gain into a cost? | `python scripts/herding_feedback.py` | `outputs/herding_feedback.csv/.png` |
| Before vs after MiSpeL | One-way vs two-way batteries at the same fleet sizes | `python scripts/before_after_mispel.py` | `outputs/before_after_mispel.csv` |
| Step sensitivity | Do results depend on the reBAP step at zero? | `python scripts/step_sensitivity.py` | `outputs/step_sensitivity.csv` |
| Imbalance sources | Share of imbalance variance from load, wind, solar forecast errors and batteries | `python scripts/imbalance_sources.py` | `outputs/imbalance_sources.csv/.png` |
| Solar-battery trend 2019–2026 | Do home batteries leave a sunny/cloudy fingerprint in the imbalance? | `python scripts/solar_battery_trend.py` | `outputs/solar_battery_trend.csv/.png` |
| Real feeder price response 2023–25 | Did FeederBW feeders with more batteries/EVs respond to the day-ahead price? | `python scripts/feeder_price_response.py` | `outputs/feederbw/price_response_*.{csv,txt}` |
| Imbalance trend 2019–2026 | Size and time-of-day pattern of the imbalance per year | `python scripts/nrv_yearly_stats.py` | `outputs/nrv_yearly_stats.csv` |

Note: the market analyses use the one-strategy simulator (`simulator.py`); the forecaster
studies use the four-strategy mix (`strategies.py`).

## Superseded
`outputs/archive/` holds result files from earlier versions (before the solar recalibration and
the study split). `scripts/compare_forecasters.py --study battery|household` still works and
simply runs the study scripts.
