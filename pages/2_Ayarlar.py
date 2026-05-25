"""Ayarlar sayfası — model yönetimi ve sistem bilgisi."""

import os
import sys
import streamlit as st

st.set_page_config(page_title="Ayarlar · EcoCourier", page_icon="⚙️", layout="wide")

# ── Auth guard ───────────────────────────────────────────────────────────────
if not st.session_state.get("logged_in"):
    st.warning("⚠️ Bu sayfayı görmek için giriş yapmalısınız.")
    st.page_link("app.py", label="🔑 Giriş sayfasına dön", icon="🏠")
    st.stop()
if st.session_state.get("role") == "kurye":
    st.error("🔒 Bu sayfa yalnızca admin erişimine açıktır.")
    st.page_link("app.py", label="🛵 Kurye paneline dön", icon="🏠")
    st.stop()

from ui import apply_global_styles, sidebar_branding, panel_open, panel_close

apply_global_styles()
with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### ⚙️ Ayarlar")

st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>⚙️ Ayarlar</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "Sistem yönetimi ve model bilgisi.</p>",
    unsafe_allow_html=True,
)
st.divider()

# ── Eğitilmiş Model ──────────────────────────────────────────────────────────
panel_open("🧠 Eğitilmiş Model")
model_yolu = "data/qlearning_model.npz"
if os.path.exists(model_yolu):
    boyut_kb = os.path.getsize(model_yolu) / 1024
    st.success(f"✅ Model kaydedilmiş ({boyut_kb:.0f} KB) — `{model_yolu}`")
    st.caption(
        "Optimize Et tıklandığında bu model otomatik kullanılır. "
        "Kurye/sipariş sayısı uymuyorsa yeniden eğitilir."
    )
    if st.button("🗑 Modeli sıfırla", type="secondary"):
        os.remove(model_yolu)
        st.success("Model silindi. Bir sonraki optimizasyonda yeniden eğitilecek.")
        st.rerun()
else:
    st.info(
        "Henüz kayıtlı model yok. Ana sayfada bir optimizasyon yaptıktan sonra "
        "model otomatik kaydedilir."
    )
panel_close()

# ── Mesafe Matrisi Önbelleği ────────────────────────────────────────────────
panel_open("🗺 Mesafe Matrisi Önbelleği")
cache_yolu = "data/mesafe_matrisi.json"
if os.path.exists(cache_yolu):
    boyut_kb = os.path.getsize(cache_yolu) / 1024
    st.success(f"✅ Önbellek mevcut ({boyut_kb:.0f} KB)")
    st.caption(
        "OSRM'den çekilen mesafe matrisi cache'lenmiştir. "
        "Yeni noktalar ekledikçe otomatik güncellenir."
    )
    if st.button("🗑 Önbelleği temizle", type="secondary"):
        os.remove(cache_yolu)
        st.success("Önbellek silindi.")
        st.rerun()
else:
    st.info("Henüz mesafe matrisi cache'lenmemiş.")
panel_close()

# ── Log Dosyası ──────────────────────────────────────────────────────────────
panel_open("📑 İşlem Logu")
log_yolu = "data/log_verisi.csv"
if os.path.exists(log_yolu):
    boyut_kb = os.path.getsize(log_yolu) / 1024
    with open(log_yolu) as f:
        n_satir = sum(1 for _ in f) - 1
    st.success(f"✅ {n_satir} kayıt ({boyut_kb:.0f} KB)")
    st.caption(
        "Her teslimatın detayları (iterasyon, kurye, ödül, CO₂) kaydedilir."
    )
    with open(log_yolu, "rb") as f:
        st.download_button("⬇️ Log dosyasını indir", f.read(),
                           file_name="log_verisi.csv", mime="text/csv")
else:
    st.info("Henüz işlem logu yok.")
panel_close()

# ── Sistem Bilgisi ───────────────────────────────────────────────────────────
panel_open("ℹ️ Sistem Bilgisi")
col1, col2 = st.columns(2)
with col1:
    st.markdown(
        f"**Python:** {sys.version.split()[0]}<br>"
        f"**Streamlit:** {st.__version__}<br>"
        f"**Proje:** EcoCourier RL Optimization",
        unsafe_allow_html=True,
    )
with col2:
    st.markdown(
        "**Kütüphaneler:** numpy, pandas, gymnasium, folium<br>"
        "**Algoritma:** Multi-Agent Q-Learning (IQL)<br>"
        "**Mesafe kaynağı:** OSRM (OpenStreetMap)",
        unsafe_allow_html=True,
    )
panel_close()
