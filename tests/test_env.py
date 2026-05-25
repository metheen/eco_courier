"""
KuryeEnv testleri — guncellenmis "siki 4 kural" + VRPTW odul yapisi.

ODUL YAPISI OZETI (env/delivery_env.py icindeki son hali):
  +TESLIMAT_ODULU (200)              her basarili teslimat
  -GECERSIZ_HAMLE_CEZASI (100)       teslim edilmis/cakisan sec'me
  -w1 * delta_co2 (kucuk)            her adim CO2 cezasi
  -w2 * std_m * ~0.005 (kucuk)       her adim adaletsizlik
  -w2 * varyans * ~0.0005            episode-sonu adaletsizlik
  -BITIREMEME_CEZASI_PER (500/sip.)  max_adim'da hala teslimsizler varsa
  -ERKEN_BEKLEME_CEZASI (0.5/dk)     pencere acilmadan once varma
  -GEC_TESLIMAT_CEZASI (20/dk)       pencere kapandiktan sonra varma
"""

import numpy as np
import pytest

from env.delivery_env import (
    KuryeEnv, ARAC_CO2,
    # Eski takma adlar — geriye uyumluluk testi icin
    VARYANS_OLCEK, MAKS_OLCEK,
    # Yeni odul sabitleri
    TESLIMAT_ODULU, GECERSIZ_HAMLE_CEZASI,
    ERKEN_BEKLEME_CEZASI, GEC_TESLIMAT_CEZASI,
    # VRPTW
    VARSAYILAN_BASLANGIC_DK,
    rotalar_zaman_analizi, dk_to_saat,
    # Oncelik
    ONCELIK_GEC_CEZA_CARPANI, ONCELIK_SEVIYELERI, VARSAYILAN_ONCELIK,
)


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def kucuk_matris():
    """4 nokta (1 depo + 3 siparis) icin deterministik mesafe matrisi (metre)."""
    return np.array([
        [   0, 1000, 2000, 3000],
        [1000,    0, 1500, 2500],
        [2000, 1500,    0, 1000],
        [3000, 2500, 1000,    0],
    ], dtype=np.float64)


@pytest.fixture
def kucuk_sure(kucuk_matris):
    """
    Sure matrisi (SANIYE). 25 km/h = ~417 m/dk ile mesafe->sure cevirimi:
    saniye = m / (25 * 1000 / 3600)
    """
    return kucuk_matris / 25000.0 * 3600.0


# ─────────────────────────────────────────────────────────────────────────────
# Temel: ilklendirme & reset
# ─────────────────────────────────────────────────────────────────────────────

def test_baslatma(kucuk_matris):
    env = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=2)
    assert env.n_siparis == 3
    assert env.n_kurye == 2
    assert list(env.action_space.nvec) == [3, 3]
    # Gozlem: [konum*K | teslim*S | mesafe*K | yuk*K] = 3K + S
    assert env.observation_space.shape == (3 * 2 + 3,)


def test_reset(kucuk_matris):
    env = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=2)
    obs, info = env.reset()
    assert obs.shape == (9,)
    assert all(env.kurye_konumlari[k] == 0 for k in range(2))
    assert all(env.kurye_mesafeleri[k] == 0.0 for k in range(2))
    assert not env.teslim_durumu.any()
    # VRPTW: kuryeler 09:00 (540 dk) ile yola cikar
    assert all(env.kurye_zamanlari_dk[k] == float(VARSAYILAN_BASLANGIC_DK)
               for k in range(2))
    assert env.zaman_ihlali_sayisi == 0


# ─────────────────────────────────────────────────────────────────────────────
# Yeni odul yapisi: teslimat pozitif, gecersiz hamle ceza
# ─────────────────────────────────────────────────────────────────────────────

def test_teslim_basarili_pozitif_odul(kucuk_matris):
    """
    Iki kurye farkli siparis teslim edince net odul POZITIF olmali.
    Eski "r <= 0 daima negatif" varsayimi yeni yapida gecersiz.
    """
    env = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=2,
                   siparis_agirliklari=[1.0, 1.0, 1.0])
    env.reset()
    obs, r, term, trunc, info = env.step([0, 1])
    assert env.kurye_konumlari == [1, 2]
    assert env.kurye_mesafeleri[0] == 1000.0
    assert env.kurye_mesafeleri[1] == 2000.0
    assert info["teslim_edilen"] == 2
    # 2 * TESLIMAT_ODULU - (kucuk CO2/std cezasi) ≈ 400 - ~1.5
    assert r > TESLIMAT_ODULU         # en az 1 teslimat odulunden buyuk
    assert r < 2 * TESLIMAT_ODULU     # iki tesvik + kucuk cezalar


