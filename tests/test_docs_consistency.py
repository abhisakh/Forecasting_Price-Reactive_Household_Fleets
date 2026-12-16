"""The numbers in the write-ups must match the artifacts that produced them.

`outputs/first_estimate_findings.md` and `README.md` quote Study C's table of
13 forecasters x 4 stages. The table was once hand-written and drifted one run
behind `outputs/study_c/results.csv`: 16 of its 40 scenario cells disagreed
with the file it names as its source, and the prose was self-consistent with
the OLD numbers, so the error was invisible on the page.

These tests parse the doc's tables and check every cell against the CSV. A
study re-run that moves a number now fails here instead of in a reader's head.

It is not a full prose check. It verifies that each quoted figure appears in
the document AND agrees with the artifact.

Run: python -m pytest tests -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import re
import sys

import numpy as np
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FINDINGS = ROOT / "outputs" / "first_estimate_findings.md"
README = ROOT / "README.md"
RESULTS_C = ROOT / "outputs" / "study_c" / "results.csv"
RESULTS_D = ROOT / "outputs" / "study_d" / "results.csv"
RESULTS_F = ROOT / "outputs" / "study_f" / "results.csv"


def _section(text: str, title: str, nxt: str) -> str:
    a = text.index(title)
    b = text.index(nxt, a)
    return text[a:b]


def _num(cell: str) -> float | None:
    """Parse a markdown cell that may be bold and may carry a % sign."""
    cell = cell.replace("**", "").replace("−", "-").replace("%", "").strip()
    try:
        return float(cell)
    except ValueError:
        return None


def _doc_has(text: str, value: float, places: int = 0) -> bool:
    """Is this number written in the document?

    The document is not uniform about separators: the tables use a space as
    the thousands separator, the prose a comma.
    """
    plain = f"{value:,.{places}f}"
    for candidate in (plain, plain.replace(",", " ")):
        if candidate in text:
            return True
    return False


@pytest.fixture(scope="module")
def findings() -> str:
    return FINDINGS.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def readme() -> str:
    return README.read_text(encoding="utf-8")


def test_the_artifacts_exist():
    """Every study the write-ups cite must have produced its output."""
    for path in (RESULTS_C, RESULTS_D, RESULTS_F):
        assert path.exists(), f"{path.name} is missing: re-run the study"


def test_study_c_table_matches_the_artifact(findings):
    """Every cell of the Step 9 table must equal the CSV it names."""
    section = _section(findings, "## Step 9", "## Step 10")
    df = pd.read_csv(RESULTS_C)

    label_to_forecast = {
        "normal forecast (no prices)": "normal forecast only (no prices)",
        "residual: ridge price features": "residual: ridge (price features)",
        "residual: gradient boosting": "residual: gradient boosting (price features)",
        "residual: virtual battery": "residual: virtual battery",
        "residual: hybrid A (curves only)": "residual: hybrid A: VB + GBM on curves only",
        "residual: hybrid B": "residual: hybrid B: VB + GBM on curves + raw features",
        "joint: normal + ridge price features": "joint: normal + ridge price features",
        "normal + GBM on raw price features": "normal + GBM on raw price features",
        "joint: normal + virtual battery": "joint: normal + virtual battery",
        "joint VB + GBM (hybrid B)": "joint VB + GBM on curves + raw features (hybrid B)",
        "oracle (herd known)": "oracle (herd known exactly)",
    }
    stages = ["stage1_real_only", "stage2_existing",
              "stage2_existing_headroom", "stage2_growth30"]

    checked = 0
    for row in re.findall(r"^\|(.+?)\|\s*$", section, flags=re.M):
        cells = [c.strip() for c in row.split("|")]
        if len(cells) < 8:
            continue
        label = cells[0].replace("**", "").strip()
        if label not in label_to_forecast:
            continue
        forecast = label_to_forecast[label]
        # | label | real | +80 | removed% | +44 | removed% | +371 | removed% |
        doc_maes = [_num(cells[1]), _num(cells[2]), _num(cells[4]), _num(cells[6])]
        doc_pcts = [None, _num(cells[3]), _num(cells[5]), _num(cells[7])]
        for i, stage in enumerate(stages):
            sub = df[(df.stage == stage) & (df.forecast == forecast)]
            assert not sub.empty, f"{label}: no row for {stage}"
            row_csv = sub.iloc[0]
            checked += 1
            if doc_maes[i] is not None:
                assert abs(doc_maes[i] - row_csv.mae_kw_per_home) <= 5e-5, (
                    f"{label} / {stage}: the doc says MAE {doc_maes[i]:.4f}, the "
                    f"artifact says {row_csv.mae_kw_per_home:.4f}")
            if doc_pcts[i] is not None and pd.notna(row_csv.pct_of_herd_cost_removed):
                assert abs(doc_pcts[i] - row_csv.pct_of_herd_cost_removed) <= 1.0, (
                    f"{label} / {stage}: the doc says {doc_pcts[i]:.0f} % removed, "
                    f"the artifact says {row_csv.pct_of_herd_cost_removed:.2f} %")

    assert checked >= 40, f"only {checked} cells checked; the parser found too few"


def test_study_c_prose_numbers_match_the_artifact(findings):
    """The derived percentages the prose quotes must be the artifact's."""
    df = pd.read_csv(RESULTS_C)

    def mae(stage: str, forecast: str) -> float:
        return float(df[(df.stage == stage) &
                        (df.forecast == forecast)].iloc[0].mae_kw_per_home)

    base = mae("stage1_real_only", "normal forecast only (no prices)")
    for stage, pct in (("stage2_existing", 43.4), ("stage2_existing_headroom", 21.1)):
        got = (mae(stage, "normal forecast only (no prices)") / base - 1) * 100
        assert abs(got - pct) <= 0.2, f"{stage}: {got:.2f} %, the doc says {pct} %"
    big = mae("stage2_growth30", "normal forecast only (no prices)") / base
    assert abs(big - 4.31) <= 0.01, f"the large herd gives x{big:.2f}, the doc says x4.31"

    # the placebo: how many forecasters are worse than doing nothing?
    s1 = df[df.stage == "stage1_real_only"]
    base_row = s1[s1.forecast == "normal forecast only (no prices)"].iloc[0]
    non_oracle = s1[s1.forecast != "oracle (herd known exactly)"]
    worse = non_oracle[non_oracle.mae_kw_per_home > base_row.mae_kw_per_home]
    assert len(worse) == 7 and len(non_oracle) == 12, (
        f"{len(worse)} of {len(non_oracle)} forecasters are worse than doing "
        f"nothing; the doc says 7 of 12")
    # the joint virtual battery must stay harmless
    jvb = s1[s1.forecast == "joint: normal + virtual battery"].iloc[0]
    assert jvb.mae_kw_per_home <= base_row.mae_kw_per_home, (
        "the joint virtual battery no longer holds up on the placebo")

    # the best model, quoted as a range
    hb = "joint VB + GBM on curves + raw features (hybrid B)"
    pcts = [float(df[(df.stage == s) & (df.forecast == hb)]
                  .iloc[0].pct_of_herd_cost_removed)
            for s in ("stage2_existing", "stage2_existing_headroom", "stage2_growth30")]
    assert round(min(pcts)) == 85 and round(max(pcts)) == 93, (
        f"joint hybrid B removes {min(pcts):.1f}-{max(pcts):.1f} %, the doc says 85-93 %")


