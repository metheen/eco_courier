"""
KuryeEnv — MARL için özel Gymnasium çevresi (v2 — sıkı kurallar).

Reward hacking'i önlemek için 4 KATI KURAL:

1) TESLIMAT ÖDÜLÜ + BİTİREMEME CEZASI
   • Her başarılı teslimat → +TESLIMAT_ODULU (pozitif sinyal)
   • Episode max_adım'da kalan sipariş varsa → BÜYÜK negatif ceza
     (kalan başına -BITIREMEME_CEZASI_PER, toplamda binlerce)

2) AKSİYON MASKELEME
   • Zaten teslim edilmiş bir noktayı seçmek → -GECERSIZ_HAMLE_CEZASI
   • Konum DEĞİŞMEZ (no-op), kurye olduğu yerde kalır
   • Ajan istediği gibi geçerli aksiyon maskesini al: env.aksiyon_maskesi()

3) ADALETSİZLİK CEZASI BASKIN (w2 baskın)
   • Her adımda hafif standart sapma cezası (mesafe ortalama farkı, km)
   • Episode sonunda toplu büyük adaletsizlik cezası (varyans → m² → ölçek)
   • CO2 cezası daha hafif kalır

4) ZAMAN AŞIMI BÜYÜK
   • max_adım = n_siparis × kurye_sayisi × 2 (en az 500)
"""

import csv
import os
import gymnasium as gym
import numpy as np


# ── Araç tipine göre CO2 emisyon katsayıları (kg/metre) ──────────────────────
ARAC_CO2 = {
    "bisiklet":       0.00000,   # sıfır emisyon
    "elektrikli":     0.00005,   # ~50 g/km
    "motorsiklet":    0.00012,   # ~120 g/km
    "dizel_arac":     0.00021,   # ~210 g/km  (varsayılan)
    "benzinli_arac":  0.00024,   # ~240 g/km
}
VARSAYILAN_ARAC = "dizel_arac"
CO2_KATSAYISI   = ARAC_CO2[VARSAYILAN_ARAC]   # geriye uyumluluk

# ── Sıkı kural ödül/ceza katsayıları ─────────────────────────────────────────
TESLIMAT_ODULU            = 200.0    # her başarılı teslimat
GECERSIZ_HAMLE_CEZASI     = 100.0    # teslim edilmiş noktayı seçme cezası
BITIREMEME_CEZASI_PER     = 500.0    # max_adim sonu kalan sipariş başına
ADALETSIZLIK_OLCEK_ADIM   = 0.005    # her adım std (m) * bu = ceza
ADALETSIZLIK_OLCEK_FINAL  = 0.0005   # final varyans (m²) * bu = ceza
MIN_MAX_ADIM              = 500

# ── VRPTW (Vehicle Routing Problem with Time Windows) parametreleri ──────────
# Zaman birimi: gece yarisindan itibaren DAKIKA  (540 = 09:00, 1080 = 18:00)
VARSAYILAN_BASLANGIC_DK    = 540    # 09:00 — kuryelerin yola cikma saati
VARSAYILAN_GUN_BITIS_DK    = 1080   # 18:00 — bos pencere icin tum-gun sinir
VARSAYILAN_HIZ_KMH         = 25.0   # sehir ici ortalama kurye hizi
TESLIMAT_HIZMET_DK         = 3.0    # her stop'ta paket teslim islem suresi
ERKEN_BEKLEME_CEZASI       = 0.5    # dakika basina erken bekleme cezasi (hafif)
GEC_TESLIMAT_CEZASI        = 20.0   # dakika basina gec teslimat cezasi (agir)

# ── Siparis onceligi: gec teslimat cezasini onem derecesine gore olceklendirir ─
# Yalniz gecikme cezasi etkilenir; erken bekleme, CO2 ve kapasite mantigi
# onceliklerden bagimsizdir.
ONCELIK_SEVIYELERI = ("düşük", "normal", "yüksek", "acil")
ONCELIK_GEC_CEZA_CARPANI = {
    "düşük":  0.75,
    "normal": 1.0,
    "yüksek": 1.5,
    "acil":   2.5,
}
VARSAYILAN_ONCELIK = "normal"


