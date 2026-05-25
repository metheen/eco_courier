"""Google OR-Tools VRPTW referans çözücü.

OR-Tools opsiyonel bağımlılıktır. Paket kurulu değilse bu modül import
edilebilir kalır; çözüm çağrısı açıklayıcı ImportError yükseltir.
"""

from __future__ import annotations

import importlib.util
import os
import time
import numpy as np

pywrapcp = None
routing_enums_pb2 = None
ORTOOLS_ENABLED = os.environ.get("ECOCOURIER_ENABLE_ORTOOLS") == "1"
ORTOOLS_AVAILABLE = ORTOOLS_ENABLED and importlib.util.find_spec("ortools") is not None
ORTOOLS_IMPORT_ERROR = None


def _ortools_yukle():
    """OR-Tools'u sadece kullanılacağı anda yükle."""
    global pywrapcp, routing_enums_pb2, ORTOOLS_AVAILABLE, ORTOOLS_IMPORT_ERROR

    if pywrapcp is not None and routing_enums_pb2 is not None:
        return pywrapcp, routing_enums_pb2

    if not ORTOOLS_ENABLED:
        raise ImportError(
            "OR-Tools bu ortamda varsayılan olarak kapalı. Etkinleştirmek için "
            "`ECOCOURIER_ENABLE_ORTOOLS=1 streamlit run app.py` kullanın."
        )

    try:
        from ortools.constraint_solver import pywrapcp as _pywrapcp
        from ortools.constraint_solver import routing_enums_pb2 as _routing_enums_pb2
    except Exception as exc:  # pragma: no cover - ortam bağımlı
        ORTOOLS_AVAILABLE = False
        ORTOOLS_IMPORT_ERROR = exc
        detay = f" Detay: {exc}" if exc else ""
        raise ImportError(
            "OR-Tools yüklenemedi. `pip install --force-reinstall "
            "\"ortools>=9.8\" \"protobuf>=5.26,<6\"` çalıştırın."
            f"{detay}"
        ) from exc

    pywrapcp = _pywrapcp
    routing_enums_pb2 = _routing_enums_pb2
    ORTOOLS_AVAILABLE = True
    ORTOOLS_IMPORT_ERROR = None
    return pywrapcp, routing_enums_pb2