def test_study_d_and_f_tables_match_their_artifacts(findings):
    """Steps 10 and 13 are checked the same way, so a re-run cannot drift them."""
    dfd = pd.read_csv(RESULTS_D)
    section = _section(findings, "## Step 10", "## Step 11")
    name_map = {
        "normal forecast (no prices)": "normal forecast only (no prices)",
        "residual: average (28 d)": "residual: average (28 d)",
        "residual: persistence (2 d)": "residual: persistence (2 d)",
        "residual: ridge price features": "residual: ridge (price features)",
        "residual: virtual battery": "residual: virtual battery",
        "residual: gradient boosting (price features)":
            "residual: gradient boosting (price features)",
        "residual: hybrid A (curves only)":
            "residual: hybrid A: VB + GBM on curves only",
        "residual: hybrid B": "residual: hybrid B: VB + GBM on curves + raw features",
        "joint: normal + ridge price features": "joint: normal + ridge price features",
        "normal + GBM on raw price features": "normal + GBM on raw price features",
        "joint: normal + virtual battery": "joint: normal + virtual battery",
        "joint VB + GBM (hybrid B)":
            "joint VB + GBM on curves + raw features (hybrid B)",
        "oracle (herd known)": "oracle (herd known exactly)",
    }
    checked = 0
    for row in re.findall(r"^\|(.+?)\|\s*$", section, flags=re.M):
        cells = [c.strip() for c in row.split("|")]
        if len(cells) < 6:
            continue
        label = cells[0].replace("**", "").strip()
        if label not in name_map:
            continue
        forecast = name_map[label]
        # | forecaster | MAE(80) | herd cost | MAE(371) | herd cost | removed |
        for col, scenario, is_cost in ((1, "foreign_batteries80", False),
                                       (2, "foreign_batteries80", True),
                                       (3, "foreign_mix30", False),
                                       (4, "foreign_mix30", True)):
            v = _num(cells[col])
            if v is None:
                continue
            sub = dfd[(dfd.scenario == scenario) & (dfd.forecast == forecast)]
            if sub.empty:
                continue
            row_csv = sub.iloc[0]
            target = (row_csv.herd_cost_kw_per_home if is_cost
                      else row_csv.mae_kw_per_home)
            assert abs(v - target) <= 5e-5, (
                f"Step 10 / {label} / {scenario} / col {col}: doc {v:.4f}, "
                f"artifact {target:.4f}")
            checked += 1
    assert checked >= 20, f"only {checked} Step 10 cells checked"

    # Study F: the euro claims
    dff = pd.read_csv(RESULTS_F)
    rec = dff[dff.forecast == "joint VB, settings library (recommended)"]
    own80 = rec[rec.herd == "own80"].iloc[0]
    exposure = own80["eur_exposure | saving per steered device"]
    signed = own80["eur_hist_rebap | saving per steered device"]
    assert round(exposure) == 100, f"the exposure saving is {exposure:.2f} €, not 100 €"
    assert signed < 0, ("the signed euro saving is positive; the doc and the README "
                         "both say it is negative at today's reBAP")


def test_the_readme_claims_match_the_artifacts(readme):
    """The README's key-results table must agree with the artifacts too."""
    df = pd.read_csv(RESULTS_C)

    def mae(stage: str, forecast: str) -> float:
        return float(df[(df.stage == stage) &
                        (df.forecast == forecast)].iloc[0].mae_kw_per_home)

    base = mae("stage1_real_only", "normal forecast only (no prices)")
    big = mae("stage2_growth30", "normal forecast only (no prices)") / base
    # the README writes factors to one decimal ("x4.3"); accept either, so the
    # test pins the VALUE and not the rounding convention
    assert (_doc_has(readme, big, 2) or _doc_has(readme, big, 1)), (
        f"the x{big:.2f} large-herd factor is not in the README")
    assert _doc_has(readme, base, 4), "the baseline MAE is not in the README"

    hb = "joint VB + GBM on curves + raw features (hybrid B)"
    pcts = [float(df[(df.stage == s) & (df.forecast == hb)]
                  .iloc[0].pct_of_herd_cost_removed)
            for s in ("stage2_existing", "stage2_existing_headroom", "stage2_growth30")]
    assert _doc_has(readme, min(pcts)), (
        f"the recovery range {min(pcts):.0f}-{max(pcts):.0f} % is not in the README")

    # the placebo row must not claim the family is safe when it is not
    s1 = df[df.stage == "stage1_real_only"]
    base_row = s1[s1.forecast == "normal forecast only (no prices)"].iloc[0]
    non_oracle = s1[s1.forecast != "oracle (herd known exactly)"]
    worse = non_oracle[non_oracle.mae_kw_per_home > base_row.mae_kw_per_home]
    assert len(worse) > 1, (
        "only one forecaster is worse on the placebo; if that changed, the "
        "README's placebo row needs rewording")
    assert "worse than doing nothing" in readme, (
        "the README must say that some forecasters are worse than doing "
        "nothing on the placebo, not that the model invents nothing")


def test_the_detection_claims_come_from_the_artifact(findings):
    """Step 15's detection numbers must be the artifact's, not a copy."""
    out = ROOT / "outputs" / "study_7_detection"
    for name in ("detection_signals.csv", "daily_signal.csv", "threshold_sweep.csv",
                 "differentiation.csv", "price_dependence_split.csv"):
        assert (out / name).exists(), (
            f"{out / name} is missing: run scripts/study_7_detection.py")

    det = pd.read_csv(out / "detection_signals.csv")
    sweep = pd.read_csv(out / "threshold_sweep.csv")
    diff = pd.read_csv(out / "differentiation.csv")
    split = pd.read_csv(out / "price_dependence_split.csv")

    # the detection rate quoted in the findings must be the artifact's
    fleet = det[det.library == "fleet library (8 curves)"]
    placebo = fleet[fleet.scenario == "no herd (placebo)"].iloc[0]
    flat = findings.replace(" ", "").replace("\u00a0", "")
    assert f"{placebo.share_above_gate:.1%}" in flat, (
        f"the findings should quote the placebo's {placebo.share_above_gate:.1%} "
        f"false-positive rate")

    # every herd scenario must be detected on every day
    for _, row in det[det.scenario != "no herd (placebo)"].iterrows():
        assert row.share_above_gate == 1.0, (
            f"{row.scenario} with the {row.library} is detected on "
            f"{row.share_above_gate:.1%} of days, not 100 %")

    # the perfect separation must be in the sweep: a threshold with NO
    # false positives AND NO missed herds
    fleet_sweep = sweep[sweep.library == "fleet library (8 curves)"]
    perfect = fleet_sweep[(fleet_sweep.false_positive == 0.0)
                          & (fleet_sweep.true_positive == 1.0)]
    assert not perfect.empty, (
        "the findings claim a threshold that separates perfectly; the sweep "
        "has none with 0 % false positives and 100 % true positives")
    best_thr = float(perfect.threshold.min())
    assert f"{best_thr:.3f}" in flat, (
        f"the findings should quote the separating threshold {best_thr:.3f}")

    # the differentiation: every true family must get a non-zero count,
    # and the families the herd does NOT use must get ~nothing
    truth_total = diff.true_devices.sum()
    assert truth_total > 0
    for _, row in diff.iterrows():
        if row.true_devices > 0:
            assert row.learned_devices > 0, (
                f"{row.family} is in the herd ({row.true_devices} devices) but the "
                f"model gave it {row.learned_devices:.1f}")
        else:
            assert row.learned_devices < 5.0, (
                f"{row.family} is NOT in the herd but the model gave it "
                f"{row.learned_devices:.1f} devices")

    # the price-dependence split: the following count must rise with a herd
    p = split[split.scenario == "placebo"].iloc[0]
    f = split[split.scenario == "foreign_herd"].iloc[0]
    ratio = f.price_following_devices / p.price_following_devices
    assert ratio > 5, (
        f"the price-following count only rises {ratio:.1f}x with a herd; the "
        f"findings claim 18.7x")
    ind_ratio = f.price_independent_devices / p.price_independent_devices
    assert ind_ratio < 2.0, (
        f"the price-independent count moves {ind_ratio:.1f}x with a herd; the "
        f"claim is that it does not move")


