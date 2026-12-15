# Studies and analyses — catalogue

One entry per study or analysis: the question, the command, where the results go, and its
status. Shared code lives in `src/fleetcast/`; each entry below has its own script with a
documented header. Results and their interpretation are in
[`outputs/first_estimate_findings.md`](../outputs/first_estimate_findings.md).

Common to all: real market data (SMARD day-ahead prices, netztransparenz reBAP and NRV-Saldo,
SMARD PV/load forecasts and actuals), 1 Oct 2025 – 31 Oct 2026 unless stated; settlement over
the 366 days from 31 Oct 2025 (first 30 days are warm-up); EUR per battery/home per year,
positive = cost to the supplier.

## External datasets used

| dataset | where | what it gives | notes |
|---|---|---|---|
| **StoreNet** (Dingle, Ireland, 2020) | Figshare collection 6829134, CC-BY | 20 households, 1-minute: consumption, PV, battery charge/discharge, state of charge; 10 with PV, 10 without | fetched by `scripts/fetch_storenet.py` |
| **SEM day-ahead price** 2020 | Ember's European hourly wholesale price file (sourced from SEMOpx) | 8,784 hourly values, 382 negative-price hours | `data/external/ember/` |
| **EKZ / ETH Zurich** (Zurich, 2023–24) | Zenodo record 21398769 | 2,447 meters at 15-minute with published control labels and a 15-minute dynamic real-time tariff | no battery metadata |
| **Fronius "Solar Charging"** (DACH, 2022–23) | by request to the author (HTW Berlin) | 3,808 households at 5-minute with measured battery power and state of charge | PV-coupled batteries: the negative control, not the positive case |

The raw downloads live in `data/external/` and are not tracked; the derived evidence is in
`outputs/` and is.

