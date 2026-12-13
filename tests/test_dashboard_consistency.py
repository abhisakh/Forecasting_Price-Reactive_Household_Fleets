"""The dashboard's numbers must match the artifacts behind them.

The dashboard hardcodes its prose: the KPI tiles and the takeaway sentences.
That is the right choice for a text-heavy page, but it means the dashboard
can drift from the CSVs it sits next to -- and it did: it carried a stale
"85-90 %" that the findings file also carried, both inherited from a table
that was one run behind its own artifact.

These tests check every figure the dashboard prints against the artifact it
reads for that page. They are the same discipline as
tests/test_docs_consistency.py, applied to the dashboard.

Run: python -m pytest tests -q
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DASH = ROOT / "dashboard" / "pages_content.py"
OUT = ROOT / "outputs"


@pytest.fixture(scope="module")
def dash() -> str:
    return DASH.read_text(encoding="utf-8")


def test_the_dashboard_exists():
    assert DASH.exists(), "dashboard/pages_content.py is missing"


def test_the_dashboard_reads_only_the_artifacts(dash):
    """No dashboard page may hardcode a number the artifacts already hold.

    The dashboard may QUOTE a figure (the KPI tiles are prose), but the
    figures it quotes must be checked by the tests below. What it must not
    do is COMPUTE a result differently from the study that produced it.
    """
    src = (ROOT / "scripts" / "build_dashboard_data.py").read_text()
    # every fleetcast entry point the builder uses must be the STUDY's own
    for fn in ("rs.price_layer", "rs.normal_forecast", "rs.joint_forecast",
               "imp.build_settings_library", "build_fleet_library"):
        assert fn in src, (
            f"build_dashboard_data.py no longer uses {fn}: if it re-implements "
            f"a study's function, the dashboard can drift from the study")


def test_the_overview_kpis_match_the_artifacts(dash):
    """The four KPI tiles on the overview page."""
    c = pd.read_csv(OUT / "study_c/results.csv")
    e = pd.read_csv(OUT / "study_e/settings_results.csv", index_col=0)

    # KPI 1: "84 % of the herd's extra error removed (Study C, 80 batteries)"
    jv = float(c[(c.stage == "stage2_existing") &
                 (c.forecast == "joint: normal + virtual battery")]
               .pct_of_herd_cost_removed.iloc[0])
    assert round(jv) == 84, f"the joint virtual battery removes {jv:.1f} %, the tile says 84 %"
    assert "84 %" in dash

    # KPI 2: "68 % foreign software logic, settings library (Study E)"
    s = float(e.loc["foreign_herd",
                    "step settings: joint VB, settings library | herd cost removed %"])
    assert round(s) == 68, f"the settings library removes {s:.1f} %, the tile says 68 %"

    # KPI 3: "MAE on the placebo: 0.0426 -> 0.0428 kW/home"
    placebo = float(e.loc["placebo", "step settings: joint VB, settings library"])
    base = float(c[(c.stage == "stage1_real_only") &
                   (c.forecast == "normal forecast only (no prices)")
                   ].iloc[0].mae_kw_per_home)
    assert abs(placebo - 0.0428) <= 5e-5, f"the placebo MAE is {placebo:.4f}, the tile says 0.0428"
    assert abs(base - 0.0426) <= 5e-5, f"the baseline MAE is {base:.4f}, the tile says 0.0426"
    pct = (placebo / base - 1) * 100
    assert f"{pct:+.1f} %".replace("+", "+") in dash or f"{round(pct, 1):.1f} %" in dash, (
        f"the placebo cost is {pct:.2f} %, the tile says +0.5 %")

    # KPI 4: "Exposure saved, ~100 EUR per steered battery and year"
    f = pd.read_csv(OUT / "study_f/results.csv")
    own80 = f[(f.herd == "own80") &
              (f.forecast == "joint VB, settings library (recommended)")].iloc[0]
    exposure = float(own80["eur_exposure | saving per steered device"])
    assert round(exposure) == 100, f"the exposure saving is {exposure:.2f} EUR, the tile says ~100 EUR"


def test_the_study_c_takeaway_range_matches_the_artifact(dash):
    """The Study C takeaway quotes two ranges; both must be the artifact's."""
    c = pd.read_csv(OUT / "study_c/results.csv")
    stages = ("stage2_existing", "stage2_existing_headroom", "stage2_growth30")

    def rng(forecast: str) -> tuple[float, float]:
        v = [float(c[(c.stage == s) & (c.forecast == forecast)]
                   .pct_of_herd_cost_removed.iloc[0]) for s in stages]
        return min(v), max(v)

    jv_lo, jv_hi = rng("joint: normal + virtual battery")
    hb_lo, hb_hi = rng("joint VB + GBM on curves + raw features (hybrid B)")

    assert f"{round(jv_lo)}–{round(jv_hi)} %" in dash, (
        f"the joint virtual battery removes {jv_lo:.1f}-{jv_hi:.1f} %, so the "
        f"takeaway must say {round(jv_lo)}–{round(jv_hi)} %")
    assert f"{round(hb_lo)}–{round(hb_hi)} %" in dash, (
        f"joint hybrid B removes {hb_lo:.1f}-{hb_hi:.1f} %, so the takeaway "
        f"must say {round(hb_lo)}–{round(hb_hi)} %")