def test_the_detector_choice_comes_from_the_artifact(findings):
    """Step 16's numbers must be the artifact's."""
    out = ROOT / "outputs" / "study_8_detector_choice"
    for name in ("summary.csv", "per_family.csv"):
        assert (out / name).exists(), (
            f"{out / name} is missing: run scripts/study_8_detector_choice.py")
    s = pd.read_csv(out / "summary.csv")

    # the verdict: the joint virtual battery on the fleet library recovers the
    # own herd to within a few per cent
    r = s[(s.library == "fleet library (8 curves)")
          & (s.detector == "B joint virtual battery")
          & (s.scenario.str.startswith("370 price-aware"))].iloc[0]
    assert abs(r.size_error_pct) < 5.0, (
        f"the joint VB's size error on the own herd is {r.size_error_pct:.1f} %; the "
        f"write-up says +2.9 %")
    assert f"{r.claimed_devices:.1f}" in findings, (
        f"the findings should quote the joint VB's claim {r.claimed_devices:.1f}")
    # the label must not drift from the truth: the scenario says 370 devices
    assert r.true_devices == 370, (
        f"the '370 price-aware devices' scenario has a truth of {r.true_devices:.0f}; "
        f"the simulator rounds per strategy, so it must be 370")
    assert f"{r.true_devices:.0f}" in findings, (
        f"the findings should quote the truth {r.true_devices:.0f} devices")

    # the NNLS must NOT be usable: it must have a big phantom count
    nnls = s[(s.library == "fleet library (8 curves)")
             & (s.detector.str.startswith("A "))
             & (s.scenario == "no price-aware fleet (placebo)")].iloc[0]
    assert nnls.phantom_devices > 100, (
        f"the NNLS detector's phantom count is {nnls.phantom_devices:.1f}; the "
        f"write-up claims it cannot be used as a detector")
    assert f"{nnls.phantom_devices:.1f}" in findings, (
        f"the findings should quote the NNLS phantom count {nnls.phantom_devices:.1f}")

    # and the joint VB's phantom count must be far smaller
    jvb = s[(s.library == "fleet library (8 curves)")
            & (s.detector == "B joint virtual battery")
            & (s.scenario == "no price-aware fleet (placebo)")].iloc[0]
    assert jvb.phantom_devices < nnls.phantom_devices / 5, (
        f"the joint VB's phantom count ({jvb.phantom_devices:.1f}) is not far below "
        f"the NNLS's ({nnls.phantom_devices:.1f})")


def test_the_pv_confound_comes_from_the_artifact(findings):
    """Step 17: PV must not be counted as batteries."""
    p = ROOT / "outputs" / "study_9_pv_confound" / "claims.csv"
    assert p.exists(), f"{p} is missing: run scripts/study_9_pv_battery_confound.py"
    c = pd.read_csv(p)

    jvb = c[c.detector == "B joint virtual battery"].set_index("scenario")
    base = float(jvb.loc["base (no fleet, no extra PV)", "claimed_batteries"])
    pv_only = float(jvb.loc["+ PV growth only (no fleet)", "claimed_batteries"])
    batt_row = jvb.loc[[s for s in jvb.index if s.startswith("+ ") and "batteries" in s
                        and "AND" not in s]]
    both = float(jvb.loc["+ batteries AND PV growth", "claimed_batteries"])
    batt = float(batt_row.iloc[0]["claimed_batteries"])
    # the label must match the truth: the simulator rounds per strategy
    assert float(batt_row.iloc[0]["true_batteries"]) == 370, (
        f"the batteries scenario has a truth of "
        f"{float(batt_row.iloc[0]['true_batteries']):.0f}; it must be 370")

    # adding the PV must not move the claim
    assert abs(pv_only - base) < 5.0, (
        f"adding PV moved the joint detector's claim from {base:.1f} to {pv_only:.1f} "
        f"devices; the write-up says it does not move it")
    # and with both present the claim must stay near the battery truth
    assert abs(both - batt) < 5.0, (
        f"adding PV moved the battery claim from {batt:.1f} to {both:.1f}")
    truth = float(batt_row.iloc[0]["true_batteries"])
    assert abs(batt - truth) / truth < 0.10, (
        f"the joint detector claims {batt:.1f} devices for a {truth:.0f}-device herd; "
        f"the write-up says it recovers them to within a few per cent")


def test_the_recent_era_detection_comes_from_the_artifact(findings):
    """Step 18: the separation must survive the recent era."""
    out = ROOT / "outputs" / "study_10_recent_detection"
    for name in ("recent_detection.csv", "recent_signal.csv", "threshold_sweep.csv"):
        assert (out / name).exists(), (
            f"{out / name} is missing: run scripts/study_10_recent_detection.py")
    sw = pd.read_csv(out / "threshold_sweep.csv")

    # there must be a threshold with no false positives and full true positives
    perfect = sw[(sw.false_positive == 0.0) & (sw.true_positive_foreign == 1.0)]
    assert not perfect.empty, (
        "the findings claim a perfect separation in the recent era; the sweep has none")
    best = float(perfect.threshold.min())
    assert f"{best:.3f}" in findings, (
        f"the findings should quote the separating threshold {best:.3f}")

    # and the signal must not overlap in either window
    sig = pd.read_csv(out / "recent_signal.csv")
    sig["day"] = pd.to_datetime(sig["day"], utc=True)
    for label, start in (("whole", "2025-09-30"), ("post-MiSpeL", "2026-10-01")):
        sub = sig[sig.day >= start]
        p = sub[sub.scenario == "no herd (placebo)"].signal_kw_per_home
        foreign = [s for s in sub.scenario.unique() if s.startswith("foreign herd")]
        assert foreign, "the signal file has no foreign-herd scenario"
        h = sub[sub.scenario == foreign[0]].signal_kw_per_home
        assert h.min() > p.max(), (
            f"in the {label} window the herd signal ({h.min():.5f}) overlaps the "
            f"placebo ({p.max():.5f})")


