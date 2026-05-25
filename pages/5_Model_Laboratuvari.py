"""Model Laboratuvarı — küçük RL eğitim denemeleri."""

import os

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Model Laboratuvarı · EcoCourier", page_icon="🧠", layout="wide")

if not st.session_state.get("logged_in"):
    st.warning("Bu sayfayı görmek için giriş yapmalısınız.")
    st.page_link("app.py", label="Giriş sayfasına dön", icon="🏠")
    st.stop()
if st.session_state.get("role") == "kurye":
    st.error("🔒 Bu sayfa yalnızca admin erişimine açıktır.")
    st.page_link("app.py", label="🛵 Kurye paneline dön", icon="🏠")
    st.stop()

from agents.rl_agent import QLearningAgent
from data.koordinatlar import TUM_NOKTALAR
from data.mesafe import get_mesafe_ve_sure_matrisi, mesafe_sure_yukle
from env.delivery_env import KuryeEnv
from ui import apply_global_styles, sidebar_branding, metric_card, panel_open, panel_close

apply_global_styles()


def _matris_yukle(n_siparis: int):
    """Varsayilan Isparta matrisini yukler ve secilen siparis sayisina kirpar."""
    n_nokta = n_siparis + 1
    try:
        matris, sure = mesafe_sure_yukle()
        if matris.shape[0] >= n_nokta:
            return matris[:n_nokta, :n_nokta], sure[:n_nokta, :n_nokta]
    except Exception:
        pass

    noktalar = TUM_NOKTALAR[:n_nokta]
    coords = [(n["lat"], n["lon"]) for n in noktalar]
    return get_mesafe_ve_sure_matrisi(coords)


def _hareketli_ortalama(values: list[float], pencere: int = 10) -> list[float | None]:
    if not values:
        return []
    out: list[float | None] = []
    for i in range(len(values)):
        if i + 1 < pencere:
            out.append(None)
        else:
            out.append(sum(values[i + 1 - pencere:i + 1]) / pencere)
    return out


def _egitim_calistir(
    episode_sayisi: int,
    n_siparis: int,
    kurye_sayisi: int,
    lr: float,
    gamma: float,
    epsilon_decay: float,
    w1: float,
    w2: float,
):
    matris, sure = _matris_yukle(n_siparis)
    noktalar = TUM_NOKTALAR[:n_siparis + 1]
    agirliklar = [n.get("agirlik", 1.0) for n in noktalar]
    zaman_pencereleri = [
        (float(n.get("ready_time", 540)), float(n.get("due_time", 1080)))
        for n in noktalar
    ]

    env = KuryeEnv(
        mesafe_matrisi=matris,
        sure_matrisi=sure,
        kurye_sayisi=kurye_sayisi,
        w1=w1,
        w2=w2,
        arac_tipi="dizel_arac",
        siparis_agirliklari=agirliklar,
        kurye_kapasitesi=50.0,
        zaman_pencereleri=zaman_pencereleri,
    )
    ajan = QLearningAgent(
        n_states=65536,
        n_actions=env.n_siparis,
        n_kurye=env.n_kurye,
        lr=lr,
        gamma=gamma,
        epsilon=1.0,
        epsilon_min=0.05,
        epsilon_decay=epsilon_decay,
    )

    oduller: list[float] = []
    mesafe_farklari: list[float] = []
    son_bilgi: dict = {}

    progress = st.progress(0, text="Eğitim hazırlanıyor...")
    for ep in range(1, episode_sayisi + 1):
        obs, _ = env.reset()
        toplam_odul = 0.0
        while True:
            mask = env.aksiyon_maskesi()
            aksiyonlar = ajan.aksiyon_sec(obs, mask=mask)
            onceki_obs = obs
            obs, odul, terminated, truncated, bilgi = env.step(aksiyonlar)
            ajan.ogren(onceki_obs, aksiyonlar, odul, obs, terminated or truncated)
            toplam_odul += odul
            if terminated or truncated:
                break

        son_bilgi = bilgi
        oduller.append(toplam_odul)
        mesafe_farklari.append(float(bilgi["maks_mesafe_farki_m"]))

        if ep == 1 or ep == episode_sayisi or ep % max(1, episode_sayisi // 50) == 0:
            progress.progress(
                ep / episode_sayisi,
                text=f"Eğitim sürüyor: {ep}/{episode_sayisi} episode",
            )

    progress.empty()
    return {
        "ajan": ajan,
        "oduller": oduller,
        "mesafe_farklari": mesafe_farklari,
        "son_bilgi": son_bilgi,
        "params": {
            "episode_sayisi": episode_sayisi,
            "n_siparis": n_siparis,
            "kurye_sayisi": kurye_sayisi,
            "lr": lr,
            "gamma": gamma,
            "epsilon_decay": epsilon_decay,
            "w1": w1,
            "w2": w2,
        },
    }


with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### 🧠 Model Laboratuvarı")
    st.caption("Küçük Q-Learning eğitim deneyleri ve model kaydı.")

st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>🧠 Model Laboratuvarı</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "RL eğitim parametrelerini değiştirip kısa deneyler çalıştırın.</p>",
    unsafe_allow_html=True,
)
st.divider()

