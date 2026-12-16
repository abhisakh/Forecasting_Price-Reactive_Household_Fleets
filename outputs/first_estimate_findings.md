# Findings so far (revised 9 Dec 2026)

Every number below is printed by the script named next to it. Unless stated otherwise:
market data 1 Oct 2025 – 31 Oct 2026; settlement over the **366 days from 31 Oct 2025**
(the first 30 days are a warm-up for the history-based baselines); values are EUR per
battery per year, positive = cost to the supplier.

**Data attribution.** The UK smart-meter data here is derived from the aggregated LV-feeder
smart-meter data published by **SSEN Distribution** (CC BY 4.0) and by **National Grid
Electricity Distribution** (NGED Shared Data Licence v1.0), redistributed by Weave (Centre for
AI and Climate + CEIMIA). Contains data provided by National Grid Electricity Distribution.
The licences, and what each requires, are tabulated in
[`../docs/DATA_SOURCES.md`](../docs/DATA_SOURCES.md).

## Why this project exists: the 1 October 2026 rule change

**The trigger.** The Bundesnetzagentur decided the **MiSpeL-Festlegung** (Festlegung zur
Marktintegration von Speichern und Ladepunkten, Az. 618-25-02) on **1 October 2026**. With the
new *Abgrenzungsoption* and *Pauschaloption*, a home battery or a bidirectional charge point may
use grid power and solar power together and may actively follow market signals, without losing
its EEG support. Before this decision the strict separation of "green" and "grid" power (the
*Ausschließlichkeitsoption*) kept household storage out of the market. Two consequences follow
at once: the population of **price-responsive devices behind a meter starts to grow**, and each
device's behaviour becomes a **software decision on the public price** rather than a fixed
night-tariff pattern.

**The regulator flagged the risk in the decision itself.** The MiSpeL tenor records that
price-driven synchronisation effects can intensify network congestion. The simulation literature
had predicted exactly this, and two 2026 papers bracket it:

- **Fraunhofer ISE** (Gandhi, *Simulated Day-Ahead Prices with Additional Battery Storage*,
  methodology v1.0, 24 September 2026) models how additional storage arbitrages the day-ahead
  market and changes the prices themselves. For Jan 2025 - May 2026 it finds the largest
  additional benefit at about **20 GW with 4 h**.
- **Hirth** (Hertie School / Neon, *The Overlooked Price Feedback: why simulations overstate
  distribution grid peaks from home batteries under real time pricing*, arXiv:2609.35111, v1
  28 September 2026) shows that simulations treating wholesale prices as exogenous **overstate**
  the effect: with exogenous prices a half-adoption fleet raises the coincident import peak by
  **83 %** against the no-battery benchmark, while the same fleet with endogenous prices
  **reduces** the peak by **6 %**.

**Why the exposure is financial.** A supplier pays the imbalance price (reBAP) on every
quarter-hour its forecast is wrong, and the exposed volume rises sharply once the devices trade
both ways. Measured in this repo (`before_after_mispel.py`): a **one-way** battery moves
**1.44 MWh/yr** against the grid, a **two-way** battery **6.66 MWh/yr** — the same device,
more than four times the exposed volume (`outputs/before_after_mispel.csv`).

**Why this needs a behaviour model rather than a bigger load model.** A standard forecast is
fitted to the supplier's own load history and is blind to devices it cannot see. But a
price-following battery is not noise: it is a known control behaviour on a known public price,
and different home-battery software follows different operating principles. Modelling the
**behaviour** — a library of documented control patterns whose counts and settings are
estimated from meter data alone (Steps 15, 23) — gives the supplier what a load model cannot:
how many price-responsive devices sit behind each meter and which kind each one is, which is
what makes the bidirectional charge flows, and therefore the reBAP position, forecastable.

**And the market feedback is part of the problem.** Because the fleet moves the price it settles
against, a fleet-aware forecast does not monotonically beat a price-blind one. This repo measures
that directly: at 10k devices the blind forecast is the **cheaper** of the two, because the
herd's own deviation moves reBAP against everyone (`outputs/herding_feedback.csv`) — Hirth's
point, inside this project's own numbers. Step 14 answers at what fleet size the herd starts to
move the price it settles against.

## Corrections in this revision
1. **Battery energy balance.** The first simulator drew the number of charging and selling
   quarter-hours independently, so 43 % of devices planned to sell more than they could charge
   and the fleet drained (mean charge 50 % -> 4 % over the year). Now N (charge) and M (sell)
   follow from each battery's size, power and losses, plus the same small slack: one
   energy-neutral cycle per day (daily peak charge 98 % on average, no drift; 9.6 kWh in,
   8.7 kWh out per day). Tests: `test_every_device_cycles_fully` checks each device, not the
   fleet average (10th percentile of the per-device typical daily peak must exceed 0.9; the old
   rule gives 0.69 on synthetic and 0.71 on real prices, the new one 1.00), and
   `test_fleet_is_energy_neutral` checks the aggregate in/out ratio (which the old rule also passed).
2. **reBAP step at zero.** The data show a step of about 30 EUR/MWh where the grid flips from
   long to short (−20 just below zero, +10 just above). The first curve interpolated across it
   (value at zero −4.5). The curve is now fitted separately for long and short grid, so the step
   is kept. Test: `test_spread_curve_keeps_step_at_zero`.
3. **Unsourced numbers.** The weighted trend slope is now computed and printed by
   `solar_battery_trend.py`. The earlier "−31 to −43" range mixed two periods (−31 = all 396 days
   without warm-up, −43 = 366 days); only the 366-day number is used now.
4. **Baseline choice.** Results are now reported against four simple baselines. The sign of the
   net settlement at historical reBAP depends on which one is used, so it is not a robust result.

## Step 1 – Imbalance at historical reBAP (`first_estimate.py`)
| Baseline (fleet part only) | Error MAE, kW per battery | Imbalance MWh/yr | Net settlement |
|---|---|---|---|
| Blind (ignores batteries) | 0.76 | 6.7 | −48.6 |
| 28-day average profile | 0.72 | 6.4 | −33.2 |
| Same time 2 days earlier (realistic persistence) | 0.71 | 6.2 | −32.6 |
| Same time yesterday (optimistic: not complete at bid time) | 0.71 | 6.2 | **+5.7** |
| Oracle (perfect price-aware) | 0 | 0 | 0 |

- Simple baselines hardly beat blind (MAE −5 to −7 %): the fleet's timing follows each day's
  price shape, which history-based forecasts cannot see.
- The **net** settlement at historical reBAP is a small number whose **sign depends on the
  baseline** (−49 to +6). Robust results are the **volume** (about 6–7 MWh per battery per year
  unplanned) and the poor accuracy of history-based baselines, not the sign.

## Step 2 – Fleet feedback on the system imbalance and reBAP (`herding_feedback.py`)
Curve: reBAP − day-ahead vs NRV-Saldo, fitted separately for long and short grid; beyond the
observed ±2.6 GW extended linearly (about +0.12–0.13 EUR/MWh per MW).

| Steered batteries in DE | Unplanned | Blind | 28-day average | 2-day persistence |
|---|---|---|---|---|
| 0 | – | −48.6 | −33.2 | −32.6 |
| 25,000 | 100 % | +27.1 | +4.0 | +0.3 |
| 50,000 | 50 % | +27.1 | +4.0 | +0.3 |
| 100,000 | 100 % / 50 % | +249 / +101 | +110 / +40 | +92 / +31 |
| 500,000 | 100 % / 50 % | +1,652 / +744 | +786 / +349 | +679 / +300 |

Break-even: about 25,000 fully unplanned (or 50,000 half-unplanned) batteries for the
history-based baselines. Results above about 0.5 million batteries rely on the linear
extension and on one strategy for all devices; treat them as upper bounds.

## Step 3 – Sources of the imbalance, before vs after MiSpeL
`imbalance_sources.py` (1 Oct 2025 – 30 Sep 2026): day-ahead load, solar and wind forecast
errors explain 4.4 % of NRV-Saldo variance (load 2.6, solar 1.8, wind ~0.1); a one-way battery
fleet of 100k–300k with half unplanned would add 0.4–3.8 %; 95 % is not explained with public
data (most day-ahead errors are traded away intraday).

`before_after_mispel.py` (50 % unplanned):
| Steered batteries | Before (one-way), blind / 2-day | After (two-way), blind / 2-day |
|---|---|---|
| 0 | −2.7 / −0.6 | −48.6 / −32.6 |
| 100,000 | +13.0 / +9.9 | +101.0 / +31.4 |
| 250,000 | +37.4 / +26.5 | +323.9 / +122.9 |
| 500,000 | +81.4 / +57.0 | +743.7 / +300.2 |
Grid exchange per battery: 1.4 MWh/yr before, 6.7 MWh/yr after.

## Step 4 – Solar-battery fingerprint 2019–2026 (`solar_battery_trend.py`)
Evening cloudy-minus-sunny gap per year: −45 to +88 MW, most intervals include zero.
Weighted trend vs home-battery capacity: +1.6 MW per GWh, 95 % CI ± 3.7 (summer only:
+1.7 ± 7.0). No detectable fingerprint. Software timeline: Tibber DE May 2020; Heartbeat AI
Apr 2022 (optimising from 2023, intraday Nov 2024); §41a dynamic tariffs Jan 2025; MiSpeL Oct 2026.

## Step 5 – Trend of the imbalance itself (`nrv_yearly_stats.py` -> `nrv_yearly_stats.csv`)
Size flat since 2020 (std 444–473 MW; 574 in 2019; quarter-hours beyond ±1 GW 7.6 % in 2019,
3.4–4.4 % since). Midday (10:00–16:59) changed from short (+34 to +61 MW, 2019–21) to long
(−30 / −27 MW in 2025 / 2026); evenings (17:00–20:59) stay short (+91 MW in 2026). A two-way
fleet charges at midday and sells in the evening, i.e. against today's pattern, which is why it
gains at historical reBAP while small and overshoots once large.

## Step 6 – Forecaster comparison on a mixed fleet (`compare_forecasters.py`, revised 10 Dec 2026)
Fleet: 1,000 homes with batteries, 30 % cheapest-N, 20 % threshold, 20 % staggered VPP, 30 %
solar self-consumption. Truth uses actual PV; forecasters see only totals up to D-2, day-D prices
and the day-ahead PV forecast. 366 scored days. Revised after review: solar now yields 1,000
kWh/kWp/yr (was 0.73 x that), house load has a household shape (evening peak, peak/trough 8.3),
and the ridge features no longer use a whole-series maximum (look-ahead, 4th-decimal effect).

| Forecast (MAE, kW per home) | Study A: batteries only | Study B: household + PV + noise |
|---|---|---|
| Blind (normal forecast only) | 0.65 | 0.67 |
| 28-day average | 0.41 | 0.42 |
| 2-day persistence | 0.46 | 0.48 |
| Ridge on price features | 0.27 | 0.28 |
| Gradient boosting on price features (run on the Mac) | 0.18 | 0.22 |
| **Virtual battery (v0)** | **0.12** | **0.15** |
| Oracle (batteries known) | 0 | 0.08 (PV forecast error + noise remain) |

Share of the reducible error removed, (blind − model) / (blind − oracle): virtual battery 82 % (A) /
87 % (B), gradient boosting 72 % / 77 %, ridge 59 % / 66 %, 28-day average 37 % / 41 %.
RMSE: virtual battery 0.19 / 0.23, gradient boosting 0.34 / 0.36 kW.

**Study B's floor is set by the PV forecast, not by the batteries.** Decomposing Study B's blind
error: battery effect 0.65 kW per home, PV forecast error 0.07, meter noise 0.01. No battery model
can remove the PV part, so Study B's oracle sits at 0.08 and its "% vs blind" figures compress
towards the blind baseline for reasons unrelated to the battery forecasters. Study A is the cleaner
comparison of the forecasters themselves; Study B shows the result survives realistic meter data.

- Learned weights roughly recover the hidden mix in both studies (A: 279/150/239/275,
  B: 281/147/238/275 vs true 300/200/200/300).
- Home advantage: with one behaviour removed from the model, MAE rises to 0.18–0.27 (A) and
  0.21–0.29 (B). Missing a minor behaviour still roughly ties gradient boosting (0.18 / 0.22);
  missing the dominant cheapest-N behaviour is clearly worse. A hybrid (virtual battery + boosting on the rest) is the next model.
- Study A treats the self-consumption homes' battery effect as a difference to the same home
  without a battery, while the other strategies are absolute grid power; this is coherent only
  because Study A assumes the supplier forecasts those homes' load and PV perfectly. Study B
  removes that assumption.
- Self-consumption batteries exchange 3.7 MWh/yr with the grid (both directions), about half of
  the price-driven strategies (6.7–6.9).
- Settlement numbers at this level are small and noisy; accuracy is the cleaner comparison.

## Step 7 – Hybrid models (`study_a_battery.py`, `study_b_household.py`, run on the Mac, 10 Dec 2026)
Virtual battery first, then gradient boosting learns its remaining error. Hybrid A sees only the
four virtual-battery curves and the VB forecast; hybrid B also sees the raw price/PV/time features.

| MAE kW per home (reducible error removed) | Study A | Study B |
|---|---|---|
| Gradient boosting alone | 0.184 (72 %) | 0.216 (77 %) |
| Virtual battery | 0.118 (82 %) | 0.154 (87 %) |
| Hybrid A: curves only | 0.131 (80 %) | 0.162 (86 %) |
| **Hybrid B: curves + raw features** | **0.095 (86 %)** | **0.132 (91 %)** |

RMSE: hybrid B 0.144 / 0.200 vs virtual battery 0.193 / 0.234 and gradient boosting 0.338 / 0.362.

Held-out behaviour (one virtual battery removed), MAE kW per home, Study A / Study B:

| Missing | Virtual battery | Hybrid A | Hybrid B |
|---|---|---|---|
| cheapest-N | 0.268 / 0.294 | 0.257 / 0.276 | **0.120 / 0.157** |
| threshold | 0.196 / 0.220 | 0.228 / 0.241 | **0.130 / 0.165** |
| staggered | 0.176 / 0.207 | 0.199 / 0.219 | **0.116 / 0.152** |
| self-consumption | 0.186 / 0.213 | 0.215 / 0.249 | **0.142 / 0.174** |

- **Hybrid B is the best model in every setting**, 20 % below the virtual battery and about half
  of gradient boosting's error. With any behaviour missing it still beats gradient boosting alone
  (0.184 / 0.216) and, with cheapest-N missing, nearly matches the full virtual battery. The
  held-out weakness of the structured model is removed.
- **Hybrid A (curves only) does not help**: slightly worse than the virtual battery alone, and
  worse in three of four held-out cases. After the virtual battery has used the curves, what is
  left is mostly behaviour the curves cannot describe; giving gradient boosting the same curves
  lets it refit noise. The raw price and time features are what carry information about
  behaviour outside the curve family. So the hypothesis "the curves alone are enough" is not
  supported; curves + raw features are needed.
- **Euro columns do not follow accuracy at historical reBAP.** In Study B the blind forecast has
  the lowest settlement cost (+11.1 EUR per home per year) and the oracle one of the highest
  (+15.7): with today's reBAP, being wrong about a price-following fleet can pay (Step 1), so
  better accuracy can cost money in that column. The forward-looking herd column (100,000
  batteries, 50 % unplanned) behaves as expected for the main point: blind is by far the worst
  (+61.7 in B, +46.3 in A), and all good forecasters cut it to +12–17 (B) or about 0 (A). The
  remaining differences between good forecasters are small, and in Study B partly below the
  oracle because PV forecast errors and noise are settled too. Accuracy remains the primary
  comparison; euros are context.

