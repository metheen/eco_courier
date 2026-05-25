"""Rapor sayfası — son optimizasyonun çevresel etki analizi."""

import streamlit as st

st.set_page_config(page_title="Rapor · EcoCourier", page_icon="🌱", layout="wide")

# ── Auth guard ───────────────────────────────────────────────────────────────
if not st.session_state.get("logged_in"):
    st.warning("⚠️ Bu sayfayı görmek için giriş yapmalısınız.")
    st.page_link("app.py", label="🔑 Giriş sayfasına dön", icon="🏠")
    st.stop()
if st.session_state.get("role") == "kurye":
    st.error("🔒 Bu sayfa yalnızca admin erişimine açıktır.")
    st.page_link("app.py", label="🛵 Kurye paneline dön", icon="🏠")
    st.stop()
if st.session_state.get("depot_id") is None:
    st.warning("⚠️ Önce ana sayfada depo seçimini tamamlayın.")
    st.page_link("app.py", label="🏭 Depo seçimine git", icon="🏠")
    st.stop()

from ui import (
    apply_global_styles, sidebar_branding,
    metric_card, panel_open, panel_close, policy_card,
)
from data.sustainability import co2_senaryolari

apply_global_styles()
with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### 📊 Rapor")
    st.caption(
        "Son optimizasyonun çevresel etki ve iş yükü analizi. "
        "Ana sayfada bir optimizasyon yapmadıysanız sonuç görünmez."
    )

# Başlık
st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>🌱 Rapor &amp; Analiz</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "Son optimizasyon sonucunun çevresel etkisi ve iş yükü dağılımı.</p>",
    unsafe_allow_html=True,
)
st.divider()

sonuc = st.session_state.get("sonuc")
noktalar = st.session_state.get("noktalar", [])

if not sonuc:
    st.info(
        "Henüz bir optimizasyon yapılmadı. Ana sayfada teslimat "
        "noktaları ekleyip **OPTİMİZE ET** butonuna basın."
    )
    st.stop()

rb = sonuc["rl_bilgi"]
profiller = sonuc.get("kurye_profilleri", [])
senaryolar = sonuc.get("co2_senaryolari") or co2_senaryolari(
    rb["toplam_mesafe_m"],
    rb["toplam_co2_kg"],
)

# ── Üst 4 KPI ────────────────────────────────────────────────────────────────
c1, c2, c3, c4 = st.columns(4, gap="large")
with c1:
    metric_card(
        "TOPLAM CO₂",
        f"{rb['toplam_co2_kg']:.2f}", "kg",
        icon="☁️",
        footer=f"{sonuc['arac_tipi'].replace('_',' ')}",
    )
with c2:
    sd_km = rb.get("mesafe_std_m", 0) / 1000
    metric_card(
        "İŞ YÜKÜ FARKI",
        f"{sd_km:.2f}", "km",
        icon="⚖️",
        footer="Düşük = daha adil",
    )
with c3:
    metric_card(
        "TOPLAM MESAFE",
        f"{rb['toplam_mesafe_m']/1000:.1f}", "km",
        icon="🛣",
        footer=f"{sonuc['k_sayisi']} kurye toplam",
    )
with c4:
    teslim = rb["teslim_edilen"]
    kalan = rb["kalan_siparis"]
    metric_card(
        "TESLİMAT", f"{teslim}", f"/ {teslim+kalan}",
        icon="📦",
        footer="Hepsi tamam" if kalan == 0 else f"{kalan} eksik",
        footer_tone="primary" if kalan == 0 else "danger",
    )

st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)

# ── Politika kartları ─────────────────────────────────────────────────────────
col_main, col_pol = st.columns([2, 1], gap="large")

with col_main:
    panel_open("📈 Kurye Bazında Mesafe Dağılımı")
    import pandas as pd
    df = pd.DataFrame({
        "Kurye": [f"Kurye {k+1}" for k in range(sonuc["k_sayisi"])],
        "Mesafe (km)": [rb["kurye_mesafeleri_m"][k]/1000
                        for k in range(sonuc["k_sayisi"])],
        "Araç": [
            profiller[k].get("arac_tipi", sonuc["arac_tipi"]).replace("_", " ")
            if k < len(profiller) else sonuc["arac_tipi"].replace("_", " ")
            for k in range(sonuc["k_sayisi"])
        ],
        "CO₂ (kg)": [
            rb.get("kurye_co2_kg", [])[k]
            if k < len(rb.get("kurye_co2_kg", []))
            else rb["kurye_mesafeleri_m"][k]/1000 * sonuc["co2_km"]
            for k in range(sonuc["k_sayisi"])
        ],
    })
    st.bar_chart(df, x="Kurye", y="Mesafe (km)",
                 color="#16a34a", height=240)
    st.dataframe(df, hide_index=True, use_container_width=True)
    panel_close()

    panel_open("🌱 What-if CO₂ Analizi")
    sen_df = pd.DataFrame([
        {
            "Araç Tipi": s["arac_adi"],
            "Toplam CO₂ (kg)": round(float(s["co2_kg"]), 3),
            "Mevcut Seçime Göre Fark (kg)": round(float(s["fark_kg"]), 3),
            "Tasarruf / Artış (%)": round(float(s["tasarruf_yuzde"]), 1),
        }
        for s in senaryolar
    ])
    en_dusuk = sen_df["Toplam CO₂ (kg)"].min()

    def _co2_vurgu(row):
        stiller = ["" for _ in row.index]
        if row["Toplam CO₂ (kg)"] == en_dusuk:
            stiller[list(row.index).index("Toplam CO₂ (kg)")] = (
                "background-color: #dcfce7; font-weight:700"
            )
        return stiller

    st.dataframe(
        sen_df.style.apply(_co2_vurgu, axis=1),
        hide_index=True,
        use_container_width=True,
    )
    panel_close()

with col_pol:
    st.markdown("##### ⚙️ Optimizasyon Mantığı")
    policy_card(
        title="🌳 Düşük CO₂ Emisyonu",
        body=(
            "Toplam karbon emisyonunu minimize etmek için kısa mesafe "
            "rotalar tercih edilir. Her kurye profilindeki araç tipine göre "
            "ayrı CO₂ katsayısı uygulanır."
        ),
        chip_text="Ağırlık: 0.7",
        icon="🌳",
        chip_tone="primary",
    )
    policy_card(
        title="⚖️ İş Yükü Dengesi",
        body=(
            "Kuryelerin kat ettiği toplam mesafe arasındaki varyans ceza "
            "olarak hesaplanır. Bu sayede tek kuryeye fazla yük binmez."
        ),
        chip_text="Ağırlık: 0.3",
        icon="⚖️",
        chip_tone="muted",
    )

# ── Dağılım Listesi ──────────────────────────────────────────────────────────
st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
st.markdown("##### 📋 Tüm Atamalar")

if sonuc["nokta_kurye"] and noktalar:
    rows = []
    for i in sorted(sonuc["nokta_kurye"].keys()):
        if i - 1 < len(noktalar):
            n = noktalar[i - 1]
            kurye = sonuc["nokta_kurye"][i]
            rows.append({
                "ID":        i,
                "Ad":        n["ad"],
                "Enlem":     n["lat"],
                "Boylam":    n["lon"],
                "Ağırlık (kg)": n["agirlik"],
                "Atanan Kurye": f"Kurye {kurye+1}",
            })
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.download_button(
        "⬇️ CSV olarak indir",
        df.to_csv(index=False).encode("utf-8"),
        file_name="kurye_atama.csv",
        mime="text/csv",
    )
