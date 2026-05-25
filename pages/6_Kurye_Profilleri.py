"""Kurye Profilleri — kullanici basina kurye CRUD ekrani.

Kayitli kuryeler dashboard'da 'Aktif profilleri kullan' kipi acikken
optimizasyona otomatik beslenir. Bu sayfa sadece yonetim arayuzudur;
mevcut session_state veya auth akisina dokunmaz.
"""

import streamlit as st

st.set_page_config(
    page_title="Kurye Profilleri · EcoCourier",
    page_icon="🛵",
    layout="wide",
)

# ── Auth guard ───────────────────────────────────────────────────────────────
if not st.session_state.get("logged_in"):
    st.warning("⚠️ Bu sayfayı görmek için giriş yapmalısınız.")
    st.page_link("app.py", label="🔑 Giriş sayfasına dön", icon="🏠")
    st.stop()

# Admin-only sayfa: kurye rolundeki kullanicilar burayi goremez
if st.session_state.get("role") == "kurye":
    st.error("🔒 Bu sayfa yalnızca admin erişimine açıktır.")
    st.page_link("app.py", label="🛵 Kurye paneline dön", icon="🏠")
    st.stop()

from data import auth
from ui import apply_global_styles, sidebar_branding, panel_open, panel_close

apply_global_styles()
auth.init_db()  # tablo yoksa migration

USERNAME = st.session_state.username

# Araclar — dashboard ile ayni sirayi koruyalim (UI tutarliligi).
ARAC_SECENEKLERI = {
    "🚴 Bisiklet":      ("bisiklet",      0.00),
    "🛵 Elektrikli":    ("elektrikli",    0.05),
    "🏍 Motosiklet":    ("motorsiklet",   0.12),
    "🚗 Dizel Araç":    ("dizel_arac",    0.21),
    "🚙 Benzinli Araç": ("benzinli_arac", 0.24),
}
ARAC_TIPI_TO_ETIKET = {v[0]: k for k, v in ARAC_SECENEKLERI.items()}
ARAC_ETIKETLERI = list(ARAC_SECENEKLERI.keys())

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### 🛵 Kurye Profilleri")
    st.caption(
        "Kullanıcı: **" + USERNAME + "**\n\n"
        "Aktif profiller, ana ekranda **'Aktif profilleri kullan'** "
        "seçeneği açıkken optimizasyona otomatik dahil edilir."
    )

st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>🛵 Kurye Profilleri</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "Sahaya çıkacak kurye kadronuzu burada yönetin. Her profil "
    "araç tipi, kapasite ve hız çarpanı taşır.</p>",
    unsafe_allow_html=True,
)
st.divider()

# ── Veri yukle ───────────────────────────────────────────────────────────────
kuryeler = auth.kuryeleri_listele(USERNAME)
aktif_sayisi = sum(1 for k in kuryeler if k["aktif"])

# Ust ozet
c1, c2, c3 = st.columns(3)
c1.metric("Toplam Kurye", len(kuryeler))
c2.metric("Aktif", aktif_sayisi)
c3.metric("Pasif", len(kuryeler) - aktif_sayisi)

