# The dataset decision

**Date of the decision:** 14 December 2026
**Question:** which real dataset validates the north star — that a model reading household
meters can detect a hidden fleet of batteries, tell its steering behaviour apart, and
estimate its size?

**Answer, in one line:** no single public dataset can do it, and the reason is measured,
not guessed — the dataset with the real battery channels is too small and its batteries
are not price-driven, and the dataset with the right scale has no measured batteries. So
the validation uses **FeederBW as the meter substrate** and **StoreNet as the real-battery
source and the real-data specificity control**, and the remaining gap is stated openly.

---

## 1. What the north star needs from a dataset

For the claim to be testable, a dataset must supply all four of these at once:

| need | why |
|---|---|
| **scale** — enough meters that the ordinary load averages out | the detector separates the fleet from the ordinary load by what the normal forecast cannot explain; on 1,238 homes that residual is 12.8 % of the load, on 20 homes it is 38 % (Step 27) |
| **measured household battery channels** | otherwise the "is it a battery?" question has no ground truth |
| **a market price the batteries could respond to** | the whole claim is about *price-driven* steering |
| **price-driven batteries** | a tariff-driven battery is invisible to a price-response detector, by construction (Step 26) |

## 2. The candidates, and what each can actually do

### StoreNet — Dingle, Ireland, 2020 (20 households, 1-minute)

The only public dataset with **measured household battery channels**: consumption, PV, battery
charge, battery discharge and state of charge, one minute, for 20 households, each with a
3.3 kW / 10 kWh sonnen battery; ten also have 2.4 kW of rooftop PV.

Measured on it (Step 26):
- the model claims **no fleet in either arm** — 0.68 devices with the batteries present,
  0.88 with them removed; per household 0.01–0.15 devices against a truth of one battery;
- the normal forecast absorbs **95.1 %** of the batteries' grid effect, because a battery
  that charges every night is inside the calendar's mean;
- after removing the season, the surviving signal's correlation with the price is
  **−0.076** (portfolio) and **−0.027** (the ten grid-charged households): **these batteries
  are tariff-driven, not price-driven**. The raw −0.202 correlation was a seasonal artefact.

**Verdict: rejected as the primary validation dataset.** It fails on scale (20 homes, 60×
below the working point) and on the phenomenon itself (no price-driven behaviour to detect).

**Kept for two roles:**
1. **A real-data specificity control that passes** — real meters, real batteries, and the
   model correctly claims no price-aware fleet (0.68 vs 0.88 devices). A detector that fires
   on ordinary homes with ordinary batteries is worthless; this shows it does not.
2. **The source of real battery behaviour** — measured charge/discharge/SoC profiles at
   one-minute resolution, which is what a library of *real* battery shapes must be built
   from rather than only simulated ones.

### FeederBW — 26 feeders, 1,238 homes, 15-minute, 2023–2025

Real household meters at the working scale, with the real day-ahead price, the real national
PV forecast and the real feeder weather. It is the project's substrate already, and Step 27
confirms it is the right one: the normal forecast reaches **R² 0.9092** and a residual of
**12.8 %** of the load, against 38.3 % at 20 homes.

Its own batteries are real too: **552.4 kW** across 25 of 26 feeders — but every one of
them is PV-coupled (no battery without PV; the median PV/battery ratio is 2.31), so they are
*not* price-driven. Step 22 showed the consequence honestly: with real FeederBW data alone
the PV-coupled battery count is **not identifiable** (88.3 % of the PV-battery curve already
lies inside the normal forecast's feature span), and the model correctly reports **no
price-aware fleet** in that portfolio.

**Verdict: accepted as the primary validation substrate.** It supplies the meters, the
scale, the price and the PV; what it does not supply is a *price-driven* fleet, and the
portfolio's own batteries are used as a second real-data specificity control.

### Low Carbon London — 5,567 households, half-hourly, 2011–2014

Real meters, and the only public dataset with **published dynamic-price treatment labels**
(a randomised dToU vs fixed-tariff treatment, with the half-hourly band prices: 3.99, 11.76
and 67.20 p/kWh against a fixed 14.28 p/kWh). But **no batteries at all**.

**Verdict: rejected for the battery question**; it stays in the file as the price-response
evidence for ordinary load (a household's response to a tariff, not to a fleet).

### EKZ / ETH Zurich — 2,447 meters, 15-minute, open

Tariff and control labels, open access. No measured batteries.

**Verdict: rejected for the battery question.**

### Fronius / HTW Berlin — 3,808 households

A **PV-special** dataset: battery presence, power and state of charge on request. PV is the
subject, so there is no price-aware control and no price-driven battery fleet.

**Verdict: rejected** as a price-aware battery source; usable only as a battery-label or
negative-control source.

### Pecan Street

Academic access, ERCOT real-time market and storage channels. No published price-aware
household battery labels.

**Verdict: rejected** for the same reason.

## 3. The decision

**Primary validation: FeederBW.** Real meters, the right scale, the real price, the real PV
forecast. Everything in the north star is measured there.

**Real-battery source and real-data specificity control: StoreNet.** The measured battery
channels go into the library as real battery profiles; the portfolio itself is a control:
real homes, real batteries, no price response, and the model must not claim a price-aware
fleet.

**The gap, stated plainly:** *no public dataset provides a price-driven household battery at
scale.* The price-driven arm of the north star is therefore validated on the German
portfolio with price-steered batteries, and the real-battery arm on the Irish portfolio —
where the correct answer is "not detectable", with the reason measured (95.1 % absorbed,
−0.076 detrended price correlation). Nothing is claimed that the data cannot carry.

## 4. What this decision changed in the code

Working the Irish market exposed three market-specific constants that had been hard-wired
to Germany, all now parameters (backwards compatible, and the German results are
bit-identical — 73 tests pass unchanged):

| change | where | why |
|---|---|---|
| `normal_features(..., pv_scale_mw=)` and `RealData.pv_scale_mw` | `src/fleetcast/realstudy.py` | the PV column was normalised by Germany's 60,000 MW peak; in another market the normal forecast would have had no PV term at all |
| `normal_features(..., tz=)` and `RealData.tz` | `src/fleetcast/realstudy.py` | the hour-of-day masks (calendar slots, PV columns) were hard-wired to Europe/Berlin; in another market the price and the PV are misaligned with the calendar by one to two hours |
| `build_pv_battery_fleet(..., pv_per_kwp=)` | `src/fleetcast/library.py` | the PV surplus per kWp was derived from the German national PV forecast; a local measured PV profile has to be passed in |

## 5. Sources

- StoreNet: `https://gitlab.lrz.de/energy-management-technologies-public/open-data-collection`
  (fetched by `scripts/fetch_storenet.py`; the raw data is not tracked, the derived evidence
  in `outputs/study_16_storenet_model/` is).
- FeederBW: the 26 feeders of the project's own selection, `outputs/feederbw/`.
- Low Carbon London: `https://data.london.gov.uk/dataset/smartmeter-energy-use-data-in-london-households`
  and `https://github.com/groupoasys/Data_Low_Carbon_London`.
- Wholesale prices: Ember's European hourly price file (`data/external/ember/`), Germany and
  Ireland.
