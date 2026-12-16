"""The five-panel page's numbers must match the artifacts behind them.

The page renders its figures from the artifacts (it does not carry a copy), so the
figures are pinned where they are actually produced: in the RENDERED TEXT. Each
figure below is checked against the artifact it names.

Three things are pinned here that are not simple value checks:

  - the INJECTED TRUTH comes from the study's own artifact, not from a number typed
    into the dashboard: study_20 writes what it injected, and the page must read it;
  - the two GATES are two operating points of one claim, and each is checked against
    its own row of gate_metrics.csv;
  - the PANEL 3 figures are the fleet's OWN deviation, not the portfolio's total
    error: a guard that checked the total would pass on a panel that quotes the
    wrong quantity.

Each panel is rendered on its own, so a check cannot pass on a copy of the same
figure that belongs to a different panel.

Run: python -m pytest tests -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import re
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "dashboard"))

DASH = ROOT / "dashboard" / "pages_content.py"
OUT = ROOT / "outputs"

pytest.importorskip("streamlit.testing.v1", reason="the dashboard needs streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

WRAPPER = """import sys
sys.path.insert(0, {dashboard!r})
import pages_content as pc
pc.{func}()
"""


def _render(func: str) -> str:
    """Render one panel and return its text: the KPI tiles and the takeaways."""
    with tempfile.TemporaryDirectory() as tmp:
        wrapper = Path(tmp) / "page.py"
        wrapper.write_text(WRAPPER.format(dashboard=str(ROOT / "dashboard"), func=func))
        at = AppTest.from_file(str(wrapper), default_timeout=300)
        at.run()
        assert not at.exception, (
            f"the {func} panel raised: "
            + "".join(str(e.value) for e in at.exception)[:500])
        blocks = [m.value for m in at.markdown]
        assert blocks, f"the {func} panel rendered nothing"
        return "\n".join(blocks)


@pytest.fixture(scope="module")
def rendered() -> dict:
    """Each panel's own rendered text."""
    return {fn: _render(fn) for fn in
            ("panel_detection", "panel_recovery", "panel_rebap", "panel_scale",
             "panel_value")}


@pytest.fixture(scope="module")
def dash() -> str:
    return DASH.read_text(encoding="utf-8")


def _panel_body(src: str, func: str) -> str:
    """The source of one panel function."""
    start = src.index(f"def {func}(")
    nxt = src.find("\ndef ", start + 1)
    return src[start:nxt if nxt > 0 else len(src)]


# ------------------------------------------------------------------------------ panel 1
def test_panel_1_quotes_the_gate_from_the_artifact(rendered):
    """The gate the page shows is the strict one, read from gate_metrics.csv."""
    g = pd.read_csv(OUT / "study_20_weave_detector/gate_metrics.csv")
    strict = g[g["quantile"].astype(float) == 1.0].iloc[0]
    text = rendered["panel_detection"]
    assert f"{float(strict['threshold']):.5f}" in text, (
        f"the gate is {float(strict['threshold']):.5f}; the page must show that value")


def test_panel_1_quotes_the_false_alarm_count_from_the_artifact(rendered):
    """The ordinary-portfolio false alarms come from the 600-row artefact."""
    g = pd.read_csv(OUT / "study_20_weave_detector/gate_metrics.csv")
    thr = float(g[g["quantile"].astype(float) == 1.0].iloc[0]["threshold"])
    fa = pd.read_csv(OUT / "study_29_false_alarms/false_alarms.csv")
    fires = int((fa["signal_price_following"] > thr).sum())
    text = rendered["panel_detection"]
    assert f"{fires} of {len(fa)}" in text, (
        f"{fires} of {len(fa)} ordinary portfolios fire on the price-following "
        f"signal at the strict gate; the page must say that")
    assert f"{fires / len(fa):.2%}" in text, (
        f"the false-alarm rate is {fires / len(fa):.2%}; the page must state it")