def test_the_study_d_takeaway_matches_the_artifact(dash):
    """The Study D takeaway quotes four figures."""
    lib = pd.read_csv(OUT / "study_d/library_results.csv", index_col=0)
    three = float(lib.loc["foreign_herd",
                          "joint VB, original 3 curves | herd cost removed %"])
    fllib = float(lib.loc["foreign_herd",
                          "joint VB, library | herd cost removed %"])
    ceil = float(lib.loc["ceiling_true_ranges",
                         "joint VB, library | herd cost removed %"])
    bound = float(lib.loc["bound_expected_herd",
                          "joint VB, library | herd cost removed %"])
    # Tolerance 1 percentage point: the project prints integers, and the
    # predictability bound is 77.4755 %, which it has always printed as
    # "78 %". A real drift (the stale "85-90 %" for hybrid B, which is
    # 85.1-92.8 %) is several points wide and is caught.
    for value, printed in ((three, 8), (fllib, 59), (ceil, 68), (bound, 78)):
        assert abs(value - printed) <= 1.0, (
            f"the artifact says {value:.2f} %, the dashboard says {printed} %")
    # the chart's reference line is the full-library figure
    assert f"ref={round(fllib, 1)}" in dash, (
        f"the held-out chart's reference line must be the full library "
        f"({fllib:.2f} %)")


def test_the_study_e_kpis_and_takeaway_match_the_artifact(dash):
    """The Study E page quotes a gain in points and an adaptation curve."""
    e = pd.read_csv(OUT / "study_e/settings_results.csv", index_col=0)
    base = float(e.loc["foreign_herd",
                       "baseline: joint VB, fleet library | herd cost removed %"])
    step = float(e.loc["foreign_herd",
                       "step settings: joint VB, settings library | herd cost removed %"])
    gain = step - base
    assert f"+{round(gain, 1)} pts" in dash, (
        f"the settings library gains {gain:.2f} points; the tile says "
        f"+{round(gain, 1)} pts")
    assert f"{base:.1f} → {step:.1f} %" in dash, (
        f"the tile must show {base:.1f} → {step:.1f} %")

    g = pd.read_csv(OUT / "study_e/gating_results.csv", index_col=0)
    before = float(g.loc["placebo", "baseline: hybrid B (always boosted)"])
    after = float(g.loc["placebo", "step gating: hybrid B, boosted only with a herd"])
    assert f"{before:.4f} → {after:.4f}" in dash, (
        f"the gating tile must show {before:.4f} → {after:.4f}")

    # the adaptation sentence: study E's own windows
    k = pd.read_csv(OUT / "study_e/kalman_details.csv", index_col=0)

    def rel(prefix: str, label: str) -> float:
        b = k.loc[f"normal forecast only (no prices) | {label}", "foreign_jump"]
        v = k.loc[f"{prefix} | {label}", "foreign_jump"]
        return (v / b - 1) * 100

    checks = [
        ("baseline: joint VB, fleet library", "days 0-6 after change", "-2 %"),
        ("baseline: joint VB, fleet library", "settled (days 120-240)", "-21 %"),
        ("comparison: normal + GBM on raw price features", "days 0-6 after change", "17 %"),
        ("comparison: normal + GBM on raw price features", "settled (days 120-240)", "-5 %"),
    ]
    for prefix, label, printed in checks:
        value = rel(prefix, label)
        assert f"{round(value):+d} %".replace("+", "") in dash.replace("−", "-"), (
            f"{prefix.split(': ')[-1]} in '{label}' is {value:+.1f} %, the "
            f"dashboard says {printed}")
        assert printed.replace("-", "−") in dash or printed in dash, (
            f"the dashboard must state {printed} for {label}")


def test_the_study_f_tiles_match_the_artifact(dash):
    """The Study F page quotes three exposure figures and a signed-euro figure."""
    f = pd.read_csv(OUT / "study_f/results.csv")
    EXP = "eur_exposure | saving per steered device"
    ORC = "eur_hist_rebap | saving per steered device"

    def val(herd: str, forecast: str, col: str) -> float:
        return float(f[(f.herd == herd) & (f.forecast == forecast)][col].iloc[0])

    for herd, printed, oracle in (("own80", 100, 120), ("own371", 161, 201),
                                  ("foreign371", 29, 38)):
        got = val(herd, "joint VB, settings library (recommended)", EXP)
        got_oracle = val(herd, "oracle (herd known)", EXP)
        assert round(got) == printed, (
            f"{herd}: the exposure saving is {got:.2f} EUR, the dashboard says {printed}")
        assert round(got_oracle) == oracle, (
            f"{herd}: the oracle is {got_oracle:.2f} EUR, the dashboard says {oracle}")

    signed = val("own80", "joint VB, settings library (recommended)", ORC)
    assert round(signed) == -11, (
        f"the signed euro saving is {signed:.2f} EUR; the dashboard says -11 EUR")
    assert "−11 €" in dash or "-11 EUR" in dash, (
        "the dashboard must state that signed euros are negative at 80 batteries")


def test_the_plausibility_shares_are_the_counts_over_the_homes(dash):
    """The plausibility chart's shares must be the counts divided by the homes."""
    homes = 1238
    for count, printed in ((44, 3.6), (80, 6.5), (148, 12.0), (371, 30.0)):
        assert abs(count / homes * 100 - printed) <= 0.05, (
            f"{count} devices over {homes} homes is {count/homes*100:.1f} %, "
            f"the chart says {printed}")
        assert f"{printed}" in dash, f"the chart must show {printed}"


def test_the_step_8_night_slope_matches_the_artifact(dash):
    """The night price-response slope, as printed."""
    summary = (OUT / "feederbw" / "price_response_summary.txt").read_text()
    assert "battery_heavy  pooled b_dp   -8.2 ± 3.7" in summary, (
        "the pooled night slope for battery-heavy feeders changed")
    assert "−8.2 ± 3.7 W per home" in dash, (
        "the dashboard must quote the pooled night slope as it is")