## Step 8 – Real feeders: was there a price response in 2023–25? (`feeder_price_response.py`, 10 Dec 2026)
Data: 26 residential FeederBW feeders (1,238 homes, Netze BW), hourly load per home, hourly
DE-LU day-ahead price, ICON-D2 weather per feeder. Per feeder, load is explained by the normal
routine (hour × day type × season), radiation × hour (own PV and self-consumption batteries),
heating degrees, and two price terms: the price relative to that day's mean (b_dp, W per home
per 100 EUR/MWh) and a negative-price flag (b_neg, W per home). A price-aware fleet gives
b_dp < 0 and b_neg > 0. Standard errors clustered by day. Results:
`outputs/feederbw/price_response_per_feeder.csv`, `price_response_summary.txt`.

| Hours | Group | b_dp | b_neg |
|---|---|---|---|
| all | battery-heavy (13 feeders) | +15.7 ± 2.4 | −28.2 ± 4.5 |
| all | battery-light (13 feeders) | +3.2 ± 0.8 | −5.8 ± 1.5 |
| all, flexible PV control | battery-heavy | +11.4 ± 2.2 | −32.4 ± 4.3 |
| night 22–06 (no PV) | battery-heavy | **−8.2 ± 3.7** | – |
| night 22–06 (no PV) | battery-light | −1.3 ± 1.7 | – |

- **Daytime: the wrong sign, caused by solar, not behaviour.** Feeders draw *less* at low and
  negative prices. Low prices come on sunny days, and the radiation from the weather model does
  not capture each feeder's PV fully, so leftover PV shows up as a "price effect". The effect
  grows with PV per home (+8.5 ± 3.3 per kW PV/home) as much as with batteries, and survives a
  more flexible PV term. Daytime hours therefore cannot show price response in this data.
- **Night (no PV): a weak hint in the right direction.** Battery-heavy feeders draw slightly
  more in the cheaper night hours (−8.2 ± 3.7, about two standard errors); battery-light
  feeders show nothing. Across feeders the night effect grows with battery kW per home
  (−6.7 ± 4.5) and EV kW per home (−6.4 ± 3.9), each about 1.5 standard errors; the two cannot
  be separated because the same streets have both.
- **Size: tiny.** A typical night spread of about 30 EUR/MWh moves battery-heavy feeders by
  roughly 2–3 W per home, around 0.3 % of their battery power. No growth from year 1 to year 2
  as batteries were added (−0.3 ± 11.4).
- **Conclusion.** In 2023–25 there is no measurable price-steered herd in these feeders, at
  most a faint night-time trace (EVs or a few dynamic-tariff batteries). This matches the
  regulatory picture (PV batteries could not take grid power without losing EEG support until
  the 2025 reform) and supports simulating the post-MiSpeL herd.
- **Lesson for the forecasters.** In real data low prices and sunshine come together. A model
  that learns "price response" without an accurate PV term will mistake PV errors for battery
  behaviour. Study C must give the virtual battery and the hybrids a proper PV/weather input,
  and check that their learned battery weights stay near zero on the real feeders alone.

## Step 9 – Study C: real feeders + simulated price layer (`study_c_real_feeders.py`, Mac run 10 Dec 2026)
Real household load, rooftop PV, noise and self-consumption batteries of 26 FeederBW feeders
(1,238 homes, Apr 2023 – Mar 2025). Only the price-steered layer is simulated, driven by the real
hourly prices of the same days (two-way, cheapest-n / threshold / staggered, 95 % one-way
efficiency; no simulated self-consumption, as the real one is in the data). The supplier's
normal forecast is learned from the meters (quarter-hour × day type, national day-ahead PV
forecast × hour, heating degrees; 56 days up to D−2; no prices). Full results:
`outputs/study_c/results.csv` (13 forecasters × 4 stages).

**Gaps.** 1.24 % of feeder quarter-hour *cells* are missing (22,710); because any of 26 feeders
can be missing, only 80.1 % of *portfolio* quarter-hours have all 26 present (both numbers are
right, different denominators). Since the review of 10 Dec, gaps are filled from the feeder's own
past only: 98.6 % from the same weekday 1–9 weeks earlier, 1.4 % from the median of its earlier
values at that time of day, none from later data. (The first version used a whole-series median
for 24.5 % of filled cells, i.e. later data; the baseline MAE is unchanged at 0.0426.)

MAE in kW per home; "removed" = share of the normal forecast's herd cost won back (herd cost =
MAE with herd − MAE without herd, same forecaster):

| Forecaster | Real only | + 80 (existing kW) | removed | + 44 avg. (headroom) | removed | + 371 (30 % of homes) | removed |
|---|---|---|---|---|---|---|---|
| normal forecast (no prices) | 0.0426 | 0.0611 | 0 % | 0.0516 | 0 % | 0.1835 | 0 % |
| residual: ridge price features | 0.0394 | 0.0509 | 38 % | 0.0443 | 44 % | 0.1402 | 28 % |
| residual: gradient boosting | 0.0458 | 0.0552 | 49 % | 0.0500 | 53 % | 0.1342 | 37 % |
| residual: virtual battery | 0.0426 | 0.0560 | 27 % | 0.0483 | 36 % | 0.1529 | 22 % |
| residual: hybrid A (curves only) | **0.0565** | 0.0659 | 49 % | 0.0578 | 85 % | 0.1932 | 3 % |
| residual: hybrid B | **0.0490** | 0.0560 | 62 % | 0.0505 | 83 % | 0.1425 | 34 % |
| joint: normal + ridge price features | 0.0434 | 0.0520 | 54 % | 0.0471 | 59 % | 0.1241 | 43 % |
| normal + GBM on raw price features | 0.0458 | 0.0553 | 49 % | 0.0500 | 54 % | 0.1343 | 37 % |
| joint: normal + virtual battery | 0.0425 | 0.0454 | 84 % | 0.0439 | 84 % | 0.0725 | 79 % |
| **joint VB + GBM (hybrid B)** | 0.0441 | 0.0460 | **90 %** | 0.0448 | 93 % | **0.0651** | **85 %** |
| oracle (herd known) | 0.0426 | 0.0426 | 100 % | 0.0426 | 100 % | 0.0426 | 100 % |

- **Cost of ignoring the herd on real load:** the normal forecast's error rises by 43 % with the
  streets' own batteries on price mode, by 21 % with seasonal headroom, and more than fourfold
  with 30 % of homes.
- **Best model:** joint hybrid B (the supplier's regression extended by the virtual-battery
  curves, then gradient boosting on its remaining error) removes 85–93 % of the herd cost and
  has the lowest error with the large herd (0.0651). With the small herds the plain joint virtual
  battery is equally good in MAE (0.0454 vs 0.0460) and simpler.
- **Placebo (real feeders, no herd) – mixed result.** The joint virtual battery learns 1.7
  batteries (truth: none) and does not worsen the forecast (0.0425 vs 0.0426). But **7 of the 12
  non-oracle forecasters are worse than the plain normal forecast** when there is no herd:
  residual hybrid A +0.0139 (33 % worse than doing nothing), residual hybrid B +0.0064,
  residual persistence +0.0061, normal + GBM +0.0032, residual GBM +0.0032, joint hybrid B
  +0.0015, joint ridge +0.0008. Flexible models fit noise when there is nothing to find. A
  supplier deploying any boosted model before a herd exists pays for it; the non-negative
  virtual-battery curves are the only price model that stays harmless.
  Practical consequence: switch on the boosting stage only once the virtual battery detects a
  herd (learned weights clearly above zero).
- **Design lesson:** a normal forecast learned from meters that contain the herd absorbs the
  herd's average daily shape. Price models fitted afterwards on its residual recover far less:
  the residual models span 1.5–62 % on the existing herd, 0.8–85 % on the headroom herd and
  1.7–37 % with 30 % of homes (residual hybrid A collapses to 3 % there). Extending the
  supplier's regression and fitting in one go recovers 84 %, 84 % and 79 % (joint virtual
  battery) or 90 %, 93 % and 85 % (joint hybrid B). That is also the natural product form.
- **Learned herd: 83 % in every scenario** (66.6 of 80, 36.7 of 44, 307.9 of 371). The constant
  ratio is a calibration property of the shared behaviour family (the representative 10 kWh /
  5 kW battery vs the simulated 8–12 kWh / 4–6 kW devices), not evidence of generality; the
  learned *count* is a scale, not a census. The held-out test is the partial answer: with one
  behaviour missing from the curves, joint VB reaches 0.085–0.120 and joint hybrid B
  0.072–0.083 (vs 0.065 with all curves and 0.184 for the normal forecast).
- **Temperature (optimistic baseline):** the normal forecast uses the actual temperature of day D,
  i.e. a perfect temperature forecast. With yesterday's temperature instead, its error is 0.0476
  instead of 0.0426 (+11.8 %). A real day-ahead temperature forecast lies between the two, so
  0.043 is the optimistic end; herd costs are differences and largely cancel.
- **Energy check:** the layer is not lossless: 80 batteries import 536 MWh and export 484 MWh over
  two years (0.903 = 0.95²); a test enforces this.
- **§ 14a EnWG dimming not modelled:** dimming applies only during actual local congestion (events
  not in the data) and never below 4.2 kW per device, so with 4–6 kW batteries it would trim at
  most a third of a few devices' charging in rare hours. Module 3 time-variable grid fees
  (cheap windows shared by all devices) are the more relevant later extension.
- Caveats: hourly prices (2023–25) make the herd blockier than today's 15-min market; the herd
  is simulated with the same behaviour family the virtual battery uses (home advantage remains for
  the herd, not for the load); no euros (reBAP on file from Oct 2025 only). Run time: 15+ minutes
  (`--quick` skips the held-out test).

## Step 10 – Study D: a herd from control logic the model does not know (Mac run, 10 Dec 2026)
Same real feeders as Study C, but the herd follows documented rules of real home-energy software
that are NOT among the original virtual-battery curves (`fleetcast/foreign.py`): evcc home-battery
grid charging below an absolute price limit with discharge following the house load, an
EMHASS-style daily optimiser (buy early, cover the evening load if it pays after losses and wear),
and evcc car charging plans (cheapest slots before departure, one block before departure, price
limit + top-up). Every device has its own random settings. Cars plugged in on evening D plan with
the real prices of morning D+1 (they know them; published 12:45 on D). Results:
`outputs/study_d/results.csv` (Part 1), `library_results.csv` (Part 2).

**Part 1 – the original three curves (`study_d_foreign_herd.py`).** MAE kW per home (stage 1,
no herd = 0.0426). Herd cost = MAE − 0.0426 for the same forecaster.

| Forecaster | 80 foreign batteries: MAE | herd cost | 371 devices incl. 148 cars: MAE | herd cost | removed |
|---|---|---|---|---|---|
| normal forecast (no prices) | 0.0447 | 0.0021 | 0.0695 | 0.0269 | 0 % |
| residual: average (28 d) | 0.0414 | 0.0021 | 0.0681 | 0.0288 | −7 % |
| residual: persistence (2 d) | 0.0519 | 0.0032 | 0.0890 | 0.0403 | −50 % |
| residual: ridge price features | 0.0411 | 0.0017 | 0.0655 | 0.0261 | 3 % |
| residual: virtual battery | 0.0446 | 0.0020 | 0.0694 | 0.0268 | 0 % |
| residual: gradient boosting | 0.0466 | 0.0008 | 0.0661 | 0.0203 | 25 % |
| residual: hybrid A | 0.0500 | −0.0065 | 0.0752 | 0.0187 | 30 % |
| residual: hybrid B | 0.0482 | −0.0008 | 0.0713 | 0.0223 | 17 % |
| joint: normal + virtual battery | 0.0443 | 0.0018 | 0.0675 | 0.0250 | 7 % |
| joint: normal + ridge price features | 0.0448 | 0.0014 | 0.0665 | 0.0231 | 14 % |
| joint VB + GBM (hybrid B) | 0.0450 | 0.0009 | **0.0631** | 0.0190 | **30 %** |
| normal + GBM on raw price features | 0.0466 | 0.0008 | 0.0661 | 0.0203 | 24 % |
| oracle | 0.0426 | 0 | 0.0426 | 0 | 100 % |

- **The home advantage was real.** With foreign rules the original virtual battery removes 7 % of
  the herd cost instead of 79–90 % in Study C; the best model (joint hybrid B) 30 %.
- **The 80-battery column gets no percentages on purpose.** The foreign batteries alone are a tiny
  herd (cost 0.0021 kW per home, 5 % of the baseline error: with hourly prices and no export their
  rules rarely trigger), so "share removed" divides by almost zero and jumps around (the CSV shows
  e.g. 416 % for residual hybrid A, whose herd cost is negative only because its stage-1 error was
  already high). Compare MAE there, not percentages: no model is clearly better than the normal
  forecast. The cars dominate the mixed herd (+63 % error for the normal forecast).

**Part 2 – an extended behaviour library, fairly tested (`study_d_library.py`).**
`fleetcast/library.py` adds the documented families. The main library holds **representative
fleets** (per family the average of 60 simulated devices; 8 curves) built with the library's OWN
assumed setting ranges, deliberately different from the herd's (battery limits 30–90 vs 40–110
EUR/MWh, cars 17–21 h / 6–8 h vs 16.5–20.5 / 5.5–8.5, all 11 kW vs a 3.7/7.4/11 kW mix, 10 vs
8 kWh per night, plugged in 80 vs 70 % of nights). It knows the families, not the settings.
Library curves use only information available when day D is forecast (a test enforces it): the
evening part of a car's night uses this morning's prices as a stand-in for the unknown next
morning; the morning part of D uses the real plan of the night before.

All on the 371-device foreign herd unless noted; removed = share of the normal forecast's herd
cost (0.0695 − 0.0426):

| Test | MAE | removed |
|---|---|---|
| original 3 curves (joint VB) | 0.0675 | 8 % |
| library: one default device per family (10 curves) | 0.0588 | 40 % |
| library: settings grid (19 curves) | 0.0582 | 42 % |
| **library: representative fleets, own settings (joint VB)** | **0.0536** | **59 %** |
| same + GBM on the remainder (hybrid B) | 0.0530 | 61 % |
| ceiling of the method: fleets with the herd's TRUE settings | 0.0512 | 68 % |
| predictability bound: no-herd forecast + average of 6 other herds (true families, settings and sizes, causal) | 0.0486 | 78 % |
| held out: evcc batteries missing | 0.0572 | 46 % |
| held out: optimiser missing | 0.0546 | 55 % |
| held out: car "cheapest" plans missing | 0.0599 | 36 % |
| held out: car "continuous" plans missing | 0.0536 | 59 % |
| held out: car "limit" plans missing | 0.0544 | 56 % |
| own herd (Study C, 30 %): 3 curves / library / library + GBM | 0.0725 / 0.0719 / 0.0648 | 79 / 79 / 84 % |
| placebo (real feeders, no herd; 0.0426 without model): 3 curves / library / library + GBM | 0.0425 / 0.0427 / 0.0442 | – |