def test_panel_1_states_both_gates_with_their_own_denominators(rendered):
    """Two operating points, two denominators: a claim that mixes them is a defect."""
    g = pd.read_csv(OUT / "study_20_weave_detector/gate_metrics.csv")
    strict = g[g["quantile"].astype(float) == 1.0].iloc[0]
    loose = g[g["quantile"].astype(float) == 0.99].iloc[0]
    text = rendered["panel_detection"]
    for row in (strict, loose):
        assert f"{int(row['real_days']):,}" in text, (
            f"the panel must state the day denominator {int(row['real_days']):,}")
        assert f"{float(row['precision']):.3f}" in text
        assert f"{float(row['recall']):.3f}" in text
        assert f"{float(row['f1']):.3f}" in text


def test_panel_1_compares_the_same_statistic_on_both_populations(dash):
    """The real portfolios' signal and the ordinary portfolios' must be the same thing.

    The real portfolios' artifact carries the price-following signal under the name
    signal_max (their library has no flat-rate family); the ordinary portfolios'
    artifact carries it as signal_price_following. Comparing the real portfolios'
    signal_max against the ordinary portfolios' OVERALL signal would mix two
    different statistics, because the ordinary library has the flat-rate family
    added and its overall signal is higher.
    """
    body = _panel_body(dash, "panel_detection")
    assert "signal_price_following" in body, (
        "the ordinary portfolios' price-following signal must be used")
    assert "signal_max" in body, (
        "the real portfolios' signal_max is the matching statistic")


def test_panel_1_reports_no_real_portfolio_firing_at_the_strict_gate(rendered):
    """The real portfolios set the gate, so none of them may fire above it."""
    claims = pd.read_csv(OUT / "study_20_weave_detector/portfolio_claims.csv")
    g = pd.read_csv(OUT / "study_20_weave_detector/gate_metrics.csv")
    thr = float(g[g["quantile"].astype(float) == 1.0].iloc[0]["threshold"])
    fires = int((claims["signal_max"] > thr).sum())
    text = rendered["panel_detection"]
    assert f"{fires} of {len(claims)}" in text, (
        f"{fires} of {len(claims)} real portfolios fire at the strict gate")


# ------------------------------------------------------------------------------ panel 2
def test_panel_2_reads_the_injected_truth_from_the_artifact(dash):
    """The injected counts are the study's, not the dashboard's.

    The check is on the SOURCE, because a number typed into the page would render
    the same value today and drift the moment the study changed: the count must be
    READ out of the artefact, so the assignment has to name the artefact's column.
    """
    arms = pd.read_csv(OUT / "study_20_weave_detector/injection_arms.csv")
    for col in ("injected_price_aware", "injected_flat_rate", "injected_evs"):
        assert col in arms.columns, (
            f"{col} must be in the artefact: the dashboard may not carry its own "
            f"copy of what was injected")
    body = _panel_body(dash, "panel_recovery")
    for col in ("injected_price_aware", "injected_evs"):
        assert re.search(rf'\w+\(\s*\w+\["{col}"\]\s*\)', body), (
            f"the panel must read {col} out of the artefact, not type it in")


def test_panel_2_quotes_the_injected_count_the_artefact_carries(rendered):
    """The number the page shows is the number the study injected."""
    arms = pd.read_csv(OUT / "study_20_weave_detector/injection_arms.csv").set_index("arm")
    target = arms.loc["C: + price-aware batteries (the target)"]
    combo = arms.loc["D: + both battery fleets and EVs"]
    text = rendered["panel_recovery"]
    assert str(int(target["injected_price_aware"])) in text
    assert str(int(combo["injected_evs"])) in text


