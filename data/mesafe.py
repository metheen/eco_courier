"""
OSRM Table API kullanarak gerçek sürüş mesafesi matrisi oluşturur.
OSRM endpoint: http://router.project-osrm.org/table/v1/driving/

OSRM erişilemezse Haversine (kuş uçuşu × yol faktörü) ile fallback yapılır.
"""

import json
import math
import os

import numpy as np
import requests


# Şehir içi yol faktörü (Haversine kuş-uçuşu mesafeyi bu katsayıyla çarp)
HAVERSINE_YOL_FAKTORU = 1.35
HAVERSINE_ORT_HIZ_MS  = 8.33   # ~30 km/h (kentsel ortalama)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """İki koordinat arası kuş-uçuşu mesafe (metre)."""
    R = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def haversine_matrisi(
    coordinates: list[tuple[float, float]],
) -> tuple[np.ndarray, np.ndarray]:
    """Tüm çiftler için Haversine mesafe + tahmini süre matrisi (offline fallback)."""
    n = len(coordinates)
    mesafe = np.zeros((n, n), dtype=np.float64)
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            ku = haversine_m(*coordinates[i], *coordinates[j])
            mesafe[i, j] = ku * HAVERSINE_YOL_FAKTORU
    sure = mesafe / HAVERSINE_ORT_HIZ_MS
    return mesafe, sure


def get_distance_matrix(coordinates: list[tuple[float, float]]) -> np.ndarray:
    """
    OSRM Table API ile mesafe matrisi (metre).
    Geriye-dönük uyumluluk için yalnızca mesafe döndürür.
    Süre matrisi için get_mesafe_ve_sure_matrisi() kullanın.
    """
    matris, _ = get_mesafe_ve_sure_matrisi(coordinates)
    return matris


def get_mesafe_ve_sure_matrisi(
    coordinates: list[tuple[float, float]],
) -> tuple[np.ndarray, np.ndarray]:
    """
    OSRM Table API ile hem mesafe (metre) hem süre (saniye) matrisi.

    Args:
        coordinates: [(lat, lon), ...]

    Returns:
        (mesafe_matris_m, sure_matris_s) — ikisi de NxN np.float64
    """
    if len(coordinates) < 2:
        raise ValueError("En az 2 koordinat gereklidir.")

    coords_str = ";".join(f"{lon},{lat}" for lat, lon in coordinates)
    url = f"http://router.project-osrm.org/table/v1/driving/{coords_str}"

    try:
        # timeout=5: OSRM yanit vermezse uygulamayi kilitlemesin, Haversine fallback'a dussun
        response = requests.get(
            url,
            params={"annotations": "distance,duration"},
            timeout=5,
        )
        response.raise_for_status()
        data = response.json()

        if data.get("code") != "Ok":
            raise RuntimeError(
                f"OSRM API hatası — kod: {data.get('code')}, "
                f"mesaj: {data.get('message', 'belirtilmemiş')}"
            )

        distances = data.get("distances")
        durations = data.get("durations")
        if distances is None or durations is None:
            raise RuntimeError(
                "API yanıtında 'distances' veya 'durations' anahtarı bulunamadı."
            )

        return (
            np.array(distances, dtype=np.float64),
            np.array(durations, dtype=np.float64),
        )

    except (
        requests.exceptions.ConnectionError,
        requests.exceptions.Timeout,
        requests.exceptions.HTTPError,
        RuntimeError,
    ) as exc:
        # OSRM'ye ulasilamadi veya gecersiz yanit → Haversine fallback
        print(
            f"⚠️ OSRM erişilemiyor ({type(exc).__name__}); "
            "Haversine (kuş uçuşu × 1.35) fallback'ı kullanılıyor."
        )
        return haversine_matrisi(coordinates)


# ---------------------------------------------------------------------------
# Proje genelinde kullanılan yardımcı fonksiyonlar
# ---------------------------------------------------------------------------

def koordinatlardan_matris_olustur() -> np.ndarray:
    """koordinatlar.py'deki TUM_NOKTALAR listesini kullanarak mesafe matrisi üretir."""
    from data.koordinatlar import TUM_NOKTALAR

    coords = [(n["lat"], n["lon"]) for n in TUM_NOKTALAR]
    return get_distance_matrix(coords)


