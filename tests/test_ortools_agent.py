"""OR-Tools ajanı smoke testleri."""

import numpy as np
import pytest

from agents.ortools_agent import ORTOOLS_AVAILABLE, ORToolsAgent


def test_ortools_import_guvenli():
    """ortools kurulu olmasa bile proje modülü import edilebilmeli."""
    assert isinstance(ORTOOLS_AVAILABLE, bool)


@pytest.mark.skipif(not ORTOOLS_AVAILABLE, reason="ortools kurulu degil")
def test_ortools_kucuk_vrptw_cozer():
    matris = np.array([
        [0, 1000, 2000],
        [1000, 0, 1200],
        [2000, 1200, 0],
    ], dtype=float)
    sure = matris / 10.0
    agent = ORToolsAgent(
        mesafe_matrisi=matris,
        sure_matrisi=sure,
        n_kurye=1,
        siparis_agirliklari=[1.0, 1.0],
        kurye_kapasiteleri=[10.0],
        zaman_pencereleri=[(540, 1080), (540, 1080), (540, 1080)],
        time_limit_s=1,
    )
    rotalar, bilgi = agent.coz()
    assert rotalar[0][0] == 0
    assert rotalar[0][-1] == 0
    assert bilgi["teslim_edilen"] == 2