- **Knowing the families recovers most of what the method can get:** 59 % against a method
  ceiling of 68 % (right settings). The 9-point gap is the cost of guessing the settings.
- **Two different ceilings, both reproducible** (`--only ceiling_true_ranges`,
  `--only bound_expected_herd`): 68 % is the best this method can do with fitted weights; 78 % is
  how predictable the herd is at all the day before if families, settings AND device counts were
  known exactly. The remaining 22 % depends on tonight's random plug-ins and energy needs.
  (Correction: an earlier version of this step called 78 % "the ceiling" from an uncommitted
  calculation, and reported 43 % / 46 % for the single-device designs from before the look-ahead
  fixes; the reproducible values are 68 %, 40 % and 42 %.)
- **Fleets, not single devices:** real fleets are smooth averages over many settings; spiky
  single-device curves reach 40–42 %.
- **Missing software hurts in proportion to its share:** without the car "cheapest" family the
  library drops to 36 %, without evcc batteries to 46 %; small families barely matter.
- **Placebo:** the library leaves the error unchanged (0.0427; it assigns about 14 "continuous
  car" devices, a fixed clock pattern rather than a price reaction, plausibly the real EVs on
  these streets) and does not hurt on Study C's own herd. Boosting on top again costs accuracy
  when there is no herd (0.0442), as in Study C.
- **Consequence for the product:** the virtual battery is a library of control behaviours. Its
  accuracy depends on knowing which software families are deployed (open source for evcc and
  EMHASS, partly documented for vendors) and roughly how they are set. Keeping that library
  current is part of the service.
- Caveat: the "foreign" herd is still a simulation written by us, from documented rules; it is
  foreign to the model, not to the author.

## Step 11 – Study E: which improvement to the learning helps? (`study_e_improvements.py`, Mac runs 11 Dec 2026)
Each step changes ONE thing against the same baseline (Study D: joint virtual battery with the
fleet library, 8 curves, the library's own guessed settings) on the same real feeders and herds;
steps are not stacked, except in the final "combined" step. Full tables and notes: the ledger in
`docs/STUDIES.md`; files `outputs/study_e/<step>_results.csv` and `<step>_details.csv`.
MAE kW per home (no herd, no model: 0.0426); % = share of the normal forecast's herd cost removed.

| Step | Placebo (no herd) | Own herd (30 %) | Foreign herd (30 %) | Sudden jump | Verdict |
|---|---|---|---|---|---|
| baseline: joint VB, fleet library | 0.0427 | 79 % | 59 % | 58 % | |
| baseline + boosting (hybrid B) | 0.0442 | 84 % | 61 % | 56 % | boosting harms without a herd |
| settings: several fleets per family, settings learned (21 curves) | 0.0428 | 79 % | **68 %** | **67 %** | **works; reaches the method ceiling (68 %)** |
| gating: boosting only when the VB sees a herd | **0.0427** | 84 % | 61 % | 55 % | safety switch, no accuracy gain |
| daytype: separate weekday/weekend counts, cold-weather car counts | 0.0427 | 79 % | 58 % | – | nothing (the joint calendar terms already absorb it) |
| kalman: exponential forgetting, tau 21 d (tau 7 d worse) | 0.0432 | 79 % | 57 % | 55 % | nothing overall |
| combined: settings + gating | 0.0432 | **84 %** | **69 %** | 65 % | best on steady herds, small placebo cost |

- **Learning the settings is the real gain.** From meter data alone the settings library finds
  where the herd's settings lie (battery limits mostly 50–110 EUR/MWh, truth 40–110; car limits
  mostly 60–90, truth 50–100) and reaches the 68 % that Study D measured when the model was GIVEN
  the true settings. The 78 % predictability bound stays above every model (tonight's random
  plug-ins are unknowable the day before).
- **Gating is a safety switch:** with the fleet library it removes boosting's placebo harm
  completely (0.0442 → 0.0427) and loses nothing where there is a herd.
- **Adaptation speed (sudden jump on day 365, vs the normal forecast):** virtual battery −2 % in
  week 1 (no herd data yet), −7 % in weeks 2–3, −16 % in weeks 4–8, −21 % settled; generic
  gradient boosting +17 % (worse) in week 1 and only −5 % settled. The curves carry the behaviour,
  so only a few counts must be learned.
- **The gains only partly add up.** Combined is best on the steady herds, but costs +0.0005 kW per
  home without a herd (0.0432 vs 0.0427) and is slightly worse than settings alone after a jump.
  Cause: the 21-curve library assigns 38 devices to the real feeders without a herd, 71 % of them
  the price-INDEPENDENT continuous-car clock pattern, so the herd signal crosses the gate threshold
  (0.01 kW per home, set with the 8-curve library) on 80 % of placebo days instead of 14 %. Gating
  on the price-dependent curves only would likely fix this, but choosing that after seeing this
  placebo would tune the gate on the test; it must be checked on a fresh placebo (unused feeders).
