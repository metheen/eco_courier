"""Admin Paneli — tüm kurye/görev/geçmiş özetini tek ekranda toplar.

Bu sayfa yalnız orkestrasyon: veriyi olusturmaz, mevcut DB sorgularini ve
auth/bildirim API'lerini cagirir. Detayli sayfalara (Rapor, Geçmiş, Bildirimler,
Kurye Profilleri) hizli erisim icin page_link butonlari saglar.
"""

import streamlit as st

st.set_page_config(
    page_title="Admin Paneli · EcoCourier",
    page_icon="🧭",
    layout="wide",
)

# ── Auth + rol guard ────────────────────────────────────────────────────────
if not st.session_state.get("logged_in"):
    st.warning("⚠️ Bu sayfayı görmek için giriş yapmalısınız.")
    st.page_link("app.py", label="🔑 Giriş sayfasına dön", icon="🏠")
    st.stop()
if st.session_state.get("role") == "kurye":
    st.error("🔒 Bu sayfa yalnızca admin erişimine açıktır.")
    st.page_link("app.py", label="🛵 Kurye paneline dön", icon="🏠")
    st.stop()

from data import auth, bildirimler
from ui import apply_global_styles, sidebar_branding, panel_open, panel_close

apply_global_styles()
auth.init_db()

USERNAME = st.session_state.username

# ── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### 🧭 Admin Paneli")
    st.caption(f"Yönetici: **{USERNAME}**")
    okunmamis_n = bildirimler.okunmamis_sayisi(USERNAME)
    if okunmamis_n > 0:
        st.markdown(
            f"<div style='background:#fef3c7; border:1px solid #fcd34d; "
            f"border-radius:10px; padding:6px 10px; margin:6px 0; "
            f"font-size:12px; color:#78350f'>"
            f"🔔 <b>{okunmamis_n}</b> okunmamış bildirim</div>",
            unsafe_allow_html=True,
        )
    st.divider()
    st.markdown("### 🔗 Hızlı Geçiş")
    st.page_link("pages/6_Kurye_Profilleri.py", label="🛵 Kurye Profilleri")
    st.page_link("pages/1_Rapor.py",            label="🌱 Rapor")
    st.page_link("pages/4_Gecmis.py",           label="🕘 Geçmiş")
    st.page_link("pages/7_Bildirimler.py",      label="🔔 Bildirimler")
    st.page_link("app.py",                       label="🏠 Ana ekran")

# ── Baslik + ust ozet ───────────────────────────────────────────────────────
st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>🧭 Admin Paneli</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "Tüm kuryeler, açık görevler ve son optimizasyonlar tek ekranda. "
    "Detay sayfalarına soldaki kısayollardan ulaşabilirsiniz.</p>",
    unsafe_allow_html=True,
)
st.divider()

# ── Veriler ─────────────────────────────────────────────────────────────────
kuryeler = auth.kuryeleri_listele(USERNAME)
aktif_kurye_say = sum(1 for k in kuryeler if k["aktif"])

# Tum gorevler (tum run'lar) — admin kapsami
tum_gorevler = bildirimler.gorevleri_listele(USERNAME)
acik_gorev   = [g for g in tum_gorevler if g["durum"] == bildirimler.DURUM_ATANDI]
teslim_gorev = [g for g in tum_gorevler if g["durum"] == bildirimler.DURUM_TESLIM_EDILDI]
iptal_gorev  = [g for g in tum_gorevler if g["durum"] == bildirimler.DURUM_IPTAL]

gecmis = auth.optimizasyon_gecmisi(USERNAME, limit=10)

# ── Ust seviye metrikler ────────────────────────────────────────────────────
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Toplam Kurye",       len(kuryeler))
c2.metric("Aktif Kurye",        aktif_kurye_say)
c3.metric("Açık Görev",         len(acik_gorev))
c4.metric("Tamamlandı",         len(teslim_gorev))
c5.metric("Optimizasyon",       len(gecmis))

# ── Kuryeler ozet kartlari ──────────────────────────────────────────────────
panel_open("🛵 Kuryeler — Aktif Durum")
if not kuryeler:
    st.info(
        "Henüz kurye profili yok. **Kurye Profilleri** sayfasından ilk "
        "kuryenizi ekleyebilirsiniz."
    )