class KuryeEnv(gym.Env):
    """Çoklu Ajanlı RL kurye teslimat çevresi — sıkı kurallı sürüm."""

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        mesafe_matrisi: np.ndarray,
        kurye_sayisi: int = 3,
        w1: float = 0.7,
        w2: float = 0.3,
        arac_tipi: str = VARSAYILAN_ARAC,
        siparis_agirliklari: list[float] | np.ndarray | None = None,
        kurye_kapasitesi: float = 50.0,
        kurye_arac_tipleri: list[str] | None = None,
        kurye_kapasiteleri: list[float] | np.ndarray | None = None,
        kurye_hiz_carpanlari: list[float] | np.ndarray | None = None,
        baslangic_konumlari: list[int] | None = None,
        baslangic_teslim_durumu: list[bool] | np.ndarray | None = None,
        baslangic_yukleri: list[float] | np.ndarray | None = None,
        sure_matrisi: np.ndarray | None = None,
        log_dosyasi: str | None = None,
        # ── VRPTW: zaman penceresi parametreleri (opsiyonel — None'sa tum gun acik) ──
        zaman_pencereleri: list[tuple[float, float]] | None = None,
        kurye_baslangic_dk: float = VARSAYILAN_BASLANGIC_DK,
        ortalama_hiz_kmh: float = VARSAYILAN_HIZ_KMH,
        servis_dk: float = TESLIMAT_HIZMET_DK,
        # ── Siparis oncelikleri (opsiyonel — None'sa hepsi "normal" kabul edilir) ──
        siparis_oncelikleri: list[str] | None = None,
        # Geriye uyumluluk için kabul edilen ama artık etkisi büyük olmayan param
        odul_modu: str = "varyans",
        no_op_cezasi: float = GECERSIZ_HAMLE_CEZASI,
    ):
        super().__init__()

        self.matris = np.asarray(mesafe_matrisi, dtype=np.float64)
        if self.matris.ndim != 2 or self.matris.shape[0] != self.matris.shape[1]:
            raise ValueError("mesafe_matrisi N×N kare matris olmalıdır.")

        self.sure_matrisi = (
            np.asarray(sure_matrisi, dtype=np.float64)
            if sure_matrisi is not None else None
        )

        self.n_nokta      = self.matris.shape[0]
        self.n_siparis    = self.n_nokta - 1
        self.kurye_sayisi = kurye_sayisi
        self.n_kurye      = kurye_sayisi
        self.w1 = float(w1)
        self.w2 = float(w2)
        self.odul_modu = odul_modu       # "maks" veya "varyans" — info içinde döndürülür

        if arac_tipi not in ARAC_CO2:
            raise ValueError(
                f"Bilinmeyen araç tipi: {arac_tipi}. "
                f"Seçenekler: {list(ARAC_CO2.keys())}"
            )
        self.arac_tipi     = arac_tipi
        self.co2_katsayisi = ARAC_CO2[arac_tipi]

        # ── Kurye profilleri (opsiyonel, geriye uyumlu) ─────────────────────
        # Eski kullanim: tek arac_tipi + tek kurye_kapasitesi.
        # Yeni kullanim: her kurye icin arac/kapasite/hiz farkli olabilir.
        if kurye_arac_tipleri is None:
            self.kurye_arac_tipleri = [arac_tipi] * self.kurye_sayisi
        else:
            if len(kurye_arac_tipleri) != self.kurye_sayisi:
                raise ValueError(
                    f"kurye_arac_tipleri uzunlugu {self.kurye_sayisi} olmali."
                )
            for tip in kurye_arac_tipleri:
                if tip not in ARAC_CO2:
                    raise ValueError(
                        f"Bilinmeyen kurye arac tipi: {tip}. "
                        f"Secenekler: {list(ARAC_CO2.keys())}"
                    )
            self.kurye_arac_tipleri = list(kurye_arac_tipleri)
        self.kurye_co2_katsayilari = [
            float(ARAC_CO2[tip]) for tip in self.kurye_arac_tipleri
        ]

        if kurye_kapasiteleri is None:
            self.kurye_kapasiteleri = [float(kurye_kapasitesi)] * self.kurye_sayisi
        else:
            kk = [float(v) for v in kurye_kapasiteleri]
            if len(kk) != self.kurye_sayisi:
                raise ValueError(
                    f"kurye_kapasiteleri uzunlugu {self.kurye_sayisi} olmali."
                )
            if any(v <= 0 for v in kk):
                raise ValueError("kurye_kapasiteleri pozitif olmali.")
            self.kurye_kapasiteleri = kk

        if kurye_hiz_carpanlari is None:
            self.kurye_hiz_carpanlari = [1.0] * self.kurye_sayisi
        else:
            kh = [float(v) for v in kurye_hiz_carpanlari]
            if len(kh) != self.kurye_sayisi:
                raise ValueError(
                    f"kurye_hiz_carpanlari uzunlugu {self.kurye_sayisi} olmali."
                )
            if any(v <= 0 for v in kh):
                raise ValueError("kurye_hiz_carpanlari pozitif olmali.")
            self.kurye_hiz_carpanlari = kh

        # ── Kural 4: max_adim büyük ─────────────────────────────────────────
        self.max_adim = max(MIN_MAX_ADIM, self.n_siparis * self.kurye_sayisi * 2)

        # Sipariş ağırlıkları
        if siparis_agirliklari is None:
            siparis_agirliklari = [1.0] * self.n_siparis
        siparis_agirliklari = list(siparis_agirliklari)
        if len(siparis_agirliklari) == self.n_nokta:
            siparis_agirliklari = siparis_agirliklari[1:]
        if len(siparis_agirliklari) != self.n_siparis:
            raise ValueError(
                f"siparis_agirliklari uzunluğu {self.n_siparis} olmalı."
            )
        self.siparis_agirliklari = np.asarray(siparis_agirliklari, dtype=np.float64)
        self.kurye_kapasitesi    = float(kurye_kapasitesi)

        self.no_op_cezasi = float(no_op_cezasi)

        # ── Dinamik yeniden optimizasyon baslangic durumu ───────────────────
        if baslangic_konumlari is None:
            self.baslangic_konumlari = [0] * self.kurye_sayisi
        else:
            bk = [int(x) for x in baslangic_konumlari]
            if len(bk) != self.kurye_sayisi:
                raise ValueError(f"baslangic_konumlari uzunlugu {self.kurye_sayisi} olmali.")
            if any(x < 0 or x >= self.n_nokta for x in bk):
                raise ValueError("baslangic_konumlari gecerli dugum indeksleri olmali.")
            self.baslangic_konumlari = bk

        if baslangic_teslim_durumu is None:
            self.baslangic_teslim_durumu = np.zeros(self.n_siparis, dtype=bool)
        else:
            btd = np.asarray(baslangic_teslim_durumu, dtype=bool)
            if len(btd) == self.n_nokta:
                btd = btd[1:]
            if len(btd) != self.n_siparis:
                raise ValueError(
                    f"baslangic_teslim_durumu uzunlugu {self.n_siparis} olmali."
                )
            self.baslangic_teslim_durumu = btd.copy()

        if baslangic_yukleri is None:
            self.baslangic_yukleri = [0.0] * self.kurye_sayisi
        else:
            by = [float(x) for x in baslangic_yukleri]
            if len(by) != self.kurye_sayisi:
                raise ValueError(f"baslangic_yukleri uzunlugu {self.kurye_sayisi} olmali.")
            self.baslangic_yukleri = by

        # ── VRPTW: Zaman penceresi ayarlari ─────────────────────────────────
        # zaman_pencereleri None ise tum noktalar tum-gun acik kabul edilir
        # (geriye uyumlu — eski testler/CLI kullanimlari kirilmaz).
        if zaman_pencereleri is None:
            self.zaman_pencereleri: list[tuple[float, float]] = [
                (float(VARSAYILAN_BASLANGIC_DK), float(VARSAYILAN_GUN_BITIS_DK))
                for _ in range(self.n_nokta)
            ]
        else:
            zp = list(zaman_pencereleri)
            if len(zp) != self.n_nokta:
                raise ValueError(
                    f"zaman_pencereleri uzunlugu {self.n_nokta} olmali "
                    f"(depo dahil), {len(zp)} alindi."
                )
            self.zaman_pencereleri = [(float(r), float(d)) for r, d in zp]

        self.kurye_baslangic_dk = float(kurye_baslangic_dk)
        self.ortalama_hiz_kmh   = float(ortalama_hiz_kmh)
        self.servis_dk          = float(servis_dk)

        # ── Siparis oncelikleri (gec_teslimat cezasini olceklendirmek icin) ──
        # None ise tum siparisler "normal" kabul edilir (geriye uyumlu).
        # n_nokta uzunlugu da kabul edilir; ilk eleman (depo) sessizce atilir.
        if siparis_oncelikleri is None:
            self.siparis_oncelikleri: list[str] = [VARSAYILAN_ONCELIK] * self.n_siparis
        else:
            so = list(siparis_oncelikleri)
            if len(so) == self.n_nokta:
                so = so[1:]
            if len(so) != self.n_siparis:
                raise ValueError(
                    f"siparis_oncelikleri uzunlugu {self.n_siparis} olmali "
                    f"(depo dahil ise {self.n_nokta}), {len(siparis_oncelikleri)} alindi."
                )
            for s in so:
                if s not in ONCELIK_GEC_CEZA_CARPANI:
                    raise ValueError(
                        f"Gecersiz oncelik: {s!r}. "
                        f"Secenekler: {list(ONCELIK_SEVIYELERI)}"
                    )
            self.siparis_oncelikleri = so

        # Gözlem normalizasyonu
        maks_tek = float(self.matris.max()) if self.matris.max() > 0 else 1.0
        self._obs_mesafe_ref = maks_tek * self.n_siparis

        # ── Eylem & Gözlem uzayı ────────────────────────────────────────────
        self.action_space = gym.spaces.MultiDiscrete(
            [self.n_siparis] * self.kurye_sayisi
        )
        # Gözlem: [konumlar | teslim | mesafeler | yükler]
        obs_boyut = 3 * self.kurye_sayisi + self.n_siparis
        self.observation_space = gym.spaces.Box(
            low=0.0, high=1.0, shape=(obs_boyut,), dtype=np.float32
        )

        # LOG
        self.log_dosyasi   = log_dosyasi
        self._log_buffer: list[dict] = []
        self._iterasyon_id = 0

        # İç durum (reset ilklendirir)
        self.kurye_konumlari:  list[int]   = []
        self.kurye_mesafeleri: list[float] = []
        self.kurye_yukleri:    list[float] = []
        self.kurye_co2_kg:     list[float] = []
        self.teslim_durumu:    np.ndarray  = np.array([], dtype=bool)
        self.adim_sayisi:      int         = 0

        # ── VRPTW ic durum (reset ilklendirir) ──────────────────────────────
        self.kurye_zamanlari_dk:   list[float] = []   # her kuryenin "su anki" saati
        self.kurye_gecikmeleri_dk: list[float] = []   # toplam gecikme/dk
        self.kurye_bekleme_dk:     list[float] = []   # toplam erken-varis bekleme
        self.kurye_pencere_uyum:   list[int]   = []   # zamaninda teslim sayisi
        self.zaman_ihlali_sayisi:  int         = 0    # tum kuryeler toplami

    # ────────────────────────────────────────────────────────────────────────────
    # Kural 2: Aksiyon Maskesi — ajan tarafından kullanılır
    # ────────────────────────────────────────────────────────────────────────────

    def aksiyon_maskesi(self) -> np.ndarray:
        """
        Her sipariş için geçerli aksiyon maskesi.
        True = bu sipariş henüz teslim edilmemiş (seçilebilir).
        False = zaten teslim edilmiş (seçim cezalandırılır).
        Uzunluk: n_siparis
        """
        return ~self.teslim_durumu.copy()

    def kurye_uygun_aksiyon_maskesi(self, kurye_idx: int) -> np.ndarray:
        """
        Belirli bir kuryenin secebilecegi siparis maskesi.

        Aksiyon_maskesi'na ek olarak SERT kapasite kisitini uygular:
          - paket agirligi > kurye TOPLAM kapasitesi ise paket reddedilir
            (kummulatif yuk degil — tek paket bile sigmiyorsa o kurye hicbir
            zaman alamaz).

        Returns: shape (n_siparis,), bool. True = bu kurye secebilir.
        """
        temel = ~self.teslim_durumu
        kap   = float(self.kurye_kapasiteleri[kurye_idx])
        # paket agirliklari: shape (n_siparis,)
        kapasiteye_sigar = self.siparis_agirliklari <= (kap + 1e-9)
        return temel & kapasiteye_sigar

    def tum_kurye_maskeleri(self) -> list[np.ndarray]:
        """Tum kuryeler icin uygunluk maskelerini tek seferde uretir."""
        return [
            self.kurye_uygun_aksiyon_maskesi(k)
            for k in range(self.kurye_sayisi)
        ]

    # ────────────────────────────────────────────────────────────────────────────
    # reset
    # ────────────────────────────────────────────────────────────────────────────

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.kurye_konumlari  = list(self.baslangic_konumlari)
        self.kurye_mesafeleri = [0.0] * self.kurye_sayisi
        self.kurye_yukleri    = list(self.baslangic_yukleri)
        self.kurye_co2_kg     = [0.0] * self.kurye_sayisi
        self.teslim_durumu    = self.baslangic_teslim_durumu.copy()
        self.adim_sayisi      = 0

        # VRPTW: tum kuryeler mesai baslangic saatinde depodan yola cikar
        self.kurye_zamanlari_dk   = [self.kurye_baslangic_dk] * self.kurye_sayisi
        self.kurye_gecikmeleri_dk = [0.0] * self.kurye_sayisi
        self.kurye_bekleme_dk     = [0.0] * self.kurye_sayisi
        self.kurye_pencere_uyum   = [0] * self.kurye_sayisi
        self.zaman_ihlali_sayisi  = 0

        return self._gozlem(), {}

    # ────────────────────────────────────────────────────────────────────────────
    # step  —  SIKI 4 KURAL UYGULAMASI
    # ────────────────────────────────────────────────────────────────────────────

    def step(self, actions):
        reward = 0.0
        delta_co2_adim   = 0.0
        teslim_bu_adim   = 0
        gecersiz_bu_adim = 0
        bu_adimda_alinan_dugumler: set[int] = set()
        adim_basina_log: list[dict] = []

        for i, aksiyon in enumerate(actions):
            siparis_idx = int(aksiyon)
            hedef_dugum = siparis_idx + 1   # 0 = depo, 1..N = teslimat

            # ── Kural 2: Geçersiz hamle kontrolü ────────────────────────────
            #   a) Zaten teslim edilmiş bir sipariş seçildi
            #   b) Bu adımda başka bir kurye onu seçti (aynı-adım çakışması)
            if self.teslim_durumu[siparis_idx] or hedef_dugum in bu_adimda_alinan_dugumler:
                reward -= GECERSIZ_HAMLE_CEZASI
                gecersiz_bu_adim += 1
                # Konum DEĞİŞMEZ — no-op
                continue

            # ── SERT kapasite reddi: paket tek basina kuryenin TOPLAM kapasitesini
            #    asiyorsa depo donusu de yardim etmez (sonsuz dongu olusur).
            #    Boyle durumda atama geriye reddedilir, gecersiz hamle cezasi alir.
            ek_yuk = float(self.siparis_agirliklari[siparis_idx])
            if ek_yuk > self.kurye_kapasiteleri[i] + 1e-9:
                reward -= GECERSIZ_HAMLE_CEZASI
                gecersiz_bu_adim += 1
                continue

            # ── Kummulatif kapasite kontrolu (depo donusu ile cozulur) ──────
            if self.kurye_yukleri[i] + ek_yuk > self.kurye_kapasiteleri[i]:
                # Otomatik depoya dön (yük boşaltma) — bu adımda teslim alamaz
                mevcut_konum_kap = self.kurye_konumlari[i]
                geri_donus_m = float(self.matris[mevcut_konum_kap][0])
                self.kurye_mesafeleri[i] += geri_donus_m
                # VRPTW: depoya seyahat ZAMAN ilerletir
                self.kurye_zamanlari_dk[i] += self._seyahat_dk(
                    mevcut_konum_kap, 0, i
                )
                self.kurye_konumlari[i] = 0
                self.kurye_yukleri[i] = 0.0
                geri_co2 = geri_donus_m * self.kurye_co2_katsayilari[i]
                self.kurye_co2_kg[i] += geri_co2
                delta_co2_adim += geri_co2
                # Kapasite aşımı geçersiz hamle gibi ama cezası daha hafif
                # (sistemin doğal sonucu, ajan cezalı değil)
                continue

            # ── Geçerli teslimat ────────────────────────────────────────────
            mevcut_konum = self.kurye_konumlari[i]
            mesafe = float(self.matris[mevcut_konum][hedef_dugum])

            # VRPTW: varis saatini hesapla, ready/due'a gore odul/ceza uygula
            seyahat_dk = self._seyahat_dk(mevcut_konum, hedef_dugum, i)
            varis_dk   = self.kurye_zamanlari_dk[i] + seyahat_dk
            ready_dk, due_dk = self.zaman_pencereleri[hedef_dugum]

            if varis_dk < ready_dk:
                # Erken vardi -> ready_time'a kadar bekle (kucuk ceza)
                bekleme = ready_dk - varis_dk
                self.kurye_bekleme_dk[i] += bekleme
                reward -= ERKEN_BEKLEME_CEZASI * bekleme
                servis_baslangici = ready_dk
                self.kurye_pencere_uyum[i] += 1   # bekleyip teslim etti -> uyumlu
            elif varis_dk > due_dk:
                # Gec kaldi -> AGIR ceza (rota bunu ogrenmeli)
                # Oncelik carpani: acil > yuksek > normal > dusuk
                gecikme = varis_dk - due_dk
                oncelik_carpani = ONCELIK_GEC_CEZA_CARPANI[
                    self.siparis_oncelikleri[siparis_idx]
                ]
                self.kurye_gecikmeleri_dk[i] += gecikme
                self.zaman_ihlali_sayisi += 1
                reward -= GEC_TESLIMAT_CEZASI * gecikme * oncelik_carpani
                servis_baslangici = varis_dk
            else:
                # Tam pencere icinde — odul yok ekstra ceza yok
                servis_baslangici = varis_dk
                self.kurye_pencere_uyum[i] += 1

            # Kurye saati: teslimat baslangici + servis suresi
            self.kurye_zamanlari_dk[i] = servis_baslangici + self.servis_dk

            self.kurye_mesafeleri[i] += mesafe
            self.kurye_konumlari[i]   = hedef_dugum
            self.kurye_yukleri[i]    += ek_yuk
            self.teslim_durumu[siparis_idx] = True
            bu_adimda_alinan_dugumler.add(hedef_dugum)

            teslim_co2 = mesafe * self.kurye_co2_katsayilari[i]
            self.kurye_co2_kg[i] += teslim_co2
            delta_co2_adim += teslim_co2
            teslim_bu_adim += 1

            # ── Kural 1: BÜYÜK pozitif teslimat ödülü ───────────────────────
            reward += TESLIMAT_ODULU

            adim_basina_log.append({
                "iterasyon_id": self._iterasyon_id,
                "adim":         self.adim_sayisi,
                "kurye_id":     i,
                "siparis_id":   siparis_idx + 1,
                "mesafe_m":     mesafe,
            })

        # ── Adım-bazlı küçük cezalar ────────────────────────────────────────
        # CO2 cezası (hafif — sadece bu adımdaki delta)
        reward -= self.w1 * delta_co2_adim

        # ── Kural 3 (kısmi): Adım başına hafif adaletsizlik cezası ──────────
        mesafe_arr = np.asarray(self.kurye_mesafeleri)
        std_m = float(np.std(mesafe_arr))
        reward -= self.w2 * std_m * ADALETSIZLIK_OLCEK_ADIM

        # ── Adım sonu kontrolleri ────────────────────────────────────────────
        self.adim_sayisi += 1
        terminated = bool(self.teslim_durumu.all())
        truncated  = self.adim_sayisi >= self.max_adim

        # ── Kural 3 (asıl): Episode sonu BÜYÜK adaletsizlik cezası ──────────
        if terminated or truncated:
            son_varyans = float(np.var(mesafe_arr))
            reward -= self.w2 * son_varyans * ADALETSIZLIK_OLCEK_FINAL

            # ── Kural 1 (asıl): BİTİREMEME devasa ceza ──────────────────────
            if truncated and not terminated:
                kalan = int((~self.teslim_durumu).sum())
                reward -= BITIREMEME_CEZASI_PER * kalan

        # LOG
        for kayit in adim_basina_log:
            kayit["alinan_odul"]          = reward
            kayit["hesaplanan_co2_kg"]    = float(sum(self.kurye_co2_kg))
            kayit["mesafe_adaletsizligi"] = std_m
            self._log_buffer.append(kayit)

        if terminated or truncated:
            self._iterasyon_id += 1
            if self.log_dosyasi:
                self._logu_diske_yaz()

        info = self._bilgi()
        info["teslim_bu_adim"]   = teslim_bu_adim
        info["gecersiz_bu_adim"] = gecersiz_bu_adim

        return self._gozlem(), reward, terminated, truncated, info

    # ────────────────────────────────────────────────────────────────────────────
    # Yardımcılar
    # ────────────────────────────────────────────────────────────────────────────

    def _seyahat_dk(self, a: int, b: int, kurye_idx: int | None = None) -> float:
        """
        a'dan b'ye seyahat suresi (dakika).
        Once sure_matrisi (OSRM) varsa onu kullanir (saniye -> dk).
        Aksi halde mesafe_matrisi / ortalama_hiz_kmh ile fallback hesaplar.
        """
        hiz_carpani = (
            self.kurye_hiz_carpanlari[kurye_idx]
            if kurye_idx is not None else 1.0
        )
        if self.sure_matrisi is not None:
            return (float(self.sure_matrisi[a, b]) / 60.0) / max(hiz_carpani, 1e-6)
        mesafe_km = float(self.matris[a, b]) / 1000.0
        efektif_hiz = max(self.ortalama_hiz_kmh * hiz_carpani, 1.0)
        return (mesafe_km / efektif_hiz) * 60.0

    def _gozlem(self) -> np.ndarray:
        obs: list[float] = []
        norm_dugum = max(self.n_nokta - 1, 1)
        for k in range(self.kurye_sayisi):
            obs.append(self.kurye_konumlari[k] / norm_dugum)
        obs.extend(self.teslim_durumu.astype(np.float32).tolist())
        for k in range(self.kurye_sayisi):
            obs.append(min(self.kurye_mesafeleri[k] / self._obs_mesafe_ref, 1.0))
        for k in range(self.kurye_sayisi):
            kap = max(self.kurye_kapasiteleri[k], 1e-6)
            obs.append(min(self.kurye_yukleri[k] / kap, 1.0))
        return np.array(obs, dtype=np.float32)

    def _bilgi(self) -> dict:
        mesafe_arr = np.asarray(self.kurye_mesafeleri)
        teslim_edilen   = int(self.teslim_durumu.sum())
        kalan           = self.n_siparis - teslim_edilen
        toplam_mesafe_m = float(mesafe_arr.sum())
        toplam_co2_kg   = float(sum(self.kurye_co2_kg))
        maks_farki_m    = float(mesafe_arr.max() - mesafe_arr.min())
        varyans_m2      = float(np.var(mesafe_arr))
        std_m           = float(np.std(mesafe_arr))

        return {
            "adim":                 self.adim_sayisi,
            "max_adim":             self.max_adim,
            "teslim_edilen":        teslim_edilen,
            "kalan_siparis":        kalan,
            "kurye_mesafeleri_m":   self.kurye_mesafeleri.copy(),
            "kurye_yukleri_kg":     self.kurye_yukleri.copy(),
            "kurye_co2_kg":         self.kurye_co2_kg.copy(),
            "kurye_arac_tipleri":   list(self.kurye_arac_tipleri),
            "kurye_kapasiteleri_kg": list(self.kurye_kapasiteleri),
            "kurye_hiz_carpanlari": list(self.kurye_hiz_carpanlari),
            "toplam_mesafe_m":      toplam_mesafe_m,
            "toplam_co2_kg":        toplam_co2_kg,
            "maks_mesafe_farki_m":  maks_farki_m,
            "mesafe_varyans_m2":    varyans_m2,
            "mesafe_std_m":         std_m,
            "arac_tipi":            self.arac_tipi,
            # ── VRPTW istatistikleri ────────────────────────────────────────
            "kurye_zamanlari_dk":   list(self.kurye_zamanlari_dk),
            "kurye_gecikmeleri_dk": list(self.kurye_gecikmeleri_dk),
            "kurye_bekleme_dk":     list(self.kurye_bekleme_dk),
            "kurye_pencere_uyum":   list(self.kurye_pencere_uyum),
            "toplam_gecikme_dk":    float(sum(self.kurye_gecikmeleri_dk)),
            "toplam_bekleme_dk":    float(sum(self.kurye_bekleme_dk)),
            "zaman_ihlali_sayisi":  int(self.zaman_ihlali_sayisi),
            # Geriye dönük uyumluluk
            "kalan":      kalan,
            "mesafeler":  self.kurye_mesafeleri.copy(),
            "toplam_co2": toplam_co2_kg,
        }

    def _logu_diske_yaz(self) -> None:
        if not self._log_buffer:
            return
        os.makedirs(os.path.dirname(self.log_dosyasi) or ".", exist_ok=True)
        yeni = not os.path.exists(self.log_dosyasi)
        with open(self.log_dosyasi, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(
                f,
                fieldnames=[
                    "iterasyon_id", "adim", "kurye_id", "siparis_id",
                    "mesafe_m", "alinan_odul", "hesaplanan_co2_kg",
                    "mesafe_adaletsizligi",
                ],
            )
            if yeni:
                w.writeheader()
            w.writerows(self._log_buffer)
        self._log_buffer.clear()

    def render(self, mode="human"):
        b = self._bilgi()
        mesafe_str = "  ".join(
            f"K{k}: {self.kurye_mesafeleri[k]:,.0f}m"
            for k in range(self.kurye_sayisi)
        )
        print(
            f"Adım {b['adim']:3d}/{b['max_adim']} | "
            f"Teslim {b['teslim_edilen']}/{self.n_siparis} | "
            f"CO2: {b['toplam_co2_kg']:.4f} kg | "
            f"std: {b['mesafe_std_m']:,.0f} m | "
            f"{mesafe_str}"
        )


# Geriye dönük uyumluluk takma adı
DeliveryEnv = KuryeEnv


# ─────────────────────────────────────────────────────────────────────────────
# Modul seviyesi VRPTW yardimcilari (UI ve offline cozucular icin)
# ─────────────────────────────────────────────────────────────────────────────

def dk_to_saat(dk: float) -> str:
    """
    Dakika -> "HH:MM" formatina cevirir.  540 -> "09:00",  725 -> "12:05"
    24 saati asarsa yine modulo 24 yapar (taskini gosterir).
    """
    dk = int(round(max(0.0, float(dk))))
    h, m = divmod(dk, 60)
    return f"{h % 24:02d}:{m:02d}"


def rotalar_zaman_analizi(
    rotalar: list[list[int]],
    sure_matrisi: np.ndarray | None = None,
    mesafe_matrisi: np.ndarray | None = None,
    zaman_pencereleri: list[tuple[float, float]] | None = None,
    baslangic_dk: float = VARSAYILAN_BASLANGIC_DK,
    ortalama_hiz_kmh: float = VARSAYILAN_HIZ_KMH,
    kurye_hiz_carpanlari: list[float] | None = None,
    servis_dk: float = TESLIMAT_HIZMET_DK,
) -> dict:
    """
    Verilen rota setini ZAMAN PENCERESI acisindan post-hoc analiz eder.

    Bu fonksiyon, env'in step() icinde anlik olarak yaptigi VRPTW
    hesabinin AYNISINI, env'i calistirmadan rota listesi uzerinden yapar.
    Boylece ACO veya greedy gibi env disinda calisan cozuculer icin de
    UI'da tutarli zaman raporu gosterebiliriz.

    Returns
    -------
    {
      "kurye_varislar":       [[(dugum, varis_dk), ...], ...],  # her stop
      "kurye_gecikmeleri_dk": [float, ...]                       # toplam gecikme
      "kurye_bekleme_dk":     [float, ...]
      "kurye_pencere_uyum":   [int, ...]    # zamaninda teslim sayisi
      "kurye_pencere_toplam": [int, ...]    # toplam teslim sayisi (depo haric)
      "toplam_gecikme_dk":    float
      "zaman_ihlali_sayisi":  int
    }
    """
    n_kurye = len(rotalar)
    kurye_varislar:        list[list[tuple[int, float]]] = []
    kurye_gecikmeleri_dk:  list[float] = [0.0] * n_kurye
    kurye_bekleme_dk:      list[float] = [0.0] * n_kurye
    kurye_pencere_uyum:    list[int]   = [0] * n_kurye
    kurye_pencere_toplam:  list[int]   = [0] * n_kurye
    zaman_ihlali_sayisi:   int         = 0

    def _seyahat(a: int, b: int, kurye_idx: int) -> float:
        hiz_carpani = 1.0
        if kurye_hiz_carpanlari is not None and kurye_idx < len(kurye_hiz_carpanlari):
            hiz_carpani = max(float(kurye_hiz_carpanlari[kurye_idx]), 1e-6)
        # Once sure_matrisi (saniye) — sonra mesafe/hiz fallback
        if sure_matrisi is not None:
            return (float(sure_matrisi[a, b]) / 60.0) / hiz_carpani
        if mesafe_matrisi is not None:
            km = float(mesafe_matrisi[a, b]) / 1000.0
            return (km / max(ortalama_hiz_kmh * hiz_carpani, 1.0)) * 60.0
        return 0.0

    for k, rota in enumerate(rotalar):
        # Depoda mesai baslangiciyla basla
        varislar: list[tuple[int, float]] = [(0, float(baslangic_dk))]
        cur_time = float(baslangic_dk)

        for i in range(1, len(rota)):
            a, b = rota[i - 1], rota[i]
            varis = cur_time + _seyahat(a, b, k)
            varislar.append((b, varis))

            if b == 0:
                # Depo donus — zaman penceresi kontrolu yok
                cur_time = varis
                continue

            kurye_pencere_toplam[k] += 1

            # Zaman penceresi varsa kontrol et
            if zaman_pencereleri is not None and 0 <= b < len(zaman_pencereleri):
                ready_dk, due_dk = zaman_pencereleri[b]
                if varis < ready_dk:
                    # Erken — beklemek zorunda
                    kurye_bekleme_dk[k] += (ready_dk - varis)
                    cur_time = ready_dk + servis_dk
                    kurye_pencere_uyum[k] += 1
                elif varis > due_dk:
                    # Gec kaldi — zaman ihlali
                    gec = varis - due_dk
                    kurye_gecikmeleri_dk[k] += gec
                    zaman_ihlali_sayisi += 1
                    cur_time = varis + servis_dk
                else:
                    cur_time = varis + servis_dk
                    kurye_pencere_uyum[k] += 1
            else:
                # Pencere tanimli degil -> daima uyumlu say
                cur_time = varis + servis_dk
                kurye_pencere_uyum[k] += 1

        kurye_varislar.append(varislar)

    return {
        "kurye_varislar":       kurye_varislar,
        "kurye_gecikmeleri_dk": kurye_gecikmeleri_dk,
        "kurye_bekleme_dk":     kurye_bekleme_dk,
        "kurye_pencere_uyum":   kurye_pencere_uyum,
        "kurye_pencere_toplam": kurye_pencere_toplam,
        "toplam_gecikme_dk":    float(sum(kurye_gecikmeleri_dk)),
        "zaman_ihlali_sayisi":  zaman_ihlali_sayisi,
    }


# Geriye uyumluluk için (eski importlar için)
MAX_ADIM        = 500            # kullanılmıyor, env.max_adim aktif
VARYANS_OLCEK   = ADALETSIZLIK_OLCEK_FINAL
MAKS_OLCEK      = ADALETSIZLIK_OLCEK_ADIM
NO_OP_CEZASI    = GECERSIZ_HAMLE_CEZASI