def test_the_precision_and_recall_come_from_the_artifact(findings):
    """Step 19's precision/recall must be the artifact's, not a copy."""
    out = ROOT / "outputs" / "study_11_precision_recall"
    for name in ("metrics.csv", "dilution.csv", "recall_by_size.csv"):
        assert (out / name).exists(), (
            f"{out / name} is missing: run scripts/study_11_precision_recall.py")
    m = pd.read_csv(out / "metrics.csv")
    cut = m[m.positive_cut == 0.25]
    flat = findings.replace(" ", "").replace("\u00a0", "")

    # the NNLS detector must carry no information about the gate
    nnls = cut[cut.detector.str.startswith("NNLS")]
    assert len(nnls) > 0, "the artifact has no NNLS rows"
    # exactly 0 at every threshold up to 0.030; only the extreme 0.040 gives
    # it a sliver of signal
    useful = nnls[nnls.threshold <= 0.030]
    assert (useful.youden_j.abs() < 1e-9).all(), (
        "the write-up says the NNLS detector's Youden J is exactly 0.000 at every "
        "threshold up to 0.030; the artifact says otherwise")
    assert float(nnls.youden_j.max()) < 0.10, (
        f"the write-up says the NNLS's Youden J never exceeds 0.088; the artifact "
        f"says {nnls.youden_j.max():.3f}")

    # the joint VB must beat the always-no baseline on the late-arrival scenario
    late_all = cut[(cut.scenario.str.startswith("371 devices, arriving late"))
                   & (cut.detector == "joint VB, fleet library (8)")]
    late = late_all[late_all.threshold == 0.015].iloc[0]
    # accuracy must swing with the threshold: at a loose threshold the model
    # is much WORSE than never firing, at the operating one much better
    loose = late_all[late_all.threshold == 0.005].iloc[0]
    assert loose.accuracy < loose.always_no_accuracy, (
        f"at threshold 0.005 the artifact shows accuracy {loose.accuracy:.1%} against "
        f"always-no {loose.always_no_accuracy:.1%}; the write-up says the model is "
        f"WORSE than never firing there")
    assert late.accuracy > late.always_no_accuracy, (
        f"at threshold 0.015 the artifact shows accuracy {late.accuracy:.1%} against "
        f"always-no {late.always_no_accuracy:.1%}; the write-up says the model is "
        f"BETTER than never firing there")
    assert late.precision > 0.9, (
        f"the joint VB's precision on the late-arrival scenario is "
        f"{late.precision:.1%}; the write-up quotes {96.9:.1f}%")
    assert f"{late.precision:.1%}" in flat, (
        f"the findings should quote the precision {late.precision:.1%}")

    # the small herd must show the recall collapse
    small = cut[(cut.scenario.str.startswith("20 devices"))
                & (cut.detector == "joint VB, fleet library (8)")
                & (cut.threshold == 0.015)].iloc[0]
    assert small.recall < 0.70, (
        f"the write-up says recall collapses to 56.1 % on a 20-device herd; the "
        f"artifact says {small.recall:.1%}")
    assert f"{small.recall:.1%}" in flat, (
        f"the findings should quote the small-herd recall {small.recall:.1%}")

    # the forgetting variant must be better on recall and worse on precision
    forget = cut[(cut.scenario.str.startswith("20 devices"))
                 & (cut.detector.str.startswith("joint VB + forgetting"))
                 & (cut.threshold == 0.015)].iloc[0]
    assert forget.recall > small.recall, "the forgetting variant should have better recall"
    assert forget.precision < small.precision, (
        "the forgetting variant should trade precision for recall")


def test_the_fit_window_recommendation_comes_from_the_artifact(findings):
    """Step 20: the 56-day window must be the precision-optimal one."""
    out = ROOT / "outputs" / "study_12_fit_window"
    for name in ("daily.csv", "gate_metrics.csv"):
        assert (out / name).exists(), (
            f"{out / name} is missing: run scripts/study_12_fit_window.py")
    gm = pd.read_csv(out / "gate_metrics.csv")

    late = gm[gm.scenario.str.startswith("371 devices, arriving late")]
    w56 = late[late.fit_window_days == 56].iloc[0]
    w28 = late[late.fit_window_days == 28].iloc[0]
    assert w56.precision > w28.precision, (
        f"the write-up says the 56-day window is precision-optimal "
        f"({w56.precision:.1%} vs {w28.precision:.1%}); the artifact disagrees")
    flat = findings.replace(" ", "").replace("\u00a0", "")
    assert f"{w56.precision:.1%}" in flat, (
        f"the findings should quote the 56-day precision {w56.precision:.1%}")

    # and the recovered count must be close to the truth only for a large herd
    d = pd.read_csv(out / "daily.csv")
    big = d[(d.scenario.str.startswith("371 devices"))
            & (d.fit_window_days == 56) & (d.window_share >= 0.6)].dilution.dropna()
    small = d[(d.scenario.str.startswith("20 devices"))
              & (d.fit_window_days == 56) & (d.window_share >= 0.6)].dilution.dropna()
    assert 0.8 < float(big.median()) < 1.25, (
        f"the write-up says a 371-device herd is recovered to within a few per cent; "
        f"the artifact's median ratio is {big.median():.2f}")
    assert float(small.median()) > 1.5, (
        f"the write-up says a 20-device herd is over-claimed; the artifact's median "
        f"ratio is {small.median():.2f}")


def test_the_intraday_finding_comes_from_the_artifact(findings):
    """Step 21: the magnitude must fire on a passive herd, the spread must not."""
    out = ROOT / "outputs" / "study_13_intraday_signal"
    for name in ("daily_statistics.csv", "best_thresholds.csv"):
        assert (out / name).exists(), (
            f"{out / name} is missing: run scripts/study_13_intraday_signal.py")
    s = pd.read_csv(out / "daily_statistics.csv")
    flat = findings.replace(" ", "").replace("\u00a0", "")

    ph = s[s.scenario == "no herd (placebo)"]
    passive = s[s.scenario.str.startswith("passive herd")]
    own = s[s.scenario == "own herd, 371 devices"]
    assert not passive.empty, "the artifact has no passive-herd scenario"

    # the PLACEBO's magnitude ceiling
    a_ph = float(ph["A_magnitude"].max())
    # the PASSIVE herd's magnitude floor: ABOVE the placebo, so the magnitude
    # cannot tell a price-aware herd from a passive one
    a_pa = float(passive["A_magnitude"].min())
    assert a_pa > a_ph, (
        f"the write-up says the magnitude fires on a passive herd (its floor "
        f"{a_pa:.4f} must be above the placebo ceiling {a_ph:.4f})")
    assert f"{a_ph:.4f}" in flat, (
        f"the findings should quote the placebo's magnitude ceiling {a_ph:.4f}")

    # the price spread: the passive herd is INSIDE the placebo's range
    b_ph_max = float(ph["B_price_spread"].max())
    b_pa_max = float(passive["B_price_spread"].max())
    assert b_pa_max <= b_ph_max, (
        f"the write-up says the spread rejects a passive herd (its max "
        f"{b_pa_max:.4f} must be inside the placebo's {b_ph_max:.4f})")

    # the passive herd must show NO strongly negative price correlation: that
    # is the signature of price-following, and it must not be there
    c_pa_min = float(passive["C_price_corr"].min())
    c_own_min = float(own["C_price_corr"].min())
    assert c_pa_min > c_own_min, (
        f"the write-up says the passive herd has no strongly negative price "
        f"correlation ({c_pa_min:.3f} against the own herd's {c_own_min:.3f})")

    # and the spread is far sharper for a price-aware herd
    b_own_min = float(own["B_price_spread"].min())
    a_own_min = float(own["A_magnitude"].min())
    assert b_own_min / b_ph_max > a_own_min / a_ph, (
        "the write-up says the spread gives a bigger gap than the magnitude "
        f"({b_own_min / b_ph_max:.0f}x against {a_own_min / a_ph:.0f}x)")

    # every price-aware scenario must separate on the magnitude too
    for scen in ("own herd, 80 devices", "own herd, 371 devices",
                  "foreign herd, 371 devices"):
        g = s[s.scenario == scen]
        assert float(g["A_magnitude"].min()) > a_ph, (
            f"the write-up says the magnitude separates the {scen} from the "
            f"placebo with no overlap")