class ORToolsAgent:
    """Kapasite ve zaman penceresi destekli VRPTW çözücü."""

    def __init__(
        self,
        mesafe_matrisi: np.ndarray,
        sure_matrisi: np.ndarray | None = None,
        n_kurye: int = 3,
        siparis_agirliklari: list[float] | np.ndarray | None = None,
        kurye_kapasiteleri: list[float] | np.ndarray | None = None,
        zaman_pencereleri: list[tuple[float, float]] | None = None,
        co2_katsayisi: float = 0.00021,
        time_limit_s: int = 5,
    ):
        self.matris = np.asarray(mesafe_matrisi, dtype=np.float64)
        if self.matris.ndim != 2 or self.matris.shape[0] != self.matris.shape[1]:
            raise ValueError("mesafe_matrisi N×N kare matris olmalı.")

        self.sure_matrisi = (
            np.asarray(sure_matrisi, dtype=np.float64)
            if sure_matrisi is not None else None
        )
        self.n_nokta = self.matris.shape[0]
        self.n_siparis = self.n_nokta - 1
        self.n_kurye = int(n_kurye)
        self.co2_katsayisi = float(co2_katsayisi)
        self.time_limit_s = int(time_limit_s)

        if siparis_agirliklari is None:
            siparis_agirliklari = [1.0] * self.n_siparis
        agirlik = list(siparis_agirliklari)
        if len(agirlik) == self.n_siparis:
            agirlik = [0.0] + agirlik
        if len(agirlik) != self.n_nokta:
            raise ValueError(
                f"siparis_agirliklari uzunlugu {self.n_siparis} ya da {self.n_nokta} olmali."
            )
        self.agirliklar = [float(x) for x in agirlik]

        if kurye_kapasiteleri is None:
            kurye_kapasiteleri = [50.0] * self.n_kurye
        self.kapasiteler = [float(x) for x in kurye_kapasiteleri]
        if len(self.kapasiteler) != self.n_kurye:
            raise ValueError(f"kurye_kapasiteleri uzunlugu {self.n_kurye} olmali.")

        if zaman_pencereleri is None:
            zaman_pencereleri = [(540.0, 1080.0)] * self.n_nokta
        if len(zaman_pencereleri) != self.n_nokta:
            raise ValueError(f"zaman_pencereleri uzunlugu {self.n_nokta} olmali.")
        self.zaman_pencereleri = [(float(a), float(b)) for a, b in zaman_pencereleri]

    def coz(self) -> tuple[list[list[int]], dict]:
        _pywrapcp, _routing_enums_pb2 = _ortools_yukle()

        baslangic = time.perf_counter()
        distance = np.rint(self.matris).astype(np.int64)
        if self.sure_matrisi is not None:
            duration_min = np.rint(self.sure_matrisi / 60.0).astype(np.int64)
        else:
            # 25 km/h fallback: metre -> dakika
            duration_min = np.rint((self.matris / 1000.0) / 25.0 * 60.0).astype(np.int64)

        manager = _pywrapcp.RoutingIndexManager(self.n_nokta, self.n_kurye, 0)
        routing = _pywrapcp.RoutingModel(manager)

        def distance_cb(from_index, to_index):
            a = manager.IndexToNode(from_index)
            b = manager.IndexToNode(to_index)
            return int(distance[a, b])

        dist_cb_idx = routing.RegisterTransitCallback(distance_cb)
        routing.SetArcCostEvaluatorOfAllVehicles(dist_cb_idx)

        def demand_cb(from_index):
            node = manager.IndexToNode(from_index)
            return int(round(self.agirliklar[node] * 1000))

        demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_cb)
        routing.AddDimensionWithVehicleCapacity(
            demand_cb_idx,
            0,
            [int(round(k * 1000)) for k in self.kapasiteler],
            True,
            "Capacity",
        )

        def time_cb(from_index, to_index):
            a = manager.IndexToNode(from_index)
            b = manager.IndexToNode(to_index)
            service = 3 if a != 0 else 0
            return int(duration_min[a, b]) + service

        time_cb_idx = routing.RegisterTransitCallback(time_cb)
        horizon = int(max(d for _, d in self.zaman_pencereleri) + 24 * 60)
        routing.AddDimension(time_cb_idx, 60 * 12, horizon, False, "Time")
        time_dim = routing.GetDimensionOrDie("Time")
        for node, (ready, due) in enumerate(self.zaman_pencereleri):
            idx = manager.NodeToIndex(node)
            time_dim.CumulVar(idx).SetRange(int(round(ready)), int(round(due)))
        for vehicle in range(self.n_kurye):
            start = routing.Start(vehicle)
            end = routing.End(vehicle)
            ready, due = self.zaman_pencereleri[0]
            time_dim.CumulVar(start).SetRange(int(round(ready)), int(round(due)))
            time_dim.CumulVar(end).SetRange(0, horizon)

        params = _pywrapcp.DefaultRoutingSearchParameters()
        params.first_solution_strategy = (
            _routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        )
        params.local_search_metaheuristic = (
            _routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        )
        params.time_limit.FromSeconds(max(self.time_limit_s, 1))

        solution = routing.SolveWithParameters(params)
        cozum_suresi = time.perf_counter() - baslangic
        if solution is None:
            rotalar = [[0, 0] for _ in range(self.n_kurye)]
            bilgi = self._rotalar_bilgi(rotalar)
            bilgi["cozum_suresi_s"] = cozum_suresi
            bilgi["cozum_bulundu"] = False
            return rotalar, bilgi

        rotalar: list[list[int]] = []
        for vehicle in range(self.n_kurye):
            idx = routing.Start(vehicle)
            rota = [0]
            while not routing.IsEnd(idx):
                idx = solution.Value(routing.NextVar(idx))
                node = manager.IndexToNode(idx)
                rota.append(int(node))
            if rota[-1] != 0:
                rota.append(0)
            rotalar.append(rota)

        bilgi = self._rotalar_bilgi(rotalar)
        bilgi["cozum_suresi_s"] = cozum_suresi
        bilgi["cozum_bulundu"] = True
        return rotalar, bilgi

    def _rotalar_bilgi(self, rotalar: list[list[int]]) -> dict:
        kurye_mesafeleri = []
        kurye_yukleri = []
        for rota in rotalar:
            mesafe = sum(
                float(self.matris[rota[i], rota[i + 1]])
                for i in range(len(rota) - 1)
            )
            yuk = sum(float(self.agirliklar[d]) for d in rota if d > 0)
            kurye_mesafeleri.append(mesafe)
            kurye_yukleri.append(yuk)

        mesafe_arr = np.array(kurye_mesafeleri) if kurye_mesafeleri else np.zeros(1)
        teslim_set = {d for r in rotalar for d in r if d > 0}
        teslim_edilen = len(teslim_set)
        kalan = self.n_siparis - teslim_edilen
        toplam_mesafe_m = float(sum(kurye_mesafeleri))
        toplam_co2_kg = toplam_mesafe_m * self.co2_katsayisi

        return {
            "teslim_edilen": teslim_edilen,
            "kalan_siparis": kalan,
            "kurye_mesafeleri_m": list(kurye_mesafeleri),
            "kurye_yukleri_kg": list(kurye_yukleri),
            "toplam_mesafe_m": toplam_mesafe_m,
            "toplam_co2_kg": toplam_co2_kg,
            "maks_mesafe_farki_m": float(mesafe_arr.max() - mesafe_arr.min()),
            "mesafe_varyans_m2": float(np.var(mesafe_arr)),
            "mesafe_std_m": float(np.std(mesafe_arr)),
            "kalan": kalan,
            "mesafeler": list(kurye_mesafeleri),
            "toplam_co2": toplam_co2_kg,
        }
