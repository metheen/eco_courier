"""
train.py — Multi-Agent Q-Learning eğitim döngüsü.

Algoritma : Bağımsız Q-Learning (IQL) — her kurye kendi Q-tablosuna sahip,
            paylaşımlı çevre ödülünü alır.
Çevre     : KuryeEnv  (OSRM gerçek sürüş mesafeleri, metre)
Metrikler : Episode ödülü + kuryeler arası maksimum mesafe farkı
Çıktı     : Konsol logu + 2 panelli matplotlib grafiği (PNG olarak da kaydedilir)
"""

import numpy as np
import matplotlib
matplotlib.use("Agg")          # GUI olmayan ortamlarda güvenli render
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from data.mesafe import get_distance_matrix, mesafe_sure_yukle
from data.koordinatlar import TUM_NOKTALAR
from env.delivery_env import KuryeEnv
from agents.rl_agent import QLearningAgent

# ── Hiperparametreler ─────────────────────────────────────────────────────────
EPISODE_SAYISI = 800
KURYE_SAYISI   = 5       # vize raporu hedefi: 5 kurye
W1             = 0.7     # CO2 ağırlığı (vize raporu: α=0.7)
W2             = 0.3     # iş yükü eşitliği ağırlığı (β=0.3)
ARAC_TIPI      = "dizel_arac"
KAPASITE       = 18.0
ODUL_MODU      = "varyans"   # "maks" veya "varyans"
LOG_DOSYASI    = "data/log_verisi.csv"

LR             = 0.15    # Q-Learning öğrenme oranı (α)
GAMMA          = 0.95    # iskonto faktörü (γ)
EPSILON_BASL   = 1.0     # başlangıç keşif oranı
EPSILON_MIN    = 0.05    # minimum keşif oranı
EPSILON_DECAY  = 0.994   # her adımda ε'nun çarpanı

N_STATES       = 65536   # Q-tablo satır sayısı — 25 sipariş için yeterli ayırma
KAYIT_ARALIGI  = 50      # kaç episode'da bir konsola log basılsın
GRAFIK_PENCERE = 30      # hareketli ortalama pencere genişliği
GRAFIK_DOSYA   = "egitim_grafigi.png"
MODEL_DOSYA    = "data/qlearning_model.npz"   # eğitim sonrası kaydedilir

# ─────────────────────────────────────────────────────────────────────────────


def _mesafe_matrisi_yukle() -> tuple[np.ndarray, np.ndarray]:
    """Mesafe + süre matrisini önbellekten veya OSRM'den getirir."""
    coords = [(n["lat"], n["lon"]) for n in TUM_NOKTALAR]
    try:
        matris, sure = mesafe_sure_yukle(coords, "data/mesafe_matrisi.json")
        print("Mesafe + süre matrisi yüklendi.")
        return matris, sure
    except Exception as e:
        # Fallback: yalniz mesafe (sure_matris = None ile env calisir)
        print(f"Süre matrisi alinamadi ({e}); yalnız mesafe kullaniliyor.")
        return get_distance_matrix(coords), None  # type: ignore[return-value]


# ─────────────────────────────────────────────────────────────────────────────

