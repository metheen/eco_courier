"""OSRM Route API — gerçek sürüş geometrisi (sokak/cadde takibi)."""

import requests


def get_route_geometry(
    coords: list[tuple[float, float]],
    timeout: float = 5.0,
) -> list[list[float]] | None:
    """
    OSRM Route API'den birden fazla noktayı sırayla birleştiren gerçek
    sürüş yolunun koordinatlarını çeker.

    Args:
        coords: [(lat, lon), ...] — kuryenin uğrayacağı sıralı noktalar.
        timeout: API timeout saniyesi (varsayılan 8 sn).

    Returns:
        [[lat, lon], ...]  — folium.PolyLine için doğrudan kullanılabilir liste.
        Hata durumunda None döner (çağıran fallback yapmalı).
    """
    if len(coords) < 2:
        return None

    # OSRM "boylam,enlem" ister, ";" ile ayrılmış
    coord_str = ";".join(f"{lon},{lat}" for lat, lon in coords)
    url = f"http://router.project-osrm.org/route/v1/driving/{coord_str}"

    try:
        r = requests.get(
            url,
            params={"geometries": "geojson", "overview": "full"},
            timeout=timeout,
        )
        r.raise_for_status()
        data = r.json()

        if data.get("code") != "Ok":
            return None

        # GeoJSON: [lon, lat] sırasında → folium [lat, lon] sırasına çevir
        geojson_coords = data["routes"][0]["geometry"]["coordinates"]
        return [[lat, lon] for lon, lat in geojson_coords]

    except (requests.exceptions.RequestException, KeyError, IndexError, ValueError):
        # ConnectionError, Timeout, HTTPError, JSON hatası, eksik anahtar...
        return None
