"""Paket-kurye uygunluk ve atama gerekcesi yardimcilari.

Tum optimizasyon algoritmalarinin (RL, ACO, Greedy, OR-Tools) ayni semantik
ile kullanabilecegi pure-Python fonksiyonlar. State tutmaz, side-effect yok.

Karar mantigi:
  1. SERT kapasite kisiti — paket agirligi > kurye toplam kapasitesi ise paket
     o kuryeye ATANAMAZ. (Kummulatif yuk asimi env tarafindan depo donusuyle
     cozulur, burada ele alinmaz.)
  2. YUMUSAK arac tercihi — eco aracli kuryeler (bisiklet/elektrikli) hafif
     paketler icin daha yuksek tercih skoru alir; motorlu araclar agir
     paketler icin one cikar.
"""

from __future__ import annotations

# Eco araç sınıfı = sıfır veya düşük emisyon → hafif paketler için tercih edilir
ECO_ARACLAR: frozenset[str] = frozenset({"bisiklet", "elektrikli"})

# 5 kg ve altı "hafif" sayılır — eco araçlara öncelikli yönlendirme eşiği.
# Üzeri "ağır" — motorlu araçlara doğal bias.
HAFIF_PAKET_ESIGI_KG: float = 5.0

# Atama önceliği skor sabitleri (deterministik, sade)
_TERCIH_ECO_HAFIF      = 2.5   # eco + hafif → en yüksek
_TERCIH_MOTORLU_AGIR   = 1.6   # motorlu + ağır → ikinci yüksek
_TERCIH_MOTORLU_HAFIF  = 1.0   # nötr — motorlu da hafif taşıyabilir
_TERCIH_ECO_AGIR       = 0.6   # eco + ağır → kullanılırsa "son çare"
_TERCIH_BASE           = 1.0


def _kapasite_kg(profil: dict) -> float:
    """Profil sozlugunden kapasiteyi cek (kapasite_kg / kapasite ikisi de kabul)."""
    return float(profil.get("kapasite_kg", profil.get("kapasite", 50.0)))


def kurye_paket_alabilir_mi(profil: dict, paket_agirlik_kg: float) -> bool:
    """SERT kisit: paket tek basina kurye toplam kapasitesine sigar mi?

    True ise atama denenebilir; False ise kurye bu paketi HIC alamaz (degil
    sadece yuklu, depoda bossa bile).
    """
    return float(paket_agirlik_kg) <= _kapasite_kg(profil) + 1e-9


def kurye_paket_tercih_skoru(
    profil: dict,
    paket_agirlik_kg: float,
    hafif_esigi: float = HAFIF_PAKET_ESIGI_KG,
) -> float:
    """YUMUSAK tercih: paket-kurye uygunlugu skoru.

    Daha yuksek skor = daha tercih edilir. Sadece kapasite testi gecmis
    kuryeler icin anlamli (gecmedi ise zaten atanamaz).

    Returns: pozitif float (1.0 = notr)
    """
    if not kurye_paket_alabilir_mi(profil, paket_agirlik_kg):
        return 0.0

    arac = str(profil.get("arac_tipi", "dizel_arac"))
    eco  = arac in ECO_ARACLAR
    hafif = float(paket_agirlik_kg) <= hafif_esigi

    if eco and hafif:
        return _TERCIH_ECO_HAFIF
    if (not eco) and (not hafif):
        return _TERCIH_MOTORLU_AGIR
    if (not eco) and hafif:
        return _TERCIH_MOTORLU_HAFIF
    # eco + agir: izinli ama caydirici
    return _TERCIH_ECO_AGIR


def atama_gerekcesi(
    profil: dict,
    paket_agirlik_kg: float,
    hafif_esigi: float = HAFIF_PAKET_ESIGI_KG,
) -> str:
    """Kullaniciya gosterilecek kisa, insan-okunur gerekce metni."""
    arac_raw = str(profil.get("arac_tipi", "dizel_arac"))
    arac     = arac_raw.replace("_", " ")
    kap      = _kapasite_kg(profil)
    ag       = float(paket_agirlik_kg)
    eco      = arac_raw in ECO_ARACLAR
    hafif    = ag <= hafif_esigi

    if eco and hafif:
        return f"Hafif paket ({ag:.1f} kg) → {arac} (eco öncelikli)"
    if (not eco) and (not hafif):
        return f"Ağır paket ({ag:.1f} kg) → {arac} (kapasite {kap:.0f} kg)"
    if eco and not hafif:
        # Eco aracin kapasitesi yetiyor ama hafif tercihi yok — yine de uygun
        return f"Ağır paket ({ag:.1f} kg) → {arac} (kapasite {kap:.0f} kg yeterli)"
    # motorlu + hafif: kapasite fazlasiyla yeter
    return f"{arac} ({ag:.1f}/{kap:.0f} kg) — kapasite uygun"


