"""Bildirim Merkezi — uygulama-ici bildirim paneli + kurye gorev listesi."""

import streamlit as st

st.set_page_config(
    page_title="Bildirimler · EcoCourier",
    page_icon="🔔",
    layout="wide",
)

# ── Auth guard ───────────────────────────────────────────────────────────────
if not st.session_state.get("logged_in"):
    st.warning("⚠️ Bu sayfayı görmek için giriş yapmalısınız.")
    st.page_link("app.py", label="🔑 Giriş sayfasına dön", icon="🏠")
    st.stop()

from data import auth, bildirimler
from ui import apply_global_styles, sidebar_branding, panel_open, panel_close
from env.delivery_env import dk_to_saat

apply_global_styles()
auth.init_db()  # tablo yoksa migration

USERNAME = st.session_state.username
ROL          = st.session_state.get("role", "admin")
COURIER_ID   = st.session_state.get("linked_courier_id")
ADMIN_UNAME  = st.session_state.get("admin_username") or USERNAME

# Kurye rolu icin gorev listesini sahip admin'in scope'undan, courier_id ile
# filtreli okuyacagiz. Bildirimler kurye user'a yazilanlardir (gorev_olustur
# ve gorev_durumu_guncelle her iki tarafa da yayinliyor).
KURYE_MODU = (ROL == "kurye" and COURIER_ID is not None)

# Bildirim tipi -> (ikon, renk, etiket)
TIP_GORUNUM = {
    bildirimler.TIP_OPTIMIZASYON_OK:  ("🚀", "#16a34a", "Optimizasyon"),
    bildirimler.TIP_YENI_GOREV:       ("📦", "#0ea5e9", "Yeni Görev"),
    bildirimler.TIP_ROTA_GUNCELLENDI: ("🔄", "#f97316", "Rota Güncellendi"),
    bildirimler.TIP_TESLIM_EDILDI:    ("✅", "#15803d", "Teslimat"),
    bildirimler.TIP_GOREV_IPTAL:      ("❌", "#ef4444", "İptal"),
    bildirimler.TIP_UYARI:            ("⚠️", "#facc15", "Uyarı"),
}

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### 🔔 Bildirim Merkezi")
    okunmamis = bildirimler.okunmamis_sayisi(USERNAME)
    st.caption(f"Okunmamış: **{okunmamis}** kayıt")
    st.divider()
    if st.button("✅ Tümünü okundu işaretle", use_container_width=True):
        n = bildirimler.okundu_isaretle(USERNAME)
        st.success(f"{n} bildirim okundu olarak işaretlendi.")
        st.rerun()

# ── Baslik + filtreler ───────────────────────────────────────────────────────
st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>🔔 Bildirim Merkezi</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "Optimizasyon, görev atama ve teslimat olaylarınızı buradan takip edin.</p>",
    unsafe_allow_html=True,
)
st.divider()

c1, c2 = st.columns([3, 1])
with c1:
    sekmeler = st.radio(
        "Filtre",
        ["🔔 Okunmamış", "📋 Tüm bildirimler", "📦 Görev Listeleri"],
        horizontal=True,
        label_visibility="collapsed",
    )
with c2:
    st.caption(
        f"Aktif kanallar: **{len(bildirimler.bildirim_kanallari())}** "
        "(DB)"
    )

# ── Bildirim listesi ─────────────────────────────────────────────────────────
def _bildirim_karti(b: dict) -> None:
    ikon, renk, etiket = TIP_GORUNUM.get(b["tip"], ("ℹ️", "#64748b", b["tip"]))
    okundu_bg = "#ffffff" if not b["okundu"] else "#f8fafc"
    okundu_op = 1.0 if not b["okundu"] else 0.6
    extra = ""
    if b.get("kurye_ad"):
        extra += f" • 🛵 {b['kurye_ad']}"
    if b.get("run_id"):
        extra += f" • run #{b['run_id']}"
    st.markdown(
        f"""<div style='background:{okundu_bg}; border:1px solid #e5e7eb;
        border-left:5px solid {renk}; border-radius:10px;
        padding:12px 14px; margin-bottom:8px; opacity:{okundu_op}'>
            <div style='display:flex; justify-content:space-between;
                        align-items:center; flex-wrap:wrap; gap:8px'>
                <div style='font-weight:700; font-size:14px; color:#0f172a'>
                    {ikon} {b['baslik']}
                </div>
                <div style='font-size:11px; color:#64748b'>
                    <span style='background:{renk}1A; color:{renk};
                                 padding:2px 8px; border-radius:999px;
                                 font-weight:700'>{etiket}</span>
                    <span style='margin-left:8px'>{b['created_at']}</span>
                </div>
            </div>
            <div style='font-size:13px; color:#334155; margin-top:6px'>
                {b['mesaj']}
            </div>
            <div style='font-size:11px; color:#94a3b8; margin-top:4px'>
                {extra}
            </div>
        </div>""",
        unsafe_allow_html=True,
    )