panel_open("⚙️ Eğitim Parametreleri")
with st.form("lab_form"):
    c1, c2, c3 = st.columns(3)
    with c1:
        episode_sayisi = st.number_input("Episode Sayısı", 10, 1000, 80, 10)
        n_siparis = st.number_input("Sipariş Sayısı", 3, min(25, len(TUM_NOKTALAR) - 1), 10, 1)
        kurye_sayisi = st.number_input("Kurye Sayısı", 1, 5, 3, 1)
    with c2:
        lr = st.number_input("Learning Rate", 0.01, 1.0, 0.15, 0.01, format="%.2f")
        gamma = st.number_input("Gamma", 0.10, 0.999, 0.95, 0.01, format="%.3f")
        epsilon_decay = st.number_input("Epsilon Decay", 0.900, 0.999, 0.994, 0.001, format="%.3f")
    with c3:
        w1 = st.slider("w1 CO₂ Ağırlığı", 0.0, 1.0, 0.7, 0.05)
        w2 = st.slider("w2 Adalet Ağırlığı", 0.0, 1.0, 0.3, 0.05)
        st.caption("Küçük episode sayıları hızlı fikir verir; nihai model için daha uzun eğitim gerekir.")

    baslat = st.form_submit_button("🧠 Eğitimi Başlat", type="primary", use_container_width=True)
panel_close()

if baslat:
    with st.spinner("Model eğitiliyor..."):
        st.session_state.lab_sonuc = _egitim_calistir(
            int(episode_sayisi),
            int(n_siparis),
            int(kurye_sayisi),
            float(lr),
            float(gamma),
            float(epsilon_decay),
            float(w1),
            float(w2),
        )
    st.success("Eğitim tamamlandı.")

sonuc = st.session_state.get("lab_sonuc")
if not sonuc:
    st.info("Henüz eğitim çalıştırılmadı. Parametreleri seçip Eğitimi Başlat düğmesine basın.")
    st.stop()

ajan = sonuc["ajan"]
oduller = sonuc["oduller"]
mesafe_farklari = sonuc["mesafe_farklari"]
son_bilgi = sonuc["son_bilgi"]

c1, c2, c3, c4 = st.columns(4, gap="medium")
with c1:
    metric_card("SON EPSILON", f"{ajan.epsilon:.3f}", "", icon="ε")
with c2:
    metric_card("SON CO₂", f"{son_bilgi.get('toplam_co2_kg', 0):.3f}", "kg", icon="🌱")
with c3:
    metric_card("SON MESAFE FARKI", f"{son_bilgi.get('maks_mesafe_farki_m', 0)/1000:.2f}", "km", icon="⚖️")
with c4:
    metric_card("TAMAMLANAN", f"{son_bilgi.get('teslim_edilen', 0)}", "", icon="📦",
                footer=f"Kalan: {son_bilgi.get('kalan_siparis', 0)}")

st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)

grafik_df = pd.DataFrame({
    "Episode": list(range(1, len(oduller) + 1)),
    "Toplam Ödül": oduller,
    "Ödül Ort.": _hareketli_ortalama(oduller, min(10, max(2, len(oduller) // 5))),
    "Mesafe Farkı (m)": mesafe_farklari,
})

col_g1, col_g2 = st.columns(2, gap="large")
with col_g1:
    panel_open("📈 Toplam Ödül")
    st.line_chart(grafik_df, x="Episode", y=["Toplam Ödül", "Ödül Ort."], height=280)
    panel_close()

with col_g2:
    panel_open("⚖️ Mesafe Farkı")
    st.line_chart(grafik_df, x="Episode", y="Mesafe Farkı (m)", height=280)
    panel_close()

panel_open("💾 Model Kaydı")
params = sonuc["params"]
st.markdown(
    f"Bu deney **{params['n_siparis']} sipariş**, **{params['kurye_sayisi']} kurye**, "
    f"**{params['episode_sayisi']} episode** ile eğitildi."
)
model_yolu = f"data/qlearning_model_{st.session_state.username}.npz"
if st.button("Bu modeli ana uygulama modeli olarak kaydet", type="primary"):
    os.makedirs("data", exist_ok=True)
    ajan.save(model_yolu)
    st.success(f"Model kaydedildi: `{model_yolu}`")
st.caption(
    "Ana uygulama bu kullanıcı için aynı kurye/sipariş sayısı uyduğunda bu modeli kullanır; "
    "uymuyorsa otomatik yeni eğitim yapar."
)
panel_close()
