"""agents/baseline.py greedy testleri."""

import numpy as np
import pytest

from env.delivery_env import KuryeEnv
from agents.baseline import greedy_coz


@pytest.fixture
def matris():
    return np.array([
        [   0, 1000, 2000, 3000, 4000],
        [1000,    0, 1500, 2500, 3500],
        [2000, 1500,    0, 1000, 2000],
        [3000, 2500, 1000,    0, 1500],
        [4000, 3500, 2000, 1500,    0],
    ], dtype=np.float64)


def test_greedy_tum_teslimat(matris):
    """Greedy 4 siparişi 2 kuryeyle eksiksiz teslim eder."""
    env = KuryeEnv(
        mesafe_matrisi=matris, kurye_sayisi=2,
        siparis_agirliklari=[1.0, 1.0, 1.0, 1.0],
        kurye_kapasitesi=10.0,
    )
    rotalar, bilgi = greedy_coz(env)
    assert bilgi["teslim_edilen"] == 4
    assert bilgi["kalan_siparis"] == 0


def test_greedy_rota_depodan_baslar_depoda_biter(matris):
    env = KuryeEnv(mesafe_matrisi=matris, kurye_sayisi=2,
                   siparis_agirliklari=[1.0] * 4)
    rotalar, _ = greedy_coz(env)
    for rota in rotalar:
        assert rota[0] == 0
        assert rota[-1] == 0


def test_greedy_is_yuku_dengesi(matris):
    """Greedy dengeli atama yapmalı — fark çok büyük olmamalı."""
    env = KuryeEnv(mesafe_matrisi=matris, kurye_sayisi=2,
                   siparis_agirliklari=[1.0] * 4)
    _, bilgi = greedy_coz(env)
    mesafeler = bilgi["kurye_mesafeleri_m"]
    assert max(mesafeler) - min(mesafeler) < bilgi["toplam_mesafe_m"]