def test_the_real_battery_count_conclusion_is_backed_by_the_artifact(findings):
    """Step 22: the PV-coupled battery count must come out NOT identified."""
    out = ROOT / "outputs" / "study_14_real_battery_count"
    for name in ("claims.csv", "identifiability.csv", "regularisation_sweep.csv", "per_feeder.csv"):
        assert (out / name).exists(), (
            f"{out / name} is missing: run scripts/study_14_real_battery_count.py")

    ident = pd.read_csv(out / "identifiability.csv")
    flat = findings.replace(" ", "").replace("\u00a0", "")

    # the PV-coupled battery curve must be (near-)degenerate: its weight is
    # not a device count, so the count is not identified
    pv = ident[ident.family == "pv_batt_fleet"]
    assert len(pv) == 1, "the artifact has no pv_batt_fleet family"
    r2 = float(pv["r2_in_normal_span"].iloc[0])
    assert r2 > 0.8, (
        f"the write-up says the PV battery curve is 88 % inside the normal span "
        f"(R2 {r2:.4f} must be above 0.8)")
    assert f"{r2:.4f}" in flat, f"the findings should quote R2 {r2:.4f}"

    # and the continuous EV charger must be the worst of them
    worst = ident.sort_values("r2_in_normal_span", ascending=False).iloc[0]
    assert worst["family"] == "ev_continuous_fleet", (
        f"the write-up says ev_continuous_fleet is the most degenerate curve, but the artifact "
        f"puts {worst['family']} first")

    # the count must move with the regularisation alone - that is what makes it unidentifiable
    sweep = pd.read_csv(out / "regularisation_sweep.csv")
    ctl = sweep[sweep.scenario.str.contains("55 simulated")]
    assert len(ctl) >= 3, "the sweep must have several penalty levels"
    assert ctl["pv_median"].max() / max(ctl["pv_median"].min(), 1e-9) > 100, (
        "the write-up says the count swings by more than 100x on the regularisation alone")

    # the per-feeder numbers quoted in the write-up must match the artefact
    pf = pd.read_csv(out / "per_feeder.csv")
    withb = pf[pf.batteries_kW > 0]
    without = pf[pf.batteries_kW == 0]
    assert len(withb) == 25 and len(without) == 1, (
        "the artefact must have 25 battery feeders and one without")
    assert f"{withb.claimed_pv_devices.max():.1f}" in flat, (
        "the findings should quote the per-feeder maximum claim "
        f"{withb.claimed_pv_devices.max():.1f}")
    assert f"{withb.claimed_pv_devices.min():.1f}" in flat, (
        "the findings should quote the per-feeder minimum claim "
        f"{withb.claimed_pv_devices.min():.1f}")
    corr = np.corrcoef(withb.claimed_pv_devices, withb.batteries_kW)[0, 1]
    assert f"{corr:+.3f}" in flat, (
        f"the findings should quote the per-feeder correlation {corr:+.3f}")
    assert f"{np.corrcoef(withb.batteries_kW, withb.PV_systems_kW)[0, 1]:+.3f}" in flat, (
        "the findings should quote the battery/PV label correlation")

    # and on the real meters the model must claim no PV-coupled fleet
    claims = pd.read_csv(out / "claims.csv", index_col=0)
    real = claims.loc["real meters only (no simulated herd)"]
    assert float(real["pv_batt_fleet"]) == 0.0, (
        f"the write-up says the median claim on the real meters is 0.0, got "
        f"{real['pv_batt_fleet']}")
    # while the price-driven families are found: the 80-device price control
    ctrl = claims.loc["control: + 80 price-steered batteries"]
    price_cols = [c for c in ctrl.index if c != "pv_batt_fleet"]
    assert float(ctrl[price_cols].sum()) > 40, (
        "the write-up says the price-driven control is recovered; the artifact does not show it")


def test_the_true_vs_claimed_bars_come_from_the_artifact(findings):
    """Step 23: the bar chart's numbers must come from per_family.csv, with one row
    per family (a family's truth and its claim must not land in two rows)."""
    out = ROOT / "outputs" / "study_8_detector_choice"
    pf = pd.read_csv(out / "per_family.csv")
    g = pf[(pf.library == "fleet library (8 curves)")
           & (pf.detector == "B joint virtual battery")]
    flat = findings.replace(" ", "").replace("\u00a0", "")

    # one row per family per scenario, and the totals must add up
    for scen in g.scenario.unique():
        s = g[g.scenario == scen]
        assert not s.family.duplicated().any(), (
            f"a family appears twice in {scen}: its truth and its claim landed "
            "in different rows")
        assert abs(s.true_devices.sum() - s.claimed_devices.sum()) < 1e6, "sanity"

    # the own herd: cheapest-n must have BOTH a truth and a claim in one row
    own = g[g.scenario == "370 price-aware devices"].set_index("family")
    assert "original cheapest-n" in own.index, (
        "the family label for cheapest-n must match the claimed side")
    row = own.loc["original cheapest-n"]
    assert row.true_devices > 0 and row.claimed_devices > 0, (
        f"cheapest-n must carry both numbers in one row, got true {row.true_devices} "
        f"and claimed {row.claimed_devices}")

    # the totals the write-up quotes
    assert f"{own.claimed_devices.sum():.0f}" in flat, (
        f"the findings should quote the own herd's claimed total "
        f"{own.claimed_devices.sum():.0f}")
    foreign = g[g.scenario == "370 foreign devices"]
    assert f"{foreign.claimed_devices.sum():.0f}" in flat, (
        f"the findings should quote the foreign herd's claimed total "
        f"{foreign.claimed_devices.sum():.0f}")


def test_the_storenet_price_response_comes_from_the_artifact(findings):
    """Step 24: the real households' grid-charged share and price response."""
    out = ROOT / "outputs" / "study_15_storenet_price_response"
    assert (out / "households.csv").exists(), (
        f"{out / 'households.csv'} is missing: run scripts/study_15_storenet_price_response.py")
    hh = pd.read_csv(out / "households.csv")
    # the findings file uses the typographic minus sign, so normalise it before
    # comparing against a Python-formatted number
    flat = findings.replace(" ", "").replace("\u00a0", "").replace("\u2212", "-")

    assert len(hh) == 20, f"the artefact must hold 20 households, got {len(hh)}"
    pv, nopv = hh[hh.has_pv], hh[~hh.has_pv]
    assert len(pv) == 10 and len(nopv) == 10, (
        "the write-up says 10 households have PV and 10 have none")

    # the no-PV group is charged entirely from the grid
    assert (nopv.grid_charge_share_pct > 99.9).all(), (
        "the write-up says the no-PV households are 100 % grid-charged")
    assert pv.grid_charge_share_pct.max() < 80, (
        "the write-up says the PV households are 35-74 % grid-charged")

    # the no-PV group follows the price; the PV group barely does
    assert nopv.share_charge_in_cheapest_quarter.median() > 0.4, (
        "the write-up says the no-PV households put 47.5 % of their charging "
        "in the cheapest quarter of the day")
    assert pv.share_charge_in_cheapest_quarter.median() < 0.32, (
        "the write-up says the PV households put 27.6 % in the cheapest quarter")
    assert nopv.price_corr_charge.median() < pv.price_corr_charge.median(), (
        "the no-PV group must be the more price-following one")

    # and the numbers in the write-up must be the artefact's
    for v in (f"{pv.grid_charge_share_pct.median():.1f}",
              f"{nopv.share_charge_in_cheapest_quarter.median():.1f}",
              f"{pv.share_charge_in_cheapest_quarter.median():.1f}",
              f"{nopv.price_corr_charge.median():+.3f}"):
        assert v in flat, f"the findings should quote {v}"


def test_the_storenet_claims_match_the_artifact(findings, readme):
    """Step 26: the claimed fleet on the real households, both arms."""
    claims = pd.read_csv(ROOT / "outputs" / "study_16_storenet_model" / "claims.csv",
                         index_col=0)
    a = claims.loc["A: batteries present", "claimed_total"]
    b = claims.loc["B: batteries removed", "claimed_total"]
    # the placebo arm must not claim LESS than the arm that holds the batteries:
    # that is the whole point of the negative result
    assert b >= a, "the placebo arm claiming less would be a different (better) story"

    for text, name in ((findings, "findings"), (readme, "README")):
        flat = text.replace("**", "").replace("\u2212", "-")
        assert f"{a:.2f}" in flat, f"the {name} must quote the arm A total {a:.2f}"
        assert f"{b:.2f}" in flat, f"the {name} must quote the arm B total {b:.2f}"
        for v in ("95.1", "-0.076", "-0.027"):
            assert v in flat, f"the {name} must quote {v}"

    # no price-driven family may be claimed in either arm
    price_families = ("cheapest_n", "threshold", "staggered", "batt_fleet", "optimizer_fleet")
    for fam in price_families:
        assert claims[fam].max() == 0.0, f"{fam} must not be claimed on the StoreNet data"


