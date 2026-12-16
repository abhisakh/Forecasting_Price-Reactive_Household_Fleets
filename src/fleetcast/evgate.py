"""The physical energy gate for the fixed-window EV family.

The `ev_flat_rate` family (a car on an overnight SCHEDULE) is COLLINEAR with the
288-slot calendar the normal forecast already uses: a fixed overnight block sits
inside the calendar's span, so the fit can put weight on the curve without the
meters showing any overnight charging at all. That is a phantom claim, and it is
why this family - and only this family - is gated.

Two conditions, both physical, both about the METERS rather than about the fit:

  1. ENERGY CONSERVATION. The energy the meters actually show in the charging
     window must be able to account for the devices the fit claims. A claim of N
     devices implies N * device_nightly_kwh of charging energy a night; the gate
     requires the measured night energy to reach half of that, because a charger
     that misses its window on some nights still shows most of its energy.

  2. MAGNITUDE. More than one device, so a single appliance cannot trigger a
     fleet claim.

The measured energy is the EXCESS over the portfolio's own ordinary load in the
same window - the charging block on its own, isolated the way Step 30 isolates
it. Without that subtraction the household's own night load would satisfy the
gate for every portfolio and the gate would never bind.

The device's nightly energy is DERIVED from the curve, not typed: it follows the
charger size and the charging duration, so a different charger scale scales the
gate with it.

The gate is deliberately a SEPARATE function from the price-following path: the
price-aware families are gated by their own signal threshold, and must not be
touched by this one.

All the maths lives here; the study scripts call it.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import numpy as np
import pandas as pd

# The fraction of the implied energy the meters must actually show. A charger that
# misses its window on some nights still shows most of its energy, so the bound is
# on the measured side: half the implied energy must be there.
ENERGY_FRACTION = 0.5

# More than this many devices, so one appliance cannot trigger a fleet claim.
MIN_DEVICES = 1.0


def device_nightly_kwh(curve_kw: pd.Series) -> float:
    """The energy ONE device puts in a night, from the family's own curve.

    The curve is the average device in kW, so its daily energy integral is the
    device's nightly energy. Deriving it here rather than typing a constant means
    the gate follows the charger size and the charging duration automatically: a
    different curve gives a different bound, with no second place to update.
    """
    daily = curve_kw.resample("D").sum() * 0.25     # kW * 0.25 h -> kWh per day
    return float(daily.mean())


def charging_hours() -> tuple[int, ...]:
    """The local clock hours the family's window covers.

    Derived from the family's own constants rather than written out again, so the
    gate always measures the window the curve actually charges in.
    """
    from .foreign import EV_FLAT_DURATION_H, EV_FLAT_START_HOURS
    lo, hi = EV_FLAT_START_HOURS
    last = int(np.ceil(hi + EV_FLAT_DURATION_H))
    return tuple(range(int(lo), max(last, int(lo) + 1)))


# The window the GATE measures. The family's own window is 00:00-06:00, but the
# charging that is actually in the meters - in GB, on a night tariff - runs from
# 23:00 to 07:00, and 93.9 % of the real night chargers' excess energy is inside
# that window against 89.3 % inside 00:00-06:00. Measuring the real window is
# what the meters show; the family's window is what the curve charges in, and
# measuring less than the meters carry would understate the charging.
NIGHT_TARIFF_HOURS = (23, 0, 1, 2, 3, 4, 5, 6)


def measured_night_energy(y: pd.Series, hours: tuple[int, ...] | None = None,
                           tz: str = "UTC") -> float:
    """The charging energy the METERS show in the charging window, kWh per day.

    `y` is the grid power in MW on a regular grid. The energy is the EXCESS over
    the portfolio's own ordinary load: each day's hourly energy minus that day's
    median hourly energy, clipped at zero, summed over the charging hours. The
    subtraction is what isolates the charging block from ordinary load - the same
    trick Step 30 uses to measure a feeder's night block.

    The window is given as local clock HOURS, so a window that crosses midnight
    (23:00-06:00) works: each timestamp is matched on its own local clock.
    """
    if hours is None:
        hours = NIGHT_TARIFF_HOURS
    loc = y.index.tz_convert(tz)
    hour = np.asarray(loc.hour)
    day = pd.factorize(loc.normalize())[0]
    # MW * 0.25 h -> MWh per quarter-hour, accumulated into the (day, hour) cell
    q = pd.Series(y.to_numpy() * 0.25, index=pd.MultiIndex.from_arrays([day, hour]))
    hourly = q.groupby(level=[0, 1]).sum().unstack(level=1)   # MWh per hour
    on = [h for h in hours if h in excess_hours(hourly)]
    if not on:
        return 0.0
    # A day is usable only if the whole measured window is PRESENT. On a partial
    # day the median of the hours that ARE there can equal the charging hour
    # itself, so the day's excess collapses to zero and the day contributes
    # nothing - which would silently understate the charging rather than skip
    # the day. Those days are dropped instead.
    complete = hourly[on].notna().all(axis=1)
    if not complete.any():
        return 0.0
    hourly = hourly[complete]
    # the ordinary load: each day's median hourly energy
    base = hourly.median(axis=1)
    excess = hourly.sub(base, axis=0).clip(lower=0.0)
    # MWh per day -> kWh per day
    return float(excess[on].sum(axis=1).mean() * 1000.0)


def excess_hours(hourly: pd.DataFrame) -> list[int]:
    """The local hours a hourly-energy frame carries."""
    return sorted(int(h) for h in hourly.columns)


def ev_flat_rate_gate(claimed_devices: float, measured_night_kwh: float,
                      device_nightly_kwh: float,
                      energy_fraction: float = ENERGY_FRACTION,
                      min_devices: float = MIN_DEVICES) -> dict:
    """Gate a claim on the `ev_flat_rate` family.

    Returns the raw claim, the gated claim, and the two conditions' verdicts, so a
    study artefact can log BOTH the raw and the gated value: a reader must be able
    to see what the gate removed, not only what survived it.
    """
    claimed = float(claimed_devices)
    measured = float(measured_night_kwh)
    implied = claimed * float(device_nightly_kwh)
    energy_ok = bool(measured >= energy_fraction * implied)
    magnitude_ok = bool(claimed > float(min_devices))
    return {
        "claim_ev_flat_rate_raw": claimed,
        "claim_ev_flat_rate_gated": claimed if (energy_ok and magnitude_ok) else 0.0,
        "measured_night_kwh": measured,
        "implied_nightly_kwh": implied,
        "ev_flat_rate_energy_ok": energy_ok,
        "ev_flat_rate_magnitude_ok": magnitude_ok,
        "ev_flat_rate_fires": bool(energy_ok and magnitude_ok),
    }


def detect_ev_flat_rate(y: pd.Series, data, curve_kw: pd.Series, tz: str,
                        hours: tuple[int, ...] | None = None) -> dict:
    """Detect the fixed-window EV family on a portfolio, then gate it physically.

    The family is fitted ON ITS OWN: the joint forecast is run with the single
    `ev_flat_rate` column as the only extra regressor. That is deliberate. The
    fixed-window curve sits inside the 288-slot calendar span, so putting it into
    the SHARED fit would make it compete with the price-following families for the
    same overnight signal - and would move the price-aware numbers this project
    has pinned. Fitting it separately keeps every existing measurement exactly as
    it was, and asks the question the family is actually for: after the normal
    forecast has taken the ordinary load, how many fixed-window EV chargers does
    the residual overnight pattern support?

    Two details make the claim a DEVICE COUNT rather than a ridge artefact:

      - The fit runs on the ISOLATED load: the portfolio's own ordinary load is
        removed first, so the household's night load does not inflate the claim.
        Without that, the unpenalised EV column soaks up the 288-slot calendar's
        regularisation bias and claims tens of devices on a portfolio with no
        charging at all.
      - The claim is then gated on the METERS (see `ev_flat_rate_gate`), because
        the fit alone cannot tell a real overnight block from the calendar
        absorbing one.
    """
    from . import realstudy as rs
    extra = curve_kw.to_numpy()[:, None] / 1000.0     # kW per device -> MW per device
    isolated = isolate_ordinary_load(y, tz=tz)
    _, W = rs.joint_forecast(isolated, data, extra, nonneg=True)
    scored = W.iloc[rs.WARMUP_DAYS:]        # the same warm-up the studies use
    claimed = float(scored[0].median()) if len(scored) else 0.0
    measured = measured_night_energy(y, hours=hours, tz=tz)
    out = ev_flat_rate_gate(claimed, measured, device_nightly_kwh(curve_kw))
    out["claim_ev_flat_rate"] = out["claim_ev_flat_rate_gated"]
    out["device_nightly_kwh"] = device_nightly_kwh(curve_kw)
    return out


def isolate_ordinary_load(y: pd.Series, tz: str = "UTC") -> pd.Series:
    """The portfolio's load with its own ordinary load removed.

    Each day's total energy is spread evenly over that day's quarter-hours and
    subtracted, so what is left is the load ABOVE the day's own average level: a
    charging block stands out and the household's baseline disappears. The
    subtraction is per day, so a portfolio that draws more on a cold day does not
    have its charging block inflated by the cold.

    This is the same isolation Step 30 uses to measure a feeder's night block.
    """
    loc = y.index.tz_convert(tz)
    day = pd.factorize(loc.normalize())[0]
    q = pd.Series(y.to_numpy() * 0.25, index=pd.Index(day))
    day_energy = q.groupby(level=0).sum()                 # MWh per day
    n_q = q.groupby(level=0).size()                       # quarter-hours in that day
    # the day's average POWER in MW: its energy over the hours it covers. This is
    # what y is in, so it is what can be subtracted from it.
    avg_power = day_energy / (n_q * 0.25)
    base = pd.Series(avg_power.reindex(day).to_numpy(), index=y.index)
    return (y - base).clip(lower=0.0)
