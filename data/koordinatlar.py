"""
Isparta teslimat noktalari + agirlik + zaman penceresi bilgisi.

ER diyagramindaki SIPARIS varligi:
    (Siparis_ID, Enlem, Boylam, Durum, Agirlik, Ready_Time, Due_Time)

ZAMAN PENCERESI (VRPTW) SEMASI
------------------------------
Tum zaman degerleri DAKIKA cinsindendir, gece yarisindan itibaren sayilir:
    540  = 09:00     (mesai baslangici)
    720  = 12:00     (ogle)
    1080 = 18:00     (mesai bitimi)

Her teslimat noktasi icin:
    ready_time : teslimatin alinabilecegi en erken dakika
    due_time   : teslimatin yapilmasi gereken en gec dakika

Depo penceresi tum mesai gunudur (09:00-18:00) cunku depo daima aciktir.

Bu pencereler env/delivery_env.py icindeki KuryeEnv tarafindan kullanilir;
erken varan kurye bekler (kucuk ceza), gec varan kurye agir ceza alir.

Vize raporu hedefi: 20+ teslimat noktasi ve 5 kurye senaryosu.
"""

# Kolay okunurluk icin sik kullanilan saatlerin kisayollari
def _saat(h: int, m: int = 0) -> int:
    """09:00 -> 540 gibi cevirici. Sadece bu modulde okunabilirlik icin."""
    return h * 60 + m


DEPO = {
    "id": 0,
    "ad": "Depo (Merkez)",
    "lat": 37.7648,
    "lon": 30.5566,
    "agirlik": 0.0,
    # Depo tum mesai gunu acik — pencere kisitlamasi yok
    "ready_time": _saat(9, 0),    # 540  = 09:00
    "due_time":   _saat(18, 0),   # 1080 = 18:00
}