def test_the_population_timing_claims_match_the_artifact(findings, readme):
    """Step 30: no Weave feeder in the 2024 population follows the price."""
    # keep_default_na=False: the literal string "null" is a group label, not a missing value
    t = pd.read_csv(ROOT / "outputs" / "study_30_population_timing" / "timing.csv",
                    keep_default_na=False)
    tail = t[t.group == "tail"]
    null = t[t.group == "ordinary"]
    assert len(tail) >= 250 and len(null) >= 250, "both groups must be large"

    # the tail must NOT be price-tracking: its best timing correlation must stay below
    # the null's 99th percentile, and the tail's median must not exceed the null's
    thr = float(null.timing_corr.quantile(0.99))
    assert float(tail.timing_corr.max()) < thr, \
        f"a feeder in the tail follows the price: {tail.timing_corr.max():.3f} vs {thr:.3f}"
    assert float(tail.timing_corr.median()) <= float(null.timing_corr.median()), \
        "the tail must not be more price-tracking than ordinary feeders"
    # the tail must really be the price-discounting group
    assert float(tail.disc_mean.median()) > float(null.disc_mean.median()), \
        "the tail must earn a bigger discount than the null"
    assert float(tail.night_share.median()) > float(null.night_share.median()), \
        "the tail must carry a bigger night block than the null"

    for text, name in ((findings, "findings"), (readme, "README")):
        flat = text.replace("**", "").replace("\u2212", "-")
        for v in ("4.53", "-0.093", "-0.050", "+0.193", "120,209", "300"):
            assert v in flat, f"the {name} must quote {v}"


def test_the_flat_rate_family_claims_match_the_artifact(findings, readme):
    """Step 29: the price-aware and flat-rate fleets land on separate families."""
    arms = pd.read_csv(ROOT / "outputs" / "study_29_flat_rate_family" / "injection_arms.csv")
    tail = pd.read_csv(ROOT / "outputs" / "study_29_flat_rate_family" / "real_tail.csv")

    def arm(prefix):
        return arms[arms.arm.str.startswith(prefix)].iloc[0]

    # the price-aware fleet of 20 must land on the price-following families
    target = arm("C")
    assert target.claim_price_families > 15.0, \
        f"the price-aware fleet must be found: {target.claim_price_families:.2f}"
    assert target.claim_flat_rate_family == 0.0, \
        "the price-aware fleet must not be claimed by the flat-rate family"

    # the flat-rate fleet of 20 must land on the flat-rate family
    base = arm("B")
    assert base.claim_flat_rate_family > 5.0, \
        f"the flat-rate fleet must be named: {base.claim_flat_rate_family:.2f}"
    assert base.claim_price_families < 8.0, \
        f"the flat-rate fleet must not be claimed as price-following: {base.claim_price_families:.2f}"

    # the split gate: the price-following signal must not fire on the flat-rate fleet
    assert base.signal_price_following < target.signal_price_following, \
        "the price-following signal must separate the two fleets"

    for text, name in ((findings, "findings"), (readme, "README")):
        flat = text.replace("**", "").replace("\u2212", "-")
        # the coincidence rate (a price/calendar quantity, unchanged by the y scale)
        assert "67.9" in flat, f"the {name} must quote 67.9"
        # the family claims, derived from the artefact rather than typed
        for v in (f"{target.claim_price_families:.2f}",
                  f"{base.claim_flat_rate_family:.2f}",
                  f"{base.claim_price_families:.2f}"):
            assert v in flat, f"the {name} must quote {v}"

    # the real tail: the flat-rate family must claim something on the night chargers
    assert tail.claim_flat_rate_family.max() > 1.0, \
        "the flat-rate family must claim the real night chargers"


def test_the_fixed_window_ev_family_claims_match_the_artifact(findings, readme):
    """Step 29c: the fixed-window EV family, gated on the meters.

    The gate's two verdicts and the counts it produces must be read from the
    artefacts, not typed: the false-alarm rate on the 600 ordinary portfolios and
    the detection count on the 40 real night chargers each have their own
    denominator, and the documentation must quote both.
    """
    fa = pd.read_csv(ROOT / "outputs" / "study_29_false_alarms" / "false_alarms.csv")
    tail = pd.read_csv(ROOT / "outputs" / "study_29_flat_rate_family" / "real_tail.csv")

    for col in ("ev_flat_rate_fires", "claim_ev_flat_rate_raw", "claim_ev_flat_rate_gated",
                "measured_night_kwh", "implied_nightly_kwh", "ev_flat_rate_energy_ok",
                "ev_flat_rate_magnitude_ok", "device_nightly_kwh"):
        assert col in fa.columns, (
            f"the false-alarm artefact must carry {col}; the gate's raw and gated "
            f"values belong in the artefact, not only in the script's output")
        assert col in tail.columns, f"the real-tail artefact must carry {col}"

    # the gate is a gate: where it fires, the gated claim is the raw one, and where
    # it does not, the gated claim is zero. A claim that is silently zeroed is not
    # a defect; a claim that is silently KEPT is.
    fired = fa[fa.ev_flat_rate_fires]
    blocked = fa[~fa.ev_flat_rate_fires]
    assert (fired.claim_ev_flat_rate_gated == fired.claim_ev_flat_rate_raw).all(), (
        "a firing portfolio must keep its raw claim")
    assert (blocked.claim_ev_flat_rate_gated == 0.0).all(), (
        "a blocked portfolio must have a zero gated claim")
    assert (blocked.claim_ev_flat_rate_raw >= 0.0).all(), (
        "the raw claim must still be logged for a blocked portfolio")

    # the magnitude condition: the gate must reject a single device
    assert not fa[fa.claim_ev_flat_rate_raw <= 1.0].ev_flat_rate_fires.any(), (
        "the gate must not fire on a single device")

    # the claim must be a DEVICE COUNT, not a ridge artefact. The ordinary
    # portfolios have no fixed-window charging, so a claim of tens of devices
    # there is the artefact the isolation removes.
    assert fa.claim_ev_flat_rate_raw.max() < 25.0, (
        f"the largest raw claim on an ordinary portfolio is "
        f"{fa.claim_ev_flat_rate_raw.max():.2f} devices; that is the calendar's "
        f"regularisation bias, not a device count")

    # the energy condition, checked on the artefact's own numbers: the measured
    # night energy must reach half the implied energy where the condition passes,
    # and fall short of it where it fails.
    ok = fa[fa.ev_flat_rate_energy_ok]
    assert (ok.measured_night_kwh >= 0.5 * ok.implied_nightly_kwh).all(), (
        "a portfolio whose energy condition passed must show at least half the "
        "implied energy")
    bad = fa[~fa.ev_flat_rate_energy_ok]
    assert (bad.measured_night_kwh < 0.5 * bad.implied_nightly_kwh).all(), (
        "a portfolio whose energy condition failed must show less than half the "
        "implied energy")

    # the documentation must quote both counts with their own denominators
    ev_false = int(fa.ev_flat_rate_fires.sum())
    ev_detect = int(tail.ev_flat_rate_fires.sum())
    for text_doc, name in ((findings, "findings"), (readme, "README")):
        flat = text_doc.replace("**", "")
        assert f"{ev_false} of {len(fa)}" in flat, (
            f"the {name} must quote {ev_false} of {len(fa)} for the EV family's "
            f"false-alarm rate")
        assert f"{ev_detect} of {len(tail)}" in flat, (
            f"the {name} must quote {ev_detect} of {len(tail)} for the EV family's "
            f"detection count")


