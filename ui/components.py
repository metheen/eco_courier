"""EcoCourier UI bilesenleri — tüm sayfalarda yeniden kullanılır."""

from typing import Iterable
import streamlit as st


# ─── Sidebar Branding ─────────────────────────────────────────────────────────

def sidebar_branding() -> None:
    """Sidebar'in en üstüne EcoCourier logo + altyazı."""
    st.markdown(
        """
        <div class="ecocourier-logo">
            <div class="logo-icon">🌿</div>
            <div class="logo-text">
                <div class="logo-name">EcoCourier</div>
                <div class="logo-sub">RL Optimization</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ─── Top Bar ──────────────────────────────────────────────────────────────────

def topbar(
    title: str,
    nav_items: list[tuple[str, bool]] | None = None,
    show_actions: bool = True,
) -> None:
    """Sayfa içi üst bar — başlık + nav + sağ aksiyon butonları."""
    nav_items = nav_items or [("Network Map", False), ("Global Metrics", False)]
    nav_html = " ".join(
        f'<span class="{"active" if active else ""}">{label}</span>'
        for label, active in nav_items
    )
    actions_html = ""
    if show_actions:
        actions_html = """
            <div class="topbar-actions">
                <span class="icon-btn">🔔</span>
                <span class="icon-btn">👤</span>
                <span class="pill-btn">⬇ Export Data</span>
                <span class="pill-btn solid">+ New Order</span>
            </div>
        """
    st.markdown(
        f"""
        <div class="topbar">
            <h2 class="topbar-title">{title}</h2>
            <div class="topbar-nav">{nav_html}</div>
            {actions_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


# ─── Metric Card ──────────────────────────────────────────────────────────────

def metric_card(
    label: str,
    value: str,
    unit: str = "",
    icon: str = "🌿",
    footer: str = "",
    footer_tone: str = "primary",  # primary | muted | danger
) -> None:
    """Tek bir KPI kartı — Streamlit kolonu içine koy."""
    tone_class = {"primary": "", "muted": "muted", "danger": "danger"}.get(footer_tone, "")
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="mc-head">
                <div class="mc-label">{label}</div>
                <div class="mc-icon">{icon}</div>
            </div>
            <div>
                <span class="mc-value">{value}</span>
                <span class="mc-unit">{unit}</span>
            </div>
            <div class="mc-foot {tone_class}">{footer}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ─── Section Header ───────────────────────────────────────────────────────────

def section_header(title: str, icon: str = "📊", subtitle: str = "") -> None:
    st.markdown(
        f"""
        <div class="section-header">
            <span class="sh-icon">{icon}</span>
            <span>{title}</span>
        </div>
        """ + (f'<div class="section-sub">{subtitle}</div>' if subtitle else ""),
        unsafe_allow_html=True,
    )


# ─── Panel (collapsible white card) ───────────────────────────────────────────

def panel_open(title: str | None = None) -> None:
    """Beyaz kart açar. Tüm Streamlit içeriği burada yer alır → panel_close() ile kapatın."""
    title_html = f'<div class="panel-title">{title}</div>' if title else ""
    st.markdown(f'<div class="panel">{title_html}', unsafe_allow_html=True)


def panel_close() -> None:
    st.markdown("</div>", unsafe_allow_html=True)


# ─── Legend Card ──────────────────────────────────────────────────────────────

def legend_card(items: Iterable[tuple[str, str, str]]) -> None:
    """items: [(icon_html, label, color_hex), ...]
    color_hex None ise icon kullanır."""
    rows = []
    for icon, label, color in items:
        if color:
            badge = f'<span class="legend-dot" style="background:{color}"></span>'
        else:
            badge = f'<span style="font-size:14px">{icon}</span>'
        rows.append(f'<div class="legend-row">{badge}<span>{label}</span></div>')
    st.markdown(
        f"""
        <div class="panel legend-card">
            <div class="lc-title">LEGEND</div>
            {"".join(rows)}
        </div>
        """,
        unsafe_allow_html=True,
    )


# ─── Policy Mechanism Card (Eco Reports) ──────────────────────────────────────

def policy_card(
    title: str,
    body: str,
    chip_text: str,
    icon: str = "🌳",
    chip_tone: str = "primary",   # primary | muted
) -> None:
    chip_class = "" if chip_tone == "primary" else "muted"
    st.markdown(
        f"""
        <div class="policy-card">
            <div class="pc-head">
                <span class="pc-icon">{icon}</span>
                <span>{title}</span>
            </div>
            <div class="pc-body">{body}</div>
            <span class="pc-chip {chip_class}">{chip_text}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ─── Entity (ER) tablosu ──────────────────────────────────────────────────────

def entity_table(
    title: str,
    rows: list[tuple[str, str, str, str | None]],
    icon: str = "📦",
    badges: list[tuple[str, str]] | None = None,
) -> None:
    """
    rows: [(key, attribute, data_type, description?), ...]
        key      = "PK" | "FK" | ""
        description None ise sadece 3 sütun gösterilir.
    badges: [(label, css_class), ...] — sağ üstte chip
    """
    has_desc = any(r[3] is not None for r in rows)

    badges_html = ""
    if badges:
        badges_html = " ".join(
            f'<span class="ec-badge {cls}">{lab}</span>' for lab, cls in badges
        )
    else:
        badges_html = '<span class="ec-badge">Entity</span>'

    if has_desc:
        thead = """<thead><tr>
            <th style="width:40px">Key</th>
            <th>Attribute</th>
            <th>Description</th>
            <th style="text-align:right">Data Type</th>
        </tr></thead>"""
    else:
        thead = """<thead><tr>
            <th style="width:40px">Key</th>
            <th>Attribute</th>
            <th style="text-align:right">Data Type</th>
        </tr></thead>"""

    body_rows = []
    for r in rows:
        key, attr, dtype, desc = r
        key_html = ""
        if key == "PK":
            key_html = '<span class="key-pk">PK</span>'
        elif key == "FK":
            key_html = '<span class="key-fk">FK</span>'
        if has_desc:
            body_rows.append(
                f"<tr><td>{key_html}</td>"
                f"<td class='attr-name'>{attr}</td>"
                f"<td>{desc or ''}</td>"
                f"<td class='data-type'>{dtype}</td></tr>"
            )
        else:
            body_rows.append(
                f"<tr><td>{key_html}</td>"
                f"<td class='attr-name'>{attr}</td>"
                f"<td class='data-type'>{dtype}</td></tr>"
            )

    st.markdown(
        f"""
        <div class="entity-card">
            <div class="ec-head">
                <div class="ec-title">
                    <span class="ec-icon">{icon}</span>
                    <span>{title}</span>
                </div>
                <div>{badges_html}</div>
            </div>
            <table class="entity-table">
                {thead}
                <tbody>{"".join(body_rows)}</tbody>
            </table>
        </div>
        """,
        unsafe_allow_html=True,
    )
