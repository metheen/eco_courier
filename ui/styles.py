"""EcoCourier global CSS — Streamlit DOM'una dokunmadan sadece custom class'ları stil eder."""

import streamlit as st

COLORS = {
    "primary":       "#16a34a",
    "primary_dark":  "#15803d",
    "primary_soft":  "#dcfce7",
    "accent":        "#22c55e",
    "bg_page":       "#f7faf9",
    "bg_card":       "#ffffff",
    "bg_muted":      "#f8fafc",
    "border":        "#e5e7eb",
    "text":          "#0f172a",
    "text_muted":    "#64748b",
    "danger":        "#ef4444",
    "courier_1":     "#3b5998",
    "courier_2":     "#10b981",
    "courier_3":     "#9ca3af",
    "courier_4":     "#ea580c",
    "courier_5":     "#a855f7",
}


_CSS = """
<style>
/* ─── Custom Component Stilleri ─────────────────────────────────────────── */

/* Sidebar logo bloğu */
.ecocourier-logo {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 8px 0 16px 0;
}
.ecocourier-logo .logo-icon {
    width: 42px; height: 42px;
    border-radius: 11px;
    background: linear-gradient(135deg, #22c55e, #15803d);
    display: flex; align-items: center; justify-content: center;
    color: white; font-size: 22px;
    box-shadow: 0 4px 12px rgba(22,163,74,0.3);
    flex-shrink: 0;
}
.ecocourier-logo .logo-text { line-height: 1.1; }
.ecocourier-logo .logo-name {
    font-weight: 800; font-size: 18px; color: #0f172a;
}
.ecocourier-logo .logo-sub {
    font-size: 11px; color: #64748b; font-weight: 500;
    letter-spacing: 0.3px;
}

/* ─── Top bar ──────────────────────────────────────────────────────────── */
.topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 4px 0 16px 0;
    border-bottom: 1px solid #f1f5f9;
    margin-bottom: 18px;
    flex-wrap: wrap;
    gap: 12px;
}
.topbar .topbar-title {
    font-size: 22px;
    font-weight: 800;
    color: #16a34a;
    margin: 0;
}
.topbar .topbar-nav {
    display: flex; gap: 18px;
    color: #64748b; font-size: 14px; font-weight: 500;
}
.topbar .topbar-nav .active {
    color: #0f172a; font-weight: 700;
    border-bottom: 2px solid #16a34a; padding-bottom: 2px;
}
.topbar .topbar-actions {
    display: flex; gap: 10px; align-items: center;
}
.topbar .pill-btn {
    border: 1px solid #16a34a; color: #16a34a;
    padding: 6px 14px; border-radius: 9px;
    font-size: 13px; font-weight: 600;
    background: white;
}
.topbar .pill-btn.solid {
    background: #16a34a; color: white;
}
.topbar .icon-btn {
    width: 32px; height: 32px; border-radius: 50%;
    display: inline-flex; align-items: center; justify-content: center;
    background: #f1f5f9; color: #475569; font-size: 14px;
}

/* ─── Metric Card ──────────────────────────────────────────────────────── */
.metric-card {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 14px;
    padding: 18px 20px;
    min-height: 110px;
    display: flex; flex-direction: column;
    justify-content: space-between;
    transition: box-shadow 0.2s;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04);
}
.metric-card:hover { box-shadow: 0 4px 18px rgba(0,0,0,0.08); }
.metric-card .mc-head {
    display: flex; align-items: center; justify-content: space-between;
}
.metric-card .mc-label {
    font-size: 11px; font-weight: 700;
    color: #64748b; letter-spacing: 0.6px;
    text-transform: uppercase;
}
.metric-card .mc-icon {
    width: 32px; height: 32px;
    border-radius: 9px;
    background: #f0fdf4; color: #16a34a;
    display: flex; align-items: center; justify-content: center;
    font-size: 16px;
}
.metric-card .mc-value {
    font-size: 36px; font-weight: 800; color: #0f172a;
    line-height: 1;
}
.metric-card .mc-unit {
    font-size: 14px; font-weight: 500; color: #64748b;
    margin-left: 4px;
}
.metric-card .mc-foot {
    font-size: 12px; color: #16a34a; font-weight: 500;
    margin-top: 4px;
}
.metric-card .mc-foot.muted { color: #64748b; }
.metric-card .mc-foot.danger { color: #ef4444; }

/* ─── Section / Panel ───────────────────────────────────────────────────── */
.section-header {
    display: flex; align-items: center; gap: 10px;
    font-size: 16px; font-weight: 700; color: #0f172a;
    margin: 6px 0 12px 0;
}
.section-header .sh-icon {
    width: 28px; height: 28px;
    border-radius: 8px;
    background: #f0fdf4; color: #16a34a;
    display: flex; align-items: center; justify-content: center;
    font-size: 14px;
}
.section-sub { font-size: 13px; color: #64748b; margin-bottom: 16px; }

.panel {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 14px;
    padding: 18px 20px;
    margin-bottom: 16px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04);
}
.panel .panel-title {
    font-size: 14px; font-weight: 700; color: #0f172a;
    margin-bottom: 8px;
}

/* ─── Legend ────────────────────────────────────────────────────────────── */
.legend-card { padding: 14px 18px; }
.legend-card .lc-title {
    font-size: 11px; font-weight: 700; color: #64748b;
    letter-spacing: 0.5px; text-transform: uppercase;
    margin-bottom: 10px;
}
.legend-row {
    display: flex; align-items: center; gap: 10px;
    font-size: 13px; color: #334155; padding: 4px 0;
}
.legend-dot {
    width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0;
}
.legend-line {
    width: 18px; height: 3px; border-radius: 2px; flex-shrink: 0;
}

/* ─── Policy Mechanism Card ─────────────────────────────────────────────── */
.policy-card {
    background: #f8fafc;
    border-radius: 12px;
    padding: 14px 16px;
    margin-bottom: 10px;
    border: 1px solid #e2e8f0;
}
.policy-card .pc-head {
    display: flex; align-items: center; gap: 10px;
    font-weight: 700; font-size: 14px; color: #0f172a;
    margin-bottom: 6px;
}
.policy-card .pc-icon {
    width: 30px; height: 30px;
    border-radius: 8px;
    background: white; color: #16a34a;
    display: flex; align-items: center; justify-content: center;
    border: 1px solid #e2e8f0;
}
.policy-card .pc-body {
    font-size: 12.5px; color: #475569; line-height: 1.45;
}
.policy-card .pc-chip {
    display: inline-block;
    margin-top: 8px; padding: 3px 10px;
    border-radius: 999px;
    background: #dcfce7; color: #166534;
    font-size: 11px; font-weight: 700;
}
.policy-card .pc-chip.muted {
    background: #e2e8f0; color: #475569;
}

/* ─── Entity (ER) Table ─────────────────────────────────────────────────── */
.entity-card {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 14px;
    padding: 16px 18px;
    margin-bottom: 16px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04);
}
.entity-card .ec-head {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 12px;
}
.entity-card .ec-title {
    display: flex; align-items: center; gap: 10px;
    font-weight: 700; font-size: 16px; color: #0f172a;
}
.entity-card .ec-icon {
    width: 32px; height: 32px;
    border-radius: 9px;
    background: #f0fdf4; color: #16a34a;
    display: flex; align-items: center; justify-content: center;
}
.entity-card .ec-badge {
    background: #f0fdf4; color: #166534;
    font-size: 11px; font-weight: 700;
    padding: 3px 10px; border-radius: 999px;
    margin-left: 4px;
}
.entity-card .ec-badge.tracking { background: #dbeafe; color: #1e40af; }
.entity-card .ec-badge.metric   { background: #ecfccb; color: #3f6212; }
.entity-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
}
.entity-table thead th {
    text-align: left;
    color: #64748b; font-weight: 600;
    font-size: 11px; text-transform: uppercase;
    border-bottom: 1px solid #e5e7eb;
    padding: 8px 4px;
    letter-spacing: 0.5px;
}
.entity-table tbody td {
    padding: 9px 4px;
    border-bottom: 1px solid #f1f5f9;
    color: #334155;
}
.entity-table tbody tr:last-child td { border-bottom: none; }
.entity-table .key-pk { color: #16a34a; font-weight: 700; font-size: 11px; }
.entity-table .key-fk { color: #2563eb; font-weight: 700; font-size: 11px; }
.entity-table .attr-name { font-weight: 500; color: #0f172a; }
.entity-table .data-type { color: #64748b; text-align: right; font-size: 12px; }
</style>
"""


def apply_global_styles() -> None:
    """Tüm sayfa başında çağrıla. CSS'i yükler — Streamlit DOM'una dokunmaz."""
    st.markdown(_CSS, unsafe_allow_html=True)