def test_panel_2_quotes_the_recovery_from_the_artifact(rendered):
    """The recovered counts and their percentages come from the arms artefact."""
    arms = pd.read_csv(OUT / "study_20_weave_detector/injection_arms.csv").set_index("arm")
    target = arms.loc["C: + price-aware batteries (the target)"]
    combo = arms.loc["D: + both battery fleets and EVs"]
    text = rendered["panel_recovery"]
    rec_batt = float(target["claim_cheapest_n"])
    rec_ev = float(combo["claim_ev_cheapest_fleet"])
    inj_batt = int(target["injected_price_aware"])
    assert f"{rec_batt:.1f}" in text, f"the battery recovery is {rec_batt:.1f}"
    assert f"{rec_ev:.1f}" in text, f"the EV recovery is {rec_ev:.1f}"
    assert f"{rec_batt / inj_batt:.1%}" in text, (
        f"the recovery rate is {rec_batt / inj_batt:.1%}")
    assert f"{inj_batt}" in text


def test_the_recovery_ratio_is_not_off_by_a_hundred():
    """A percentage 100x too big is the classic artefact-of-a-copy defect."""
    arms = pd.read_csv(OUT / "study_20_weave_detector/injection_arms.csv").set_index("arm")
    target = arms.loc["C: + price-aware batteries (the target)"]
    rec = float(target["claim_cheapest_n"])
    inj = int(target["injected_price_aware"])
    assert 0 < rec / inj <= 1.5, (
        f"{rec:.1f} recovered from {inj} injected is {rec / inj:.1%}, which is not a "
        f"recovery rate")


# ------------------------------------------------------------------------------ panel 3
def test_panel_3_quotes_the_fleets_own_deviation_not_the_portfolio_total(dash):
    """Panel 3 must quote the fleet's arm, not the baseline arm.

    The portfolio's total error is dominated by the household base load, so a panel
    that quoted it would report a different quantity from the one it claims.
    """
    body = _panel_body(dash, "panel_rebap")
    assert "herd deviation (unforecast fleet)" in body, (
        "the panel must read the fleet's own deviation arm")
    # the row the KPI tiles read must be the fleet's row, not the baseline's
    assert re.search(r'herd_arm\s*=\s*s\.loc\["herd deviation \(unforecast fleet\)"\]',
                     body), (
        "the figures the panel shows must come from the fleet's own arm")


def test_panel_3_figures_are_not_the_portfolio_totals(rendered):
    """The fleet's deviation and the portfolio's total are different numbers.

    The panel must show BOTH, and they must not be the same figure: if the panel
    quoted the portfolio total under the fleet's label, the two would coincide.
    """
    s = pd.read_csv(OUT / "study_31_balancing_group/summary.csv")
    n = int(s["devices"].max())
    herd = s[(s.devices == n) & (s.arm == "herd deviation (unforecast fleet)")].iloc[0]
    base = s[(s.devices == n) & (s.arm == "baseline (no prices)")].iloc[0]
    assert float(herd["imbalance_mwh_per_year"]) != float(base["imbalance_mwh_per_year"]), (
        "the two arms must differ, or the panel's split means nothing")
    text = rendered["panel_rebap"]
    assert f"{float(herd['imbalance_mwh_per_year']):,.0f} MWh" in text
    assert f"{float(base['imbalance_mwh_per_year']):,.0f} MWh" in text


def test_panel_3_figures_match_the_study_artifact(rendered):
    s = pd.read_csv(OUT / "study_31_balancing_group/summary.csv")
    n = int(s["devices"].max())
    row = s[(s.devices == n) & (s.arm == "herd deviation (unforecast fleet)")].iloc[0]
    base = s[(s.devices == n) & (s.arm == "baseline (no prices)")].iloc[0]
    ours = s[(s.devices == n) & (s.arm == "fleet-aware (our model)")].iloc[0]
    oracle = s[(s.devices == n) & (s.arm == "oracle (herd known)")].iloc[0]
    text = rendered["panel_rebap"]
    assert f"{float(row['imbalance_mwh_per_year']):,.0f} MWh" in text, (
        f"the fleet's deviation is {float(row['imbalance_mwh_per_year']):,.0f} MWh")
    assert f"{float(row['exposure_eur_per_year']):,.0f} €" in text
    assert f"{float(row['cheap_window_share_of_exposure']):.1%}" in text
    assert f"{float(row['herd_peak_mw']):.2f} MW" in text
    assert f"{float(base['imbalance_mwh_per_year']):,.0f} MWh" in text, (
        "the portfolio's total imbalance must be quoted too")
    assert f"{float(base['exposure_eur_per_year']):,.0f} €" in text
    assert f"{float(ours['avoided_imbalance_mwh_per_year_vs_baseline']):,.0f} MWh" in text
    assert f"{float(ours['avoided_exposure_eur_per_year_vs_baseline']):,.0f} €" in text
    assert f"{float(oracle['avoided_imbalance_mwh_per_year_vs_baseline_oracle']):,.0f} MWh" in text


