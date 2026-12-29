"""Ordinis — nonprofit finance dashboard."""

from __future__ import annotations

import hashlib
import html
import io
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import importlib
from dotenv import load_dotenv

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

load_dotenv(Path(__file__).resolve().parent / ".env")

import financial_analysis
import kpi_ranges

# Streamlit re-runs app.py without reloading helper modules; refresh if code is stale.
if not hasattr(financial_analysis, "category_breakdown_for_range") or not hasattr(
    financial_analysis, "merge_correction_rules"
):
    financial_analysis = importlib.reload(financial_analysis)
if not hasattr(kpi_ranges, "custom_window_date_bounds"):
    kpi_ranges = importlib.reload(kpi_ranges)

from financial_analysis import (
    AnalysisResult,
    analyze,
    apply_ledger_corrections,
    correction_apply_stats,
    detect_column_mapping,
    ledger_category_profiles,
    merge_correction_rules,
    category_breakdown_for_latest_period,
    category_breakdown_for_range,
    format_pct_change,
    format_period_label,
    prior_period_phrase,
    read_spreadsheet_bytes,
    refresh_analysis_from_ledger,
    supplement_corrections_from_clarifications,
    trend_axis_title,
    trend_range_label,
    trends_for_ledger_slice,
)
from kpi_ranges import (
    compute_kpi_custom_window,
    custom_window_date_bounds,
    slice_ledger_by_dates,
)
import upload_store
import supabase_client

# Streamlit re-runs app.py without reloading helper modules; refresh if code is stale.
if not all(
    hasattr(supabase_client, name)
    for name in (
        "is_configured",
        "sign_in",
        "sign_up",
        "restore_session",
        "sign_out",
        "load_profile",
        "_email_already_registered",
        "apply_session",
        "create_organization",
        "join_organization",
        "list_my_organizations",
        "save_organization_schedule",
        "schedule_from_org",
        "upsert_profile",
    )
):
    supabase_client = importlib.reload(supabase_client)

# Streamlit re-runs app.py without reloading helper modules; refresh if code is stale.
if not all(
    hasattr(upload_store, name)
    for name in (
        "active_records",
        "get_excluded_ids",
        "set_excluded_ids",
        "load_combined_dataframe",
        "load_upload_dataframe",
        "record_by_id",
        "upload_file_path",
        "context_key",
        "load_overview_range",
        "save_overview_range",
        "load_volunteer_schedule",
        "save_volunteer_schedule",
        "volunteer_schedule_exists",
        "load_chat_threads",
        "save_chat_threads",
        "chat_threads_exists",
    )
):
    upload_store = importlib.reload(upload_store)

import ai_assistant

if not all(
    hasattr(ai_assistant, name)
    for name in (
        "gemini_chat_completion",
        "gemini_model",
        "generate_ledger_corrections",
        "heuristic_ledger_corrections",
        "heuristic_data_clarification_from_user_message",
        "is_data_correction_message",
    )
):
    ai_assistant = importlib.reload(ai_assistant)

KpiTimeUnit = Literal["day", "month", "year"]
from ai_assistant import (
    AIInsight,
    ai_env_diagnostics,
    ai_error_message,
    ai_setup_hint,
    build_financial_context,
    chat_with_financial_context,
    generate_ai_insights,
    generate_ledger_corrections,
    generate_overview_adjustment,
    get_ai_client,
    heuristic_data_clarification_from_user_message,
    heuristic_ledger_corrections,
    is_data_correction_message,
    insights_from_advice,
    gemini_api_key,
    gemini_model,
    try_extract_data_clarification,
)
import volunteers

if not all(
    hasattr(volunteers, name)
    for name in ("add_time_slot", "scheduled_day_names", "slot_when_label", "update_time_slot_details")
):
    volunteers = importlib.reload(volunteers)

from volunteers import (
    HOURS_12,
    MINUTES,
    PERIOD_CHOICES,
    WEEKDAY_NAMES,
    WEEKDAY_SHORT,
    DayTimeSlot,
    VolunteerCategory,
    VolunteerShift,
    add_category,
    add_shift,
    add_time_slot,
    category_in_use,
    category_name,
    count_assigned,
    format_shift_range,
    monday_of,
    parse_12h_time,
    remove_category,
    remove_shift,
    remove_shifts_for_slot,
    remove_time_slot,
    requirement_for_slot,
    shifts_for_slot,
    shifts_for_week,
    slot_by_id,
    slot_is_highlighted,
    slot_title,
    slot_when_label,
    scheduled_day_names,
    update_time_slot_details,
    slots_for_day,
    slots_for_week,
    week_label,
)

APP_NAME = "Ordinis"

st.set_page_config(
    page_title=APP_NAME,
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)

THEME_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600&family=Inter:wght@400;500;600&display=swap');

:root {
    --bg: #0a0c10;
    --surface: #12151c;
    --surface-2: #181c26;
    --border: #252a36;
    --text: #eef0f4;
    --muted: #8b919e;
    --teal: #3ecf8e;
    --teal-dim: #1a3d32;
    --gold: #c9a227;
    --gold-dim: #3d3420;
}

.stApp { background: var(--bg); color: var(--text); font-family: 'Inter', sans-serif; }
.block-container { padding: 1.5rem 2rem 3rem; max-width: 1280px; }
header[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] {
    background: #0d1016 !important;
    border-right: 1px solid var(--border);
    min-width: 220px;
}
[data-testid="stSidebar"] .stMarkdown { color: var(--muted); }
[data-testid="stMetricValue"] { color: var(--teal); }
.stButton > button[kind="primary"] {
    background: var(--teal) !important;
    color: #0a0c10 !important;
    border: none !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
}
[data-testid="stSidebar"] .stButton > button[kind="secondary"] {
    background: transparent !important;
    color: var(--muted) !important;
    border: none !important;
    text-align: left !important;
    padding-left: 0.5rem !important;
}
.stButton > button[kind="secondary"] {
    background: #151922 !important;
    color: #aeb4bf !important;
    border: 1px solid var(--border) !important;
    border-radius: 999px !important;
    font-size: 0.78rem !important;
    text-align: left !important;
}

.brand-title {
    font-family: 'Cormorant Garamond', Georgia, serif;
    font-size: 1.85rem;
    font-weight: 600;
    color: var(--teal);
    letter-spacing: -0.02em;
    margin: 0;
    line-height: 1.1;
}
.brand-sub {
    font-size: 0.62rem;
    letter-spacing: 0.18em;
    color: var(--muted);
    margin-top: 0.35rem;
}
.page-title {
    font-family: 'Cormorant Garamond', Georgia, serif;
    font-size: 2.35rem;
    font-weight: 600;
    margin: 0 0 0.25rem 0;
    color: var(--text);
}
.page-sub { color: var(--muted); font-size: 0.95rem; margin-bottom: 1.75rem; }

.kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 1rem;
    margin-bottom: 1.25rem;
}
@media (max-width: 900px) { .kpi-grid { grid-template-columns: repeat(2, 1fr); } }
.kpi-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.1rem 1.25rem;
}
.kpi-label { font-size: 0.72rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; }
.kpi-value { font-size: 1.65rem; font-weight: 600; color: var(--teal); margin: 0.35rem 0 0.2rem; }
.kpi-value.neutral { color: var(--text); }
.kpi-delta { font-size: 0.78rem; color: var(--muted); }
.kpi-delta.up { color: var(--teal); }
.kpi-delta.warn { color: var(--gold); }

.panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.25rem 1.35rem;
    height: 100%;
}
.panel-title { font-size: 0.95rem; font-weight: 600; margin: 0; color: var(--text); }
.panel-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.75rem;
}
.panel-range { font-size: 0.68rem; color: var(--muted); letter-spacing: 0.08em; margin-top: 0.35rem; }
.chart-legend { display: flex; gap: 1rem; font-size: 0.72rem; color: var(--muted); white-space: nowrap; }
.legend-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 0.35rem; }
.legend-dot.rev { background: var(--teal); }
.legend-dot.exp { background: var(--gold); }
.panel-shell {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.25rem 1.35rem;
    min-height: 380px;
}
[data-testid="stVerticalBlockBorderWrapper"] {
    background: var(--surface) !important;
    border-color: var(--border) !important;
    border-radius: 12px !important;
    padding: 1.15rem 1.25rem 0.75rem !important;
}
[data-testid="stAltairChart"] { margin-top: 0; }
.empty-chart {
    color: var(--muted);
    font-size: 0.88rem;
    padding: 4rem 1rem;
    text-align: center;
}