def test_cakisma_gecersiz_hamle_cezasi(kucuk_matris):
    """
    Iki kurye ayni siparisi secerse:
      - Biri teslim eder            (+TESLIMAT_ODULU)
      - Diger biri gecersiz hamle   (-GECERSIZ_HAMLE_CEZASI)
    Net odul yine pozitif ama tek-teslimat odulunden dusuk.
    """
    env = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=2,
                   siparis_agirliklari=[1.0, 1.0, 1.0])
    env.reset()
    _, r, _, _, info = env.step([0, 0])
    assert info["teslim_edilen"] == 1
    assert info["gecersiz_bu_adim"] == 1
    # Beklenen: TESLIMAT_ODULU - GECERSIZ_HAMLE_CEZASI - kucuk CO2/std cezasi
    beklenen = TESLIMAT_ODULU - GECERSIZ_HAMLE_CEZASI
    assert beklenen - 10.0 < r < beklenen + 10.0   # ~100 ± tolerans


def test_kapasite_asimi(kucuk_matris):
    """Kapasite asilinca kurye otomatik depoya doner, yuk sifirlanir."""
    env = KuryeEnv(
        mesafe_matrisi=kucuk_matris, kurye_sayisi=1,
        siparis_agirliklari=[10.0, 10.0, 10.0],
        kurye_kapasitesi=15.0,
    )
    env.reset()
    env.step([0])                          # +10 kg
    assert env.kurye_yukleri[0] == 10.0
    env.step([1])                          # +10 daha = 20 > 15 -> depoya
    assert env.kurye_konumlari[0] == 0
    assert env.kurye_yukleri[0] == 0.0


def test_termination_tum_teslim(kucuk_matris):
    """Tum siparisler tek adimda teslim olursa terminated=True."""
    env = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=3,
                   siparis_agirliklari=[1.0, 1.0, 1.0])
    env.reset()
    _, r, term, _, info = env.step([0, 1, 2])
    assert term is True
    assert info["kalan_siparis"] == 0
    # 3 teslim odulu (+600) - episode-sonu varyans cezasi - kucuk adim cezalari.
    # Varyans cezasi ~100'u bulabilir; toplam yine POZITIF kalmali.
    assert r > 0


# ─────────────────────────────────────────────────────────────────────────────
# Arac tipi / CO2
# ─────────────────────────────────────────────────────────────────────────────

def test_arac_tipi_co2(kucuk_matris):
    """Arac tipi CO2 katsayisini belirler — bisiklet < dizel."""
    e_bisiklet = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=1,
                          arac_tipi="bisiklet")
    e_dizel    = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=1,
                          arac_tipi="dizel_arac")
    assert e_bisiklet.co2_katsayisi == ARAC_CO2["bisiklet"]
    assert e_dizel.co2_katsayisi    == ARAC_CO2["dizel_arac"]
    assert e_dizel.co2_katsayisi > e_bisiklet.co2_katsayisi


def test_kurye_profilleri_kapasite_ve_co2(kucuk_matris):
    """Kuryeler farkli kapasite/arac profilleriyle calisabilir."""
    env = KuryeEnv(
        mesafe_matrisi=kucuk_matris,
        kurye_sayisi=2,
        siparis_agirliklari=[1.0, 1.0, 1.0],
        kurye_arac_tipleri=["bisiklet", "dizel_arac"],
        kurye_kapasiteleri=[5.0, 20.0],
        kurye_hiz_carpanlari=[0.8, 1.2],
    )
    env.reset()
    _, _, _, _, bilgi = env.step([0, 1])

    assert env.kurye_kapasiteleri == [5.0, 20.0]
    assert bilgi["kurye_arac_tipleri"] == ["bisiklet", "dizel_arac"]
    assert bilgi["kurye_co2_kg"][0] == pytest.approx(0.0)
    assert bilgi["kurye_co2_kg"][1] > 0.0
    assert bilgi["toplam_co2_kg"] == pytest.approx(sum(bilgi["kurye_co2_kg"]))


def test_arac_tipi_gecersiz(kucuk_matris):
    with pytest.raises(ValueError):
        KuryeEnv(mesafe_matrisi=kucuk_matris, arac_tipi="ucan_arac")