def matrisi_kaydet(dosya: str = "data/mesafe_matrisi.json") -> np.ndarray:
    """Mesafe matrisini JSON dosyasına kaydeder ve numpy dizisi olarak döner."""
    from data.koordinatlar import TUM_NOKTALAR

    matris = koordinatlardan_matris_olustur()
    veri = {
        "noktalar": [n["ad"] for n in TUM_NOKTALAR],
        "birim": "metre",
        "matris": matris.tolist(),
    }
    with open(dosya, "w", encoding="utf-8") as f:
        json.dump(veri, f, indent=2, ensure_ascii=False)
    print(f"Matris kaydedildi: {dosya}")
    return matris


def matrisi_yukle(dosya: str = "data/mesafe_matrisi.json") -> np.ndarray:
    """JSON dosyasından matris yükler; dosya yoksa OSRM'den çekip kaydeder."""
    if os.path.exists(dosya):
        with open(dosya, encoding="utf-8") as f:
            return np.array(json.load(f)["matris"], dtype=np.float64)
    return matrisi_kaydet(dosya)


def mesafe_sure_yukle(
    coords: list[tuple[float, float]] | None = None,
    dosya: str = "data/mesafe_matrisi.json",
) -> tuple[np.ndarray, np.ndarray]:
    """
    Önbellekten mesafe + süre matrisini okur; yoksa veya eski format ise OSRM'den çeker.
    JSON formatı:
        {
            "noktalar": [...],
            "birim": "metre",
            "matris":     [[...]],   # metre
            "sure_birim": "saniye",
            "sure_matris":[[...]]    # saniye
        }
    """
    if os.path.exists(dosya):
        with open(dosya, encoding="utf-8") as f:
            v = json.load(f)
        if v.get("birim") == "metre" and "sure_matris" in v:
            return (
                np.array(v["matris"], dtype=np.float64),
                np.array(v["sure_matris"], dtype=np.float64),
            )

    if coords is None:
        from data.koordinatlar import TUM_NOKTALAR
        coords = [(n["lat"], n["lon"]) for n in TUM_NOKTALAR]
        nokta_adlari = [n["ad"] for n in TUM_NOKTALAR]
    else:
        nokta_adlari = [f"N{i}" for i in range(len(coords))]

    mesafe, sure = get_mesafe_ve_sure_matrisi(coords)
    os.makedirs(os.path.dirname(dosya) or ".", exist_ok=True)
    with open(dosya, "w", encoding="utf-8") as f:
        json.dump(
            {
                "noktalar":    nokta_adlari,
                "birim":       "metre",
                "matris":      mesafe.tolist(),
                "sure_birim":  "saniye",
                "sure_matris": sure.tolist(),
            },
            f, indent=2, ensure_ascii=False,
        )
    return mesafe, sure


# ---------------------------------------------------------------------------
# Test bloğu
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Isparta'dan temsili 1 depo + 3 sipariş noktası
    lokasyonlar = {
        "Depo — Isparta Merkez":          (37.7648, 30.5566),
        "Sipariş 1 — Isparta Belediyesi": (37.7653, 30.5548),
        "Sipariş 2 — SDU Hastanesi":      (37.7512, 30.5605),
        "Sipariş 3 — Isparta Garı":       (37.7580, 30.5490),
    }

    isimler = list(lokasyonlar.keys())
    koordinatlar = list(lokasyonlar.values())

    print("=" * 60)
    print("OSRM Mesafe Matrisi Testi — Isparta")
    print("=" * 60)
    for i, (isim, (lat, lon)) in enumerate(lokasyonlar.items()):
        print(f"  [{i}] {isim}: ({lat}, {lon})")
    print()

    try:
        print("OSRM API'den gerçek sürüş mesafeleri alınıyor...")
        matris = get_distance_matrix(koordinatlar)

        n = len(isimler)
        col_w = 12

        # Başlık satırı
        print("\nMesafe Matrisi (metre):\n")
        baslik = f"{'':38s}" + "".join(f"[{i}]{' ' * (col_w - 3)}" for i in range(n))
        print(baslik)
        print("-" * (38 + n * col_w))

        for i in range(n):
            etiket = f"[{i}] {isimler[i][:33]:33s}"
            degerler = "".join(f"{matris[i, j]:>{col_w}.0f}" for j in range(n))
            print(etiket + degerler)

        print()
        print(f"Diyagonal sifir mi?        {np.all(np.diag(matris) == 0)}")
        maks_asimetri = float(np.max(np.abs(matris - matris.T)))
        print(f"Maks asimetri (git-gel):   {maks_asimetri:.1f} m")
        print(f"Matris sekli:              {matris.shape}")
        print(f"dtype:                     {matris.dtype}")

    except Exception as hata:
        print(f"\nHata: {hata}")