def egit(
    episode_sayisi: int = EPISODE_SAYISI,
    kurye_sayisi: int = KURYE_SAYISI,
    w1: float = W1,
    w2: float = W2,
) -> tuple[QLearningAgent, list[float], list[float]]:
    """
    Multi-Agent Q-Learning eğitim döngüsü.

    Dönüş
    -----
    ajan                : eğitilmiş QLearningAgent
    odul_gecmisi        : her episode'un toplam ödülü
    mesafe_farki_gecmisi: her episode sonundaki max-min kurye mesafe farkı (m)
    """
    matris, sure_matris = _mesafe_matrisi_yukle()
    agirliklar = [n.get("agirlik", 1.0) for n in TUM_NOKTALAR]

    env = KuryeEnv(
        mesafe_matrisi=matris,
        sure_matrisi=sure_matris,
        kurye_sayisi=kurye_sayisi,
        w1=w1,
        w2=w2,
        arac_tipi=ARAC_TIPI,
        siparis_agirliklari=agirliklar,
        kurye_kapasitesi=KAPASITE,
        odul_modu=ODUL_MODU,
        log_dosyasi=LOG_DOSYASI,
    )
    ajan = QLearningAgent(
        n_states=N_STATES,
        n_actions=env.n_siparis,
        n_kurye=kurye_sayisi,
        lr=LR,
        gamma=GAMMA,
        epsilon=EPSILON_BASL,
        epsilon_min=EPSILON_MIN,
        epsilon_decay=EPSILON_DECAY,
    )

    odul_gecmisi:         list[float] = []
    mesafe_farki_gecmisi: list[float] = []
    en_iyi_odul = float("-inf")

    baslik = (
        f"  Multi-Agent Q-Learning | "
        f"{kurye_sayisi} kurye | "
        f"{env.n_siparis} sipariş | "
        f"w1={w1} (CO2)  w2={w2} (iş yükü)"
    )
    print("\n" + "═" * 70)
    print(baslik)
    print("═" * 70)
    print(
        f"  {'Episode':>7}  {'Ort Ödül':>10}  {'En İyi':>10}  "
        f"{'ε':>6}  {'Ort ΔMaks':>11}  {'CO2 (kg)':>10}  {'Kalan':>6}"
    )
    print("─" * 70)

    son_bilgi: dict = {}

    for ep in range(1, episode_sayisi + 1):
        obs, _ = env.reset()
        toplam_odul = 0.0

        # ── Episode döngüsü ────────────────────────────────────────────────
        while True:
            mask        = env.aksiyon_maskesi()
            aksiyonlar  = ajan.aksiyon_sec(obs, mask=mask)
            prev_obs    = obs
            obs, odul, terminated, truncated, bilgi = env.step(aksiyonlar)
            ajan.ogren(prev_obs, aksiyonlar, odul, obs, terminated or truncated)
            toplam_odul += odul
            if terminated or truncated:
                break

        son_bilgi = bilgi
        odul_gecmisi.append(toplam_odul)
        mesafe_farki_gecmisi.append(bilgi["maks_mesafe_farki_m"])

        if toplam_odul > en_iyi_odul:
            en_iyi_odul = toplam_odul

        # ── Periyodik log ──────────────────────────────────────────────────
        if ep % KAYIT_ARALIGI == 0:
            ort_odul  = np.mean(odul_gecmisi[-KAYIT_ARALIGI:])
            ort_farki = np.mean(mesafe_farki_gecmisi[-KAYIT_ARALIGI:])
            print(
                f"  {ep:>7d}  {ort_odul:>10.2f}  {en_iyi_odul:>10.2f}  "
                f"{ajan.epsilon:>6.3f}  {ort_farki:>10.0f}m  "
                f"{bilgi['toplam_co2_kg']:>10.4f}  {bilgi['kalan_siparis']:>6d}"
            )

    print("─" * 70)
    print("  Eğitim tamamlandı!")
    print(f"  En iyi ödül      : {en_iyi_odul:.4f}")
    print(f"  Son CO2          : {son_bilgi.get('toplam_co2_kg', 0):.4f} kg")
    print(f"  Son ΔMaks mesafe : {son_bilgi.get('maks_mesafe_farki_m', 0):,.0f} m")
    print(f"  Son ε            : {ajan.epsilon:.4f}")
    print("═" * 70 + "\n")

    return ajan, odul_gecmisi, mesafe_farki_gecmisi


# ─────────────────────────────────────────────────────────────────────────────

def _hareketli_ort(dizi: list[float], k: int) -> tuple[list[int], list[float]]:
    """k-pencereli hareketli ortalama; x ekseni indekslerini de döndürür."""
    if len(dizi) < k:
        return [], []
    yumu = np.convolve(dizi, np.ones(k) / k, mode="valid").tolist()
    x    = list(range(k, len(dizi) + 1))
    return x, yumu