# ─────────────────────────────────────────────────────────────────────────────
# Geriye uyumluluk: odul_modu artik odul hesabini etkilemiyor
# ─────────────────────────────────────────────────────────────────────────────

def test_odul_modu_etki_etmiyor(kucuk_matris):
    """
    'odul_modu' parametresi imzayla uyumluluk icin tutuluyor ama
    artik 'siki 4 kural' odul yapisinda davranisa etki ETMEZ.
    Iki farkli mod ile ayni adim ayni odulu vermeli.
    """
    a1 = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=2,
                  siparis_agirliklari=[1.0, 1.0, 1.0], odul_modu="maks")
    a2 = KuryeEnv(mesafe_matrisi=kucuk_matris, kurye_sayisi=2,
                  siparis_agirliklari=[1.0, 1.0, 1.0], odul_modu="varyans")
    a1.reset()
    a2.reset()
    _, r1, _, _, _ = a1.step([0, 1])
    _, r2, _, _, _ = a2.step([0, 1])
    assert abs(r1 - r2) < 1e-9


# ─────────────────────────────────────────────────────────────────────────────
# VRPTW: zaman pencereleri
# ─────────────────────────────────────────────────────────────────────────────

def test_vrptw_pencere_ici_teslim_ekstra_ceza_yok(kucuk_matris, kucuk_sure):
    """Tum-gun acik pencerelerde: gecikme/bekleme yok."""
    env = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=2, siparis_agirliklari=[1.0, 1.0, 1.0],
        zaman_pencereleri=[(540, 1080)] * 4,
    )
    env.reset()
    _, r, _, _, info = env.step([0, 1])
    assert info["zaman_ihlali_sayisi"] == 0
    assert sum(info["kurye_gecikmeleri_dk"]) == 0.0
    assert sum(info["kurye_bekleme_dk"]) == 0.0
    # Her kurye 1 pencere-ici teslim
    assert sum(info["kurye_pencere_uyum"]) == 2


def test_vrptw_gec_teslimat_agir_ceza(kucuk_matris, kucuk_sure):
    """
    Siparis 0'in penceresi 540-541 (sadece 09:00-09:01).
    1000m / 25 km/h ≈ 2.4 dk seyahat -> 09:02:24 varis, ~1.4 dk gecikme.
    """
    env = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=1, siparis_agirliklari=[1.0, 1.0, 1.0],
        zaman_pencereleri=[(540, 1080), (540, 541), (540, 1080), (540, 1080)],
    )
    env.reset()
    _, r, _, _, info = env.step([0])
    assert info["zaman_ihlali_sayisi"] == 1
    assert info["kurye_gecikmeleri_dk"][0] > 0
    # +200 - GEC_TESLIMAT_CEZASI(20) * ~1.4 dk ≈ 200 - 28 = ~172 (+ kucuk cezalar)
    # Net yine pozitif (kucuk gecikme, buyuk teslimat odulu)
    assert r > 100


def test_vrptw_erken_varis_bekler(kucuk_matris, kucuk_sure):
    """
    Pencere acilmadan once varan kurye bekler ve kucuk ceza alir.
    Siparis 0 penceresi 600-720 (10:00-12:00); kurye 09:02:24'te varir.
    => ~57.6 dk bekleme.
    """
    env = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=1, siparis_agirliklari=[1.0, 1.0, 1.0],
        zaman_pencereleri=[(540, 1080), (600, 720), (540, 1080), (540, 1080)],
    )
    env.reset()
    _, r, _, _, info = env.step([0])
    assert info["zaman_ihlali_sayisi"] == 0
    assert info["kurye_bekleme_dk"][0] > 50          # ~57.6 dk
    # Erken varis -> bekledikten sonra teslim -> uyumlu sayilir
    assert info["kurye_pencere_uyum"][0] == 1
    # +200 - ERKEN_BEKLEME_CEZASI(0.5) * ~58 dk ≈ 200 - 29 = ~171
    assert r > 100


def test_vrptw_zaman_pencereleri_yanlis_uzunluk(kucuk_matris):
    """zaman_pencereleri uzunlugu n_nokta (depo dahil) olmalidir."""
    with pytest.raises(ValueError):
        KuryeEnv(
            mesafe_matrisi=kucuk_matris, kurye_sayisi=2,
            siparis_agirliklari=[1.0, 1.0, 1.0],
            zaman_pencereleri=[(540, 1080)] * 3,    # 4 olmaliydi
        )