- **Recommended model:** the settings library as the main model (simplest, no ML stage, best after a
  sudden change, essentially no placebo harm); boosting as an optional add-on (+5 points on steady
  herds of the library's own families).

## Step 12 – Are the herd sizes plausible? (published figures, checked 11 Dec 2026)
Our scenarios, per 1,238 homes on the 26 FeederBW feeders: 80 steered batteries (6.5 % of
homes; the feeders' own installed battery kW / 5 kW), 44 on average with seasonal headroom
(3.6 %), and 371 steered devices (30 %), of which 148 are cars in the foreign herd (12 %).

| Published figure (Germany) | Value | Source |
|---|---|---|
| Battery storage units in operation, end Sep 2026 | about 2.8 million, 99 % home storage, 33.7 GWh | Energy-Charts / Marktstammdatenregister via cleanthinking.de |
| New home batteries Jan–Sep 2026 | about 303,000 | BSW-Solar via dpa |
| Private houses (1KOMMA5° figure) | more than 16 million | 1KOMMA5° press release |
| Battery-electric cars, 1 Jan 2026 | 2,034,260 (4.1 % of all cars) | KBA via electrive.net |
| Smart meters (iMSys), 30 Jun 2026 | 3,172,579 of 54.1 million metering points (5.9 %) | Bundesnetzagentur |
| Households with a dynamic tariff | about 1 in 15 (Tibber's head of Germany, May 2026) | pv-magazine |
| Largest home VPP (1KOMMA5° Heartbeat) | 1 GW shiftable, doubled in one year (May 2026) | 1KOMMA5° |
| Tibber smart-charging EV households analysed, H1 2026 | more than 10,000 | Tibber via pv-magazine |

Reading (my calculation, rounded):
- **Batteries:** 2.8 million home batteries on ~16 million houses is about 17 % of houses, or
  ~7 % of all ~41 million households. Our "existing" scenario (6.5 % of homes, from the feeders'
  own metadata) matches the national household share. If all of them switched to price mode it
  would be an upper bound; the headroom scenario (3.6 % active on average) is closer to what
  self-consumption leaves free.
- **How many are steered today:** price steering needs a smart meter (5.9 % of metering points)
  and a dynamic tariff or VPP (~1 in 15 households has a dynamic tariff; the largest home VPP
  steers 1 GW, roughly 7 % of the home-battery power if one assumes ~5 kW per battery, an
  estimate). So steered home batteries are a few percent of homes today; the 80-battery scenario
  is a near-term (2027–28) level, not today's average.
- **30 % of homes steered** is far above today's national average (a 2030s stress test), BUT a
  supplier's portfolio is not the national average: a dynamic-tariff supplier's customers almost
  all have smart meters and disproportionately own EVs, batteries and heat pumps. For such a
  supplier a 30 % steered share is plausible much sooner. The scenario is a portfolio stress test.
- **Cars:** 12 % of homes with a price-steered car (foreign herd) is above today's national level
  (4.1 % of all cars are battery-electric) but in line with the EV-heavy portfolios of
  dynamic-tariff suppliers.
- **Conclusion:** the small scenarios (44–80 steered batteries per 1,238 homes) are realistic for an
  ordinary supplier within 1–3 years; the 30 % scenarios are stress tests, realistic today only for
  dynamic-tariff specialists. Results should be quoted with that label.

## Step 13 – Study F: the improvement in euros at the real 2025–26 reBAP (`study_f_euros.py`, Mac run 11 Dec 2026)
Real FeederBW load shifted by 104 weeks onto Oct 2025 – Oct 2026 (weekdays aligned; 38,020
quarter-hours with reBAP); herd simulated on the REAL 15-minute day-ahead prices of those days;
errors settled at the REAL reBAP. reBAP is one price for all of Germany (every balancing group,
any region, settles at the same value per quarter-hour), so settling a Baden-Württemberg load at
it is legitimate. What is synthetic is the TIMING of the household base-load errors relative to
reBAP (the load is from 2023–25); the herd's errors are driven by the real 2025–26 prices and so
line up with reBAP as they would in reality. The savings (normal forecast minus model) come almost
entirely from the herd part. Full table: `outputs/study_f/results.csv`.

EUR per steered device per year, saving of the recommended model (settings library) vs the normal
forecast; in brackets the oracle (herd known exactly):

| Herd (per 1,238 homes) | MAE normal → model (oracle), kW/home, as printed | exposure saving | saving if 100k national herd | saving at historical reBAP |
|---|---|---|---|---|
| own80 (near-term level) | 0.06 → 0.05 (0.05) | **100 €** (120) | **16 €** (14) | −11 € (−15) |
| own371 (stress test) | 0.18 → 0.07 (0.05) | **161 €** (201) | **16 €** (15) | −12 € (−15) |
| foreign371 (stress test, evcc/EMHASS rules) | 0.08 → 0.05 (0.05) | **29 €** (38) | 2 € (3) | −1 € (0) |

- **Exposure** (sum of |error| × |reBAP − DA|) is the money at stake regardless of sign: the model
  cuts it by ~100 € per steered battery per year in the near-term scenario, about 83 % of what a
  perfect herd forecast would (120 €).
- **Signed euros at historical reBAP are negative for every better forecast, the oracle included.**
  A price-following herd that the supplier does NOT plan for leaves the portfolio off in the
  direction that helps the grid at today's reBAP, so ignorance earns a little (Step 1). That
  windfall disappears once the herd is large enough to move reBAP: with a national herd of
  100,000 devices, half unplanned, the better forecast saves ~16 € per device per year (Step 2's
  break-even logic). The business case therefore rests on the herd's growth, as argued before.
- **Gated boosting on top** (Mac run): helps only with the large own herd (exposure saving 166 € vs
  161 € per device), and hurts with the 80-battery herd (MAE 0.052 vs 0.048; exposure saving 74 €
  vs 100 €) and slightly with the foreign herd (25 € vs 29 €). Its signed-euro columns look better
  (e.g. +35 € per device in the 100k-herd column for own80) while its error is larger: luck of sign,
  which is why exposure is the comparison to quote. The settings library alone stays the
  recommended model.
- **Foreign herd:** the euro gain is much smaller (29 € exposure per device), mainly because its
  cars only add load at night when spreads are moderate; the ranking matches the MAE results.

## Step 14 – At what herd size does the herd move the price it settles against? (`study_6_rebap_threshold.py`, Mac run 13 Dec 2026)
The study settles the supplier's errors at the HISTORICAL reBAP while modelling a price-steered
herd. That is right for the study's own scenarios and wrong in general: the herd's own action
changes the system imbalance, which changes reBAP, which the supplier then settles against. And the
historical reBAP cannot contain that effect — bidirectional home-battery trading was only legal from
1 October 2026, so **0.085 of the reBAP series' 1.08 years post-dates the rule**.

The herd's per-device power is the **signed** series (herd ÷ devices): a price-following herd imports
in some hours and exports in others, and only the signed part shifts the imbalance. Using the mean
absolute power overstates the effect by an order of magnitude. The sweep below uses the same code
path as Study F, and reproduces its `eur_100k_herd` column exactly (15.618 / 15.787 / 1.639 EUR per
device for own80 / own371 / foreign371).

**National herd sweep** (`outputs/study_6_rebap_threshold/sweep.csv`); the herd adds this much extra
imbalance, and the reBAP spread moves by this much:

| National devices | unplanned | extra imbalance (mean \|\|) | shift in mean \|spread\| | hours crossing zero | share of the shift there |
|---|---|---|---|---|---|
| 1,000 | 100 % | 0.8 MW | 0.13 % | 30 | 28 % |
| 10,000 | 100 % | 7.8 MW | 1.3 % | 267 | 26 % |
| 25,000 | 100 % | 19.5 MW | 3.2 % | 685 | 28 % |
| 50,000 | 100 % | 39.0 MW | 6.2 % | 1,355 | 32 % |
| 100,000 | 100 % | 78.1 MW | 11.8 % | 2,640 | 37 % |
| 250,000 | 100 % | 195.2 MW | 27.6 % | 5,426 | 46 % |
| 1,000,000 | 100 % | 780.8 MW | 118.0 % | 9,051 | 54 % |
| 25,000 | 50 % | 9.8 MW | 1.6 % | 332 | 26 % |
| 100,000 | 50 % | 39.0 MW | 6.2 % | 1,355 | 32 % |

**Thresholds** (`outputs/study_6_rebap_threshold/thresholds.csv`, found by bisection):

| Unanticipated share | Price starts to move (≥ 1 % of the mean \|spread\|) | ≥ 100 hours crossing zero |
|---|---|---|
| 100 % | **7,642 devices** | 3,822 devices |
| 50 % | **15,283 devices** | 7,644 devices |

- **The study's own scenarios are two orders of magnitude below the threshold.** 80 devices add
  0.06 MW and 371 add 0.29 MW, against an imbalance that ranges over 2,664 MW — a shift of 0.01 %
  and 0.05 % of the mean spread. The historical reBAP is the right settle price for them; Study F's
  100,000-device column is the scenario where it stops being.
- **Two thresholds, and the gap is the point.** The price moves early (a few thousand devices: the
  curve is steep, 0.12 EUR/MWh per MW of imbalance, and a device carries ~0.78 kW), but it only
  costs the supplier anything once the herd is big enough to flip the SIGN of the settlement —
  25,000 devices (100 % unplanned) or 50,000 (50 %), Step 2's break-even.
- **The zero-crossing hours carry the effect.** reBAP has a step at zero (about −20 just below, +10
  just above), so the hours where the added imbalance pushes the grid across zero are few but carry
  26–54 % of the total shift, rising with the herd.
- **Beyond the observed range the curve is extrapolated.** It is fitted on a −2,664 … +2,544 MW
  imbalance range and extended linearly beyond it (0.117 / 0.131 EUR/MWh per MW), so the 250,000+
  rows are scenarios, not measurements.

## Step 15 – The north star: can the model find the hidden fleet, and which one? (`study_7_detection.py`, Mac run 14 Dec 2026)
Everything else here depends on this. The model sees only household meter readings; the batteries
that cause the imbalance are invisible to it. If it cannot tell "there is a fleet" from "there is
no fleet", and cannot say WHICH software is steering it, then the forecast correction and the euros
that follow are corrections of nothing.

**1. Detection.** `improvements.herd_signal` is the model's own daily statement of how much fleet
it believes is out there: the mean |fitted herd| in the training window, in kW per home. On the
real feeders with no herd it stays low; with a herd it rises. Full tables:
`outputs/study_7_detection/detection_signals.csv`, `threshold_sweep.csv`.

| Library | Scenario | median signal | p90 | max | above the gate (0.01) |
|---|---|---|---|---|---|
| fleet library (8 curves) | no herd (placebo) | 0.00738 | 0.01039 | 0.01296 | **14.2 %** |
| fleet library (8 curves) | own herd, 80 devices | 0.04658 | 0.05080 | 0.05519 | 100 % |
| fleet library (8 curves) | own herd, 371 devices | 0.19389 | 0.21039 | 0.22639 | 100 % |
| fleet library (8 curves) | foreign herd, 371 devices | 0.04917 | 0.05660 | 0.07250 | 100 % |
| settings library (21 curves) | no herd (placebo) | 0.01333 | 0.02014 | 0.02330 | **83.5 %** |
| settings library (21 curves) | foreign herd, 371 devices | 0.06545 | 0.07309 | 0.08983 | 100 % |

- **At the repo's gate the model detects every herd and false-positives 14.2 % of the days with the
  fleet library (Youden J 0.858); with the 21-curve settings library the false-positive rate is
  83.5 % (J 0.165) — the 21 curves fit the noise better, so their signal sits higher without a
  herd. This is the same effect Step 11 found (the 21-curve library assigns 38 devices to the
  real feeders with no herd, 71 % of them the price-INDEPENDENT continuous-car clock).
- **The two libraries separate PERFECTLY at a higher threshold:** 0.015 kW/home gives 0 % false
  positives and 100 % true positives for the fleet library (J 1.000), and 0.030 does so for the
  settings library. The signals do not overlap: the placebo never exceeds 0.01296 (fleet) / 0.02330
  (settings), while the foreign herd never falls below 0.03973 / 0.04235. The threshold was chosen
  on this data, so it is a fitted quantity, not a validated one — a fresh set of feeders is needed
  to check it (Step 11's own caveat).
- **Raising the gate does not change the conclusions.** The gate only switches the BOOSTING stage
  on and off; the recommended model (the joint virtual battery, no boosting) is untouched, so the
  numbers this project leads with do not depend on the threshold.

**2. Differentiation.** For the foreign herd — whose software the model was never shown — the
learned device counts land on the right families, in the right order
(`outputs/study_7_detection/differentiation.csv`):

| Family | true devices | learned | rank true | rank learned |
|---|---|---|---|---|
| evcc battery | 148 | 102.7 | 1 | **1** |
| optimiser (EMHASS-style) | 74 | 39.8 | 2 | **2** |
| car: cheapest plan | 74 | 39.2 | 3 | **3** |
| car: continuous plan | 37 | 28.2 | 4 | **4** |
| car: price limit | 37 | 24.8 | 5 | **5** |
| original curves | 0 | 1.1 | — | (near zero) |

The rank order is reproduced exactly: Spearman rho = 0.800 over the five families, and the chance of
getting the true order exactly by luck is 1/5! = 0.83 %. The three original curves, which the
foreign herd does NOT use, get 1.1 devices between them — essentially zero. **The model can tell
which software is steering the fleet from meter readings alone**, and it names the biggest one
correctly.

**3. It is detection of PRICE-following behaviour, not of devices.**
`outputs/study_7_detection/price_dependence_split.csv`:

| Case | price-following devices | price-INDEPENDENT devices |
|---|---|---|
| no herd (placebo) | 11.1 | 27.1 |
| own herd | 383.1 | 21.7 |
| foreign herd | 207.6 | 28.2 |

The price-FOLLOWING count multiplies by **18.7×** when a fleet is present; the
price-INDEPENDENT count does not move (1.0×). A model merely fitted to noise would move both, so
this is the sharpest statement of the claim: the model is finding the *price response*, not just
fitting a curve.

**4. How much the model can find, and the limits.** Study C's own herd: the learned counts recover
**83 %** of the true fleet (66.6 of 80, 36.7 of 44, 307.9 of 371) in the right curves — a constant
ratio that is a calibration property of the shared behaviour family, not evidence of generality.
For the foreign herd the counts are lower still (236 of 370, 64 %), because the model's curves are
not the herd's settings. Removing one family from the library entirely costs 4–23 points
(held-out evcc batteries: 45.7 %, ev cheapest plans: 35.8 %, of the herd cost removed, against
58.9 % with the full library). The 78 % predictability bound stays above every model.

## Step 16 – Which model detects the phantom batteries best? (`study_8_detector_choice.py`)
The presentation needs one detector, not four. The repo ships three ways of estimating a hidden fleet
from meter readings, and they had never been compared on DETECTION rather than on forecast error:

- **A virtual battery (NNLS)** – non-negative least squares of the portfolio total on the library
  curves. No normal forecast, no calendar.
- **B joint virtual battery** – ridge on [normal features | library curves], curve weights >= 0.
- **C joint + forgetting** – the same, but old training days count less.

**The verdict: B, the joint virtual battery.** On the fleet library it recovers **380.7 of 370**
devices on the own herd (**+2.9 %**), against NNLS's 436.2 (**+17.9 %**), and it is the only
detector that keeps a low phantom count on the no-fleet case.

*(The scenario asks for 371 devices and 370 are simulated: `simulate_mix` rounds PER STRATEGY —
148 cheapest-n + 111 threshold + 111 staggered. The script derives the truth from that same
rounding, so the label cannot drift from it.)*

| Library | Detector | phantom (no price-aware fleet) | 370 own devices | 370 foreign devices |
|---|---|---|---|---|
| original 3 curves | A NNLS | 0.0 | 285.8 (−22.8 %) | 0.0 (−100 %) |
| original 3 curves | **B joint VB** | **0.3** | 309.5 (−16.4 %) | 28.5 (−92.3 %) |
| fleet library (8) | A NNLS | **177.1** | 436.2 (+17.9 %) | 268.6 (−27.4 %) |
| fleet library (8) | **B joint VB** | **14.5** | **380.7 of 370 (+2.9 %)** | 170.5 (−53.9 %) |
| fleet library (8) | C joint + forgetting | 29.7 | 391.0 (+5.7 %) | 191.7 (−48.2 %) |
| settings library (21) | A NNLS | skipped | skipped | skipped |
| settings library (21) | **B joint VB** | 29.4 | 385.7 of 370 (+4.2 %) | **230.1 (−37.8 %)** |
| settings library (21) | C joint + forgetting | 50.9 | 398.7 (+7.8 %) | 251.4 (−32.1 %) |

Three findings:

1. **The NNLS virtual battery cannot be used as a detector.** On the fleet library it claims
   **177 phantom devices on a portfolio with no price-aware fleet** — it is fitting the household
   load shape, because it has no normal forecast to remove it. And on the original 3 curves it
   claims **0 phantom but also 0 real devices** on the foreign herd. It is not a detector at all.
   Its subset search is also 2^k, so it is not computable on the 21-curve settings library; the
   script records the skip rather than hiding it.
2. **The joint virtual battery is the detector.** Fleet library: +2.9 % on size, 14.5 phantom.
   Settings library: +4.2 % on size, 29.4 phantom, but it recovers far more of an UNKNOWN herd
   (230.1 vs 170.5) because it has the right curves. **The trade is explicit: the fleet library is
   more accurate and cleaner on a herd you know; the settings library is the only one that can
   name software it was never shown.**
3. **Forgetting (C) helps only where the herd is changing** — it is worse on every static
   scenario, and its value is adaptation speed (Study E), which this static test cannot see.

**The mix, on the foreign herd** (claimed/true per family; the truth sums to 370 for the same
per-strategy rounding reason):

| Family | truth | fleet library + B | settings library + B |
|---|---|---|---|
| evcc battery | 148 | 68 | **105** |
| optimiser | 74 | 41 | 38 |
| car cheapest | 74 | 36 | 38 |
| car continuous | 37 | 0 | 27 |
| car limit | 37 | 24 | 23 |

**The placebos are not empty.** The real feeders already hold **552 kW of installed batteries**
(~120 devices) — they are self-consumption batteries that follow the PV, not the price. So "no
price-aware fleet" is not "no batteries", and the low phantom counts are a stronger result than
they look: the detector sees 120 real batteries and correctly declines to call them a price herd.

## Step 17 – Can it tell a BATTERY from a PV plant? (`study_9_pv_battery_confound.py`)
A model that detects "something unusual" is not enough. If the detector cannot separate a battery
from a PV plant, a cloudy day could switch on a fleet correction.

The portfolio's real PV comes from the feeder metadata: **1,280 kW installed**, of which **510 kW
was added during the measurement window** (peak output 296 kW, 27 % of the portfolio's peak load).
The four cases, with the same meters and only the fleet and the PV changing:

| Case | A NNLS claims | **B joint VB claims** | truth |
|---|---|---|---|
| base (no fleet, no extra PV) | 177.1 | **14.5** | 0 |
| + 370 batteries | 436.2 | **380.7** | 370 |
| + PV growth only, no fleet | 179.9 | **14.8** | 0 |
| + batteries AND PV growth | 470.5 | **381.4** | 370 |

**Adding 510 kW of PV moves the joint detector's claim by 0.3 devices (14.5 → 14.8) and its
battery count by 0.7 (380.7 → 381.4).** The NNLS detector, by contrast, inflates from 436 to 470
when PV is added — it is partly reading the PV as batteries. The joint detector separates the two
because the PV is in the normal forecast's features and the battery curves are fitted on the
residual.

## Step 18 – Detection in the RECENT era (`study_10_recent_detection.py`)
The real feeders stop on 2025-03-31 — before the 15-minute day-ahead market (October 2025) and
long before the MiSpeL rules (1 October 2026). So the real feeders cannot answer the question a
presenter will ask. This study runs the same detector on the recent era: the **real 15-minute
day-ahead prices to 2026-12-09**, with the **real load shifted 104 weeks** onto that calendar
(the repo's own technique, used for Study F).

| Window | placebo max | herd min | separated | at the repo's gate 0.01 | at 0.015 |
|---|---|---|---|---|---|
| whole 15-min era (Oct 2025+) | 0.01398 | 0.03330 | **yes** | fp 22.1 %, tp 93.3 % | **fp 0 %, tp 93.3 %** |
| post-MiSpeL (1 Oct 2026+) | 0.01273 | 0.03330 | **yes** | fp 42.6 %, tp 100 % | **fp 0 %, tp 100 %** |

- **The separation survives the recent era intact**, and at a threshold of 0.015 the detection is
  **perfect**: 0 % false positives, 93–100 % true positives, Youden J = 1.000.
- **The false-positive rate at the repo's own 0.01 threshold is HIGHER in the recent era**
  (22 % and 43 % against 14.2 % on the 2023–25 feeders). The reason is the price: the daily
  volatility is **63.7 EUR/MWh** in the recent era against **36.4** on the feeders, and a more
  volatile price makes ordinary load look more price-responsive. **The threshold has to move with
  the market** — a supplier must re-fit it, not copy it.
- The learned device counts: **360.9 of 370** on the own herd (97 %), and 177.8 of 370 (48 %) on
  the foreign herd — the foreign herd uses software the fleet library does not contain, which is
  the same limitation Step 16 quantifies. (As in Step 16, 371 is requested and 370 simulated,
  because the rounding is per strategy.)

## Step 19 – Precision and recall, because the herd is a RARE event (`study_11_precision_recall.py`)
The repo reported false-positive and true-positive rates (Youden's J) and MAE, and **no precision or
recall anywhere**. That was the wrong metric for this problem, and this step measures the right ones.

Two different things are imbalanced, and they need different fixes.

**A. THE DECISION IS RARE-EVENT.** The gate is a binary decision the supplier acts on every day:
"is there a price-aware herd — switch the fleet correction on, or leave it off?" A herd is present on
a MINORITY of days (before the rules change, on none of them). So **accuracy is worthless here, and
worse than useless it is threshold-dependent**: on the late-arrival scenario (the herd on 17.5 % of
days) a gate that always answers "no herd" scores **82.5 % accuracy**, while the joint virtual
battery scores **31.5 %** at a loose threshold — 51 points WORSE than never firing — and **99.4 %**
at the operating threshold of 0.015. The same detector, the same data, a 68-point swing in accuracy
from moving the threshold, while its precision only goes from 20.4 % to 96.9 %. **Precision and
recall are the metrics that mean something.**

**B. THE FITTING WINDOW IS IMBALANCED.** The gate's signal is the mean |fitted herd| over a 28-day
window ending at D-2. If the herd arrived recently, most of that window has no herd in it, so the
weights are diluted by the herd-free days and both the recovered count and the signal under-state
what is there. That is a property of the FIT, not of the threshold.

Scenarios: a herd that **rolls in** over days 250–400 (the realistic adoption path), a **sudden
arrival** on day 365, a herd **arriving late** on day 600 (most of the history herd-free — the
realistic rare-event case), at 20, 80 and 371 devices. Outputs:
`outputs/study_11_precision_recall/{metrics,dilution,recall_by_size}.csv`.

**Precision and recall at the repo's operating threshold (0.015), positive cut 0.25:**

| Scenario | Detector | Precision | Recall | F1 | Youden J | Accuracy | Always-"no" |
|---|---|---|---|---|---|---|---|
| 20 devices, rolling in | **joint VB, fleet library** | **100.0 %** | **56.1 %** | 71.9 % | 0.561 | 73.2 % | 39.0 % |
| 20 devices, rolling in | joint VB + forgetting | 92.1 % | **87.6 %** | 89.8 % | 0.759 | 87.9 % | 39.0 % |
| 20 devices, rolling in | joint VB, settings library | 85.2 % | **95.8 %** | 90.2 % | 0.699 | 87.3 % | 39.0 % |
| 20 devices, rolling in | NNLS virtual battery | 59.2 % | 100.0 % | 74.4 % | **0.000** | 59.2 % | 40.8 % |
| 80 devices, rolling in | **joint VB, fleet library** | **99.8 %** | 100.0 % | 99.9 % | 0.996 | 99.9 % | 39.0 % |
| 80 devices, rolling in | joint VB + forgetting | 91.6 % | 100.0 % | 95.6 % | 0.858 | 94.4 % | 39.0 % |
| 80 devices, rolling in | joint VB, settings library | 85.8 % | 100.0 % | 92.3 % | 0.741 | 89.9 % | 39.0 % |
| 371 devices, rolling in | **joint VB, fleet library** | **94.9 %** | 100.0 % | 97.4 % | 0.916 | 96.7 % | 39.0 % |
| 371 devices, rolling in | joint VB + forgetting | 90.1 % | 100.0 % | 94.8 % | 0.828 | 93.3 % | 39.0 % |
| 371 devices, rolling in | joint VB, settings library | 85.8 % | 100.0 % | 92.3 % | 0.741 | 89.9 % | 39.0 % |
| 371 devices, sudden arrival | **joint VB, fleet library** | **98.3 %** | 100.0 % | 99.2 % | 0.983 | 99.1 % | 49.1 % |
| 371 devices, sudden arrival | joint VB + forgetting | 79.2 % | 100.0 % | 88.4 % | 0.728 | 86.6 % | 49.1 % |
| 371 devices, sudden arrival | joint VB, settings library | 73.0 % | 100.0 % | 84.4 % | 0.617 | 81.2 % | 49.1 % |
| 371 devices, arriving late | **joint VB, fleet library** | **96.9 %** | 100.0 % | 98.4 % | 0.993 | 99.4 % | 82.5 % |
| 371 devices, arriving late | joint VB + forgetting | 55.4 % | 100.0 % | 71.3 % | 0.829 | 85.9 % | 82.5 % |
| 371 devices, arriving late | joint VB, settings library | 43.5 % | 100.0 % | 60.6 % | 0.724 | 77.2 % | 82.5 % |
| 371 devices, arriving late | NNLS virtual battery | 17.0 % | 100.0 % | 29.1 % | **0.000** | 17.0 % | 83.0 % |

**Three findings:**

1. **The NNLS detector carries ZERO information about the gate.** Its Youden J is **exactly 0.000**
   at every threshold from 0.005 to 0.030, in every scenario, and never above 0.088 anywhere in
   the sweep. Its precision is exactly the base rate (17.0 % at a 17.0 % base rate, 59.2 % at
   59.2 %). It fires on a fixed share of days regardless of whether a herd is there — which is
   Step 16's phantom count seen from the other side. **A Youden J of 0.000 is the cleanest possible
   statement that a detector is useless**, and the repo had been reporting J ≈ 0.9 for it.
2. **The minority class's recall collapses on a SMALL herd.** With 20 devices the joint virtual
   battery finds them on only **56.1 %** of the days it should. Split by the herd's size in the
   training window: 0 % recall while the herd is under 10 % of full size, 30 % at 25–60 %, and only
   **60 %** once the herd is at full size. The forgetting variant recovers most of that
   (87.6 % overall, 86 % at full size) and the settings library more so (95.8 %), but both pay for
   it in precision.
3. **Precision depends on the base rate, so it does not transfer between portfolios.** Holding the
   detector's behaviour fixed and rescaling to a rarer herd, the joint virtual battery's precision
   falls from **96.9 %** (at a 17.5 % base rate) to **55.3 %** at a 10 % herd prevalence and
   **11.1 %** at 2 %. The NNLS falls to the prevalence itself (10.0 % and 2.0 %) — no information.
   **A supplier must know how common a herd is in their own portfolio before they can read a
   precision off this.**

**The trade the fit makes.** The forgetting factor (which down-weights old training days, so the
window holds more herd-days) buys recall on small herds and costs precision on large ones — at
0.015 it is the worst detector on the late-arrival scenario (55.4 % precision against the fleet
library's 96.9 %). The settings library sits in between. The fleet library with a plain fit is the
precision-optimal choice; the forgetting or settings variants are the recall-optimal ones. **Which
one to use depends on the cost of a miss versus the cost of a false alarm, and that is the
supplier's decision, not the model's.**

## Step 20 – the FIT is where the imbalance bites: how long should the window be? (`study_12_fit_window.py`)
Step 19 found the gate's recall collapsing on a small herd and the recovered count badly
over-claimed. Both point at one mechanism: **the fit's training window is mostly herd-free**, so
the curves are scaled up to explain the few herd-days in it.

The joint virtual battery fits on a 56-day window ending at D-2, while the gate's signal uses a
28-day window. This step measures the mechanism and tests the obvious remedy — shorten the fit
window so it holds more herd-days.

**The dilution** (recovered devices ÷ devices actually in the window):

| Scenario | Fit window | share 2–10 % | 10–30 % | 30–60 % | 60–100 % |
|---|---|---|---|---|---|
| 20 devices, rolling in | **56 days** | **11.03** | **5.63** | **4.15** | **1.99** |
| 20 devices, rolling in | 28 days | 34.00 | 11.55 | 6.11 | 2.64 |
| 371 devices, rolling in | **56 days** | **1.20** | **0.89** | **1.00** | **1.02** |
| 371 devices, rolling in | 28 days | 3.26 | 1.48 | 1.30 | 1.07 |
| 371 devices, arriving late | **56 days** | **1.34** | **0.92** | **0.82** | **0.99** |
| 371 devices, arriving late | 28 days | 2.09 | 2.71 | 2.48 | 1.05 |

**The count is only trustworthy when the herd is large.** For a 371-device herd the fit recovers
almost exactly what is there (ratio 0.82–1.02); for a 20-device herd it claims **11×** what is
there when the herd occupies a small part of the window, and still **2×** when the herd is at
full size. The mechanism is exactly the imbalance argument: a handful of herd-days in a mostly
herd-free window are best explained by scaling the curve up, because that fits those days well
at the cost of some error on the rest.

**The gate on top of each fit:**

| Scenario | Fit window | Precision | Recall | Accuracy | Always-"no" |
|---|---|---|---|---|---|
| 20 devices, rolling in | **56 days** | **100.0 %** | **56.1 %** | 73.2 % | 39.0 % |
| 20 devices, rolling in | 28 days | 88.5 % | **80.8 %** | 81.9 % | 39.0 % |
| 371 devices, rolling in | **56 days** | **94.9 %** | 100.0 % | 96.7 % | 39.0 % |
| 371 devices, rolling in | 28 days | 87.9 % | 100.0 % | 91.6 % | 39.0 % |
| 371 devices, arriving late | **56 days** | **96.9 %** | 100.0 % | 99.4 % | 82.5 % |
| 371 devices, arriving late | 28 days | 54.9 % | 100.0 % | 85.6 % | 82.5 % |

**Three findings:**

1. **Shortening the fit window is not the fix.** It raises recall on a small herd (56.1 % → 80.8 %)
   because the signal gets stronger, but it inflates the count further (11× → 34×) and it costs a
   lot of precision where the herd is large (96.9 % → 54.9 % on the late-arrival scenario, whose
   precision is the number that matters for a supplier deciding whether to trust the gate).
2. **There is a hard floor of 28 days.** The fit refuses to run with fewer than 28 unique training
   days, so a 14-day or 7-day window is not computable at all — the script reports those cells as
   empty rather than as zero. Any remedy has to live inside the 28–56 day range.
3. **So the recommendation stands: keep the 56-day window.** It is the precision-optimal choice
   (96.9 % against 54.9 % on the late-arrival scenario) and the only one whose recovered count is
   close to the truth for a herd of realistic size. **If recall on a small herd matters more than
   precision, the right lever is the forgetting factor or the settings library (Step 19), not a
   shorter window.** The count estimate itself should not be trusted for a herd below roughly
   100 devices in a 1,238-home portfolio — it is inflated by an order of magnitude.

## Step 21 – does a DAILY aggregate throw away the charging and discharging? (`study_13_intraday_signal.py`)
The objection to the detection figure: "you wrote one data point per day, but the hourly data was
available; taking one per day misses the charging and discharging of a price-aware battery."

**The resolution is about the PRICE, not the load.** What the model actually sees:

| input | resolution over 2023-03 → 2025-03 |
|---|---|
| household load (FeederBW) | **quarter-hourly**, 96 points a day, the whole window |
| day-ahead price (SMARD) | **hourly**, one value held across the four quarter-hours |
| 15-minute day-ahead price | only from **2025-09-30** (91 distinct values in a day) |
| the FIT | **quarter-hourly**: 70,176 rows, 288 quarter-hour calendar slots × 3 day types |

So the weights ARE identified from the intra-day shape, and the 2023–25 price is the coarse input —
the model cannot tell which of the four quarter-hours in an hour a price-following device chose.

**What is daily is only the GATE STATISTIC**: `herd_signal(D) = mean over the 28-day training window
of |A · w|` — a magnitude that discards WHEN the fleet trades, and, being a mean of absolute values,
cannot tell a herd present every day from one present on a quarter of the days.

This step measures whether a statistic that keeps the timing does better. Three per day:

- **A magnitude** (what the repo uses): `mean |A · w|` over the window, kW per home.
- **B price-following spread**: per day, mean(A · w) in the day's 4 cheapest hours minus the same in
  the day's 4 dearest hours, median over the window. A price-aware fleet IMPORTS when the price is
  low and EXPORTS when it is high, so this is strongly positive for one and ~0 for a clock.
- **C within-day price correlation**: `corr(A · w, price)` within each day, median over the window.

B and C are signed and averaged over hundreds of quarter-hours, so fitting noise CANCELS; A is an
absolute value averaged, so noise ADDS.

**The ranges (kW per home; C is a correlation):**

| Case | A magnitude | B price spread | C price corr |
|---|---|---|---|
| no herd (placebo) | 0.0026 – 0.0130 | 0.0000 – 0.0355 | −0.551 – +0.186 |
| own herd, 80 devices | 0.0388 – 0.0552 | 0.2356 – 0.3935 | −0.820 – −0.730 |
| own herd, 371 devices | 0.1690 – 0.2264 | 1.1729 – 1.7771 | −0.824 – −0.726 |
| foreign herd, 371 devices | 0.0397 – 0.0725 | 0.0617 – 0.3502 | −0.698 – −0.312 |
| **passive herd, 371 devices (a clock)** | **0.0172 – 0.0627** | **0.0000 – 0.0348** | **−0.344 – +0.195** |
| own herd on 1 day in 4 | 0.0055 – 0.1375 | 0.0061 – 1.0675 | −0.814 – −0.005 |

**Three findings:**

1. **The daily magnitude is NOT losing the detection.** It separates every price-aware herd from the
   placebo with no overlap: 80 devices (0.0388 against a placebo ceiling of 0.0130), 371 devices
   (0.1690), the foreign herd (0.0397). At the best threshold both A and B reach Youden J = 1.000
   with 100 % precision and 100 % recall on all three. **The user's worry is not borne out for the
   "is there a price-aware herd" question.**
2. **But the magnitude cannot tell a price-aware herd from a passive one.** The passive herd — 371
   devices charging on a fixed clock, no price response at all — sits at 0.0172–0.0627, entirely
   ABOVE the placebo's ceiling of 0.0130. A says "there is a fleet" with J = 1.000, 100 % precision
   and 100 % recall. **B and C correctly refuse it**: the passive herd's price spread is
   0.0000–0.0348, inside the placebo's 0.0000–0.0355, and its correlation never goes strongly
   negative (−0.344 to +0.195, against the placebo's −0.551 to +0.186 and the own herd's −0.824 to
   −0.726) — a strongly negative correlation is the signature of price-following, and the passive
   herd does not have it (B's Youden J falls to 0.749, C's to 0.010).
3. **The timing statistic is far sharper where it applies.** For the 371-device own herd the price
   spread is 1.1729–1.7771 against a placebo ceiling of 0.0355 — a **50× gap**, against A's 13×.
   And for a herd that trades on only a quarter of the days (a fleet with a price limit) the
   magnitude is the weakest statistic: its range overlaps the placebo, and at the best threshold it
   reaches only 86.2 % recall (B reaches 87.7 %), both at 100 % precision.

**What this changes.** The gate can keep the daily magnitude — it works, and it is the statistic
already validated in Step 15. But the claim this project makes is not "there is a fleet", it is
"**there is a price-FOLLOWING fleet**", and that claim currently rests on the device-count split
(Step 15: the price-following count rises 18.7× while the price-independent one does not move).
Step 21 says the same thing can be read straight off the **gate**: B separates a price-aware herd
from a passive one perfectly, and A cannot. **A passive herd — batteries on a fixed clock, or cars
that charge on a clock — is exactly the case the project must not confuse with a price herd, and
the daily magnitude confuses it.** The price-following spread is the statistic that does not.

## Step 22 – can the model COUNT the real batteries? (`study_14_real_battery_count.py`)
The question in one line: **the metadata says how many batteries this portfolio has — can the
model, looking only at the meters, find that number?**

**Why a new library family was needed.** Every battery in the FeederBW portfolio sits in a house
with PV: 25 of the 26 feeders have PV ≥ their battery power (median PV/battery ratio 2.31) and
**not one feeder has a battery without PV**. A PV-coupled battery fills from its own roof, so it
barely touches the grid — it cuts the midday export and covers the evening import. The library
had no curve for that behaviour (`strategies.py` already had `self_consumption`; the library
excluded it), so the model could not have found them.

**The ground truth:** 552.4 kW of installed battery in 25 feeders; a household battery is 5–10 kW,
so the fleet is **55–110 devices**.

**The new family** `pv_batt_fleet` is built from the population's own installed PV per home and
household consumption per home — public metadata a supplier already has — and from **no battery
data at all**. The device count is never used to build it; the count is what the study measures.

### The answer: NO — and the reason is measurable

**1. The count is not identified by the data.** A curve's weight is only a device count if the
curve carries something the normal forecast does not already have. Measuring R² of each curve
regressed on the normal forecast's features:

| family | R² inside the normal span | curve kW/device | outside the span kW/device |
|---|---|---|---|
| `ev_continuous_fleet` | **0.9755** | 0.4854 | 0.0697 |
| **`pv_batt_fleet`** | **0.8827** | 0.0697 | 0.0246 |
| `staggered` | 0.5312 | 0.7796 | 0.7266 |
| `ev_limit_fleet` | 0.5072 | 0.4854 | 0.4083 |
| `optimizer_fleet` | 0.4275 | 0.1905 | 0.2056 |
| `cheapest_n` | 0.4192 | 0.7360 | 0.9131 |
| `ev_cheapest_fleet` | 0.3842 | 0.5428 | 0.5553 |
| `batt_fleet` | 0.3652 | 0.3324 | 0.3115 |
| `threshold` | 0.3120 | 0.6172 | 0.8835 |

The normal forecast already uses the PV forecast and the quarter-hour calendar, so 88 % of the
PV-battery curve is inside its span. Only the 0.0246 kW/device that is left outside is
identifiable, and the weight that multiplies it is not determined by the data.

**2. The count moves by 17,000× with the regularisation alone** (same data, same library, only
the ridge penalty on the curve columns changed):

| penalty on the curve columns | real meters | control: 55 simulated PV batteries |
|---|---|---|
| none (the repo's method) | **0.0** (max 863.7) | **53,588** |
| 1e-4 | **0.0** (max 17.9) | 2,845 |
| 1e-2 | **0.0** (max 0.2) | 30.6 |
| 1e-1 | **0.0** (max 0.0) | 3.1 |

**3. The median daily claim on the real meters is 0.0 devices** — the model claims no PV-coupled
fleet. The mean was 73.2, and that was an artefact: a few blown-up days drag the mean up while
the median stays at zero.

**4. The price-driven families are fine.** The control with 80 price-steered batteries is
recovered as 26.7 (`cheapest_n`) + 11.3 (`threshold`) + 26.1 (`staggered`) + 6.2 + 5.8. The
machinery finds price fleets; it cannot find PV batteries, and the difference is identifiability,
not effort.

**5. Per feeder (26 separate fits):** the 25 battery feeders claim **0.0–4.2 devices, median
0.0**; the one feeder with no battery claims 0.4 devices. corr(claimed, `batteries_kW`) is
+0.229, corr(claimed, `PV_systems_kW`) is +0.128, corr(claimed, homes) is −0.244. But
corr(`batteries_kW`, `PV_systems_kW`) is +0.620 — the two labels are themselves correlated, so a
per-feeder test cannot separate them — and a device count that FALLS as the number of homes
rises is not what a count should do. (The MEAN over the same days reads 1.2–17.6 devices with
9.7 on the no-battery feeder: the same blow-up that inflated the portfolio mean inflates these
too. Every count in this step is a median for that reason.)

### What this changes

**The detector's scope must be stated as: it identifies grid-charged, price-following fleets.**
That is the economically relevant scope — a PV-coupled battery mostly serves its own house,
while the fleet that can move the settlement price is the grid-charging one. The claim is
therefore unchanged, and sharper.

**And a pre-existing weakness surfaced, which matters for the detection figure.**
`ev_continuous_fleet` is **97.6 % inside the normal span** — more degenerate than the new PV
curve — because a continuous charger is nearly a flat load. On the real meters the model's whole
claim is **13.1 devices on `ev_continuous_fleet`** and 0.0–0.8 on the other seven families. So
the "the model invents 14.5 phantom devices on the placebo" result is, to first order, "the model
puts an unidentified weight on a flat-load curve": excluding that curve the placebo's phantom
count is **≈0.9 devices**. The detection figure's placebo band is therefore too pessimistic, and
the thresholds fitted against it (0.01 and 0.015 in the recent-era study) are too low.

**Two ways to close that**, and this is a decision for the owner:
- **a reporting rule** (cheap, no method change): report device counts only for curves with
  R² below a threshold, and mark the rest *not identifiable*. The placebo's phantom count then
  reads ≈0.9 devices instead of 14.5, and the detection claim gets stronger.
- **a method change** (expensive): penalise the curve columns, so every count is identified.
  This changes the fit itself, so every threshold, band and number in this document has to be
  re-measured rather than re-stated.

## Step 23 – the presentation figure: what the model found, by battery type (`study_8_detector_choice.py`)
A bar chart per battery type: the number that is really there, against the number the model
claims from the meters alone. The model never sees the count, the type or the software — only the
grid readings, the price and the PV forecast.

**A label bug had to be fixed first.** `FAMILY_OF` names cheapest-n **"original cheapest-n"**
(hyphen) but the truth dictionary built it as **"original cheapest n"** (space), so that family's
truth and its claim landed in two separate rows — each reading zero on one side. That would have
made the chart say "148 really there, the model found 0" for the largest family, which is simply
wrong. Fixed in two places (`own_truth` and the half-not-price-aware scenario), Study 8 re-run,
and the totals are unchanged: the own herd still claims 380.7 for 370 devices, the foreign herd
170.5 for 370.

### The chart, by family (fleet library, joint virtual battery, median daily weight)

**A fleet whose software the library knows (370 devices really there):**

| battery type | really there | the model found |
|---|---|---|
| battery: cheapest-N | 148 | **134.6** |
| battery: price threshold | 111 | **51.0** |
| battery: staggered | 111 | **113.2** |
| car: cheapest / continuous / price limit, EVCC battery, optimiser | 0 | 82.0 (phantom) |
| **total** | **370** | **380.7** (103 %) |

**A fleet with unseen software (370 devices really there):**

| battery type | really there | the model found |
|---|---|---|
| battery: EVCC limit | 148 | **68.3** |
| battery: optimiser | 74 | **41.4** |
| car: cheapest | 74 | **36.3** |
| car: price limit | 37 | **24.1** |
| car: continuous | 37 | **0.0** |
| **total** | **370** | **170.5** (46 %) |

**With no fleet at all (the placebo):** truth 0 everywhere, claim 14.5 — of which 12.8 sits on
`car continuous`, the degenerate curve Step 22 measured at R² = 0.9755.

### What the chart shows that the totals hide

1. **The right types.** The known herd's weight lands on the three battery price strategies; the
   unseen herd's lands on the EVCC battery, the optimiser and the two price-driven car plans. The
   model is not just counting a fleet — it is naming what kind of fleet it is, which is the
   differentiation claim.
2. **The continuous charger is correctly refused.** 37 real `car continuous` devices get a claim
   of **0.0** — a charger that ignores the price is not a price-aware device, and the model does
   not call it one. Step 22's point, now visible as a bar.
3. **The total is right while the split is wrong.** On the known herd the total is 103 % of truth,
   but that is two large errors cancelling: cheapest-N is under-claimed by 13 devices and the
   threshold strategy by 60, while 82 phantom devices pile onto families that are not there. **A
   bar chart per type is the honest way to show this** — the single total hides it.
4. **The size of an unseen fleet is recovered to within a factor of two** (46 %), and the shortfall
   is attributable: the library assumes the wrong settings for software it has never seen
   (`ceiling_true_ranges`, Step 7's method ceiling of 68 % against the shipped library's 58.9 %).

## Step 24 – the real households: PV batteries against price-following batteries (`study_15_storenet_price_response.py`)
The public-data question this step answers: **is there a real dataset in which a household
battery's charging can be measured and classified?** Yes — and it is *StoreNet* (Dingle, Ireland,
2020): 20 households, each with a **3.3 kW / 10 kWh residential sonnen battery** and a smart meter
on a day/night tariff, **10 of them also with 2.4 kW of rooftop PV**. Measured every minute:
consumption, PV production, battery **charge**, battery **discharge** and **state of charge**.

**The price** is the SEM day-ahead (SEMOpx, via Ember's European hourly file): 8,784 hourly values
for 2020, minimum **−41.09 EUR/MWh**, maximum 378.12, **382 negative-price hours**, and a clear night
valley (03:00–06:00 at 8–13 EUR/MWh) against an evening peak (17:00–19:00 at 33–36).

**The labels, all derived from measurement:**

| label | how | result |
|---|---|---|
| L1 battery present | published + measured | **all 20** (sonnen 3.3 kW / 10 kWh) |
| L2 PV | measured production | **10 of 20** have it (0.20–0.24 kWh/day); 10 have none |
| L3 PV battery vs normal battery | grid-charged share of all charging | **PV households 35–74 % (median 63 %) grid-charged; the 10 with no PV are 100 % grid-charged** |
| L3b price-aware? | does the charging follow the wholesale price | **the no-PV group is strongly price-following; the PV group barely is** |

### The price response, per group (median over the 10 houses in each)

| | PV households (10) | no-PV households (10) |
|---|---|---|
| grid-charged share of all charging | 62.9 % | **100 %** |
| corr(charging, wholesale price), per day | −0.067 | **−0.202** |
| share of charging in the day's **cheapest quarter** | 27.6 % | **47.5 %** |
| charging at night (22:00–06:00) | 81.7 % | 94.2 % |

Chance would put 25 % of the charging in the cheapest quarter of the day. **The no-PV households put
47.5 % of their charging into the six cheapest hours**, with a −0.20 correlation with the price; the
PV households put 27.6 %, barely above chance, because their charging is driven by their own roof.

**The time convention is validated by the data, not assumed:** peak PV production lands at 11:00–13:00
UTC (median 12:00) for every PV household, which is right for a south-facing roof in Ireland.

**One caveat that makes the result stronger, not weaker.** These batteries were on a day/night
*retail* tariff, so some of the night concentration is the tariff switch. But the **cheapest-quarter
statistic cannot come from a two-level tariff** — it needs a price that varies *within* the day, and
that is the wholesale price. So the 47.5 % against 25 % is the wholesale-price response, measured
separately from the tariff response.

**This is the discrimination the project needs, on real households with measured labels:**
a PV-coupled battery is mostly charged by its own roof and barely follows the price; a battery with
no PV is charged **entirely from the grid** and follows the wholesale price closely. And the grid
series is recoverable from the measured flows (import = consumption + charge − production −
discharge), so the model can be given the meter series alone and asked to recover the
classification.

## Step 26 – the model on REAL households with REAL batteries: the StoreNet test

This is the north star on real data, with no simulated herd anywhere.

**The data.** The StoreNet community (Dingle, Ireland, 2020): 20 households, each with a
3.3 kW / 10 kWh sonnen battery on a day/night tariff, ten of them also with 2.4 kW of
rooftop PV, measured every minute (consumption, PV, battery charge, battery discharge,
state of charge). Resampled to 15 minutes: 35,136 quarter-hours. The portfolio's mean load
is 11.3 kW, the mean grid exchange 10.5 kW with the batteries and 9.2 kW without them, and
the PV peaks at 18.2 kW.

**The two arms, which is what makes this clean.** Arm A is the grid series as measured;
arm B is the *same* series with the battery removed (consumption − PV production). Same
households, same weather, same price, one measured component taken out. The difference
between the arms is exactly the batteries' contribution: no overlay, no simulation.

**The truth.** 20 batteries: ten in the PV households (grid-charged share 35–74 %) and ten
in the no-PV households (grid-charged share 100 %, and price-following on the raw numbers:
a −0.202 correlation with the wholesale price and 47.5 % of the charging in the day's
cheapest quarter against 25 % by chance).

**What the model was given:** the grid series only, the SEM day-ahead price, the PV and the
temperature. Not the battery channel, not the consumption channel, not the state of charge.

### The result: the model claims no fleet at all, in either arm

| portfolio of 20 homes | cheapest_n | threshold | staggered | batt_fleet | optimiser | EV (3) | pv_batt | **total** |
|---|---|---|---|---|---|---|---|---|
| arm A – batteries present | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.68 | 0.0 | **0.68** |
| arm B – batteries removed | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.88 | 0.0 | **0.88** |

The placebo arm claims *more* fleet than the arm that actually contains twenty batteries.
Per household the same: the median claimed count is 0.01–0.15 devices with the batteries
and 0.00–0.15 without, against a truth of exactly one battery per home.

### Why: the normal forecast absorbs the batteries

The supplier's normal forecast (calendar × day type, plus PV and heating) has a per-slot
*mean* over the training window. A battery that charges every night at the same hours is
indistinguishable from a household that uses more electricity every night: both are part of
that mean. Measured on the StoreNet portfolio:

- the batteries' real grid effect: mean 1.4 kW, mean |effect| 6.3 kW, peak charging 66 kW;
- the normal forecast absorbs **95.1 %** of it (6.0 of 6.3 kW);
- what survives into the residual is 4.9 kW against a residual noise floor of 2.8 kW — an
  SNR of 1.76 (2.13 for the ten grid-charged households).

So the battery is not in the residual in any usable amount, and the fleet curves have
nothing to grip.

### And the second reason: these batteries are tariff-driven, not price-driven

The surviving signal does correlate with the price — but only seasonally. On the raw daily
series the correlation is +0.73; **after removing a 30-day centred mean from both series it
is −0.076** for the portfolio and **−0.027** for the ten grid-charged households, i.e. an
R² of 0.006 and 0.001 on the price. The −0.202 raw correlation measured in Step 24 was the
same seasonal artefact.

The StoreNet batteries charge at night because the tariff says night is cheap. They do not
respond to the wholesale price. A detector whose entire subject is *price-driven* fleet
behaviour therefore has nothing to detect here — not because the model is weak, but because
the dataset does not contain the phenomenon.

### What the StoreNet does give us

1. **A real-data specificity control that passes.** Twenty real households with twenty real
   batteries, none of them price-aware: the model claims 0.68 devices with the batteries and
   0.88 without — no phantom price-aware fleet on real meters with real batteries.
2. **The only public source of measured household battery behaviour** (charge, discharge and
   state of charge at one-minute resolution), which is what a library of real battery
   profiles has to be built from.
3. **The honest limit of the north star:** tariff-driven batteries are invisible to a
   price-response detector. That is a property of the batteries, not of the model, and it
   belongs in the paper.

## Step 27 – how many homes does the method actually need?

The suspicion after Step 26 was the *portfolio size*, not the Irish data: the normal
forecast has to absorb the ordinary load before the fleet's signature can be read out of
what is left, and with few homes the ordinary load does not average out.

Measured on real German data, by building portfolios of growing size out of the same 26
feeders (Step 27 script), and fitting the normal forecast exactly as the detector does:

| feeders | homes | portfolio load | normal forecast R² | residual as % of the load |
|---|---|---|---|---|
| 1 | 20 | 10.2 kW | 0.7197 | 38.3 % |
| 2 | 40 | 19.2 kW | 0.8243 | 28.9 % |
| 4 | 82 | 34.6 kW | 0.8704 | 23.7 % |
| 8 | 176 | 77.1 kW | 0.8841 | 19.6 % |
| 16 | 461 | 191.7 kW | 0.8959 | 16.1 % |
| 26 | 1,238 | 401.5 kW | 0.9092 | 12.8 % |

The fit improves monotonically and the noise floor falls by a factor of three from twenty
homes to twelve hundred. The working point of the project — the full 1,238-home portfolio —
sits at a residual of 12.8 % of the load, which is what lets a fleet's effect (46 % of the
load for the 370-device herd) stand out of it. **Twenty homes is 60× below that working
point**, and the residual there is 38 % of the load.

Note also that the German 20-home portfolio fits *better* (R² 0.72) than the Irish
20-home portfolio (R² 0.39 with the batteries, 0.63 without): the Irish fleet is 44 % of
its own load, and 20 households with a battery each is a far noisier portfolio than 20
German households without.

## Step 19 – real meters, real prices: the Weave smart-meter data

After the StoreNet null (Step 26) the question was whether the phenomenon exists in real
data at all. It does — and the dataset is the **Weave smart meter data** (Centre for AI and
Climate + CEIMIA): every GB smart meter, aggregated to LV feeder, at half-hourly settlement
periods, with the number of active meters behind the feeder and the meter's active import
in Wh. It is publicly readable from S3 as monthly parquet files.

**What is in it.** 92,544 LV feeders with 2.2 million meters in the SSEN region alone
(Scotland and north-east England). The monthly files cover 2024-01 → 2026-08: the whole GB
to January 2025, SSEN only after that. The import series is **import-only**, so a battery
shows up as extra import and a PV house does not subtract from it. The bucket also carries
the **MCS register** (see below), which no other dataset has.

**The market matters here.** In the GB market of Jun–Aug 2026 the cheapest hours are the
**afternoon**, not the night: on 1 August the cheapest hour is 14:00 at 55.6 €/MWh while
20:00 costs 175.9. So every statistic below is defined against *the day's own cheapest
hours*, not a fixed clock window — the same discipline the StoreNet analysis forced.

**The day alignment is derived, not assumed.** The accumulator stores day offsets, so the
calendar date is recovered by matching: the population's mean price paid on a day is a
direct measurement of that day's market, and correlating it against the daily mean price
over every candidate start date picks **2026-06-01 with a correlation of 0.9934**.

**The population (90,075 feeders with 60+ days).**

| statistic | median | 99 % | 99.9 % | max |
|---|---|---|---|---|
| share of the day's import in the day's 6 cheapest hours (chance 0.250) | 0.240 | 0.321 | 0.404 | 0.559 |
| price discount against the day's mean price | −1.7 % | +2.9 % | +8.4 % | +18.0 % |

Most feeders land at chance ✓ and earn no discount (they use power at the evening peak) ✓.
**A thin tail does not**: a few hundred feeders put 40–56 % of their import into the day's
cheapest hours and pay up to **18 %** less than the day's average. And the two go together:
the scatter of share against discount is a clean positive slope — the feeders that
concentrate in the cheap hours really do pay less.

**What the candidates look like.** They are small feeders (5–10 meters) whose import is
almost nothing overnight and a block in the middle of the day, discharging into the
evening peak:

| | 00 h | 08 h | **12 h** | 16 h | 18 h | 22 h |
|---|---|---|---|---|---|---|
| the candidates (5 feeders, kW) | 0.46 | 1.57 | **8.26** | 4.60 | 1.19 | 0.48 |
| an ordinary feeder (control, kW) | 9.44 | 9.02 | 11.09 | 10.37 | 11.67 | 11.23 |

The control is flat and lands at chance (share 0.24, discount −2.8 %). The candidates'
block sits inside the day's cheapest window **and moves with it from day to day** — the
figure shows the block following the shaded window across four days.

**The cross-check with the simulation.** Our library rebuilt with the **GB** price (the same
code, the same device sizes) gives a price-steered device that charges at the midday dip
(2.58 kW at 12:00) and discharges into the evening peak (−3.80 kW at 18:00) — **the same
shape as the real candidates** ✓✓ — while ordinary feeders have neither. One difference:
our simulated device *also* charges overnight (the GB night dip), which the real candidates
do not.

**The battery label (the MCS register).** The bucket also holds the MCS register: **16,648
GB household batteries**, of which **4,829 are standalone** (not co-located with PV) and
**11,819 are PV-coupled** — the same 70/30 split as the German portfolio's (all PV-coupled)
and the Irish one (56 % grid-charged). Median **6.9 kWh** usable and **3.68 kW** — so our
library's device (9–11 kWh, 4.5–5.5 kW) is about **1.35× too big**, and a device count
fitted with our sizes would overstate the real number by that factor.

**What this does and does not settle.** It settles the existence question: *real
households importing power in the middle of the day, in the day's cheapest hours, moving
with them, and paying less than the day's average* — at national scale, in real meters,
against a real market. It does **not** settle the battery question: the MCS register ends
in 2024 (before the dynamic-tariff era), and the SSEN area holds only **140 standalone
batteries out of 2.2 million meters**, so the price-aware tail in this data is
overwhelmingly **EV charging and dynamic-tariff consumption, not batteries**. For the
battery claim the cross-check is therefore against the *simulation's shape*, not against a
labelled battery.

## Step 25 – the market-side counterpart: what a fleet of a given size does to the price
There is a recent, directly comparable body of work on the **forward** question, and it is worth
naming because it fixes our scope precisely.

**Fraunhofer ISE**, *Simulated Day-Ahead Prices with Additional Battery Storage — Description of the
Method* (L. Gandhi, v1.0, 24 Sep 2026), the method behind the Energy-Charts page
**["Simulated spot market prices"](https://www.energy-charts.info/charts/price_spot_market_simulated/chart.htm?l=en)**.
It re-clears the real EPEX SPOT day-ahead auction for the bidding zone DE-LU with an **additional**
BESS fleet bidding into it: the fleet is dispatched as a large number of small units without market
power (a competitive equilibrium, solved with Frank–Wolfe and an exact dynamic-programming
subproblem), the **block orders** are re-cleared with a mixed-integer program per delivery day, and
the **cross-zonal exchange** responds through a per-MTU import response curve built from public JAO
and ENTSO-E capacities. The fleet's effective power on the day-ahead market is 0.1–20 GW in 100
levels, storage duration 2–6 h, efficiency 86 %, degradation 10 €/MWh, state of charge 50 % at the
week boundary.

**The two questions run in opposite directions:**

| | Fraunhofer ISE | this project |
|---|---|---|
| direction | **price given a fleet** | **fleet given the meters** |
| the fleet | an **input**: idealised, homogeneous, perfect foresight, no market power | an **unknown**: inferred from real meter readings, with heterogeneity and imperfect control |
| the data | published order curves, block-order files, exchange capacities | household smart meters, day-ahead price, PV forecast |
| output | a new price series, fleet profit, state of charge, cycles | the claimed fleet size per behaviour family, its price and charging signature, and the market consequences |

**Where the market-side answer is better than ours.** If the question is "what price would have
resulted from a fleet of N", the Energy-Charts tool is the right instrument and we should cite it
rather than re-derive a cruder version. They also do things we do not: EUPHEMIA block-order
re-clearing, per-MTU cross-zonal response curves with headroom saturation, and a genuine
competitive-equilibrium dispatch rather than simulated behaviour curves.

**Why it does not settle our question.** Their smallest fleet is 0.1 GW = 100 MW. Our herd is
371 devices ≈ **0.29 MW**, about **300× below their smallest fleet**. A distributed household fleet's
forecast errors do not reach the day-ahead auction; they land in the **reBAP**, which is where Step 14
computed the thresholds (7,642 devices at 100 % unplanned, 15,283 at 50 %). So the two are
complementary rather than competing: their tool quantifies the price effect at **market scale**, ours
infers the fleet at **household scale** and prices the consequence in the market that a household
fleet actually reaches. (At our *price-moving* threshold, 7,642 devices ≈ 38 MW and 15,283 ≈ 76 MW —
within a factor of 1.3 to 3 of their smallest fleet, so their day-ahead tool becomes relevant
exactly where our herd starts to matter.)

**And the gap they leave open is ours.** Two things their own document is explicit about:
1. **The fleet is assumed, never inferred.** Their method cannot say whether a fleet exists in a set
   of meters, cannot report a fleet's size per behaviour family, and cannot distinguish a
   price-aware device from a passive one. That is the whole of the north star.
2. **They hold the other bids fixed.** Their Limitation 3: *"existing BESS and flexible loads bid on
   the basis of the expected price differences within the day, and a changed price profile changes
   their bids"* — so the reaction of a price-aware fleet to the new price is excluded. That reaction
   is what the gated hybrid of Step 9 is about.

Their own reference [3] is the peer-reviewed version of their question — Gottfried and Müller,
*Energy Policy* 217 (2026) 115461; [9] is Fraunhofer IEE's 10–40 GW study; [10] is Frontier
Economics' long-term view, where batteries displace gas plants and the price effect is only ~1 €/MWh.

**What this changes in our own work.** Step 14's thresholds assume the market reacts only through the
reBAP. That assumption must now be stated as a limitation rather than left implicit — and it is a
*stronger* statement of our scope than the one we had: a household fleet of 371 devices cannot move
the day-ahead auction at all.

## Step 28 – the north star on REAL meters: precision, recall and the false-alarm rate

(`study_20_weave_detector.py`, `study_20_weave_portfolios.py`, `study_20_weave_figures.py`; Mac run 14 Dec 2026)

Step 26 asked whether the model finds real batteries and answered **no** on the StoreNet's 20
tariff-driven batteries. Step 27 asked how many homes the method needs and answered 1,238. This step
asks the question the project is actually about, on real meters, in a real market, with a known truth:
**can the model find price-aware charging, and how accurately?**

### The setup

| piece | what it is |
|---|---|
| meters | the Weave smart-meter data (GB), 2024-10-01 to 2024-12-31: 124,305 LV feeders, 49,045 secondary substations with 80+ days of data |
| the portfolio | one secondary substation (its LV feeders together) — the same unit as the German study's 26 feeders. A random sample of 81 substations, **65 of them residential** (no single feeder may carry more than 60 % of the load) |
| the price | the GB day-ahead price (EMBER), held on the 15-minute grid |
| the solar term | **estimated from the meters** — each feeder's own midday depression, the portfolio's term is their sum. Safe here because the Oct–Dec 2024 market's cheapest hours are at night (66 % of them; 89 % in January) while the sun is at midday, so the solar estimate cannot swallow the fleet. (In the summer-2026 window the cheap hours are in the afternoon — 11 % at night — and that would need an exogenous forecast instead) |
| the devices | the MCS register's median UK household battery: **6.9 kWh / 3.68 kW**. With the German assumption (10 kWh / 5 kW) a fitted count overstates the truth by about a third |

The four arms, all on the same real portfolio (254 meters):

- **A** the real meters alone — whatever the model claims here is a **false alarm**;
- **B** + 20 **flat-rate** batteries (they charge in the same fixed night window every night, because that is what a flat/night tariff says) — the batteries the model must **not** claim;
- **C** + 20 **price-aware** batteries (they charge in the day's cheapest hours, so their charging moves with the price) — the target, with the truth known exactly;
- **D** + both fleets and 10 EVs (9.35 kW) — the two classes counted separately.

### The result: the model finds the price-aware batteries and misses the flat-rate ones

| class | really there | the model found | on which family |
|---|---|---|---|
| **price-aware batteries** | 20 | **19.0** | the price-aware family (`cheapest_n`) |
| **flat-rate batteries** | 20 | **0.3** | no battery family at all (the price-aware family: exactly 0) |
| **EV chargers** | 10 | **11.1** | the EV family (`ev_cheapest_fleet`) |

So **recall on the price-aware batteries is 95.1 %**, the flat-rate baseline is **not claimed**
(0.3 devices out of 20 injected; the price-aware family exactly 0), and the vehicle class is
separated cleanly — the same "count them separately" answer the north star
asked for. The figure is `outputs/study_20_weave_detector/weave_detector.png`.

### The false-alarm rate, and the gate

Over the **65 real residential portfolios** the model's claimed fleet is small: the median portfolio
claims **0.8 devices** and the largest claims **4.6** — the counts are not zero, and one
non-residential substation (a single feeder carrying 99 % of its load) produced 2,709 phantom
devices, which is why the residentiality filter exists.

The **gate** is the supplier's real decision. Taking the threshold from the real portfolios alone
(the largest daily signal any of them produced: 0.0773 kW per home). The denominator is the
**4,160 scored days** — the 29 warm-up days per portfolio have no signal yet (the fit has no
training window), so they were never scored and are not counted as non-firing days:

| | days | fired | false alarms |
|---|---|---|---|
| the portfolio with the fleet (arm D) | 64 | **21** | – |
| the 65 real portfolios | 4,160 | 0 | **0** |

**precision 1.000, recall 0.328, F1 0.494** at that operating point: no ordinary portfolio ever
fires, but the fleet's portfolio clears the threshold on only a third of its days. One notch
looser (the 99th percentile of the real portfolios, 0.0516) it becomes precision 0.604,
recall 1.000, F1 0.753 — so the operating point is a choice, and it is stated rather than tuned
away.

**A correction to this table.** The first version of it read *precision 1.000, recall 1.000,
F1 1.000*, and that number was an artefact of a unit error, not a property of the method. The
Weave settlement periods are Wh per **half hour**, and the pipeline's `y` is a **power**, so the
energy has to be divided by the period's duration; the code divided by 1e6 and stopped, which
left every real `y` at **half** its true power. The threshold comes from the real portfolios, whose
signal is built from their own meters, so it halved with them (0.0386 → 0.0773); the *treatment*
arm's signal is set by the **injected** fleet, which was already at the true scale, so it barely
moved. The old table therefore compared a half-scale threshold against a full-scale treatment
signal. Corrected, the two arms are finally on the same footing, and the separation is real but
much less comfortable than the old headline claimed: on the 40 real night chargers the
price-following signal fires on 5 of 40 and the flat-rate signal on 16 of 40 — the same counts as
before, because a signal and a threshold measured on the same population scale together.

**Two more defects found while verifying that table.**

*The gate's denominator counted days that were never scored.* The signal is NaN on the 29
warm-up days per portfolio (the fit has no training window yet), so those days cannot be
false alarms; counting them as if they had been scored and not fired understated the rate. The
denominator is the **4,160 scored days**, and the false-alarm rate at the 99th percentile is
**1.01 %** of them, not 0.69 % of 6,045. Precision, recall and F1 are unchanged — the numerators
are — only the quoted day count and the rate move.

*The Weave series carry non-physical readings.* A uint32 counter that wrapped reads 4.29e9 Wh
for a half hour, and three readings sit just below that. Where they reach a fit, the portfolio
claims hundreds of thousands of devices, and the resulting false-alarm rate looks entirely
plausible while being meaningless. The bound that catches it is physical rather than
statistical — **a portfolio cannot claim more devices than it has meters** — and the
600-portfolio sweep now checks it and raises rather than writing the artefact. The readings are
identified by a bound of **1e6 Wh**: the median half-hourly reading is 4.6e3 Wh and the 99.99th
percentile is 4.2e4, so 1e6 is ~20× the largest real reading and far below the physical maximum
(a 20 MW LV feeder over a half hour would read 3.6e7). Measured reach: 1,463 readings on 149
feeders (0.011 % of the series) and 6,817 of the population's 124,305 feeders. Step 28 does not
need the filter, because its residentiality rule skips the affected substations (the artefact
lands on the one feeder that carries the whole load); Step 29's 40 tail feeders are clean; and
Step 30's headline is unaffected — with the 9 contaminated feeders in its 599 removed, the
tail's median timing correlation is still −0.093, the null's −0.050, and the tail's maximum
still below the null's 99th percentile.

### What this does and does not establish

- **It does establish** that the method's core claim holds on real meters in a real market: a
  price-aware fleet shows up in the meters, on the right family, with the right size, and a
  flat-rate fleet does not. The solar term can be estimated from the meters, and the false-alarm
  rate can be quoted per portfolio.
- **It does not establish** a claim about *real* UK household batteries, because the 2024 Weave
  data covers **SSEN and NGED only** (Scotland and Northern England) — the battery-rich south is
  absent, and the MCS register's anonymised MPANs use a different scheme from the Weave's feeder
  IDs (measured: the intersection is empty), so no real battery can be labelled in these
  portfolios. The flat-rate baseline here is therefore **simulated**; the real flat-rate baseline
  stays the StoreNet's 20 measured batteries of Step 26, which the model correctly did not claim.
- **The portfolios are small** (median ~40 meters), so the counts are noisier than at the German
  portfolio size — Step 27's ladder applies: at 20 homes the normal forecast's residual is 38 % of
  the load, and that residual is what a false alarm is made of.

## Step 29 – the flat-rate family: the baseline the detector must see through

(`study_29_flat_rate_family.py`; Mac run 15 Dec 2026)

The price curve against the charging curve, for the 40 real Weave 2024 feeders with the
biggest price discount, says plainly that **none of them follow the price**: the correlation
between the charging block's centroid and the day's cheapest-hours centroid is −0.016 for the
ten the detector fires on and −0.092 for the thirty it does not, and every other price
statistic is ≈ 0 for both groups. What separates the two groups is dilution — the ten that
fire have 5–8 meters each, the block per home is 0.49 kW against 0.27, and the signal's
correlation with the block per home is +0.563.

So these 40 are **night chargers on a fixed window**, not price-aware batteries. That makes
them the flat-rate baseline the project needs, at scale — and it exposes a hole in the
method: the library had no family for it, so a fixed-window charger was fitted by the
*price-following* curves. In GB in Oct–Dec 2024 the night's cheapest hours and a fixed night
window coincide on **67.9 %** of days (the window takes 31 distinct shapes over 92 days), so
the two are easy to confuse.

**The family.** A battery on a flat/night tariff: it charges in a **fixed clock window every
night** — GB's Economy 7 off-peak, 23:00–07:00, a real tariff and not a window fitted to
the data — and discharges to cover the house load. The price never enters the decision, so
the family is price-independent by construction. It is **opt-in** (`flat_rate=True`), so no
pinned German number moves, and the market's timezone is now a parameter, because a family
that follows a fixed clock depends on it (the committed Step 28 study built its library in
Berlin time for a GB market; that is fixed here).

**What it does to the injection test** (the same 254-meter Weave portfolio, 20 price-aware
batteries, 20 flat-rate batteries, 10 EVs):

| arm | the price-following families | the flat-rate family | the price-following signal | the flat-rate signal |
|---|---|---|---|---|
| A: real meters only | 2.76 | 0.00 | 0.0130 | 0.0000 |
| B: + 20 flat-rate batteries | 5.67 | **7.13** | 0.0173 | **0.0253** |
| C: + 20 price-aware batteries | **22.21** | 0.00 | **0.0542** | 0.0000 |
| D: + both and the EVs | 35.23 | 7.28 | 0.0798 | 0.0255 |

So the two classes land on **separate families**: the price-aware fleet on the price-following
curves, the flat-rate fleet on the flat-rate curve, and neither family picks up the other's
fleet. Recall on the price-aware batteries is unchanged (19.32 of 20 before the family
existed, 22.21 after — the same fleet, with the EV families taking a little of it), and the
flat-rate baseline is now claimed *as flat-rate* instead of being misattributed.

(The counts here are on the **corrected** scale of Step 28's correction: the `y` is the meters'
true power, so the fitted herd is twice the device count it used to be, and every signal is
twice as large. The threshold is now **read** from Step 28's artefact rather than typed, so it
can never again be compared against a signal from a different scale.)

**And the gate has to be split.** With the family in the library the *overall* herd signal
rises on ordinary portfolios (3 of 600 above the threshold → 8 of 600), because a night
charger now produces a non-zero fleet signal. But the **price-following** signal does not
move (the median claim on the price-following families is 0.0240 in both). So the gate for
"a price-aware fleet" must be measured on the price-following curves alone — the repo
already had this split (Step 15's PRICE_FOLLOWING / PRICE_INDEPENDENT).

Measured on the 600 ordinary residential portfolios, at the threshold they set (0.07725):

| gate | fires on ordinary portfolios |
|---|---|
| the price-following signal | **3 of 600 (0.50 %)** — unchanged by the new family |
| the flat-rate signal | 4 of 600 (0.67 %) |
| the *overall* signal (what the old gate measured) | 8 of 600 (1.33 %) |

(These three counts are **invariant** to the scale correction: the threshold comes from the
real portfolios and the 600 portfolios' signals are both built from their own meters, so
both double together and the comparison does not move. The sweep is now a committed script,
`study_29_false_alarms.py`, and it reads the threshold from Step 28's artefact.)

and on the 40 real tail feeders the split says: the price-following signal fires on **5 of
40**, the flat-rate signal on **16 of 40**, and the flat-rate family claims a median of
0.49 devices (41.72 in total).

**What this changes.** The project can now say *which kind* of charger it found, not just
that something is there — which is the north star's "differentiation" half. And the Weave
2024 population turns out to be mostly the flat-rate baseline: the honest reading of the
2024 data is that GB household charging at scale is **not** price-aware.


## Step 29c – the fixed-window EV family and its physical energy gate

(`study_29_flat_rate_family.py`, `study_29_false_alarms.py`; Mac run 15 Dec 2026)

Step 29 added the *battery's* flat-rate family: a battery on a night tariff, charging in a
fixed window because the TARIFF says so. The same thing happens to a CAR, and it is the
commoner case: a car on a fixed overnight schedule charges whether or not the price is doing
anything. This step adds that family — `ev_flat_rate` — and the mechanism that makes it
detectable at all.

**The family.** A unidirectional, charge-only curve: positive overnight charging power,
strictly zero in the day, at a standard charger size, starting at a local hour spread across
a window and running for a fixed duration. It is parameterized in the market's local time,
because a fixed-clock family depends on it. It is **opt-in** (`ev_flat_rate=True`), so the
default library — and every pinned German number — is unchanged; a test asserts that every
existing column is byte-identical when the family is added.

**Why it needs a different gate.** The price-following families are gated by a *signal
threshold*: their curves are not collinear with the 288-slot calendar, so a claim above the
threshold is a claim the meters support. The fixed-window EV family **is** collinear with
that calendar: its overnight block sits inside the calendar's span, so the fit can put
weight on the curve without the meters showing any overnight charging at all — a phantom
claim. A threshold cannot separate the two, because the phantom and the real thing produce
the same signal.

So this family is gated on the **meters**, not on a threshold. Two conditions:

1. **Energy conservation.** The energy the portfolio actually shows in the charging window
   must reach at least half the energy the claim implies. The device's nightly energy is
   **derived from the curve**, not typed, so the bound follows the charger size and the
   charging duration automatically.
2. **Magnitude.** More than one device, so a single appliance cannot trigger a fleet claim.

The measured energy is the **excess over the portfolio's own ordinary load** in that window —
the charging block isolated the way Step 30 isolates it. Without that subtraction the
household's own night load would satisfy the gate for every portfolio and the gate would
never bind.

The gate applies to this family **alone**. The price-following families keep their own
signal threshold, and the tests assert that the gate is not reachable from the
price-following path.

**Where the family must sit, and why it is fitted on its own.** A fixed overnight window
is *inside* the 288-slot calendar's span: the calendar can represent any fixed window
with a non-negative weight, so the EV curve and the calendar are collinear by
construction. Three things were measured before the design was fixed.

*The family cannot join the shared fit.* Fitting the EV curve inside the shared fit
moves the pinned price-aware numbers — the placebo arm's price-family claim goes
**2.755 → 2.109** and the price-aware arm's **22.208 → 21.490**. The zero-regression
guardrail forbids it, so the EV family is fitted **on its own**, and the price-aware
numbers are untouched by construction.

*The claim must be isolated from the ordinary load.* The 288-slot calendar is penalised
in the ridge while the extra library columns are not, so an unpenalised column inside it
soaks up the calendar's regularisation bias. The bidirectionality of the battery
families protects them — a flat-rate battery that discharges in the day cannot simply
absorb a positive night bump — but a **charge-only** EV curve can, and it does: fitted
to the raw load it claims **23.6 devices on the placebo arm** of the injection test,
where the meters show **10.7 kWh** of night charging, i.e. **0.37 devices' worth**. That
is a ridge artefact, not a device count. Removing the portfolio's own ordinary load
first (each day's average power subtracted, the same isolation Step 30 uses) brings the
same placebo arm's claim to **0.108 devices**, which is the right order of magnitude.

*The window must be the real one.* The excess energy of the 40 real night chargers, by
local hour, peaks at **01:00** and holds **93.9 %** of its total inside 23:00–07:00
(GB's Economy 7 off-peak) against **89.3 %** inside 00:00–06:00. So the measured window
is the **23:00–07:00** one, and the family's own window (00:00–02:00 start, 4 hours)
sits inside it.

**The device's nightly energy is derived, not typed**: from the library curve's own
daily integral, so it follows the charger size and the charging duration. At the
standard 7.35 kW and 4 hours it is **29.13 kWh** a night.

**What the gate does, measured.** On the **40 real night chargers** the gated family
fires on **36 of 40**; the raw claim has a median of **1.824 devices** and the measured
night energy a median of **83.4 kWh**, so the claim and the meters agree to within a
factor of about one. All 40 pass the energy condition and **36 of 40** pass the
magnitude condition (> 1 device) — the four that do not are the feeders whose block is
too small to be a fleet.

On the **600 ordinary portfolios** the same gate fires on **21 of 600 (3.50 %)**. That
rate is higher than the price-following gate's **3 of 600 (0.50 %)**, and the reason is
visible in the artefact: on an ordinary portfolio the raw claim has a median of
**0.0064 devices** — essentially nothing — so the **energy condition passes on all 600**
and the gate is decided entirely by the **magnitude condition**, which passes on 21.
The two gates therefore fail differently, and the honest reading is that this family
detects a fixed-window overnight block at a **3.5 %** false-alarm rate against the
price-following gate's **0.5 %**: less specific, and stated as such.

**The existing gates did not move.** The price-following false-alarm rate is **3 of
600 (0.50 %)**, the flat-rate one **4 of 600 (0.67 %)** and the overall signal **8 of
600 (1.33 %)** — identical to the committed values, and all 15 pre-existing columns of
the false-alarm artefact are byte-for-byte unchanged. The price-aware recovery on the
Weave detector is also untouched: **19.0107** of 20 price-aware batteries and
**11.1121** of 10 EVs.

**What the gate cannot do, stated plainly.** On the injection test the family also
fires on the arms that contain **flat-rate BATTERIES** (arm B) and **price-aware
batteries** (arm C) — the arms that contain no cars at all. The reason is physical, and
it was measured rather than guessed: on the isolated series the battery's *discharge* is
clipped away, so a night-tariff battery's charging block and a car's are the same
signal, and no threshold on that signal can separate them. Adding the flat-rate curve
as a competing regressor does **not** help (the claim moves from 1.992 to 2.176 and the
verdict is unchanged), because the competition happens after the clipping.

So the honest reading is: **the gated EV family detects a fixed-window overnight
CHARGING BLOCK, and it does not by itself attribute that block to a car rather than to
a battery.** Attributing it needs the family that *discharges* in the day — the
bidirectional `flat_rate_fleet` curve — which is why the two families are reported
side by side rather than merged, and why the gate is deliberately limited to the
collinear family. A third condition (a daytime-discharge check) would separate them,
but it is not part of the specified gate and is not claimed here.

## Step 30 – the population timing test: does ANY Weave feeder follow the price?

(`study_30_population_timing.py`; Mac run 15 Dec 2026)

Step 29 showed that the 40 feeders with the largest price discount do not follow the price.
40 is small, and the whole claim rests on it, so this step runs the same test on **300 of the
population's largest price discount** and on **299 randomly drawn feeders of the same
population** (the null), on the half-hourly series.

**The statistic.** For each feeder-day, the charging block is the feeder's import **minus its
own baseline for that hour** (the median over the window), so the block is isolated from
ordinary load; its **centroid** is the excess-weighted mean hour of that block — *where* the
block sits. Against the market: the day's 4 cheapest hours and their centroid — *when* the
cheap window is. Over the 92 days, the **timing correlation** says whether the block moves
with the market. A fixed-window charger does not (the market's window slides off it); a
price-follower's block moves with it.

The market's cheap window does move: its centroid travels **4.53 h** (std) and takes 31
distinct shapes over the window, so there is real movement to follow.

**The result.**

| group | n | the timing correlation (median) | 10 % | 90 % | the night share | the price discount |
|---|---|---|---|---|---|---|
| the tail (the largest price discount) | 300 | **−0.093** | −0.215 | +0.034 | 0.659 | **+0.118** |
| the null (random feeders) | 299 | −0.050 | −0.169 | +0.105 | 0.224 | −0.079 |

**Not one feeder in the tail follows the price.** The tail's strongest timing correlation is
**+0.193**, and **0 of 300** reach the null's 99th percentile (+0.233) while the null itself has
one feeder above +0.30. The tail's charging blocks are *less* price-tracking than ordinary
feeders' — and their timing correlation is *negative*, which is what a fixed window does when
the market's window slides away from it.

So the tail's +12 % price discount comes entirely from **when** the chargers run (the night's
cheapest hours, which is where a night tariff points) and not from **following** the price.

**What this settles.** Across 120,209 Weave feeders with 60+ days of Oct–Dec 2024 data, the
largest 300 price discount earners, tested on half-hourly meters against the market's own
window: **there is no evidence of price-following charging in the GB 2024 data at all.** The
population's night charging is tariff-driven. That is a strong negative, and it is the right
one to have measured before the portfolio deadline: the flat-rate baseline is large and the
price-aware case is not there to be found.

**What it does not say.** Absence of price-following at *feeder* level is not absence at
*household* level: a Weave feeder aggregates ~40 meters, so one 3.68 kW battery is ~0.1 % of
its load. The blocks that are visible at feeder level (15–75 kW) are many devices at once. A
single household battery on a dynamic tariff would be invisible in this data whatever its
behaviour — so this test bounds what is *detectable* here, not what exists.


## Step 31 - the balancing group at fleet scale: what an unplanned herd costs at the real reBAP
(`study_31_balancing_group.py`)

Steps 28-30 established that the detector works on real meters. They did not answer the
supplier's question: **if a fleet follows the price and my forecast does not know it, what
does that cost me?** This step prices it, at the real German reBAP.

**The setup.** The group is the repo's German portfolio - the 26 FeederBW feeders, 1,238
homes - whose real load is shifted onto the 2025-26 calendar, so it meets the real 15-minute
day-ahead prices and the real reBAP (38,020 quarter-hours, 396 days). A herd of **300 or 400
price-aware devices** is added to it (peak **1.28 MW** and **1.72 MW**). Three forecasts of the
same group:

| arm | what it knows | imbalance MWh/yr | exposure EUR/yr |
|---|---|---|---|
| baseline (no prices) | its own meters, no price knowledge | 2,094 | 105,164 |
| fleet-aware (our model) | the herd scheduled into the Fahrplanmeldung | 837 | 41,506 |
| oracle (herd known) | the herd's true reaction, added exactly | 498 | 24,181 |

(The rows are the 400-device case; the 300-device case is in the artefact.)

**The fleet's own part.** The portfolio's total error is mostly the household base load, so
the study separates the fleet's contribution from it. The fleet alone opens a schedule gap of
**1,964 MWh** a year and **99,212 EUR** of reBAP exposure, of which **22.8 %** falls in the
day's four cheapest hours - the window the herd charges in. (The German cheap window is a
*night* window: solar makes midday expensive, so the 4 cheapest hours of the day-ahead price
sit at night and around midday edges.)

**What scheduling the fleet is worth.** Putting the herd into the Fahrplanmeldung removes
**1,257 MWh** and **63,658 EUR** of the portfolio's exposure a year; knowing the herd exactly
removes 1,596 MWh and 80,983 EUR. The per-device figure is **6.66 MWh per device per year**
of imbalance avoided - the same quantity Step 18 measured at the market level.

**The pricing assumption, stated.** The exposure is priced with the merit-order curve fitted
on this very market: **0.1166 EUR/MWh per MW** on the short side, **0.1309** on the long side,
with the NRV-Saldo observed between **-2,664 and +2,544 MW**. That curve is now a committed
artefact (`outputs/study_31_balancing_group/spread_curve.csv`), not a number in a log file.

**Read the euros as exposure.** A price-following herd the supplier does not plan for leaves
the portfolio off in the direction that currently helps the grid, so at today's reBAP a
*better* forecast earns less - the oracle included. The signed cost of the 400-device baseline
is **-5,505 EUR/yr**, i.e. a gain, while the exposure is 105,164 EUR. The exposure is the
money at stake whatever the sign; the signed number is luck.

**What this does not settle.** The herd's size and behaviour are modelled; the load, the
prices and the imbalance are measured. And the balancing group here is the supplier's own
portfolio, not a network: what a *national* herd does to the price is Step 25's question, and
its answer is that the feedback starts to matter at about 25,000 unplanned devices.

## Open methodological points
- Steps 1–5 use one strategy for all devices (maximum herding); Step 6 uses a four-strategy mix.
- The virtual-battery model shares the simulator's strategy family; strategies outside that
  family need testing (held-out test is a first step, not a full answer).
- The unplanned share is an assumption (50 % / 100 %), not measured.
- Linear extension of the reBAP curve beyond observed imbalances.
- Shape of the curve near zero (`step_sensitivity.py`, 50 % unplanned): quarter-hours where the
  added fleet makes the grid cross zero are only 0.9–10 % of quarter-hours but carry 29–53 % of
  the reBAP shift (38 % at 100,000 batteries). Replacing the step with one smooth curve changes
  the supplier's cost by at most 2.4 EUR per battery per year, because the smooth curve is also
  steep around zero. So the results depend on reBAP changing sharply near zero, but not on
  whether that change is modelled as a step or a steep ramp.
- Baseline choice matters: report savings against the best realistic simple baseline
  (2-day persistence), not against blind.
