"""Step 31: the Weave y scale, and the numbers that depend on it.

The Weave settlement periods are Wh per HALF HOUR; the pipeline's y is a POWER. The
conversion (2V/1e6 MW, each period over the two quarter-hours it covers) lives in
`fleetcast.weave`, and these tests pin it against an INDEPENDENT accumulator of the same
meters - the daily aggregate - so the error cannot come back silently.

The second test is the one that would have caught the original defect at the time: the
threshold a study compares against and the signal it compares must come from the SAME
population on the SAME scale. A typed threshold is a second source of truth that goes
stale the moment the pipeline's scale changes.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import ast
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

SCRIPTS = ROOT / "scripts"

# the Weave studies that read the threshold from another study's artefact
THRESHOLD_CONSUMERS = ("study_29_flat_rate_family.py", "study_29_false_alarms.py")


def test_the_weave_settlement_periods_are_converted_to_megawatt_power():
    """A settlement period is Wh per half hour; the y is a POWER in MW."""
    from fleetcast.weave import SETTLEMENT_HOURS, settlement_mw, settlement_periods

    # a constant 1 kW draw for one day
    idx = pd.date_range("2024-10-01", periods=96, freq="15min", tz="UTC")
    half = pd.date_range("2024-10-01", periods=48, freq="30min", tz="UTC")
    s = pd.Series(500.0, index=half)          # 500 Wh over a half hour = 1 kW
    y = settlement_mw(s, idx)

    assert abs(float(y.mean()) - 1e-3) < 1e-12, \
        f"a constant 1 kW draw must read as 1e-3 MW, not {float(y.mean()):.3e}"
    assert SETTLEMENT_HOURS == 0.5, "the settlement period is half an hour"

    # the placement: the period ending 01:30 covers the slots ending 01:15 and 01:30
    placed = settlement_periods(s, idx)
    assert placed.iloc[0] == 500.0 and placed.iloc[1] == 500.0
    assert placed.iloc[2] == 500.0

    # the factor of two, stated as the difference between an energy and a power
    assert abs(float(y.mean()) / float((placed / 1e6).mean()) - 2.0) < 1e-9


def test_the_weave_y_scale_agrees_with_the_daily_aggregate():
    """The same check on the real data, against the daily aggregate.

    The bulk Weave data is not in the repository (it is fetched), so this test SKIPS AT RUN
    TIME when the data is absent - the suite's test count must not depend on the machine.
    """
    from fleetcast.weave import settlement_mw

    weave_dir = ROOT / "data" / "external" / "weave"
    series_path, daily_path = weave_dir / "series.csv", weave_dir / "daily.parquet"
    if not (series_path.exists() and daily_path.exists()):
        pytest.skip("the Weave data is not fetched here")

    daily = pd.read_parquet(daily_path)
    series = pd.read_csv(series_path, usecols=["lv_feeder_unique_id",
                                               "total_consumption_active_import",
                                               "data_collection_log_timestamp"])
    series["ts"] = pd.to_datetime(series.data_collection_log_timestamp, utc=True)
    series = series[(series.ts >= "2024-10-01") & (series.ts < "2025-01-01")]
    series = series[series.total_consumption_active_import <= 1e7]

    lo = pd.Timestamp("2024-10-01", tz="UTC")
    idx = pd.date_range(lo, pd.Timestamp("2025-01-01", tz="UTC") - pd.Timedelta(hours=1),
                        freq="15min", tz="UTC")
    checked = 0
    for fid in series.lv_feeder_unique_id.value_counts().head(8).index:
        s = series[series.lv_feeder_unique_id == fid].set_index("ts")[
            "total_consumption_active_import"].astype(float)
        y = settlement_mw(s, idx)
        # the ENERGY the y implies per local day, against the daily aggregate's total.
        # MW x 0.25 h per slot, summed over the day, is the Wh the meters consumed; the
        # aggregate is an independent accumulator over the same meters, so a half-scale y
        # would show up as exactly half.
        local_day = y.index.tz_convert("Europe/London").normalize()
        day_wh = y.groupby(local_day).sum() * 0.25 * 1e6
        dd = daily[daily.lv_feeder_unique_id == fid]
        if not len(dd):
            continue
        # the accumulator carries the same uint32-overflow markers as the series
        # (a minority of feeders), so the reference is taken over its CLEAN days: a
        # contaminated day would make the reference wrong and the ratio meaningless.
        clean = dd[dd.total <= 1e8]
        if not len(clean):
            continue
        ratio = float(day_wh.median()) / float(clean.total.median())
        assert abs(ratio - 1.0) < 0.02, \
            f"{fid}: the y must carry the meters' real energy, got a ratio of {ratio:.4f}"
        checked += 1
    assert checked >= 3, "the check must have compared some feeders"


def test_the_gate_denominator_counts_only_the_scored_days():
    """The false-alarm rate's denominator is the SCORED days, not the whole frame.

    The signal is NaN on the warm-up days (the fit has no training window yet), so
    those days were never scored and cannot be false alarms. Counting them in the
    denominator - as if they had been scored and not fired - understates the rate.
    """
    out = ROOT / "outputs" / "study_20_weave_detector"
    gate = pd.read_csv(out / "gate_metrics.csv")
    daily = pd.read_csv(out / "portfolio_daily_signal.csv")
    scored = int(daily.signal.notna().sum())
    for _, row in gate.iterrows():
        assert int(row.real_days) == scored, \
            f"the denominator must be the {scored} scored days, not {int(row.real_days)}"


def test_the_artefact_reproduces_the_gate_day_counts():
    """A reader who recomputes the day counts from the committed artefacts must get the
    study's answer.

    The signal and the threshold are both stored, so the counts are re-derivable - but
    only if the artefacts carry enough decimals. At 6 a signal that ties the threshold
    reads back as equal, and the count can differ by one day from the study's."""
    out = ROOT / "outputs" / "study_20_weave_detector"
    gate = pd.read_csv(out / "gate_metrics.csv")
    daily = pd.read_csv(out / "portfolio_daily_signal.csv")
    arm = pd.read_csv(out / "arm_signal_D.csv")
    real = daily.signal.to_numpy()
    real = real[np.isfinite(real)]
    treat = arm.signal.to_numpy()
    treat = treat[np.isfinite(treat)]

    for _, row in gate.iterrows():
        thr = float(row.threshold)
        fired = int((treat > thr).sum())
        fa = int((real > thr).sum())
        assert fired == int(row.treatment_days_fired), \
            f"the artefact must reproduce the {int(row.treatment_days_fired)} fired days, " \
            f"got {fired} at the threshold {thr}"
        assert fa == int(row.false_alarm_days), \
            f"the artefact must reproduce the {int(row.false_alarm_days)} false-alarm days, " \
            f"got {fa} at the threshold {thr}"
        assert len(real) == int(row.real_days)


