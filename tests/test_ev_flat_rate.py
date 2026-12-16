"""The fixed-window EV family and its physical energy gate.

Two things can go wrong and neither shows up in a fit's output:

  - the family's SHAPE. A charge-only curve that discharges in the day, or that is
    not in the market's local time, is a different behaviour from the one it claims
    to represent - and it would still fit something.
  - the GATE. It must remove a claim the meters do not support, and keep one they
    do; and it must not touch the price-following families at all.

The unit checks below are on the library's own maths, so they run without the bulk
Weave data.

Run: python -m pytest tests -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fleetcast import evgate  # noqa: E402
from fleetcast.foreign import EV_FLAT_DURATION_H, EV_FLAT_KW, EV_FLAT_START_HOURS  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402

TZ = "Europe/London"


def _market(n_days: int = 10) -> tuple[pd.DatetimeIndex, pd.Series]:
    idx = pd.date_range("2024-10-01", periods=96 * n_days, freq="15min", tz="UTC")
    return idx, pd.Series(50.0, index=idx)


# ------------------------------------------------------------------------------ the curve
def test_the_ev_family_is_its_own_column_and_leaves_the_others_alone():
    """Zero regression: adding the family must not move any existing column."""
    idx, px = _market()
    base = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68)
    with_ev = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                                  ev_flat_rate=True)
    assert "ev_flat_rate" in with_ev.columns
    assert "ev_flat_rate" not in base.columns
    for c in base.columns:
        assert np.array_equal(base[c].to_numpy(), with_ev[c].to_numpy()), (
            f"the column {c} changed when the EV family was added")


def test_the_studies_keep_the_ev_family_out_of_the_shared_fit():
    """The EV family is fitted on its OWN; the shared fit carries the pinned numbers.

    Checking the library alone is not enough: the library can be correct while a
    study fits the EV curve INSIDE the shared fit, which moves the price-aware
    numbers the project has pinned (measured: the placebo arm's price-family
    claim goes 2.755 -> 2.109). So the STUDIES' own source is checked here.
    """
    for script in ("study_29_flat_rate_family.py", "study_29_false_alarms.py"):
        src = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        assert 'c != "ev_flat_rate"' in src, (
            f"{script} must exclude the EV family from the shared fit")
        assert "shared = list(lib_full.columns)" not in src, (
            f"{script} puts the EV family into the shared fit, which moves the "
            f"pinned price-aware numbers")


def test_the_ev_family_is_opt_in():
    """The default library must be unchanged, or every pinned German number moves."""
    idx, px = _market()
    lib = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68)
    assert "ev_flat_rate" not in lib.columns
    assert "flat_rate_fleet" not in lib.columns


def test_the_ev_curve_is_charge_only():
    """Unidirectional: never negative, zero during the day, and charging at night.

    The night part matters as much as the day part: a curve that charges
    NOWHERE satisfies "zero during the day" too, so the check must also require
    that the curve actually charges in its own window.
    """
    idx, px = _market()
    lib = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                              ev_flat_rate=True, tz=TZ)
    ev = lib["ev_flat_rate"]
    assert (ev >= 0).all(), "a charge-only curve must never be negative"
    loc = ev.index.tz_convert(TZ)
    day = ev[(loc.hour >= 6) & (loc.hour < 18)]
    assert day.max() == 0.0, f"the curve charges in the day: max {day.max()}"
    # and it must charge at night, in the family's own window
    night = ev[(loc.hour >= 0) & (loc.hour < 6)]
    assert night.max() > 0.0, (
        "the curve charges nowhere: the night hours are all zero")
    assert night.max() > 0.5 * EV_FLAT_KW, (
        f"the curve's night peak is {night.max():.3f} kW, against a charger of "
        f"{EV_FLAT_KW} kW; the fleet average cannot be far below the charger")


def test_the_ev_curve_is_in_the_market_s_local_time():
    """A fixed-clock family depends on the market's timezone.

    The same price series in two timezones must give curves that differ: if the
    curve were built in UTC, the family would charge at the wrong local hours and
    the "parameterized in local market time" claim would be false.
    """
    idx, px = _market()
    london = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                                 ev_flat_rate=True, tz="Europe/London")["ev_flat_rate"]
    berlin = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                                 ev_flat_rate=True, tz="Europe/Berlin")["ev_flat_rate"]
    assert not np.array_equal(london.to_numpy(), berlin.to_numpy()), (
        "the curve does not depend on the market's timezone")
    # and each is centred on its OWN local midnight
    for curve, tz in ((london, "Europe/London"), (berlin, "Europe/Berlin")):
        loc = curve.index.tz_convert(tz)
        assert curve[(loc.hour >= 6) & (loc.hour < 18)].max() == 0.0, (
            f"the curve is not at local night in {tz}")


def test_the_ev_curve_has_the_device_energy_it_claims():
    """The nightly energy is the power times the duration - derived, not typed.

    The value must come from the CURVE, so the check is on the FUNCTION, not on
    the number: a constant that happens to equal today's derived value would
    pass a value check and then be wrong the moment the charger size changes.
    """
    idx, px = _market()
    lib = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                              ev_flat_rate=True, tz=TZ)
    ev = lib["ev_flat_rate"]
    nightly = evgate.device_nightly_kwh(ev)
    expected = EV_FLAT_KW * EV_FLAT_DURATION_H
    assert abs(nightly - expected) / expected < 0.02, (
        f"the derived nightly energy is {nightly:.3f} kWh, the power x duration is "
        f"{expected:.3f} kWh")

    # the function must FOLLOW the curve: an arbitrary curve must give its own
    # energy, so a typed constant cannot pass. The charge is on EVERY day, because
    # the function averages the daily energy over the days.
    other = pd.Series(0.0, index=ev.index)
    first = other.index[0]
    for d in other.index.normalize().unique():
        sel = (other.index.normalize() == d) & (other.index.hour == 3)
        other[sel] = 2.0                    # 2 kW for one hour = 2 kWh a day
    assert abs(evgate.device_nightly_kwh(other) - 2.0) < 1e-6, (
        f"device_nightly_kwh returned {evgate.device_nightly_kwh(other):.4f} for a "
        f"curve carrying 2 kWh a day; it must read the curve it is given, not a "
        f"constant")


def test_the_device_energy_scales_with_the_charger_size():
    """A bigger charger must imply a bigger nightly energy, or the gate is wrong."""
    idx, px = _market()
    from fleetcast.library import LIBRARY_RANGES
    small = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                                ev_flat_rate=True, tz=TZ)["ev_flat_rate"]
    big_ranges = dict(LIBRARY_RANGES)
    big_ranges["ev_flat_kw"] = EV_FLAT_KW * 2
    big = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                              ev_flat_rate=True, tz=TZ,
                              ranges=big_ranges)["ev_flat_rate"]
    assert evgate.device_nightly_kwh(big) > 1.8 * evgate.device_nightly_kwh(small), (
        "the device's nightly energy did not scale with the charger size")


# ------------------------------------------------------------------------------ the gate
def _portfolio_with_cars(n_cars: float, base_kw: float = 0.5) -> tuple[pd.Series, pd.Series]:
    idx, px = _market()
    lib = build_fleet_library(px, pd.Series(0.0, index=idx), cap_kwh=6.9, pmax_kw=3.68,
                              ev_flat_rate=True, tz=TZ)
    y = pd.Series(base_kw / 1000.0, index=idx) + lib["ev_flat_rate"] * n_cars / 1000.0
    return y, lib["ev_flat_rate"]


def test_the_gate_measures_the_window_the_meters_actually_carry():
    """The measured window must be the night-tariff one.

    The family's own curve charges 00:00-06:00, but the charging in the meters
    runs 23:00-07:00 (GB's Economy 7). Measuring the narrower window would
    understate the charging and the gate would then reject real chargers.
    """
    assert evgate.NIGHT_TARIFF_HOURS == (23, 0, 1, 2, 3, 4, 5, 6), (
        "the gate must measure the 23:00-07:00 night-tariff window")
    # and the family's own window must sit inside it
    fam = evgate.charging_hours()
    assert set(fam).issubset(set(evgate.NIGHT_TARIFF_HOURS)), (
        f"the family's window {fam} must sit inside the measured window "
        f"{evgate.NIGHT_TARIFF_HOURS}")


def test_the_measured_energy_covers_the_family_window():
    """Energy put in at 23:00 must be counted, not lost."""
    # the index must span the window in the market's LOCAL time, and a full day
    # at that: a day whose window is incomplete is dropped, not silently counted
    idx = pd.date_range("2024-10-01 00:00", periods=96 * 3, freq="15min",
                        tz="Europe/London")
    base = pd.Series(0.0005, index=idx)                  # 0.5 MW ordinary load
    late = base.copy()
    late[idx.hour == 23] += 0.002                        # a block at 23:00
    assert (evgate.measured_night_energy(late, tz=TZ)
            > evgate.measured_night_energy(base, tz=TZ)), (
        "a block at 23:00 must be counted by the gate")


def test_a_day_with_an_incomplete_window_is_dropped_not_counted():
    """A partial day must not contribute a zero excess.

    On a day where the charging window is only partly present, the median of the
    hours that ARE there can equal the charging hour itself, so the day's excess
    collapses to zero. Counting that day would understate the charging; dropping
    it keeps the measurement honest.
    """
    idx = pd.date_range("2024-10-01 00:00", periods=96 * 3, freq="15min",
                        tz="Europe/London")
    base = pd.Series(0.0005, index=idx)
    with_block = base.copy()
    with_block[idx.hour == 23] += 0.002
    full = evgate.measured_night_energy(with_block, tz=TZ)
    # the same block, but the last day is cut in half: its window is incomplete
    cut = with_block.iloc[:-48]
    partial = evgate.measured_night_energy(cut, tz=TZ)
    assert partial > 0.0, "the complete days must still be measured"
    assert abs(partial - full) / full < 0.5, (
        f"dropping the incomplete day changed the measurement from {full:.3f} to "
        f"{partial:.3f}; a partial day must be dropped, not counted as a zero")


def test_the_gate_keeps_a_claim_the_meters_support():
    y, curve = _portfolio_with_cars(3.0)
    nightly = evgate.device_nightly_kwh(curve)
    measured = evgate.measured_night_energy(y, tz=TZ)
    g = evgate.ev_flat_rate_gate(3.0, measured, nightly)
    assert g["ev_flat_rate_fires"], (
        f"the gate rejected a claim the meters support: measured {measured:.2f} kWh, "
        f"implied {g['implied_nightly_kwh']:.2f} kWh")
    assert g["claim_ev_flat_rate_gated"] == 3.0


def test_the_gate_rejects_a_claim_the_meters_do_not_support():
    """The phantom case: the fit claims devices, the meters show no night charging."""
    _, curve = _portfolio_with_cars(0.0)
    nightly = evgate.device_nightly_kwh(curve)
    g = evgate.ev_flat_rate_gate(4.0, 0.0, nightly)
    assert not g["ev_flat_rate_fires"], "the gate let a phantom claim through"
    assert g["claim_ev_flat_rate_gated"] == 0.0
    assert g["claim_ev_flat_rate_raw"] == 4.0, "the raw claim must still be logged"


def test_the_gate_rejects_a_single_appliance():
    """One device is an appliance, not a fleet."""
    _, curve = _portfolio_with_cars(0.0)
    nightly = evgate.device_nightly_kwh(curve)
    g = evgate.ev_flat_rate_gate(1.0, 1e9, nightly)   # the energy is there, the count is not
    assert not g["ev_flat_rate_magnitude_ok"]
    assert not g["ev_flat_rate_fires"]
    # and just above the threshold it passes
    g2 = evgate.ev_flat_rate_gate(1.01, 1e9, nightly)
    assert g2["ev_flat_rate_magnitude_ok"]


def test_the_gate_needs_half_the_implied_energy():
    """The bound is 50 % of the implied energy, not all of it."""
    _, curve = _portfolio_with_cars(0.0)
    nightly = evgate.device_nightly_kwh(curve)
    implied = 4.0 * nightly
    assert evgate.ev_flat_rate_gate(4.0, implied * 0.5, nightly)["ev_flat_rate_energy_ok"]
    assert not evgate.ev_flat_rate_gate(4.0, implied * 0.49, nightly)["ev_flat_rate_energy_ok"]


def test_the_gate_logs_both_values():
    """The raw and the gated claim must both be in the artefact."""
    _, curve = _portfolio_with_cars(0.0)
    g = evgate.ev_flat_rate_gate(5.0, 0.0, evgate.device_nightly_kwh(curve))
    for k in ("claim_ev_flat_rate_raw", "claim_ev_flat_rate_gated", "measured_night_kwh",
              "implied_nightly_kwh", "ev_flat_rate_energy_ok",
              "ev_flat_rate_magnitude_ok", "ev_flat_rate_fires"):
        assert k in g, f"the gate must log {k}"


def test_the_measured_energy_isolates_the_charging_from_the_ordinary_load():
    """Ordinary load alone must not register as charging energy."""
    idx, px = _market()
    y = pd.Series(0.0005, index=idx)          # 0.5 kW of ordinary load
    measured = evgate.measured_night_energy(y, tz=TZ)
    assert measured < 1e-6, (
        f"ordinary load registered as {measured:.4f} kWh of night charging")


def test_the_isolation_removes_the_ordinary_load_and_keeps_the_block():
    """The isolation subtracts the day's average POWER from a POWER series.

    A unit slip here is invisible: subtracting an energy (MWh) from a power (MW)
    gives a series that still looks plausible. So the check is on the RESULT: a
    flat load must vanish, and a block on top of it must survive.
    """
    idx = pd.date_range("2024-10-01", periods=96, freq="15min", tz="UTC")
    flat = pd.Series(0.0005, index=idx)          # 0.5 MW of ordinary load
    iso = evgate.isolate_ordinary_load(flat, tz="UTC")
    assert iso.max() == 0.0, (
        f"a flat load must isolate to nothing, but it left {iso.max():.6f} MW")
    # a 1 kW block for one hour on top of the same base
    blocked = flat.copy()
    blocked[idx.hour == 2] += 0.001
    iso2 = evgate.isolate_ordinary_load(blocked, tz="UTC")
    assert iso2.max() > 0.0005, "the charging block must survive the isolation"
    assert iso2.max() < 0.001, (
        f"the isolated block is {iso2.max():.6f} MW; it must not exceed the block "
        f"itself (0.001 MW) by more than the day's average power")


def test_the_isolation_is_per_day():
    """A day that draws more must not have its charging block inflated."""
    idx = pd.date_range("2024-10-01", periods=96 * 2, freq="15min", tz="UTC")
    y = pd.Series(0.0005, index=idx)
    y[idx.day == 2] *= 2.0                        # the second day draws double
    iso = evgate.isolate_ordinary_load(y, tz="UTC")
    day1 = iso[:96].max()
    day2 = iso[96:].max()
    assert abs(day1 - day2) < 1e-9, (
        f"the two days differ ({day1:.6f} vs {day2:.6f}); the baseline is per day, "
        f"so a louder day must not carry more of its own average into the block")


def test_the_measured_energy_matches_what_was_put_in():
    """Two cars charging must show roughly twice one car's energy."""
    y2, curve = _portfolio_with_cars(2.0)
    measured = evgate.measured_night_energy(y2, tz=TZ)
    nightly = evgate.device_nightly_kwh(curve)
    # The measured figure is the EXCESS over the day's ordinary load, so it is at
    # most the energy that was put in. The gate's 50 % bound covers the shortfall
    # that the excess subtraction leaves.
    assert 0.7 * 2 * nightly < measured <= 2 * nightly + 1e-6, (
        f"the measured energy {measured:.2f} kWh does not match the "
        f"{2 * nightly:.2f} kWh that was put in")


def test_the_gate_does_not_touch_the_price_following_families():
    """The gate is a SEPARATE function: it must not be reachable from the price path."""
    src = (ROOT / "src" / "fleetcast" / "evgate.py").read_text(encoding="utf-8")
    # the gate's own module must not import or call the price-following machinery
    assert "cheapest_n" not in src, "the gate module must not know about the price families"
    assert "ev_flat_rate_gate" not in (ROOT / "src" / "fleetcast" / "improvements.py").read_text(
        encoding="utf-8"), "the gate must not be called from the price-following path"
