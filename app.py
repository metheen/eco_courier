"""EcoCourier — Multi-tenant SaaS akışı.

4 aşama:
    1. Login / Signup       (oturum yoksa)
    2. Onboarding           (depo seçilmediyse)
    3. Dashboard            (harita + optimizasyon)
    4. Logout               (sidebar)
"""

import os

import streamlit as st

# ─────────────────────────────────────────────────────────────────────────────
# st.set_page_config Streamlit'in HARD requirement'idir: ilk Streamlit cagrisi
# olmak zorunda. Bu yuzden import sirasi onemli ve burada birakilir.
# ─────────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="EcoCourier · RL Optimization",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Hafif/saf importlar — bu modullerin kuresel alanlari yan etkisizdir
# (sadece sabit + fonksiyon tanimlari, ag istegi/IO yok).
from ui import apply_global_styles, sidebar_branding, COLORS
from data import auth

ARAC_SECENEKLERI = {
    "🚴 Bisiklet":      ("bisiklet",      0.00),
    "🛵 Elektrikli":    ("elektrikli",    0.05),
    "🏍 Motosiklet":    ("motorsiklet",   0.12),
    "🚗 Dizel Araç":    ("dizel_arac",    0.21),
    "🚙 Benzinli Araç": ("benzinli_arac", 0.24),
}
ARAC_ETIKETLERI = {v[0]: k for k, v in ARAC_SECENEKLERI.items()}


# ─────────────────────────────────────────────────────────────────────────────
# Lazy bootstrap: ag/IO islemleri MODUL IMPORT'unda DEGIL, ilk render'da
# calistirilir. @st.cache_resource sayesinde tum oturum boyunca sadece BIR KEZ
# calisir — DB lock'una takilirsa app'in tamamini blokesi minimuma indirir.
# ─────────────────────────────────────────────────────────────────────────────

@st.cache_resource(show_spinner=False)
def _bootstrap_db() -> bool:
    """
    Veritabani semasini olusturur (CREATE TABLE IF NOT EXISTS).
    cache_resource sayesinde:
      - Streamlit her rerun'da tekrar calistirmaz
      - Birden cok sekme acsa bile tek bir initialization yeter
    Donus: True (cache anahtari icin doluluk sinyali).
    """
    auth.init_db()
    return True


def _bootstrap_once() -> None:
    """Her render basinda cagir — global stiller + lazy DB init."""
    apply_global_styles()
    _bootstrap_db()


# ── Session state init ───────────────────────────────────────────────────────
DEFAULTS = {
    "logged_in":   False,
    "username":    None,
    "depot_id":    None,
    "role":        None,        # 'admin' | 'kurye'
    "linked_courier_id": None,  # kurye rolu icin couriers.id
    "admin_username": None,     # kurye rolu icin: sahip admin'in usernamesi
    "noktalar":    [],          # eklenen teslimat noktaları
    "sonuc":       None,        # optimizasyon sonucu
    "next_id":     1,
    "son_tiklama": None,
    "auth_msg":    None,        # info/uyarı bandı
    "kurye_profilleri": [],
    "operasyon":   None,
}
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v


def _varsayilan_kurye_profili(idx: int, arac_tipi: str = "dizel_arac") -> dict:
    return {
        "ad": f"Kurye {idx + 1}",
        "arac_tipi": arac_tipi,
        "kapasite": 50.0,
        "hiz_carpani": 1.0,
    }


def _kurye_profillerini_senkronla(k_sayisi: int, varsayilan_arac: str) -> list[dict]:
    profiller = list(st.session_state.get("kurye_profilleri", []))
    while len(profiller) < k_sayisi:
        profiller.append(_varsayilan_kurye_profili(len(profiller), varsayilan_arac))
    profiller = profiller[:k_sayisi]

    for i, p in enumerate(profiller):
        p.setdefault("ad", f"Kurye {i + 1}")
        p.setdefault("arac_tipi", varsayilan_arac)
        p.setdefault("kapasite", 50.0)
        p.setdefault("hiz_carpani", 1.0)
    st.session_state.kurye_profilleri = profiller
    return profiller


def _profil_ozetleri(profiller: list[dict]) -> tuple[list[str], list[float], list[float]]:
    return (
        [p.get("arac_tipi", "dizel_arac") for p in profiller],
        [float(p.get("kapasite", 50.0)) for p in profiller],
        [float(p.get("hiz_carpani", 1.0)) for p in profiller],
    )


def _rota_bilgisini_profillerle_guncelle(
    bilgi: dict,
    rotalar: list[list[int]],
    matris,
    profiller: list[dict],
    arac_co2: dict,
) -> dict:
    """Rota bilgisindeki CO2/profil alanlarini kurye profillerine gore tamamlar."""
    bilgi = dict(bilgi)
    kurye_co2: list[float] = []
    arac_tipleri, kapasiteler, hizlar = _profil_ozetleri(profiller)
    for k, rota in enumerate(rotalar):
        tip = arac_tipleri[k] if k < len(arac_tipleri) else "dizel_arac"
        katsayi = float(arac_co2.get(tip, arac_co2.get("dizel_arac", 0.00021)))
        mesafe = 0.0
        for i in range(len(rota) - 1):
            mesafe += float(matris[rota[i], rota[i + 1]])
        kurye_co2.append(mesafe * katsayi)
    bilgi["kurye_co2_kg"] = kurye_co2
    bilgi["toplam_co2_kg"] = float(sum(kurye_co2))
    bilgi["toplam_co2"] = bilgi["toplam_co2_kg"]
    bilgi["kurye_arac_tipleri"] = arac_tipleri
    bilgi["kurye_kapasiteleri_kg"] = kapasiteler
    bilgi["kurye_hiz_carpanlari"] = hizlar
    return bilgi


def _operasyon_baslat(sonuc: dict) -> dict:
    return {
        "aktif": True,
        "teslim_edilen": [],
        "iptal": [],
        "kurye_konumlari": [0] * int(sonuc.get("k_sayisi", 0)),
        "rotalar": [list(r) for r in sonuc.get("rotalar", [])],
        "olaylar": [],
    }


# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  1. LOGIN / SIGNUP                                                        ║
# ╚═══════════════════════════════════════════════════════════════════════════╝

def render_auth_page() -> None:
    with st.sidebar:
        sidebar_branding()
        st.divider()
        st.caption("Giriş yapın veya yeni hesap oluşturun.")

    # Banner
    if st.session_state.auth_msg:
        tone, text = st.session_state.auth_msg
        getattr(st, tone)(text)
        st.session_state.auth_msg = None

    # Merkez kart
    st.markdown(
        "<div style='max-width:520px; margin:6vh auto 0 auto'>"
        "<h1 style='color:#16a34a; margin-bottom:4px'>🌿 EcoCourier</h1>"
        "<p style='color:#64748b; margin-top:0'>"
        "Sürdürülebilir kurye rota optimizasyonu için giriş yapın.</p>"
        "</div>",
        unsafe_allow_html=True,
    )

    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        tab_giris, tab_kayit = st.tabs(["🔑 Giriş Yap", "➕ Hesap Oluştur"])

        with tab_giris:
            with st.form("login_form", clear_on_submit=False):
                u = st.text_input("Kullanıcı Adı", key="login_user")
                p = st.text_input("Parola", type="password", key="login_pwd")
                ok = st.form_submit_button("🔑 Giriş Yap",
                                           type="primary",
                                           use_container_width=True)
            if ok:
                basarili, msg = auth.giris(u, p)
                if basarili:
                    uname = u.strip()
                    st.session_state.logged_in = True
                    st.session_state.username  = uname
                    st.session_state.depot_id  = auth.get_depot(uname)
                    # Rol ve kurye baglantisi (kurye rolu icin sahip adminin
                    # username'i depo onboarding'i atlatmaya yarar)
                    st.session_state.role = auth.get_role(uname)
                    st.session_state.linked_courier_id = auth.get_linked_courier(uname)
                    if st.session_state.role == auth.ROL_KURYE \
                            and st.session_state.linked_courier_id is not None:
                        st.session_state.admin_username = (
                            auth.courier_admin_username(st.session_state.linked_courier_id)
                        )
                    else:
                        st.session_state.admin_username = None
                    st.session_state.auth_msg  = ("success", f"Hoş geldin **{uname}**!")
                    st.rerun()
                else:
                    st.error(msg)

        with tab_kayit:
            with st.form("signup_form", clear_on_submit=False):
                u2 = st.text_input("Kullanıcı Adı (en az 3 karakter)",
                                   key="signup_user")
                p2 = st.text_input("Parola (en az 4 karakter)",
                                   type="password", key="signup_pwd")
                p3 = st.text_input("Parola (tekrar)",
                                   type="password", key="signup_pwd2")
                ok2 = st.form_submit_button("➕ Hesap Oluştur",
                                            type="primary",
                                            use_container_width=True)
            if ok2:
                if p2 != p3:
                    st.error("Parolalar eşleşmiyor.")
                else:
                    basarili, msg = auth.kayit(u2, p2)
                    if basarili:
                        st.session_state.auth_msg = ("success",
                            f"{msg} Sol sekmeden giriş yapabilirsiniz.")
                        st.rerun()
                    else:
                        st.error(msg)


# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  2. ONBOARDING (Depo Seçimi)                                              ║
# ╚═══════════════════════════════════════════════════════════════════════════╝

def render_onboarding_page() -> None:
    from data.koordinatlar import TUM_NOKTALAR

    with st.sidebar:
        sidebar_branding()
        st.divider()
        st.markdown(f"**👤 {st.session_state.username}**")
        st.caption("İlk Kurulum")
        if st.button("🚪 Çıkış", use_container_width=True):
            _logout()

    st.markdown(
        "<div style='max-width:680px; margin:5vh auto 0 auto'>"
        f"<h1 style='color:#16a34a; margin-bottom:4px'>"
        f"Hoş geldin, {st.session_state.username}! 👋</h1>"
        "<p style='color:#64748b; font-size:15px; margin-top:4px'>"
        "Lütfen filonuzun dağıtıma başlayacağı <b>Merkez Depo</b>'yu seçin. "
        "Bu, sistem tarafından kalıcı olarak hatırlanacak ve haritada "
        "varsayılan başlangıç noktanız olacaktır."
        "</p></div>",
        unsafe_allow_html=True,
    )

    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        st.markdown("<div style='height:30px'></div>", unsafe_allow_html=True)

        secenekler = {
            f"📍 {n['ad']}  ({n['lat']:.4f}, {n['lon']:.4f})": n["id"]
            for n in TUM_NOKTALAR
        }
        secim_etiket = st.selectbox(
            "Merkez Depo",
            options=list(secenekler.keys()),
            index=0,
            help="Filonuzun çıkış noktası — daha sonra değiştirilemez.",
        )
        secilen_id = secenekler[secim_etiket]

        st.info(
            f"**Seçim:** {secim_etiket.split('  ')[0]} (ID: {secilen_id})"
        )

        c1, c2 = st.columns([1, 1])
        with c1:
            if st.button("💾 Kaydet ve Devam Et",
                         type="primary", use_container_width=True):
                if auth.set_depot(st.session_state.username, secilen_id):
                    st.session_state.depot_id = secilen_id
                    st.session_state.noktalar = []   # önceki çalışmayı sıfırla
                    st.session_state.sonuc    = None
                    st.success("Depo kaydedildi! Yönlendiriliyorsunuz...")
                    st.rerun()
                else:
                    st.error("Kayıt başarısız. Tekrar deneyin.")
        with c2:
            if st.button("🚪 Çıkış Yap", use_container_width=True):
                _logout()


# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  Logout helper                                                            ║
# ╚═══════════════════════════════════════════════════════════════════════════╝

def _logout() -> None:
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    for k, v in DEFAULTS.items():
        st.session_state[k] = v
    st.rerun()


# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  3. DASHBOARD                                                             ║
# ╚═══════════════════════════════════════════════════════════════════════════╝

# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  3a. KURYE PANELI  (role == 'kurye')                                       ║
# ╚═══════════════════════════════════════════════════════════════════════════╝

def render_kurye_panel() -> None:
    """Kurye rolundeki kullanicinin gorev paneli.

    Adminin calistirdigi son optimizasyondan tasks tablosundaki KENDI courier_id'sine
    ait gorevleri okur. Harita uzerinde yalniz kendi rotasini cizer; teslim/iptal
    isaretleyebilir, kendi bildirimlerini gorur.
    """
    from data import bildirimler

    courier_id    = st.session_state.linked_courier_id
    admin_uname   = st.session_state.admin_username

    # ── Yetki on-kontrolu ──────────────────────────────────────────────────
    if courier_id is None or admin_uname is None:
        st.error(
            "🔒 Bu kurye hesabı bir profil ile eşleşmiyor. "
            "Lütfen sistem yöneticinizle iletişime geçin."
        )
        if st.button("🚪 Çıkış Yap", use_container_width=True):
            _logout()
        return

    kurye = auth.kurye_detayi(courier_id)
    if kurye is None:
        st.error("🔒 Profil bulunamadı. Hesap silinmiş olabilir.")
        if st.button("🚪 Çıkış Yap", use_container_width=True):
            _logout()
        return

    kurye_ad     = kurye["ad"]
    kurye_arac   = str(kurye["arac_tipi"]).replace("_", " ")
    kurye_kapasite = float(kurye["kapasite_kg"])

    # ── Sidebar ─────────────────────────────────────────────────────────────
    with st.sidebar:
        sidebar_branding()
        st.divider()
        st.markdown(
            f"""<div style='padding:8px 0'>
            <div style='font-size:11px; color:#64748b; font-weight:600;
                       letter-spacing:0.5px; text-transform:uppercase'>
                Giriş Yapan Kurye
            </div>
            <div style='font-size:14px; font-weight:700; color:#0f172a; margin:4px 0'>
                🛵 {kurye_ad}
            </div>
            <div style='font-size:11px; color:#64748b'>
                {kurye_arac} · kapasite {kurye_kapasite:.0f} kg
            </div>
            </div>""",
            unsafe_allow_html=True,
        )
        try:
            okunmamis_n = bildirimler.okunmamis_sayisi(st.session_state.username)
        except Exception:
            okunmamis_n = 0
        if okunmamis_n > 0:
            st.markdown(
                f"<div style='background:#fef3c7; border:1px solid #fcd34d; "
                f"border-radius:10px; padding:8px 12px; margin-bottom:8px; "
                f"font-size:13px; color:#78350f'>"
                f"🔔 <b>{okunmamis_n}</b> okunmamış bildirim"
                f"</div>",
                unsafe_allow_html=True,
            )
        st.divider()
        if st.button("🚪 Çıkış Yap", use_container_width=True):
            _logout()

    # ── Baslik ──────────────────────────────────────────────────────────────
    st.markdown(
        f"<h2 style='color:#16a34a; margin-bottom:0'>🛵 {kurye_ad} — Görev Paneli</h2>"
        f"<p style='color:#64748b; margin-top:4px'>"
        f"{kurye_arac} • kapasite {kurye_kapasite:.0f} kg • "
        f"hız ×{float(kurye['hiz_carpani']):.2f}</p>",
        unsafe_allow_html=True,
    )

    # ── Kendi gorev listesi (admin scope'undan, courier_id ile filtre) ─────
    gorevler = bildirimler.gorevleri_listele(
        admin_uname,
        courier_id=int(courier_id),
        son_run_only=True,
    )

    if not gorevler:
        st.info(
            "📭 Şu an size atanmış aktif görev yok. Yeni bir optimizasyon "
            "çalıştırıldığında görevleriniz buraya düşecek."
        )
        st.divider()
        st.markdown("### 🔔 Son Bildirimler")
        _render_kurye_bildirimler(st.session_state.username, limit=10)
        return

    # Ozet metrikler
    toplam = len(gorevler)
    teslim = sum(1 for g in gorevler if g["durum"] == bildirimler.DURUM_TESLIM_EDILDI)
    iptal  = sum(1 for g in gorevler if g["durum"] == bildirimler.DURUM_IPTAL)
    bekliyor = toplam - teslim - iptal

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Toplam Görev", toplam)
    c2.metric("Bekliyor",     bekliyor)
    c3.metric("Teslim Edildi", teslim)
    c4.metric("İptal",        iptal)

    st.divider()

    # ── Harita + Gorev listesi yan yana ─────────────────────────────────────
    col_harita, col_liste = st.columns([3, 2], gap="large")

    with col_harita:
        st.markdown("#### 🗺 Kendi Rotanız")
        try:
            import folium
            from streamlit_folium import st_folium

            # Merkezi: depo (varsa adminin depo_id'sinden) ya da gorevlerin ortalamasi
            from data.koordinatlar import TUM_NOKTALAR
            admin_depot_id = auth.get_depot(admin_uname)
            depo = next(
                (n for n in TUM_NOKTALAR if n["id"] == admin_depot_id),
                TUM_NOKTALAR[0],
            )
            lat_list = [g["lat"] for g in gorevler if g["lat"] is not None]
            lon_list = [g["lon"] for g in gorevler if g["lon"] is not None]
            if lat_list and lon_list:
                merkez_lat = sum(lat_list + [depo["lat"]]) / (len(lat_list) + 1)
                merkez_lon = sum(lon_list + [depo["lon"]]) / (len(lon_list) + 1)
            else:
                merkez_lat, merkez_lon = depo["lat"], depo["lon"]

            m = folium.Map(location=[merkez_lat, merkez_lon], zoom_start=13,
                           tiles=None, control_scale=True)
            folium.TileLayer("CartoDB positron", name="Açık").add_to(m)
            folium.TileLayer("OpenStreetMap", name="OSM").add_to(m)

            # Depo merkezi
            folium.Marker(
                [depo["lat"], depo["lon"]],
                popup=f"<b>🏭 {depo['ad']}</b>",
                tooltip=f"{depo['ad']} (Merkez Depo)",
                icon=folium.Icon(color="black", icon="home", prefix="fa"),
            ).add_to(m)

            # Gorev noktalari + rota cizgisi (sira sirasinda)
            koords = [[depo["lat"], depo["lon"]]]
            for g in gorevler:
                if g["lat"] is None or g["lon"] is None:
                    continue
                durum = g["durum"]
                if durum == bildirimler.DURUM_TESLIM_EDILDI:
                    renk_marker = "#16a34a"
                elif durum == bildirimler.DURUM_IPTAL:
                    renk_marker = "#94a3b8"
                else:
                    renk_marker = "#0ea5e9"
                etiket = (
                    f"#{g['sira']} · {g['nokta_ad']} "
                    f"({g['agirlik_kg']:.1f} kg, {g['oncelik']})"
                )
                folium.CircleMarker(
                    [g["lat"], g["lon"]],
                    radius=10, color=renk_marker,
                    fill=True, fill_color=renk_marker, fill_opacity=0.85,
                    popup=f"<b>{etiket}</b><br/>{g['gerekce']}",
                    tooltip=etiket,
                ).add_to(m)
                koords.append([g["lat"], g["lon"]])

            if len(koords) >= 2:
                koords.append([depo["lat"], depo["lon"]])  # depoya donus
                folium.PolyLine(
                    koords, color="#16a34a", weight=4, opacity=0.7,
                    tooltip=f"{kurye_ad} rotası",
                ).add_to(m)

            st_folium(m, key="kurye_map", height=520,
                      use_container_width=True,
                      returned_objects=[])
        except ImportError:
            st.warning("Harita kütüphanesi (streamlit-folium) yüklü değil.")

    with col_liste:
        st.markdown("#### 📋 Görev Sırası")
        from env.delivery_env import dk_to_saat

        for g in gorevler:
            durum = g["durum"]
            if durum == bildirimler.DURUM_TESLIM_EDILDI:
                durum_ikon, durum_renk = "✅", "#16a34a"
            elif durum == bildirimler.DURUM_IPTAL:
                durum_ikon, durum_renk = "❌", "#94a3b8"
            else:
                durum_ikon, durum_renk = "⏳", "#0ea5e9"

            varis_str = (
                dk_to_saat(g["tahmini_varis_dk"])
                if g["tahmini_varis_dk"] is not None else "—"
            )
            oncelik = g["oncelik"]
            oncelik_renk = {
                "acil":   "#ef4444",
                "yüksek": "#f97316",
                "normal": "#64748b",
                "düşük":  "#94a3b8",
            }.get(oncelik, "#64748b")
            koord_str = (
                f"{g['lat']:.4f}, {g['lon']:.4f}"
                if g["lat"] is not None and g["lon"] is not None else "—"
            )

            st.markdown(
                f"""<div style='background:#ffffff; border:1px solid #e5e7eb;
                border-left:5px solid {durum_renk}; border-radius:10px;
                padding:12px 14px; margin-bottom:8px'>
                    <div style='display:flex; justify-content:space-between;
                                align-items:center; flex-wrap:wrap; gap:6px'>
                        <div style='font-weight:700; font-size:14px; color:#0f172a'>
                            {durum_ikon} #{g['sira']} · {g['nokta_ad']}
                        </div>
                        <div style='font-size:11px; color:#64748b'>
                            <span style='background:{oncelik_renk}1A;
                                         color:{oncelik_renk};
                                         padding:2px 8px; border-radius:999px;
                                         font-weight:700'>{oncelik}</span>
                            <span style='margin-left:8px'>🕒 {varis_str}</span>
                        </div>
                    </div>
                    <div style='font-size:12px; color:#475569; margin-top:6px'>
                        📦 <b>{g['agirlik_kg']:.1f} kg</b>
                        &nbsp;·&nbsp; 📍 {koord_str}
                        {(' &nbsp;·&nbsp; ' + g['adres']) if g['adres'] else ''}
                    </div>
                    <div style='font-size:11px; color:#0f766e; margin-top:4px'>
                        🎯 {g['gerekce'] or 'Atama gerekçesi —'}
                    </div>
                </div>""",
                unsafe_allow_html=True,
            )

            if durum == bildirimler.DURUM_ATANDI:
                bc1, bc2 = st.columns(2)
                with bc1:
                    if st.button("✅ Teslim Edildi",
                                 key=f"kp_done_{g['id']}",
                                 use_container_width=True):
                        if bildirimler.gorev_durumu_guncelle(
                            admin_uname, int(g["id"]),
                            bildirimler.DURUM_TESLIM_EDILDI,
                            erisim_courier_id=int(courier_id),
                        ):
                            st.rerun()
                        else:
                            st.error("Görev güncellenemedi (yetki/durum sorunu).")
                with bc2:
                    if st.button("❌ İptal",
                                 key=f"kp_cancel_{g['id']}",
                                 use_container_width=True):
                        if bildirimler.gorev_durumu_guncelle(
                            admin_uname, int(g["id"]),
                            bildirimler.DURUM_IPTAL,
                            erisim_courier_id=int(courier_id),
                        ):
                            st.rerun()
                        else:
                            st.error("Görev güncellenemedi (yetki/durum sorunu).")

    st.divider()
    st.markdown("### 🔔 Son Bildirimler")
    _render_kurye_bildirimler(st.session_state.username, limit=8)