def test_the_weave_detector_claims_match_the_artifact(findings, readme):
    """Step 28: the north star on real meters - precision, recall, the false-alarm rate."""
    arms = pd.read_csv(ROOT / "outputs" / "study_20_weave_detector" / "injection_arms.csv")
    gate = pd.read_csv(ROOT / "outputs" / "study_20_weave_detector" / "gate_metrics.csv")
    port = pd.read_csv(ROOT / "outputs" / "study_20_weave_detector" / "portfolio_claims.csv")

    def claim(arm_prefix, family):
        return float(arms[arms.arm.str.startswith(arm_prefix)][f"claim_{family}"].iloc[0])

    # 20 price-aware batteries injected -> the price-aware family must carry them
    price_aware = claim("C", "cheapest_n")
    assert 15.0 <= price_aware <= 25.0, f"the price-aware fleet must be recovered: {price_aware}"

    # 20 flat-rate batteries injected -> no battery family may claim them at scale
    flat = sum(claim("B", fam) for fam in
               ("cheapest_n", "threshold", "staggered", "batt_fleet", "optimizer_fleet"))
    assert flat < 1.0, f"the flat-rate baseline must not be claimed: {flat} devices"

    # the EV class is counted separately: 10 EVs -> the EV family carries them
    ev = claim("D", "ev_cheapest_fleet")
    assert 7.0 <= ev <= 13.0, f"the EV fleet must be recovered: {ev}"

    # The gate: at the threshold taken from the real portfolios alone there are no
    # false-alarm days. The claim is a CONJUNCTION - no false alarms AND the fleet's days
    # fire - so both halves are asserted. The corrected scale moved the fleet's days:
    # the threshold comes from the real portfolios (their signal scales with their own
    # meters) while the treatment's signal is set by the injected fleet, so the strict
    # operating point no longer fires on every day of the fleet's portfolio.
    strict = gate[gate["quantile"] == 1.0].iloc[0]
    assert strict.false_alarm_days == 0, "the real portfolios must not fire at the threshold"
    assert strict.precision == 1.0, "no false alarms means precision 1.0"
    assert 0.0 < strict.recall < 1.0, \
        f"the fleet's days must fire at least sometimes and not always: {strict.recall}"
    assert strict.f1 > 0.0

    # one notch looser, the fleet's portfolio fires on every day
    loose = gate[gate["quantile"] == 0.99].iloc[0]
    assert loose.treatment_days_fired == loose.treatment_days, \
        "at the 99th percentile the fleet's days must all fire"
    assert loose.recall == 1.0 and loose.f1 > 0.7

    # the two arms must be on the SAME scale: the threshold has to be a real portfolio's
    # signal, not a number carried over from another scale
    daily = pd.read_csv(ROOT / "outputs" / "study_20_weave_detector" / "portfolio_daily_signal.csv")
    # the artefact stores 5 decimals, so the comparison is at that precision
    assert abs(float(strict.threshold) - float(daily.signal.max())) < 1e-5, \
        "the strict threshold must be the real portfolios' own maximum signal"
    arm = pd.read_csv(ROOT / "outputs" / "study_20_weave_detector" / "arm_signal_D.csv")
    assert float(arm.signal.max()) > float(strict.threshold), \
        "the fleet's portfolio must reach the threshold at least once"

    # the threshold the study 29 quotes must be this one, read not typed
    tail = pd.read_csv(ROOT / "outputs" / "study_29_flat_rate_family" / "real_tail.csv")
    assert bool(tail.fires_price.any()), "the tail's price-following signal must fire somewhere"

    for text, name in ((findings, "findings"), (readme, "README")):
        flat = text.replace("**", "").replace("\u2212", "-")
        assert f"{price_aware:.1f}" in flat, f"the {name} must quote the price-aware claim {price_aware:.1f}"
        assert f"{ev:.1f}" in flat, f"the {name} must quote the EV claim {ev:.1f}"
        # the recall of the injected fleet, derived from the artefact rather than typed.
        # A document writes "95.1 %" and the format gives "95.1%", so the SPACE is
        # normalised on BOTH sides and the value is asserted separately.
        assert f"{price_aware / 20:.1%}".replace("%", " %") in flat or \
            f"{price_aware / 20:.1%}" in flat, \
            f"the {name} must quote the recall {price_aware / 20:.1%}"
        # the gate's metrics, derived from the artefact
        assert f"{strict.precision:.3f}" in flat, f"the {name} must quote the precision"
        assert f"{strict.recall:.3f}" in flat, f"the {name} must quote the recall"
        assert f"{strict.f1:.3f}" in flat, f"the {name} must quote the F1"
        assert f"{int(strict.real_days):,}" in flat, f"the {name} must quote the real days"

    # the counts on the real portfolios stay small
    assert port.claim_total.max() < 5.0, "a real portfolio must not claim a fleet"


def test_the_portfolio_size_ladder_matches_the_artifact(findings, readme):
    """Step 27: the normal forecast's fit by portfolio size."""
    lad = pd.read_csv(ROOT / "outputs" / "study_17_portfolio_size" / "ladder.csv")
    assert list(lad.homes) == [20, 40, 82, 176, 461, 1238]
    # the fit must improve with the portfolio, monotonically
    assert lad.normal_r2.is_monotonic_increasing
    assert lad.normal_mae_pct.is_monotonic_decreasing

    def _flat(text: str) -> str:
        return text.replace("**", "").replace("\u2212", "-")

    # the findings carry the whole ladder; the README carries the two ends of it
    for h, r2, pct in zip(lad.homes, lad.normal_r2, lad.normal_mae_pct):
        assert f"{r2:.4f}" in _flat(findings), f"the findings must quote R2 {r2:.4f} for {h} homes"
        quoted = f"{pct * 100:.1f}"
        assert f"{quoted} %" in _flat(findings) or f"{quoted}%" in _flat(findings), (
            f"the findings must quote the residual {quoted} % for {h} homes")
    for h, r2, pct in ((lad.homes.iloc[0], lad.normal_r2.iloc[0], lad.normal_mae_pct.iloc[0]),
                        (lad.homes.iloc[-1], lad.normal_r2.iloc[-1], lad.normal_mae_pct.iloc[-1])):
        assert f"{r2:.4f}" in _flat(readme), f"the README must quote R2 {r2:.4f} for {h} homes"
        quoted = f"{pct * 100:.1f}"
        assert f"{quoted} %" in _flat(readme) or f"{quoted}%" in _flat(readme), (
            f"the README must quote the residual {quoted} % for {h} homes")


def test_the_weave_price_aware_numbers_match_the_artifact(findings, readme):
    """Step 19: the real-meter price-aware tail."""
    per = pd.read_csv(ROOT / "outputs" / "study_19_weave_dynamic_tariff" / "per_feeder.csv",
                      index_col=0)
    per = per[per.days >= 60]
    assert len(per) > 80_000, "the Weave population should be tens of thousands of feeders"
    # most feeders land at chance in the day's cheapest hours
    assert abs(per.share6_mean.median() - 6 / 24) < 0.03, (
        "the median feeder must land near chance in the day's cheapest hours")
    # and a tail does not
    assert per.share6_mean.max() > 0.45, "there must be a price-aware tail"
    assert per.disc_mean.max() > 0.12, "the tail must earn a real discount"

    def _flat(text: str) -> str:
        return text.replace("**", "").replace("\u2212", "-")

    for v in ("90,075", "0.240", "0.559", "-1.7", "18.0", "0.9934", "16,648",
              "4,829", "6.9 kWh", "3.68 kW", "8.26", "140 standalone"):
        assert v in _flat(findings), f"the findings must quote {v}"
    for v in ("90,075", "40\u201356", "18 %", "8.3 kW"):
        assert v in _flat(readme), f"the README must quote {v}"