# ── Yeni kurye ekleme formu ──────────────────────────────────────────────────
panel_open("➕ Yeni Kurye Ekle")
with st.form("kurye_ekle", clear_on_submit=True):
    fc1, fc2 = st.columns([2, 3])
    with fc1:
        yeni_ad = st.text_input(
            "Ad Soyad *", value="",
            placeholder="Örn. Ali Yılmaz",
            help="Kurye adı (en az 2 karakter).",
        )
    with fc2:
        yeni_iletisim = st.text_input(
            "Telefon / E-posta",
            value="",
            placeholder="0555 555 55 55 · ali@kurye.com",
        )

    fc3, fc4, fc5 = st.columns([2, 1, 1])
    with fc3:
        yeni_arac_etiket = st.selectbox(
            "Araç tipi",
            ARAC_ETIKETLERI,
            index=3,  # varsayilan: Dizel
        )
    with fc4:
        yeni_kap = st.number_input(
            "Kapasite (kg)",
            min_value=1.0, max_value=500.0,
            value=50.0, step=1.0,
        )
    with fc5:
        yeni_hiz = st.number_input(
            "Hız çarpanı",
            min_value=0.1, max_value=5.0,
            value=1.0, step=0.05,
            help="1.0 = sehir ici ortalama (25 km/sa)",
        )

    yeni_aktif = st.checkbox(
        "Aktif (optimizasyonda kullanılsın)",
        value=True,
    )

    eklendi = st.form_submit_button("➕ Kurye Ekle", type="primary",
                                    use_container_width=True)
    if eklendi:
        arac_tipi = ARAC_SECENEKLERI[yeni_arac_etiket][0]
        ok, msg, _ = auth.kurye_ekle(
            USERNAME,
            ad=yeni_ad,
            iletisim=yeni_iletisim,
            arac_tipi=arac_tipi,
            kapasite_kg=yeni_kap,
            hiz_carpani=yeni_hiz,
            aktif=yeni_aktif,
        )
        if ok:
            st.success("✅ " + msg)
            st.rerun()
        else:
            st.error("❌ " + msg)
panel_close()

# ── Mevcut kuryeler ─────────────────────────────────────────────────────────
panel_open("📋 Kayıtlı Kuryeler")
if not kuryeler:
    st.info(
        "Henüz kurye eklemediniz. Yukarıdaki formdan ilk kuryenizi "
        "oluşturabilirsiniz."
    )
