"""Colours, Plotly template and small layout helpers shared by every page.

Colour follows the ROLE of a series, the same on every page:
    normal forecast (supplier's model without prices)  grey
    our model (joint virtual battery)                  blue
    generic machine learning (gradient boosting)      orange
    our model + boosting (hybrid)                      yellow
    oracle / perfect knowledge                         aqua
    herd / truth                                       violet
Palette checked with the dataviz validator (light mode). Orange, aqua and yellow are below text
contrast, so every chart names its series in a legend or on the axis, and has a table view.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

BLUE, ORANGE, AQUA, YELLOW, VIOLET = "#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2"
GREY, INK, INK2, GRID, SURFACE, PAGE = "#9a9a9a", "#191919", "#666666", "#e7e7e7", "#ffffff", "#f9f9f9"
SEQ = ["#cfe2f8", "#9cc3ef", "#6aa4e7", "#257de0", "#1a5aa3"]  # one hue, light -> dark


def role_color(name: str) -> str:
    n = name.lower()
    if "oracle" in n or "perfect" in n:
        return AQUA
    if "herd" in n and ("simulated" in n or "truth" in n or n.startswith("herd")):
        return VIOLET
    if "hybrid" in n or "gated" in n or ("library" in n and "gbm" in n) or "+ gbm" in n and "vb" in n:
        return YELLOW
    if "gbm" in n or "gradient" in n or "boost" in n or "generic ml" in n:
        return ORANGE
    if "vb" in n or "virtual battery" in n or "library" in n or "curves" in n or "kalman" in n:
        return BLUE
    if "normal" in n or "blind" in n:
        return GREY
    if "ridge" in n or "average" in n or "persistence" in n:
        return "#c4c4c4"
    return INK2


pio.templates["fleet"] = go.layout.Template(
    layout=dict(
        font=dict(family="Inter, -apple-system, Segoe UI, Roboto, sans-serif", size=13, color=INK),
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        colorway=[BLUE, ORANGE, AQUA, YELLOW, VIOLET],
        margin=dict(l=10, r=20, t=50, b=10),
        title=dict(font=dict(size=15, color=INK), x=0, xanchor="left"),
        xaxis=dict(gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=INK2), title_font=dict(color=INK2)),
        yaxis=dict(gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=INK2), title_font=dict(color=INK2)),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(color=INK2), title_text=""),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRID, font=dict(color=INK)),
        bargap=0.35,
    )
)
pio.templates.default = "fleet"

CSS = f"""
<style>
.block-container {{padding-top: 2.2rem; max-width: 1250px;}}
h1 {{font-weight: 650; letter-spacing: -0.02em;}}
h2, h3 {{font-weight: 600; letter-spacing: -0.01em;}}
.kpi {{background:{SURFACE}; border:1px solid {GRID}; border-radius:10px; padding:16px 18px; height:100%;}}
.kpi .label {{color:{INK2}; font-size:0.82rem; text-transform:uppercase; letter-spacing:0.04em;}}
.kpi .value {{color:{INK}; font-size:2.0rem; font-weight:650; line-height:1.15; margin-top:4px;}}
.kpi .sub {{color:{INK2}; font-size:0.85rem; margin-top:4px;}}
.kpi .bar {{height:4px; border-radius:2px; margin-bottom:10px; width:36px;}}
.lede {{color:{INK2}; font-size:1.05rem; max-width: 900px;}}
.takeaway {{border-left:3px solid {BLUE}; background:{SURFACE}; padding:10px 14px; border-radius:0 8px 8px 0; margin:6px 0 14px 0;}}
.takeaway ul {{margin:6px 0 0 0; padding-left:20px; line-height:1.6;}}
.takeaway li {{margin-bottom:7px;}}
.takeaway li:last-child {{margin-bottom:0;}}
.badge {{display:inline-block; padding:2px 8px; border-radius:10px; font-size:0.75rem; background:#eef4fc; color:#1a5aa3; margin-right:6px;}}
.badge.measured {{background:#eaf4ff; color:#1a5aa3;}}
.badge.modelled {{background:#f1ecfd; color:#4a2fa8;}}
.prov {{display:grid; grid-template-columns:1fr 1fr; gap:14px; margin:12px 0 18px 0;}}
.prov .card {{background:{SURFACE}; border:1px solid {GRID}; border-radius:10px; padding:14px 16px;}}
.prov .card.measured {{border-left:3px solid {BLUE};}}
.prov .card.modelled {{border-left:3px solid {VIOLET};}}
.prov .ttl {{font-size:0.78rem; text-transform:uppercase; letter-spacing:0.05em; color:{INK2}; margin-bottom:8px;}}
.prov ul {{margin:0; padding-left:18px; font-size:0.9rem; line-height:1.55; color:{INK};}}
.prov li {{margin-bottom:5px;}}
.prov .why {{margin-top:12px; font-size:0.92rem; color:{INK2}; line-height:1.55;}}
.prov .why b {{color:{INK};}}
@media (max-width: 900px) {{ .prov {{grid-template-columns:1fr;}} }}
</style>
"""


def setup_page() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, lede: str, badges: list[str] | None = None) -> None:
    st.title(title)
    if badges:
        st.markdown(" ".join(f'<span class="badge">{b}</span>' for b in badges), unsafe_allow_html=True)
    st.markdown(f'<p class="lede">{lede}</p>', unsafe_allow_html=True)


def badges_measured(*items: str) -> str:
    """Badge text for what on this page is real data."""
    return " · ".join(items)


def takeaway(text: str) -> None:
    st.markdown(f'<div class="takeaway">{text}</div>', unsafe_allow_html=True)


def takeaway_points(points: list[str]) -> None:
    """A bulleted explanation box.

    A dense paragraph is a table nobody reads, so a panel that has several
    things to say says them as separate points. The bold markers are
    **like this**, so each point can lead with its own subject.
    """
    items = "".join(f"<li>{_emphasise(p)}</li>" for p in points)
    st.markdown(f'<div class="takeaway"><ul>{items}</ul></div>', unsafe_allow_html=True)


def _emphasise(text: str) -> str:
    """Turn markdown-style **bold** into HTML <b>, for raw-HTML blocks.

    st.markdown(unsafe_allow_html=True) does not parse markdown, so a
    **bold** marker would show its asterisks.
    """
    import re
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)


def provenance(measured: list[str], modelled: list[str], why: str = "") -> None:
    """State what is measured and what is modelled, before any chart.

    The dashboard mixes real data (household load, prices, imbalance) with
    one modelled layer (the price-steered herd). A reader who meets a chart
    first cannot tell which is which, so the split is stated on the page
    rather than left to the methods page.
    """
    def items(xs: list[str]) -> str:
        return "".join(f"<li>{_emphasise(x)}</li>" for x in xs)

    st.markdown(
        f'<div class="prov">'
        f'<div class="card measured"><div class="ttl">Measured &mdash; real data</div>'
        f'<ul>{items(measured)}</ul></div>'
        f'<div class="card modelled"><div class="ttl">Modelled &mdash; one layer only</div>'
        f'<ul>{items(modelled)}</ul></div>'
        + (f'<div class="why" style="grid-column:1/-1">{_emphasise(why)}</div>' if why else "")
        + '</div>', unsafe_allow_html=True)


def kpi(col, label: str, value: str, sub: str = "", color: str = BLUE) -> None:
    col.markdown(f'<div class="kpi"><div class="bar" style="background:{color}"></div>'
                 f'<div class="label">{label}</div><div class="value">{value}</div>'
                 f'<div class="sub">{sub}</div></div>', unsafe_allow_html=True)


def show(fig: go.Figure, table: pd.DataFrame | None = None, key: str | None = None, height: int | None = None) -> None:
    """Draw a chart with a table view underneath (identity is never colour alone)."""
    if height:
        fig.update_layout(height=height)
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False}, key=key)
    if table is not None:
        with st.expander("Data table"):
            st.dataframe(table, width="stretch", hide_index=True)


def hbar(df: pd.DataFrame, label: str, value: str, title: str, xtitle: str, fmt: str = ".3f",
         colors: list[str] | None = None, ref: float | None = None, ref_name: str = "") -> go.Figure:
    """Horizontal bars, one per row, labelled on the axis and with the value at the bar end."""
    d = df.iloc[::-1]
    cols = colors[::-1] if colors else [role_color(x) for x in d[label]]
    fig = go.Figure(go.Bar(
        x=d[value], y=d[label], orientation="h", marker=dict(color=cols, cornerradius=4),
        text=[format(v, fmt) if pd.notna(v) else "" for v in d[value]], textposition="outside",
        textfont=dict(color=INK2, size=12), cliponaxis=False,
        hovertemplate="%{y}<br>%{x:" + fmt + "}<extra></extra>"))
    if ref is not None:
        fig.add_vline(x=ref, line=dict(color=INK2, dash="dot", width=1.5),
                      annotation_text=ref_name, annotation_position="top", annotation_font_color=INK2)
    fig.update_layout(title=title, xaxis_title=xtitle, yaxis_title=None, showlegend=False,
                      height=max(220, 46 * len(d) + 90))
    return fig