# Zaman pencereleri gercekci bir Isparta senaryosu olusturacak sekilde dagitildi:
#   - Resmi daireler / okullar -> sabah erken pencere
#   - AVM / market -> ogle pencere
#   - Mahalle teslimatlari -> ogleden sonra
#   - Hastane gibi 7/24 noktalar -> tum gun
TESLIMAT_NOKTALARI = [
    # Merkezi bolgeler
    {"id": 1,  "ad": "Carsi PTT",            "lat": 37.7640, "lon": 30.5560, "agirlik": 2.5, "ready_time": _saat(9, 0),  "due_time": _saat(12, 0)},
    {"id": 2,  "ad": "Isparta Belediyesi",   "lat": 37.7653, "lon": 30.5548, "agirlik": 1.0, "ready_time": _saat(9, 0),  "due_time": _saat(11, 0)},
    {"id": 3,  "ad": "SDU Hastanesi",        "lat": 37.7512, "lon": 30.5605, "agirlik": 4.0, "ready_time": _saat(9, 0),  "due_time": _saat(18, 0)},
    {"id": 4,  "ad": "Migros AVM",           "lat": 37.7700, "lon": 30.5450, "agirlik": 3.5, "ready_time": _saat(10, 0), "due_time": _saat(14, 0)},
    {"id": 5,  "ad": "Isparta Gari",         "lat": 37.7580, "lon": 30.5490, "agirlik": 2.0, "ready_time": _saat(9, 0),  "due_time": _saat(12, 0)},
    {"id": 6,  "ad": "Gulkent Mahallesi",    "lat": 37.7730, "lon": 30.5620, "agirlik": 1.5, "ready_time": _saat(13, 0), "due_time": _saat(17, 0)},
    {"id": 7,  "ad": "SDU Kampus",           "lat": 37.7514, "lon": 30.5438, "agirlik": 5.0, "ready_time": _saat(9, 0),  "due_time": _saat(13, 0)},
    {"id": 8,  "ad": "Emre Mahallesi",       "lat": 37.7690, "lon": 30.5700, "agirlik": 2.8, "ready_time": _saat(14, 0), "due_time": _saat(17, 0)},
    {"id": 9,  "ad": "Yakaoren",             "lat": 37.7420, "lon": 30.5550, "agirlik": 3.2, "ready_time": _saat(10, 0), "due_time": _saat(14, 0)},
    {"id": 10, "ad": "Bahcelievler",         "lat": 37.7760, "lon": 30.5510, "agirlik": 1.8, "ready_time": _saat(13, 0), "due_time": _saat(16, 0)},
    # Genisletilmis set (vize raporu 20+ hedefi)
    {"id": 11, "ad": "Kepeci Mahallesi",     "lat": 37.7620, "lon": 30.5680, "agirlik": 2.2, "ready_time": _saat(9, 0),  "due_time": _saat(12, 0)},
    {"id": 12, "ad": "Halikent Mahallesi",   "lat": 37.7785, "lon": 30.5580, "agirlik": 3.0, "ready_time": _saat(14, 0), "due_time": _saat(17, 0)},
    {"id": 13, "ad": "Davraz Mahallesi",     "lat": 37.7550, "lon": 30.5380, "agirlik": 2.6, "ready_time": _saat(10, 0), "due_time": _saat(14, 0)},
    {"id": 14, "ad": "Pirimehmet Mah.",      "lat": 37.7715, "lon": 30.5410, "agirlik": 1.4, "ready_time": _saat(9, 0),  "due_time": _saat(12, 0)},
    {"id": 15, "ad": "Karaagac Mahallesi",   "lat": 37.7805, "lon": 30.5670, "agirlik": 2.9, "ready_time": _saat(13, 0), "due_time": _saat(16, 0)},
    {"id": 16, "ad": "Hizirbey Mahallesi",   "lat": 37.7470, "lon": 30.5475, "agirlik": 3.7, "ready_time": _saat(14, 0), "due_time": _saat(17, 0)},
    {"id": 17, "ad": "Vatan Mahallesi",      "lat": 37.7600, "lon": 30.5750, "agirlik": 2.1, "ready_time": _saat(10, 0), "due_time": _saat(13, 0)},
    {"id": 18, "ad": "Yenice Mahallesi",     "lat": 37.7825, "lon": 30.5495, "agirlik": 1.9, "ready_time": _saat(13, 0), "due_time": _saat(17, 0)},
    {"id": 19, "ad": "Modernevler Mah.",     "lat": 37.7540, "lon": 30.5290, "agirlik": 4.2, "ready_time": _saat(9, 0),  "due_time": _saat(12, 0)},
    {"id": 20, "ad": "Yedişehit Mah.",       "lat": 37.7395, "lon": 30.5640, "agirlik": 3.4, "ready_time": _saat(14, 0), "due_time": _saat(17, 0)},
    {"id": 21, "ad": "Anadolu Mahallesi",    "lat": 37.7860, "lon": 30.5410, "agirlik": 2.3, "ready_time": _saat(10, 0), "due_time": _saat(14, 0)},
    {"id": 22, "ad": "Bingol Mahallesi",     "lat": 37.7430, "lon": 30.5710, "agirlik": 1.7, "ready_time": _saat(13, 0), "due_time": _saat(17, 0)},
    {"id": 23, "ad": "Cunur (SDU)",          "lat": 37.8330, "lon": 30.5290, "agirlik": 4.5, "ready_time": _saat(9, 0),  "due_time": _saat(13, 0)},
    {"id": 24, "ad": "Kayi Mahallesi",       "lat": 37.7910, "lon": 30.5365, "agirlik": 2.7, "ready_time": _saat(13, 0), "due_time": _saat(16, 0)},
    {"id": 25, "ad": "Sav Beldesi",          "lat": 37.7240, "lon": 30.5460, "agirlik": 3.8, "ready_time": _saat(9, 0),  "due_time": _saat(18, 0)},
]

TUM_NOKTALAR = [DEPO] + TESLIMAT_NOKTALARI

# Varsayilan kurye kapasitesi (kg) — RL ortami uzerinde override edilebilir
VARSAYILAN_KAPASITE = 18.0

# VRPTW varsayilan parametreleri (env tarafindan kullanilir)
VARSAYILAN_BASLANGIC_DAKIKA = 540    # 09:00 — kuryeler bu saatte yola cikar
VARSAYILAN_GUN_BITIS_DAKIKA = 1080   # 18:00 — bos pencere icin upper-bound