# ─────────────────────────────────────────────────────────────────────────────
# Modul-seviyesi yardimcilar
# ─────────────────────────────────────────────────────────────────────────────

def test_rotalar_zaman_analizi_pencere_ici():
    """rotalar_zaman_analizi: pencere icindeki tum teslimlerde 0 ihlal."""
    sure = np.array([[0, 60], [60, 0]], dtype=np.float64)   # 1 dakika
    za = rotalar_zaman_analizi(
        rotalar=[[0, 1, 0]],
        sure_matrisi=sure,
        zaman_pencereleri=[(540, 1080), (540, 1080)],
    )
    assert za["zaman_ihlali_sayisi"] == 0
    assert za["toplam_gecikme_dk"] == 0.0
    assert za["kurye_pencere_uyum"] == [1]


def test_dk_to_saat_temel():
    """Dakika -> HH:MM cevirimi temel davranis."""
    assert dk_to_saat(540) == "09:00"
    assert dk_to_saat(725) == "12:05"
    assert dk_to_saat(0)   == "00:00"


# ─────────────────────────────────────────────────────────────────────────────
# Normalizasyon / odul sabitleri sanity
# ─────────────────────────────────────────────────────────────────────────────

def test_normalizasyon_sabitleri_geriye_uyumluluk():
    """
    Eski takma adlar (VARYANS_OLCEK, MAKS_OLCEK) hala disari aciliyor.
    Yeni yapida adlari ADALETSIZLIK_OLCEK_FINAL / _ADIM olarak degisti
    ama eski importlar kirilmamis olmali.
    """
    assert 0 < VARYANS_OLCEK < 1
    assert 0 < MAKS_OLCEK    < 1


def test_yeni_odul_sabitleri_yapilandirildi():
    """
    Yeni 'siki 4 kural' + VRPTW odul sabitleri makul aralikta:
      - TESLIMAT_ODULU pozitif (motivasyon)
      - GECERSIZ_HAMLE_CEZASI pozitif (caydirici)
      - Gec teslimat cezasi, erken bekleme cezasindan agir basmali
        (ajan rotayi pencerelere gore optimize etmeyi ogrenmeli)
    """
    assert TESLIMAT_ODULU > 0
    assert GECERSIZ_HAMLE_CEZASI > 0
    assert GEC_TESLIMAT_CEZASI > ERKEN_BEKLEME_CEZASI


# ─────────────────────────────────────────────────────────────────────────────
# Siparis onceligi: gec teslimat cezasini olceklendirir
# ─────────────────────────────────────────────────────────────────────────────

def test_oncelik_carpanlari_sirali():
    """Carpanlar dusuk < normal < yuksek < acil siralamasinda olmali."""
    assert ONCELIK_GEC_CEZA_CARPANI["düşük"]  < ONCELIK_GEC_CEZA_CARPANI["normal"]
    assert ONCELIK_GEC_CEZA_CARPANI["normal"] < ONCELIK_GEC_CEZA_CARPANI["yüksek"]
    assert ONCELIK_GEC_CEZA_CARPANI["yüksek"] < ONCELIK_GEC_CEZA_CARPANI["acil"]
    # Aciksoz: 'normal' tam carpan (1.0) olmali ki geriye uyumlu kalsin
    assert ONCELIK_GEC_CEZA_CARPANI["normal"] == 1.0
    assert VARSAYILAN_ONCELIK == "normal"
    assert set(ONCELIK_SEVIYELERI) == set(ONCELIK_GEC_CEZA_CARPANI.keys())


def test_oncelik_default_normal_geriye_uyumlu(kucuk_matris, kucuk_sure):
    """siparis_oncelikleri verilmezse env hepsini 'normal' kabul etmeli."""
    env = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=1, siparis_agirliklari=[1.0, 1.0, 1.0],
        zaman_pencereleri=[(540, 1080)] * 4,
        # siparis_oncelikleri verilmedi
    )
    assert env.siparis_oncelikleri == ["normal"] * 3


def test_oncelik_uzunluk_dogrulamasi(kucuk_matris):
    """siparis_oncelikleri uzunlugu n_siparis veya n_nokta olmali, baskasi olmaz."""
    # Cok kisa
    with pytest.raises(ValueError):
        KuryeEnv(
            mesafe_matrisi=kucuk_matris, kurye_sayisi=1,
            siparis_agirliklari=[1.0, 1.0, 1.0],
            siparis_oncelikleri=["normal", "normal"],   # 2 ≠ 3
        )
    # Depo dahil 4 elemanli liste — ilk eleman atilarak kabul edilir
    env = KuryeEnv(
        mesafe_matrisi=kucuk_matris, kurye_sayisi=1,
        siparis_agirliklari=[1.0, 1.0, 1.0],
        siparis_oncelikleri=["normal", "acil", "yüksek", "düşük"],   # n_nokta=4
    )
    assert env.siparis_oncelikleri == ["acil", "yüksek", "düşük"]


