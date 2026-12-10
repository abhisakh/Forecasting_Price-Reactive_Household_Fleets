# Findings so far (revised 9 Dec 2026)

Every number below is printed by the script named next to it. Unless stated otherwise:
market data 1 Oct 2025 – 31 Oct 2026; settlement over the **366 days from 31 Oct 2025**
(the first 30 days are a warm-up for the history-based baselines); values are EUR per
battery per year, positive = cost to the supplier.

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

## Step 9 – Study C: real feeders + simulated price layer (`study_c_real_feeders.py`, 10 Dec 2026)
Real household load, rooftop PV, noise and self-consumption batteries of 26 FeederBW feeders
(1,238 homes, Apr 2023 – Mar 2025; 1.2 % of feeder quarter-hours gap-filled from the same
feeder's past). Only the price-steered layer is simulated, driven by the real hourly prices of
the same days (two-way, cheapest-n / threshold / staggered; no simulated self-consumption, as
the real one is in the data). The supplier's normal forecast is learned from the meters
(calendar × day type, national day-ahead PV forecast, temperature; 56 days up to D−2; no prices).
Workspace run without scikit-learn; gradient boosting and hybrid B follow on the Mac.

MAE in kW per home (herd cost = MAE with herd − MAE without herd, same forecaster):

| Forecaster | Real only | + 80 steered batteries | herd cost removed | + 371 (30 % of homes) | herd cost removed |
|---|---|---|---|---|---|
| normal forecast (no prices) | 0.043 | 0.061 | 0 % | 0.184 | 0 % |
| residual: ridge price features | 0.039 | 0.051 | 38 % | 0.140 | 28 % |
| residual: virtual battery | 0.043 | 0.056 | 27 % | 0.153 | 22 % |
| joint: normal + ridge price features | 0.043 | 0.052 | 54 % | 0.124 | 43 % |
| **joint: normal + virtual battery** | **0.043** | **0.045** | **84 %** | **0.073** | **79 %** |
| oracle (herd known) | 0.043 | 0.043 | 100 % | 0.043 | 100 % |

- **Cost of ignoring the herd on real load:** the normal forecast's error rises by 43 %
  (0.043 → 0.061) with 80 steered batteries and more than fourfold (→ 0.184) with 371.
- **Placebo passed:** on the real feeders alone the joint virtual battery learns 1.7 batteries
  on average (truth: none) and does not worsen the forecast (0.0425 vs 0.0426). The generic
  price-feature model does worsen it slightly (0.0434): it fits noise that the non-negative
  battery curves cannot.
- **Learned herd:** 67 of 80 and 308 of 371 batteries; cheapest-n is found well (139 vs 148),
  threshold devices are partly read as staggered (54 vs 111 and 115 vs 111).
- **Design lesson:** a normal forecast learned from meters that contain the herd absorbs the
  herd's average daily shape. Price models fitted afterwards on its residual recover only
  22–38 %; extending the supplier's regression by the virtual-battery curves and fitting it in
  one go recovers 79–84 %. That is also the natural product form: an add-on to the supplier's
  existing regression, not a separate model on top.
- **Held-out behaviour (371 batteries):** the joint virtual battery stays at 0.085–0.120 when
  one behaviour is missing from its curves (cheapest-n missing hurts most), still far better than
  the normal forecast (0.184).
- **Refinement (10 Dec): headroom for existing batteries.** The real batteries already use part
  of their power and energy for self-consumption inside the measured data. Scenario
  `existing_headroom` lets the price layer use only the free share (assumed 85 % in mid-winter,
  25 % in mid-summer; on average 44 of the 80 batteries active). Result: the normal forecast's
  error rises from 0.043 to 0.052 (+21 %); the joint virtual battery stays at 0.044 and removes
  84 % of that herd cost (joint ridge 59 %); it learns 37 active batteries vs 44. The ranking
  does not depend on the headroom assumption.
- **Energy check:** the simulated layer is not lossless: 80 batteries import 536 MWh and export
  484 MWh over two years (ratio 0.903 = 0.95²); a test now enforces this.
- **§ 14a EnWG dimming not modelled:** dimming only applies during actual local congestion
  (events not in the data) and never below 4.2 kW per device, so with 4–6 kW batteries it would
  trim at most a third of a few devices' charging in rare hours. Module 3 time-variable grid fees
  (fixed cheap windows that all devices share) are the more relevant extension for later.
- Caveats: hourly prices (2023–25) make the herd blockier than in today's 15-min market; the
  herd is simulated with the same behaviour families the virtual battery uses (home advantage
  remains for the herd, not for the load); no euros (reBAP on file from Oct 2025 only).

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
