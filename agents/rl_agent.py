"""
Multi-Agent Q-Learning — her kurye icin bagimsiz Q-tablosu.

Iyilestirmeler (zayif yon dokumanindan):
  - Tum siparis bitleri kullanilir (packbits[:16] siniri kaldirildi)
  - Tum konum bilgisi tuple-hash ile guclu sekilde kodlanir
  - save() / load() ile Q-tablo persistansi (.npz)
  - n_states default 65536'ya cikti — 25 siparise kadar yeterli ayirma sagliyor
"""

import os
import numpy as np


class QLearningAgent:
    """Bagimsiz Q-tablolu coklu kurye ajani (genis durum uzayi destekli)."""

    def __init__(
        self,
        n_states: int = 65536,
        n_actions: int = 10,
        n_kurye: int = 3,
        lr: float = 0.15,
        gamma: float = 0.95,
        epsilon: float = 1.0,
        epsilon_min: float = 0.05,
        epsilon_decay: float = 0.995,
        seed: int | None = None,
    ):
        self.n_states = n_states
        self.n_actions = n_actions
        self.n_kurye = n_kurye
        self.lr = lr
        self.gamma = gamma
        self.epsilon = epsilon
        self.epsilon_min = epsilon_min
        self.epsilon_decay = epsilon_decay

        if seed is not None:
            np.random.seed(seed)

        self.q_tables = [
            np.zeros((n_states, n_actions), dtype=np.float32)
            for _ in range(n_kurye)
        ]

    # ────────────────────────────────────────────────────────────────────────────
    # Durum hash'i — TUM siparis bitleri + TUM konumlar kullanilir
    # ────────────────────────────────────────────────────────────────────────────

    def _durum_idx(self, obs: np.ndarray) -> int:
        """
        Gozlem vektorunu Q-tablo indeksine donusturur.

        Eskisi: packbits[:16] kirpiyordu; yenisi tum bitleri stable-hash'le sikistirir.
        Python'un hash() fonksiyonu randomize, bu yuzden numpy.tobytes() + sha256 yerine
        deterministik bir polynomial rolling hash kullaniyoruz.
        """
        n_siparis = len(obs) - 3 * self.n_kurye   # [konum*K | teslim*S | mesafe*K | yuk*K]

        # ── Teslim bitleri (S bit) ────────────────────────────────────────────
        siparis_bits = obs[self.n_kurye : self.n_kurye + n_siparis]
        bit_arr = np.round(siparis_bits).astype(np.uint8)

        # Polynomial hash (deterministik, randomize degil)
        h = 1469598103934665603  # FNV-64 offset basis
        FNV_PRIME = 1099511628211
        for b in bit_arr:
            h ^= int(b)
            h = (h * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF

        # ── Konumlar (K tane) — tuple-hash ile FNV'ye karistir ────────────────
        for k in range(self.n_kurye):
            konum = int(round(obs[k] * n_siparis))
            h ^= konum
            h = (h * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF

        return h % self.n_states

    # ────────────────────────────────────────────────────────────────────────────
    # Aksiyon secimi (aksiyon maskeleme destekli)
    # ────────────────────────────────────────────────────────────────────────────

    def aksiyon_sec(
        self,
        obs: np.ndarray,
        mask: np.ndarray | None = None,
        per_kurye_mask: list[np.ndarray] | None = None,
    ) -> list[int]:
        """
        Her kurye için aksiyon seçer (aksiyon maskeleme destekli).

        Args:
            obs:  gözlem vektörü
            mask: GLOBAL boolean array (uzunluk = n_actions). True = geçerli.
                  Tüm kuryeler için ortak (eski davranış, geriye uyumlu).
            per_kurye_mask: kurye basina ayri mask listesi. Verilirse her
                  kurye yalniz KENDI maskesinde True olan aksiyonlardan secer
                  (kapasite-bazli uygunluk icin kullanilir). Verildiyse `mask`
                  ile AND'lenir. Cakisma onleme (chained masking) yine her
                  kurye kendi maskesinden secimi disladigi sekilde uygulanir.

        Mantık:
        • Keşif (ε > 0): Mask varsa sadece geçerli aksiyonlardan rastgele seç.
        • Sömürü (ε ≤ 0): Maskeli aksiyonların Q-değeri -inf yapılıp argmax.
        • Aynı adımda iki kurye aynı eylemi seçmesin diye, seçtikten sonra
          o eylem o adım için diğer tüm kuryelerin yerel maskesinde False olur.
        """
        idx = self._durum_idx(obs)

        # ── Global maskeyi normalize et ─────────────────────────────────────
        if mask is None:
            global_mask = np.ones(self.n_actions, dtype=bool)
        else:
            global_mask = np.asarray(mask, dtype=bool).copy()
            if len(global_mask) < self.n_actions:
                pad = np.ones(self.n_actions - len(global_mask), dtype=bool)
                global_mask = np.concatenate([global_mask, pad])

        # ── Her kurye icin calisma maskesi ─────────────────────────────────
        kurye_maskeleri: list[np.ndarray] = []
        for k in range(self.n_kurye):
            if per_kurye_mask is not None and k < len(per_kurye_mask):
                m = np.asarray(per_kurye_mask[k], dtype=bool).copy()
                if len(m) < self.n_actions:
                    pad = np.ones(self.n_actions - len(m), dtype=bool)
                    m = np.concatenate([m, pad])
                m = m & global_mask
            else:
                m = global_mask.copy()
            kurye_maskeleri.append(m)

        aksiyonlar: list[int] = []
        for k in range(self.n_kurye):
            yerel = kurye_maskeleri[k]
            gecerli = np.where(yerel)[0]

            if len(gecerli) == 0:
                # Hicbir uygun aksiyon yok — global'den rastgele (env zaten ceza
                # uygular; per-kurye kapasite tutarsizligi varsa burasi tetiklenir).
                global_gecerli = np.where(global_mask)[0]
                if len(global_gecerli) > 0:
                    a = int(np.random.choice(global_gecerli))
                else:
                    a = int(np.random.randint(0, self.n_actions))
            elif np.random.random() < self.epsilon:
                a = int(np.random.choice(gecerli))
            else:
                q = self.q_tables[k][idx].copy()
                q[~yerel] = -np.inf
                a = int(np.argmax(q))
                if not np.isfinite(q[a]):
                    a = int(np.random.choice(gecerli))

            aksiyonlar.append(a)
            # Cakisma onleme: bu adim icin tum diger kuryelerin secebilecegi
            # aksiyondan bunu cikar
            for j in range(self.n_kurye):
                if j != k:
                    kurye_maskeleri[j][a] = False

        return aksiyonlar

    # ────────────────────────────────────────────────────────────────────────────
    # Q-Learning guncelleme
    # ────────────────────────────────────────────────────────────────────────────

    def ogren(
        self,
        obs: np.ndarray,
        aksiyonlar: list[int],
        odul: float,
        yeni_obs: np.ndarray,
        bitti: bool,
    ) -> None:
        idx      = self._durum_idx(obs)
        yeni_idx = self._durum_idx(yeni_obs)

        for k in range(self.n_kurye):
            mevcut_q = self.q_tables[k][idx, aksiyonlar[k]]
            hedef_q  = (
                odul
                if bitti
                else odul + self.gamma * float(np.max(self.q_tables[k][yeni_idx]))
            )
            self.q_tables[k][idx, aksiyonlar[k]] += self.lr * (hedef_q - mevcut_q)

        if self.epsilon > self.epsilon_min:
            self.epsilon *= self.epsilon_decay

    def epsilon_sifirla(self) -> None:
        self.epsilon = 0.0

    # ────────────────────────────────────────────────────────────────────────────
    # Persistans
    # ────────────────────────────────────────────────────────────────────────────

    def save(self, dosya: str) -> None:
        """Q-tablolari + hiperparametreleri .npz olarak kaydeder."""
        os.makedirs(os.path.dirname(dosya) or ".", exist_ok=True)
        np.savez(
            dosya,
            q_tables=np.stack(self.q_tables),
            n_states=self.n_states,
            n_actions=self.n_actions,
            n_kurye=self.n_kurye,
            lr=self.lr,
            gamma=self.gamma,
            epsilon=self.epsilon,
            epsilon_min=self.epsilon_min,
            epsilon_decay=self.epsilon_decay,
        )

    @classmethod
    def load(cls, dosya: str) -> "QLearningAgent":
        """Kayitli ajani yukler."""
        v = np.load(dosya, allow_pickle=False)
        ajan = cls(
            n_states=int(v["n_states"]),
            n_actions=int(v["n_actions"]),
            n_kurye=int(v["n_kurye"]),
            lr=float(v["lr"]),
            gamma=float(v["gamma"]),
            epsilon=float(v["epsilon"]),
            epsilon_min=float(v["epsilon_min"]),
            epsilon_decay=float(v["epsilon_decay"]),
        )
        q = v["q_tables"]
        ajan.q_tables = [q[i].astype(np.float32) for i in range(q.shape[0])]
        return ajan


# ────────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ajan = QLearningAgent(n_states=65536, n_actions=25, n_kurye=5)
    print(f"Q-tablo: {ajan.q_tables[0].shape}  ({len(ajan.q_tables)} kurye)")

    obs = np.zeros(3 * 5 + 25, dtype=np.float32)
    obs[5:30:2] = 1.0
    idx1 = ajan._durum_idx(obs)

    obs2 = obs.copy(); obs2[6] = 1.0  # tek bit fark
    idx2 = ajan._durum_idx(obs2)
    print(f"Durum idx (her ikisi farkli olmali): {idx1} vs {idx2}  →  {'OK' if idx1 != idx2 else 'CAKISMA'}")

    # Persistans testi
    ajan.q_tables[0][idx1, 3] = 7.5
    ajan.save("/tmp/test_ajan.npz")
    yuklenen = QLearningAgent.load("/tmp/test_ajan.npz")
    print(f"Save/Load OK: {yuklenen.q_tables[0][idx1, 3] == 7.5}")
