# Forecasting the batteries you can't see: a behaviour model for Germany's post-MiSpeL household fleet

**A forecasting add-on for German electricity suppliers whose customers' home batteries and EVs
are steered by third-party software on the 15-minute day-ahead price.**

Since the 15-minute day-ahead market (October 2025) and the MiSpeL rules (October 2026), home
batteries may trade grid power in both directions without losing their EEG support. Software
such as Tibber, 1KOMMA5° Heartbeat, evcc or EMHASS steers them on the same public price, so they
move together. The supplier does not see or control these devices, but it carries their effect on
its balancing group and pays the imbalance price (reBAP) on every quarter-hour its forecast is
wrong. This project models that hidden "herd" as a **virtual fleet battery**: a library of
documented control behaviours whose counts and settings are learned from the supplier's meter
data and added to its normal forecast.

DSR capstone, Nov 2026 – Jan 2027.

[![tests](https://github.com/abhisakh/Forecasting_Price-Reactive_Household_Fleets/actions/workflows/tests.yml/badge.svg)](https://github.com/abhisakh/Forecasting_Price-Reactive_Household_Fleets/actions/workflows/tests.yml)
**Abhisakh Sarma** — [LinkedIn](https://www.linkedin.com/in/dr-abhisakh-sarma/) ·
[GitHub](https://github.com/abhisakh) · abhisakh@gmail.com · +49 173 98 09006

**Live dashboard:** [forecastingprice-reactivehouseholdfleets.streamlit.app](https://forecastingprice-reactivehouseholdfleets.streamlit.app/)

> **Licence: all rights reserved.** This repository is not open source. You may read it, cite
> it, link to it and run it locally to evaluate it. You may not copy, adapt, redistribute or
> build on any part of it, in your own work, a product or a client project, without my written
> permission — and where I do give permission, the use must credit me and link here.
> **Commercial use needs a separate agreement, which can be a consulting or an employment
> arrangement rather than a fee.** That is the route I would prefer, and I will propose it
> first. See [`LICENSE`](LICENSE). The third-party datasets keep their own licences —
> see [Data licences](#data-licences).

## The project in one page

**Forecasting the batteries you can't see: a behaviour model for Germany's post-MiSpeL household
fleet.**

On 1 October 2026 the Bundesnetzagentur decided its MiSpeL rules (Az. 618-25-02): a home battery
or bidirectional charge point may now use grid and solar power together and follow market signals
without losing EEG support. For electricity suppliers the consequence is financial: a growing
population of price-responsive devices sits behind meters the supplier cannot see, and the supplier
pays the imbalance price whenever its forecast misses them.

The answer is not a better load forecast. A price-following battery is not noise but a known
control behaviour on a known public price, and different home-battery software follows different
principles. So the project models the behaviour: a library of documented control patterns whose
counts and settings are estimated from meter data alone, fitted jointly with the supplier's own
regression, refitted daily.

It works on real data. On real UK smart meters (Weave, Oct–Dec 2024), 20 injected price-aware
batteries are recovered as 19.0 devices (95.1 % recall) and 10 EVs counted as 11.1, with 3 false
alarms across 600 control groups (0.50 %). A separate physical gate finds fixed-window overnight
charging on 36 of 40 real night-charging feeders, at 3.5 % false alarms. On real German feeders at
real 2025–26 prices and reBAP, scheduling a simulated 400-device herd removes 1,257 MWh and
€63,658 of annual exposure.

Two gaps define the next phase. Counting is not yet reliable: on unseen steering software the model
names the right families but recovers only 46 %, and the total can be right while the per-type
split is wrong. And market feedback must enter the forecast, because the fleet moves the price it
settles against: at 10,000 devices the price-blind forecast becomes the cheaper one, as 2026
research predicts and this project reproduces.

## Why this is a real problem, and why now

**The law changed on 1 October 2026.** The Bundesnetzagentur decided the **MiSpeL-Festlegung**
(market integration of storage and charging points, Az. 618-25-02): with the new
*Abgrenzungsoption* and *Pauschaloption*, a home battery or a bidirectional charge point may
use grid power and solar power together without losing its EEG support, and may actively follow
market signals. Before this decision, that strict separation of green and grid power was what
kept household storage out of the market. Two things follow at once: **the number of
price-responsive devices behind a meter is about to grow**, and **the behaviour of each one is
no longer a fixed night-tariff pattern** but a software decision taken on the public price.

**The regulator itself flagged the risk.** The MiSpeL decision notes that price-driven
synchronisation effects can intensify network congestion — the same failure mode the
simulation literature had predicted. Two recent papers quantify it from opposite directions:
**Fraunhofer ISE** (Gandhi, *Simulated Day-Ahead Prices with Additional Battery Storage*,
24 Sep 2026) shows how growing storage arbitrages the day-ahead market and changes the prices
themselves; and **Hirth** (Hertie School / Neon, *The Overlooked Price Feedback*, arXiv:2609.35111)
shows that simulations which treat prices as exogenous **overstate** the peak — with exogenous
prices a half-adoption fleet raises the coincident import peak by 83 %, while the same fleet with
endogenous prices *reduces* it by 6 %. Either way, the price a fleet meets is partly its own
making.

**And the consequence is financial, not academic.** A supplier whose forecast misses a
price-following fleet pays the imbalance price on every quarter-hour it is wrong. This repo
measures that: after MiSpeL, a two-way battery swings **6.66 MWh/yr** against the grid where a
one-way battery moved **1.44** — the exposed volume rises more than fourfold for the same
device (`outputs/before_after_mispel.csv`).

**Why this needs a new model rather than a bigger one.** A standard forecast is fitted to the
supplier's own load history and is blind to devices it cannot see. But a price-following battery
is not noise: it is a *known control behaviour* on a *known public price*, and different
home-battery software follows different operating principles. So instead of a data-hungry model
of the load, this project models the **behaviour**: a library of documented control patterns,
whose counts and settings are estimated from the supplier's meter data alone. That gives the
supplier two things a load model cannot: **how many** price-responsive devices it has behind
each meter, and **which kind** each one is — which is what makes the bidirectional charge flows
(and therefore the reBAP position) forecastable at all.

**The market feedback is part of the problem, not a rounding error.** Because the fleet moves
the price it settles against, a fleet-aware forecast does not monotonically beat a price-blind
one: at 10k devices the blind forecast is actually the *cheaper* of the two, because the herd's
own deviation moves reBAP against everyone (`outputs/herding_feedback.csv`). Hirth's point
lands inside the project's own numbers.

## The north star: can the model find the hidden fleet?

Everything else here depends on this. The model sees only household meter readings; the batteries
that create the imbalance are invisible to it. If it cannot tell "there is a fleet" from "there is
no fleet", and cannot say **which software** is steering it, the forecast correction and the euros
that follow are corrections of nothing.

| Question | Answer | Where |
|---|---|---|
| Can it tell a fleet from no fleet? | Yes — the model's daily herd signal is **0.040–0.056 kW/home** with a fleet and **0.0074** without; the two do not overlap | Step 15 |
| Does it work on software it was never shown? | Yes — **100 %** of days detected, on the foreign herd | Step 15 |
| Can it name the steering software? | Yes — the five foreign families in the **exact right order** (Spearman 0.800; 1/120 by luck) | Step 15 |
| Is it detecting the price, or just fitting a curve? | The price — price-following devices rise **18.7×** with a herd, price-independent ones **1.0×** | Step 15 |
| What are the limits? | It recovers 83 % of the fleet when the behaviour family matches, 64 % when it does not; the threshold is fitted on this data, not validated | Step 15 |
| **Which detector do we use?** | The **joint virtual battery**: it recovers **380.7 of 370** devices (+2.9 %) with **14.5 phantom** devices on a portfolio with no price-aware fleet. The plain NNLS virtual battery claims **177 phantom devices** and is not a detector at all | Step 16 |
| **Is accuracy a safe metric for the detector?** | No — the herd is a rare event. On the realistic late-arrival case the joint VB scores **96.9 % precision** and **100 % recall**, while its *accuracy* swings from 31.5 % (worse than never firing) to 99.4 % purely with the threshold. The NNLS detector's Youden J is **exactly 0** — it carries no information | Step 19 |
| **What happens when the herd is small?** | The minority class fails first: with 20 devices the joint VB's recall drops to **56.1 %**, and the fit over-claims the count by **11×**. The forgetting factor and the settings library recover most of the recall; the fit window should stay at 56 days | Steps 19, 20 |
| **Does taking one number per day lose the charging and discharging?** | Not for detection — the daily magnitude separates every price-aware herd from the placebo with no overlap. But it also fires on a **passive** herd (371 devices on a fixed clock), because a magnitude cannot tell a fleet from a price-driven one. The price-following spread gives a **50× gap** for a price-aware herd and correctly rejects the passive one | Step 21 |
| **Which TYPES of battery does it find, and how many?** | The right types. On a fleet whose software the library knows it recovers **381** devices against 370 that are really there; on a fleet with **unseen** software it still names the right families but recovers only **170** of 370 (46 %). And **the total is right while the split is wrong**: the threshold strategy is under-claimed by 60 devices while 82 phantom devices pile onto families that are not there — a bar chart per type shows what a single total hides | Step 23 |
| **On real households, is a PV battery different from a price-following one?** | **Yes, and it is measurable.** The StoreNet community (Dingle, Ireland, 2020) has 20 homes, each with a 3.3 kW / 10 kWh **sonnen** battery and a smart meter on a day/night tariff, 10 of them also with PV, with every minute of consumption, PV, **charge**, **discharge** and state of charge measured. The 10 homes **without** PV are charged **100 % from the grid** and put **47.5 %** of their charging into the day's cheapest quarter (chance = 25 %) against a price correlation of **−0.202**; the 10 **with** PV are only 63 % grid-charged and put 27.6 % in the cheapest quarter against **−0.067** | Step 24 |
| **Does price-aware charging exist in real meters at all?** | **Yes — and this is the first real positive evidence.** The Weave smart-meter data (every GB smart meter, LV-feeder level, half-hourly) covers 2024–2026: of **90,075** LV feeders, most put their import at chance in the day's cheapest hours, but a **thin tail** puts **40–56 %** there and pays up to **18 %** less than the day's mean price. The candidates import **8.3 kW at midday** and nothing at night, discharging into the evening peak; ordinary feeders are flat | Step 19 |
| **Can the model count the REAL batteries?** | **No, and the reason is measured.** On the StoreNet households the model claims **no fleet in either arm** (0.68 devices with the batteries, 0.88 with them removed; the truth is 20). Two causes: the normal forecast absorbs **95.1 %** of the batteries' grid effect (a battery that charges every night is inside the calendar's mean), and these batteries are **tariff-driven, not price-driven** — after removing the season the surviving signal's price correlation is **−0.076** (portfolio) and **−0.027** (the 10 grid-charged homes) | Steps 26, 27 |
| **Can the model find price-aware charging in real meters, and how accurately?** | **Yes — and this is the north star, measured.** On real GB meters (the Weave smart-meter data, Oct–Dec 2024, 65 residential portfolios), with the solar term **estimated from the meters** and the devices sized from the MCS register (6.9 kWh / 3.68 kW): **20 injected price-aware batteries → 19.0 found** on the price-aware family (recall **95.1 %**), **20 flat-rate batteries → 0.3 claimed** (the price-aware family: exactly 0), **10 EVs → 11.1** on the EV family, counted separately. The gate, with the threshold taken from the real portfolios alone, fires on **21/64** days of the portfolio with the fleet and on **0 of 4,160** scored days of the real ones — **precision 1.000, recall 0.328, F1 0.494**; one notch looser (the 99th percentile of the real portfolios) it fires on **64/64** days for **precision 0.604, recall 1.000, F1 0.753**. The operating point is a choice, and it is stated rather than tuned away. Caveat: the 2024 Weave data covers SSEN and NGED only, so the flat-rate baseline is simulated here and no real UK battery is labelled in these portfolios | Step 28 |
| **Does ANY real GB feeder follow the price?** | **No — and this is the strongest negative in the project.** Across the **120,209** Weave feeders with 60+ days of Oct–Dec 2024, the **300** with the largest price discount were tested on half-hourly meters against the market's own cheap window (its centroid travels **4.53 h** over the window, so there is real movement to follow): the **timing correlation** — does the charging block move with the market — is **−0.093** for the tail against **−0.050** for 299 random feeders, the tail's best is **+0.193**, and **0 of 300** reach the null's 99th percentile. The tail's **+12 %** discount comes entirely from *when* the chargers run (the night's cheapest hours), not from *following* the price: **GB 2024 household charging is tariff-driven, not price-aware.** Caveat: a Weave feeder aggregates ~40 meters, so one 3.68 kW battery is ~0.1 % of its load — this bounds what is *detectable* here, not what exists | Step 30 |
| **Can the model tell a PRICE-AWARE charger from a FLAT-RATE one?** | **Yes — that is the missing half of the north star, and the Weave data needed it.** The 2024 tail of GB night-charging feeders (40 of them, 15–75 kW blocks) does **not** follow the price: the charging block's centroid tracks the day's cheapest hours with a correlation of **−0.016** (the ten the detector fires on) and **−0.092** (the thirty it does not) — what separates them is dilution, not price-following. So a **flat-rate (night-tariff) family** was added to the library: a battery that charges in a **fixed clock window** (GB's Economy 7, 23:00–07:00) because the tariff says so, never because the price says so — and the two are easy to confuse in this market, because the night's cheapest hours and a fixed night window coincide on **67.9 %** of days. On the real meters the two classes now land on **separate families** — 20 price-aware batteries → **22.21** on the price-following curves and **0** on the flat-rate one; 20 flat-rate batteries → **7.13** on the flat-rate family and **5.67** on the price-following ones. The gate must be **split** accordingly: the overall signal rises on ordinary portfolios (3 → 8 of 600 above threshold) while the price-following one does not move | Step 29 |
| **Can the model find a car charging on a FIXED overnight schedule?** | **Yes — and it needs a different gate, because this family is collinear with the forecast calendar.** A fixed window sits inside the 288-slot calendar's span, so the fit can claim chargers the meters never showed: a threshold cannot separate that from a real one. The family is therefore gated on the **meters** — the night energy the portfolio shows must reach half the energy the claim implies, and the claim must be more than one device. The claim itself is fitted on the portfolio's load with its own ordinary load removed, or the unpenalised curve absorbs the calendar's regularisation bias and claims tens of devices on a portfolio with no charging at all (23.6 on the placebo arm, against 0.108 once the ordinary load is removed). Measured: it fires on **36 of 40** real Weave night chargers, with the claim agreeing with the meters to within a factor of about one, and on **21 of 600** ordinary portfolios (**3.50 %**) &mdash; less specific than the price-following gate's **0.50 %**, and reported as such. The gate applies to this family **alone**: the price-following families keep their own signal threshold, and the price-aware recovery (**19.0 of 20** batteries, **11.1 of 10** EVs) and the **3 of 600** false-alarm rate are unchanged | Step 29c |
| **How many homes does the method need?** | The normal forecast's fit improves monotonically with the portfolio: at **20 homes** R² **0.7197** and the residual is **38.3 %** of the load; at **1,238 homes** R² **0.9092** and the residual is **12.8 %**. The working point is the full German portfolio — 20 homes is 60× below it | Step 27 |
| **Which real dataset validates the north star?** | **Not one.** No public dataset has both scale and measured price-driven household batteries. The decision: **FeederBW** (1,238 real homes, the real price, the real PV) is the validation substrate, **StoreNet** (the only measured household battery channels) is the real-battery source and a real-data specificity control that **passes** — the model claims no price-aware fleet on 20 real homes with real batteries. The gap is stated, not papered over: `docs/DATASET_DECISION.md` | Steps 26, 27 |
| **What would a fleet of that size do to the price?** | Not our question, and the right tool exists: Fraunhofer ISE's [simulated spot market prices](https://www.energy-charts.info/charts/price_spot_market_simulated/chart.htm?l=en) re-clears the real DE-LU day-ahead auction with an additional BESS fleet (0.1–20 GW, block orders and cross-zonal exchange included). We answer the **inverse** question — the fleet given the meters. Their smallest fleet is 100 MW; our herd is **0.29 MW**, ~300× below, so our herd's errors land in the **reBAP**, not the day-ahead auction. Step 25 | Step 25 |
| **Can the model count the REAL batteries?** | **No — and the reason is measured.** Every battery here is PV-coupled, and 88 % of a PV-battery curve already lies inside the normal forecast's span, so its weight is not a device count: the same data moves from 0 to **53,588** devices for a 55-device herd when only the ridge penalty changes. The price-driven curves are identifiable (R² 0.31–0.53) and the 80-device price herd is recovered. **Scope: the detector identifies grid-charged, price-following fleets** | Step 22 |
| Can it tell a battery from a PV plant? | Yes — adding 510 kW of real PV growth moves its claim by **0.3 devices** | Step 17 |
| Does it still work in the 15-minute / post-MiSpeL era? | Yes, and better: with the real prices to Dec 2026, the separation is **perfect** (0 % false positives, 93–100 % true positives) — but the threshold must be re-fitted, because daily price volatility is 63.7 against 36.4 EUR/MWh | Step 18 |

## Key results

| Question | Answer | Where |
|---|---|---|
| Was there a price-following herd before the reform? | No measurable one in 1,238 real homes (2023–25) | Step 8 |
| What does ignoring a herd cost on real load? | +43 % forecast error with the streets' own batteries on price mode; ×4.3 with 30 % of homes | Study C |
| How much does the add-on recover? | 85–93 % of that extra error (joint hybrid B on real feeders); 79–84 % with the plain joint virtual battery | Study C |
| Does it invent a herd where there is none? | The joint virtual battery does not (0.0425 vs 0.0426 kW/home); **7 of 12 forecasters are worse than doing nothing** (up to +33 %), so boosted models must stay gated | Study C |
| Does it handle software it was not built for? | Original 3 curves: 7 %; behaviour library learning the settings: **68 %**, the method ceiling (bound 78 %) | Studies D, E |
| How fast does it adapt to a new herd? | Within 2–3 weeks; generic gradient boosting barely helps even after months | Study E |
| What is it worth? | ≈100 € less money **at stake** per steered battery per year at the real 2025–26 reBAP (exposure; signed euros are negative at today's reBAP) | Study F |
| Are the herd sizes realistic? | 3–7 % of homes: within 1–3 years for any supplier; 30 %: stress test | Step 12 |
| When does the herd move the price it settles against? | Nationally at 7,642 devices (all unplanned) or 15,283 (half); the study's own 80 and 371 devices are two orders of magnitude below that | Step 14 |

Recommended model: the supplier's normal regression extended by the **settings library**
(several representative fleets per software family), fitted jointly, refitted daily on meter data
up to D−2. Gradient boosting on top is optional and should only be switched on once a herd is
detected (gating).

## Where to read more

- **`docs/DATASET_DECISION.md`** — which real dataset validates the north star, what each
  candidate can and cannot do, and the decision (14 December 2026).
- [`outputs/first_estimate_findings.md`](outputs/first_estimate_findings.md): every result, Steps 1–15,
  with caveats; each number names the script that produced it.
- [`docs/STUDIES.md`](docs/STUDIES.md): the catalogue of studies and the Study E ledger.
- The detection work is Steps 15–18: `scripts/study_7_detection.py` (detection and
  differentiation), `study_8_detector_choice.py` (which detector to use),
  `study_9_pv_battery_confound.py` (batteries vs PV) and `study_10_recent_detection.py`
  (the 15-minute / post-MiSpeL era).
- [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md): which real datasets were considered, chosen, and why.

## Dashboard

**Live: [forecastingprice-reactivehouseholdfleets.streamlit.app](https://forecastingprice-reactivehouseholdfleets.streamlit.app/)**
— every study in one app, no install needed. It opens on the north star, and it is the
same artefact this README quotes.

An interactive Streamlit dashboard presents every study. It opens on the **north star** (finding
the hidden fleet from meter readings alone), then the overview, market context, the **five
panels** (the end-to-end case: detect → recover → price the reBAP exposure → scale the deviation
and the market feedback → the value of scheduling the fleet), Studies A–F, plausibility, methods
and limitations. It only reads the study outputs; it fits no model.
```bash
pip install -r requirements.txt -r requirements-dashboard.txt
python scripts/build_dashboard_data.py   # once, ~10-15 min: 15-minute series for the week charts
streamlit run dashboard/app.py
```
Code: `dashboard/app.py` (navigation), `dashboard/pages_content.py` (one function per page),
`dashboard/theme.py` (colours by role: grey = normal forecast, blue = virtual battery, orange =
generic ML, yellow = hybrid, aqua = oracle, violet = herd), `dashboard/data.py` (cached loaders).

The 15-minute series it draws are committed under `outputs/dashboard/` (2.5 MB), so the
dashboard runs with no data download. Rebuild them with
`python scripts/build_dashboard_data.py` if the underlying studies change; that step needs the
raw data, which is not in version control.

### Deploying it

Streamlit Community Cloud runs the app straight from this repository — there is no separate
deploy pipeline to write. In [share.streamlit.io](https://share.streamlit.io/), create an app
and point it at:

| Field | Value |
|---|---|
| Repository | `abhisakh/Forecasting_Price-Reactive_Household_Fleets` |
| Branch | `main` |
| Entry point | `dashboard/app.py` |
| Python version | `3.12` |

Streamlit Community Cloud installs from `requirements.txt` and `requirements-dashboard.txt`.
It uses only the **first** dependency file it finds, so `requirements.txt` must carry the
dashboard packages too if the app is deployed from the repository root — as it stands, the
dashboard's `streamlit` and `plotly` live in `requirements-dashboard.txt`, so use the
"Advanced settings" panel to add that file, or install both. The app reads no secrets, needs
no system packages, and needs no `packages.txt`.

The app is public to anyone with the URL, and it renders the same committed outputs the
README quotes — so the numbers a visitor sees are the numbers in the tables above.

### What is real and what is modelled

The dashboard mixes real measurements with one simulated layer, so **every page that shows
results opens with a panel saying which is which**: the household load, the prices, the imbalance
price and the supplier's own forecast are measured; the price-steered herd is modelled, because
until October 2026 no such herd existed and Step 8 confirms it on the real feeders (night slope
−8.2 ± 3.7 W per home). Its behaviour comes from documented control logic of real software, with
random settings per device; Study D re-runs everything with a herd the model has never seen.

Two labels carry this into the charts: the modelled herd is always named "modelled", and the
composite line is "Load + modelled herd", never "measured".

The dashboard is checked like the rest of the repo: `tests/test_dashboard_consistency.py` pins
every number it prints (KPI tiles and takeaways) to the artifact behind it, and
`tests/test_dashboard_pages.py` renders all sixteen pages and fails if one raises, renders nothing, or
loses its provenance panel. `tests/test_five_panels.py` pins the five-panel page's figures the
same way, panel by panel. `python scripts/check_dashboard_pages.py` runs the same check and
prints what each page produced.

## The studies
| Study | Question | Script | Output |
|---|---|---|---|
| Market context | How big is the exposure; when does a herd move reBAP; what drives the imbalance | `first_estimate.py`, `herding_feedback.py`, `before_after_mispel.py`, `step_sensitivity.py`, `imbalance_sources.py`, `solar_battery_trend.py`, `nrv_yearly_stats.py` | `outputs/*.csv` |
| A – battery only | Which forecaster finds a simulated herd? | `study_a_battery.py` | `outputs/study_a/` |
| B – simulated households | Does it survive household load, rooftop PV and noise? | `study_b_household.py` | `outputs/study_b/` |
| Real data check | Did real feeders follow the price in 2023–25? | `feederbw_select.py`, `feederbw_prepare.py`, `feeder_price_response.py` | `outputs/feederbw/` |
| C – real feeders | Real load + simulated price layer: cost of ignoring the herd, recovery, placebo | `study_c_real_feeders.py` | `outputs/study_c/` |
| D – foreign herd | A herd from evcc/EMHASS rules the model does not know; behaviour library; held-out families | `study_d_foreign_herd.py`, `study_d_library.py` | `outputs/study_d/` |
| E – improvements | One change at a time: settings, gating, day type, Kalman, combined; adaptation speed | `study_e_improvements.py --step <name>` | `outputs/study_e/` |
| F – euros | The improvement settled at the real 2025–26 reBAP | `study_f_euros.py` | `outputs/study_f/` |
| Threshold | At what herd size does the herd move the reBAP it settles against? | `study_6_rebap_threshold.py` | `outputs/study_6_rebap_threshold/` |
| Balancing group at fleet scale | What does an unplanned price-aware fleet of 300–400 devices cost a balancing group at the real reBAP, and what does scheduling it save? | `study_31_balancing_group.py` | `outputs/study_31_balancing_group/` |

All scripts run from the project folder (`python scripts/<name>.py`). Gradient boosting and the
hybrids need scikit-learn; the FeederBW conversion needs pyarrow (`pip install -r requirements.txt`).
`first_estimate.py` needs `--da data/raw/smard_day_ahead.csv --rebap data/raw/rebap.csv`
(or `--synthetic` to check the code without data). Superseded outputs are in `outputs/archive/`.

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
| `eurostudy.py` | Study F: real load shifted by 104 weeks onto the 2025–26 reBAP period; euros at historical reBAP, with a national herd, and as exposure |
| `realdata.py` | Loaders for FeederBW feeders, hourly prices, weather, BW holidays/day types |
| `models.py` | Forecasters that see only totals + public inputs: virtual-fleet-battery (rolling non-negative weights), ridge on price-rank features, gradient boosting (scikit-learn), and hybrids A (VB + boosting on the VB curves) and B (VB + boosting on curves + raw price/PV/time features) |
| `balancing.py` | reBAP spread as a function of the system imbalance, fitted separately for long and short grid (keeps the step at zero); counterfactual spread |
| `weave.py` | The Weave smart-meter data (GB, 2024): the settlement periods (Wh per half hour) on the quarter-hour grid, and the energy→power conversion to the pipeline's MW. The factor of two between an energy and a mean power is what every Weave device count depends on |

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
| `weave/` (monthly feeder parquet) | **Weave** (Centre for AI and Climate + CEIMIA), UK smart meters at LV-feeder level | Oct – Dec 2024 |

Downloaded via the SMARD chart-data JSON (filters 4169, 410, 411, 4067, 123, 1225, 3791, 4068, 125)
and the netztransparenz CSV export. Real household data: see `docs/DATA_SOURCES.md`. SMARD quarter-hour values are MWh per quarter-hour (×4 = MW).

### Data licences

Every licence below was read at the **publisher's own source** on 16 Dec 2026, not from a
summary. Full table and the clause-by-clause reasoning:
[`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md).

| Source | Licence | Attribution to use |
|---|---|---|
| SSEN Distribution — Smart Meter LV Feeder Usage | **CC BY 4.0** | SSEN Distribution, *Smart Meter LV Feeder Usage* |
| National Grid Electricity Distribution — Aggregated Smart Meter Data, LV Feeder | **NGED Shared Data Licence v1.0** | "Contains data provided by National Grid Electricity Distribution." |
| FeederBW (Zenodo 19550073) | **CC BY 4.0** | FeederBW, Zenodo record 19550073, plus the accompanying paper |
| StoreNet (Figshare 6829134) | **CC0** | no condition attaches; credit given anyway |
| EKZ / ETH Zurich (Zenodo 21398769) | **CC BY 4.0** | cite the Zenodo record |
| SMARD (Bundesnetzagentur) | **CC BY 4.0** | "Bundesnetzagentur \| SMARD.de" |
| netztransparenz (reBAP, NRV-Saldo) | published free under § 111g EnWG / Reg. (EU) 543/2013 | cite the platform and the four TSOs |
| Ember (European hourly wholesale price) | **CC-BY-4.0** | cite Ember as the data source |
| Fronius "Solar Charging" (HTW Berlin) | by request, no redistribution grant | **no derived output is published** — negative control only |
| Fraunhofer ISE / Energy-Charts | cited, never redistributed | no energy-charts data is committed |

The UK smart-meter data reaches this project through **Weave** (Centre for AI and Climate +
CEIMIA), whose *pipeline code* is MIT but whose *data* carry the source DNOs' terms — the SSEN
and NGED rows in the same file are under different licences. The raw downloads are not tracked;
only derived outputs are, and they carry the attribution duty of whichever DNO the row came from.

**The one non-open licence, stated plainly.** The NGED rows are licensed under a *controlled*
licence, not an open one. Its clause 3.4 permits sharing derived outputs that neither contain
nor allow the reconstruction of the underlying data; nothing here does. NGED-sourced rows are
material — 32 of the 64 scored control portfolios, 131 of the 282 detectors' feeders, 12 of the
40 known night-charging feeders and 178 of the 600 false-alarm groups. Its clause 3.5 limits
use to non-commercial purposes, which this capstone is. Its clause 4.5 forbids identifying any
individual from aggregated information; the published data is already aggregated at 5+ MPANs by
the DNO, the smallest portfolio committed here aggregates 16 meters, and no household, meter or
location column is present.

This is a reading of the licence, not legal advice. If the work is ever commercialised, that
reading needs a lawyer's confirmation and the non-commercial limit dealt with directly. If a
strictly-open-data variant is ever needed, the SSEN-only path is the one to take.

The Fronius dataset was obtained by request with no redistribution grant. It is the negative
control, described in prose only — no derived output from it is published. Verified by filename
and by content grep.

## How to run it

Python 3.12. The core library needs only the packages in `requirements.txt`.

```bash
pip install -r requirements.txt
python -m pytest -q          # the full suite
```

The raw market and household data are not in version control (`data/raw/`, `data/external/`).
`docs/DATA_SOURCES.md` lists every dataset, its licence, and how to fetch it; the scripts named
in the data section do the downloading. The committed `outputs/` files are the evidence behind
every number quoted in this README, so the results can be read without running anything.

## Tests
`python -m pytest tests`: clock-change days, German number parsing, settlement sign, battery
limits, per-device full cycling, energy balance and losses, the reBAP step at zero, non-negative
weight fitting, missing-day detection, recovery of a known herd, and **no look-ahead** in every
forecaster, in Study C's normal and joint models and in the behaviour libraries (removing later
data must not change earlier forecasts). Tests needing scikit-learn are skipped without it.

## Version control
Git repository (commits on the Mac; the shared workspace cannot delete git lock files).
`outputs/` is tracked on purpose, as the evidence behind every number; `data/raw/` is not
(re-download with the steps in the data section and `docs/DATA_SOURCES.md`).

## Main limitations

- **The market side is not ours.** We infer a fleet from meters; the price effect of a fleet of a
  given size is Fraunhofer ISE's
  [simulated spot market prices](https://www.energy-charts.info/charts/price_spot_market_simulated/chart.htm?l=en),
  which re-clears the real day-ahead auction including block orders and cross-zonal exchange. Our
  herd (0.29 MW) is ~300× below their smallest fleet (0.1 GW), so the market that matters for a
  distributed fleet is the reBAP, where Step 14 works.
- **The reaction of the fleet to the price is not modelled in the market side.** Fraunhofer ISE hold
  the other bids fixed, so a price-aware fleet's response to the new price profile is excluded; that
  reaction is what our gated hybrid does.
- **The herd is simulated.** No price-steered herd exists in public data yet (Step 8); household
  load, solar, noise and existing batteries are real (Studies C–F), the price-steered layer is not.
- **Home advantage.** The model's behaviour library and the simulated herd come from the same
  author; Study D's foreign herd and held-out families measure how much this matters (a lot for
  the original three curves, much less for the settings library).
- **Hourly prices in 2023–25** make the herd in Studies C–E blockier than in today's 15-minute
  market; Study F uses the real 15-minute prices of 2025–26 on shifted real load.
- **Euros.** Signed euros at historical reBAP can favour a worse forecast by luck of sign; the
  "exposure" and the national-herd counterfactual are the robust comparisons. The counterfactual
  rests on the historical relation between imbalance and reBAP and on assumed herd sizes.
- **Normal forecast** uses the actual temperature of the day (a perfect temperature forecast);
  with yesterday's temperature its error is 12 % higher (Step 9).
