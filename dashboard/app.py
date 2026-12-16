"""Forecasting the batteries you can't see: interactive results dashboard.

Run from the repository root:
    pip install -r requirements.txt -r requirements-dashboard.txt
    python scripts/build_dashboard_data.py      # once: 15-minute series for the interactive charts
    streamlit run dashboard/app.py
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

st.set_page_config(
    page_title="Forecasting the batteries you can't see",
    page_icon="⚡",
    layout="wide",
)

import importlib  # noqa: E402

import data  # noqa: E402
import pages_content as pc  # noqa: E402
import theme  # noqa: E402

# Streamlit keeps imported modules between reruns; reload so edits to these files always show.
for _m in (theme, data, pc):
    importlib.reload(_m)
setup_page = theme.setup_page

setup_page()

PAGE_GROUPS = {
    "Project": [
        st.Page(pc.northstar, title="North star: finding the hidden fleet", icon=":material/radar:",
                default=True),
        st.Page(pc.overview, title="Overview", icon=":material/space_dashboard:", url_path="overview"),
        st.Page(pc.market, title="Market context", icon=":material/bolt:", url_path="market"),
        st.Page(pc.five_panels, title="The five panels: end to end", icon=":material/dashboard:",
                url_path="five-panels"),
    ],
    "Studies": [
        st.Page(pc.synthetic, title="A & B: synthetic homes", icon=":material/science:", url_path="studies-a-b"),
        st.Page(pc.storenet, title="Real batteries (StoreNet)", icon=":material/battery_charging_full:",
                url_path="real-batteries"),
        st.Page(pc.weave_detector, title="Real meters: precision & recall", icon=":material/track_changes:",
                url_path="weave-detector"),
        st.Page(pc.flatrate, title="Price-aware or flat-rate?", icon=":material/price_check:",
                url_path="flat-rate"),
        st.Page(pc.population, title="Does any feeder follow the price?", icon=":material/trending_down:",
                url_path="population-timing"),
        st.Page(pc.realcheck, title="Real-data check", icon=":material/query_stats:", url_path="real-data-check"),
        st.Page(pc.study_c, title="C: real feeders", icon=":material/home:", url_path="study-c"),
        st.Page(pc.study_d, title="D: foreign herd", icon=":material/groups:", url_path="study-d"),
        st.Page(pc.study_e, title="E: improvements", icon=":material/trending_up:", url_path="study-e"),
        st.Page(pc.study_f, title="F: euros at real reBAP", icon=":material/euro:", url_path="study-f"),
    ],
    "Context": [
        st.Page(pc.plausibility, title="Are the herd sizes plausible?", icon=":material/fact_check:", url_path="plausibility"),
        st.Page(pc.methods, title="Methods & limitations", icon=":material/menu_book:", url_path="methods"),
    ],
}
# The default page's url_path is "" (it is served at "/"), so key the pages
# by their own url_path and give the default page its own name too.
_all_pages = [p for group in PAGE_GROUPS.values() for p in group]
pc.PAGES.update({p.url_path: p for p in _all_pages if p.url_path})
pc.PAGES["northstar"] = _all_pages[0]
try:
    nav = st.navigation(PAGE_GROUPS, position="top")  # Streamlit >= 1.46: menu across the top
except TypeError:
    nav = st.navigation(PAGE_GROUPS)

with st.sidebar:
    st.markdown("**Forecasting the batteries you can't see**")
    st.caption("A behaviour model for Germany's post-MiSpeL household fleet. DSR capstone · real "
               "FeederBW load 2023–25, real SMARD prices, real reBAP 2025–26. "
               "The price-steered herd is simulated.")

nav.run()
