"""
Greedy baseline — Nearest-Neighbor + en az yuk dengeli atama + paket-arac uygunlugu.

Vize raporu "Performans karsilastirma raporunun hazirlanmasi (RL vs basit greedy
algoritma)" hedefi icin referans algoritma.

Algoritma (kapasite + arac tercihi destekli):
  - Her adimda en az toplam mesafeye sahip kurye, kendisinin TASIYABILECEGI
    siparisler arasindan en cazip olani secer.
  - Cazibe skoru = (1 / mesafe) * arac_tercih_bonusu
      hafif paket + eco arac    → 2.5x bonus
      agir  paket + motorlu arac → 1.6x bonus
      eco + agir / motorlu + hafif → notr ya da hafif caydirici
  - Kurye kapasitesine sigmayan paketler aday listesinde gozukmez (sert kisit).
  - Hicbir aday yoksa kurye depoya doner (yuk bosaltma).
"""

import numpy as np
from env.delivery_env import KuryeEnv
from env.atama import kurye_paket_alabilir_mi, kurye_paket_tercih_skoru


def _kurye_profilinden(env: KuryeEnv, k: int) -> dict:
    """Env alanlarindan tek satirlik kurye profili kur (atama.py ile uyumlu)."""
    return {
        "arac_tipi":   env.kurye_arac_tipleri[k],
        "kapasite_kg": env.kurye_kapasiteleri[k],
    }


def greedy_coz(env: KuryeEnv) -> tuple[list[list[int]], dict]:
    """
    Verilen KuryeEnv uzerinde greedy + uygunluk + arac tercihi cozumu uretir.

    Donus
    -----
    rotalar : her kurye icin [0, ..., 0] formatinda dugum sirasi
    bilgi   : env._bilgi()  — son adimin istatistikleri
    """
    env.reset()
    rotalar: list[list[int]] = [[0] for _ in range(env.n_kurye)]

    # Kurye basina profil (degisken degil — bir kez kur)
    profiller = [_kurye_profilinden(env, k) for k in range(env.n_kurye)]
    # Paket bazinda hicbir kuryeye sigmayanlar (UI'a sinyal verilmesi icin sayilir)
    hic_sigmayan = {
        int(i) for i, ag in enumerate(env.siparis_agirliklari)
        if all(not kurye_paket_alabilir_mi(p, float(ag)) for p in profiller)
    }

    while True:
        teslim_edilmemis = np.where(~env.teslim_durumu)[0]
        # Hicbir kuryeye sigmayan paketleri DIS BIRAK — sonsuz dongu olmasin
        teslim_edilmemis = np.array(
            [s for s in teslim_edilmemis if int(s) not in hic_sigmayan],
            dtype=int,
        )
        if len(teslim_edilmemis) == 0:
            break

        # Her kurye icin (mesafe_sirasi, alabilecegi_paketler) topla.
        # Yuku dolu olanlar otomatik depoya yonlendirilir (asagida).
        kurye_secenekleri: list[tuple[int, list[int]]] = []
        for k in range(env.n_kurye):
            kapasite_k = float(env.kurye_kapasiteleri[k])
            mevcut_yuk_k = float(env.kurye_yukleri[k])
            profil_k = profiller[k]
            adaylar_k = [
                int(s) for s in teslim_edilmemis
                if (
                    kurye_paket_alabilir_mi(profil_k, float(env.siparis_agirliklari[s]))
                    and (mevcut_yuk_k + float(env.siparis_agirliklari[s])) <= kapasite_k + 1e-9
                )
            ]
            kurye_secenekleri.append((k, adaylar_k))

        # Iki sinif: (a) hicbir paket alamayan ama yukluler (depoya donmeli)
        #           (b) en az bir paket alabilenler
        bos_donus_gerekenler = [
            k for k, ad in kurye_secenekleri
            if not ad and env.kurye_yukleri[k] > 0
        ]
        alabilirler = [k for k, ad in kurye_secenekleri if ad]

        if not alabilirler:
            # Kalan tum kuryeler ya dolu ya da depoda bos & uygun paket yok.
            # Bos donus gerekenleri zorla depoya geri yuru.
            if bos_donus_gerekenler:
                _depoya_zorla_donder(env, bos_donus_gerekenler[0], rotalar)
                continue
            # Hicbir hareket mumkun degil → bitir
            break

        # Kume (b)'den, kalan kapasite sirasinda en az mesafelisi secilir
        # (eski "is yuku dengesi" + uygunluk birlesimi).
        en_az_kurye = min(alabilirler, key=lambda k: env.kurye_mesafeleri[k])
        konum = env.kurye_konumlari[en_az_kurye]
        profil = profiller[en_az_kurye]
        adaylar = dict(kurye_secenekleri)[en_az_kurye]

        # En cazip adayi sec: skor = (1 / mesafe) * arac_tercihi
        en_iyi_skor = -1.0
        en_iyi_paket = adaylar[0]
        for s in adaylar:
            paket_dugumu = s + 1
            mesafe_m = float(env.matris[konum][paket_dugumu])
            yakinlik = 1.0 / max(mesafe_m, 1.0)
            tercih = kurye_paket_tercih_skoru(
                profil, float(env.siparis_agirliklari[s])
            )
            skor = yakinlik * max(tercih, 0.05)
            if skor > en_iyi_skor:
                en_iyi_skor = skor
                en_iyi_paket = s
        secilen_siparis = int(en_iyi_paket)

        # Diger kuryeler bu adimda "no-op" — teslim edilmis bir paket atayip
        # env'in gecersiz hamle cezasini almasini sagliyoruz (konum sabit kalir).
        aksiyonlar = _pasif_aksiyonlar(env, hareket_eden=en_az_kurye,
                                       secilen_siparis=secilen_siparis)

        prev_konum = env.kurye_konumlari[:]
        _, _, terminated, truncated, _ = env.step(aksiyonlar)

        # Rotayi guncelle (gercekten hareket eden kuryeler)
        for k in range(env.n_kurye):
            if env.kurye_konumlari[k] != prev_konum[k] and env.kurye_konumlari[k] != 0:
                rotalar[k].append(env.kurye_konumlari[k])

        if terminated or truncated:
            break

    for k in range(env.n_kurye):
        rotalar[k].append(0)
    return rotalar, env._bilgi()