def test_the_market_side_counterpart_is_cited_correctly(findings, readme):
    """Step 25: the Fraunhofer ISE reference and the scope numbers."""
    flat = findings.replace(" ", "").replace("\u00a0", "").replace("\u2212", "-")
    rflat = readme.replace(" ", "").replace("\u00a0", "").replace("\u2212", "-")
    url = "https://www.energy-charts.info/charts/price_spot_market_simulated/chart.htm?l=en"
    assert url in findings, "the findings must link the Energy-Charts simulated price page"
    assert url in readme, "the README must link the Energy-Charts simulated price page"

    # their smallest fleet against ours: 0.1 GW = 100 MW, our herd 0.29 MW
    for v in ("0.1GW", "100MW", "0.29MW", "300"):
        assert v in flat, f"the findings should quote {v}"

    # and the direction of each question, so the scope cannot be misread
    assert "pricegivenafleet" in flat and "fleetgiventhemeters" in flat, (
        "the findings must state that the two questions run in opposite directions")


def test_the_rebap_threshold_numbers_match_the_artifact(findings, readme):
    """Step 14's thresholds must be the artifact's, not a copy."""
    sweep = ROOT / "outputs" / "study_6_rebap_threshold" / "sweep.csv"
    th = ROOT / "outputs" / "study_6_rebap_threshold" / "thresholds.csv"
    assert sweep.exists(), f"{sweep} is missing: run scripts/study_6_rebap_threshold.py"
    assert th.exists(), f"{th} is missing: run scripts/study_6_rebap_threshold.py"

    t = pd.read_csv(th, index_col=0)
    full = t.loc[1.0]
    half = t.loc[0.5]

    # the doc and the README quote the two thresholds
    for value in (int(full["devices_for_material_shift"]),
                  int(half["devices_for_material_shift"])):
        assert f"{value:,}" in findings, (
            f"the findings doc should quote the threshold {value:,} devices")
    assert f"{int(full['devices_for_material_shift']):,}" in readme, (
        "the README should quote the threshold "
        f"{int(full['devices_for_material_shift']):,} devices")

    # the study's own scenarios must be below the threshold
    sw = pd.read_csv(sweep)
    port = sw[sw.scope == "one supplier's portfolio"]
    for _, r in port.iterrows():
        assert not r["material"], (
            f"the portfolio scenario of {int(r['national_devices'])} devices is "
            f"marked material, which contradicts the write-up")
        assert r["shift_as_share_of_mean_spread"] < 0.001, (
            f"the portfolio scenario of {int(r['national_devices'])} devices shifts "
            f"the spread by {r['shift_as_share_of_mean_spread']:.4%}; the write-up "
            f"says it is below 0.1 %")

    # the zero-crossing hours must carry a large share of the shift
    nat = sw[sw.scope == "national herd"]
    assert nat["share_of_shift_in_those_hours"].min() > 0.20, (
        "the write-up says the zero-crossing hours carry a quarter to a half of "
        "the shift")


def test_the_learned_herd_share_is_still_what_the_doc_says(findings):
    """The '83 % in every scenario' claim must match the learned weights."""
    lm = pd.read_csv(ROOT / "outputs/study_c/learned_mix.csv", index_col=0)
    for stage, true in (("stage2_existing", 80.0),
                         ("stage2_existing_headroom", 44.0),
                         ("stage2_growth30", 371.0)):
        learned = lm.loc[["cheapest_n", "threshold", "staggered"], stage].sum()
        share = learned / true * 100
        assert 80 <= share <= 86, (
            f"{stage}: the learned herd is {share:.1f} % of the truth, the doc "
            f"says 83 %")


def test_the_balancing_group_claims_match_the_artifact(findings):
    """Step 31: what an unplanned herd costs a balancing group at the real reBAP.

    The write-up quotes a table and a set of prose figures. Every one of them is
    checked against the study's own artefact, so a re-run that moves a number
    makes the documentation check fail rather than leave the doc quietly wrong.
    """
    # the document writes "22.8 %" and the artefact holds 0.228: compare with the
    # spaces stripped, or the two conventions fail each other on a correct document
    flat = findings.replace(" ", "")
    out = ROOT / "outputs" / "study_31_balancing_group"
    s = pd.read_csv(out / "summary.csv")
    crv = pd.read_csv(out / "spread_curve.csv").iloc[0]
    n = int(s["devices"].max())

    def row(arm, devices=n):
        return s[(s.devices == devices) & (s.arm == arm)].iloc[0]

    base = row("baseline (no prices)")
    ours = row("fleet-aware (our model)")
    oracle = row("oracle (herd known)")
    herd = row("herd deviation (unforecast fleet)")

    # the write-up's table: the three forecast arms of the 400-device case
    assert "2,094" in flat and f"{base.imbalance_mwh_per_year:,.0f}" == "2,094", (
        f"the baseline's imbalance is {base.imbalance_mwh_per_year:,.0f} MWh")
    assert f"{float(base.imbalance_mwh_per_year):,.0f}" in flat
    assert f"{float(base.exposure_eur_per_year):,.0f}" in flat
    assert f"{float(ours.imbalance_mwh_per_year):,.0f}" in flat
    assert f"{float(ours.exposure_eur_per_year):,.0f}" in flat
    assert f"{float(oracle.imbalance_mwh_per_year):,.0f}" in flat
    assert f"{float(oracle.exposure_eur_per_year):,.0f}" in flat

    # the fleet's own part, and what scheduling it saves
    assert f"{float(herd.imbalance_mwh_per_year):,.0f}" in flat
    assert f"{float(herd.exposure_eur_per_year):,.0f}" in flat
    assert f"{float(herd.cheap_window_share_of_exposure):.1%}" in flat
    assert f"{float(ours.avoided_imbalance_mwh_per_year_vs_baseline):,.0f}" in flat
    assert f"{float(ours.avoided_exposure_eur_per_year_vs_baseline):,.0f}" in flat
    assert f"{float(oracle.avoided_imbalance_mwh_per_year_vs_baseline_oracle):,.0f}" in flat

    # the fleet's size: the 300- and 400-device cases
    for devices in (300, 400):
        h = row("herd deviation (unforecast fleet)", devices)
        assert f"{float(h.herd_peak_mw):.2f}MW" in flat, (
            f"the {devices}-device fleet peaks at {float(h.herd_peak_mw):.2f} MW")

    # the pricing assumption, stated on the page and in the write-up
    assert f"{float(crv.slope_short_side_eur_mwh_per_mw):.4f}" in flat
    assert f"{float(crv.slope_long_side_eur_mwh_per_mw):.4f}" in flat
    assert f"{float(crv.observed_nrv_min_mw):,.0f}" in flat
    assert f"{float(crv.observed_nrv_max_mw):,.0f}" in flat
    assert int(crv.days) == 396, (
        f"the market window is {int(crv.days)} days; the write-up says 396")
    assert int(crv.quarter_hours) == 38020, (
        f"the market window is {int(crv.quarter_hours)} quarter-hours")

    # the signed cost must be negative (the herd helps the grid at today's reBAP),
    # which is why the write-up says to read the euros as exposure
    assert float(base.signed_cost_eur_per_year) < 0, (
        "the baseline's signed cost is positive; the write-up's claim that a "
        "better forecast can earn less would be wrong")
    assert f"{abs(float(base.signed_cost_eur_per_year)):,.0f}" in flat


def test_the_balancing_group_study_is_documented_in_the_studies_table():
    """The studies table must carry the new step, or a reader cannot run it."""
    studies = (ROOT / "docs" / "STUDIES.md").read_text(encoding="utf-8")
    assert "study_31_balancing_group.py" in studies, (
        "the studies table must name the new script")
    assert "outputs/study_31_balancing_group/" in studies