else:
    for k in kuryeler:
        durum_renk = "#16a34a" if k["aktif"] else "#94a3b8"
        durum_yazi = "AKTİF" if k["aktif"] else "PASİF"
        arac_etiket = str(k["arac_tipi"]).replace("_", " ")

        # Bu kuryeye ait acik gorev sayisi (courier_id ile)
        kurye_acik = [g for g in acik_gorev   if g.get("courier_id") == k["id"]]
        kurye_done = [g for g in teslim_gorev if g.get("courier_id") == k["id"]]
        kurye_user = auth.courier_user_username(k["id"])
        hesap_etiket = (
            f"🔑 {kurye_user}" if kurye_user
            else "<span style='color:#94a3b8'>giriş hesabı yok</span>"
        )

        st.markdown(
            f"""<div style='border:1px solid #e5e7eb; border-radius:12px;
                            border-left:5px solid {durum_renk};
                            padding:12px 16px; margin-bottom:10px;
                            background:#ffffff;'>
                <div style='display:flex; align-items:center;
                            justify-content:space-between; flex-wrap:wrap; gap:8px;'>
                    <div style='font-weight:700; font-size:15px; color:#0f172a;'>
                        {k['ad']} <span style='font-size:11px; color:#64748b'>
                        · {hesap_etiket}</span>
                    </div>
                    <div style='font-size:11px; font-weight:700;
                                padding:3px 10px; border-radius:999px;
                                background:{durum_renk}1A; color:{durum_renk};'>
                        {durum_yazi}
                    </div>
                </div>
                <div style='font-size:13px; color:#475569; margin-top:6px;'>
                    {arac_etiket} &nbsp;·&nbsp;
                    kapasite <b>{k['kapasite_kg']:.0f} kg</b> &nbsp;·&nbsp;
                    hız ×<b>{k['hiz_carpani']:.2f}</b> &nbsp;·&nbsp;
                    📞 {k['iletisim'] or '—'}
                </div>
                <div style='font-size:12px; color:#0f766e; margin-top:6px;'>
                    📦 Açık görev: <b>{len(kurye_acik)}</b> &nbsp;·&nbsp;
                    ✅ Tamamlandı: <b>{len(kurye_done)}</b>
                </div>
            </div>""",
            unsafe_allow_html=True,
        )
panel_close()

# ── Acik gorevler tablosu ───────────────────────────────────────────────────
panel_open(f"📦 Açık Görevler ({len(acik_gorev)})")
if not acik_gorev:
    st.success(
        "🎉 Bekleyen açık görev yok. Yeni bir optimizasyon çalıştırınca "
        "kuryelere otomatik dağıtılır."
    )
else:
    import pandas as pd
    df = pd.DataFrame([
        {
            "Sıra":      g["sira"],
            "Kurye":     g["kurye_ad"],
            "Araç":      str(g["kurye_arac"]).replace("_", " "),
            "Nokta":     g["nokta_ad"],
            "Ağırlık":   f"{g['agirlik_kg']:.1f} kg",
            "Öncelik":   g["oncelik"],
            "Adres":     g["adres"] or "—",
            "Tahmini varış (dk)": (
                int(g["tahmini_varis_dk"])
                if g["tahmini_varis_dk"] is not None else None
            ),
            "Run":       g["run_id"],
        }
        for g in acik_gorev
    ])
    st.dataframe(df, use_container_width=True, hide_index=True)
panel_close()

# ── Son optimizasyon kosulari ───────────────────────────────────────────────
panel_open(f"🕘 Son Optimizasyonlar (en yeni {len(gecmis)})")
if not gecmis:
    st.info(
        "Henüz optimizasyon çalıştırılmadı. Ana sayfadan ilk koşunuzu başlatın."
    )
else:
    import pandas as pd
    df_g = pd.DataFrame([
        {
            "ID":              r["id"],
            "Tarih":           r["created_at"],
            "Algoritma":       r["algorithm"],
            "Kurye":           r["courier_count"],
            "Araç":            str(r["vehicle_type"] or "—").replace("_", " "),
            "Mesafe (km)":     round((r["total_distance_m"] or 0) / 1000, 2),
            "CO₂ (kg)":        round(r["total_co2_kg"] or 0, 2),
            "Teslimat":        r["delivered_count"],
            "Gecikme (dk)":    int(r["total_delay_min"] or 0),
            "İhlal":           r["time_violations"],
        }
        for r in gecmis
    ])
    st.dataframe(df_g, use_container_width=True, hide_index=True)
panel_close()

# ── Son bildirimler ─────────────────────────────────────────────────────────
panel_open("🔔 Son Bildirimler")
son_bild = bildirimler.bildirimleri_listele(USERNAME, limit=10)
if not son_bild:
    st.caption("Henüz bildirim yok.")
else:
    for b in son_bild:
        rozet = "🆕" if not b["okundu"] else "·"
        st.markdown(
            f"<div style='font-size:13px; color:#334155; padding:6px 0; "
            f"border-bottom:1px solid #f1f5f9'>"
            f"{rozet} <b>{b['baslik']}</b> "
            f"<span style='color:#94a3b8; font-size:11px'>"
            f"· {b['tip']} · {b['created_at']}</span><br/>"
            f"<span style='color:#64748b; font-size:12px'>{b['mesaj']}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
panel_close()
