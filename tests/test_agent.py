"""QLearningAgent testleri."""

import os
import numpy as np
import pytest

from agents.rl_agent import QLearningAgent


@pytest.fixture
def kucuk_ajan():
    return QLearningAgent(n_states=4096, n_actions=5, n_kurye=3, seed=42)


def test_q_tablo_boyutu(kucuk_ajan):
    assert len(kucuk_ajan.q_tables) == 3
    assert kucuk_ajan.q_tables[0].shape == (4096, 5)


def test_durum_hash_deterministik(kucuk_ajan):
    """Aynı gözlem → aynı indeks (deterministik)."""
    obs = np.zeros(3 * 3 + 5, dtype=np.float32)
    obs[4] = 1.0
    obs[5] = 1.0
    assert kucuk_ajan._durum_idx(obs) == kucuk_ajan._durum_idx(obs)


def test_durum_hash_farkli_durumlar(kucuk_ajan):
    """Farklı durumlar farklı indeks vermeli (büyük olasılıkla)."""
    obs1 = np.zeros(3 * 3 + 5, dtype=np.float32)
    obs2 = obs1.copy()
    obs2[3] = 1.0  # tek bit fark
    obs3 = obs1.copy()
    obs3[0] = 0.5  # konum fark
    idxs = {kucuk_ajan._durum_idx(o) for o in (obs1, obs2, obs3)}
    assert len(idxs) >= 2  # en az iki farklı indeks


def test_aksiyon_secim_uzunlugu(kucuk_ajan):
    obs = np.zeros(3 * 3 + 5, dtype=np.float32)
    aks = kucuk_ajan.aksiyon_sec(obs)
    assert len(aks) == 3
    assert all(0 <= a < 5 for a in aks)


def test_aksiyon_greedy(kucuk_ajan):
    """ε=0 → en yüksek Q değerli aksiyon seçilir."""
    obs = np.zeros(3 * 3 + 5, dtype=np.float32)
    idx = kucuk_ajan._durum_idx(obs)
    kucuk_ajan.q_tables[0][idx, 2] = 99.0
    kucuk_ajan.epsilon = 0.0
    aks = kucuk_ajan.aksiyon_sec(obs)
    assert aks[0] == 2


def test_ogrenme_q_degisir(kucuk_ajan):
    """ogren() çağrısı Q-tabloyu günceller."""
    obs = np.zeros(3 * 3 + 5, dtype=np.float32)
    yeni = obs.copy()
    yeni[3] = 1.0
    idx = kucuk_ajan._durum_idx(obs)
    onceki = kucuk_ajan.q_tables[0][idx, 0]
    kucuk_ajan.ogren(obs, [0, 0, 0], odul=-1.0, yeni_obs=yeni, bitti=False)
    assert kucuk_ajan.q_tables[0][idx, 0] != onceki


def test_epsilon_azalir(kucuk_ajan):
    onceki = kucuk_ajan.epsilon
    obs = np.zeros(3 * 3 + 5, dtype=np.float32)
    kucuk_ajan.ogren(obs, [0, 0, 0], -1.0, obs, False)
    assert kucuk_ajan.epsilon < onceki


def test_epsilon_min_korunur(kucuk_ajan):
    kucuk_ajan.epsilon = kucuk_ajan.epsilon_min
    obs = np.zeros(3 * 3 + 5, dtype=np.float32)
    for _ in range(100):
        kucuk_ajan.ogren(obs, [0, 0, 0], -1.0, obs, False)
    assert kucuk_ajan.epsilon == kucuk_ajan.epsilon_min


def test_save_load_roundtrip(kucuk_ajan, tmp_path):
    """save → load → aynı Q değerleri."""
    obs = np.zeros(3 * 3 + 5, dtype=np.float32)
    idx = kucuk_ajan._durum_idx(obs)
    kucuk_ajan.q_tables[1][idx, 3] = 42.0
    kucuk_ajan.epsilon = 0.123

    dosya = str(tmp_path / "model.npz")
    kucuk_ajan.save(dosya)
    yuklenen = QLearningAgent.load(dosya)

    assert yuklenen.n_kurye == 3
    assert yuklenen.n_actions == 5
    assert yuklenen.q_tables[1][idx, 3] == 42.0
    assert abs(yuklenen.epsilon - 0.123) < 1e-6
