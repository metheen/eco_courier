"""
Karinca Kolonisi Optimizasyonu (Ant Colony Optimization — ACO)
==============================================================

Bu modul, Multi-Agent Q-Learning ajaninin urettigi cozumleri kiyaslamak icin
klasik bir meta-sezgisel olan ACO'yu coklu kurye (k-VRP) problemine uyarlar.

ACO neyden ilham alir?
----------------------
Gercek karincalar, yuva ile yiyecek arasinda yol uzerine "feromon" salgilar.
Bir yol ne kadar cok karinca tarafindan kullanilirsa o kadar feromon birikir
ve digerleri de o yola yonelir. Zamanla feromon buharlasir, kotu yollar
unutulur. Bu pozitif geri besleme + unutma dengesi, kolonidir kollektif
olarak kisa yol bulmaya yonlendirir.

Algoritmanin matematiksel ozeti
-------------------------------
Her karinca, mevcut konumundan (i) bir sonraki dugumu (j) olasiliksal secer:

        tau[i,j]^alpha  *  eta[i,j]^beta
P(j|i) = ────────────────────────────────────
         Σ_k  tau[i,k]^alpha  *  eta[i,k]^beta

Burada:
  tau  = feromon yogunlugu (sosyal hafiza)
  eta  = gorunurluk (1 / mesafe — yakin nokta daha cazip)
  alpha = feromonun secimdeki agirligi  (~1.0 onerilir)
  beta  = mesafenin secimdeki agirligi  (~3-5; biraz acgozlu olsun)

Her iterasyondan sonra feromon hem buharlasir hem de iyi cozumlerden takviye
alir:
    tau[i,j] <- (1 - rho) * tau[i,j]                # buharlasma
    tau[i,j] <- tau[i,j] + Q / L_iyi                # iyi cozum takviyesi

Coklu kurye uyarlamasi
----------------------
Bizim problemimizde TEK karinca degil, TEK k-kuryeli filo bir cozum uretir.
Bir karincanin yaptiklari:
  1. Tum kuryeler depoda baslar.
  2. Tum siparisler bitene kadar:
       - O an en az mesafeye sahip kurye sirayi alir (is yuku dengesi)
       - O kurye, kapasitesini asmadan ve teslim edilmemis siparisler
         arasindan olasiliksal olarak birini secer
       - Kapasite asilirsa otomatik depoya doner (yuk bosaltma)
  3. Tum siparisler bittiginde her kurye depoya doner.

Maliyet fonksiyonu: toplam_mesafe + 2 * mesafe_std (adaletsizlik penaltisi).
Bu, env'deki RL odul tasarimi ile felsefe olarak ortuser.
"""

import time
import numpy as np

from env.atama import (
    kurye_paket_alabilir_mi,
    kurye_paket_tercih_skoru,
)