def _depoya_zorla_donder(
    env: KuryeEnv,
    k: int,
    rotalar: list[list[int]],
) -> None:
    """Belirli bir kuryeyi manuel depoya geri yurutur (env state'ini guncelle).

    Env step() icinden depo donusu yapmanin temiz bir API'si yok; kapasite
    asimi tetiklenmesi gerekiyor. Burada env i.c durumunu dogrudan
    guncelleriz — yalniz greedy disinda kullanilmaz, side-effect izole.
    """
    if env.kurye_konumlari[k] == 0:
        env.kurye_yukleri[k] = 0.0
        return
    mevcut = env.kurye_konumlari[k]
    geri_m = float(env.matris[mevcut][0])
    env.kurye_mesafeleri[k] += geri_m
    env.kurye_zamanlari_dk[k] += env._seyahat_dk(mevcut, 0, k)
    env.kurye_co2_kg[k] += geri_m * env.kurye_co2_katsayilari[k]
    env.kurye_konumlari[k] = 0
    env.kurye_yukleri[k] = 0.0
    if rotalar[k] and rotalar[k][-1] != 0:
        rotalar[k].append(0)


def _pasif_aksiyonlar(
    env: KuryeEnv,
    hareket_eden: int | None = None,
    secilen_siparis: int | None = None,
) -> list[int]:
    """Tek bir kurye hareket eder, digerleri no-op (gecersiz hamle) yapar."""
    aksiyonlar = [0] * env.n_kurye
    teslim_olanlar = np.where(env.teslim_durumu)[0]
    for k in range(env.n_kurye):
        if len(teslim_olanlar) > 0:
            aksiyonlar[k] = int(teslim_olanlar[0])
        elif secilen_siparis is not None:
            # Ilk adim — henuz hicbiri teslim degil. Hareket etmeyen kurye de
            # secilen_siparis'i alir; env "ayni adimda cakisma" cezasiyla
            # konumunu degistirmez (sadece hareket eden alir).
            aksiyonlar[k] = secilen_siparis
        else:
            aksiyonlar[k] = 0
    if hareket_eden is not None and secilen_siparis is not None:
        aksiyonlar[hareket_eden] = secilen_siparis
    return aksiyonlar


if __name__ == "__main__":
    from data.mesafe import mesafe_sure_yukle
    from data.koordinatlar import TUM_NOKTALAR

    matris, sure = mesafe_sure_yukle()
    agirliklar = [n["agirlik"] for n in TUM_NOKTALAR]

    env = KuryeEnv(
        mesafe_matrisi=matris,
        kurye_sayisi=3,
        arac_tipi="dizel_arac",
        siparis_agirliklari=agirliklar,
        kurye_kapasitesi=15.0,
    )
    rotalar, bilgi = greedy_coz(env)

    print("─" * 60)
    print("Greedy Baseline Sonucu")
    print("─" * 60)
    print(f"Toplam mesafe : {bilgi['toplam_mesafe_m']:,.0f} m")
    print(f"Toplam CO2    : {bilgi['toplam_co2_kg']:.4f} kg")
    print(f"ΔMaks         : {bilgi['maks_mesafe_farki_m']:,.0f} m")
    print(f"Varyans       : {bilgi['mesafe_varyans_m2']:,.0f} m²")
    for k, rota in enumerate(rotalar):
        ad_rota = " → ".join(TUM_NOKTALAR[i]["ad"] for i in rota)
        print(f"  Kurye {k+1}: {ad_rota}")
