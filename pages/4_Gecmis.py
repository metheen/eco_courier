"""Geçmiş sayfası — kullanıcının kayıtlı optimizasyon koşuları."""

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Geçmiş · EcoCourier", page_icon="🕘", layout="wide")

if not st.session_state.get("logged_in"):
    st.warning("Bu sayfayı görmek için giriş yapmalısınız.")
    st.page_link("app.py", label="Giriş sayfasına dön", icon="🏠")
    st.stop()
if st.session_state.get("role") == "kurye":
    st.error("🔒 Bu sayfa yalnızca admin erişimine açıktır.")
    st.page_link("app.py", label="🛵 Kurye paneline dön", icon="🏠")
    st.stop()

from data import auth
from env.delivery_env import dk_to_saat
from ui import apply_global_styles, sidebar_branding, metric_card, panel_open, panel_close

auth.init_db()
apply_global_styles()

with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### 🕘 Geçmiş")
    st.caption("Bu kullanıcıyla yapılan son optimizasyon koşuları.")

st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>🕘 Optimizasyon Geçmişi</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "Kaydedilmiş rota planlarını ve özet metrikleri inceleyin.</p>",
    unsafe_allow_html=True,
)
st.divider()

username = st.session_state.username
kayitlar = auth.optimizasyon_gecmisi(username, limit=100)

if not kayitlar:
    st.info("Henüz kayıtlı optimizasyon yok. Ana sayfada bir optimizasyon çalıştırınca burada görünecek.")
    st.stop()

liste_df = pd.DataFrame([
    {
        "ID": r["id"],
        "Tarih": r["created_at"],
        "Algoritma": r["algorithm"],
        "Kurye": r["courier_count"],
        "Mesafe (km)": round(float(r["total_distance_m"]) / 1000.0, 2),
        "CO₂ (kg)": round(float(r["total_co2_kg"]), 3),
        "Teslimat": r["delivered_count"],
        "Gecikme (dk)": round(float(r["total_delay_min"]), 1),
        "İhlal": r["time_violations"],
    }
    for r in kayitlar
])

st.dataframe(liste_df, hide_index=True, use_container_width=True)

secenekler = {
    f"#{r['id']} · {r['created_at']} · {r['algorithm']} · {float(r['total_distance_m'])/1000:.1f} km": r["id"]
    for r in kayitlar
}
secim = st.selectbox("Detayını görüntüle", list(secenekler.keys()))
detay = auth.optimizasyon_detay(username, secenekler[secim])

if detay is None:
    st.error("Seçilen geçmiş kaydı bulunamadı.")
    st.stop()

st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)

c1, c2, c3, c4 = st.columns(4, gap="medium")
with c1:
    metric_card("TOPLAM MESAFE", f"{float(detay['total_distance_m'])/1000:.1f}", "km", icon="🛣")
with c2:
    metric_card("CO₂", f"{float(detay['total_co2_kg']):.2f}", "kg", icon="🌱")
with c3:
    metric_card("TESLİMAT", str(detay["delivered_count"]), "", icon="📦")
with c4:
    metric_card("ZAMAN İHLALİ", str(detay["time_violations"]), "", icon="⏰",
                footer=f"{float(detay['total_delay_min']):.1f} dk gecikme",
                footer_tone="danger" if detay["time_violations"] else "primary")

summary = detay.get("summary", {})
profiller = summary.get("kurye_profilleri", [])
karsilastirma = summary.get("karsilastirma", {})
co2_senaryo = summary.get("co2_senaryolari", [])

col_sol, col_sag = st.columns([1, 1], gap="large")

with col_sol:
    panel_open("🚴 Kurye Profilleri")
    if profiller:
        profil_df = pd.DataFrame([
            {
                "Kurye": p.get("ad", f"Kurye {i + 1}"),
                "Araç": str(p.get("arac_tipi", "")).replace("_", " "),
                "Kapasite (kg)": p.get("kapasite", 0),
                "Hız Çarpanı": p.get("hiz_carpani", 1.0),
            }
            for i, p in enumerate(profiller)
        ])
        st.dataframe(profil_df, hide_index=True, use_container_width=True)
    else:
        st.caption("Bu kayıtta kurye profili tutulmamış.")
    panel_close()

with col_sag:
    panel_open("🧪 Algoritma Karşılaştırması")
    if karsilastirma:
        kars_df = pd.DataFrame([
            {
                "Algoritma": ad,
                "Süre (s)": round(float(v.get("cozum_suresi_s", 0)), 3),
                "Mesafe (km)": round(float(v.get("toplam_mesafe_km", 0)), 2),
                "CO₂ (kg)": round(float(v.get("toplam_co2_kg", 0)), 3),
                "Gecikme (dk)": round(float(v.get("toplam_gecikme_dk", 0)), 1),
                "İhlal": int(v.get("zaman_ihlali", 0)),
            }
            for ad, v in karsilastirma.items()
        ])
        st.dataframe(kars_df, hide_index=True, use_container_width=True)
    else:
        st.caption("Bu kayıtta karşılaştırma verisi yok.")
    panel_close()

if co2_senaryo:
    panel_open("🌱 What-if CO₂ Analizi")
    sen_df = pd.DataFrame([
        {
            "Araç Tipi": s["arac_adi"],
            "Toplam CO₂ (kg)": round(float(s["co2_kg"]), 3),
            "Mevcut Seçime Göre Fark (kg)": round(float(s["fark_kg"]), 3),
            "Tasarruf / Artış (%)": round(float(s["tasarruf_yuzde"]), 1),
        }
        for s in co2_senaryo
    ])
    st.dataframe(sen_df, hide_index=True, use_container_width=True)
    panel_close()

panel_open("📍 Rota Durakları")
duraklar = detay.get("duraklar", [])
durak_df = pd.DataFrame([
    {
        "Kurye": f"Kurye {int(d['courier_index']) + 1}",
        "Sıra": d["stop_order"],
        "Düğüm": d["node_id"],
        "Durak": d["stop_name"],
        "Paket (kg)": d["package_weight_kg"],
        "Varış": dk_to_saat(d["arrival_min"]) if d["arrival_min"] is not None else "—",
    }
    for d in duraklar
])
st.dataframe(durak_df, hide_index=True, use_container_width=True)
panel_close()