.cost-row { margin-bottom: 0.85rem; }
.cost-head { display: flex; justify-content: space-between; font-size: 0.82rem; margin-bottom: 0.35rem; }
.cost-name { color: var(--text); }
.cost-amt { color: var(--muted); }
.cost-bar {
    height: 6px;
    background: #1e2430;
    border-radius: 99px;
    overflow: hidden;
}
.cost-fill { height: 100%; border-radius: 99px; }
.cost-fill.rev { background: linear-gradient(90deg, #2a9d6a, var(--teal)); }
.cost-fill.exp { background: linear-gradient(90deg, #9a7b1a, var(--gold)); }
.cost-amt-rev { color: var(--teal) !important; font-weight: 500; }
.cost-amt-exp { color: var(--gold) !important; font-weight: 500; }
.cost-section-label {
    display: flex; align-items: center; gap: 0.4rem;
    color: #8b919e; font-size: 0.72rem; margin: 0 0 0.5rem;
    text-transform: uppercase; letter-spacing: 0.04em;
}
.cost-section-label.rev .legend-dot { background: var(--teal); }
.cost-section-label.exp .legend-dot { background: var(--gold); }

.cta-banner {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    background: linear-gradient(90deg, #0f2922 0%, #12151c 100%);
    border: 1px solid #1e4035;
    border-radius: 12px;
    padding: 1.1rem 1.35rem;
    margin-top: 1.25rem;
}
.cta-title { font-weight: 600; font-size: 0.95rem; margin: 0; }
.cta-sub { font-size: 0.8rem; color: var(--muted); margin: 0.25rem 0 0; }

.nav-active {
    background: var(--teal-dim) !important;
    color: var(--teal) !important;
    border-radius: 8px !important;
    border: 1px solid #2a5c48 !important;
    width: 100%;
}
div[data-testid="stMetric"] {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 0.85rem 1rem;
}
div[data-testid="stMetricLabel"] { color: var(--muted) !important; font-size: 0.72rem !important; }
[data-testid="stMetricValue"] { color: var(--text) !important; font-size: 1.5rem !important; }
[data-testid="column"]:first-of-type [data-testid="stMetricValue"] { color: var(--teal) !important; }
div[data-testid="stMetricDelta"] { font-size: 0.78rem !important; }

.insight-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.1rem 1.25rem;
    margin-bottom: 0.85rem;
    border-left: 3px solid var(--teal);
}
.insight-card.action { border-left-color: #e57373; }
.insight-card.watch { border-left-color: var(--gold); }
.insight-tag { font-size: 0.68rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }
.insight-title { font-weight: 600; margin: 0.35rem 0; }
.insight-body { font-size: 0.88rem; color: var(--muted); margin: 0; line-height: 1.45; }
.insight-card-rich {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.15rem 1.25rem;
    margin-bottom: 0.85rem;
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    align-items: flex-start;
}
.insight-card-rich .insight-title {
    font-family: 'Cormorant Garamond', Georgia, serif;
    font-size: 1.15rem;
    font-weight: 600;
    margin: 0.35rem 0 0.5rem;
}
.insight-tag.cost { color: var(--gold); }
.insight-tag.efficiency { color: var(--teal); }
.insight-tag.opportunity { color: var(--teal); }
.insight-tag.risk { color: #e57373; }
.insight-kpi { text-align: right; min-width: 4.5rem; }
.insight-kpi-big {
    font-family: 'Cormorant Garamond', Georgia, serif;
    font-size: 1.55rem;
    font-weight: 600;
    color: var(--text);
    line-height: 1.1;
}
.insight-kpi-lbl { font-size: 0.68rem; color: var(--muted); margin-top: 0.2rem; }
.chat-history { max-height: 16rem; overflow-y: auto; margin-bottom: 0.75rem; }

.chat-shell {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.25rem 1.15rem 1rem;
    min-height: 34rem;
    display: flex;
    flex-direction: column;
}
.chat-shell-title {
    font-family: 'Cormorant Garamond', Georgia, serif;
    font-size: 1.45rem;
    font-weight: 600;
    margin: 0;
    color: var(--text);
}
.chat-shell-sub { font-size: 0.82rem; color: var(--muted); margin: 0.2rem 0 1.1rem; }
.chat-from {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.72rem;
    color: var(--muted);
    margin-bottom: 0.45rem;
}
.chat-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--teal); }
.chat-bubble {
    background: #181c26;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.85rem 0.95rem;
    font-size: 0.86rem;
    line-height: 1.45;
    color: #c5c9d2;
    margin-bottom: 1rem;
}
.chat-spacer { flex: 1; min-height: 1rem; }
.chat-pills { display: flex; flex-direction: column; gap: 0.45rem; margin-bottom: 0.75rem; }
.chat-pill {
    display: block;
    width: 100%;
    text-align: left;
    background: #151922;
    border: 1px solid var(--border);
    border-radius: 999px;
    color: #aeb4bf;
    font-size: 0.78rem;
    padding: 0.45rem 0.85rem;
    cursor: default;
}
.chat-input-row {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 0.55rem;
    align-items: center;
}
.chat-input-faux {
    background: #10141c;
    border: 1px solid var(--border);
    border-radius: 8px;
    color: #6f7684;
    font-size: 0.82rem;
    padding: 0.65rem 0.75rem;
}
.chat-send {
    width: 2.35rem;
    height: 2.35rem;
    border-radius: 8px;
    background: var(--teal);
    color: #0a0c10;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    border: none;
}
.chat-note { font-size: 0.72rem; color: var(--muted); margin-top: 0.55rem; text-align: center; }

.chat-panel-header-text { flex: 1; min-width: 0; }
.chat-thread-bar {
    display: flex; flex-wrap: wrap; gap: 0.35rem;
    margin: 0 0 0.65rem; align-items: center;
}
.chat-thread-label {
    font-size: 0.68rem; color: var(--muted);
    margin-right: 0.25rem; text-transform: uppercase;
    letter-spacing: 0.05em;
}
.insights-page-anchor { display: none; }
:root {
    --st-toolbar-height: 3.75rem;
    /* Space from viewport top to the chat column (toolbar + main padding). */
    --insights-chrome-top: 4.5rem;
    --chat-page-pad: 0.75rem;
}
.block-container:has(.insights-page-anchor) {
    padding-top: 0.65rem;
    padding-bottom: 0.25rem;
    min-height: calc(100dvh - var(--insights-chrome-top));
}
.block-container:has(.insights-page-anchor) > div[data-testid="stVerticalBlock"] {
    gap: 0.75rem;
}
.block-container:has(.insights-page-anchor) [data-testid="column"]:has(.chat-panel-marker) {
    position: sticky;
    top: var(--st-toolbar-height);
    align-self: flex-start;
    height: calc(100dvh - var(--insights-chrome-top) - var(--chat-page-pad));
    max-height: calc(100dvh - var(--insights-chrome-top) - var(--chat-page-pad));
    overflow: hidden;
}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.chat-panel-marker) {
    height: 100% !important;
    min-height: 0 !important;
    max-height: 100% !important;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.chat-panel-marker) > div[data-testid="stVerticalBlock"] {
    flex: 1 1 auto;
    min-height: 0;
    display: flex !important;
    flex-direction: column !important;
}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.chat-panel-marker) [data-testid="stChatMessage"],
div[data-testid="stVerticalBlockBorderWrapper"]:has(.chat-panel-marker) [data-testid="stChatMessageContent"] {
    max-height: none !important;
    overflow: visible !important;
}
.st-key-chat_panel_stack,
.st-key-chat_panel_stack > div[data-testid="stVerticalBlock"] {
    flex: 1 1 auto !important;
    min-height: 0 !important;
    display: flex !important;
    flex-direction: column !important;
}
.st-key-chat_msgs_scroll,
.st-key-chat_msgs_scroll > div[data-testid="stVerticalBlock"] {
    flex: 1 1 auto !important;
    min-height: 0 !important;
}
.st-key-chat_msgs_scroll [data-testid="stVerticalBlock"] > div[style*="overflow"] {
    height: 100% !important;
    max-height: 100% !important;
    min-height: 6rem !important;
}
.st-key-chat_input_footer {
    flex: 0 0 auto !important;
    margin-top: auto !important;
    padding-top: 0.35rem;
}

.cal-grid {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 0.65rem;
    margin-top: 1rem;
}
@media (max-width: 1100px) { .cal-grid { grid-template-columns: repeat(2, 1fr); } }
.cal-day {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 0.85rem 0.75rem;
    min-height: 10rem;
}
.cal-day-head {
    font-size: 0.72rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 0.15rem;
}
.cal-day-date { font-weight: 600; font-size: 0.9rem; margin-bottom: 0.65rem; color: var(--text); }
.cal-slot {
    background: #151922;
    border: 1px solid #2a3344;
    border-left: 3px solid var(--teal);
    border-radius: 8px;
    padding: 0.45rem 0.5rem;
    margin-bottom: 0.45rem;
    font-size: 0.78rem;
}
.cal-slot-name { font-weight: 600; color: var(--text); }
.cal-slot-time { color: var(--muted); font-size: 0.72rem; }
.cal-slot-role { color: var(--teal); font-size: 0.68rem; margin-top: 0.15rem; }
.cal-empty { color: var(--muted); font-size: 0.75rem; font-style: italic; }
.cal-half { margin-bottom: 0.65rem; }
.cal-half-label {
    font-size: 0.65rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 0.35rem;
    padding-bottom: 0.25rem;
    border-bottom: 1px solid var(--border);
}
.cal-half-empty { color: var(--muted); font-size: 0.72rem; font-style: italic; margin-bottom: 0.25rem; }
.cal-time-block {
    background: #151922;
    border: 1px solid #2a3344;
    border-radius: 10px;
    padding: 0.55rem 0.55rem 0.45rem;
    margin-bottom: 0.55rem;
}
.cal-block-time {
    font-size: 0.72rem;
    font-weight: 600;
    color: var(--teal);
    letter-spacing: 0.02em;
    margin-bottom: 0.35rem;
}
.cal-block-needs { font-size: 0.68rem; color: var(--muted); margin-bottom: 0.35rem; line-height: 1.35; }
.cal-need-full { color: var(--teal); }
.cal-need-open { color: var(--gold); }
.cal-block-empty { font-size: 0.7rem; color: var(--muted); font-style: italic; }
.cal-day-view-wrap {
    width: 100%;
    margin-top: 0.75rem;
    display: flex;
    flex-direction: column;
    min-height: min(34vh, 390px);
}
.cal-day-single {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.25rem 1.35rem 1.5rem;
    width: 100%;
    max-width: none;
    flex: 1;
    display: flex;
    flex-direction: column;
    min-height: inherit;
    box-sizing: border-box;
}
.cal-day-single-head {
    font-size: 1.25rem;
    font-weight: 600;
    color: var(--text);
    margin-bottom: 0.2rem;
}
.cal-day-single-sub {
    font-size: 0.88rem;
    color: var(--muted);
    margin-bottom: 1rem;
    padding-bottom: 0.65rem;
    border-bottom: 1px solid var(--border);
}
.cal-day-single-body {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 0.85rem;
    min-height: 0;
    justify-content: center;
    align-items: center;
    width: 100%;
    padding: 0.5rem 0 0.75rem;
}
.cal-day-view-wrap .cal-time-block {
    flex: 0 0 auto;
    width: min(94%, 40rem);
    min-height: 5.75rem;
    padding: 1rem 1.15rem;
    margin-bottom: 0;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    text-align: center;
}
.cal-day-view-wrap .cal-block-title,
.cal-day-view-wrap .cal-block-event-badge {
    text-align: center;
}
.cal-day-view-wrap .cal-block-time {
    font-size: 0.94rem;
    margin-bottom: 0.5rem;
}
.cal-day-view-wrap .cal-block-needs {
    font-size: 0.84rem;
    margin-bottom: 0.55rem;
}
.cal-day-view-wrap .cal-block-title {
    font-size: 0.98rem;
}
.cal-day-view-wrap .cal-slot {
    width: 100%;
    max-width: 22rem;
    padding: 0.65rem 0.75rem;
    font-size: 0.88rem;
    margin-left: auto;
    margin-right: auto;
}
.cal-day-view-wrap .cal-slot-name { font-size: 0.92rem; }
.cal-day-view-wrap .cal-slot-role { font-size: 0.78rem; }
.cal-day-view-wrap .cal-block-empty {
    font-size: 0.84rem;
}
.vol-signup-anchor {
  scroll-margin-top: 1.25rem;
}
.cal-day-view-wrap .cal-empty {
    flex: 0 0 auto;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 6rem;
    font-size: 0.9rem;
    width: min(94%, 40rem);
    text-align: center;
}
.cal-time-block-highlight {
    border-color: var(--gold);
    box-shadow: inset 0 0 0 1px rgba(201, 162, 39, 0.45);
    background: linear-gradient(180deg, #1a1810 0%, #151922 100%);
}
.cal-block-title {
    font-size: 0.88rem;
    font-weight: 600;
    color: var(--gold);
    margin-bottom: 0.2rem;
    line-height: 1.25;
}
.cal-block-event-badge {
    display: inline-block;
    font-size: 0.62rem;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #0a0c10;
    background: var(--gold);
    border-radius: 4px;
    padding: 0.12rem 0.35rem;
    margin-bottom: 0.35rem;
}
"""
st.markdown(f"<style>{THEME_CSS}</style>", unsafe_allow_html=True)


def _html(content: str) -> None:
    """Render HTML blocks (avoids raw tags showing as plain text)."""
    st.html(content)


def _money(value: float) -> str:
    return f"${value:,.0f}"


def _period_heading(label: str) -> str:
    return label.upper() if label else ""


_KPI_UNIT_LABELS = ("Day", "Month", "Year")
_KPI_UNIT_MAP: dict[str, KpiTimeUnit] = {
    "Day": "day",
    "Month": "month",
    "Year": "year",
}
_KPI_DEFAULTS: dict[str, tuple[str, int]] = {
    "revenue": ("Month", 1),
    "expenses": ("Month", 1),
    "net": ("Month", 1),
    "burn": ("Day", 30),
}


def _range_unit_count(prefix: str, default_unit: str, default_count: int) -> tuple[KpiTimeUnit, int]:
    unit_label = st.session_state.get(f"{prefix}_unit", default_unit)
    count_val = int(st.session_state.get(f"{prefix}_count", default_count))
    return _KPI_UNIT_MAP.get(str(unit_label), "month"), count_val


def _normalize_saved_range(raw: Any, default: tuple[str, int]) -> dict[str, int | str]:
    unit_default, count_default = default
    if isinstance(raw, dict):
        unit = str(raw.get("unit") or unit_default)
        if unit not in _KPI_UNIT_LABELS:
            unit = unit_default
        try:
            count = int(raw.get("count", count_default))
        except (TypeError, ValueError):
            count = count_default
        return {"unit": unit, "count": max(1, min(count, 999))}
    return {"unit": unit_default, "count": count_default}


def _applied_saved_range(scope: str, default: tuple[str, int]) -> tuple[KpiTimeUnit, int]:
    key = f"{scope}_range_saved"
    saved = _normalize_saved_range(st.session_state.get(key), default)
    if st.session_state.get(key) != saved:
        st.session_state[key] = saved
    unit_label = str(saved["unit"])
    return _KPI_UNIT_MAP.get(unit_label, "month"), int(saved["count"])


def _saved_range_caption(scope: str, default: tuple[str, int]) -> str:
    unit_label, count = _applied_saved_range(scope, default)
    word = {"day": ("day", "days"), "month": ("month", "months"), "year": ("year", "years")}[unit_label]
    label = word[0] if count == 1 else word[1]
    return f"Saved range: last {count} {label}"


def _range_form_with_apply(
    prefix: str,
    scope: str,
    default_unit: str,
    default_count: int,
    *,
    submit_label: str = "Apply",
) -> tuple[KpiTimeUnit, int]:
    """Edit a draft range; commit to session only when the user clicks Apply."""
    default = (default_unit, default_count)
    saved_key = f"{scope}_range_saved"
    saved = _normalize_saved_range(st.session_state.get(saved_key), default)
    if st.session_state.get(saved_key) != saved:
        st.session_state[saved_key] = saved

    with st.form(key=f"{prefix}_range_form", clear_on_submit=False):
        r1, r2, r3 = st.columns([1.15, 1, 0.95])
        with r1:
            unit_label = st.selectbox(
                "Unit",
                _KPI_UNIT_LABELS,
                index=_KPI_UNIT_LABELS.index(str(saved["unit"])),
                label_visibility="collapsed",
            )
        with r2:
            count = st.number_input(
                "Amount",
                min_value=1,
                max_value=999,
                value=int(saved["count"]),
                step=1,
                label_visibility="collapsed",
            )
        with r3:
            submitted = st.form_submit_button(submit_label, use_container_width=True)
    if submitted:
        st.session_state[saved_key] = {"unit": unit_label, "count": int(count)}
        if scope == "overview":
            st.session_state["overview_range_active"] = True
            st.session_state["_close_overview_range_editor"] = True
            upload_store.save_overview_range(unit=str(unit_label), count=int(count))
        st.toast("Range saved.")
        st.rerun()
    return _applied_saved_range(scope, default)


def _kpi_range_controls(prefix: str, default_unit: str, default_count: int) -> tuple[KpiTimeUnit, int]:
    left, right = st.columns([1.15, 1])
    with left:
        unit_label = st.selectbox(
            "Unit",
            _KPI_UNIT_LABELS,
            index=_KPI_UNIT_LABELS.index(default_unit),
            key=f"{prefix}_unit",
            label_visibility="collapsed",
        )
    with right:
        count = st.number_input(
            "Amount",
            min_value=1,
            max_value=999,
            value=default_count,
            step=1,
            key=f"{prefix}_count",
            label_visibility="collapsed",
        )
    return _KPI_UNIT_MAP[unit_label], int(count)


def _kpi_delta_text(snap, *, metric: str) -> str:
    if metric == "burn":
        if snap.burn_change_pct is not None:
            return format_pct_change(snap.burn_change_pct, compared_to=snap.compare_label)
        return "No prior range to compare"
    if metric == "revenue":
        pct = snap.revenue_change_pct
    elif metric == "expenses":
        pct = snap.expense_change_pct
    else:
        pct = snap.revenue_change_pct if snap.net >= 0 else snap.expense_change_pct
        if snap.revenue_change_pct is not None and snap.expense_change_pct is not None:
            pct = snap.revenue_change_pct
    if pct is not None:
        return format_pct_change(pct, compared_to=snap.compare_label)
    return "No prior range to compare"


def _prior_period_name(result: AnalysisResult) -> str:
    trends = result.monthly_trends
    gran = getattr(result, "trend_granularity", "month") or "month"
    if len(trends) < 2:
        return prior_period_phrase(gran)
    prev = pd.Timestamp(trends.iloc[-2]["period"])
    return format_period_label(prev, gran)


def _bootstrap_persisted_data() -> None:
    if st.session_state.get("_store_bootstrapped"):
        return
    st.session_state["_store_bootstrapped"] = True
    stored_org = upload_store.load_org_name()
    if stored_org and not st.session_state.get("org_name"):
        st.session_state["org_name"] = stored_org
    if upload_store.load_index():
        st.session_state["analyzed"] = True
    if not st.session_state.get("financial_clarifications"):
        st.session_state["financial_clarifications"] = upload_store.load_clarifications()
    stored_overview = upload_store.load_overview_range()
    if stored_overview:
        st.session_state["overview_range_active"] = True
        st.session_state["overview_range_saved"] = {
            "unit": stored_overview["unit"],
            "count": stored_overview["count"],
        }
    if upload_store.chat_threads_exists():
        chat_store = upload_store.load_chat_threads()
        st.session_state["chat_threads"] = chat_store["threads"]
        st.session_state["chat_active_thread_id"] = chat_store["active_thread_id"]
        if chat_store["active_thread_id"]:
            for thread in chat_store["threads"]:
                if thread["id"] == chat_store["active_thread_id"]:
                    st.session_state["chat_messages"] = list(thread["messages"])
                    break


def _selected_org() -> dict[str, Any] | None:
    org_id = st.session_state.get("selected_org_id")
    for org in st.session_state.get("user_organizations") or []:
        if isinstance(org, dict) and org.get("id") == org_id:
            return org
    return None


def _apply_org_schedule(org: dict[str, Any] | None) -> None:
    schedule = supabase_client.schedule_from_org(org)
    if (
        not schedule["categories"]
        and not schedule["time_slots"]
        and not schedule["shifts"]
        and upload_store.volunteer_schedule_exists()
        and not st.session_state.get("_migrated_local_schedule")
    ):
        local = upload_store.load_volunteer_schedule()
        if local["categories"] or local["time_slots"] or local["shifts"]:
            schedule = local
            st.session_state["_migrated_local_schedule"] = True
    st.session_state["volunteer_categories"] = schedule["categories"]
    st.session_state["volunteer_time_slots"] = schedule["time_slots"]
    st.session_state["volunteer_shifts"] = schedule["shifts"]
    if org:
        st.session_state["org_name"] = str(org.get("name") or "")
        st.session_state["selected_org_id"] = org.get("id")
        if st.session_state.get("_migrated_local_schedule"):
            _persist_volunteer_schedule()
            st.session_state["_migrated_local_schedule"] = False


def _refresh_user_organizations(*, prefer_org_id: int | None = None) -> None:
    orgs = supabase_client.list_my_organizations()
    st.session_state["user_organizations"] = orgs
    chosen = None
    wanted = prefer_org_id if prefer_org_id is not None else st.session_state.get("selected_org_id")
    for org in orgs:
        if org.get("id") == wanted:
            chosen = org
            break
    if chosen is None and orgs:
        chosen = orgs[0]
    if chosen is None:
        st.session_state["selected_org_id"] = None
        st.session_state["volunteer_categories"] = []
        st.session_state["volunteer_time_slots"] = []
        st.session_state["volunteer_shifts"] = []
        return
    _apply_org_schedule(chosen)


def _persist_volunteer_schedule() -> None:
    org = _selected_org()
    categories = list(st.session_state.get("volunteer_categories") or [])
    time_slots = list(st.session_state.get("volunteer_time_slots") or [])
    shifts = list(st.session_state.get("volunteer_shifts") or [])
    if org and org.get("id") is not None:
        supabase_client.save_organization_schedule(
            int(org["id"]),
            categories,
            time_slots,
            shifts,
        )
        org["data"] = {
            **(org.get("data") if isinstance(org.get("data"), dict) else {}),
            "volunteer_schedule": {
                "categories": categories,
                "time_slots": time_slots,
                "shifts": shifts,
            },
        }
        return
    upload_store.save_volunteer_schedule(categories, time_slots, shifts)


def _invalidate_ai_cache() -> None:
    st.session_state["ai_insights"] = None
    st.session_state["ai_insights_key"] = None
    st.session_state["overview_adjustment"] = None
    st.session_state["overview_adjustment_key"] = None
    st.session_state["chat_needs_reply"] = False


def _financial_clarifications() -> list[str]:
    raw = st.session_state.get("financial_clarifications")
    if isinstance(raw, list) and raw:
        return [str(x).strip() for x in raw if str(x).strip()]
    return upload_store.load_clarifications()


def _ai_context_key() -> str | None:
    base = upload_store.context_key()
    if not base:
        return None
    notes = _financial_clarifications()
    if not notes:
        return base
    digest = hashlib.sha256("\n".join(notes).encode("utf-8")).hexdigest()[:12]
    return f"{base}::c:{digest}"


def _add_financial_clarification(note: str) -> bool:
    text = note.strip()
    if not text:
        return False
    current = _financial_clarifications()
    if any(text.casefold() == c.casefold() for c in current):
        return False
    updated = [*current, text]
    st.session_state["financial_clarifications"] = updated
    upload_store.save_clarifications(updated)
    upload_store.save_ledger_corrections([], clarifications_digest="")
    st.session_state["ai_insights"] = None
    st.session_state["ai_insights_key"] = None
    st.session_state["overview_adjustment"] = None
    st.session_state["overview_adjustment_key"] = None
    st.session_state["ledger_corrections"] = None
    st.session_state["ledger_corrections_digest"] = None
    st.session_state["analysis_cache_key"] = None
    st.session_state["result"] = None
    return True


def _active_ledger_correction_rules() -> list[dict[str, str]]:
    """Rules last resolved from the uncorrected upload (for display only)."""
    notes = _financial_clarifications()
    if not notes:
        return []
    digest = upload_store.clarifications_digest(notes)
    if (
        st.session_state.get("ledger_corrections_digest") == digest
        and isinstance(st.session_state.get("ledger_corrections"), list)
    ):
        return list(st.session_state["ledger_corrections"])
    if upload_store.load_ledger_corrections_digest() == digest:
        return upload_store.load_ledger_corrections()
    return []


def _resolve_ledger_corrections(baseline_ledger: pd.DataFrame) -> list[dict[str, str]]:
    """Build correction rules from the raw upload ledger (before any apply step)."""
    notes = _financial_clarifications()
    digest = upload_store.clarifications_digest(notes)
    if not notes:
        if upload_store.load_ledger_corrections():
            upload_store.save_ledger_corrections([], clarifications_digest="")
        st.session_state["ledger_corrections"] = []
        st.session_state["ledger_corrections_digest"] = ""
        return []

    stored: list[dict[str, str]] = []
    if upload_store.load_ledger_corrections_digest() == digest:
        stored = upload_store.load_ledger_corrections()

    ai_rules: list[dict[str, str]] = []
    if upload_store.load_ledger_corrections_digest() != digest or not stored:
        profiles = ledger_category_profiles(baseline_ledger)
        category_lines = [
            f"{p['category']} (revenue ${p['revenue']:,.0f}, expenses ${p['expenses']:,.0f})"
            for p in profiles
        ]
        client = get_ai_client()
        if client is not None:
            try:
                ai_rules = generate_ledger_corrections(
                    client, categories=category_lines, clarifications=notes
                )
            except Exception:
                ai_rules = []

    heuristic_rules = heuristic_ledger_corrections(notes)
    rules = merge_correction_rules(
        baseline_ledger, notes, [*stored, *ai_rules, *heuristic_rules]
    )
    if rules != stored or upload_store.load_ledger_corrections_digest() != digest:
        upload_store.save_ledger_corrections(rules, clarifications_digest=digest)
    st.session_state["ledger_corrections"] = rules
    st.session_state["ledger_corrections_digest"] = digest
    return rules


def _refresh_stale_ai_session() -> None:
    """Drop cached OpenRouter-era errors after switching to Gemini."""
    err = str(st.session_state.get("ai_last_error") or "")
    if "openrouter" in err.lower():
        st.session_state["ai_last_error"] = None
    if gemini_api_key() and st.session_state.get("ai_insights_fallback"):
        if "openrouter" in err.lower() or not err:
            st.session_state["ai_insights"] = None
            st.session_state["ai_insights_key"] = None
            if gemini_api_key():
                st.session_state["ai_last_error"] = None


def _init_state() -> None:
    defaults: dict[str, Any] = {
        "page": "volunteers",
        "org_name": "",
        "result": None,
        "analysis_cache_key": None,
        "_store_bootstrapped": False,
        "mapping": {},
        "analyzed": False,
        "upload_key": None,
        "ai_insights": None,
        "ai_insights_key": None,
        "chat_messages": None,
        "chat_threads": [],
        "chat_active_thread_id": None,
        "chat_needs_reply": False,
        "chat_panel_expanded": False,
        "ai_last_error": None,
        "ai_insights_fallback": False,
        "financial_clarifications": [],
        "overview_adjustment": None,
        "overview_adjustment_key": None,
        "volunteer_categories": [],
        "volunteer_time_slots": [],
        "volunteer_shifts": [],
        "volunteer_week_start": monday_of(date.today()).isoformat(),
        "volunteer_focus_date": date.today().isoformat(),
        "volunteer_calendar_view": "day",
        "app_admin_unlocked": False,
        "auth_user": None,
        "auth_access_token": "",
        "auth_refresh_token": "",
        "auth_profile": None,
        "user_organizations": [],
        "selected_org_id": None,
        "created_org_join_code": "",
        "created_org_name": "",
        "kpi_apply_all": False,
        "show_kpi_range": False,
        "show_overview_range": False,
        "overview_range_active": False,
        "show_cost_range": False,
        "overview_range_saved": {"unit": "Month", "count": 1},
        "cost_range_saved": {"unit": "Month", "count": 1},
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _load_raw_dataframe() -> pd.DataFrame | None:
    return upload_store.load_combined_dataframe()


def _context_key() -> str | None:
    return upload_store.context_key()


def _apply_detected_mapping(raw: pd.DataFrame) -> None:
    upload_key = upload_store.context_key() or ""
    if not upload_key:
        return
    if st.session_state.get("upload_key") == upload_key:
        return
    st.session_state["upload_key"] = upload_key
    st.session_state["result"] = None
    st.session_state["financial_clarifications"] = []
    upload_store.save_clarifications([])
    _invalidate_ai_cache()
    detected = detect_column_mapping(raw)
    for field in ("amount", "category", "type", "date"):
        col = detected.get(field)
        st.session_state["mapping"][field] = col if col else "— auto —"
    st.session_state["analyzed"] = True


def _rebuild_analysis_from_store() -> AnalysisResult | None:
    raw = _load_raw_dataframe()
    if raw is None:
        st.session_state["analyzed"] = False
        st.session_state["result"] = None
        return None
    _apply_detected_mapping(raw)
    result = _run_analysis(raw)
    if result is not None:
        st.session_state["result"] = result
        st.session_state["analyzed"] = True
        st.session_state["analysis_cache_key"] = _analysis_cache_key()
    return result


def _resolve_col(choice: str) -> str | None:
    return None if choice == "— auto —" else choice


def _run_analysis(raw: pd.DataFrame) -> AnalysisResult | None:
    m = st.session_state["mapping"]
    try:
        result = analyze(
            raw,
            amount_col=_resolve_col(m.get("amount", "— auto —")),
            category_col=_resolve_col(m.get("category", "— auto —")),
            type_col=_resolve_col(m.get("type", "— auto —")),
            date_col=_resolve_col(m.get("date", "— auto —")),
            cash_balance=None,
        )
    except ValueError:
        return None
    if result is None:
        return None
    baseline = result.ledger.copy()
    notes = _financial_clarifications()
    corrections = _resolve_ledger_corrections(baseline) if notes else []
    if notes and not corrections:
        corrections = supplement_corrections_from_clarifications(baseline, notes)
    if notes and corrections:
        adjusted = apply_ledger_corrections(baseline, corrections)
        st.session_state["correction_apply_stats"] = correction_apply_stats(
            baseline, corrections
        )
        result = refresh_analysis_from_ledger(result, adjusted)
    elif notes:
        st.session_state["correction_apply_stats"] = {
            "rows_changed": 0,
            "revenue_delta": 0.0,
            "expense_delta": 0.0,
        }
    else:
        st.session_state.pop("correction_apply_stats", None)
    return result


def _analysis_cache_key() -> str | None:
    ctx = upload_store.context_key()
    if not ctx:
        return None
    mapping = st.session_state.get("mapping") or {}
    parts = [f"{field}:{mapping.get(field, '— auto —')}" for field in ("amount", "category", "type", "date")]
    clar_digest = upload_store.clarifications_digest(_financial_clarifications())
    rules_digest = upload_store.load_ledger_corrections_digest()
    return f"{ctx}|{'|'.join(parts)}|c:{clar_digest}|r:{rules_digest}"


def _ensure_result() -> AnalysisResult | None:
    """Recompute analysis when uploads or column mapping change; else use cache."""
    if not st.session_state.get("analyzed"):
        return None
    raw = _load_raw_dataframe()
    if raw is None:
        st.session_state["analyzed"] = False
        return None
    _apply_detected_mapping(raw)
    cache_key = _analysis_cache_key()
    cached = st.session_state.get("result")
    notes = _financial_clarifications()
    has_clarifications = bool(notes)
    clar_digest = upload_store.clarifications_digest(notes) if notes else ""
    rules_digest = upload_store.load_ledger_corrections_digest()
    corrections_pending = bool(
        has_clarifications and clar_digest and clar_digest != rules_digest
    )
    if (
        not has_clarifications
        and not corrections_pending
        and cache_key
        and cached is not None
        and st.session_state.get("analysis_cache_key") == cache_key
    ):
        return cached
    result = _run_analysis(raw)
    if result is not None:
        st.session_state["result"] = result
        st.session_state["analysis_cache_key"] = cache_key
    return result


def _cost_breakdown_bar_rows(
    series: pd.Series, *, limit: int | None, bar_class: Literal["rev", "exp"]
) -> str:
    if series.empty:
        return ""
    total = float(series.sum())
    rows: list[str] = []
    items = series.items() if limit is None else series.head(limit).items()
    amt_cls = "cost-amt-rev" if bar_class == "rev" else "cost-amt-exp"
    for name, amt in items:
        pct = (amt / total * 100) if total else 0
        safe_name = html.escape(str(name))
        rows.append(
            f'<div class="cost-row">'
            f'<div class="cost-head"><span class="cost-name">{safe_name}</span>'
            f'<span class="cost-amt {amt_cls}">{_money(float(amt))}</span></div>'
            f'<div class="cost-bar"><div class="cost-fill {bar_class}" style="width:{pct:.0f}%"></div></div>'
            f"</div>"
        )
    return "".join(rows)


CostBreakdownView = Literal["top_mixed", "top_expenses", "top_revenue", "all"]

_COST_BREAKDOWN_VIEW_LABELS: dict[CostBreakdownView, str] = {
    "top_mixed": "Top revenue & expenses",
    "top_expenses": "Top expenses",
    "top_revenue": "Top revenue",
    "all": "All revenue & expenses",
}
_COST_BREAKDOWN_VIEW_BY_LABEL = {
    label: key for key, label in _COST_BREAKDOWN_VIEW_LABELS.items()
}


def _cost_breakdown_html(
    expenses: pd.Series,
    period: str,
    *,
    revenue: pd.Series | None = None,
    view: CostBreakdownView = "top_mixed",
    top_n: int = 4,
) -> str:
    header = (
        f'<div class="panel-title">Cost Breakdown</div>'
        f'<div style="color:#8b919e;font-size:0.78rem;margin-bottom:1rem">{html.escape(period)}</div>'
    )
    rev = revenue if revenue is not None else pd.Series(dtype=float)

    if view == "top_expenses":
        if expenses.empty:
            return header + '<p style="color:#8b919e">No expenses in this period.</p>'
        legend = (
            '<p class="cost-section-label exp">'
            '<span class="legend-dot exp"></span>Expenses (top categories)</p>'
        )
        return header + legend + _cost_breakdown_bar_rows(
            expenses, limit=top_n, bar_class="exp"
        )

    if view == "top_revenue":
        if rev.empty:
            return header + '<p style="color:#8b919e">No revenue in this period.</p>'
        legend = (
            '<p class="cost-section-label rev">'
            '<span class="legend-dot rev"></span>Revenue (top categories)</p>'
        )
        return header + legend + _cost_breakdown_bar_rows(rev, limit=top_n, bar_class="rev")

    limit: int | None = top_n if view == "top_mixed" else None
    sections: list[str] = []
    if not rev.empty:
        rev_label = (
            "Revenue (top categories)"
            if view == "top_mixed"
            else "Revenue"
        )
        sections.append(
            '<p class="cost-section-label rev">'
            f'<span class="legend-dot rev"></span>{rev_label}</p>'
            + _cost_breakdown_bar_rows(rev, limit=limit, bar_class="rev")
        )
    if not expenses.empty:
        exp_label = (
            "Expenses (top categories)"
            if view == "top_mixed"
            else "Expenses"
        )
        margin = "margin-top:1rem" if sections else ""
        sections.append(
            f'<p class="cost-section-label exp" style="{margin}">'
            f'<span class="legend-dot exp"></span>{exp_label}</p>'
            + _cost_breakdown_bar_rows(expenses, limit=limit, bar_class="exp")
        )
    if not sections:
        return header + '<p style="color:#8b919e">No revenue or expenses in this period.</p>'
    return header + "".join(sections)


def _cost_breakdown_series(
    result: AnalysisResult,
    ledger: pd.DataFrame,
    *,
    show_cost_range: bool,
    overview_range_active: bool,
    overview_unit: KpiTimeUnit,
    overview_count: int,
    cost_unit: KpiTimeUnit,
    cost_count: int,
) -> tuple[pd.Series, pd.Series, str]:
    """Expense/revenue by category for the cost panel, always from the corrected ledger."""
    if show_cost_range:
        c_start, c_end, c_label = custom_window_date_bounds(ledger, cost_unit, cost_count)
        expenses, revenue = category_breakdown_for_range(ledger, c_start, c_end)
        return expenses, revenue, c_label.upper()
    if overview_range_active:
        o_start, o_end, o_label = custom_window_date_bounds(
            ledger, overview_unit, overview_count
        )
        expenses, revenue = category_breakdown_for_range(ledger, o_start, o_end)
        return expenses, revenue, o_label.upper()
    gran = getattr(result, "trend_granularity", "month") or "month"
    expenses, revenue = category_breakdown_for_latest_period(
        ledger, result.monthly_trends, granularity=gran
    )
    return expenses, revenue, _period_heading(result.period_label)


def _revenue_expense_chart(
    trends: pd.DataFrame, granularity: str = "month"
) -> alt.Chart | None:
    if trends.empty:
        return None
    plot = trends.copy()
    if len(plot) == 1:
        row = plot.iloc[0]
        period_label = format_period_label(row["period"], granularity)
        bar_df = pd.DataFrame(
            [
                {"series": "Revenue", "amount": float(row["revenue"])},
                {"series": "Expenses", "amount": float(row["expenses"])},
            ]
        )
        color_scale = alt.Scale(domain=["Revenue", "Expenses"], range=["#3ecf8e", "#c9a227"])
        y_max = float(bar_df["amount"].max())
        y_domain = [0.0, y_max * 1.12 if y_max > 0 else 1.0]
        return (
            alt.Chart(bar_df)
            .mark_bar(size=72, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X(
                    "series:N",
                    sort=["Revenue", "Expenses"],
                    title=period_label,
                    axis=alt.Axis(labelColor="#8b919e", domainColor="#252a36"),
                ),
                y=alt.Y(
                    "amount:Q",
                    title="Amount ($)",
                    scale=alt.Scale(domain=y_domain, nice=True),
                    axis=alt.Axis(
                        format="$,.0f",
                        labelColor="#8b919e",
                        gridColor="#252a36",
                        domainColor="#252a36",
                        tickCount=5,
                    ),
                ),
                color=alt.Color("series:N", scale=color_scale, legend=None),
            )
            .properties(height=300)
            .configure_view(strokeWidth=0, fill="#12151c")
            .configure(background="#12151c")
        )
    compact_axis = len(plot) > 14
    plot["period_label"] = [
        format_period_label(row["period"], granularity, axis=compact_axis)
        for _, row in plot.iterrows()
    ]
    period_order = plot["period_label"].tolist()
    long = plot.melt(
        id_vars="period_label",
        value_vars=["revenue", "expenses"],
        var_name="series",
        value_name="amount",
    )
    long["series"] = long["series"].map({"revenue": "Revenue", "expenses": "Expenses"})
    y_min = float(long["amount"].min())
    y_max = float(long["amount"].max())
    if y_min >= 0:
        y_min = 0.0
    span = y_max - y_min
    pad = span * 0.08 if span > 0 else max(abs(y_max), 1.0) * 0.1
    y_domain = [y_min, y_max + pad]

    color_scale = alt.Scale(domain=["Revenue", "Expenses"], range=["#3ecf8e", "#c9a227"])
    x_sort = alt.X(
        "period_label:N",
        sort=period_order,
        title=trend_axis_title(granularity),
        axis=alt.Axis(labelColor="#8b919e", domainColor="#252a36", labelAngle=-35),
    )
    y_axis = alt.Axis(
        format="$,.0f",
        labelColor="#8b919e",
        gridColor="#252a36",
        domainColor="#252a36",
        tickCount=5,
    )
    y_enc = alt.Y(
        "amount:Q",
        title="Amount ($)",
        scale=alt.Scale(domain=y_domain, nice=True),
        axis=y_axis,
        stack=None,
    )
    area = (
        alt.Chart(long)
        .mark_area(opacity=0.22, interpolate="monotone")
        .encode(
            x=x_sort,
            y=y_enc,
            color=alt.Color("series:N", scale=color_scale, legend=None),
        )
    )
    line = (
        alt.Chart(long)
        .mark_line(strokeWidth=2.5, interpolate="monotone")
        .encode(x=x_sort, y=y_enc, color=alt.Color("series:N", scale=color_scale, legend=None))
    )
    return (
        (area + line)
        .properties(height=300)
        .configure_view(strokeWidth=0, fill="#12151c")
        .configure(background="#12151c")
    )


def _auth_user() -> dict[str, Any] | None:
    user = st.session_state.get("auth_user")
    return user if isinstance(user, dict) and user.get("email") else None


def _clear_auth_state() -> None:
    st.session_state["auth_user"] = None
    st.session_state["auth_access_token"] = ""
    st.session_state["auth_refresh_token"] = ""
    st.session_state["auth_profile"] = None
    st.session_state["user_organizations"] = []
    st.session_state["selected_org_id"] = None
    st.session_state["volunteer_categories"] = []
    st.session_state["volunteer_time_slots"] = []
    st.session_state["volunteer_shifts"] = []
    _lock_app_admin()


def _store_auth_result(result: dict[str, Any]) -> None:
    user = result.get("user") or {}
    session = result.get("session") or {}
    st.session_state["auth_user"] = user
    st.session_state["auth_access_token"] = str(session.get("access_token") or "")
    st.session_state["auth_refresh_token"] = str(session.get("refresh_token") or "")
    supabase_client.apply_session(
        st.session_state["auth_access_token"],
        st.session_state["auth_refresh_token"],
    )
    supabase_client.upsert_profile(
        str(user.get("id") or ""),
        str(user.get("email") or ""),
        str(user.get("name") or ""),
    )
    pending = str(user.get("pending_join_code") or "").strip()
    prefer_id = None
    try:
        if pending:
            joined = supabase_client.join_organization(pending)
            prefer_id = int(joined["id"])
            user["pending_join_code"] = ""
            st.session_state["auth_user"] = user
        _refresh_user_organizations(prefer_org_id=prefer_id)
    except Exception as exc:
        st.session_state["org_load_error"] = str(exc)
        st.session_state["user_organizations"] = []
        st.session_state["selected_org_id"] = None
    st.session_state["auth_profile"] = supabase_client.load_profile(str(user.get("email") or ""))


def _restore_auth_session() -> None:
    access = str(st.session_state.get("auth_access_token") or "")
    refresh = str(st.session_state.get("auth_refresh_token") or "")
    if _auth_user():
        if access and refresh:
            supabase_client.apply_session(access, refresh)
        if not st.session_state.get("user_organizations"):
            try:
                _refresh_user_organizations()
            except Exception as exc:
                st.session_state["org_load_error"] = str(exc)
        return
    if not access or not refresh or not supabase_client.is_configured():
        return
    restored = supabase_client.restore_session(access, refresh)
    if restored:
        _store_auth_result(restored)
    else:
        st.session_state["auth_user"] = None
        st.session_state["auth_access_token"] = ""
        st.session_state["auth_refresh_token"] = ""
        st.session_state["auth_profile"] = None


def _page_login() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"] { display: none; }
        .block-container { max-width: 560px; padding-top: 4.5rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<p class="brand-title">{APP_NAME}</p>'
        '<p class="brand-sub">Operations assistant</p>',
        unsafe_allow_html=True,
    )
    st.markdown('<h1 class="page-title">Sign in</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-sub">Sign in, create a volunteer account, or register an organization.</p>',
        unsafe_allow_html=True,
    )

    if not supabase_client.is_configured():
        st.error(
            "Supabase is not configured. Add `SUPABASE_URL` and `SUPABASE_KEY` to `.env`, "
            "then restart Streamlit."
        )
        return

    sign_in_tab, sign_up_tab, org_tab = st.tabs(
        ["Sign in", "Create account", "Create organization"],
        key="login_tabs",
    )

    with sign_in_tab:
        with st.form("ordinis_sign_in"):
            email = st.text_input("Email", placeholder="you@organization.org")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
        if submitted:
            if not email.strip() or not password:
                st.error("Enter your email and password.")
            else:
                try:
                    result = supabase_client.sign_in(email, password)
                    _store_auth_result(result)
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with sign_up_tab:
        with st.form("ordinis_sign_up"):
            name = st.text_input("Name", placeholder="Jordan Lee")
            email = st.text_input("Email", placeholder="you@organization.org", key="signup_email")
            password = st.text_input("Password", type="password", key="signup_password")
            confirm = st.text_input("Confirm password", type="password")
            join_code = st.text_input(
                "Organization code",
                placeholder="8-character code from your organization",
                key="signup_join_code",
            )
            submitted = st.form_submit_button(
                "Create account", type="primary", use_container_width=True
            )
        if submitted:
            if not name.strip() or not email.strip() or not password:
                st.error("Enter your name, email, and password.")
            elif not join_code.strip():
                st.error("Enter the organization code you were given.")
            elif password != confirm:
                st.error("Passwords do not match.")
            elif len(password) < 6:
                st.error("Use a password with at least 6 characters.")
            else:
                try:
                    result = supabase_client.sign_up(email, password, name, join_code)
                    if result.get("needs_confirmation"):
                        st.success(
                            "Account created. Check your email to confirm it, then sign in. "
                            "You will join the organization after you sign in."
                        )
                    elif result.get("user") and result.get("session"):
                        _store_auth_result(result)
                        st.rerun()
                    else:
                        st.success("Account created. Sign in to continue.")
                except Exception as exc:
                    message = str(exc)
                    if "already in use" in message.lower() or "already exists" in message.lower():
                        st.error("This email is already in use for another account.")
                    else:
                        st.error(message)

    with org_tab:
        st.caption(
            "Create an organization, then share the generated code with volunteers. "
            "Admin emails become organization admins after those people sign in."
        )
        with st.form("ordinis_create_org"):
            org_name = st.text_input("Organization name", placeholder="Community Kitchen")
            admin_emails_raw = st.text_area(
                "Admin email(s)",
                placeholder="one email per line",
                help="These emails can manage this organization's volunteer calendar after they sign in.",
            )
            submitted = st.form_submit_button(
                "Create organization", type="primary", use_container_width=True
            )
        if submitted:
            emails = [
                part.strip()
                for chunk in admin_emails_raw.replace(",", "\n").splitlines()
                for part in [chunk]
                if part.strip()
            ]
            if not org_name.strip():
                st.error("Enter an organization name.")
            elif not emails:
                st.error("Add at least one admin email.")
            else:
                try:
                    created = supabase_client.create_organization(org_name, emails)
                    st.session_state["created_org_join_code"] = created["join_code"]
                    st.session_state["created_org_name"] = created["name"]
                except Exception as exc:
                    st.error(str(exc))
        if st.session_state.get("created_org_join_code"):
            st.success(
                f"{st.session_state.get('created_org_name') or 'Organization'} is ready. "
                "Share this code with volunteers:"
            )
            st.code(str(st.session_state["created_org_join_code"]), language=None)


def _sidebar_nav() -> None:
    with st.sidebar:
        st.markdown(
            f'<p class="brand-title">{APP_NAME}</p><p class="brand-sub">Operations assistant</p>',
            unsafe_allow_html=True,
        )
        user = _auth_user()
        if user:
            label = str(user.get("name") or user.get("email") or "Signed in")
            st.caption(label)
            st.caption(str(user.get("email") or ""))
        orgs = [
            org for org in (st.session_state.get("user_organizations") or []) if isinstance(org, dict)
        ]
        if orgs:
            labels = {int(org["id"]): str(org.get("name") or f"Organization {org['id']}") for org in orgs}
            current_id = st.session_state.get("selected_org_id")
            options = list(labels.keys())
            index = options.index(current_id) if current_id in options else 0
            chosen = st.selectbox(
                "Organization",
                options,
                index=index,
                format_func=lambda org_id: labels.get(org_id, str(org_id)),
                key="sidebar_org_select",
            )
            if chosen != current_id:
                match = next((org for org in orgs if int(org["id"]) == int(chosen)), None)
                _apply_org_schedule(match)
                st.rerun()
            with st.expander("Join another organization"):
                extra_code = st.text_input("Organization code", key="join_another_org_code")
                if st.button("Join", key="join_another_org_btn", use_container_width=True):
                    try:
                        joined = supabase_client.join_organization(extra_code)
                        _refresh_user_organizations(prefer_org_id=int(joined["id"]))
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))
        st.markdown("<div style='height:1.5rem'></div>", unsafe_allow_html=True)

        if _is_app_admin():
            pages = [
                ("overview", "▦  Financial Overview"),
                ("insights", "✦  AI Insights"),
                ("volunteers", "▣  Volunteer Calendar"),
                ("library", "▤  Data Library"),
                ("upload", "↑  Upload Data"),
            ]
            for key, label in pages:
                active = st.session_state["page"] == key
                if st.button(
                    label,
                    key=f"nav_{key}",
                    use_container_width=True,
                    type="primary" if active else "secondary",
                ):
                    if st.session_state.get("page") != key:
                        st.session_state["_scroll_main_top"] = True
                    st.session_state["page"] = key
                    st.rerun()
            if st.button("Lock volunteer portal", use_container_width=True, type="secondary"):
                _lock_app_admin()
                st.rerun()
        else:
            st.markdown(
                "<p style='color:#8b919e;font-size:0.82rem;line-height:1.45'>"
                "Volunteer portal — use <strong>Schedule</strong> to sign up and "
                "<strong>Admin</strong> for coordinator access.</p>",
                unsafe_allow_html=True,
            )
        if st.button("Sign out", use_container_width=True, type="secondary"):
            supabase_client.sign_out()
            _clear_auth_state()
            st.rerun()


def _apply_pending_overview_ui_state() -> None:
    """Apply session changes before range toggle checkboxes are drawn."""
    if st.session_state.pop("_close_overview_range_editor", False):
        st.session_state["show_overview_range"] = False


def _on_show_kpi_range_change() -> None:
    """Opening KPI controls defaults to per-card ranges (not shared)."""
    if st.session_state.get("show_kpi_range"):
        st.session_state["kpi_apply_all"] = False


def _page_overview(result: AnalysisResult | None, org: str) -> None:
    _apply_pending_overview_ui_state()
    title_col, ov_col, kpi_col, cost_col = st.columns([4, 1.1, 1.1, 1.1], vertical_alignment="top")
    with title_col:
        st.markdown('<h1 class="page-title">Financial Overview</h1>', unsafe_allow_html=True)
    if result is not None:
        with ov_col:
            st.checkbox(
                "Overview range",
                key="show_overview_range",
                help="Edit your saved overview time range (KPIs, chart, cost). Click Save to apply as default.",
            )
        with kpi_col:
            st.checkbox(
                "KPI range",
                key="show_kpi_range",
                on_change=_on_show_kpi_range_change,
                help="Time-range controls and comparisons for KPI cards only.",
            )
        with cost_col:
            st.checkbox(
                "Cost range",
                key="show_cost_range",
                help="Use your saved range for cost breakdown. Click Apply after changing values.",
            )
    if result is None:
        st.markdown(
            '<p class="page-sub">Upload your organization’s spreadsheet to see revenue, expenses, and guidance.</p>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<p style="color:#8b919e;font-size:0.9rem">Use <strong>Upload Data</strong> in the sidebar to get started.</p>',
            unsafe_allow_html=True,
        )
        return

    s = result.summary
    org_line = f" — {org}" if org else ""
    gran = getattr(result, "trend_granularity", "month") or "month"
    ledger = getattr(result, "ledger", pd.DataFrame())

    st.markdown(
        f'<p class="page-sub">{result.period_label}{org_line}</p>',
        unsafe_allow_html=True,
    )

    clarifications = _financial_clarifications()
    if clarifications:
        with st.container(border=True):
            st.markdown("**Applied from your chat**")
            st.caption(
                "KPIs, charts, cost breakdown, and insights use your corrected classification."
            )
            for note in clarifications:
                st.markdown(f"- {note}")
            corrections = _active_ledger_correction_rules()
            if corrections:
                rule_lines = ", ".join(
                    f"{r['action']} → {r['category_match']}" for r in corrections[:4]
                )
                extra = "…" if len(corrections) > 4 else ""
                st.caption(f"Data rules: {rule_lines}{extra}")
                stats = st.session_state.get("correction_apply_stats") or {}
                rows_changed = int(stats.get("rows_changed", 0))
                if rows_changed:
                    st.caption(
                        f"Updated {rows_changed} row(s) in your dashboard totals "
                        f"(revenue Δ ${stats['revenue_delta']:,.0f}, "
                        f"expenses Δ ${stats['expense_delta']:,.0f})."
                    )
                else:
                    st.warning(
                        "Your note is saved, but no amounts changed — that category may "
                        "already be classified that way in the upload, or the name may not "
                        "match a **Category** in your file. In chat, cite the exact category "
                        "label (e.g. “Corporate sponsor is an expense, not revenue”)."
                    )

    show_overview_editor = st.session_state.get("show_overview_range", False)
    overview_range_active = st.session_state.get("overview_range_active", False)
    show_kpi_range = st.session_state.get("show_kpi_range", False)
    show_cost_range = st.session_state.get("show_cost_range", False)
    use_kpi_custom = show_kpi_range or overview_range_active

    overview_unit, overview_count = _applied_saved_range("overview", ("Month", 1))
    if show_overview_editor:
        st.caption("Overview time range (KPIs, chart, and cost breakdown)")
        st.caption(_saved_range_caption("overview", ("Month", 1)))
        h1, h2, _h3 = st.columns([1.15, 1, 1])
        with h1:
            st.markdown(
                '<p style="color:#8b919e;font-size:0.72rem;margin:0">Unit</p>',
                unsafe_allow_html=True,
            )
        with h2:
            st.markdown(
                '<p style="color:#8b919e;font-size:0.72rem;margin:0">Amount</p>',
                unsafe_allow_html=True,
            )
        with _h3:
            st.markdown(
                '<p style="color:#8b919e;font-size:0.72rem;margin:0">Save</p>',
                unsafe_allow_html=True,
            )
        overview_unit, overview_count = _range_form_with_apply(
            "overview_all", "overview", "Month", 1, submit_label="Save"
        )

    shared_unit: KpiTimeUnit = "month"
    shared_count = 1
    if show_kpi_range:
        apply_all = st.checkbox(
            "Apply range to all KPIs",
            key="kpi_apply_all",
            help="When checked, one range controls all four KPI cards. Uncheck to set each KPI separately.",
        )
        if apply_all:
            st.caption("Shared KPI range (chart and cost use overview settings when enabled)")
            h1, h2, _h3 = st.columns([1.15, 1, 2])
            with h1:
                st.markdown(
                    '<p style="color:#8b919e;font-size:0.72rem;margin:0">Unit</p>',
                    unsafe_allow_html=True,
                )
            with h2:
                st.markdown(
                    '<p style="color:#8b919e;font-size:0.72rem;margin:0">Amount</p>',
                    unsafe_allow_html=True,
                )
            shared_unit, shared_count = _kpi_range_controls("kpi_all", "Month", 1)
        else:
            ctrl1, ctrl2, ctrl3, ctrl4 = st.columns(4)
            control_cols = [
                (ctrl1, "revenue", "Revenue"),
                (ctrl2, "expenses", "Expenses"),
                (ctrl3, "net", "Net Income"),
                (ctrl4, "burn", "Burn Rate"),
            ]
            for col, key, title in control_cols:
                with col:
                    st.markdown(
                        f'<p style="color:#8b919e;font-size:0.72rem;margin:0 0 0.25rem">{title} range</p>',
                        unsafe_allow_html=True,
                    )
                    _kpi_range_controls(f"kpi_{key}", *_KPI_DEFAULTS[key])

    if use_kpi_custom:
        def _range_for(key: str) -> tuple[KpiTimeUnit, int]:
            if show_kpi_range:
                if st.session_state.get("kpi_apply_all", False):
                    return shared_unit, shared_count
                return _range_unit_count(f"kpi_{key}", *_KPI_DEFAULTS[key])
            if overview_range_active:
                return overview_unit, overview_count
            return _range_unit_count(f"kpi_{key}", *_KPI_DEFAULTS[key])

        rev_u, rev_c = _range_for("revenue")
        exp_u, exp_c = _range_for("expenses")
        net_u, net_c = _range_for("net")
        burn_u, burn_c = _range_for("burn")
        rev_snap = compute_kpi_custom_window(ledger, rev_u, rev_c)
        exp_snap = compute_kpi_custom_window(ledger, exp_u, exp_c)
        net_snap = compute_kpi_custom_window(ledger, net_u, net_c)
        burn_snap = compute_kpi_custom_window(ledger, burn_u, burn_c)
        margin = (net_snap.net / net_snap.revenue * 100) if net_snap.revenue else 0
        net_margin_label = f"{margin:.1f}% margin"
        daily_burn = burn_snap.expenses / burn_snap.working_days if burn_snap.expenses else 0

        k1, k2, k3, k4 = st.columns(4)
        k1.metric(
            "Revenue",
            _money(rev_snap.revenue),
            _kpi_delta_text(rev_snap, metric="revenue"),
            delta_color="normal",
        )
        k1.caption(rev_snap.range_label)
        k2.metric(
            "Expenses",
            _money(exp_snap.expenses),
            _kpi_delta_text(exp_snap, metric="expenses"),
            delta_color="off",
        )
        k2.caption(exp_snap.range_label)
        k3.metric(
            "Net Income",
            _money(net_snap.net),
            _kpi_delta_text(net_snap, metric="net"),
            delta_color="off",
        )
        k3.caption(f"{net_snap.range_label} · {net_margin_label}")
        k4.metric(
            "Burn Rate",
            _money(daily_burn),
            _kpi_delta_text(burn_snap, metric="burn"),
            delta_color="off",
        )
        k4.caption(f"{burn_snap.range_label} · per working day")
    else:
        prior = _prior_period_name(result)
        rev_sub = (
            format_pct_change(result.revenue_mom_pct, compared_to=prior)
            if result.revenue_mom_pct is not None
            else "Latest period in your file"
        )
        exp_sub = (
            format_pct_change(result.expense_mom_pct, compared_to=prior)
            if result.expense_mom_pct is not None
            else "Latest period in your file"
        )
        margin = (result.headline_net / result.headline_revenue * 100) if result.headline_revenue else 0
        daily_burn = (
            (result.headline_expenses / 22)
            if result.headline_expenses
            else (s.monthly_burn or 0) / 22
        )
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Revenue", _money(result.headline_revenue), rev_sub, delta_color="normal")
        k2.metric("Expenses", _money(result.headline_expenses), exp_sub, delta_color="off")
        k3.metric("Net Income", _money(result.headline_net), f"{margin:.1f}% margin", delta_color="off")
        k4.metric("Burn Rate", _money(daily_burn), "per working day", delta_color="off")

    chart_trends = result.monthly_trends
    chart_gran = gran
    range_label = trend_range_label(chart_trends, chart_gran)
    if overview_range_active:
        o_start, o_end, o_label = custom_window_date_bounds(ledger, overview_unit, overview_count)
        chart_ledger = slice_ledger_by_dates(ledger, o_start, o_end)
        chart_trends, chart_gran = trends_for_ledger_slice(chart_ledger)
        range_label = o_label.upper()
        if not chart_trends.empty:
            span = trend_range_label(chart_trends, chart_gran)
            if span:
                range_label = span

    cost_unit, cost_count = _applied_saved_range("cost", ("Month", 1))

    col_chart, col_cost = st.columns([1.55, 1], gap="medium")
    with col_chart:
        with st.container(border=True):
            _html(
                f'<div class="panel-head">'
                f'<div><div class="panel-title">Revenue vs. Expenses</div>'
                f'<div class="panel-range">{range_label or "BY PERIOD"}</div></div>'
                f'<div class="chart-legend">'
                f'<span><span class="legend-dot rev"></span>Revenue</span>'
                f'<span><span class="legend-dot exp"></span>Expenses</span>'
                f"</div></div>"
            )
            chart = _revenue_expense_chart(chart_trends, chart_gran)
            if chart is not None:
                st.altair_chart(chart, width="stretch")
            else:
                _html(
                    '<p class="empty-chart" style="padding:2rem 0">'
                    "No dated revenue or expense rows in this range to chart."
                    "</p>"
                )

    with col_cost:
        if show_cost_range:
            st.caption("Cost breakdown range")
            st.caption(_saved_range_caption("cost", ("Month", 1)))
            h1, h2, h3 = st.columns([1.15, 1, 0.95])
            with h1:
                st.markdown(
                    '<p style="color:#8b919e;font-size:0.72rem;margin:0">Unit</p>',
                    unsafe_allow_html=True,
                )
            with h2:
                st.markdown(
                    '<p style="color:#8b919e;font-size:0.72rem;margin:0">Amount</p>',
                    unsafe_allow_html=True,
                )
            with h3:
                st.markdown(
                    '<p style="color:#8b919e;font-size:0.72rem;margin:0">Save</p>',
                    unsafe_allow_html=True,
                )
            cost_unit, cost_count = _range_form_with_apply(
                "cost_breakdown", "cost", "Month", 1, submit_label="Save"
            )
        cost_expenses, cost_revenue, cost_period_tag = _cost_breakdown_series(
            result,
            ledger,
            show_cost_range=show_cost_range,
            overview_range_active=overview_range_active,
            overview_unit=overview_unit,
            overview_count=overview_count,
            cost_unit=cost_unit,
            cost_count=cost_count,
        )
        st.caption("Breakdown view")
        breakdown_labels = tuple(_COST_BREAKDOWN_VIEW_LABELS.values())
        breakdown_view = st.selectbox(
            "Breakdown view",
            breakdown_labels,
            index=0,
            key="cost_breakdown_view",
            label_visibility="collapsed",
        )
        view_mode: CostBreakdownView = _COST_BREAKDOWN_VIEW_BY_LABEL.get(
            breakdown_view, "top_mixed"
        )
        _html(
            f'<div class="panel-shell">{_cost_breakdown_html(cost_expenses, cost_period_tag, revenue=cost_revenue, view=view_mode)}</div>'
        )

    cached = st.session_state.get("ai_insights")
    n = len(cached) if cached else 4
    cta_left, cta_right = st.columns([4, 1], vertical_alignment="center")
    with cta_left:
        _html(
            f'<div class="cta-banner" style="margin-top:0">'
            f'<div><p class="cta-title">◇ {n} insights ready from your {result.period_label} data</p>'
            f'<p class="cta-sub">Open AI Insights for recommendations and chat about your numbers.</p></div></div>'
        )
    with cta_right:
        st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
        if st.button("View Insights →", type="primary", use_container_width=True):
            st.session_state["page"] = "insights"
            st.rerun()


def _tag_class(tag: str) -> str:
    t = tag.upper()
    if "RISK" in t:
        return "risk"
    if "COST" in t:
        return "cost"
    if "EFFICI" in t:
        return "efficiency"
    return "opportunity"


def _get_or_generate_overview_adjustment(result: AnalysisResult, org: str) -> str:
    clarifications = _financial_clarifications()
    if not clarifications:
        return ""
    key = _ai_context_key()
    if (
        key
        and st.session_state.get("overview_adjustment_key") == key
        and st.session_state.get("overview_adjustment")
    ):
        return str(st.session_state["overview_adjustment"])
    client = get_ai_client()
    if client is None:
        return ""
    context = build_financial_context(result, org, clarifications)
    try:
        text = generate_overview_adjustment(client, context, clarifications)
    except Exception:  # noqa: BLE001
        return ""
    st.session_state["overview_adjustment"] = text
    st.session_state["overview_adjustment_key"] = key
    return text


def _get_or_generate_insights(result: AnalysisResult, org: str) -> list[AIInsight]:
    key = _ai_context_key()
    if (
        key
        and st.session_state.get("ai_insights_key") == key
        and st.session_state.get("ai_insights")
        and not st.session_state.get("ai_insights_fallback")
    ):
        return st.session_state["ai_insights"]

    _refresh_stale_ai_session()
    client = get_ai_client()
    if client is None:
        st.session_state["ai_last_error"] = ai_setup_hint()
        insights = insights_from_advice(result)
        st.session_state["ai_insights_fallback"] = True
        st.session_state["ai_insights"] = insights
        st.session_state["ai_insights_key"] = key
        return insights

    context = build_financial_context(result, org, _financial_clarifications())
    try:
        insights = generate_ai_insights(client, context)
        st.session_state["ai_last_error"] = None
        st.session_state["ai_insights_fallback"] = False
    except Exception as exc:  # noqa: BLE001
        st.session_state["ai_last_error"] = ai_error_message(exc)
        insights = insights_from_advice(result)
        st.session_state["ai_insights_fallback"] = True

    st.session_state["ai_insights"] = insights
    st.session_state["ai_insights_key"] = key
    return insights


def _render_ai_insight_cards(insights: list[AIInsight]) -> None:
    for item in insights:
        tag_cls = _tag_class(item.tag)
        _html(
            f'<div class="insight-card-rich">'
            f'<div><div class="insight-tag {tag_cls}">{html.escape(item.tag)}</div>'
            f'<div class="insight-title">{html.escape(item.title)}</div>'
            f'<p class="insight-body">{html.escape(item.body)}</p></div>'
            f'<div class="insight-kpi"><div class="insight-kpi-big">{html.escape(item.kpi)}</div>'
            f'<div class="insight-kpi-lbl">{html.escape(item.kpi_label)}</div></div>'
            f"</div>"
        )


def _chat_message_text(msg: dict[str, Any]) -> str:
    raw = msg.get("content")
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        parts: list[str] = []
        for block in raw:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
        return "\n".join(parts).strip()
    return str(raw)


def _chat_threads_list() -> list[dict[str, Any]]:
    raw = st.session_state.get("chat_threads")
    return list(raw) if isinstance(raw, list) else []


def _chat_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chat_intro_for_result(result: AnalysisResult) -> str:
    period = result.period_label or "your latest upload"
    return (
        f"I've analyzed your {period} financials. Ask me anything about your costs, "
        "revenue trends, or what to do next."
    )


def _default_chat_title() -> str:
    return "New chat"


def _chat_title_from_user_text(text: str, *, max_len: int = 32) -> str:
    one = " ".join(text.split())
    if len(one) <= max_len:
        return one
    return one[: max_len - 1].rstrip() + "…"


def _sync_active_chat_thread() -> None:
    active_id = st.session_state.get("chat_active_thread_id")
    if not active_id:
        return
    messages = st.session_state.get("chat_messages")
    if not isinstance(messages, list):
        return
    serializable = [
        {"role": str(m["role"]), "content": _chat_message_text(m)}
        for m in messages
        if m.get("role") in ("user", "assistant")
    ]
    threads = _chat_threads_list()
    now = _chat_now_iso()
    for thread in threads:
        if thread.get("id") != active_id:
            continue
        thread["messages"] = serializable
        thread["updated_at"] = now
        title = str(thread.get("title") or "").strip()
        if title in (_default_chat_title(), "Chat"):
            for msg in serializable:
                if msg["role"] == "user" and msg["content"].strip():
                    thread["title"] = _chat_title_from_user_text(msg["content"])
                    break
        break
    st.session_state["chat_threads"] = threads


def _persist_chat_threads() -> None:
    _sync_active_chat_thread()
    threads = _chat_threads_list()
    threads.sort(
        key=lambda t: str(t.get("updated_at") or t.get("created_at") or ""),
        reverse=True,
    )
    active = str(st.session_state.get("chat_active_thread_id") or "")
    upload_store.save_chat_threads(active_thread_id=active, threads=threads)
    st.session_state["chat_threads"] = threads[: upload_store.MAX_CHAT_THREADS]


def _create_chat_thread(result: AnalysisResult) -> dict[str, Any]:
    now = _chat_now_iso()
    intro = _chat_intro_for_result(result)
    return {
        "id": uuid.uuid4().hex[:12],
        "title": _default_chat_title(),
        "created_at": now,
        "updated_at": now,
        "context_key": _context_key() or "",
        "messages": [{"role": "assistant", "content": intro}],
    }


def _init_chat_thread(result: AnalysisResult) -> None:
    threads = _chat_threads_list()
    active_id = st.session_state.get("chat_active_thread_id")
    if not threads or not active_id or not any(t.get("id") == active_id for t in threads):
        thread = _create_chat_thread(result)
        st.session_state["chat_threads"] = [thread, *threads]
        st.session_state["chat_active_thread_id"] = thread["id"]
        st.session_state["chat_messages"] = list(thread["messages"])
        _persist_chat_threads()
        return
    if not st.session_state.get("chat_messages"):
        for thread in threads:
            if thread.get("id") != active_id:
                continue
            loaded = list(thread.get("messages") or [])
            if not loaded:
                loaded = [{"role": "assistant", "content": _chat_intro_for_result(result)}]
                thread["messages"] = loaded
                _persist_chat_threads()
            st.session_state["chat_messages"] = loaded
            break


def _switch_chat_thread(thread_id: str) -> None:
    if thread_id == st.session_state.get("chat_active_thread_id"):
        return
    _sync_active_chat_thread()
    for thread in _chat_threads_list():
        if thread.get("id") != thread_id:
            continue
        st.session_state["chat_active_thread_id"] = thread_id
        st.session_state["chat_messages"] = list(thread.get("messages") or [])
        st.session_state["chat_needs_reply"] = False
        _persist_chat_threads()
        break


def _start_new_chat_thread(result: AnalysisResult) -> None:
    _sync_active_chat_thread()
    thread = _create_chat_thread(result)
    st.session_state["chat_threads"] = [thread, *_chat_threads_list()]
    st.session_state["chat_active_thread_id"] = thread["id"]
    st.session_state["chat_messages"] = list(thread["messages"])
    st.session_state["chat_needs_reply"] = False
    _persist_chat_threads()


def _delete_chat_thread(thread_id: str, result: AnalysisResult) -> None:
    tid = str(thread_id or "").strip()
    if not tid:
        return
    active_id = st.session_state.get("chat_active_thread_id")
    if tid != active_id:
        _sync_active_chat_thread()
    else:
        st.session_state["chat_needs_reply"] = False
    threads = [t for t in _chat_threads_list() if str(t.get("id") or "") != tid]
    st.session_state["chat_threads"] = threads
    if active_id == tid:
        st.session_state["chat_active_thread_id"] = None
        st.session_state["chat_messages"] = None
        if threads:
            threads.sort(
                key=lambda t: str(t.get("updated_at") or t.get("created_at") or ""),
                reverse=True,
            )
            nxt = threads[0]
            st.session_state["chat_active_thread_id"] = nxt["id"]
            st.session_state["chat_messages"] = list(nxt.get("messages") or [])
            _persist_chat_threads()
        else:
            _init_chat_thread(result)
        return
    _persist_chat_threads()


def _enqueue_chat_message(result: AnalysisResult, text: str) -> None:
    text = text.strip()
    if not text:
        return
    _init_chat_thread(result)
    messages: list[dict[str, str]] = list(st.session_state["chat_messages"])
    messages.append({"role": "user", "content": text})
    st.session_state["chat_messages"] = messages
    st.session_state["chat_needs_reply"] = True
    st.session_state["chat_panel_expanded"] = True
    _persist_chat_threads()


def _complete_pending_chat_reply(result: AnalysisResult, org: str) -> None:
    if not st.session_state.get("chat_needs_reply"):
        return
    st.session_state["chat_needs_reply"] = False
    messages: list[dict[str, Any]] = list(st.session_state.get("chat_messages") or [])
    client = get_ai_client()
    if client is None:
        messages.append({"role": "assistant", "content": ai_setup_hint()})
        st.session_state["chat_messages"] = messages
        _persist_chat_threads()
        st.rerun()
        return

    last_user = next(
        (m.get("content") for m in reversed(messages) if m.get("role") == "user"),
        None,
    )
    last_user_text = _chat_message_text({"content": last_user}) if last_user else ""

    applied_correction = False
    if last_user_text and is_data_correction_message(last_user_text):
        note = heuristic_data_clarification_from_user_message(last_user_text)
        if note and _add_financial_clarification(note):
            applied_correction = True
            st.session_state["_clarification_added"] = True
            rebuilt = _rebuild_analysis_from_store()
            if rebuilt is not None:
                result = rebuilt

    try:
        context = build_financial_context(result, org, _financial_clarifications())
        with st.spinner("Thinking..."):
            assistant = chat_with_financial_context(client, context, messages)
        if not str(assistant.get("content") or "").strip():
            assistant["content"] = "I couldn't generate a reply. Try rephrasing your question."
        messages.append(assistant)
        if last_user_text and not applied_correction and is_data_correction_message(
            last_user_text
        ):
            with st.spinner("Updating dashboard from your note..."):
                note = try_extract_data_clarification(
                    client,
                    user_message=last_user_text,
                    assistant_reply=str(assistant.get("content") or ""),
                )
                if note is None:
                    note = heuristic_data_clarification_from_user_message(last_user_text)
            if note and _add_financial_clarification(note):
                st.session_state["_clarification_added"] = True
                _rebuild_analysis_from_store()
    except Exception as exc:  # noqa: BLE001
        messages.append(
            {"role": "assistant", "content": f"Sorry — {ai_error_message(exc)}"}
        )
    st.session_state["chat_messages"] = messages
    _persist_chat_threads()
    st.rerun()


def _render_chat_thread_tabs(result: AnalysisResult) -> None:
    threads = sorted(
        _chat_threads_list(),
        key=lambda t: str(t.get("updated_at") or t.get("created_at") or ""),
        reverse=True,
    )
    active_id = st.session_state.get("chat_active_thread_id")
    tab_row, new_row, actions_row = st.columns([4, 1, 1])
    with new_row:
        if st.button(
            "New chat",
            key="chat_new_thread",
            use_container_width=True,
            type="secondary",
        ):
            _start_new_chat_thread(result)
            st.rerun()
    with actions_row:
        can_delete = bool(threads and active_id)
        if st.button(
            "Delete",
            key="chat_delete_active",
            use_container_width=True,
            type="secondary",
            disabled=not can_delete,
            help="Delete the open chat",
        ):
            _delete_chat_thread(str(active_id), result)
            st.rerun()
    with tab_row:
        if not threads:
            st.caption("Start a conversation — past chats appear here as tabs.")
            return
        max_tabs = 6
        shown = threads[:max_tabs]
        cols = st.columns(len(shown))
        for col, thread in zip(cols, shown, strict=True):
            tid = str(thread.get("id") or "")
            title = str(thread.get("title") or _default_chat_title())
            if len(title) > 22:
                title = title[:21].rstrip() + "…"
            with col:
                if st.button(
                    title,
                    key=f"chat_tab_{tid}",
                    use_container_width=True,
                    type="primary" if tid == active_id else "secondary",
                ):
                    _switch_chat_thread(tid)
                    st.rerun()
        if len(threads) > max_tabs:
            older = {str(t.get("id") or ""): str(t.get("title") or "Chat") for t in threads[max_tabs:]}
            pick = st.selectbox(
                "Older chats",
                options=[""] + list(older.keys()),
                format_func=lambda k: "More chats…" if not k else older[k],
                key="chat_older_thread_pick",
                label_visibility="collapsed",
            )
            if pick and pick != active_id:
                _switch_chat_thread(pick)
                st.rerun()
    if len(threads) > 1:
        with st.popover("Manage chats"):
            st.caption("Remove saved conversations you no longer need.")
            for thread in threads:
                tid = str(thread.get("id") or "")
                full_title = str(thread.get("title") or _default_chat_title())
                label_col, del_col = st.columns([4, 1])
                with label_col:
                    marker = " · open" if tid == active_id else ""
                    st.markdown(f"**{html.escape(full_title)}**{marker}")
                with del_col:
                    if st.button(
                        "Delete",
                        key=f"chat_del_{tid}",
                        use_container_width=True,
                    ):
                        _delete_chat_thread(tid, result)
                        st.rerun()


def _flush_pending_chat_if_needed(result: AnalysisResult | None, org: str) -> None:
    """Generate the assistant reply before the rest of the page renders."""
    if not st.session_state.get("chat_needs_reply") or result is None:
        return
    _complete_pending_chat_reply(result, org)


def _render_chat_panel(result: AnalysisResult | None, org: str) -> None:
    prompts = [
        "Where should I cut costs first?",
        "Can I afford another hire?",
        "What's my runway if revenue drops 20%?",
    ]
    expanded = bool(st.session_state.get("chat_panel_expanded"))

    with st.container(border=True):
        marker_cls = "chat-panel-marker chat-panel-expanded" if expanded else "chat-panel-marker"
        st.markdown(f'<span class="{marker_cls}"></span>', unsafe_allow_html=True)
        head_left, head_right = st.columns([4, 2])
        with head_left:
            _html(
                '<div class="chat-panel-header-text">'
                '<h2 class="chat-shell-title">Ask the AI</h2>'
                '<p class="chat-shell-sub">About your financial data</p>'
                "</div>"
            )
        with head_right:
            btn_expand, btn_normal = st.columns(2)
            with btn_expand:
                if st.button(
                    "↗",
                    key="chat_panel_expand",
                    help="Expand chat",
                    use_container_width=True,
                    disabled=expanded,
                ):
                    st.session_state["chat_panel_expanded"] = True
                    st.rerun()
            with btn_normal:
                if st.button(
                    "↙",
                    key="chat_panel_shrink",
                    help="Normal size",
                    use_container_width=True,
                    disabled=not expanded,
                ):
                    st.session_state["chat_panel_expanded"] = False
                    st.rerun()

        if result is None:
            _html(
                '<p class="insight-body">Upload a spreadsheet first, then ask questions here.</p>'
            )
            return

        _init_chat_thread(result)
        _render_chat_thread_tabs(result)

        with st.container(key="chat_panel_stack"):
            with st.container(height="stretch", key="chat_msgs_scroll", autoscroll=True):
                for msg in st.session_state.get("chat_messages") or []:
                    role = "assistant" if msg["role"] == "assistant" else "user"
                    with st.chat_message(role):
                        st.markdown(_chat_message_text(msg))

            with st.container(key="chat_input_footer"):
                for i, prompt in enumerate(prompts):
                    if st.button(
                        prompt,
                        key=f"chat_prompt_{i}",
                        use_container_width=True,
                        type="secondary",
                    ):
                        _enqueue_chat_message(result, prompt)
                        st.rerun()

                if user_text := st.chat_input("Ask about your finances..."):
                    _enqueue_chat_message(result, user_text)
                    st.rerun()


def _insights_ready(result: AnalysisResult | None) -> tuple[list[AIInsight] | None, bool]:
    """Return (insights, needs_generation)."""
    if result is None:
        return None, False
    ctx_key = _ai_context_key()
    cached = (
        ctx_key
        and st.session_state.get("ai_insights_key") == ctx_key
        and st.session_state.get("ai_insights")
        and not st.session_state.get("ai_insights_fallback")
    )
    if cached:
        return st.session_state["ai_insights"], False
    return None, True


def _render_insights_fallback_panel() -> None:
    if not st.session_state.get("ai_insights_fallback") or not st.session_state.get(
        "ai_last_error"
    ):
        return
    st.warning(st.session_state["ai_last_error"])
    st.caption(
        "Showing guidance from your uploaded numbers until Gemini responds successfully."
    )
    diag = ai_env_diagnostics()
    with st.expander("Why isn’t the AI connecting?"):
        st.markdown(
            f"**Saved `.env` path:** `{diag['env_path']}`  \n"
            f"**Non-empty lines in saved file:** {diag['non_empty_lines']}  \n"
            f"**Variable names in saved file:** "
            f"{', '.join(diag['variable_names_in_file']) or '*(none)*'}  \n"
            f"**Model:** `{diag.get('model', gemini_model())}`  \n"
            f"**Gemini key detected:** "
            f"{'yes' if diag.get('api_key_detected') else '**no**'}"
        )
        if not diag.get("api_key_detected"):
            st.markdown(
                "Add `GEMINI_API_KEY=...` to `.env`, save (**Cmd+S**), then use **Retry** below."
            )
    if st.button("Retry AI connection", key="retry_gemini_insights"):
        st.session_state["ai_insights"] = None
        st.session_state["ai_insights_key"] = None
        st.session_state["ai_insights_fallback"] = False
        st.session_state["ai_last_error"] = None
        st.rerun()


def _page_insights(result: AnalysisResult | None) -> None:
    _refresh_stale_ai_session()
    st.markdown('<span class="insights-page-anchor"></span>', unsafe_allow_html=True)
    if st.session_state.pop("_clarification_added", False):
        stats = st.session_state.get("correction_apply_stats") or {}
        rows = int(stats.get("rows_changed", 0))
        if rows:
            st.success(
                f"Applied your correction to {rows} row(s). "
                "Financial Overview KPIs and cost breakdown are updated."
            )
        else:
            st.warning(
                "Saved your note, but no amounts changed. "
                "In chat, use the exact **Category** name from your spreadsheet "
                '(e.g. "Software subscription is revenue, not an expense").'
            )
    period = result.period_label if result else None
    insights, needs_generation = _insights_ready(result)

    if needs_generation:
        st.markdown('<h1 class="page-title">AI Insights</h1>', unsafe_allow_html=True)
        st.markdown(
            f'<p class="page-sub">Based on {period or "your data"} · Gemini ({gemini_model()})</p>',
            unsafe_allow_html=True,
        )
        with st.spinner("Generating insights from your data..."):
            insights = _get_or_generate_insights(result, st.session_state["org_name"])
        st.rerun()

    chat_expanded = bool(st.session_state.get("chat_panel_expanded"))
    if chat_expanded:
        col_list, col_chat = st.columns([1.15, 1.85], gap="large")
    else:
        col_list, col_chat = st.columns([1.65, 1], gap="large")
    with col_list:
        st.markdown('<h1 class="page-title">AI Insights</h1>', unsafe_allow_html=True)
        st.markdown(
            f'<p class="page-sub">Based on {period or "your data"} · Gemini ({gemini_model()})</p>',
            unsafe_allow_html=True,
        )
        clarifications = _financial_clarifications()
        if clarifications:
            st.caption(
                "Insights reflect your chat clarifications about the uploaded data. "
                "Ask in chat to correct categories, exclusions, or how numbers should be read."
            )
        if result is None:
            st.info("Upload data first to see insights.")
        elif insights is not None:
            _render_insights_fallback_panel()
            _render_ai_insight_cards(insights)
    with col_chat:
        _render_chat_panel(result, st.session_state["org_name"])


def _handle_new_upload(uploaded, *, success_hint: str = "") -> None:
    if uploaded is None:
        return
    upload_sig = f"{uploaded.name}:{len(uploaded.getvalue())}"
    if st.session_state.get("last_upload_sig") == upload_sig:
        return
    try:
        read_spreadsheet_bytes(uploaded.getvalue(), uploaded.name)
        upload_store.add_upload(uploaded.name, uploaded.getvalue())
        st.session_state["last_upload_sig"] = upload_sig
        st.session_state["upload_key"] = None
        _rebuild_analysis_from_store()
        st.success(success_hint or f"Added {uploaded.name}.")
        st.rerun()
    except ValueError as exc:
        st.error(str(exc))
    except Exception:  # noqa: BLE001
        st.error(
            "We couldn’t read that file. Try a .csv or .xlsx export from your accounting tool."
        )


def _init_library_apply_state(records: list) -> None:
    excluded = upload_store.get_excluded_ids()
    for rec in records:
        rid = str(rec["id"])
        key = f"lib_apply_{rid}"
        if key not in st.session_state:
            st.session_state[key] = rid not in excluded


def _persist_library_apply_selection(records: list) -> None:
    new_excluded: set[str] = set()
    for rec in records:
        rid = str(rec["id"])
        if not st.session_state.get(f"lib_apply_{rid}", True):
            new_excluded.add(rid)
    upload_store.set_excluded_ids(new_excluded)
    st.session_state["upload_key"] = None
    st.session_state["analysis_cache_key"] = None
    _invalidate_ai_cache()
    _rebuild_analysis_from_store()


def _page_data_library() -> None:
    st.markdown('<h1 class="page-title">Data Library</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-sub">Checked uploads are included in your dashboard. '
        "Click a file name to preview its contents.</p>",
        unsafe_allow_html=True,
    )

    records = upload_store.load_index()
    if not records:
        st.info("No saved uploads yet. Add files from **Upload Data** in the sidebar.")
        return

    _init_library_apply_state(records)
    active = upload_store.active_records()
    st.caption(f"{len(active)} of {len(records)} applied")

    for rec in reversed(records):
        rid = str(rec["id"])
        filename = str(rec.get("filename", "File"))
        when = upload_store.format_uploaded_at(str(rec.get("uploaded_at", "")))
        size_kb = int(rec.get("size", 0)) / 1024
        col_apply, col_preview, col_del = st.columns([1, 7, 1])
        with col_apply:
            st.checkbox(
                "Apply",
                key=f"lib_apply_{rid}",
                help="Include this file in dashboard totals",
                on_change=_persist_library_apply_selection,
                args=(records,),
            )
        with col_preview:
            with st.expander(f"{filename} — {when} · {size_kb:.1f} KB"):
                stored = upload_store.record_by_id(rid)
                if stored is None:
                    st.warning("This upload is no longer in your library.")
                else:
                    path = upload_store.upload_file_path(stored)
                    if not path.is_file():
                        st.warning(
                            "The saved copy of this file is missing on disk. "
                            "Upload it again from **Upload Data**, or remove this entry with **Delete**."
                        )
                    else:
                        preview_df = None
                        read_error: str | None = None
                        try:
                            preview_df = upload_store.load_upload_dataframe(rid)
                        except Exception as exc:  # noqa: BLE001
                            read_error = str(exc)
                        if read_error:
                            st.error(
                                "We could not open this file for preview. "
                                f"({read_error})"
                            )
                        elif preview_df is None:
                            st.warning("Preview is unavailable for this upload.")
                        else:
                            st.caption(
                                f"{len(preview_df):,} rows · {len(preview_df.columns)} columns"
                            )
                            st.dataframe(
                                preview_df, use_container_width=True, height=480
                            )
        with col_del:
            if st.button("Delete", key=f"del_lib_{rid}", use_container_width=True):
                upload_store.delete_upload(rid)
                st.session_state.pop(f"lib_apply_{rid}", None)
                st.session_state["upload_key"] = None
                _invalidate_ai_cache()
                _rebuild_analysis_from_store()
                st.rerun()


def _page_upload() -> None:
    st.markdown('<h1 class="page-title">Upload Data</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-sub">Quickly add a budget or transaction file (.csv or Excel).</p>',
        unsafe_allow_html=True,
    )

    org = st.text_input("Organization name", value=st.session_state["org_name"], placeholder="Acme Corp Ltd")
    if org != st.session_state.get("org_name"):
        st.session_state["org_name"] = org
        upload_store.save_org_name(org)

    uploaded = st.file_uploader("Add file to your library", type=["csv", "xlsx", "xls", "xlsm"])
    _handle_new_upload(uploaded, success_hint="File saved and applied to your dashboard.")

    n_total = len(upload_store.load_index())
    n_active = len(upload_store.active_records())
    if n_total:
        st.info(
            f"{n_active} of {n_total} saved file(s) are applied to your dashboard. "
            "Manage history and selection in **Data Library**."
        )
    else:
        st.markdown(
            "<p style='color:#8b919e;font-size:0.88rem'>"
            "Files stay on this device after refresh. Use <strong>Data Library</strong> to review history "
            "and choose which uploads are included in charts and insights.</p>",
            unsafe_allow_html=True,
        )


def _volunteer_week_start() -> date:
    raw = st.session_state.get("volunteer_week_start")
    if raw:
        return date.fromisoformat(raw)
    start = monday_of(date.today())
    st.session_state["volunteer_week_start"] = start.isoformat()
    return start


def _volunteer_focus_date() -> date:
    raw = st.session_state.get("volunteer_focus_date")
    if raw:
        return date.fromisoformat(raw)
    today = date.today()
    st.session_state["volunteer_focus_date"] = today.isoformat()
    return today


def _sync_volunteer_week_to_focus(focus: date) -> None:
    st.session_state["volunteer_focus_date"] = focus.isoformat()
    st.session_state["volunteer_week_start"] = monday_of(focus).isoformat()


def _volunteer_calendar_view() -> str:
    view = st.session_state.get("volunteer_calendar_view", "day")
    return view if view in ("day", "week") else "day"


def _slot_block_html(
    slot: DayTimeSlot,
    categories: list[VolunteerCategory],
    shifts: list[VolunteerShift],
    week_start: date,
) -> str:
    time_label = html.escape(format_shift_range(slot["start_time"], slot["end_time"]))
    title = slot_title(slot)
    highlight = slot_is_highlighted(slot)
    block_cls = "cal-time-block cal-time-block-highlight" if highlight else "cal-time-block"
    title_html = ""
    if title:
        title_html = f'<div class="cal-block-title">{html.escape(title)}</div>'
    badge_html = (
        '<div class="cal-block-event-badge">Special event</div>' if highlight else ""
    )
    need_parts: list[str] = []
    for req in slot.get("requirements") or []:
        cat_id = int(req["category_id"])
        needed = int(req["needed"])
        filled = count_assigned(shifts, slot_id=slot["id"], category_id=cat_id, week_start=week_start)
        cls = "cal-need-full" if filled >= needed else "cal-need-open"
        label = html.escape(category_name(categories, cat_id))
        need_parts.append(f'<span class="{cls}">{label} {filled}/{needed}</span>')
    needs_html = " · ".join(need_parts)

    assigned = shifts_for_slot(shifts, slot["id"])
    if assigned:
        volunteer_lines = []
        for s in assigned:
            cat_label = html.escape(category_name(categories, int(s.get("category_id", 0))))
            volunteer_lines.append(
                f'<div class="cal-slot">'
                f'<div class="cal-slot-name">{html.escape(s["name"])}</div>'
                f'<div class="cal-slot-role">{cat_label}</div></div>'
            )
        volunteers_html = "".join(volunteer_lines)
    else:
        volunteers_html = '<div class="cal-block-empty">No volunteers assigned yet</div>'

    return (
        f'<div class="{block_cls}">{badge_html}{title_html}'
        f'<div class="cal-block-time">{time_label}</div>'
        f'<div class="cal-block-needs">{needs_html}</div>{volunteers_html}</div>'
    )


def _render_week_calendar(
    week_start: date,
    categories: list[VolunteerCategory],
    time_slots: list[DayTimeSlot],
    shifts: list[VolunteerShift],
) -> None:
    week_slots = slots_for_week(time_slots, week_start)
    cols_html = []
    for i in range(7):
        day_date = week_start + timedelta(days=i)
        day_slots = slots_for_day(week_slots, week_start, i)
        if day_slots:
            blocks = "".join(
                _slot_block_html(slot, categories, shifts, week_start) for slot in day_slots
            )
        else:
            blocks = '<div class="cal-empty">No time slots</div>'
        cols_html.append(
            f'<div class="cal-day">'
            f'<div class="cal-day-head">{WEEKDAY_SHORT[i]}</div>'
            f'<div class="cal-day-date">{day_date.strftime("%b %d")}</div>{blocks}</div>'
        )
    _html(f'<div class="cal-grid">{"".join(cols_html)}</div>')


def _render_day_calendar(
    focus_date: date,
    categories: list[VolunteerCategory],
    time_slots: list[DayTimeSlot],
    shifts: list[VolunteerShift],
) -> None:
    week_start = monday_of(focus_date)
    day_index = focus_date.weekday()
    day_slots = slots_for_day(time_slots, week_start, day_index)
    weekday = WEEKDAY_NAMES[day_index]
    is_today = focus_date == date.today()
    today_note = " · Today" if is_today else ""
    if day_slots:
        blocks = "".join(
            _slot_block_html(slot, categories, shifts, week_start) for slot in day_slots
        )
    else:
        blocks = '<div class="cal-empty">No time slots scheduled for this day.</div>'
    _html(
        f'<div class="cal-day-view-wrap">'
        f'<div class="cal-day-single">'
        f'<div class="cal-day-single-head">{html.escape(weekday)}{today_note}</div>'
        f'<div class="cal-day-single-sub">{html.escape(focus_date.strftime("%B %d, %Y"))}</div>'
        f'<div class="cal-day-single-body">{blocks}</div></div></div>'
    )


def _volunteer_categories() -> list[VolunteerCategory]:
    raw = st.session_state.get("volunteer_categories")
    return list(raw) if isinstance(raw, list) else []


def _volunteer_time_slots() -> list[DayTimeSlot]:
    raw = st.session_state.get("volunteer_time_slots")
    return list(raw) if isinstance(raw, list) else []


def _volunteer_shifts() -> list[VolunteerShift]:
    raw = st.session_state.get("volunteer_shifts")
    return list(raw) if isinstance(raw, list) else []


def _volunteer_admin_pin() -> str:
    return os.getenv("VOLUNTEER_ADMIN_PIN", "").strip()


def _is_app_admin() -> bool:
    if st.session_state.get("app_admin_unlocked"):
        return True
    if st.session_state.get("volunteer_admin_unlocked"):
        st.session_state["app_admin_unlocked"] = True
        return True
    return False


def _can_manage_volunteers() -> bool:
    if _is_app_admin():
        return True
    org = _selected_org()
    return bool(org and str(org.get("role") or "").lower() == "admin")


def _unlock_app_admin() -> None:
    st.session_state["app_admin_unlocked"] = True
    st.session_state["volunteer_admin_unlocked"] = True


def _lock_app_admin() -> None:
    st.session_state["app_admin_unlocked"] = False
    st.session_state["volunteer_admin_unlocked"] = False
    st.session_state["page"] = "volunteers"


def _day_select_default_index(day_options: list[str], focus_date: date) -> int:
    preferred = WEEKDAY_NAMES[focus_date.weekday()]
    if preferred in day_options:
        return day_options.index(preferred)
    return 0


def _open_category_ids_for_slot(
    slot: DayTimeSlot,
    shifts: list[VolunteerShift],
    week_start: date,
) -> list[int]:
    open_ids: list[int] = []
    for req in slot.get("requirements") or []:
        cat_id = int(req["category_id"])
        needed = int(req["needed"])
        if needed < 1:
            continue
        filled = count_assigned(
            shifts, slot_id=slot["id"], category_id=cat_id, week_start=week_start
        )
        if filled < needed:
            open_ids.append(cat_id)
    return open_ids


_VOLUNTEER_SIGNUP_ANCHOR_ID = "volunteer-signup-section"


def _scroll_main_to_top() -> None:
    """Reset main scroll position after sidebar navigation (avoids previous page showing below)."""
    components.html(
        """
        <script>
            (function () {
                const doc = window.parent.document;
                const main = doc.querySelector("section.main");
                if (main) {
                    main.scrollTop = 0;
                }
                const view = doc.querySelector('[data-testid="stAppViewContainer"]');
                if (view) {
                    view.scrollTop = 0;
                }
                window.parent.scrollTo(0, 0);
            })();
        </script>
        """,
        height=0,
    )


def _scroll_to_volunteer_signup(nonce: int) -> None:
    """Scroll parent page to sign-up; nonce forces a fresh iframe run each click."""
    anchor = _VOLUNTEER_SIGNUP_ANCHOR_ID
    components.html(
        f"""
        <script>
            // volunteer-signup-scroll-{nonce}
            (function () {{
                const scrollToSignup = () => {{
                    const doc = window.parent.document;
                    const el = doc.getElementById("{anchor}");
                    if (el) {{
                        el.scrollIntoView({{ behavior: "smooth", block: "start" }});
                    }}
                }};
                scrollToSignup();
                window.setTimeout(scrollToSignup, 120);
            }})();
        </script>
        """,
        height=0,
    )


def _render_volunteer_calendar_nav_and_body(
    *,
    key_prefix: str,
    focus_date: date,
    week_start: date,
    categories: list[VolunteerCategory],
    time_slots: list[DayTimeSlot],
    shifts: list[VolunteerShift],
) -> None:
    calendar_view = _volunteer_calendar_view()

    view_day, view_week, _sp = st.columns([1, 1, 4])
    with view_day:
        if st.button(
            "Day view",
            use_container_width=True,
            type="primary" if calendar_view == "day" else "secondary",
            key=f"{key_prefix}view_day",
        ):
            st.session_state["volunteer_calendar_view"] = "day"
            st.rerun()
    with view_week:
        if st.button(
            "Week view",
            use_container_width=True,
            type="primary" if calendar_view == "week" else "secondary",
            key=f"{key_prefix}view_week",
        ):
            st.session_state["volunteer_calendar_view"] = "week"
            st.rerun()

    if calendar_view == "day":
        nav1, nav2, nav3 = st.columns([1, 2, 1])
        with nav1:
            if st.button("←", use_container_width=True, help="Previous day", key=f"{key_prefix}prev_day"):
                _sync_volunteer_week_to_focus(focus_date - timedelta(days=1))
                st.rerun()
        with nav2:
            st.markdown(
                f"<p style='text-align:center;color:#eef0f4;font-weight:600;margin:0.4rem 0'>"
                f"{WEEKDAY_NAMES[focus_date.weekday()]}, {focus_date.strftime('%b %d, %Y')}</p>",
                unsafe_allow_html=True,
            )
        with nav3:
            if st.button("→", use_container_width=True, help="Next day", key=f"{key_prefix}next_day"):
                _sync_volunteer_week_to_focus(focus_date + timedelta(days=1))
                st.rerun()
        if st.button("Jump to today", type="secondary", key=f"{key_prefix}jump_today"):
            _sync_volunteer_week_to_focus(date.today())
            st.rerun()
        _render_day_calendar(focus_date, categories, time_slots, shifts)
    else:
        nav1, nav2, nav3 = st.columns([1, 2, 1])
        with nav1:
            if st.button("←", use_container_width=True, help="Previous week", key=f"{key_prefix}prev_week"):
                _sync_volunteer_week_to_focus(focus_date - timedelta(days=7))
                st.rerun()
        with nav2:
            st.markdown(
                f"<p style='text-align:center;color:#eef0f4;font-weight:600;margin:0.4rem 0'>"
                f"{week_label(week_start)}</p>",
                unsafe_allow_html=True,
            )
        with nav3:
            if st.button("→", use_container_width=True, help="Next week", key=f"{key_prefix}next_week"):
                _sync_volunteer_week_to_focus(focus_date + timedelta(days=7))
                st.rerun()
        if st.button("Jump to today", type="secondary", key=f"{key_prefix}jump_today_week"):
            _sync_volunteer_week_to_focus(date.today())
            st.rerun()
        _render_week_calendar(week_start, categories, time_slots, shifts)


def _volunteer_self_signup_form(
    *,
    form_key: str,
    day_key: str,
    focus_date: date,
    week_start: date,
    categories: list[VolunteerCategory],
    time_slots: list[DayTimeSlot],
    shifts: list[VolunteerShift],
) -> None:
    week_slots = slots_for_week(time_slots, week_start)
    day_options = scheduled_day_names(time_slots, week_start)
    if not week_slots or not day_options:
        st.info("No volunteer time slots are open yet. Check back later.")
        return

    st.markdown("**Sign up to volunteer**")
    # Day must be outside the form so changing it reruns and refreshes time-slot options.
    day = st.selectbox(
        "Day",
        day_options,
        index=_day_select_default_index(day_options, focus_date),
        key=day_key,
    )
    day_index = WEEKDAY_NAMES.index(day)
    day_slot_options = slots_for_day(time_slots, week_start, day_index)
    if not day_slot_options:
        st.warning(f"No openings on {day}.")
        return

    slot_labels = {s["id"]: slot_when_label(s) for s in day_slot_options}
    slot_id = st.selectbox(
        "When",
        options=[s["id"] for s in day_slot_options],
        format_func=lambda sid: slot_labels.get(sid, str(sid)),
        key=f"{form_key}_slot_d{day_index}",
    )
    slot = slot_by_id(time_slots, slot_id)
    cat_options: list[int] = []
    if slot:
        cat_options = _open_category_ids_for_slot(slot, shifts, week_start)
    if slot and not cat_options:
        st.warning("This time slot is full. Choose another time or day.")
        return

    with st.form(form_key, clear_on_submit=True):
        category_id = st.selectbox(
            "Role",
            options=cat_options,
            format_func=lambda cid: category_name(categories, cid),
            key=f"{form_key}_cat_d{day_index}_s{slot_id}",
        )
        name = st.text_input("Your name", placeholder="Jordan Lee", key=f"{form_key}_name")
        submitted = st.form_submit_button("Sign up", type="primary")
        if submitted:
            if not name.strip():
                st.error("Enter your name.")
            elif slot is None or slot_id not in {s["id"] for s in day_slot_options}:
                st.error("Choose a valid time slot for this day.")
            else:
                try:
                    st.session_state["volunteer_shifts"] = add_shift(
                        shifts,
                        time_slots,
                        categories,
                        week_start=week_start,
                        day_index=day_index,
                        slot_id=slot_id,
                        category_id=category_id,
                        name=name,
                    )
                    _persist_volunteer_schedule()
                    st.success(f"You're signed up for {day}, {slot_when_label(slot)}. Thank you!")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))


def _volunteer_admin_panel(
    *,
    focus_date: date,
    week_start: date,
    categories: list[VolunteerCategory],
    time_slots: list[DayTimeSlot],
    shifts: list[VolunteerShift],
) -> None:
    calendar_view = _volunteer_calendar_view()

    with st.expander("Volunteer categories", expanded=not categories):
        st.caption("Roles or stations you need covered (e.g. Front desk, Kitchen).")
        with st.form("add_volunteer_category", clear_on_submit=True):
            new_cat = st.text_input("Category name", placeholder="Greeter")
            if st.form_submit_button("Add category", type="primary"):
                try:
                    st.session_state["volunteer_categories"] = add_category(categories, new_cat)
                    _persist_volunteer_schedule()
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        if categories:
            for cat in categories:
                c1, c2 = st.columns([5, 1])
                with c1:
                    st.markdown(f"**{cat['name']}**")
                with c2:
                    if st.button("Remove", key=f"adm_rm_cat_{cat['id']}"):
                        if category_in_use(cat["id"], time_slots, shifts):
                            st.warning("Remove this category from time slots and assignments first.")
                        else:
                            st.session_state["volunteer_categories"] = remove_category(
                                categories, cat["id"]
                            )
                            _persist_volunteer_schedule()
                            st.rerun()

    with st.expander(f"Time slots — week of {week_start.strftime('%b %d, %Y')}", expanded=True):
        if not categories:
            st.info("Add at least one category before creating time slots.")
        else:
            with st.form("add_volunteer_time_slot", clear_on_submit=True):
                day = st.selectbox(
                    "Day",
                    WEEKDAY_NAMES,
                    index=focus_date.weekday(),
                    key="adm_vol_slot_day",
                )
                st.caption("Slot start")
                s1, s2, s3 = st.columns(3)
                with s1:
                    start_h = st.selectbox(
                        "Start hour", HOURS_12, index=8, label_visibility="collapsed", key="adm_slot_start_h"
                    )
                with s2:
                    start_m = st.selectbox(
                        "Start minute", MINUTES, label_visibility="collapsed", key="adm_slot_start_m"
                    )
                with s3:
                    start_ampm = st.selectbox(
                        "Start AM/PM", PERIOD_CHOICES, label_visibility="collapsed", key="adm_slot_start_ampm"
                    )
                st.caption("Slot end")
                e1, e2, e3 = st.columns(3)
                with e1:
                    end_h = st.selectbox(
                        "End hour", HOURS_12, index=11, label_visibility="collapsed", key="adm_slot_end_h"
                    )
                with e2:
                    end_m = st.selectbox(
                        "End minute", MINUTES, label_visibility="collapsed", key="adm_slot_end_m"
                    )
                with e3:
                    end_ampm = st.selectbox(
                        "End AM/PM", PERIOD_CHOICES, label_visibility="collapsed", key="adm_slot_end_ampm"
                    )
                st.markdown("**Volunteers needed by category**")
                need_by_cat: dict[int, int] = {}
                for cat in categories:
                    need_by_cat[cat["id"]] = int(
                        st.number_input(
                            cat["name"],
                            min_value=0,
                            max_value=99,
                            value=0,
                            step=1,
                            key=f"adm_slot_need_{cat['id']}",
                        )
                    )
                if st.form_submit_button("Add time slot", type="primary"):
                    try:
                        start_t = parse_12h_time(start_h, start_m, start_ampm)
                        end_t = parse_12h_time(end_h, end_m, end_ampm)
                        requirements = [
                            {"category_id": cid, "needed": n}
                            for cid, n in need_by_cat.items()
                            if n > 0
                        ]
                        st.session_state["volunteer_time_slots"] = add_time_slot(
                            time_slots,
                            week_start=week_start,
                            day_index=WEEKDAY_NAMES.index(day),
                            start_time=start_t,
                            end_time=end_t,
                            requirements=requirements,
                        )
                        _persist_volunteer_schedule()
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

            week_slots = slots_for_week(time_slots, week_start)
            if week_slots:
                st.markdown("**Configured slots**")
                for slot in sorted(week_slots, key=lambda s: (s["day_index"], s["start_time"])):
                    day_name = WEEKDAY_NAMES[slot["day_index"]]
                    when = slot_when_label(slot)
                    needs = ", ".join(
                        f"{category_name(categories, r['category_id'])} ×{r['needed']}"
                        for r in slot.get("requirements") or []
                    )
                    c1, c2 = st.columns([5, 1])
                    with c1:
                        flag = " ★ event" if slot_is_highlighted(slot) else ""
                        st.caption(f"{day_name} · {when} · {needs}{flag}")
                    with c2:
                        if st.button("Remove", key=f"adm_rm_slot_{slot['id']}"):
                            st.session_state["volunteer_time_slots"] = remove_time_slot(
                                time_slots, slot["id"]
                            )
                            st.session_state["volunteer_shifts"] = remove_shifts_for_slot(
                                shifts, slot["id"]
                            )
                            _persist_volunteer_schedule()
                            st.rerun()

    week_slots = slots_for_week(time_slots, week_start)
    with st.expander("Slot names & event highlights", expanded=False):
        st.caption(
            "Give shifts a custom name and highlight them on the volunteer schedule "
            "(e.g. holidays or one-off events)."
        )
        if not week_slots:
            st.info("Add time slots for this week first.")
        else:
            for slot in sorted(week_slots, key=lambda s: (s["day_index"], s["start_time"])):
                sid = int(slot["id"])
                day_name = WEEKDAY_NAMES[slot["day_index"]]
                when = format_shift_range(slot["start_time"], slot["end_time"])
                with st.form(key=f"adm_slot_meta_{sid}", clear_on_submit=False):
                    st.markdown(f"**{day_name} · {when}**")
                    title_val = st.text_input(
                        "Slot name",
                        value=slot_title(slot),
                        placeholder="Community dinner, MLK Day service",
                        key=f"adm_meta_title_{sid}",
                    )
                    highlight_val = st.checkbox(
                        "Highlight on schedule (special event / holiday)",
                        value=slot_is_highlighted(slot),
                        key=f"adm_meta_highlight_{sid}",
                    )
                    if st.form_submit_button("Save", use_container_width=True):
                        st.session_state["volunteer_time_slots"] = update_time_slot_details(
                            time_slots,
                            sid,
                            title=title_val,
                            highlight_event=highlight_val,
                        )
                        _persist_volunteer_schedule()
                        st.toast("Slot updated.")
                        st.rerun()

    week_slots = slots_for_week(time_slots, week_start)
    with st.expander("Assign volunteer (admin)", expanded=False):
        if not categories:
            st.info("Add categories first.")
        elif not week_slots:
            st.info("Add time slots for this week.")
        else:
            assign_day_options = scheduled_day_names(time_slots, week_start)
            day = st.selectbox(
                "Day",
                assign_day_options,
                index=_day_select_default_index(assign_day_options, focus_date),
                key="adm_assign_day",
            )
            day_index = WEEKDAY_NAMES.index(day)
            day_slot_options = slots_for_day(time_slots, week_start, day_index)
            if not day_slot_options:
                st.warning(f"No time slots on {day}.")
            else:
                slot_labels = {s["id"]: slot_when_label(s) for s in day_slot_options}
                slot_id = st.selectbox(
                    "Time slot",
                    options=[s["id"] for s in day_slot_options],
                    format_func=lambda sid: slot_labels.get(sid, str(sid)),
                    key=f"adm_assign_slot_d{day_index}",
                )
                slot = slot_by_id(time_slots, slot_id)
                cat_options: list[int] = []
                if slot:
                    cat_options = [
                        int(r["category_id"])
                        for r in slot.get("requirements") or []
                        if int(r["needed"]) > 0
                    ]
                with st.form("adm_add_volunteer_shift", clear_on_submit=True):
                    category_id = st.selectbox(
                        "Category",
                        options=cat_options or [c["id"] for c in categories],
                        format_func=lambda cid: category_name(categories, cid),
                        disabled=not cat_options,
                        key=f"adm_assign_cat_d{day_index}_s{slot_id}",
                    )
                    name = st.text_input("Volunteer name", placeholder="Jordan Lee", key="adm_assign_name")
                    submitted = st.form_submit_button("Add to calendar", type="primary")
                    if submitted:
                        if not name.strip():
                            st.error("Enter a volunteer name.")
                        elif slot is None or slot_id not in {s["id"] for s in day_slot_options}:
                            st.error("Choose a valid time slot for this day.")
                        else:
                            try:
                                st.session_state["volunteer_shifts"] = add_shift(
                                    shifts,
                                    time_slots,
                                    categories,
                                    week_start=week_start,
                                    day_index=day_index,
                                    slot_id=slot_id,
                                    category_id=category_id,
                                    name=name,
                                )
                                _persist_volunteer_schedule()
                                st.success(f"Added {name.strip()} on {day}, {slot_when_label(slot)}.")
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))

    if calendar_view == "day":
        day_index = focus_date.weekday()
        week_shifts = [
            s for s in shifts_for_week(shifts, week_start) if s["day_index"] == day_index
        ]
        list_title = f"**Assignments — {WEEKDAY_NAMES[day_index]}**"
    else:
        week_shifts = shifts_for_week(shifts, week_start)
        list_title = "**Assignments this week**"
    if week_shifts:
        st.markdown(list_title)
        for shift in sorted(week_shifts, key=lambda s: (s["day_index"], s["start_time"], s["name"])):
            slot = slot_by_id(time_slots, shift.get("slot_id", 0))
            when = (
                format_shift_range(slot["start_time"], slot["end_time"])
                if slot
                else format_shift_range(shift["start_time"], shift["end_time"])
            )
            cat_label = category_name(categories, int(shift.get("category_id", 0)))
            if calendar_view == "day":
                label = f"{when} · {cat_label} · {shift['name']}"
            else:
                label = (
                    f"{WEEKDAY_NAMES[shift['day_index']]} · {when} · {cat_label} · {shift['name']}"
                )
            c1, c2 = st.columns([5, 1])
            with c1:
                st.caption(label)
            with c2:
                if st.button("Remove", key=f"adm_rm_shift_{shift['id']}"):
                    st.session_state["volunteer_shifts"] = remove_shift(shifts, shift["id"])
                    _persist_volunteer_schedule()
                    st.rerun()


def _page_volunteers() -> None:
    org = _selected_org()
    org_label = str((org or {}).get("name") or "").strip()
    title = f"{org_label} Volunteer Calendar" if org_label else "Volunteer Calendar"
    st.markdown(f'<h1 class="page-title">{html.escape(title)}</h1>', unsafe_allow_html=True)

    focus_date = _volunteer_focus_date()
    week_start = monday_of(focus_date)
    if st.session_state.get("volunteer_week_start") != week_start.isoformat():
        st.session_state["volunteer_week_start"] = week_start.isoformat()
    categories = _volunteer_categories()
    time_slots = _volunteer_time_slots()
    shifts = _volunteer_shifts()

    schedule_tab, admin_tab = st.tabs(["Schedule", "Admin"])

    with schedule_tab:
        st.markdown(
            '<p class="page-sub">See who is scheduled and when — then sign up for open slots below.</p>',
            unsafe_allow_html=True,
        )
        if st.button(
            "Sign up for a slot",
            type="primary",
            key="vol_goto_signup",
            help="Jump to the sign-up form below the calendar",
        ):
            st.session_state["volunteer_scroll_to_signup_nonce"] = (
                int(st.session_state.get("volunteer_scroll_to_signup_nonce", 0)) + 1
            )
            st.rerun()
        _render_volunteer_calendar_nav_and_body(
            key_prefix="vol_s_",
            focus_date=focus_date,
            week_start=week_start,
            categories=categories,
            time_slots=time_slots,
            shifts=shifts,
        )
        st.markdown("<div style='height:1.25rem'></div>", unsafe_allow_html=True)
        st.markdown(
            f'<div id="{_VOLUNTEER_SIGNUP_ANCHOR_ID}" class="vol-signup-anchor"></div>',
            unsafe_allow_html=True,
        )
        _volunteer_self_signup_form(
            form_key="vol_self_signup",
            day_key="vol_signup_day",
            focus_date=focus_date,
            week_start=week_start,
            categories=categories,
            time_slots=time_slots,
            shifts=shifts,
        )
        scroll_nonce = int(st.session_state.get("volunteer_scroll_to_signup_nonce", 0))
        scroll_applied = int(st.session_state.get("volunteer_scroll_to_signup_applied", 0))
        if scroll_nonce > scroll_applied:
            _scroll_to_volunteer_signup(scroll_nonce)
            st.session_state["volunteer_scroll_to_signup_applied"] = scroll_nonce

    with admin_tab:
        configured_pin = _volunteer_admin_pin()
        if _can_manage_volunteers():
            if _is_app_admin():
                st.success(
                    "Admin mode is on. Use the sidebar for Financial Overview, AI Insights, "
                    "Data Library, and Upload Data."
                )
            else:
                st.success("Organization admin mode is on for this volunteer calendar.")
            st.markdown("<div style='height:0.75rem'></div>", unsafe_allow_html=True)
            _render_volunteer_calendar_nav_and_body(
                key_prefix="vol_a_",
                focus_date=focus_date,
                week_start=week_start,
                categories=categories,
                time_slots=time_slots,
                shifts=shifts,
            )
            st.markdown("<div style='height:1rem'></div>", unsafe_allow_html=True)
            _volunteer_admin_panel(
                focus_date=focus_date,
                week_start=week_start,
                categories=categories,
                time_slots=time_slots,
                shifts=shifts,
            )
        elif not configured_pin:
            st.warning(
                "Admin access is not configured. Add `VOLUNTEER_ADMIN_PIN=your_pin` to your `.env` file "
                "and restart Streamlit."
            )
        else:
            st.markdown(
                '<p class="page-sub">Coordinators: enter the admin PIN to unlock the full app '
                "(finance dashboard, data upload, volunteer setup).</p>",
                unsafe_allow_html=True,
            )
            with st.form("volunteer_admin_pin_form"):
                pin_input = st.text_input("Admin PIN", type="password")
                if st.form_submit_button("Unlock admin", type="primary"):
                    if pin_input.strip() == configured_pin:
                        _unlock_app_admin()
                        st.rerun()
                    else:
                        st.error("Incorrect PIN.")


def _page_join_organization() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"] { display: none; }
        .block-container { max-width: 560px; padding-top: 4.5rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown('<h1 class="page-title">Join an organization</h1>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-sub">Enter the organization code you were given to see that group’s events.</p>',
        unsafe_allow_html=True,
    )
    if st.session_state.get("org_load_error"):
        st.error(str(st.session_state["org_load_error"]))
    with st.form("join_org_after_login"):
        code = st.text_input("Organization code", placeholder="8-character code")
        submitted = st.form_submit_button("Join organization", type="primary", use_container_width=True)
    if submitted:
        try:
            joined = supabase_client.join_organization(code)
            st.session_state["org_load_error"] = None
            _refresh_user_organizations(prefer_org_id=int(joined["id"]))
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
    if st.button("Sign out", use_container_width=True):
        supabase_client.sign_out()
        _clear_auth_state()
        st.rerun()


def main() -> None:
    _init_state()
    _restore_auth_session()
    if not _auth_user():
        _page_login()
        return
    if not _selected_org():
        _page_join_organization()
        return
    _bootstrap_persisted_data()
    _sidebar_nav()

    if not _is_app_admin() and st.session_state.get("page") != "volunteers":
        st.session_state["page"] = "volunteers"
        st.rerun()

    result = _ensure_result()
    page = st.session_state["page"]

    if st.session_state.pop("_scroll_main_top", False):
        _scroll_main_to_top()

    page_root = st.container(key=f"app_page_{page}")
    with page_root:
        if page == "overview":
            _page_overview(result, st.session_state["org_name"])
        elif page == "insights":
            _flush_pending_chat_if_needed(result, st.session_state["org_name"])
            _page_insights(result)
        elif page == "volunteers":
            _page_volunteers()
        elif page == "library":
            _page_data_library()
        elif page == "upload":
            _page_upload()
        else:
            st.session_state["page"] = "volunteers" if not _is_app_admin() else "overview"
            st.rerun()


if __name__ == "__main__":
    main()