**Market-side counterpart (not our work, and cited as such).** Fraunhofer ISE, *Simulated Day-Ahead
Prices with Additional Battery Storage — Description of the Method* (L. Gandhi, v1.0, 24 Sep 2026),
behind the Energy-Charts page
["Simulated spot market prices"](https://www.energy-charts.info/charts/price_spot_market_simulated/chart.htm?l=en):
it re-clears the real DE-LU day-ahead auction with an additional BESS fleet (0.1–20 GW effective
power, 2–6 h, block orders and cross-zonal exchange included). It answers **price given a fleet**;
we answer **fleet given the meters**. Our herd is ~300× below their smallest fleet, so the
economically relevant market for a distributed fleet is the reBAP (Step 14).

**Three rules for numbers in the write-ups.** A figure quoted in
[`outputs/first_estimate_findings.md`](../outputs/first_estimate_findings.md) or the README must
come from the artifact it names, and `tests/test_docs_consistency.py` checks the tables cell by
cell. This is not bureaucracy: the Step 9 table once sat one run behind
`outputs/study_c/results.csv` (16 of 40 cells) because a commit updated the CSV and not the
table, and the drift was invisible because the surrounding prose was self-consistent with the
old run. Regenerate the table from the CSV rather than retyping it.

**A truncation test cannot see a same-day look-ahead.** The six no-look-ahead tests in
`tests/test_core.py` cut the series at day D and require the EARLIER forecasts to be unchanged;
that pattern cannot detect a feature that uses day D's own data, because removing the data after
D leaves D intact. `tests/test_same_day_lookahead.py` closes it: change day D's realised load
and require day D's forecast not to move. The sibling project
`Trading_Battery_Fleet_Flexibility` had exactly that defect (a previous quarter-hour's price
and "today's price vs yesterday's mean" among the features) and its MAE fell from 21.81 to 7.48
EUR/MWh once the leak was removed.

**The dashboard must say what is real.** It mixes real measurements with one modelled layer (the
price-steered herd), and a reader who meets a chart first cannot tell them apart. Every page that
shows results therefore opens with a provenance panel naming what is measured and what is
modelled, and the modelled herd is labelled "modelled" in every chart. The panel is not
decoration: it is the answer to "is this real?", which is the first question a reader asks and the
one the findings file cannot answer on the dashboard's behalf.

**The dashboard's numbers are pinned too.** It hardcodes its prose -- the KPI tiles and the
takeaway sentences -- so it can drift from the CSVs it sits next to, and it did: it carried the
same stale "85-90 %" that the findings file carried, both inherited from the table that was one
run behind its own artifact. `tests/test_dashboard_consistency.py` checks every figure it prints
against the artifact, and `tests/test_dashboard_pages.py` renders all ten pages and fails if one
raises or renders nothing. The dashboard also builds its series with the studies' own functions
(`realstudy.price_layer`, `realstudy.joint_forecast`, `realstudy.normal_forecast`), so it cannot
compute a result differently from the study that produced it.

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

Plausibility of the herd sizes against published German figures: Step 12 in the findings
(small scenarios realistic within 1–3 years; 30 % = stress test, realistic now only for
dynamic-tariff suppliers).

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
| kalman (idea 3) | exponential forgetting = Kalman filter with random-walk counts; tau 7 / 21 days, 112-day window | tau 21: 0.0432; tau 7: 0.0554 | tau 21: 0.0718 / 79 %; tau 7: 0.0820 | tau 21: 0.0542 / 57 %; tau 7: 0.0664 | Mac, 11 Dec |
| **combined** | settings library (21 curves) + gated boosting | 0.0432 (gate open 80 % of days) | **0.0647 / 84 %** | **0.0509 / 69 %** | Mac, 11 Dec |
| cost (idea 5) | train on reBAP-weighted error | – | – | – | later (needs reBAP for 2023–25) |

Combined step notes (`combined_results.csv`; also on the sudden-jump herd):

| | placebo | own herd | foreign herd | jump |
|---|---|---|---|---|
| baseline: joint VB, fleet library | 0.0427 | 79 % | 59 % | 58 % |
| baseline: hybrid B, always boosted | 0.0442 | 84 % | 61 % | 56 % |
| gating alone | 0.0427 | 84 % | 61 % | 55 % |
| settings alone | 0.0428 | 79 % | 68 % | **67 %** |
| combined (settings + gating) | 0.0432 | **84 %** | **69 %** | 65 % |

- **The gains only partly add up.** Combined is best on the own and the foreign herd, but settings
  alone is better after a sudden jump (67 vs 65 %) and has less placebo harm (0.0428 vs 0.0432).
- **Why:** the gate's threshold (0.01 kW per home) was set with the 8-curve library. With 21 curves
  the virtual battery attributes more load to "herd" even on real streets without one (mostly the
  price-independent "continuous car" clock pattern), so the gate opens on 80 % of placebo days
  instead of 14 %, and boosting's small harm returns.
- **A fix would be** to gate on the price-dependent curves only (the continuous car plan does not
  react to prices at all), but choosing that after seeing this placebo would tune the gate on the
  test itself. If tried, it must be checked on a fresh placebo (e.g. feeders 1–40 or 81–120).
- **Choice for the final model:** settings library alone is the simplest and most robust (no ML
  stage, best after a jump, no placebo harm); combined adds about 5 points on herds that resemble
  the library's own families. Recommendation: settings library as the main model, boosting as an
  optional add-on.

Step "kalman" notes (Mac run). Adaptation test: the foreign herd (30 % of homes) switches on
suddenly on day 365 (jump) or grows from 0 to 30 % between days 300 and 420 (ramp). MAE kW per
home over the whole period and in fixed windows after the change (`kalman_details.csv`):

| Jump on day 365 | whole period | days 0–6 | days 7–20 | days 21–59 | settled (120–240) |
|---|---|---|---|---|---|
| normal forecast (no prices) | 0.0580 | 0.0662 | 0.0708 | 0.0746 | 0.0737 |
| **baseline: joint VB (flat 56-day window)** | **0.0491** | **0.0652** | 0.0657 | 0.0623 | 0.0582 |
| forgetting tau 7 d | 0.0618 | 0.1010 | 0.0702 | 0.0653 | 0.0660 |
| forgetting tau 21 d | 0.0495 | 0.0754 | **0.0650** | **0.0584** | **0.0565** |
| generic ML: normal + GBM on raw price features | 0.0574 | 0.0773 | 0.0726 | 0.0720 | 0.0699 |

| Ramp days 300–420 (windows from day 300) | whole period | days 0–6 | days 7–20 | days 21–59 | settled |
|---|---|---|---|---|---|
| normal forecast | 0.0575 | 0.0357 | 0.0380 | 0.0450 | 0.0697 |
| **baseline** | **0.0485** | **0.0357** | **0.0379** | 0.0427 | **0.0555** |
| forgetting tau 7 d | 0.0614 | 0.0512 | 0.0607 | 0.0577 | 0.0669 |
| forgetting tau 21 d | 0.0490 | 0.0391 | 0.0383 | **0.0419** | 0.0559 |
| generic ML (GBM) | 0.0566 | 0.0416 | 0.0421 | 0.0452 | 0.0702 |

- **Forgetting brings no net gain.** tau 21 is better 1–8 weeks after a jump, but worse in the
  first week (it over-reacts to the first herd days), slightly harmful without a herd (placebo
  0.0432 vs 0.0427) and over the whole period ties or loses everywhere. tau 7 is too nervous
  everywhere (placebo 0.0554).
- **The virtual battery adapts far faster than generic ML.** After a sudden jump, relative to the
  normal forecast: virtual battery −2 % in week 1 (no herd data yet: day D only sees meters up to
  D−2), −7 % in weeks 2–3, −16 % in weeks 4–8, −21 % settled. Gradient boosting: +17 % (worse) in
  week 1, +3 % in weeks 2–3, −3 % in weeks 4–8, −5 % settled. With a gradual ramp the virtual
  battery follows without lag, while gradient boosting ends up no better than the normal forecast
  (settled 0.0702 vs 0.0697). Reason: the curves carry the behaviour; only a few counts have to be
  learned, which a few weeks of meters can pin down. Generic ML has to learn the behaviour itself.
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

Step 14 (reBAP threshold): `python scripts/study_6_rebap_threshold.py` →
`outputs/study_6_rebap_threshold/`. At what herd size the herd's own action moves the reBAP it
settles against: the price starts to move at ~7,600 devices (all unplanned) or ~15,300 (half), and
the study's own 80 and 371 device scenarios are two orders of magnitude below that, so the
historical reBAP is the right settle price for them. The per-device series is signed.

Step 15 (detection -- the north star): `python scripts/study_7_detection.py` →
`outputs/study_7_detection/`. Can the model find the hidden fleet from meter readings alone, and
name the software steering it? The model's daily herd signal is 0.040-0.056 kW/home with a herd
and 0.0074 without (the two do not overlap); it detects every herd on every day, including a
foreign herd whose software it was never shown. The learned device counts land on the five
foreign families in the EXACT right order (Spearman 0.800, 1/120 by luck) while the three original
curves get 1.1 devices between them. The price-following device count rises 18.7x with a herd and
the price-independent one does not move (1.0x), so the model is finding the price response, not
fitting a curve.

Study F (euros): `python scripts/study_f_euros.py` → `outputs/study_f/results.csv`. Real load
shifted by 104 weeks onto Oct 2025 – Oct 2026, herd on the real 15-minute prices, errors settled
at the real reBAP. Settings library: ≈100 € less money at stake per steered battery per year
(80-battery herd; perfect forecast 120 €); ≈16 € real saving per device once a national herd of
100,000 moves reBAP. Result: Step 13.

Possible extensions (not part of the capstone scope): uncertainty bands (quantile forecasts),
a fresh placebo on unused FeederBW feeders for a price-curves-only gate, cost-weighted training.

## Market analyses (context and motivation)

| Analysis | Question | Command | Results |
|---|---|---|---|
| First estimate | Imbalance volume and settlement of one-strategy fleet vs four baselines at historical reBAP | `python scripts/first_estimate.py --da data/raw/smard_day_ahead.csv --rebap data/raw/rebap.csv` | `outputs/first_estimate.csv` |
| Herding feedback | When does an unplanned national fleet turn the supplier's gain into a cost? | `python scripts/herding_feedback.py` | `outputs/herding_feedback.csv/.png` |
| Before vs after MiSpeL | One-way vs two-way batteries at the same fleet sizes | `python scripts/before_after_mispel.py` | `outputs/before_after_mispel.csv` |
| Step sensitivity | Do results depend on the reBAP step at zero? | `python scripts/step_sensitivity.py` | `outputs/step_sensitivity.csv` |
| reBAP threshold (Step 14) | At what national herd size does the herd's own action move the reBAP the supplier settles against? | `python scripts/study_6_rebap_threshold.py` | `outputs/study_6_rebap_threshold/` |
| **detection (Step 15) — the north star** | Can the model find the hidden fleet from meter readings alone, and name the software steering it? | `python scripts/study_7_detection.py` | `outputs/study_7_detection/` |
| **detector choice (Step 16)** | Which of the repo's detectors recovers the fleet best: size, charging mix, and phantom count on the no-fleet case? | `python scripts/study_8_detector_choice.py` | `outputs/study_8_detector_choice/` |
| **precision & recall (Step 19)** | The herd is a rare event: precision, recall, F1 and the base rate for every detector and threshold, and the count dilution the fit causes | `python scripts/study_11_precision_recall.py` | `outputs/study_11_precision_recall/` |
| **fit window (Step 20)** | How long should the fitting window be, given that it is mostly herd-free? | `python scripts/study_12_fit_window.py` | `outputs/study_12_fit_window/` |
| **intra-day timing (Step 21)** | Does the daily gate statistic throw away the charging and discharging? A magnitude vs a price-following spread. | `python scripts/study_13_intraday_signal.py` | `outputs/study_13_intraday_signal/` |
| **real households (Step 24)** | On real homes with measured batteries: is a PV-coupled battery different from a price-following one? Needs the StoreNet community data and the SEM day-ahead price. | `python scripts/study_15_storenet_price_response.py` | `outputs/study_15_storenet_price_response/` |
| **real meters, real prices (Step 19)** | Does price-aware charging exist in real meters? The Weave smart-meter data (GB, LV-feeder level, half-hourly, 2024-2026) against the GB day-ahead price: the share of each feeder's import in the day's cheapest hours, the price discount it earns, and the cross-check against our own simulated price-steered curve | `python scripts/fetch_weave.py --months 2026-06 2026-07 2026-08` then `python scripts/study_19_weave_dynamic_tariff.py` | `outputs/study_19_weave_dynamic_tariff/` |
| **the model on real batteries (Step 26)** | The north star on real households: 20 StoreNet homes (Dingle, Ireland, 2020, 1-minute), each with a 3.3 kW / 10 kWh sonnen battery, ten with PV. Two arms - the grid series as measured, and the same series with the battery removed. The model sees only the grid series, the SEM price, the PV and the temperature | `python scripts/study_16_storenet_model.py` | `outputs/study_16_storenet_model/` |
| **portfolio size (Step 27)** | How many homes does the method need? The normal forecast's fit on real German data, by portfolio size, built from the same 26 feeders | `python scripts/study_17_portfolio_size.py` | `outputs/study_17_portfolio_size/` |
| **the north star on real meters (Step 28)** | Precision, recall and the false-alarm rate on real GB smart meters: 65 residential portfolios (Weave, Oct–Dec 2024), the solar term estimated from the meters' own midday dip, the devices sized from the MCS register; four arms on one portfolio — real meters alone, + flat-rate batteries, + price-aware batteries, + both and the EVs | `python scripts/study_20_weave_portfolios.py` then `python scripts/study_20_weave_detector.py` then `python scripts/study_20_weave_figures.py` | `outputs/study_20_weave_detector/` |
| **the flat-rate family (Step 29)** | The baseline the detector must see through: a battery on a flat/night tariff, charging in a FIXED clock window (GB's Economy 7 off-peak) because the tariff says so, not the price. Opt-in, so the pinned German numbers do not move; the market's timezone is a parameter, because a fixed-clock family depends on it | `python scripts/study_29_flat_rate_family.py` | `outputs/study_29_flat_rate_family/` |
| **the fixed-window EV family (Step 29c)** | A car on a fixed overnight SCHEDULE: unidirectional, charge-only, at a standard charger size, in the market's local clock time. It is COLLINEAR with the 288-slot calendar the normal forecast uses, so it is fitted on its own and then gated on the meters: the night energy the portfolio shows must account for at least half the energy the claim implies, and the claim must be more than one device. Opt-in, and the gate applies to this family alone | `python scripts/study_29_flat_rate_family.py` | `outputs/study_29_flat_rate_family/` |
| **the false-alarm rate (Step 29b)** | 600 ordinary residential portfolios drawn at random from the 2024 Weave population and fitted with the library: how many of them fire above the threshold the real portfolios set. The threshold is READ from Step 28's artefact, so it can never be compared against a signal from a different scale | `python scripts/study_29_false_alarms.py` | `outputs/study_29_false_alarms/` |
| **the population timing test (Step 30)** | Does ANY Weave feeder follow the price? The 300 feeders with the largest price discount against 299 random ones, on half-hourly meters: the charging block's centroid against the market's cheap-window centroid, day by day | `python scripts/study_30_population_timing.py` | `outputs/study_30_population_timing/` |
| **the balancing group at fleet scale (Step 31)** | What does an unplanned price-aware fleet cost a balancing group at the real reBAP? 300 and 400 devices on top of the 1,238 real homes, on the real 15-minute German market of Oct 2025 - Oct 2026: the fleet's own quarter-hour deviation, its exposure at the real reBAP, and what scheduling the fleet removes. Also writes the fitted merit-order curve the exposure is priced with | `python scripts/study_31_balancing_group.py` | `outputs/study_31_balancing_group/` |
| **real battery count (Step 22)** | The metadata says how many batteries the portfolio has. Can the model find that number from the meters? Needs a PV-coupled self-consumption battery curve. | `python scripts/study_14_real_battery_count.py` | `outputs/study_14_real_battery_count/` |
| **PV confound (Step 17)** | Can the model tell a battery from a PV plant and from ordinary load? | `python scripts/study_9_pv_battery_confound.py` | `outputs/study_9_pv_confound/` |
| **recent-era detection (Step 18)** | Does the detection still work on the 15-minute-market / post-MiSpeL era (Oct 2025 - Dec 2026)? | `python scripts/study_10_recent_detection.py` | `outputs/study_10_recent_detection/` |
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