class ACOAgent:
    """
    Coklu kurye Vehicle Routing Problem (VRP) icin Karinca Kolonisi cozucu.

    Parametreler
    ------------
    mesafe_matrisi      : (N x N) metre cinsinden mesafe matrisi.
                          Indeks 0 = depo, 1..N-1 = teslimat noktalari.
    n_kurye             : Filodaki kurye sayisi.
    siparis_agirliklari : Her teslimatin kg cinsinden agirligi.
                          Uzunluk N-1 (depo haric) veya N (depo dahil) olabilir.
    kurye_kapasitesi    : Kuryenin maksimum yuk kapasitesi (kg).
    co2_katsayisi       : Metre basina kg CO2 emisyonu (arac tipine gore).
    n_ants              : Iterasyon basina karinca sayisi (cozum cesitliligi).
    n_iter              : Iterasyon sayisi (kolominin "ogrenme suresi").
    alpha               : Feromon agirligi.
    beta                : Mesafenin agirligi.
    rho                 : Feromon buharlasma orani (0..1).
    Q                   : Feromon takviye sabiti.
    seed                : Tekrarlanabilirlik icin tohum.
    """

    def __init__(
        self,
        mesafe_matrisi: np.ndarray,
        n_kurye: int = 3,
        siparis_agirliklari: list[float] | np.ndarray | None = None,
        kurye_kapasitesi: float = 50.0,
        co2_katsayisi: float = 0.00021,
        n_ants: int = 25,
        n_iter: int = 60,
        alpha: float = 1.0,
        beta: float = 4.0,
        rho: float = 0.15,
        Q: float = 100.0,
        seed: int | None = None,
        # ── Per-kurye profil (kapasite + arac tipi) — opsiyonel, geriye uyumlu ──
        kurye_kapasiteleri: list[float] | np.ndarray | None = None,
        kurye_arac_tipleri: list[str] | None = None,
    ):
        # ── Problem girdileri ────────────────────────────────────────────────
        self.matris = np.asarray(mesafe_matrisi, dtype=np.float64)
        if self.matris.ndim != 2 or self.matris.shape[0] != self.matris.shape[1]:
            raise ValueError("mesafe_matrisi N×N kare matris olmalı.")

        self.n_nokta   = self.matris.shape[0]
        self.n_siparis = self.n_nokta - 1
        self.n_kurye   = int(n_kurye)
        self.co2_katsayisi = float(co2_katsayisi)
        self.kapasite      = float(kurye_kapasitesi)

        # Per-kurye kapasite/arac profili. None ise hepsi varsayilan deger alir.
        if kurye_kapasiteleri is None:
            self.kapasiteler = [float(kurye_kapasitesi)] * self.n_kurye
        else:
            self.kapasiteler = [float(x) for x in kurye_kapasiteleri]
            if len(self.kapasiteler) != self.n_kurye:
                raise ValueError(
                    f"kurye_kapasiteleri uzunlugu {self.n_kurye} olmali."
                )
        if kurye_arac_tipleri is None:
            self.arac_tipleri = ["dizel_arac"] * self.n_kurye
        else:
            self.arac_tipleri = [str(x) for x in kurye_arac_tipleri]
            if len(self.arac_tipleri) != self.n_kurye:
                raise ValueError(
                    f"kurye_arac_tipleri uzunlugu {self.n_kurye} olmali."
                )
        # Tek satirlik profil sozlugu cache (atama.py yardimcilarina vermek icin)
        self._profiller = [
            {"arac_tipi": self.arac_tipleri[k], "kapasite_kg": self.kapasiteler[k]}
            for k in range(self.n_kurye)
        ]

        # Agirliklari her zaman uzunlugu N olacak sekilde tut (indeks 0 = depo = 0 kg)
        if siparis_agirliklari is None:
            siparis_agirliklari = [1.0] * self.n_siparis
        sa = list(siparis_agirliklari)
        if len(sa) == self.n_siparis:
            self.agirliklar = np.array([0.0] + sa, dtype=np.float64)
        elif len(sa) == self.n_nokta:
            self.agirliklar = np.array(sa, dtype=np.float64)
        else:
            raise ValueError(
                f"siparis_agirliklari uzunlugu {self.n_siparis} ya da {self.n_nokta} olmali."
            )

        # ── ACO hiperparametreleri ───────────────────────────────────────────
        self.n_ants = int(n_ants)
        self.n_iter = int(n_iter)
        self.alpha  = float(alpha)
        self.beta   = float(beta)
        self.rho    = float(rho)
        self.Q      = float(Q)

        if seed is not None:
            np.random.seed(seed)

        # ── Gorunurluk (heuristic): eta[i,j] = 1 / d[i,j] ────────────────────
        # Sifira bolme korumasi: 0 ve negatif degerleri 1.0 yap (kosegen vs.)
        ms = self.matris.copy()
        ms[ms <= 0] = 1.0
        self.eta = 1.0 / ms
        np.fill_diagonal(self.eta, 0.0)  # kendi konumuna donme yasak

        # ── Feromon matrisi — baslangic homojen kucuk deger ──────────────────
        # Yuksek deger karincalari rastgele yapar, dusuk deger hizli sokar:
        # ortalama yaklasimi 1 / n kullanmak yaygin bir tercih.
        baslangic_tau = 1.0 / max(self.n_siparis, 1)
        self.tau = np.full_like(self.matris, baslangic_tau, dtype=np.float64)
        np.fill_diagonal(self.tau, 0.0)

        # ── Sonuc/durum hafizasi ─────────────────────────────────────────────
        self.en_iyi_rotalar:  list[list[int]] | None = None
        self.en_iyi_maliyet:  float = float("inf")
        self.cozum_suresi_s:  float = 0.0
        self.iter_gecmisi:    list[float] = []   # her iterasyondaki en iyi maliyet

    # ─────────────────────────────────────────────────────────────────────────
    # Ana cozucu — n_iter * n_ants kez calisir, en iyi cozumu doner
    # ─────────────────────────────────────────────────────────────────────────

    def coz(self) -> tuple[list[list[int]], dict]:
        """
        ACO'yu calistirir ve en iyi rota setini doner.

        Returns
        -------
        rotalar : her kurye icin [0, ..., 0] formatinda dugum sirasi
        bilgi   : env._bilgi() ile yapisal olarak uyumlu sozluk
                  (toplam_mesafe_m, toplam_co2_kg, kurye_mesafeleri_m, vs.)
                  + cozum_suresi_s (ACO'nun wall-clock suresi)
        """
        baslangic = time.perf_counter()

        for it in range(self.n_iter):
            # Bu iterasyonda her karincanin cozumunu topla
            iter_cozumler: list[tuple[list[list[int]], float]] = []
            for _ in range(self.n_ants):
                rotalar, maliyet = self._bir_karinca_kos()
                iter_cozumler.append((rotalar, maliyet))

                # Tum-zamanlarin en iyisi guncellenir mi?
                if maliyet < self.en_iyi_maliyet:
                    self.en_iyi_maliyet = maliyet
                    self.en_iyi_rotalar = [r[:] for r in rotalar]

            # ── Feromon guncelleme ───────────────────────────────────────────
            # 1) Buharlasma — eski izler zayiflar, sistem unutkan kalir
            self.tau *= (1.0 - self.rho)

            # 2) Elit takviyesi — bu iterasyonun en iyi %20 karincasi katki yapar
            iter_cozumler.sort(key=lambda x: x[1])
            elit_sayi = max(1, self.n_ants // 5)
            for rotalar_e, maliyet_e in iter_cozumler[:elit_sayi]:
                takviye = self.Q / max(maliyet_e, 1.0)
                for rota in rotalar_e:
                    for i in range(len(rota) - 1):
                        a, b = rota[i], rota[i + 1]
                        # Simetrik problem icin her iki yon de guclendirilir
                        self.tau[a, b] += takviye
                        self.tau[b, a] += takviye

            # 3) Global en iyi takviyesi — yakinsama hizlandirici
            if self.en_iyi_rotalar is not None:
                takviye_global = 2.0 * self.Q / max(self.en_iyi_maliyet, 1.0)
                for rota in self.en_iyi_rotalar:
                    for i in range(len(rota) - 1):
                        a, b = rota[i], rota[i + 1]
                        self.tau[a, b] += takviye_global
                        self.tau[b, a] += takviye_global

            self.iter_gecmisi.append(self.en_iyi_maliyet)

        self.cozum_suresi_s = time.perf_counter() - baslangic

        # Tutarli cikti — hicbir cozum bulunamadiysa bos rotalar (savunma)
        rotalar = (
            self.en_iyi_rotalar
            if self.en_iyi_rotalar is not None
            else [[0, 0] for _ in range(self.n_kurye)]
        )
        bilgi = self._rotalar_bilgi(rotalar)
        bilgi["cozum_suresi_s"] = self.cozum_suresi_s
        bilgi["iter_gecmisi"]   = list(self.iter_gecmisi)
        bilgi["arac_tipi"]      = None   # disaridan set edilebilir
        return rotalar, bilgi

    # ─────────────────────────────────────────────────────────────────────────
    # Tek bir karincanin TAM cozum insasi (k kurye, kapasite kisitli)
    # ─────────────────────────────────────────────────────────────────────────

    def _bir_karinca_kos(self) -> tuple[list[list[int]], float]:
        """
        Bir karinca = k kurye ile tum siparisleri teslim eden bir cozum.

        Strateji (greedy+stochastic hibrit + paket-arac uygunlugu):
          • Her secim adiminda en az toplam mesafeye sahip kurye sirayi alir
            (boylelikle is yuku dogal olarak dengelenir)
          • O kurye, mevcut konumundan olasiliksal olarak bir teslim edilmemis
            ve kapasiteye sigan siparis secer
          • Secim olasiligi ek olarak ARAC TERCIH SKORU ile carpilir:
              - eco arac + hafif paket → 2.5x
              - motorlu arac + agir paket → 1.6x
          • Tek paket bile kuryenin TOPLAM kapasitesini asiyorsa o kurye
            o paketi HIC alamaz (sert kisit, atama.kurye_paket_alabilir_mi)
          • Kapasite asilirsa kurye otomatik depoya doner ve yuku bosaltir
          • Tum siparisler bitince her kurye depoya doner
        """
        # Yerel durum — env'i mutate etmek yerine kendi simulasyonumuzu yapariz
        kurye_konum  = [0] * self.n_kurye
        kurye_mesafe = [0.0] * self.n_kurye
        kurye_yuk    = [0.0] * self.n_kurye
        rotalar: list[list[int]] = [[0] for _ in range(self.n_kurye)]
        teslim = np.zeros(self.n_siparis, dtype=bool)

        # Sonsuz dongu koruyucu: her teslimat icin en fazla 2-3 adim olur
        max_adim = self.n_siparis * 4 + 10
        adim = 0

        # Hicbir kuryeye sigmayan paketler (hard reject) — onlari skip et
        hic_sigmayan = {
            int(i) for i, ag in enumerate(self.agirliklar[1:])
            if all(not kurye_paket_alabilir_mi(p, float(ag))
                   for p in self._profiller)
        }

        while not teslim.all() and adim < max_adim:
            adim += 1

            # 1) Siradaki kurye: en az mesafeyi katetmis olan
            k = int(np.argmin(kurye_mesafe))
            i_mevcut = kurye_konum[k]
            kap_k    = float(self.kapasiteler[k])
            profil_k = self._profiller[k]

            # 2) Adaylari topla: hem teslim edilmemis, hem hicbir kuryeye
            #    sigmayan listede degil, hem bu kuryenin sert+kalan kapasitesine
            #    sigan paketler.
            kalan_idx = [
                int(s) for s in np.where(~teslim)[0]
                if int(s) not in hic_sigmayan
            ]
            adaylar = [
                int(s + 1)
                for s in kalan_idx
                if (
                    kurye_paket_alabilir_mi(profil_k, float(self.agirliklar[s + 1]))
                    and (kurye_yuk[k] + float(self.agirliklar[s + 1])) <= kap_k + 1e-9
                )
            ]

            # 3) Bu kurye hicbir aday alamiyor → depoya don (yuku bosalt),
            #    sirayi baska kurye alabilir. Sayisal kayit: kurye_mesafe[k] artar
            #    ki argmin sirasi degissin.
            if not adaylar:
                if kurye_konum[k] != 0:
                    geri_donus = float(self.matris[i_mevcut, 0])
                    kurye_mesafe[k] += geri_donus
                    kurye_konum[k]   = 0
                    kurye_yuk[k]     = 0.0
                    rotalar[k].append(0)
                    continue
                # Depoda bos, kalan paketler bu kuryeye uygun degil
                # (arac/kapasite uyumsuz). Yapay mesafe ekle ki argmin baska
                # kuryeye gecsin. Tum kuryeler ayni durumdaysa dongu sona erer.
                baska_var = any(
                    j != k and kurye_mesafe[j] < kurye_mesafe[k]
                    for j in range(self.n_kurye)
                )
                if not baska_var:
                    # Tum kuryelerden sirayla denedik — kalan paketler atanamaz
                    break
                kurye_mesafe[k] += 1.0  # mikro penalty: sira diger kuryeye gec
                continue

            # 4) Olasiliksal secim: P ~ tau^alpha * eta^beta * tercih_skoru
            adaylar_np = np.array(adaylar, dtype=int)
            tau_vec    = self.tau[i_mevcut, adaylar_np] ** self.alpha
            eta_vec    = self.eta[i_mevcut, adaylar_np] ** self.beta
            tercih_vec = np.array([
                kurye_paket_tercih_skoru(profil_k, float(self.agirliklar[a]))
                for a in adaylar_np
            ], dtype=np.float64)
            agirlik_v  = tau_vec * eta_vec * np.maximum(tercih_vec, 1e-6)
            toplam     = float(agirlik_v.sum())

            if toplam <= 0.0 or not np.isfinite(toplam):
                # Sayisal cokme — tercih_skoru * eta ile en cazip adayi sec
                fallback = eta_vec * np.maximum(tercih_vec, 1e-6)
                secilen = int(adaylar_np[int(np.argmax(fallback))])
            else:
                olasiliklar = agirlik_v / toplam
                secilen = int(np.random.choice(adaylar_np, p=olasiliklar))

            # 5) Hamleyi uygula — yerel durumu guncelle
            mesafe = float(self.matris[i_mevcut, secilen])
            kurye_mesafe[k] += mesafe
            kurye_konum[k]   = secilen
            kurye_yuk[k]    += float(self.agirliklar[secilen])
            teslim[secilen - 1] = True
            rotalar[k].append(secilen)

        # Tum kuryeleri depoya geri getir (turun kapanmasi)
        for k in range(self.n_kurye):
            if kurye_konum[k] != 0:
                kurye_mesafe[k] += float(self.matris[kurye_konum[k], 0])
                kurye_konum[k]   = 0
            rotalar[k].append(0)

        # Maliyet: toplam_mesafe + adaletsizlik (std) + bitirememe cezasi
        mesafe_arr   = np.array(kurye_mesafe)
        toplam       = float(mesafe_arr.sum())
        adaletsizlik = float(mesafe_arr.std())
        bitirememe   = int((~teslim).sum())
        maliyet      = toplam + 2.0 * adaletsizlik + 1e4 * bitirememe

        return rotalar, maliyet

    # ─────────────────────────────────────────────────────────────────────────
    # Rotalardan bilgi sozlugu uret — env._bilgi() ile yapisal uyumlu
    # ─────────────────────────────────────────────────────────────────────────

    def _rotalar_bilgi(self, rotalar: list[list[int]]) -> dict:
        """Verilen rota setinden istatistik sozlugu uretir."""
        kurye_mesafeleri = []
        kurye_yukleri    = []
        for rota in rotalar:
            m = sum(float(self.matris[rota[i], rota[i + 1]])
                    for i in range(len(rota) - 1))
            y = sum(float(self.agirliklar[d]) for d in rota if d > 0)
            kurye_mesafeleri.append(m)
            kurye_yukleri.append(y)

        toplam_mesafe_m = float(sum(kurye_mesafeleri))
        toplam_co2_kg   = toplam_mesafe_m * self.co2_katsayisi
        mesafe_arr      = np.array(kurye_mesafeleri) if kurye_mesafeleri else np.zeros(1)

        # Teslimat sayisini benzersiz dugumlere bakarak hesapla (duplikatlara karsi)
        teslim_set    = {d for r in rotalar for d in r if d > 0}
        teslim_edilen = len(teslim_set)
        kalan         = self.n_siparis - teslim_edilen

        return {
            "teslim_edilen":        teslim_edilen,
            "kalan_siparis":        kalan,
            "kurye_mesafeleri_m":   list(kurye_mesafeleri),
            "kurye_yukleri_kg":     list(kurye_yukleri),
            "toplam_mesafe_m":      toplam_mesafe_m,
            "toplam_co2_kg":        toplam_co2_kg,
            "maks_mesafe_farki_m":  float(mesafe_arr.max() - mesafe_arr.min()),
            "mesafe_varyans_m2":    float(np.var(mesafe_arr)),
            "mesafe_std_m":         float(np.std(mesafe_arr)),
            # Geriye uyumluluk takma adlari (RL bilgi sozlugu ile ayni anahtarlar)
            "kalan":      kalan,
            "mesafeler":  list(kurye_mesafeleri),
            "toplam_co2": toplam_co2_kg,
        }


# ─────────────────────────────────────────────────────────────────────────────
# CLI testi — `python -m agents.aco_agent`
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    from data.mesafe import mesafe_sure_yukle
    from data.koordinatlar import TUM_NOKTALAR

    matris, _ = mesafe_sure_yukle()
    agirliklar = [n.get("agirlik", 2.0) for n in TUM_NOKTALAR[1:]]

    aco = ACOAgent(
        mesafe_matrisi=matris,
        n_kurye=3,
        siparis_agirliklari=agirliklar,
        kurye_kapasitesi=50.0,
        co2_katsayisi=0.00021,
        n_ants=20,
        n_iter=50,
        seed=42,
    )
    rotalar, bilgi = aco.coz()

    print("─" * 60)
    print("Karinca Kolonisi (ACO) Sonucu")
    print("─" * 60)
    print(f"Cozum suresi  : {bilgi['cozum_suresi_s']:.2f} s")
    print(f"Toplam mesafe : {bilgi['toplam_mesafe_m']:,.0f} m")
    print(f"Toplam CO2    : {bilgi['toplam_co2_kg']:.4f} kg")
    print(f"Adaletsizlik  : {bilgi['mesafe_std_m']:,.0f} m std")
    for k, rota in enumerate(rotalar):
        adlar = []
        for i in rota:
            if 0 <= i < len(TUM_NOKTALAR):
                adlar.append(TUM_NOKTALAR[i]["ad"])
            else:
                adlar.append(f"?{i}")
        print(f"  Kurye {k+1}: {' → '.join(adlar)}")