def grafik_ciz(
    odul_gecmisi: list[float],
    mesafe_farki_gecmisi: list[float],
    pencere: int = GRAFIK_PENCERE,
    kaydet: bool = True,
) -> None:
    """
    İki panelli öğrenme grafiği oluşturur ve (isteğe bağlı) PNG olarak kaydeder.

    Panel 1 — Toplam Ödül   : öğrenmenin gerçekleştiğinin kanıtı
    Panel 2 — Maks Δ Mesafe : iş yükü dengesinin zamanla iyileşmesi
    """
    epizodlar = list(range(1, len(odul_gecmisi) + 1))

    # ── Stil ─────────────────────────────────────────────────────────────────
    BG_FIG   = "#0f1117"
    BG_AX    = "#1a1a2e"
    YAZI     = "#e2e8f0"
    EKSENI   = "#a0aec0"
    IZGARA   = "#2d3748"
    HAM_RENK = "#4a5568"
    MAVI     = "#63b3ed"
    YESIL    = "#68d391"

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 9), facecolor=BG_FIG)
    fig.subplots_adjust(hspace=0.42, left=0.08, right=0.97, top=0.93, bottom=0.07)

    for ax in (ax1, ax2):
        ax.set_facecolor(BG_AX)
        ax.tick_params(colors=EKSENI, labelsize=9)
        ax.xaxis.label.set_color(EKSENI)
        ax.yaxis.label.set_color(EKSENI)
        ax.title.set_color(YAZI)
        for sp in ax.spines.values():
            sp.set_color(IZGARA)
        ax.grid(True, color=IZGARA, linewidth=0.6, alpha=0.6)

    # ── Panel 1: Toplam Ödül ─────────────────────────────────────────────────
    ax1.plot(epizodlar, odul_gecmisi,
             color=HAM_RENK, alpha=0.30, linewidth=0.7, label="Episode ödülü")

    x_ym, y_ym = _hareketli_ort(odul_gecmisi, pencere)
    if x_ym:
        ax1.plot(x_ym, y_ym,
                 color=MAVI, linewidth=2.2, label=f"{pencere}-ep hareketli ort.")

    ax1.set_title(
        "Grafik 1 — Toplam Ödül (Reward)   ·   Öğrenmenin Kanıtı",
        fontsize=12, fontweight="bold", pad=10,
    )
    ax1.set_xlabel("Episode", fontsize=10)
    ax1.set_ylabel("Toplam Ödül", fontsize=10)
    ax1.legend(
        facecolor="#2d3748", labelcolor=EKSENI,
        framealpha=0.8, edgecolor=IZGARA, fontsize=9,
    )
    # Sıfır çizgisi referans
    ax1.axhline(0, color=HAM_RENK, linewidth=0.8, linestyle="--", alpha=0.5)
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))

    # ── Panel 2: Maks Δ Mesafe ───────────────────────────────────────────────
    ax2.plot(epizodlar, mesafe_farki_gecmisi,
             color=HAM_RENK, alpha=0.30, linewidth=0.7, label="Episode farkı")

    x_ym2, y_ym2 = _hareketli_ort(mesafe_farki_gecmisi, pencere)
    if x_ym2:
        ax2.plot(x_ym2, y_ym2,
                 color=YESIL, linewidth=2.2, label=f"{pencere}-ep hareketli ort.")

    # Başlangıç ve bitiş ortalaması — iyileşmeyi sayısal göster
    if len(mesafe_farki_gecmisi) >= pencere * 2:
        basl_ort = np.mean(mesafe_farki_gecmisi[:pencere])
        bitis_ort = np.mean(mesafe_farki_gecmisi[-pencere:])
        iyilesme  = (basl_ort - bitis_ort) / basl_ort * 100 if basl_ort > 0 else 0
        ax2.annotate(
            f"Başlangıç ort.: {basl_ort:,.0f} m",
            xy=(pencere, basl_ort), xytext=(pencere + 10, basl_ort * 1.05),
            color=YESIL, fontsize=8, alpha=0.8,
        )
        ax2.annotate(
            f"Son ort.: {bitis_ort:,.0f} m  (↓{iyilesme:.1f}%)",
            xy=(len(mesafe_farki_gecmisi) - pencere, bitis_ort),
            xytext=(len(mesafe_farki_gecmisi) - pencere * 5, bitis_ort * 0.85),
            color=YESIL, fontsize=8, alpha=0.8,
        )

    ax2.set_title(
        "Grafik 2 — Kuryeler Arası Maks Mesafe Farkı (m)   ·   İş Yükü Dengesi",
        fontsize=12, fontweight="bold", pad=10,
    )
    ax2.set_xlabel("Episode", fontsize=10)
    ax2.set_ylabel("Δ Mesafe (m)", fontsize=10)
    ax2.legend(
        facecolor="#2d3748", labelcolor=EKSENI,
        framealpha=0.8, edgecolor=IZGARA, fontsize=9,
    )
    ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))

    if kaydet:
        fig.savefig(GRAFIK_DOSYA, dpi=150, bbox_inches="tight",
                    facecolor=fig.get_facecolor())
        print(f"Grafik kaydedildi → {GRAFIK_DOSYA}")

    if matplotlib.get_backend() not in ("agg", "Agg"):
        plt.show()

    plt.close(fig)


# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ajan, odul_gecmisi, mesafe_farki_gecmisi = egit()
    ajan.save(MODEL_DOSYA)
    print(f"Egitilmis Q-tablo kaydedildi → {MODEL_DOSYA}")
    grafik_ciz(odul_gecmisi, mesafe_farki_gecmisi)