def test_panel_3_states_the_merit_order_slope(rendered):
    """The pricing assumption must be visible on the panel."""
    crv = pd.read_csv(OUT / "study_31_balancing_group/spread_curve.csv").iloc[0]
    text = rendered["panel_rebap"]
    assert f"{float(crv['slope_short_side_eur_mwh_per_mw']):.4f}" in text, (
        "the panel must state the merit-order slope it priced the exposure with")
    assert "EUR/MWh per MW" in text


# ------------------------------------------------------------------------------ panel 4
def test_panel_4_separates_the_linear_and_non_linear_parts(rendered):
    """The two effects are different quantities and must not be summed."""
    text = re.sub(r"<[^>]+>", " ", rendered["panel_scale"])
    low = text.lower()
    assert "the linear part" in low and "the non-linear part" in low, (
        "the panel must label the linear deviation volume and the market feedback "
        "separately")
    assert "must not be added together" in low


def test_panel_4_quotes_the_scaling_ladder_from_the_artifact(rendered):
    sweep = pd.read_csv(OUT / "study_6_rebap_threshold/sweep.csv")
    ladder = [10_000, 50_000, 100_000]
    s = sweep[(sweep.unanticipated_share == 1.0) & (sweep.national_devices.isin(ladder))
              & (sweep.scope == "national herd")].sort_values("national_devices")
    text = rendered["panel_scale"]
    assert f"{float(s['extra_imbalance_mean_abs_mw'].iloc[0]):.1f} MW" in text
    assert f"{float(s['mean_spread_shift_eur_mwh'].iloc[0]):.3f} EUR/MWh" in text
    assert f"{int(s['quarter_hours_crossing_zero'].iloc[0]):,}" in text
    assert f"{float(s['share_of_shift_in_those_hours'].iloc[0]):.0f}" in text


def test_panel_4_labels_fraunhofer_as_an_external_comparison(dash, rendered):
    """The measured ladder is ours; Fraunhofer's tiers are theirs.

    The repo's own measured ladder is 0.05 / 0.25 / 0.50 GW at 10k / 50k / 100k.
    Fraunhofer ISE's smallest published fleet is 100 MW. Presenting our numbers as
    Fraunhofer's would be a false attribution, so the panel must SAY that the
    comparison is external and must not attribute our ladder to them.
    """
    herd = pd.read_csv(OUT / "herding_feedback.csv")
    ladder = [10_000, 50_000, 100_000]
    h = herd[(herd.unanticipated_share == 1.0) & (herd.national_devices.isin(ladder))] \
        .sort_values("national_devices")
    body = _panel_body(dash, "panel_scale")
    low = body.lower()
    assert "fraunhofer" in low, "the external comparison must be named"
    assert "external comparison" in low, (
        "Fraunhofer's figures must be labelled as an external comparison")
    # our ladder must not be attributed to them
    assert "fraunhofer's own measurement" not in low, (
        "the measured ladder is this repo's; it must not be attributed to "
        "Fraunhofer ISE")
    text = rendered["panel_scale"]
    assert f"{float(h['peak_extra_imbalance_gw'].iloc[0]):.2f}" in text
    assert f"{float(h['peak_extra_imbalance_gw'].iloc[2]):.2f}" in text