def atama_gerekceleri_hesapla(
    rotalar: list[list[int]],
    noktalar: list[dict],
    profiller: list[dict],
    hafif_esigi: float = HAFIF_PAKET_ESIGI_KG,
) -> list[dict]:
    """Algoritma cikti rotalarindan her teslimat icin gerekce satiri uretir.

    Args:
        rotalar:   her kurye icin [0, dugum_1, ..., 0] biciminde rota listesi.
        noktalar:  teslimat noktalarinin orjinal listesi (depo HARIC).
                   noktalar[i] -> rota icindeki dugum (i+1)'e karsilik gelir.
        profiller: her kurye icin profil sozlugu (kapasite_kg, arac_tipi, ad).

    Returns: her teslimat icin {kurye_idx, kurye_ad, kurye_arac,
             kurye_kapasite, nokta_idx, nokta_ad, agirlik_kg, gerekce}
    """
    cikti: list[dict] = []
    for k_idx, rota in enumerate(rotalar):
        if k_idx < len(profiller):
            profil = profiller[k_idx]
        else:
            profil = {
                "ad": f"Kurye {k_idx + 1}",
                "arac_tipi": "dizel_arac",
                "kapasite_kg": 50.0,
            }
        for dugum in rota[1:-1]:
            if dugum <= 0 or dugum - 1 >= len(noktalar):
                continue
            n = noktalar[dugum - 1]
            ag = float(n.get("agirlik", 0.0))
            cikti.append({
                "kurye_idx":      k_idx,
                "kurye_ad":       str(profil.get("ad", f"Kurye {k_idx + 1}")),
                "kurye_arac":     str(profil.get("arac_tipi", "dizel_arac")),
                "kurye_kapasite": _kapasite_kg(profil),
                "nokta_idx":      int(dugum),
                "nokta_ad":       str(n.get("ad", f"Nokta {dugum}")),
                "agirlik_kg":     ag,
                "gerekce":        atama_gerekcesi(profil, ag, hafif_esigi),
            })
    return cikti


def kurye_ozet_gerekceleri(
    gerekceler: list[dict],
    n_kurye: int,
    profiller: list[dict],
    hafif_esigi: float = HAFIF_PAKET_ESIGI_KG,
) -> list[str]:
    """Her kurye icin TEK satirlik atama ozeti (UI kart icin)."""
    sonuc: list[str] = []
    for k_idx in range(n_kurye):
        kendine_ait = [g for g in gerekceler if g["kurye_idx"] == k_idx]
        if k_idx < len(profiller):
            profil = profiller[k_idx]
        else:
            profil = {"arac_tipi": "dizel_arac", "kapasite_kg": 50.0}
        arac = str(profil.get("arac_tipi", "dizel_arac"))
        arac_etiket = arac.replace("_", " ")
        kap = _kapasite_kg(profil)
        toplam_kg = sum(g["agirlik_kg"] for g in kendine_ait)
        hafif_n = sum(1 for g in kendine_ait if g["agirlik_kg"] <= hafif_esigi)
        agir_n  = len(kendine_ait) - hafif_n

        if not kendine_ait:
            sonuc.append("Atama yok — uygunsuz paket ya da boş rota")
            continue

        if arac in ECO_ARACLAR:
            if agir_n == 0:
                aciklama = (
                    f"{arac_etiket} eco profili → "
                    f"{hafif_n} hafif paket (≤{hafif_esigi:.0f} kg) atandı"
                )
            else:
                aciklama = (
                    f"{arac_etiket}: {hafif_n} hafif + {agir_n} ağır "
                    f"paket (kapasite {kap:.0f} kg yeterli)"
                )
        else:
            if hafif_n == 0:
                aciklama = (
                    f"{arac_etiket}: {agir_n} ağır paket → "
                    f"kapasite {kap:.0f} kg ile uygun"
                )
            else:
                aciklama = (
                    f"{arac_etiket}: {agir_n} ağır + {hafif_n} hafif "
                    f"paket (toplam {toplam_kg:.1f} kg / {kap:.0f} kg)"
                )
        sonuc.append(aciklama)
    return sonuc


def uygunsuz_paketler(
    noktalar: list[dict],
    profiller: list[dict],
) -> list[dict]:
    """Hicbir kuryenin alamayacagi paketleri tespit eder (on-kontrol).

    Returns: [{"nokta_idx", "ad", "agirlik_kg", "maks_kapasite"}, ...]
    Bos liste = tum paketler en az bir kuryeye uygun.
    """
    if not profiller:
        return []
    maks_kap = max(_kapasite_kg(p) for p in profiller)
    sorunlu: list[dict] = []
    for i, n in enumerate(noktalar):
        ag = float(n.get("agirlik", 0.0))
        if ag > maks_kap + 1e-9:
            sorunlu.append({
                "nokta_idx":     i + 1,
                "ad":            str(n.get("ad", f"Nokta {i + 1}")),
                "agirlik_kg":    ag,
                "maks_kapasite": maks_kap,
            })
    return sorunlu