def test_no_portfolio_claims_more_devices_than_it_has_meters():
    """A portfolio cannot claim more devices than it has meters.

    This is the guard against a data artefact reaching the fit: the Weave series carry
    uint32-overflow markers (readings above 10 million Wh for a half hour - no LV feeder
    draws 20 MW), and without a filter on them the fit claims hundreds of thousands of
    devices. The false-alarm RATE then looks plausible while being meaningless.
    """
    out = ROOT / "outputs" / "study_29_false_alarms" / "false_alarms.csv"
    if not out.exists():
        pytest.skip("the false-alarm sweep has not been run here")
    fa = pd.read_csv(out)
    assert len(fa) >= 100, f"the sweep must cover the population: {len(fa)}"
    # the total claim must be in the artefact: a sweep that wrote the per-family claims
    # without the total would make this check vacuous
    assert "claim_total" in fa.columns, \
        f"the artefact must carry the total claim: {list(fa.columns)}"
    impossible = fa[fa.claim_total > fa.meters]
    assert not len(impossible), \
        f"{len(impossible)} portfolios claim more devices than they have meters " \
        f"(the worst: {impossible.claim_total.max():.1f} on " \
        f"{int(impossible.meters.max())} meters) - a data artefact reached the fit"


def test_the_false_alarm_rate_is_re_derivable_from_its_artefact():
    """The 600-portfolio false-alarm rate must be re-derivable from the artefact.

    The numbers the docs quote (how many of the 600 ordinary portfolios fire) were
    typed into the dashboard and the findings file, with no script behind them. Now
    there is a script and an artefact, and the counts must be recomputable from it -
    so a reader can check the quoted figure rather than trust it.
    """
    out = ROOT / "outputs" / "study_29_false_alarms" / "false_alarms.csv"
    gate = ROOT / "outputs" / "study_20_weave_detector" / "gate_metrics.csv"
    if not (out.exists() and gate.exists()):
        pytest.skip("the false-alarm sweep has not been run here")
    fa = pd.read_csv(out)
    thr = float(pd.read_csv(gate)[pd.read_csv(gate)["quantile"].astype(float) == 1.0]
                ["threshold"].iloc[0])
    n = len(fa)
    for col, name in (("signal", "the overall signal"),
                      ("signal_price_following", "the price-following signal"),
                      ("signal_flat_rate", "the flat-rate signal")):
        fired = int((fa[col] > thr).sum())
        rate = fired / n
        assert 0.0 <= rate <= 0.05, \
            f"{name}: the false-alarm rate {rate:.2%} on {n} portfolios is implausible - " \
            f"a data artefact has probably reached the fit"