else:
    st.caption(
        "Her kart bir kuryeyi temsil eder. **Düzenle**, **Aktif/Pasif** "
        "ve **Sil** işlemleri yalnızca bu hesaba aittir."
    )
    for k in kuryeler:
        durum_renk = "#16a34a" if k["aktif"] else "#94a3b8"
        durum_yazi = "AKTİF" if k["aktif"] else "PASİF"
        arac_etiket = ARAC_TIPI_TO_ETIKET.get(k["arac_tipi"], k["arac_tipi"])
        co2_kgkm = ARAC_SECENEKLERI.get(arac_etiket, (None, 0.0))[1]

        with st.container():
            st.markdown(
                f"""<div style='border:1px solid #e5e7eb; border-radius:12px;
                                padding:14px 18px; margin-bottom:10px;
                                background:#ffffff;'>
                    <div style='display:flex; align-items:center;
                                justify-content:space-between; flex-wrap:wrap;'>
                        <div style='font-weight:700; font-size:16px;
                                    color:#0f172a;'>
                            {k['ad']}
                        </div>
                        <div style='font-size:11px; font-weight:700;
                                    padding:3px 10px; border-radius:999px;
                                    background:{durum_renk}1A;
                                    color:{durum_renk};'>
                            {durum_yazi}
                        </div>
                    </div>
                    <div style='font-size:13px; color:#475569; margin-top:6px;'>
                        {arac_etiket} &nbsp;·&nbsp;
                        Kapasite: <b>{k['kapasite_kg']:.0f} kg</b> &nbsp;·&nbsp;
                        Hız ×<b>{k['hiz_carpani']:.2f}</b> &nbsp;·&nbsp;
                        CO₂ ≈ {co2_kgkm:.2f} kg/km
                    </div>
                    <div style='font-size:12px; color:#64748b; margin-top:4px;'>
                        📞 {k['iletisim'] or '—'}
                    </div>
                </div>""",
                unsafe_allow_html=True,
            )
            with st.expander("✏️ Düzenle / Sil", expanded=False):
                with st.form(f"kurye_form_{k['id']}"):
                    ec1, ec2 = st.columns([2, 3])
                    with ec1:
                        d_ad = st.text_input(
                            "Ad Soyad",
                            value=k["ad"],
                            key=f"ad_{k['id']}",
                        )
                    with ec2:
                        d_iletisim = st.text_input(
                            "Telefon / E-posta",
                            value=k["iletisim"],
                            key=f"il_{k['id']}",
                        )
                    ec3, ec4, ec5 = st.columns([2, 1, 1])
                    with ec3:
                        try:
                            arac_idx = ARAC_ETIKETLERI.index(
                                ARAC_TIPI_TO_ETIKET.get(k["arac_tipi"],
                                                        ARAC_ETIKETLERI[3])
                            )
                        except ValueError:
                            arac_idx = 3
                        d_arac_etiket = st.selectbox(
                            "Araç tipi",
                            ARAC_ETIKETLERI,
                            index=arac_idx,
                            key=f"ar_{k['id']}",
                        )
                    with ec4:
                        d_kap = st.number_input(
                            "Kapasite (kg)",
                            min_value=1.0, max_value=500.0,
                            value=float(k["kapasite_kg"]),
                            step=1.0, key=f"kp_{k['id']}",
                        )
                    with ec5:
                        d_hiz = st.number_input(
                            "Hız çarpanı",
                            min_value=0.1, max_value=5.0,
                            value=float(k["hiz_carpani"]),
                            step=0.05, key=f"hz_{k['id']}",
                        )
                    d_aktif = st.checkbox(
                        "Aktif",
                        value=bool(k["aktif"]),
                        key=f"ak_{k['id']}",
                    )
                    bc1, bc2 = st.columns(2)
                    guncellendi = bc1.form_submit_button(
                        "💾 Kaydet", type="primary",
                        use_container_width=True,
                    )
                    silindi = bc2.form_submit_button(
                        "🗑 Sil",
                        use_container_width=True,
                    )
                    if guncellendi:
                        arac_tipi = ARAC_SECENEKLERI[d_arac_etiket][0]
                        ok, msg = auth.kurye_guncelle(
                            USERNAME,
                            kurye_id=k["id"],
                            ad=d_ad,
                            iletisim=d_iletisim,
                            arac_tipi=arac_tipi,
                            kapasite_kg=d_kap,
                            hiz_carpani=d_hiz,
                            aktif=d_aktif,
                        )
                        if ok:
                            st.success("✅ " + msg)
                            st.rerun()
                        else:
                            st.error("❌ " + msg)
                    if silindi:
                        if auth.kurye_sil(USERNAME, k["id"]):
                            st.success("🗑 Kurye silindi.")
                            st.rerun()
                        else:
                            st.error("Kurye silinemedi.")

            # ── Kurye giris hesabi olusturma ─────────────────────────────
            # Bu kurye profili icin ayri bir login (role='kurye') olusturulur.
            # Kurye giris yapinca sadece kendi gorevlerini gorur.
            with st.expander("🔑 Kurye giriş hesabı oluştur", expanded=False):
                st.caption(
                    "Bu kuryeye ait bir kullanıcı/parola tanımlayın. "
                    "Kurye bu hesapla giriş yapınca yalnız kendi rotasını "
                    "ve görevlerini görür."
                )
                with st.form(f"kurye_hesap_{k['id']}"):
                    h_user = st.text_input(
                        "Kullanıcı adı",
                        placeholder=f"orn. {k['ad'].lower().replace(' ', '_')}",
                        key=f"hu_{k['id']}",
                    )
                    h_pwd = st.text_input(
                        "Parola",
                        type="password",
                        key=f"hp_{k['id']}",
                    )
                    h_pwd2 = st.text_input(
                        "Parola (tekrar)",
                        type="password",
                        key=f"hp2_{k['id']}",
                    )
                    olustur = st.form_submit_button(
                        "🔑 Hesap Oluştur",
                        type="primary",
                        use_container_width=True,
                    )
                    if olustur:
                        if not h_pwd or h_pwd != h_pwd2:
                            st.error("❌ Parolalar eşleşmiyor.")
                        else:
                            ok, msg = auth.kurye_hesabi_olustur(
                                USERNAME, k["id"], h_user, h_pwd,
                            )
                            if ok:
                                st.success(
                                    f"✅ '{h_user}' adlı kurye hesabı oluşturuldu. "
                                    "Kurye bu kullanıcı/parola ile giriş yapabilir."
                                )
                            else:
                                st.error("❌ " + msg)
panel_close()
