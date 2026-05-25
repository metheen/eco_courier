"""data/mesafe.py testleri — Haversine fallback dahil."""

import numpy as np
import pytest

from data.mesafe import haversine_m, haversine_matrisi


def test_haversine_sifir():
    """Aynı noktaya mesafe sıfır."""
    assert haversine_m(37.7648, 30.5566, 37.7648, 30.5566) == pytest.approx(0.0, abs=1e-6)


def test_haversine_simetrik():
    """A→B = B→A."""
    a = haversine_m(37.76, 30.55, 37.78, 30.57)
    b = haversine_m(37.78, 30.57, 37.76, 30.55)
    assert a == pytest.approx(b)


def test_haversine_isparta_bilinen_mesafe():
    """Isparta merkez → ~2 km kuzey, ~2 km olmalı (kuş uçuşu)."""
    # 0.018° lat ≈ 2 km
    d = haversine_m(37.76, 30.55, 37.778, 30.55)
    assert 1900 < d < 2100  # ~2 km tolerans


def test_haversine_matrisi_boyut():
    coords = [(37.76, 30.55), (37.78, 30.57), (37.75, 30.56)]
    mesafe, sure = haversine_matrisi(coords)
    assert mesafe.shape == (3, 3)
    assert sure.shape == (3, 3)


def test_haversine_matrisi_diyagonal_sifir():
    coords = [(37.76, 30.55), (37.78, 30.57), (37.75, 30.56)]
    mesafe, _ = haversine_matrisi(coords)
    assert np.all(np.diag(mesafe) == 0)


def test_haversine_yol_faktoru_uygulandi():
    """Matristeki mesafe ham Haversine'den büyük (yol faktörü > 1)."""
    coords = [(37.76, 30.55), (37.78, 30.57)]
    mesafe, _ = haversine_matrisi(coords)
    ham = haversine_m(*coords[0], *coords[1])
    assert mesafe[0, 1] > ham