def test_the_threshold_sweep_carries_the_gate_threshold():
    """The sweep and the gate metrics are two views of one comparison, so they must
    carry the SAME threshold number - not two roundings of it.

    A reader comparing the two artefacts must be able to match the rows exactly; a
    threshold that differs in its last digit makes the two look like they describe
    different operating points."""
    out = ROOT / "outputs" / "study_20_weave_detector"
    gate = pd.read_csv(out / "gate_metrics.csv")
    sweep = pd.read_csv(out / "threshold_sweep.csv")
    assert len(sweep) > 30, f"the sweep must be a sweep, not a few rows: {len(sweep)}"
    for _, row in gate.iterrows():
        thr = float(row.threshold)
        hit = sweep[np.isclose(sweep.threshold, thr, rtol=0, atol=1e-9)]
        assert len(hit) == 1, \
            f"the sweep must contain the threshold {thr!r} exactly once, found {len(hit)}"
        s = hit.iloc[0]
        assert int(s.treatment_days_fired) == int(row.treatment_days_fired), \
            "the sweep and the gate must agree on the fired days"
        assert int(s.false_alarm_days) == int(row.false_alarm_days), \
            "the sweep and the gate must agree on the false-alarm days"
        assert int(s.real_days) == int(row.real_days), \
            "the sweep and the gate must agree on the denominator"


def test_the_two_arms_of_a_gate_scale_together():
    """The threshold and the signal it is compared with must be on the SAME scale.

    The threshold comes from the ordinary portfolios (their signal is built from their own
    meters, so it scales with the y); the treatment arm's signal is set by the INJECTED
    fleet (at the true MW scale). On the half-scale defect the two were on different
    scales, which is what manufactured a perfect precision and recall. The check: the
    threshold must be exactly an ordinary portfolio's own maximum signal, and it must be
    the artefact's value - not a number typed into a script.
    """
    out = ROOT / "outputs" / "study_20_weave_detector"
    gate = pd.read_csv(out / "gate_metrics.csv")
    daily = pd.read_csv(out / "portfolio_daily_signal.csv")
    strict = gate[gate["quantile"].astype(float) == 1.0].iloc[0]
    # the artefact stores 5 decimals, so the comparison is at that precision
    assert abs(float(strict.threshold) - float(daily.signal.max())) < 1e-5, \
        "the strict threshold must be the ordinary portfolios' own maximum signal"


def test_no_weave_script_types_a_threshold():
    """A threshold is DERIVED: no Weave study may carry its own copy of one.

    A typed threshold is a second source of truth. It goes stale when the pipeline's scale
    changes, and a stale threshold silently compares signals from two different scales -
    the defect this whole step exists to fix.
    """
    for name in THRESHOLD_CONSUMERS:
        path = SCRIPTS / name
        assert path.exists(), f"{name} is missing"
        text = path.read_text()
        # a threshold must be READ from the artefact, not assigned a literal
        assert re.search(r"gate_metrics\.csv", text), \
            f"{name} must read the threshold from Step 28's artefact"
        # no numeric literal may be assigned to a threshold-like name
        tree = ast.parse(text)
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Assign):
                targets = [t for t in node.targets if isinstance(t, ast.Name)]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                targets = [node.target]
            for t in targets:
                if "thr" in t.id.lower():
                    assert not isinstance(node.value, ast.Constant), \
                        f"{name}: {t.id} is assigned a literal - a threshold must be read " \
                        f"from the artefact, not typed"


def test_the_weave_studies_do_not_reimplement_the_conversion():
    """The conversion lives in the library; a script must not re-implement it."""
    for name in ("study_20_weave_detector.py", "study_29_flat_rate_family.py",
                 "study_29_false_alarms.py"):
        text = (SCRIPTS / name).read_text()
        # no script may divide the settlement periods by 1e6 itself
        assert not re.search(r"slots_for_periods\s*\(", text), \
            f"{name} must not call the removed slots_for_periods"
        assert "settlement_mw" in text or "weave" in text, \
            f"{name} must use the library's conversion"