def _render_kurye_bildirimler(kurye_username: str, limit: int = 10) -> None:
    """Kurye user'inin kendi okunmamis/son bildirimlerini ozet liste olarak gosterir."""
    from data import bildirimler

    kayitlar = bildirimler.bildirimleri_listele(kurye_username, limit=limit)
    if not kayitlar:
        st.caption("Henüz size özel bildirim yok.")
        return
    for b in kayitlar:
        rozet = "🆕" if not b["okundu"] else "·"
        st.markdown(
            f"<div style='font-size:13px; color:#334155; padding:4px 0; "
            f"border-bottom:1px solid #f1f5f9'>"
            f"{rozet} <b>{b['baslik']}</b> "
            f"<span style='color:#94a3b8; font-size:11px'>"
            f"{b['created_at']}</span><br/>"
            f"<span style='color:#64748b; font-size:12px'>{b['mesaj']}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
    if st.button("🔔 Bildirim Merkezini Aç",
                 use_container_width=True,
                 key="kurye_btn_bildirim_panel"):
        st.switch_page("pages/7_Bildirimler.py")


def render_dashboard() -> None:
    from data.koordinatlar import TUM_NOKTALAR

    # Kullanıcının seçtiği depo bilgisi
    depot_id = st.session_state.depot_id
    depo_noktasi = next((n for n in TUM_NOKTALAR if n["id"] == depot_id), TUM_NOKTALAR[0])
    DEPO_LAT = depo_noktasi["lat"]
    DEPO_LON = depo_noktasi["lon"]
    DEPO_AD  = depo_noktasi["ad"]

    # Sıralı liste (kullanıcının depo'su 0. indeks)
    SIRALI_NOKTALAR = auth.noktalari_depoya_gore_sirala(TUM_NOKTALAR, depot_id)

    RENKLER = [COLORS["courier_1"], COLORS["courier_2"], COLORS["courier_3"],
               COLORS["courier_4"], COLORS["courier_5"]]
    # ── Sidebar ─────────────────────────────────────────────────────────────
    with st.sidebar:
        sidebar_branding()
        st.divider()

        # Okunmamis bildirim badge'i — Bildirimler sayfasina hizli erisim
        try:
            from data import bildirimler as _bd
            okunmamis_n = _bd.okunmamis_sayisi(st.session_state.username)
        except Exception:
            okunmamis_n = 0
        if okunmamis_n > 0:
            st.markdown(
                f"<div style='background:#fef3c7; border:1px solid #fcd34d; "
                f"border-radius:10px; padding:8px 12px; margin-bottom:8px; "
                f"font-size:13px; color:#78350f'>"
                f"🔔 <b>{okunmamis_n}</b> okunmamış bildirim"
                f"</div>",
                unsafe_allow_html=True,
            )
        st.page_link(
            "pages/7_Bildirimler.py",
            label=f"🔔 Bildirim Merkezi ({okunmamis_n})",
            icon=None,
        )
        st.divider()

        st.markdown("### 🧮 Algoritma Seçimi")
        algoritma = st.radio(
            "Optimizasyon yöntemi",
            options=[
                "Multi-Agent Q-Learning",
                "Karınca Kolonisi (ACO)",
                "Greedy Baseline",
                "OR-Tools VRPTW",
            ],
            index=0,
            help=(
                "Q-Learning: Eğitilmiş çoklu-ajan pekiştirmeli öğrenme.\n"
                "ACO: Karınca Kolonisi meta-sezgiseli (kıyas için).\n"
                "Greedy: Nearest-neighbor + iş yükü dengeli klasik baseline.\n"
                "OR-Tools: Endüstri referanslı VRPTW çözücü (ortools paketi gerekir)."
            ),
            label_visibility="collapsed",
        )

        st.markdown("### 🎯 Parametreler")

        # ── DB profillerini kullanma kipi ─────────────────────────────────
        # Kullanicinin Kurye Profilleri sayfasinda tanimladigi 'aktif'
        # kuryeler varsa, varsayilan olarak onlari kullaniriz. Boylece
        # kurye sayisi/araclar/kapasite manuel girilmek zorunda kalmaz.
        # Maks. 5 ile sinirliyoruz cunku RENKLER listesi 5 elemanli ve
        # mevcut UI 5 kuryeye gore kurulu.
        MAX_KURYE = 5
        db_aktif_kuryeler = auth.kuryeleri_listele(
            st.session_state.username, sadece_aktif=True,
        )
        db_aktif_kuryeler = db_aktif_kuryeler[:MAX_KURYE]
        db_kullan = st.toggle(
            "DB profillerini kullan",
            value=bool(db_aktif_kuryeler),
            disabled=not db_aktif_kuryeler,
            help=(
                "Açıkken Kurye Profilleri sayfasındaki **aktif** kuryeler "
                "otomatik kullanılır (sayı ve özellikler manuel girilmez)."
                if db_aktif_kuryeler else
                "Önce Kurye Profilleri sayfasından en az bir aktif kurye "
                "ekleyin."
            ),
        )
        if not db_aktif_kuryeler:
            st.caption(
                "ℹ️ Kayıtlı aktif kurye yok — manuel profil kullanılıyor. "
                "Yan menüden **Kurye Profilleri** sayfasına geçebilirsiniz."
            )

        if db_kullan and db_aktif_kuryeler:
            # DB profillerini dashboard'un bekledigi sozluk yapisina cevir
            profiller = [
                {
                    "ad":          k["ad"],
                    "arac_tipi":   k["arac_tipi"],
                    "kapasite":    float(k["kapasite_kg"]),
                    "hiz_carpani": float(k["hiz_carpani"]),
                }
                for k in db_aktif_kuryeler
            ]
            k_sayisi = len(profiller)
            # Varsayilan arac tipini en cok kullanilan tipten al (raporlama icin)
            from collections import Counter
            arac_tipi = Counter(p["arac_tipi"] for p in profiller).most_common(1)[0][0]
            arac_etiket = ARAC_ETIKETLERI.get(arac_tipi, "🚗 Dizel Araç")
            co2_km = ARAC_SECENEKLERI[arac_etiket][1]
            st.session_state.kurye_profilleri = profiller

            st.info(
                f"👥 **{k_sayisi}** aktif kurye DB'den yüklendi. "
                "Profiller değiştirmek için **Kurye Profilleri** sayfasını kullanın."
            )
            with st.expander("👀 Aktif kuryeler (salt okunur)", expanded=False):
                for i, p in enumerate(profiller, 1):
                    arac_lbl = ARAC_ETIKETLERI.get(p["arac_tipi"], p["arac_tipi"])
                    st.markdown(
                        f"**{i}. {p['ad']}** — {arac_lbl} · "
                        f"{p['kapasite']:.0f} kg · ×{p['hiz_carpani']:.2f}"
                    )
        else:
            k_sayisi = st.number_input(
                "Kurye Sayısı", 1, MAX_KURYE, 3, 1,
                help="Görev dağıtılacak kurye sayısı",
            )
            arac_etiket = st.selectbox(
                "Varsayılan Araç Tipi", list(ARAC_SECENEKLERI.keys()), index=3,
                help="Yeni kurye profilleri için varsayılan araç tipi.",
            )
            arac_tipi, co2_km = ARAC_SECENEKLERI[arac_etiket]

            profiller = _kurye_profillerini_senkronla(int(k_sayisi), arac_tipi)
            with st.expander("🚴 Kurye Profilleri", expanded=False):
                for k in range(int(k_sayisi)):
                    p = profiller[k]
                    st.markdown(f"**{k + 1}. Kurye**")
                    p["ad"] = st.text_input(
                        "Ad", value=p.get("ad", f"Kurye {k + 1}"),
                        key=f"kurye_ad_{k}",
                    )
                    mevcut_tip = p.get("arac_tipi", arac_tipi)
                    mevcut_etiket = ARAC_ETIKETLERI.get(mevcut_tip, arac_etiket)
                    p_etiket = st.selectbox(
                        "Araç", list(ARAC_SECENEKLERI.keys()),
                        index=list(ARAC_SECENEKLERI.keys()).index(mevcut_etiket),
                        key=f"kurye_arac_{k}",
                    )
                    p["arac_tipi"] = ARAC_SECENEKLERI[p_etiket][0]
                    c_kap, c_hiz = st.columns(2)
                    with c_kap:
                        p["kapasite"] = st.number_input(
                            "Kapasite (kg)",
                            min_value=1.0, max_value=150.0,
                            value=float(p.get("kapasite", 50.0)),
                            step=1.0, key=f"kurye_kapasite_{k}",
                        )
                    with c_hiz:
                        p["hiz_carpani"] = st.number_input(
                            "Hız çarpanı",
                            min_value=0.25, max_value=3.0,
                            value=float(p.get("hiz_carpani", 1.0)),
                            step=0.05, key=f"kurye_hiz_{k}",
                        )
                    st.caption(
                        f"CO₂: {ARAC_SECENEKLERI[p_etiket][1]:.2f} kg/km · "
                        f"Kapasite: {float(p['kapasite']):.0f} kg"
                    )
                    if k < int(k_sayisi) - 1:
                        st.divider()
                st.session_state.kurye_profilleri = profiller

        ort_co2 = sum(
            ARAC_SECENEKLERI[ARAC_ETIKETLERI[p["arac_tipi"]]][1]
            for p in profiller
        ) / max(len(profiller), 1)
        st.caption(f"Profil ortalama CO₂ katsayısı: **{ort_co2:.2f} kg/km**")

        st.divider()
        optimize_btn = st.button(
            "⚡ OPTİMİZE ET",
            type="primary", use_container_width=True,
            disabled=len(st.session_state.noktalar) < k_sayisi,
            help=(f"En az {k_sayisi} teslimat noktası ekleyin"
                  if len(st.session_state.noktalar) < k_sayisi
                  else "Rotaları hesapla"),
        )

        st.divider()
        st.markdown("### 📦 Sipariş Yönetimi")
        c1, c2 = st.columns(2)
        if c1.button("Örnek Yükle", use_container_width=True):
            # Kullanıcının deposu hariç tüm noktalar teslimat olur.
            # VRPTW: koordinatlar.py'deki ready_time/due_time alanlari kopyalanir.
            # Oncelik: koordinatlar.py'de ozellikle tanimli degilse "normal" atanir.
            st.session_state.noktalar = [
                {
                    "ad":         n["ad"],
                    "lat":        n["lat"],
                    "lon":        n["lon"],
                    "agirlik":    n.get("agirlik", 2.0),
                    "ready_time": n.get("ready_time", 540),    # 09:00 default
                    "due_time":   n.get("due_time",   1080),   # 18:00 default
                    "oncelik":    n.get("oncelik", "normal"),
                }
                for n in SIRALI_NOKTALAR[1:]
            ]
            st.session_state.next_id = len(st.session_state.noktalar) + 1
            st.session_state.sonuc = None
            st.rerun()
        if c2.button("🗑 Tümünü Sil", use_container_width=True):
            st.session_state.noktalar = []
            st.session_state.sonuc = None
            st.session_state.next_id = 1
            st.rerun()
        st.caption(f"📍 {len(st.session_state.noktalar)} teslimat noktası")

        # Hesap bloğu en altta
        st.divider()
        st.markdown(
            f"""<div style='padding:8px 0'>
            <div style='font-size:11px; color:#64748b; font-weight:600;
                       letter-spacing:0.5px; text-transform:uppercase'>
                Giriş Yapan
            </div>
            <div style='font-size:14px; font-weight:700; color:#0f172a; margin:4px 0'>
                👤 {st.session_state.username}
            </div>
            <div style='font-size:11px; color:#64748b'>
                🏭 {DEPO_AD}
            </div>
            </div>""",
            unsafe_allow_html=True,
        )
        if st.button("🚪 Çıkış Yap", use_container_width=True):
            _logout()

    # ── Ana içerik ──────────────────────────────────────────────────────────
    st.markdown(
        "<h2 style='color:#16a34a; margin-bottom:0'>🌿 Kurye Rota Optimizasyonu</h2>"
        "<p style='color:#64748b; margin-top:4px'>"
        f"Depo: <b>{DEPO_AD}</b> &nbsp;·&nbsp; "
        "Haritaya tıklayarak teslimat noktası ekleyin, ardından "
        "<b>OPTİMİZE ET</b>'e basın.</p>",
        unsafe_allow_html=True,
    )

    col_harita, col_liste = st.columns([3, 1], gap="large")

    # ── Harita ──────────────────────────────────────────────────────────────
    with col_harita:
        try:
            import folium
            from streamlit_folium import st_folium

            merkez_lat = DEPO_LAT
            merkez_lon = DEPO_LON
            if st.session_state.noktalar:
                lats = [DEPO_LAT] + [n["lat"] for n in st.session_state.noktalar]
                lons = [DEPO_LON] + [n["lon"] for n in st.session_state.noktalar]
                merkez_lat = sum(lats) / len(lats)
                merkez_lon = sum(lons) / len(lons)

            # tiles=None + iki layer: CartoDB Positron (CDN destekli, OSM tile
            # sunucusunun rate-limit/erisim sorunlarindan etkilenmez) + OSM fallback.
            # Boylece tile cekilemeyince harita gri kalmaz; LayerControl ile manuel
            # gecis yapilabilir.
            m = folium.Map(location=[merkez_lat, merkez_lon], zoom_start=13,
                           tiles=None, control_scale=True)
            folium.TileLayer(
                "CartoDB positron",
                name="Açık (CartoDB)",
                control=True,
            ).add_to(m)
            folium.TileLayer(
                "OpenStreetMap",
                name="OpenStreetMap",
                control=True,
            ).add_to(m)
            folium.LayerControl(collapsed=True, position="topright").add_to(m)
            folium.Marker(
                [DEPO_LAT, DEPO_LON],
                popup=f"<b>🏭 {DEPO_AD}</b>",
                tooltip=f"{DEPO_AD} (Merkez Depo)",
                icon=folium.Icon(color="black", icon="home", prefix="fa"),
            ).add_to(m)

            sonuc = st.session_state.sonuc
            for i, n in enumerate(st.session_state.noktalar, 1):
                renk = "#16a34a"
                etiket = f"#{i} · {n['ad']}"
                if sonuc:
                    kurye_id = sonuc["nokta_kurye"].get(i)
                    if kurye_id is not None:
                        renk = RENKLER[kurye_id % len(RENKLER)]
                        etiket = f"#{i} · Kurye {kurye_id+1} · {n['ad']}"
                folium.CircleMarker(
                    [n["lat"], n["lon"]], radius=9, color=renk,
                    fill=True, fill_color=renk, fill_opacity=0.85,
                    popup=f"<b>{etiket}</b><br/>{n['agirlik']:.1f} kg",
                    tooltip=etiket,
                ).add_to(m)

            # Sonuç varsa rotaları çiz (gerçek sokak takibi)
            if sonuc:
                from data.rota import get_route_geometry
                for k, rota in enumerate(sonuc["rotalar"]):
                    renk = RENKLER[k % len(RENKLER)]
                    koords = []
                    for idx in rota:
                        if idx == 0:
                            koords.append([DEPO_LAT, DEPO_LON])
                        elif idx - 1 < len(st.session_state.noktalar):
                            nn = st.session_state.noktalar[idx - 1]
                            koords.append([nn["lat"], nn["lon"]])
                    if len(koords) < 2:
                        continue
                    try:
                        yol = get_route_geometry([(lat, lon) for lat, lon in koords])
                    except Exception:
                        yol = None
                    if yol:
                        folium.PolyLine(yol, color=renk, weight=5, opacity=0.8,
                                        tooltip=f"Kurye {k+1} (gerçek rota)").add_to(m)
                    else:
                        folium.PolyLine(koords, color=renk, weight=3, opacity=0.6,
                                        dash_array="6, 10",
                                        tooltip=f"Kurye {k+1} (yaklaşık)").add_to(m)

            # use_container_width=True: streamlit-folium 0.21+ destekler. width=None
            # bazi DOM senaryolarinda iframe'i 0px birakabildiginden bu daha
            # guvenilir — harita gri kalma durumunun yaygin sebeplerinden biri.
            result = st_folium(m, key="map", height=540,
                               use_container_width=True,
                               returned_objects=["last_clicked"])

            if result and result.get("last_clicked"):
                lat = result["last_clicked"]["lat"]
                lon = result["last_clicked"]["lng"]
                if st.session_state.son_tiklama != (lat, lon):
                    st.session_state.son_tiklama = (lat, lon)
                    yeni_id = st.session_state.next_id
                    st.session_state.noktalar.append({
                        "ad":         f"Teslimat {yeni_id}",
                        "lat":        round(lat, 6),
                        "lon":        round(lon, 6),
                        "agirlik":    2.0,
                        # Kullanici tikladiginda zaman penceresi bilinmedigi icin
                        # tum mesai gunu (09:00-18:00) acik tutulur → ceza yok.
                        "ready_time": 540,
                        "due_time":   1080,
                        "oncelik":    "normal",
                    })
                    st.session_state.next_id = yeni_id + 1
                    st.session_state.sonuc = None
                    st.rerun()

        except ImportError as e:
            st.error(f"❌ streamlit-folium eksik: `pip install streamlit-folium`\n\n{e}")

    # ── Eklenen noktalar listesi ────────────────────────────────────────────
    with col_liste:
        st.markdown("##### 📋 Eklenen Noktalar")
        if not st.session_state.noktalar:
            st.markdown(
                "<div style='background:#f8fafc; border:1px dashed #cbd5e1; "
                "border-radius:10px; padding:16px; text-align:center; color:#94a3b8; "
                "font-size:13px'>Henüz nokta yok.<br/>Haritaya tıklayarak ekleyin.</div>",
                unsafe_allow_html=True,
            )
        else:
            # Yardimcilar — dakika ↔ datetime.time
            from datetime import time as _t_dt
            from env.delivery_env import dk_to_saat as _dk_to_saat

            ONCELIK_SECENEK = ["düşük", "normal", "yüksek", "acil"]
            ONCELIK_ROZET   = {
                "düşük":  "🟢",
                "normal": "",       # default — gorsel gurultu yapmasin
                "yüksek": "🟡",
                "acil":   "🔴",
            }

            with st.container(height=510):
                for i, n in enumerate(st.session_state.noktalar, 1):
                    sonuc = st.session_state.sonuc
                    kurye_chip = ""
                    if sonuc and i in sonuc["nokta_kurye"]:
                        kk = sonuc["nokta_kurye"][i]
                        renk = RENKLER[kk % len(RENKLER)]
                        kurye_chip = (
                            f"<span style='background:{renk}22; color:{renk}; "
                            f"font-size:10px; font-weight:700; padding:2px 8px; "
                            f"border-radius:999px; margin-left:4px'>K{kk+1}</span>"
                        )

                    # Gorsel ozet: oncelik rozeti + isim + saat penceresi
                    oncelik   = n.get("oncelik", "normal")
                    rozet     = ONCELIK_ROZET.get(oncelik, "")
                    ready_dk  = int(n.get("ready_time", 540))
                    due_dk    = int(n.get("due_time",   1080))
                    pencere_s = f"{_dk_to_saat(ready_dk)}-{_dk_to_saat(due_dk)}"

                    c1_, c2_ = st.columns([5, 1])
                    with c1_:
                        st.markdown(
                            f"<div style='font-size:13px; padding:4px 0'>"
                            f"<b>#{i}</b> {rozet} {n['ad']} {kurye_chip}<br/>"
                            f"<span style='color:#94a3b8; font-size:11px'>"
                            f"{n['agirlik']:.1f} kg · ⏰ {pencere_s} · "
                            f"{n['lat']:.4f}, {n['lon']:.4f}"
                            f"</span></div>",
                            unsafe_allow_html=True,
                        )
                    with c2_:
                        if st.button("🗑", key=f"del_{i}", help="Sil"):
                            st.session_state.noktalar.pop(i - 1)
                            st.session_state.sonuc = None
                            st.rerun()

                    # ── Duzenleme formu (expander icinde) ───────────────────
                    with st.expander("✏️ Düzenle", expanded=False):
                        with st.form(f"edit_form_{i}", clear_on_submit=False):
                            yeni_ad = st.text_input(
                                "Ad", value=n["ad"], key=f"ad_{i}",
                            )
                            cA, cB = st.columns(2)
                            with cA:
                                yeni_ag = st.number_input(
                                    "Ağırlık (kg)",
                                    min_value=0.1, max_value=100.0,
                                    value=float(n.get("agirlik", 2.0)),
                                    step=0.5, key=f"ag_{i}",
                                )
                            with cB:
                                yeni_oncelik = st.selectbox(
                                    "Öncelik",
                                    ONCELIK_SECENEK,
                                    index=ONCELIK_SECENEK.index(oncelik),
                                    key=f"on_{i}",
                                )
                            cC, cD = st.columns(2)
                            with cC:
                                yeni_ready = st.time_input(
                                    "Ready (HH:MM)",
                                    value=_t_dt(ready_dk // 60, ready_dk % 60),
                                    step=300, key=f"rd_{i}",
                                )
                            with cD:
                                yeni_due = st.time_input(
                                    "Due (HH:MM)",
                                    value=_t_dt(due_dk // 60, due_dk % 60),
                                    step=300, key=f"dt_{i}",
                                )
                            kaydet = st.form_submit_button(
                                "💾 Güncelle", type="primary",
                                use_container_width=True,
                            )
                        if kaydet:
                            yeni_r = yeni_ready.hour * 60 + yeni_ready.minute
                            yeni_d = yeni_due.hour   * 60 + yeni_due.minute
                            if yeni_r >= yeni_d:
                                st.error("Ready < Due olmalı (pencere geçersiz).")
                            else:
                                n["ad"]         = (yeni_ad or "").strip() or n["ad"]
                                n["agirlik"]    = float(yeni_ag)
                                n["ready_time"] = yeni_r
                                n["due_time"]   = yeni_d
                                n["oncelik"]    = yeni_oncelik
                                st.session_state.sonuc = None   # eski opt. iptal
                                st.rerun()

    # ── Optimizasyon ────────────────────────────────────────────────────────
    if optimize_btn:
        _calistir_optimizasyon(
            int(k_sayisi), arac_tipi, co2_km,
            DEPO_LAT, DEPO_LON,
            algoritma=algoritma,
            kurye_profilleri=list(st.session_state.kurye_profilleri),
        )

    # ── Sonuç ekranı ────────────────────────────────────────────────────────
    if st.session_state.sonuc:
        _render_sonuc(RENKLER, DEPO_LAT, DEPO_LON)


# ── Optimizasyon ─────────────────────────────────────────────────────────────

def _calistir_optimizasyon(k_sayisi, arac_tipi, co2_km, DEPO_LAT, DEPO_LON,
                           algoritma: str = "Multi-Agent Q-Learning",
                           kurye_profilleri: list[dict] | None = None):
    """
    Iki algoritmayi da calistirir, birini ana sonuc olarak gosterir,
    digerini kiyaslama tablosuna ekler.
    """
    import time as _time

    noktalar = st.session_state.noktalar
    if len(noktalar) < k_sayisi:
        st.error(f"En az {k_sayisi} teslimat noktası gerekli.")
        return
    kurye_profilleri = (
        kurye_profilleri
        if kurye_profilleri is not None
        else _kurye_profillerini_senkronla(int(k_sayisi), arac_tipi)
    )
    kurye_profilleri = kurye_profilleri[:int(k_sayisi)]

    try:
        with st.spinner("🛰 Mesafe matrisi alınıyor..."):
            from data.mesafe import get_mesafe_ve_sure_matrisi
            from data.sustainability import co2_senaryolari
            from env.delivery_env import (
                KuryeEnv, ARAC_CO2, rotalar_zaman_analizi,
                VARSAYILAN_BASLANGIC_DK,
            )
            from agents.rl_agent import QLearningAgent
            from agents.aco_agent import ACOAgent
            from agents.ortools_agent import ORToolsAgent, ORTOOLS_AVAILABLE

            coords = [(DEPO_LAT, DEPO_LON)] + [
                (n["lat"], n["lon"]) for n in noktalar
            ]
            matris, sure = get_mesafe_ve_sure_matrisi(coords)
            agirliklar = [0.0] + [n["agirlik"] for n in noktalar]

            # VRPTW: zaman pencereleri listesi (uzunluk = n_nokta, depo dahil)
            zaman_pencereleri = [(540.0, 1080.0)] + [
                (float(n.get("ready_time", 540)),
                 float(n.get("due_time",   1080)))
                for n in noktalar
            ]
            # Oncelik: siparis basina (depo haric, uzunluk = n_siparis)
            # Eski sessionlardaki noktalar 'oncelik' alani icermiyorsa "normal"
            siparis_oncelikleri = [n.get("oncelik", "normal") for n in noktalar]
            kurye_arac_tipleri, kurye_kapasiteleri, kurye_hiz_carpanlari = (
                _profil_ozetleri(kurye_profilleri)
            )
            ortalama_kapasite = (
                sum(kurye_kapasiteleri) / max(len(kurye_kapasiteleri), 1)
            )
            ortalama_co2 = sum(
                ARAC_CO2.get(tip, ARAC_CO2.get(arac_tipi, 0.00021))
                for tip in kurye_arac_tipleri
            ) / max(len(kurye_arac_tipleri), 1)

            if algoritma.startswith("OR-Tools") and not ORTOOLS_AVAILABLE:
                st.error(
                    "OR-Tools VRPTW seçildi ama `ortools` paketi kurulu değil. "
                    "`pip install ortools` veya `pip install -r requirements.txt` "
                    "ile kurduktan sonra tekrar deneyin."
                )
                return

        # ── RL bolumu ────────────────────────────────────────────────────────
        env = KuryeEnv(
            mesafe_matrisi=matris, sure_matrisi=sure,
            kurye_sayisi=k_sayisi, w1=0.7, w2=0.3,
            arac_tipi=arac_tipi,
            siparis_agirliklari=agirliklar,
            kurye_kapasitesi=50.0,
            kurye_arac_tipleri=kurye_arac_tipleri,
            kurye_kapasiteleri=kurye_kapasiteleri,
            kurye_hiz_carpanlari=kurye_hiz_carpanlari,
            zaman_pencereleri=zaman_pencereleri,    # VRPTW
            siparis_oncelikleri=siparis_oncelikleri,  # ondelikli gec ceza
        )

        kullanici = st.session_state.username
        model_yolu = f"data/qlearning_model_{kullanici}.npz"

        ajan = None
        if os.path.exists(model_yolu):
            try:
                aday = QLearningAgent.load(model_yolu)
                if aday.n_kurye == env.n_kurye and aday.n_actions == env.n_siparis:
                    ajan = aday
                    ajan.epsilon = 0.0
            except Exception:
                ajan = None

        if ajan is None:
            ajan = QLearningAgent(n_states=65536,
                                  n_actions=env.n_siparis,
                                  n_kurye=env.n_kurye)
            auto_ep = min(800, max(200, env.n_siparis * 30))
            bar = st.progress(0, text=f"🧠 RL eğitiliyor — {auto_ep} episode...")
            for ep in range(1, auto_ep + 1):
                obs, _ = env.reset()
                while True:
                    mask = env.aksiyon_maskesi()
                    per_k = env.tum_kurye_maskeleri()
                    aks  = ajan.aksiyon_sec(obs, mask=mask, per_kurye_mask=per_k)
                    prev = obs
                    obs, r, term, trunc, _ = env.step(aks)
                    ajan.ogren(prev, aks, r, obs, term or trunc)
                    if term or trunc:
                        break
                if ep % max(1, auto_ep // 30) == 0:
                    bar.progress(ep / auto_ep,
                                 text=f"🧠 RL eğitiliyor — {ep}/{auto_ep}")
            bar.empty()
            ajan.save(model_yolu)

        # ── RL: rota cikarma (cikarim suresi olculur) ────────────────────────
        ajan.epsilon = 0.0
        obs, _ = env.reset()
        rl_rotalar = [[0] for _ in range(env.n_kurye)]
        rl_nokta_kurye: dict[int, int] = {}
        rl_bilgi: dict = {}

        rl_t0 = _time.perf_counter()
        while True:
            prev_kon = env.kurye_konumlari[:]
            mask = env.aksiyon_maskesi()
            per_k = env.tum_kurye_maskeleri()
            aks  = ajan.aksiyon_sec(obs, mask=mask, per_kurye_mask=per_k)
            obs, _, term, trunc, rl_bilgi = env.step(aks)
            for k in range(env.n_kurye):
                yeni = env.kurye_konumlari[k]
                if yeni != prev_kon[k] and yeni != 0:
                    rl_rotalar[k].append(yeni)
                    rl_nokta_kurye[yeni] = k
            if term or trunc:
                break
        for k in range(env.n_kurye):
            rl_rotalar[k].append(0)
        rl_sure = _time.perf_counter() - rl_t0
        rl_bilgi["cozum_suresi_s"] = rl_sure

        # ── ACO bolumu ───────────────────────────────────────────────────────
        with st.spinner("🐜 Karınca Kolonisi çalışıyor..."):
            aco = ACOAgent(
                mesafe_matrisi=matris,
                n_kurye=int(k_sayisi),
                siparis_agirliklari=[n["agirlik"] for n in noktalar],
                kurye_kapasitesi=ortalama_kapasite,
                co2_katsayisi=ortalama_co2,
                n_ants=25,
                n_iter=60,
                seed=42,
                # Per-kurye uygunluk + arac tercihi bias'i icin profil bilgisi
                kurye_kapasiteleri=kurye_kapasiteleri,
                kurye_arac_tipleri=kurye_arac_tipleri,
            )
            aco_rotalar, aco_bilgi = aco.coz()
            aco_bilgi = _rota_bilgisini_profillerle_guncelle(
                aco_bilgi, aco_rotalar, matris, kurye_profilleri, ARAC_CO2
            )

        aco_nokta_kurye: dict[int, int] = {}
        for k, rota in enumerate(aco_rotalar):
            for dugum in rota[1:-1]:
                if dugum > 0:
                    aco_nokta_kurye[dugum] = k

        # ── Greedy Baseline bolumu ───────────────────────────────────────────
        # Klasik nearest-neighbor + en-az-mesafeli kuryeye atama. Adil kiyas
        # icin TAZE bir env kullanilir (RL env'i bu noktada tuketilmis).
        from agents.baseline import greedy_coz

        with st.spinner("📐 Greedy Baseline çalışıyor..."):
            greedy_env = KuryeEnv(
                mesafe_matrisi=matris, sure_matrisi=sure,
                kurye_sayisi=k_sayisi, w1=0.7, w2=0.3,
                arac_tipi=arac_tipi,
                siparis_agirliklari=agirliklar,
                kurye_kapasitesi=50.0,
                kurye_arac_tipleri=kurye_arac_tipleri,
                kurye_kapasiteleri=kurye_kapasiteleri,
                kurye_hiz_carpanlari=kurye_hiz_carpanlari,
                zaman_pencereleri=zaman_pencereleri,
                siparis_oncelikleri=siparis_oncelikleri,
            )
            greedy_t0 = _time.perf_counter()
            greedy_rotalar, greedy_bilgi = greedy_coz(greedy_env)
            greedy_sure = _time.perf_counter() - greedy_t0
            greedy_bilgi["cozum_suresi_s"] = greedy_sure

        greedy_nokta_kurye: dict[int, int] = {}
        for k, rota in enumerate(greedy_rotalar):
            for dugum in rota[1:-1]:
                if dugum > 0:
                    greedy_nokta_kurye[dugum] = k

        # ── OR-Tools VRPTW bolumu (opsiyonel bagimlilik) ────────────────────
        ortools_rotalar = None
        ortools_bilgi = None
        ortools_nokta_kurye: dict[int, int] = {}
        if ORTOOLS_AVAILABLE:
            try:
                with st.spinner("🧭 OR-Tools VRPTW çalışıyor..."):
                    ort = ORToolsAgent(
                        mesafe_matrisi=matris,
                        sure_matrisi=sure,
                        n_kurye=int(k_sayisi),
                        siparis_agirliklari=[n["agirlik"] for n in noktalar],
                        kurye_kapasiteleri=kurye_kapasiteleri,
                        zaman_pencereleri=zaman_pencereleri,
                        co2_katsayisi=ortalama_co2,
                        time_limit_s=5,
                    )
                    ortools_rotalar, ortools_bilgi = ort.coz()
                    ortools_bilgi = _rota_bilgisini_profillerle_guncelle(
                        ortools_bilgi, ortools_rotalar, matris,
                        kurye_profilleri, ARAC_CO2
                    )
                for k, rota in enumerate(ortools_rotalar):
                    for dugum in rota[1:-1]:
                        if dugum > 0:
                            ortools_nokta_kurye[dugum] = k
            except Exception as ortools_hatasi:
                if algoritma.startswith("OR-Tools"):
                    st.error(f"OR-Tools çalıştırılamadı: {ortools_hatasi}")
                    return
                st.warning(
                    "OR-Tools karşılaştırması atlandı. "
                    f"Diğer algoritmalar çalışmaya devam ediyor. Detay: {ortools_hatasi}"
                )

        # ── VRPTW: algoritmalar icin post-hoc zaman penceresi analizi ───────
        # UI tek bir yerden tutarli sekilde varis saatlerini gosterir.
        rl_zaman = rotalar_zaman_analizi(
            rl_rotalar, sure_matrisi=sure, mesafe_matrisi=matris,
            zaman_pencereleri=zaman_pencereleri,
            baslangic_dk=VARSAYILAN_BASLANGIC_DK,
            kurye_hiz_carpanlari=kurye_hiz_carpanlari,
        )
        aco_zaman = rotalar_zaman_analizi(
            aco_rotalar, sure_matrisi=sure, mesafe_matrisi=matris,
            zaman_pencereleri=zaman_pencereleri,
            baslangic_dk=VARSAYILAN_BASLANGIC_DK,
            kurye_hiz_carpanlari=kurye_hiz_carpanlari,
        )
        greedy_zaman = rotalar_zaman_analizi(
            greedy_rotalar, sure_matrisi=sure, mesafe_matrisi=matris,
            zaman_pencereleri=zaman_pencereleri,
            baslangic_dk=VARSAYILAN_BASLANGIC_DK,
            kurye_hiz_carpanlari=kurye_hiz_carpanlari,
        )
        ortools_zaman = None
        if ortools_rotalar is not None:
            ortools_zaman = rotalar_zaman_analizi(
                ortools_rotalar, sure_matrisi=sure, mesafe_matrisi=matris,
                zaman_pencereleri=zaman_pencereleri,
                baslangic_dk=VARSAYILAN_BASLANGIC_DK,
                kurye_hiz_carpanlari=kurye_hiz_carpanlari,
            )

        # Tek yardimci: tek algoritma icin kiyas-satiri ureticisi
        # (mukerrer dict-literal'leri eliyor, app.py'yi sis'irmiyor)
        def _kiyas_satir(bilgi: dict, zaman: dict, sure_s: float) -> dict:
            return {
                "cozum_suresi_s":    float(sure_s),
                "toplam_mesafe_km":  bilgi["toplam_mesafe_m"] / 1000,
                "toplam_co2_kg":     bilgi["toplam_co2_kg"],
                "teslim_edilen":     bilgi["teslim_edilen"],
                "mesafe_std_km":     bilgi.get("mesafe_std_m", 0) / 1000,
                "toplam_gecikme_dk": zaman["toplam_gecikme_dk"],
                "zaman_ihlali":      zaman["zaman_ihlali_sayisi"],
            }

        karsilastirma = {
            "Multi-Agent Q-Learning": _kiyas_satir(rl_bilgi, rl_zaman, rl_sure),
            "Karınca Kolonisi (ACO)": _kiyas_satir(aco_bilgi, aco_zaman,
                                                  aco_bilgi["cozum_suresi_s"]),
            "Greedy Baseline":        _kiyas_satir(greedy_bilgi, greedy_zaman,
                                                  greedy_sure),
        }
        if ortools_bilgi is not None and ortools_zaman is not None:
            karsilastirma["OR-Tools VRPTW"] = _kiyas_satir(
                ortools_bilgi,
                ortools_zaman,
                ortools_bilgi["cozum_suresi_s"],
            )

        # ── Kullanicinin sectigi algoritma ana sonuc olarak gosterilir ───────
        if algoritma.startswith("Karınca"):
            secilen_rotalar     = aco_rotalar
            secilen_nokta_kurye = aco_nokta_kurye
            secilen_bilgi       = aco_bilgi
            secilen_zaman       = aco_zaman
        elif algoritma.startswith("Greedy"):
            secilen_rotalar     = greedy_rotalar
            secilen_nokta_kurye = greedy_nokta_kurye
            secilen_bilgi       = greedy_bilgi
            secilen_zaman       = greedy_zaman
        elif algoritma.startswith("OR-Tools"):
            secilen_rotalar     = ortools_rotalar
            secilen_nokta_kurye = ortools_nokta_kurye
            secilen_bilgi       = ortools_bilgi
            secilen_zaman       = ortools_zaman
        else:
            secilen_rotalar     = rl_rotalar
            secilen_nokta_kurye = rl_nokta_kurye
            secilen_bilgi       = rl_bilgi
            secilen_zaman       = rl_zaman

        # ── Paket-kurye atama gerekceleri (UI'da kisa rationale satiri) ─────
        from env.atama import (
            atama_gerekceleri_hesapla, kurye_ozet_gerekceleri,
            uygunsuz_paketler,
        )
        gerekceler = atama_gerekceleri_hesapla(
            secilen_rotalar, noktalar, kurye_profilleri,
        )
        kurye_ozetleri = kurye_ozet_gerekceleri(
            gerekceler, int(k_sayisi), kurye_profilleri,
        )
        # Hicbir kuryeye sigmayan paketler varsa UI sinyal verir
        sigmayanlar = uygunsuz_paketler(noktalar, kurye_profilleri)
        if sigmayanlar:
            uyari = ", ".join(
                f"{p['ad']} ({p['agirlik_kg']:.1f} kg)" for p in sigmayanlar
            )
            st.warning(
                "⚠️ Şu paketler hiçbir kuryenin kapasitesine sığmıyor ve "
                f"teslimat planına dahil EDİLMEDİ: {uyari}. "
                "Daha yüksek kapasiteli bir kurye profili tanımlayın."
            )

        sonuc_kaydi = {
            "rotalar":       secilen_rotalar,
            "nokta_kurye":   secilen_nokta_kurye,
            "rl_bilgi":      secilen_bilgi,      # eski anahtar adi korunur
            "zaman_analizi": secilen_zaman,      # VRPTW post-hoc analiz
            "arac_tipi":     arac_tipi,
            "co2_km":        co2_km,
            "k_sayisi":      k_sayisi,
            "kurye_profilleri": [dict(p) for p in kurye_profilleri],
            "algoritma":     algoritma,
            "karsilastirma": karsilastirma,
            "co2_senaryolari": co2_senaryolari(
                secilen_bilgi["toplam_mesafe_m"],
                secilen_bilgi["toplam_co2_kg"],
            ),
            "atama_gerekceleri": gerekceler,
            "kurye_atama_ozetleri": kurye_ozetleri,
            "uygunsuz_paketler":   sigmayanlar,
        }
        try:
            sonuc_kaydi["gecmis_id"] = auth.optimizasyon_kaydet(
                st.session_state.username,
                sonuc_kaydi,
                noktalar,
            )
        except Exception as kayit_hatasi:
            st.warning(f"Geçmiş kaydı oluşturulamadı: {kayit_hatasi}")

        # ── Kurye gorev listesi olustur + bildirimleri yayinla ─────────────
        # Tasks tablosuna kalici yazilir; her kurye icin 'yeni_gorev', ek olarak
        # tek 'optimizasyon_tamamlandi' ozet bildirimi. UI Bildirimler sayfasinda
        # ve sidebar badge'inde gorunur.
        if sonuc_kaydi.get("gecmis_id"):
            try:
                from data import bildirimler
                bildirimler.gorevler_olustur(
                    username=st.session_state.username,
                    run_id=int(sonuc_kaydi["gecmis_id"]),
                    rotalar=secilen_rotalar,
                    noktalar=noktalar,
                    kurye_profilleri=kurye_profilleri,
                    zaman_analizi=secilen_zaman,
                    gerekceler=gerekceler,
                )
            except Exception as gorev_hatasi:
                st.warning(f"Görev/bildirim akışı yazılamadı: {gorev_hatasi}")

        st.session_state.sonuc = sonuc_kaydi
        st.rerun()

    except Exception:
        import traceback
        st.error("❌ Optimizasyon sırasında hata")
        st.code(traceback.format_exc())


def _rl_yeniden_optimize_et(DEPO_LAT: float, DEPO_LON: float) -> None:
    """Aktif operasyonun kalan siparislerini mevcut kurye konumlarından RL ile cozer."""
    import time as _time

    op = st.session_state.get("operasyon")
    sonuc = st.session_state.get("sonuc")
    noktalar = st.session_state.get("noktalar", [])
    if not op or not sonuc:
        st.warning("Önce bir optimizasyon sonucu ve aktif operasyon gerekli.")
        return

    teslim_edilen = set(int(x) for x in op.get("teslim_edilen", []))
    iptal = set(int(x) for x in op.get("iptal", []))
    tamam_maskesi = [
        (i in teslim_edilen or i in iptal)
        for i in range(1, len(noktalar) + 1)
    ]
    if all(tamam_maskesi):
        st.info("Yeniden optimize edilecek kalan sipariş yok.")
        return

    try:
        with st.spinner("🧠 Kalan siparişler RL ile yeniden optimize ediliyor..."):
            from data.mesafe import get_mesafe_ve_sure_matrisi
            from data.sustainability import co2_senaryolari
            from env.delivery_env import (
                KuryeEnv, rotalar_zaman_analizi, VARSAYILAN_BASLANGIC_DK,
            )
            from agents.rl_agent import QLearningAgent

            coords = [(DEPO_LAT, DEPO_LON)] + [(n["lat"], n["lon"]) for n in noktalar]
            matris, sure = get_mesafe_ve_sure_matrisi(coords)
            agirliklar = [0.0] + [n["agirlik"] for n in noktalar]
            zaman_pencereleri = [(540.0, 1080.0)] + [
                (float(n.get("ready_time", 540)), float(n.get("due_time", 1080)))
                for n in noktalar
            ]
            siparis_oncelikleri = [n.get("oncelik", "normal") for n in noktalar]
            profiller = sonuc.get("kurye_profilleri", st.session_state.kurye_profilleri)
            kurye_arac_tipleri, kurye_kapasiteleri, kurye_hiz_carpanlari = (
                _profil_ozetleri(profiller)
            )

            env = KuryeEnv(
                mesafe_matrisi=matris,
                sure_matrisi=sure,
                kurye_sayisi=int(sonuc["k_sayisi"]),
                w1=0.7,
                w2=0.3,
                arac_tipi=sonuc.get("arac_tipi", "dizel_arac"),
                siparis_agirliklari=agirliklar,
                kurye_kapasitesi=50.0,
                kurye_arac_tipleri=kurye_arac_tipleri,
                kurye_kapasiteleri=kurye_kapasiteleri,
                kurye_hiz_carpanlari=kurye_hiz_carpanlari,
                baslangic_konumlari=op.get("kurye_konumlari", [0] * int(sonuc["k_sayisi"])),
                baslangic_teslim_durumu=tamam_maskesi,
                zaman_pencereleri=zaman_pencereleri,
                siparis_oncelikleri=siparis_oncelikleri,
            )

            model_yolu = f"data/qlearning_model_{st.session_state.username}.npz"
            ajan = None
            if os.path.exists(model_yolu):
                try:
                    aday = QLearningAgent.load(model_yolu)
                    if aday.n_kurye == env.n_kurye and aday.n_actions == env.n_siparis:
                        ajan = aday
                        ajan.epsilon = 0.0
                except Exception:
                    ajan = None
            if ajan is None:
                ajan = QLearningAgent(
                    n_states=65536,
                    n_actions=env.n_siparis,
                    n_kurye=env.n_kurye,
                    epsilon_decay=0.995,
                )
                for _ in range(min(400, max(120, env.n_siparis * 20))):
                    obs, _ = env.reset()
                    while True:
                        mask = env.aksiyon_maskesi()
                        aks = ajan.aksiyon_sec(obs, mask=mask)
                        onceki = obs
                        obs, r, term, trunc, _ = env.step(aks)
                        ajan.ogren(onceki, aks, r, obs, term or trunc)
                        if term or trunc:
                            break

            ajan.epsilon = 0.0
            obs, _ = env.reset()
            yeni_rotalar = [[pos] for pos in env.kurye_konumlari]
            yeni_nokta_kurye: dict[int, int] = {}
            bilgi = {}
            t0 = _time.perf_counter()
            while True:
                onceki_konumlar = env.kurye_konumlari[:]
                mask = env.aksiyon_maskesi()
                aks = ajan.aksiyon_sec(obs, mask=mask)
                obs, _, term, trunc, bilgi = env.step(aks)
                for k in range(env.n_kurye):
                    yeni = env.kurye_konumlari[k]
                    if yeni != onceki_konumlar[k] and yeni != 0:
                        yeni_rotalar[k].append(yeni)
                        yeni_nokta_kurye[yeni] = k
                if term or trunc:
                    break
            for rota in yeni_rotalar:
                if rota[-1] != 0:
                    rota.append(0)
            bilgi["cozum_suresi_s"] = _time.perf_counter() - t0

            zaman = rotalar_zaman_analizi(
                yeni_rotalar,
                sure_matrisi=sure,
                mesafe_matrisi=matris,
                zaman_pencereleri=zaman_pencereleri,
                baslangic_dk=VARSAYILAN_BASLANGIC_DK,
                kurye_hiz_carpanlari=kurye_hiz_carpanlari,
            )

            sonuc["rotalar"] = yeni_rotalar
            sonuc["nokta_kurye"] = yeni_nokta_kurye
            sonuc["rl_bilgi"] = bilgi
            sonuc["zaman_analizi"] = zaman
            sonuc["algoritma"] = "RL Dinamik Yeniden Optimizasyon"
            sonuc["co2_senaryolari"] = co2_senaryolari(
                bilgi["toplam_mesafe_m"], bilgi["toplam_co2_kg"]
            )
            op["rotalar"] = [list(r) for r in yeni_rotalar]
            op["olaylar"].append({
                "tip": "rl_yeniden_optimizasyon",
                "teslim_edilen": sorted(teslim_edilen),
            })
            st.session_state.operasyon = op
            st.session_state.sonuc = sonuc

            # ── Tasks tablosunu yenile + 'rota_guncellendi' bildirimi yayinla ─
            try:
                from data import bildirimler
                from env.atama import atama_gerekceleri_hesapla
                gecmis_id = sonuc.get("gecmis_id")
                if gecmis_id:
                    yeni_gerekceler = atama_gerekceleri_hesapla(
                        yeni_rotalar, noktalar, profiller,
                    )
                    bildirimler.gorevler_olustur(
                        username=st.session_state.username,
                        run_id=int(gecmis_id),
                        rotalar=yeni_rotalar,
                        noktalar=noktalar,
                        kurye_profilleri=profiller,
                        zaman_analizi=zaman,
                        gerekceler=yeni_gerekceler,
                        bildirim_yayinla_mi=False,  # ozeti asagida ozel atiyoruz
                    )
                    bildirimler.rota_guncellendi_bildir(
                        username=st.session_state.username,
                        run_id=int(gecmis_id),
                        kurye_profilleri=profiller,
                    )
            except Exception:
                pass
        st.success("Kalan siparişler RL ile yeniden optimize edildi.")
        st.rerun()
    except Exception:
        import traceback
        st.error("RL yeniden optimizasyon sırasında hata oluştu.")
        st.code(traceback.format_exc())


def _render_sonuc(RENKLER, DEPO_LAT: float, DEPO_LON: float):
    from ui import metric_card
    from env.delivery_env import dk_to_saat

    sonuc = st.session_state.sonuc
    rb = sonuc["rl_bilgi"]
    za = sonuc.get("zaman_analizi")   # VRPTW analizi (algoritma-bagimsiz)
    mesafe_km_toplam = rb["toplam_mesafe_m"] / 1000
    co2_toplam = rb["toplam_co2_kg"]
    teslim = rb["teslim_edilen"]
    kalan = rb["kalan_siparis"]

    st.divider()
    secilen_algo = sonuc.get("algoritma", "Multi-Agent Q-Learning")
    st.markdown(
        f"### ✅ Optimizasyon Sonucu  "
        f"<span style='font-size:13px; background:#dcfce7; color:#166534; "
        f"padding:3px 10px; border-radius:999px; font-weight:600'>"
        f"{secilen_algo}</span>",
        unsafe_allow_html=True,
    )

    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        metric_card("TOPLAM MESAFE", f"{mesafe_km_toplam:.1f}", "km",
                    icon="🛣", footer=f"{sonuc['k_sayisi']} kurye için")
    with k2:
        metric_card("CO₂ EMİSYONU", f"{co2_toplam:.2f}", "kg",
                    icon="🌱",
                    footer="Kurye profillerine göre")
    with k3:
        metric_card("TESLİMAT", f"{teslim}", f"/ {teslim+kalan}", icon="📦",
                    footer="Tümü tamamlandı" if kalan == 0 else f"{kalan} tamamlanamadı",
                    footer_tone="primary" if kalan == 0 else "danger")
    with k4:
        sd = rb.get("mesafe_std_m", 0) / 1000
        metric_card("İŞ YÜKÜ FARKI", f"{sd:.1f}", "km", icon="⚖️",
                    footer="Düşük = daha adil", footer_tone="muted")

    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
    with st.expander("🛰 Canlı Operasyon · RL Yeniden Optimizasyon", expanded=False):
        op = st.session_state.get("operasyon")
        if not op or not op.get("aktif"):
            st.caption("Rota planı hazır. Operasyonu başlatınca teslimat ilerlemesini işaretleyebilirsiniz.")
            if st.button("Operasyonu Başlat", type="primary", use_container_width=True):
                st.session_state.operasyon = _operasyon_baslat(sonuc)
                st.rerun()
        else:
            teslim_edilen = set(int(x) for x in op.get("teslim_edilen", []))
            iptal = set(int(x) for x in op.get("iptal", []))
            toplam = len(st.session_state.noktalar)
            st.caption(
                f"Tamamlanan: {len(teslim_edilen)} / {toplam} · "
                "Kalan siparişler RL ile mevcut kurye konumlarından yeniden dağıtılır."
            )
            cols = st.columns(max(1, int(sonuc["k_sayisi"])))
            for k in range(int(sonuc["k_sayisi"])):
                rota = op.get("rotalar", sonuc.get("rotalar", []))[k]
                siradaki = next(
                    (dugum for dugum in rota if dugum > 0 and dugum not in teslim_edilen and dugum not in iptal),
                    None,
                )
                with cols[k]:
                    st.markdown(f"**Kurye {k + 1}**")
                    if siradaki is None:
                        st.caption("Kalan durak yok")
                    else:
                        ad = st.session_state.noktalar[siradaki - 1]["ad"]
                        st.caption(f"Sıradaki: #{siradaki} · {ad}")
                        if st.button("Teslim edildi", key=f"op_done_{k}", use_container_width=True):
                            teslim_edilen.add(int(siradaki))
                            op["teslim_edilen"] = sorted(teslim_edilen)
                            op["kurye_konumlari"][k] = int(siradaki)
                            op["olaylar"].append({
                                "tip": "teslim_edildi",
                                "kurye": k,
                                "dugum": int(siradaki),
                            })
                            st.session_state.operasyon = op
                            # ── Bildirim + task durumu guncelle ─────────────
                            try:
                                from data import bildirimler
                                gecmis_id = sonuc.get("gecmis_id")
                                if gecmis_id:
                                    # Bu kurye + bu nokta_idx icin gorevi bul
                                    gorevler_eslesen = bildirimler.gorevleri_listele(
                                        st.session_state.username,
                                        run_id=int(gecmis_id),
                                        kurye_idx=k,
                                    )
                                    eslesen_id = next(
                                        (g["id"] for g in gorevler_eslesen
                                         if g["nokta_idx"] == int(siradaki)),
                                        None,
                                    )
                                    if eslesen_id is not None:
                                        bildirimler.gorev_durumu_guncelle(
                                            st.session_state.username,
                                            int(eslesen_id),
                                            bildirimler.DURUM_TESLIM_EDILDI,
                                        )
                            except Exception:
                                # Bildirim hatasi operasyonu engelle*mesin
                                pass
                            st.rerun()

            c_op1, c_op2 = st.columns(2)
            with c_op1:
                if st.button("🧠 Kalanları RL ile Yeniden Optimize Et", type="primary",
                             use_container_width=True):
                    _rl_yeniden_optimize_et(DEPO_LAT, DEPO_LON)
            with c_op2:
                if st.button("Operasyonu Sıfırla", use_container_width=True):
                    st.session_state.operasyon = None
                    st.rerun()

    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
    col_d1, col_d2 = st.columns([1, 1], gap="large")

    with col_d1:
        st.markdown("#### 🚴 Kurye Bazında Dağılım")
        atama_ozetleri = sonuc.get("kurye_atama_ozetleri", [])
        gerekceler_full = sonuc.get("atama_gerekceleri", [])
        for k in range(sonuc["k_sayisi"]):
            renk = RENKLER[k % len(RENKLER)]
            rota = sonuc["rotalar"][k]
            n_teslim = max(0, len(rota) - 2)
            mesafe_k = rb["kurye_mesafeleri_m"][k] / 1000
            co2_liste = rb.get("kurye_co2_kg", [])
            co2_k = co2_liste[k] if k < len(co2_liste) else mesafe_k * sonuc["co2_km"]
            yuk_k = rb["kurye_yukleri_kg"][k]
            profiller = sonuc.get("kurye_profilleri", [])
            profil = profiller[k] if k < len(profiller) else {}
            kurye_ad = profil.get("ad", f"Kurye {k + 1}")
            kurye_arac = str(profil.get("arac_tipi", "dizel_arac")).replace("_", " ")
            kurye_kapasite = float(profil.get("kapasite", 50.0))
            kurye_hiz = float(profil.get("hiz_carpani", 1.0))
            atama_ozeti = (
                atama_ozetleri[k]
                if k < len(atama_ozetleri)
                else ""
            )
            # Bu kuryenin tum atama gerekce satirlari (expander icin)
            kurye_gerekceleri = [g for g in gerekceler_full if g["kurye_idx"] == k]

            # ── Rota akis cizelgesi: "Ad (HH:MM) → ... " formati ─────────────
            # VRPTW analizi varsa her stop yaninda varis saatini gosteriyoruz;
            # yoksa eski (saatsiz) formata geri duser.
            rota_isimleri: list[str] = []
            if za and k < len(za["kurye_varislar"]):
                varislar = za["kurye_varislar"][k]
                for idx_in_route, (node_idx, varis_dk) in enumerate(varislar):
                    if node_idx == 0:
                        ad = "🏭 Depo"
                    elif 0 < node_idx <= len(st.session_state.noktalar):
                        ad = st.session_state.noktalar[node_idx - 1]["ad"]
                    else:
                        ad = f"?{node_idx}"
                    rota_isimleri.append(f"{ad} ({dk_to_saat(varis_dk)})")
            else:
                for idx in rota:
                    if idx == 0:
                        rota_isimleri.append("🏭 Depo")
                    elif idx - 1 < len(st.session_state.noktalar):
                        rota_isimleri.append(st.session_state.noktalar[idx - 1]["ad"])

            # ── Zaman Raporu satiri (yalnizca za varsa) ─────────────────────
            zaman_rapor_html = ""
            if za:
                uyum    = za["kurye_pencere_uyum"][k]
                top     = za["kurye_pencere_toplam"][k]
                gecikme = za["kurye_gecikmeleri_dk"][k]
                bekleme = za["kurye_bekleme_dk"][k]
                if top == 0:
                    rapor_text = "Bu kurye için teslimat yok"
                    rapor_renk = "#94a3b8"
                    rapor_ikon = "—"
                elif gecikme == 0 and uyum == top:
                    rapor_text = (
                        f"{uyum}/{top} pencere içinde · gecikme yok"
                        + (f" · {bekleme:.0f} dk erken bekleme" if bekleme > 0 else "")
                    )
                    rapor_renk = "#16a34a"
                    rapor_ikon = "✅"
                else:
                    rapor_text = (
                        f"{uyum}/{top} pencere içinde · "
                        f"{gecikme:.0f} dk toplam gecikme"
                    )
                    rapor_renk = "#ef4444"
                    rapor_ikon = "⚠️"

                zaman_rapor_html = (
                    f"<div style='font-size:11px; color:{rapor_renk}; "
                    f"font-weight:600; margin:6px 0 4px 0'>"
                    f"{rapor_ikon} <b>Zaman Raporu:</b> {rapor_text}"
                    f"</div>"
                )

            # Atama gerekce stripi (yalniz atama varsa goster)
            atama_strip_html = ""
            if atama_ozeti:
                atama_strip_html = (
                    f"<div style='font-size:11px; color:#0f766e; "
                    f"background:#ecfdf5; border:1px solid #a7f3d0; "
                    f"padding:5px 8px; border-radius:6px; margin:6px 0 4px 0;'>"
                    f"🎯 <b>Atama Gerekçesi:</b> {atama_ozeti}"
                    f"</div>"
                )

            st.markdown(
                f"""<div style='background:white; border:1px solid #e5e7eb;
                border-left:6px solid {renk}; border-radius:10px;
                padding:14px 16px; margin-bottom:10px'>
                <div style='display:flex; justify-content:space-between'>
                    <span style='font-weight:700; font-size:14px'>{kurye_ad}</span>
                    <span style='font-size:11px; color:#64748b; font-weight:600'>
                        {n_teslim} TESLİMAT</span>
                </div>
                <div style='font-size:12px; color:#64748b; margin:6px 0'>
                    {mesafe_k:.1f} km · {co2_k:.2f} kg CO₂ · {yuk_k:.1f} kg yük
                </div>
                <div style='font-size:11px; color:#64748b; margin:0 0 4px 0'>
                    {kurye_arac} · kapasite {kurye_kapasite:.0f} kg · hız x{kurye_hiz:.2f}
                </div>
                {atama_strip_html}
                {zaman_rapor_html}
                <div style='font-size:11px; color:#475569;
                background:#f8fafc; padding:6px 8px; border-radius:6px'>
                    {" → ".join(rota_isimleri)}
                </div>
                </div>""",
                unsafe_allow_html=True,
            )

            # Paket bazinda detayli gerekce — opsiyonel expander
            if kurye_gerekceleri:
                with st.expander(
                    f"📋 {kurye_ad} — paket bazında gerekçeler "
                    f"({len(kurye_gerekceleri)})",
                    expanded=False,
                ):
                    for g in kurye_gerekceleri:
                        st.markdown(
                            f"• **{g['nokta_ad']}** ({g['agirlik_kg']:.1f} kg) "
                            f"— {g['gerekce']}"
                        )

    with col_d2:
        import pandas as pd
        st.markdown("#### 📊 Mesafe Dağılımı")
        df = pd.DataFrame({
            "Kurye": [f"Kurye {k+1}" for k in range(sonuc["k_sayisi"])],
            "Mesafe (km)": [rb["kurye_mesafeleri_m"][k]/1000
                            for k in range(sonuc["k_sayisi"])],
        })
        st.bar_chart(df, x="Kurye", y="Mesafe (km)",
                     color="#16a34a", height=260)
        if sonuc["nokta_kurye"]:
            # ── Kurumsal Vardiya & Surdurulebilirlik Raporu (.xlsx) ─────────
            # CSV yerine 2 sekmeli Excel: (1) Genel Ozet (2) Kurye Vardiya Plani.
            # BytesIO uzerinde uretilir, diske dokunmaz, tarayici/uygulama bloklamaz.
            try:
                from data.reports import build_vardiya_raporu_xlsx

                xlsx_bytes = build_vardiya_raporu_xlsx(
                    sonuc=sonuc,
                    rb=rb,
                    noktalar=st.session_state.noktalar,
                    username=st.session_state.username,
                )
                st.download_button(
                    "📊 Kurumsal Vardiya & Sürdürülebilirlik Raporu (Excel)",
                    data=xlsx_bytes,
                    file_name=f"EcoCourier_Vardiya_Raporu_{st.session_state.username}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    help="2 sekmeli .xlsx — Genel Özet + Stop-bazında Kurye Vardiya Planı",
                )
            except ModuleNotFoundError:
                # xlsxwriter yoksa eski CSV davranisina dus
                st.warning(
                    "Excel raporu icin `xlsxwriter` gerekli: "
                    "`pip install xlsxwriter`. Su an CSV olarak iniyor."
                )
                atama_df = pd.DataFrame([
                    {
                        "Nokta ID":      i,
                        "Ad":            st.session_state.noktalar[i-1]["ad"],
                        "Enlem":         st.session_state.noktalar[i-1]["lat"],
                        "Boylam":        st.session_state.noktalar[i-1]["lon"],
                        "Ağırlık (kg)":  st.session_state.noktalar[i-1]["agirlik"],
                        "Atanan Kurye":  f"Kurye {sonuc['nokta_kurye'][i]+1}",
                    }
                    for i in sonuc["nokta_kurye"]
                ])
                st.download_button(
                    "⬇️ Dağılım Listesini İndir (CSV)",
                    atama_df.to_csv(index=False).encode("utf-8"),
                    file_name=f"kurye_dagilim_{st.session_state.username}.csv",
                    mime="text/csv", use_container_width=True,
                )

    from ui import render_algorithm_comparison, render_co2_what_if

    render_algorithm_comparison(sonuc.get("karsilastirma"))
    render_co2_what_if(sonuc.get("co2_senaryolari", []))


# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  ROUTER — hangi sayfa gösterilecek                                        ║
# ╚═══════════════════════════════════════════════════════════════════════════╝

# Lazy bootstrap: ilk render'da CSS + DB init (modul import'unda DEGIL)
_bootstrap_once()

if not st.session_state.logged_in:
    render_auth_page()
elif st.session_state.role == auth.ROL_KURYE:
    # Kurye rolu: depo onboarding atlanir (admin tarafindan tanimli profile bagli),
    # ozel kurye paneline gider.
    render_kurye_panel()
elif st.session_state.depot_id is None:
    render_onboarding_page()
else:
    render_dashboard()