# ------------------------------------------------------------------------------ panel 5
def test_panel_5_quotes_the_avoided_imbalance_and_euros(rendered):
    s = pd.read_csv(OUT / "study_31_balancing_group/summary.csv")
    n = int(s["devices"].max())
    ours = s[(s.devices == n) & (s.arm == "fleet-aware (our model)")].iloc[0]
    text = rendered["panel_value"]
    assert f"{float(ours['avoided_imbalance_mwh_per_year_vs_baseline']):,.0f} MWh" in text, (
        "the avoided imbalance must be quoted")
    assert f"{float(ours['avoided_exposure_eur_per_year_vs_baseline']):,.0f} €" in text


def test_panel_5_quotes_the_national_scale_from_the_artifact(rendered):
    herd = pd.read_csv(OUT / "herding_feedback.csv")
    ladder = [10_000, 50_000, 100_000]
    h = herd[(herd.unanticipated_share == 1.0) & (herd.national_devices.isin(ladder))] \
        .sort_values("national_devices")
    text = rendered["panel_value"]
    assert f"{float(h['eur_per_device_year_blind'].iloc[0]):,.0f} €" in text
    assert f"{float(h['eur_per_device_year_blind'].iloc[2]):,.0f} €" in text


def test_panel_5_says_the_euros_are_exposure(rendered):
    """Signed euros at today's reBAP can favour a WORSE forecast; the panel must say so."""
    text = rendered["panel_value"]
    assert "exposure" in text.lower()
    assert "whatever the sign" in text, (
        "the panel must say that the euros are exposure, not a signed cost")


def test_no_panel_prints_a_negative_zero(rendered):
    """A figure that rounds to zero must not be printed as "-0".

    At the smallest national scale the blind forecast is paid by luck of sign, so the
    saving between the two forecasts is a small NEGATIVE number. Printed with a
    thousands separator it reads "-0 €", which reads as zero and hides the sign the
    sentence is about.
    """
    for panel, text in rendered.items():
        flat = text.replace("−", "-").replace(",", "")
        assert "-0 " not in flat, (
            f"the {panel} panel prints a negative zero: it hides the sign of a "
            f"figure that rounds to zero")
        assert "-0%" not in flat, f"the {panel} panel prints a negative-zero percentage"


# ------------------------------------------------------------------------------ the page
def test_the_five_panels_page_has_all_five_panels(dash):
    body = dash[dash.index("def five_panels("):]
    for fn in ("panel_detection", "panel_recovery", "panel_rebap", "panel_scale",
               "panel_value"):
        assert f"{fn}()" in body, f"the page must call {fn}()"


def test_the_five_panels_page_carries_the_provenance_panel(dash):
    body = dash[dash.index("def five_panels("):]
    assert "provenance(" in body
    assert "modelled=[" in body and "measured=[" in body


def test_no_number_in_the_five_panels_page_is_typed_as_a_literal(dash):
    """The page may quote figures as TEXT, but it may not COMPUTE them.

    A literal in a KPI tile or a takeaway is prose (and is pinned by the checks
    above); a literal in an EXPRESSION is the renderer deciding something the
    study already decided, which is the drift the artefacts exist to prevent.

    The pattern here is the arithmetic the STUDIES do: the quarter-hour factor
    (0.25 h), the hours in a year (8760) and the year fraction (365.25). A page
    that multiplies a column by one of those has re-derived a study's metric.

    The scan covers the WHOLE five-panel section, from its constants to the end of
    the file: the panel functions sit ABOVE the page function, so a scan that
    started at the page function would never see the code that does the arithmetic.
    """
    marker = "# " + "-" * 90 + " five panels"
    start = dash.index(marker)
    body = dash[start:]
    for pat in (r"\*\s*0\.25", r"/\s*0\.25", r"\*\s*8760", r"/\s*8760",
                r"\*\s*365\.25", r"/\s*365\.25", r"365\.25\s*\*", r"8760\s*\*",
                r"0\.25\s*\*"):
        assert not re.search(pat, body), (
            f"the page applies the literal {pat}: a renderer that re-derives a "
            f"study's number becomes a second source of truth")