def test_oncelik_gecersiz_deger(kucuk_matris):
    """Bilinmeyen oncelik etiketi -> ValueError."""
    with pytest.raises(ValueError):
        KuryeEnv(
            mesafe_matrisi=kucuk_matris, kurye_sayisi=1,
            siparis_agirliklari=[1.0, 1.0, 1.0],
            siparis_oncelikleri=["normal", "kritik", "normal"],   # "kritik" yok
        )


def test_oncelik_gec_teslimat_cezasini_olceklendirir(kucuk_matris, kucuk_sure):
    """
    AYNI gecikme, 'acil' onceliğinde 'düşük' onceliğine gore 2.5/0.75 = ~3.33 kat
    daha fazla ceza vermelidir. Diger her sey ayni olduğu için reward farki
    yalnız oncelik carpanindan gelmeli.
    """
    pencereler = [(540, 1080), (540, 541), (540, 1080), (540, 1080)]
    agirliklar = [1.0, 1.0, 1.0]

    env_acil = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=1, siparis_agirliklari=agirliklar,
        zaman_pencereleri=pencereler,
        siparis_oncelikleri=["acil", "normal", "normal"],
    )
    env_dusuk = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=1, siparis_agirliklari=agirliklar,
        zaman_pencereleri=pencereler,
        siparis_oncelikleri=["düşük", "normal", "normal"],
    )

    env_acil.reset()
    env_dusuk.reset()
    _, r_acil,  _, _, info_acil  = env_acil.step([0])      # gec teslimat
    _, r_dusuk, _, _, info_dusuk = env_dusuk.step([0])     # ayni hamle

    # Ikiside ayni dakika gecikme yasamali (oncelik gercek zamanlamayi etkilemez)
    assert info_acil["kurye_gecikmeleri_dk"][0] == info_dusuk["kurye_gecikmeleri_dk"][0]
    assert info_acil["zaman_ihlali_sayisi"] == 1
    assert info_dusuk["zaman_ihlali_sayisi"] == 1

    # Reward farki: yalniz oncelik carpaninin gecikme cezasina etkisi
    # acil = 2.5x, dusuk = 0.75x; gecikme aynı → r_acil daha negatif (yani daha kucuk)
    assert r_acil < r_dusuk

    # Sayisal saglama: fark ~ GEC_TESLIMAT_CEZASI * gecikme * (2.5 - 0.75)
    gecikme = info_acil["kurye_gecikmeleri_dk"][0]
    beklenen_fark = GEC_TESLIMAT_CEZASI * gecikme * (
        ONCELIK_GEC_CEZA_CARPANI["acil"] - ONCELIK_GEC_CEZA_CARPANI["düşük"]
    )
    assert abs((r_dusuk - r_acil) - beklenen_fark) < 1e-6


def test_oncelik_pencere_ici_etkilemiyor(kucuk_matris, kucuk_sure):
    """
    Pencere icinde teslimat: oncelik HIC etki etmemeli — sadece gecikme cezasini
    olceklendirir. 'acil' ve 'düşük' icin reward birebir ayni olmali.
    """
    pencereler = [(540, 1080)] * 4
    agirliklar = [1.0, 1.0, 1.0]

    env_acil = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=1, siparis_agirliklari=agirliklar,
        zaman_pencereleri=pencereler,
        siparis_oncelikleri=["acil", "acil", "acil"],
    )
    env_dusuk = KuryeEnv(
        mesafe_matrisi=kucuk_matris, sure_matrisi=kucuk_sure,
        kurye_sayisi=1, siparis_agirliklari=agirliklar,
        zaman_pencereleri=pencereler,
        siparis_oncelikleri=["düşük", "düşük", "düşük"],
    )
    env_acil.reset()
    env_dusuk.reset()
    _, r_acil,  _, _, _ = env_acil.step([0])
    _, r_dusuk, _, _, _ = env_dusuk.step([0])

    assert abs(r_acil - r_dusuk) < 1e-9   # gecikme yok -> ceza yok -> ayni odul
