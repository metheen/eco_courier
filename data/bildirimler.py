"""Uygulama-ici bildirim + kurye gorev yonetimi.

Tasarim ozeti
=============
- `Notifier` protokolu: tum kanallar (DB, SMS, e-posta...) ayni arayuzu uygular.
- `DBNotifier`: bildirimleri SQLite'a yazar (varsayilan + tek aktif kanal).
- `bildirim_yayinla(...)`: kayitli tum kanallara fan-out yapar.
- `gorevler_olustur(...)`: optimizasyon sonucundan kurye gorev listesi turetir,
   tasks tablosuna yazar ve kurye basina + ozet "yeni_gorev" bildirimi yayinlar.
- `gorev_durumu_guncelle(...)`: teslim/iptal isaretler + ilgili bildirim yayinlar.
- `rota_guncellendi_bildir(...)`: RL yeniden-optimizasyon sonrasinda tetiklenir.

E-posta/SMS iste*ge baglidir; yeni bir Notifier sinifi yazip
`bildirim_kanallari()` listesine eklemek yeter — bu modulun cagrilan tarafi
hicbir degisikli*ge ihtiyac duymaz.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Iterable, Protocol

from data import auth as _auth


# ─────────────────────────────────────────────────────────────────────────────
# Notifier interface — gelecekteki SMS/e-posta kanallari icin uzatma noktasi
# ─────────────────────────────────────────────────────────────────────────────

class Notifier(Protocol):
    """Tum bildirim kanallarinin uyacagi minimal protokol."""

    def gonder(self, bildirim: dict[str, Any]) -> None:
        """Bildirimi gonder. `bildirim` standart alanlari icerir (asagi bakiniz)."""
        ...


class DBNotifier:
    """Bildirimleri SQLite'a yazan varsayilan kanal."""

    def gonder(self, bildirim: dict[str, Any]) -> None:
        with _auth._conn() as c:
            c.execute(
                """
                INSERT INTO notifications (
                    username, tip, baslik, mesaj,
                    run_id, kurye_idx, kurye_ad, task_id,
                    payload_json, okundu
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    bildirim["username"],
                    bildirim["tip"],
                    bildirim["baslik"],
                    bildirim["mesaj"],
                    bildirim.get("run_id"),
                    bildirim.get("kurye_idx"),
                    bildirim.get("kurye_ad"),
                    bildirim.get("task_id"),
                    json.dumps(bildirim.get("payload", {}), ensure_ascii=False,
                               default=str),
                ),
            )


# Aktif kanallar — modul yuklendiginde tek DBNotifier var. SMS/e-posta
# eklemek icin bu listeye yeni instance ekleyin; cagiran kod degismez.
_KANALLAR: list[Notifier] = [DBNotifier()]


def bildirim_kanallari() -> list[Notifier]:
    """Aktif Notifier kanallarini dondurur (test/UI gozlem icin)."""
    return list(_KANALLAR)


def kanal_ekle(notifier: Notifier) -> None:
    """Calisma zamani kanal eklemek icin (test veya runtime SMS toggle)."""
    _KANALLAR.append(notifier)


def kanal_temizle() -> None:
    """Test izolasyonu icin tum ozel kanallari kaldirir, DBNotifier kalir."""
    _KANALLAR.clear()
    _KANALLAR.append(DBNotifier())


# ─────────────────────────────────────────────────────────────────────────────
# Bildirim olusturma — fan-out yardimcisi
# ─────────────────────────────────────────────────────────────────────────────

# Standart bildirim tipleri — UI'de filtre/ikon icin kullanilir
TIP_YENI_GOREV       = "yeni_gorev"
TIP_ROTA_GUNCELLENDI = "rota_guncellendi"
TIP_TESLIM_EDILDI    = "teslim_edildi"
TIP_GOREV_IPTAL      = "gorev_iptal"
TIP_OPTIMIZASYON_OK  = "optimizasyon_tamamlandi"
TIP_UYARI            = "uyari"

_GECERLI_TIPLER = frozenset({
    TIP_YENI_GOREV, TIP_ROTA_GUNCELLENDI, TIP_TESLIM_EDILDI,
    TIP_GOREV_IPTAL, TIP_OPTIMIZASYON_OK, TIP_UYARI,
})


def bildirim_yayinla(
    username: str,
    tip: str,
    baslik: str,
    mesaj: str,
    *,
    run_id: int | None = None,
    kurye_idx: int | None = None,
    kurye_ad: str | None = None,
    task_id: int | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    """Bildirimi tum kayitli kanallara fan-out eder (DBNotifier minimum)."""
    if tip not in _GECERLI_TIPLER:
        raise ValueError(f"Bilinmeyen bildirim tipi: {tip!r}")
    bildirim = {
        "username":  username,
        "tip":       tip,
        "baslik":    baslik,
        "mesaj":     mesaj,
        "run_id":    run_id,
        "kurye_idx": kurye_idx,
        "kurye_ad":  kurye_ad,
        "task_id":   task_id,
        "payload":   payload or {},
    }
    for kanal in _KANALLAR:
        try:
            kanal.gonder(bildirim)
        except Exception:
            # Tek bir kanal calismazsa digerleri etkilenmesin. Sessiz fail —
            # SMS/e-posta gibi disardan kanallar olusunca bunu log'a bagliyalim.
            continue


# ─────────────────────────────────────────────────────────────────────────────
# Bildirim listeleme / okundu isareti
# ─────────────────────────────────────────────────────────────────────────────

def bildirimleri_listele(
    username: str,
    sadece_okunmamis: bool = False,
    limit: int = 100,
) -> list[dict]:
    """Kullanicinin son bildirimlerini yeniden eskiye dogru dondurur."""
    sorgu = """
        SELECT id, tip, baslik, mesaj, run_id, kurye_idx, kurye_ad,
               task_id, payload_json, okundu, created_at
        FROM notifications
        WHERE username = ?
    """
    params: list = [username]
    if sadece_okunmamis:
        sorgu += " AND okundu = 0"
    sorgu += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))

    with _auth._conn() as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(sorgu, tuple(params)).fetchall()

    sonuc: list[dict] = []
    for r in rows:
        d = dict(r)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        d["okundu"] = bool(d["okundu"])
        sonuc.append(d)
    return sonuc


def okunmamis_sayisi(username: str) -> int:
    """Sidebar badge icin hizli sayim."""
    with _auth._conn() as c:
        r = c.execute(
            "SELECT COUNT(*) FROM notifications WHERE username = ? AND okundu = 0",
            (username,),
        ).fetchone()
    return int(r[0]) if r else 0


def okundu_isaretle(username: str, ids: Iterable[int] | None = None) -> int:
    """Belirtilen bildirim id'lerini (None ise hepsini) okundu yapar."""
    with _auth._conn() as c:
        if ids is None:
            cur = c.execute(
                "UPDATE notifications SET okundu = 1 "
                "WHERE username = ? AND okundu = 0",
                (username,),
            )
        else:
            id_list = [int(i) for i in ids]
            if not id_list:
                return 0
            ph = ",".join(["?"] * len(id_list))
            cur = c.execute(
                f"UPDATE notifications SET okundu = 1 "
                f"WHERE username = ? AND id IN ({ph})",
                (username, *id_list),
            )
    return int(cur.rowcount or 0)


def bildirim_sil(username: str, bildirim_id: int) -> bool:
    """Tekil bildirimi siler (sahibi kontrolu yapilir)."""
    with _auth._conn() as c:
        cur = c.execute(
            "DELETE FROM notifications WHERE id = ? AND username = ?",
            (int(bildirim_id), username),
        )
    return cur.rowcount > 0


# ─────────────────────────────────────────────────────────────────────────────
# Gorev (task) yonetimi
# ─────────────────────────────────────────────────────────────────────────────

# Durum sabitleri (UI/filtreleme kolayligi icin)
DURUM_ATANDI       = "atandi"
DURUM_TESLIM_EDILDI = "teslim_edildi"
DURUM_IPTAL        = "iptal"


def gorevler_olustur(
    username: str,
    run_id: int,
    rotalar: list[list[int]],
    noktalar: list[dict],
    kurye_profilleri: list[dict],
    *,
    zaman_analizi: dict | None = None,
    gerekceler: list[dict] | None = None,
    bildirim_yayinla_mi: bool = True,
) -> list[int]:
    """Optimizasyon ciktisindan gorev listesini tasks tablosuna yazar.

    Var olan AYNI run_id'li gorevler silinir, yenileri eklenir (idempotent
    yeniden-optimizasyon icin).

    Returns: olusturulan task id'lerinin listesi.
    """
    # ── Hizli erisim icin gerekce ve varis index'leri ──────────────────────
    gerekce_map: dict[tuple[int, int], str] = {}
    for g in gerekceler or []:
        gerekce_map[(int(g["kurye_idx"]), int(g["nokta_idx"]))] = str(g["gerekce"])

    varis_map: dict[tuple[int, int], float] = {}
    if zaman_analizi:
        for k_idx, varislar in enumerate(zaman_analizi.get("kurye_varislar", [])):
            for dugum, dk in varislar:
                varis_map[(k_idx, int(dugum))] = float(dk)

    olusturulan_ids: list[int] = []
    yeni_gorev_say_per_kurye: dict[int, int] = {}

    with _auth._conn() as c:
        # Onceki run icin acilmis (varsa) gorevleri temizle — yeniden cozumde
        # eski plan kalmasin
        c.execute(
            "DELETE FROM tasks WHERE username = ? AND run_id = ?",
            (username, int(run_id)),
        )

        for k_idx, rota in enumerate(rotalar):
            profil = (
                kurye_profilleri[k_idx]
                if k_idx < len(kurye_profilleri)
                else {"ad": f"Kurye {k_idx + 1}", "arac_tipi": "dizel_arac"}
            )
            kurye_ad = str(profil.get("ad", f"Kurye {k_idx + 1}"))
            kurye_arac = str(profil.get("arac_tipi", "dizel_arac"))
            # courier_id: DB-tabanli profilde 'id' alani var (kurye paneline
            # bagimsiz user filtreleme icin); manuel profilde None.
            courier_id = profil.get("id")
            try:
                courier_id_val = int(courier_id) if courier_id is not None else None
            except (TypeError, ValueError):
                courier_id_val = None

            sira = 0
            for dugum in rota[1:-1]:
                if dugum <= 0 or dugum - 1 >= len(noktalar):
                    continue
                n = noktalar[dugum - 1]
                sira += 1
                cur = c.execute(
                    """
                    INSERT INTO tasks (
                        username, run_id, kurye_idx, kurye_ad, kurye_arac,
                        sira, nokta_idx, nokta_ad, adres,
                        lat, lon, agirlik_kg, oncelik, tahmini_varis_dk,
                        gerekce, durum, courier_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        username, int(run_id), int(k_idx), kurye_ad, kurye_arac,
                        sira, int(dugum), str(n.get("ad", f"Nokta {dugum}")),
                        str(n.get("adres", "")),
                        float(n["lat"]) if "lat" in n else None,
                        float(n["lon"]) if "lon" in n else None,
                        float(n.get("agirlik", 0.0)),
                        str(n.get("oncelik", "normal")),
                        varis_map.get((k_idx, int(dugum))),
                        gerekce_map.get((k_idx, int(dugum)), ""),
                        DURUM_ATANDI,
                        courier_id_val,
                    ),
                )
                olusturulan_ids.append(int(cur.lastrowid))
                yeni_gorev_say_per_kurye[k_idx] = (
                    yeni_gorev_say_per_kurye.get(k_idx, 0) + 1
                )

    # ── Bildirimleri yayinla ─────────────────────────────────────────────
    if bildirim_yayinla_mi:
        toplam = sum(yeni_gorev_say_per_kurye.values())
        bildirim_yayinla(
            username,
            tip=TIP_OPTIMIZASYON_OK,
            baslik=f"Optimizasyon tamamlandı — {toplam} teslimat planlandı",
            mesaj=(
                f"{len(yeni_gorev_say_per_kurye)} kurye için "
                f"{toplam} görev oluşturuldu. Detaylar için "
                "Bildirimler sayfasını veya kurye panellerini açın."
            ),
            run_id=int(run_id),
            payload={"toplam_gorev": toplam,
                     "kurye_basina": yeni_gorev_say_per_kurye},
        )
        for k_idx, n_gorev in yeni_gorev_say_per_kurye.items():
            profil_k = kurye_profilleri[k_idx] if k_idx < len(kurye_profilleri) else {}
            kurye_ad = str(profil_k.get("ad", f"Kurye {k_idx + 1}"))
            # Admin'in kayit defterine bildirim
            bildirim_yayinla(
                username,
                tip=TIP_YENI_GOREV,
                baslik=f"Yeni görev — {kurye_ad}",
                mesaj=f"{n_gorev} teslimat atandı.",
                run_id=int(run_id),
                kurye_idx=int(k_idx),
                kurye_ad=kurye_ad,
                payload={"gorev_sayisi": n_gorev},
            )
            # Eger bu kuryenin bagli login hesabi varsa, kurye user'a da
            # ayni bildirimi at — kurye panelinden gorulur
            try:
                courier_id = profil_k.get("id")
                if courier_id is not None:
                    kurye_user = _auth.courier_user_username(int(courier_id))
                    if kurye_user:
                        bildirim_yayinla(
                            kurye_user,
                            tip=TIP_YENI_GOREV,
                            baslik=f"Size {n_gorev} yeni teslimat atandı",
                            mesaj=(
                                "Yeni rota planınız hazır. Görev panelinizden "
                                "ayrıntılara göz atın."
                            ),
                            run_id=int(run_id),
                            kurye_idx=int(k_idx),
                            kurye_ad=kurye_ad,
                            payload={"gorev_sayisi": n_gorev,
                                     "courier_id": int(courier_id)},
                        )
            except Exception:
                # Notifier fan-out hatalari yutuldu — orkestre'yi durdurmasin
                continue

    return olusturulan_ids


def gorevleri_listele(
    username: str,
    run_id: int | None = None,
    kurye_idx: int | None = None,
    durum: str | None = None,
    courier_id: int | None = None,
    son_run_only: bool = False,
) -> list[dict]:
    """Filtrelenmis gorev listesi (sira ASC). UI panelleri buradan beslenir.

    courier_id: couriers.id FK ile filtre — kurye user girisinde kendi
        gorevlerini cekmek icin (kurye_idx run-icine bagli, courier_id
        optimizasyondan bagimsiz).
    son_run_only: True ise sadece bu kullanicinin en son run_id'sine ait
        gorevleri doner (kurye paneli icin pratik filtre).
    """
    sorgu = """
        SELECT id, run_id, kurye_idx, kurye_ad, kurye_arac, sira,
               nokta_idx, nokta_ad, adres, lat, lon,
               agirlik_kg, oncelik, tahmini_varis_dk,
               gerekce, durum, courier_id, created_at, updated_at
        FROM tasks
        WHERE username = ?
    """
    params: list = [username]
    if run_id is not None:
        sorgu += " AND run_id = ?"
        params.append(int(run_id))
    if kurye_idx is not None:
        sorgu += " AND kurye_idx = ?"
        params.append(int(kurye_idx))
    if courier_id is not None:
        sorgu += " AND courier_id = ?"
        params.append(int(courier_id))
    if durum is not None:
        sorgu += " AND durum = ?"
        params.append(str(durum))
    if son_run_only:
        sorgu += (
            " AND run_id = (SELECT MAX(run_id) FROM tasks WHERE username = ?"
        )
        params.append(username)
        if courier_id is not None:
            sorgu += " AND courier_id = ?"
            params.append(int(courier_id))
        sorgu += ")"
    sorgu += " ORDER BY kurye_idx, sira"

    with _auth._conn() as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(sorgu, tuple(params)).fetchall()
    return [dict(r) for r in rows]


def gorev_detayi(task_id: int) -> dict | None:
    """Tekil gorev kaydini doner — username dahil (yetki kontrolu icin)."""
    with _auth._conn() as c:
        c.row_factory = sqlite3.Row
        r = c.execute(
            "SELECT id, username, run_id, kurye_idx, kurye_ad, kurye_arac, "
            "sira, nokta_idx, nokta_ad, adres, lat, lon, agirlik_kg, oncelik, "
            "tahmini_varis_dk, gerekce, durum, courier_id, created_at, "
            "updated_at FROM tasks WHERE id = ?",
            (int(task_id),),
        ).fetchone()
    return dict(r) if r else None


def gorev_durumu_guncelle(
    username: str,
    task_id: int,
    yeni_durum: str,
    *,
    bildirim_yayinla_mi: bool = True,
    erisim_courier_id: int | None = None,
) -> bool:
    """Gorev durumunu gunceller (teslim_edildi / iptal) + olay bildirimi yayinlar.

    Yetki kontrolu (iki sekil):
      - Admin: `username` (gorev sahibi admin) ile cagri yapilir.
      - Kurye: `username` yine admin (sahip), `erisim_courier_id` = kuryenin
         linked_courier_id. Sadece courier_id eslesirse update gecer.
    """
    if yeni_durum not in (DURUM_ATANDI, DURUM_TESLIM_EDILDI, DURUM_IPTAL):
        raise ValueError(f"Gecersiz durum: {yeni_durum!r}")

    with _auth._conn() as c:
        c.row_factory = sqlite3.Row
        gorev = c.execute(
            "SELECT * FROM tasks WHERE id = ? AND username = ?",
            (int(task_id), username),
        ).fetchone()
        if gorev is None:
            return False
        # Kurye erisimi ise sadece kendi courier_id'sine ait gorevleri degistirebilir
        if erisim_courier_id is not None:
            if (
                gorev["courier_id"] is None
                or int(gorev["courier_id"]) != int(erisim_courier_id)
            ):
                return False
        c.execute(
            "UPDATE tasks SET durum = ?, updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND username = ?",
            (yeni_durum, int(task_id), username),
        )

    if bildirim_yayinla_mi and yeni_durum != DURUM_ATANDI:
        tip = TIP_TESLIM_EDILDI if yeni_durum == DURUM_TESLIM_EDILDI else TIP_GOREV_IPTAL
        eylem = "teslim edildi" if yeni_durum == DURUM_TESLIM_EDILDI else "iptal edildi"
        baslik = f"{gorev['nokta_ad']} {eylem}"
        mesaj = (
            f"{gorev['kurye_ad']} • {gorev['nokta_ad']} "
            f"({gorev['agirlik_kg']:.1f} kg) {eylem}."
        )
        ortak = dict(
            tip=tip, baslik=baslik, mesaj=mesaj,
            run_id=int(gorev["run_id"]),
            kurye_idx=int(gorev["kurye_idx"]),
            kurye_ad=str(gorev["kurye_ad"]),
            task_id=int(task_id),
        )
        # Admin (gorev sahibi) defterine bildirim
        bildirim_yayinla(username, **ortak)
        # Bu gorev kurye login hesabina bagli ise o user'a da bildirim
        try:
            courier_id = gorev["courier_id"]
            if courier_id is not None:
                kurye_user = _auth.courier_user_username(int(courier_id))
                if kurye_user and kurye_user != username:
                    bildirim_yayinla(kurye_user, **ortak)
        except Exception:
            pass
    return True


def rota_guncellendi_bildir(
    username: str,
    run_id: int,
    kurye_profilleri: list[dict],
    *,
    not_metni: str = "Kalan siparişler RL ile yeniden dağıtıldı.",
) -> None:
    """RL yeniden-optimizasyon sonrasi her etkilenen kurye icin uyari atar."""
    bildirim_yayinla(
        username,
        tip=TIP_ROTA_GUNCELLENDI,
        baslik="Rota güncellendi",
        mesaj=not_metni,
        run_id=int(run_id),
        payload={"kurye_sayisi": len(kurye_profilleri)},
    )
    for k_idx, profil in enumerate(kurye_profilleri):
        bildirim_yayinla(
            username,
            tip=TIP_ROTA_GUNCELLENDI,
            baslik=f"Rota güncellendi — {profil.get('ad', f'Kurye {k_idx + 1}')}",
            mesaj=not_metni,
            run_id=int(run_id),
            kurye_idx=int(k_idx),
            kurye_ad=str(profil.get("ad", f"Kurye {k_idx + 1}")),
        )