if sekmeler == "🔔 Okunmamış":
    kayitlar = bildirimler.bildirimleri_listele(
        USERNAME, sadece_okunmamis=True, limit=200,
    )
    if not kayitlar:
        st.info("🎉 Tüm bildirimleri okudunuz.")
    else:
        st.caption(f"{len(kayitlar)} okunmamış bildirim")
        for b in kayitlar:
            _bildirim_karti(b)
        if st.button("✅ Bu listedekileri okundu işaretle"):
            bildirimler.okundu_isaretle(USERNAME, [b["id"] for b in kayitlar])
            st.rerun()

elif sekmeler == "📋 Tüm bildirimler":
    kayitlar = bildirimler.bildirimleri_listele(USERNAME, limit=200)
    if not kayitlar:
        st.info("Henüz hiçbir bildirim oluşmadı. Bir optimizasyon çalıştırın.")
    else:
        st.caption(f"Son {len(kayitlar)} bildirim (yeniden eskiye)")
        for b in kayitlar:
            _bildirim_karti(b)

else:  # Görev Listeleri
    if KURYE_MODU:
        # Kurye: sadece kendi gorevlerini (admin scope, courier_id filtreli)
        gorevler = bildirimler.gorevleri_listele(
            ADMIN_UNAME,
            courier_id=int(COURIER_ID),
            son_run_only=True,
        )
        if gorevler:
            st.caption(
                f"Son optimizasyon koşusunda size atanmış görevler — "
                f"toplam {len(gorevler)} stop."
            )
    else:
        # Admin: tum koşulardan ve tum kuryelerden secebilir
        gecmis = auth.optimizasyon_gecmisi(USERNAME, limit=20)
        if not gecmis:
            st.info("Henüz bir optimizasyon çalıştırmadınız.")
            st.stop()
        secenek_etiketleri = [
            f"#{r['id']} · {r['created_at']} · {r['algorithm']} "
            f"({r['courier_count']} kurye, {r['delivered_count']} teslimat)"
            for r in gecmis
        ]
        secim_idx = st.selectbox(
            "Optimizasyon koşusu",
            range(len(gecmis)),
            format_func=lambda i: secenek_etiketleri[i],
        )
        secili_run = gecmis[secim_idx]
        gorevler = bildirimler.gorevleri_listele(
            USERNAME, run_id=int(secili_run["id"]),
        )

    # ── Ortak render (admin + kurye) ─────────────────────────────────────
    if not gorevler:
        st.warning(
            "Bu koşu için kayıtlı görev bulunamadı. "
            "Yeni bir optimizasyon başlatınca otomatik oluşturulur."
        )
    else:
        # Kuryeye gore grupla
        kurye_grup: dict[int, list[dict]] = {}
        for g in gorevler:
            kurye_grup.setdefault(int(g["kurye_idx"]), []).append(g)

        for k_idx in sorted(kurye_grup.keys()):
                liste = kurye_grup[k_idx]
                kurye_ad = liste[0]["kurye_ad"]
                kurye_arac = liste[0]["kurye_arac"].replace("_", " ")
                tamamlandi = sum(
                    1 for g in liste if g["durum"] == bildirimler.DURUM_TESLIM_EDILDI
                )
                iptal = sum(
                    1 for g in liste if g["durum"] == bildirimler.DURUM_IPTAL
                )
                bekliyor = len(liste) - tamamlandi - iptal

                panel_open(f"🛵 {kurye_ad}  ·  {kurye_arac}  ·  "
                           f"{len(liste)} görev "
                           f"({tamamlandi} ✅ / {bekliyor} ⏳ / {iptal} ❌)")
                for g in liste:
                    if g["durum"] == bildirimler.DURUM_TESLIM_EDILDI:
                        durum_ikon, durum_renk = "✅", "#16a34a"
                    elif g["durum"] == bildirimler.DURUM_IPTAL:
                        durum_ikon, durum_renk = "❌", "#94a3b8"
                    else:
                        durum_ikon, durum_renk = "⏳", "#0ea5e9"

                    varis_str = (
                        dk_to_saat(g["tahmini_varis_dk"])
                        if g["tahmini_varis_dk"] is not None else "—"
                    )
                    koord = (
                        f"{g['lat']:.4f}, {g['lon']:.4f}"
                        if g["lat"] is not None and g["lon"] is not None else "—"
                    )
                    oncelik = g["oncelik"]
                    oncelik_renk = {
                        "acil":   "#ef4444",
                        "yüksek": "#f97316",
                        "normal": "#64748b",
                        "düşük":  "#94a3b8",
                    }.get(oncelik, "#64748b")

                    st.markdown(
                        f"""<div style='background:#ffffff; border:1px solid #e5e7eb;
                        border-left:4px solid {durum_renk}; border-radius:8px;
                        padding:10px 14px; margin-bottom:6px'>
                            <div style='display:flex; justify-content:space-between;
                                        align-items:center; flex-wrap:wrap; gap:6px'>
                                <div style='font-weight:600; color:#0f172a'>
                                    {durum_ikon} <b>#{g['sira']}</b> · {g['nokta_ad']}
                                </div>
                                <div style='font-size:11px; color:#64748b'>
                                    <span style='background:{oncelik_renk}1A;
                                                 color:{oncelik_renk};
                                                 padding:2px 8px; border-radius:999px;
                                                 font-weight:700'>{oncelik}</span>
                                    <span style='margin-left:8px'>{varis_str}</span>
                                </div>
                            </div>
                            <div style='font-size:12px; color:#475569; margin-top:4px'>
                                📦 {g['agirlik_kg']:.1f} kg
                                &nbsp;·&nbsp; 📍 {koord}
                                {(' &nbsp;·&nbsp; ' + g['adres']) if g['adres'] else ''}
                            </div>
                            <div style='font-size:11px; color:#0f766e; margin-top:4px'>
                                🎯 {g['gerekce'] or '—'}
                            </div>
                        </div>""",
                        unsafe_allow_html=True,
                    )

                    # Operasyonel hizli aksiyonlar (yalnız bekleyen görevler için)
                    if g["durum"] == bildirimler.DURUM_ATANDI:
                        # Kurye modunda gorev sahibi admin_uname, yetki kontrolu
                        # erisim_courier_id ile yapilir
                        sahip_user = ADMIN_UNAME if KURYE_MODU else USERNAME
                        erisim_cid = int(COURIER_ID) if KURYE_MODU else None
                        cc1, cc2, _ = st.columns([1, 1, 4])
                        with cc1:
                            if st.button(
                                "✅ Teslim",
                                key=f"task_done_{g['id']}",
                                use_container_width=True,
                            ):
                                if bildirimler.gorev_durumu_guncelle(
                                    sahip_user, int(g["id"]),
                                    bildirimler.DURUM_TESLIM_EDILDI,
                                    erisim_courier_id=erisim_cid,
                                ):
                                    st.rerun()
                                else:
                                    st.error("Görev güncellenemedi (yetki/durum).")
                        with cc2:
                            if st.button(
                                "❌ İptal",
                                key=f"task_cancel_{g['id']}",
                                use_container_width=True,
                            ):
                                if bildirimler.gorev_durumu_guncelle(
                                    sahip_user, int(g["id"]),
                                    bildirimler.DURUM_IPTAL,
                                    erisim_courier_id=erisim_cid,
                                ):
                                    st.rerun()
                                else:
                                    st.error("Görev güncellenemedi (yetki/durum).")
                panel_close()
