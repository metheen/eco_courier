"""
Authentication & oturum yönetimi — SQLite + PBKDF2 (stdlib, harici paket yok).

Tablo şeması:
    users (
        username   TEXT PRIMARY KEY,
        salt       BLOB NOT NULL,
        pwd_hash   BLOB NOT NULL,
        depot_id   INTEGER,                 -- NULL ise onboarding'e düşer
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
"""

import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from typing import Any

DB_YOLU = "data/users.db"

# PBKDF2 parametreleri
#
# _ITERATIONS yeni kayitlar ve kademeli yukseltme icin HEDEF degerdir.
# OWASP'in PBKDF2-HMAC-SHA256 icin guncel onerisi 600.000.
#
# Iterasyon sayisi artik kayit basina users.iterations sutununda saklanir.
# Boylece hedef degeri yukselttigimizde eski sifreler gecersiz OLMAZ:
# kullanici giris yaptiginda hash'i sessizce yeni parametreyle yeniden yazilir
# (bkz. giris()). Sutunu olmayan cok eski kayitlar _ITERATIONS_LEGACY sayilir.
_HASH_ALG          = "sha256"
_ITERATIONS        = 600_000
_ITERATIONS_LEGACY = 200_000
_DKLEN             = 32
_SALT_BYTES        = 16

# Parola uzunluk alt siniri. OWASP asgari 8 karakter onerir.
_MIN_PASSWORD_LEN = 8

# Kullanici adi sizdirmamak icin kullanilan sabit salt: kullanici bulunamasa
# bile ayni maliyette bir PBKDF2 dogrulamasi yapilir, boylece yanit suresi
# "kullanici var mi" sorusunu ele vermez (user enumeration savunmasi).
_DUMMY_SALT = b"\x00" * _SALT_BYTES


# ── Bağlantı yönetimi ────────────────────────────────────────────────────────

@contextmanager
def _conn():
    """
    SQLite baglanti context-manager'i.
    timeout=5            : DB kilitliyse 5sn bekle, sonra OperationalError firlat
                           (sonsuz bekleme = Streamlit'in donmasi = engelleniyor).
    check_same_thread=F  : Streamlit birden cok thread kullanabilir.
    """
    os.makedirs(os.path.dirname(DB_YOLU) or ".", exist_ok=True)
    c = sqlite3.connect(DB_YOLU, timeout=5.0, check_same_thread=False)
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    """Tablo yoksa oluşturur. Her uygulama başında güvenle çağrılabilir.

    Idempotent migration mantigi:
      - CREATE TABLE IF NOT EXISTS ile yeni tablolar
      - PRAGMA table_info ile mevcut tablolara eksik kolonlari ALTER ile ekle
        (rol sistemi yeni eklendi — eski users tablolari rol'suz)
    """
    with _conn() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                username          TEXT PRIMARY KEY,
                salt              BLOB NOT NULL,
                pwd_hash          BLOB NOT NULL,
                depot_id          INTEGER,
                role              TEXT NOT NULL DEFAULT 'admin',
                linked_courier_id INTEGER,
                iterations        INTEGER NOT NULL DEFAULT 200000,
                created_at        TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        # Eski sema migration: rol ve linked_courier_id kolonlari yoksa ekle
        mevcut_user_kolonlari = {
            row[1] for row in c.execute("PRAGMA table_info(users)").fetchall()
        }
        if "role" not in mevcut_user_kolonlari:
            c.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'")
        if "linked_courier_id" not in mevcut_user_kolonlari:
            c.execute("ALTER TABLE users ADD COLUMN linked_courier_id INTEGER")
        if "iterations" not in mevcut_user_kolonlari:
            # Sutun yoksa kayitlar eski parametreyle olusturulmus demektir.
            c.execute(
                "ALTER TABLE users ADD COLUMN iterations "
                f"INTEGER NOT NULL DEFAULT {_ITERATIONS_LEGACY}"
            )
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS optimization_runs (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                username          TEXT NOT NULL,
                created_at        TEXT DEFAULT CURRENT_TIMESTAMP,
                algorithm         TEXT NOT NULL,
                courier_count     INTEGER NOT NULL,
                vehicle_type      TEXT,
                total_distance_m  REAL NOT NULL,
                total_co2_kg      REAL NOT NULL,
                delivered_count   INTEGER NOT NULL,
                total_delay_min   REAL NOT NULL DEFAULT 0,
                time_violations   INTEGER NOT NULL DEFAULT 0,
                routes_json       TEXT NOT NULL,
                summary_json      TEXT NOT NULL,
                FOREIGN KEY(username) REFERENCES users(username) ON DELETE CASCADE
            )
            """
        )
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS route_assignments (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id            INTEGER NOT NULL,
                courier_index     INTEGER NOT NULL,
                stop_order        INTEGER NOT NULL,
                node_id           INTEGER NOT NULL,
                stop_name         TEXT NOT NULL,
                package_weight_kg REAL NOT NULL DEFAULT 0,
                arrival_min       REAL,
                FOREIGN KEY(run_id) REFERENCES optimization_runs(id) ON DELETE CASCADE
            )
            """
        )
        # Kurye profilleri — kullanici basina cogul kayit, optimizasyon sirasinda
        # 'aktif=1' olanlar otomatik secilir. Saklanan alanlar: kimlik (ad, iletisim)
        # + operasyonel parametreler (arac_tipi, kapasite, hiz_carpani).
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS couriers (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                username     TEXT NOT NULL,
                ad           TEXT NOT NULL,
                iletisim     TEXT NOT NULL DEFAULT '',
                arac_tipi    TEXT NOT NULL DEFAULT 'dizel_arac',
                kapasite_kg  REAL NOT NULL DEFAULT 50.0,
                hiz_carpani  REAL NOT NULL DEFAULT 1.0,
                aktif        INTEGER NOT NULL DEFAULT 1,
                created_at   TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(username) REFERENCES users(username) ON DELETE CASCADE
            )
            """
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_couriers_username ON couriers(username)"
        )
        # Kurye gorev listesi — her optimizasyon kosusunda urun, kalici. Stop sirasi,
        # paket bilgisi, tahmini varis ve atama gerekcesi tutulur. UI'da kurye
        # gorev panelinden okunur; bildirim sistemi degisiklikte olay yayinlar.
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                username        TEXT NOT NULL,
                run_id          INTEGER NOT NULL,
                kurye_idx       INTEGER NOT NULL,
                kurye_ad        TEXT NOT NULL,
                kurye_arac      TEXT NOT NULL DEFAULT '',
                sira            INTEGER NOT NULL,
                nokta_idx       INTEGER NOT NULL,
                nokta_ad        TEXT NOT NULL,
                adres           TEXT NOT NULL DEFAULT '',
                lat             REAL,
                lon             REAL,
                agirlik_kg      REAL NOT NULL DEFAULT 0,
                oncelik         TEXT NOT NULL DEFAULT 'normal',
                tahmini_varis_dk REAL,
                gerekce         TEXT NOT NULL DEFAULT '',
                durum           TEXT NOT NULL DEFAULT 'atandi',
                created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at      TEXT,
                FOREIGN KEY(username) REFERENCES users(username) ON DELETE CASCADE,
                FOREIGN KEY(run_id) REFERENCES optimization_runs(id) ON DELETE CASCADE
            )
            """
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_tasks_run ON tasks(run_id)")
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_user_kurye "
            "ON tasks(username, kurye_idx)"
        )
        # tasks tablosuna courier_id (kalici kurye profili FK) — kurye hesabi
        # bagimsiz user olarak giris yaptiginda gorevlerini bu kolonla filtreler.
        # kurye_idx run-icine bagli; courier_id ise optimizasyondan bagimsiz.
        mevcut_task_kolonlari = {
            row[1] for row in c.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "courier_id" not in mevcut_task_kolonlari:
            c.execute("ALTER TABLE tasks ADD COLUMN courier_id INTEGER")
            c.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_courier "
                "ON tasks(courier_id)"
            )
        # Uygulama ici bildirim merkezi — yeni gorev, rota guncellemesi, teslim
        # olaylari burada toplanir. payload_json serbest yapidadir; gelecekteki
        # SMS/e-posta kanallari bu kayitlardan beslenebilir.
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT NOT NULL,
                tip           TEXT NOT NULL,
                baslik        TEXT NOT NULL,
                mesaj         TEXT NOT NULL,
                run_id        INTEGER,
                kurye_idx     INTEGER,
                kurye_ad      TEXT,
                task_id       INTEGER,
                payload_json  TEXT,
                okundu        INTEGER NOT NULL DEFAULT 0,
                created_at    TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(username) REFERENCES users(username) ON DELETE CASCADE
            )
            """
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_notifications_user_read "
            "ON notifications(username, okundu, id DESC)"
        )


# ── Hash yardımcıları ────────────────────────────────────────────────────────

def _hash_password(password: str, salt: bytes,
                   iterations: int = _ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac(
        _HASH_ALG, password.encode("utf-8"), salt, iterations, dklen=_DKLEN
    )


def _verify_password(password: str, salt: bytes, expected: bytes,
                     iterations: int = _ITERATIONS_LEGACY) -> bool:
    """Sabit zamanli dogrulama. iterations, kaydin olusturuldugu degerdir."""
    h = _hash_password(password, salt, iterations)
    return secrets.compare_digest(h, expected)


# ── Public API ───────────────────────────────────────────────────────────────

def kullanici_var(username: str) -> bool:
    with _conn() as c:
        r = c.execute(
            "SELECT 1 FROM users WHERE username = ?", (username,)
        ).fetchone()
    return r is not None


ROL_ADMIN = "admin"
ROL_KURYE = "kurye"
_GECERLI_ROLLER = frozenset({ROL_ADMIN, ROL_KURYE})


def kayit(
    username: str,
    password: str,
    *,
    role: str = ROL_ADMIN,
    linked_courier_id: int | None = None,
    depot_id: int | None = None,
) -> tuple[bool, str]:
    """Yeni kullanıcı oluşturur. (ok, mesaj) döner.

    role:
      - 'admin': mevcut tum sayfalara erisim, kendi optimizasyonlarini calistirir.
      - 'kurye': sadece kendi gorevlerini ve rotasini gorur (kurye paneli).
    linked_courier_id: 'kurye' rolu icin couriers.id; admin'in sahip oldugu bir
        kurye profiline isaret eder. Admin icin None.
    """
    username = (username or "").strip()
    if len(username) < 3:
        return False, "Kullanıcı adı en az 3 karakter olmalı."
    if len(password) < _MIN_PASSWORD_LEN:
        return False, f"Parola en az {_MIN_PASSWORD_LEN} karakter olmalı."
    if role not in _GECERLI_ROLLER:
        return False, f"Geçersiz rol: {role!r}"
    if kullanici_var(username):
        return False, "Bu kullanıcı adı zaten kayıtlı."

    salt = secrets.token_bytes(_SALT_BYTES)
    pwd_hash = _hash_password(password, salt, _ITERATIONS)
    try:
        with _conn() as c:
            c.execute(
                "INSERT INTO users (username, salt, pwd_hash, depot_id, "
                "role, linked_courier_id, iterations) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (username, salt, pwd_hash,
                 int(depot_id) if depot_id is not None else None,
                 role,
                 int(linked_courier_id) if linked_courier_id is not None else None,
                 _ITERATIONS),
            )
        return True, "Hesap oluşturuldu. Giriş yapabilirsiniz."
    except sqlite3.IntegrityError:
        return False, "Bu kullanıcı adı zaten kayıtlı."


def giris(username: str, password: str) -> tuple[bool, str]:
    """Kimlik doğrulama. (ok, mesaj) döner."""
    username = (username or "").strip()
    if not username or not password:
        return False, "Kullanıcı adı ve parola gerekli."

    with _conn() as c:
        r = c.execute(
            "SELECT salt, pwd_hash, iterations FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    # Kullanici yoksa da ayni maliyette bir dogrulama yapariz. Aksi halde
    # yanit suresi ve mesaj farki "bu kullanici adi kayitli mi" sorusunu
    # ele verir (user enumeration). Mesaj her iki durumda ayni.
    if r is None:
        _verify_password(password, _DUMMY_SALT, b"\x00" * _DKLEN, _ITERATIONS)
        return False, "Kullanıcı adı veya parola hatalı."

    salt, expected, iterations = r
    iterations = int(iterations or _ITERATIONS_LEGACY)
    if not _verify_password(password, salt, expected, iterations):
        return False, "Kullanıcı adı veya parola hatalı."

    # Kademeli yukseltme: kayit hedeften dusuk bir iterasyonla olusturulmussa,
    # dogru parolayi elimizdeyken hash'i yeni parametreyle yeniden yaz.
    if iterations < _ITERATIONS:
        yeni_salt = secrets.token_bytes(_SALT_BYTES)
        yeni_hash = _hash_password(password, yeni_salt, _ITERATIONS)
        with _conn() as c:
            c.execute(
                "UPDATE users SET salt = ?, pwd_hash = ?, iterations = ? "
                "WHERE username = ?",
                (yeni_salt, yeni_hash, _ITERATIONS, username),
            )

    return True, "Giriş başarılı."


def get_depot(username: str) -> int | None:
    """Kullanıcının seçtiği depo ID'si (yoksa None)."""
    with _conn() as c:
        r = c.execute(
            "SELECT depot_id FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    return None if r is None else r[0]


def set_depot(username: str, depot_id: int) -> bool:
    """Onboarding'de depo seçimi günceller."""
    with _conn() as c:
        cur = c.execute(
            "UPDATE users SET depot_id = ? WHERE username = ?",
            (int(depot_id), username),
        )
    return cur.rowcount > 0


# ── Optimizasyon geçmişi ────────────────────────────────────────────────────

def _json_default(v: Any):
    if hasattr(v, "item"):
        return v.item()
    if hasattr(v, "tolist"):
        return v.tolist()
    return str(v)


def _json_dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=_json_default)


def optimizasyon_kaydet(
    username: str,
    sonuc: dict,
    noktalar: list[dict],
) -> int:
    """Optimizasyon sonucunu ve durak planini SQLite gecmisine kaydeder."""
    rb = sonuc["rl_bilgi"]
    za = sonuc.get("zaman_analizi") or {}

    with _conn() as c:
        cur = c.execute(
            """
            INSERT INTO optimization_runs (
                username, algorithm, courier_count, vehicle_type,
                total_distance_m, total_co2_kg, delivered_count,
                total_delay_min, time_violations, routes_json, summary_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                sonuc.get("algoritma", "—"),
                int(sonuc.get("k_sayisi", 0)),
                str(sonuc.get("arac_tipi", "")),
                float(rb.get("toplam_mesafe_m", 0.0)),
                float(rb.get("toplam_co2_kg", 0.0)),
                int(rb.get("teslim_edilen", 0)),
                float(za.get("toplam_gecikme_dk", 0.0)),
                int(za.get("zaman_ihlali_sayisi", 0)),
                _json_dumps(sonuc.get("rotalar", [])),
                _json_dumps({
                    "rl_bilgi": rb,
                    "zaman_analizi": za,
                    "kurye_profilleri": sonuc.get("kurye_profilleri", []),
                    "karsilastirma": sonuc.get("karsilastirma", {}),
                    "co2_senaryolari": sonuc.get("co2_senaryolari", []),
                }),
            ),
        )
        run_id = int(cur.lastrowid)

        varislar = za.get("kurye_varislar", [])
        for k, rota in enumerate(sonuc.get("rotalar", [])):
            kurye_varis = varislar[k] if k < len(varislar) else []
            for sira, dugum in enumerate(rota, start=1):
                if dugum == 0:
                    ad = "Depo"
                    agirlik = 0.0
                elif 0 < dugum <= len(noktalar):
                    n = noktalar[dugum - 1]
                    ad = str(n.get("ad", f"Nokta {dugum}"))
                    agirlik = float(n.get("agirlik", 0.0))
                else:
                    ad = f"?{dugum}"
                    agirlik = 0.0

                arrival_min = None
                if sira - 1 < len(kurye_varis):
                    arrival_min = float(kurye_varis[sira - 1][1])

                c.execute(
                    """
                    INSERT INTO route_assignments (
                        run_id, courier_index, stop_order, node_id,
                        stop_name, package_weight_kg, arrival_min
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (run_id, k, sira, int(dugum), ad, agirlik, arrival_min),
                )
    return run_id


def optimizasyon_gecmisi(username: str, limit: int = 50) -> list[dict]:
    """Kullanıcının son optimizasyonlarını özet olarak döndürür."""
    with _conn() as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(
            """
            SELECT id, created_at, algorithm, courier_count, vehicle_type,
                   total_distance_m, total_co2_kg, delivered_count,
                   total_delay_min, time_violations
            FROM optimization_runs
            WHERE username = ?
            ORDER BY datetime(created_at) DESC, id DESC
            LIMIT ?
            """,
            (username, int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def optimizasyon_detay(username: str, run_id: int) -> dict | None:
    """Tek bir geçmiş kaydını ve durak atamalarını döndürür."""
    with _conn() as c:
        c.row_factory = sqlite3.Row
        run = c.execute(
            """
            SELECT *
            FROM optimization_runs
            WHERE username = ? AND id = ?
            """,
            (username, int(run_id)),
        ).fetchone()
        if run is None:
            return None
        stops = c.execute(
            """
            SELECT courier_index, stop_order, node_id, stop_name,
                   package_weight_kg, arrival_min
            FROM route_assignments
            WHERE run_id = ?
            ORDER BY courier_index, stop_order
            """,
            (int(run_id),),
        ).fetchall()

    data = dict(run)
    data["rotalar"] = json.loads(data.get("routes_json") or "[]")
    data["summary"] = json.loads(data.get("summary_json") or "{}")
    data["duraklar"] = [dict(s) for s in stops]
    return data


# ── Kurye profilleri (couriers) ──────────────────────────────────────────────
# Sahaya cikan kuryeleri kullanici basina kayit altinda tutar. Optimizasyon
# ekrani 'aktif' olanlari otomatik kullanir; UI yonetim sayfasi (Kurye
# Profilleri) bu fonksiyonlar uzerinden CRUD yapar.

_ARAC_GECERLI = {
    "bisiklet", "elektrikli", "motorsiklet", "dizel_arac", "benzinli_arac",
}


def _kurye_row_to_dict(row: sqlite3.Row) -> dict:
    """DB satirini dashboard'un bekledigi profil sozluk yapisina cevirir."""
    # username SELECT listesinde varsa ekle (sahiplik dogrulamasi icin)
    sozluk = {
        "id":          int(row["id"]),
        "ad":          row["ad"],
        "iletisim":    row["iletisim"] or "",
        "arac_tipi":   row["arac_tipi"],
        # Dashboard kodu eski isimleri kullaniyor — uyumlu kalmak icin ikisini de
        # uretiriz. 'kapasite' ve 'hiz_carpani' optimizasyon icin gereklidir.
        "kapasite":    float(row["kapasite_kg"]),
        "kapasite_kg": float(row["kapasite_kg"]),
        "hiz_carpani": float(row["hiz_carpani"]),
        "aktif":       bool(row["aktif"]),
        "created_at":  row["created_at"],
    }
    try:
        sozluk["username"] = row["username"]
    except (IndexError, KeyError):
        pass
    return sozluk


def _normalize_kurye_alanlari(
    ad: str,
    iletisim: str,
    arac_tipi: str,
    kapasite_kg: float,
    hiz_carpani: float,
) -> tuple[bool, str, dict]:
    """Form girdilerini dogrular ve DB icin temiz degerler dondurur."""
    ad = (ad or "").strip()
    if len(ad) < 2:
        return False, "Kurye adı en az 2 karakter olmalı.", {}
    arac_tipi = (arac_tipi or "").strip()
    if arac_tipi not in _ARAC_GECERLI:
        return False, f"Geçersiz araç tipi: {arac_tipi!r}", {}
    try:
        kap = float(kapasite_kg)
        hiz = float(hiz_carpani)
    except (TypeError, ValueError):
        return False, "Kapasite ve hız sayısal olmalı.", {}
    if not (1.0 <= kap <= 500.0):
        return False, "Kapasite 1-500 kg aralığında olmalı.", {}
    if not (0.1 <= hiz <= 5.0):
        return False, "Hız çarpanı 0.1-5.0 aralığında olmalı.", {}
    return True, "", {
        "ad":          ad,
        "iletisim":    (iletisim or "").strip(),
        "arac_tipi":   arac_tipi,
        "kapasite_kg": kap,
        "hiz_carpani": hiz,
    }


def kuryeleri_listele(username: str, sadece_aktif: bool = False) -> list[dict]:
    """Kullanicinin kayitli kuryelerini sirali (ad ASC) dondurur."""
    sorgu = """
        SELECT id, ad, iletisim, arac_tipi, kapasite_kg, hiz_carpani,
               aktif, created_at
        FROM couriers
        WHERE username = ?
    """
    params: tuple = (username,)
    if sadece_aktif:
        sorgu += " AND aktif = 1"
    sorgu += " ORDER BY aktif DESC, lower(ad) ASC, id ASC"
    with _conn() as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(sorgu, params).fetchall()
    return [_kurye_row_to_dict(r) for r in rows]


def kurye_ekle(
    username: str,
    ad: str,
    iletisim: str = "",
    arac_tipi: str = "dizel_arac",
    kapasite_kg: float = 50.0,
    hiz_carpani: float = 1.0,
    aktif: bool = True,
) -> tuple[bool, str, int | None]:
    """Yeni kurye olusturur. (ok, mesaj, id) doner."""
    ok, msg, alanlar = _normalize_kurye_alanlari(
        ad, iletisim, arac_tipi, kapasite_kg, hiz_carpani
    )
    if not ok:
        return False, msg, None
    with _conn() as c:
        cur = c.execute(
            """
            INSERT INTO couriers (
                username, ad, iletisim, arac_tipi, kapasite_kg,
                hiz_carpani, aktif
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                alanlar["ad"], alanlar["iletisim"], alanlar["arac_tipi"],
                alanlar["kapasite_kg"], alanlar["hiz_carpani"],
                1 if aktif else 0,
            ),
        )
    return True, "Kurye eklendi.", int(cur.lastrowid)


def kurye_guncelle(
    username: str,
    kurye_id: int,
    ad: str,
    iletisim: str,
    arac_tipi: str,
    kapasite_kg: float,
    hiz_carpani: float,
    aktif: bool,
) -> tuple[bool, str]:
    """Mevcut kuryeyi gunceller. Yalniz sahibi (username) degisiklik yapabilir."""
    ok, msg, alanlar = _normalize_kurye_alanlari(
        ad, iletisim, arac_tipi, kapasite_kg, hiz_carpani
    )
    if not ok:
        return False, msg
    with _conn() as c:
        cur = c.execute(
            """
            UPDATE couriers
               SET ad = ?, iletisim = ?, arac_tipi = ?,
                   kapasite_kg = ?, hiz_carpani = ?, aktif = ?
             WHERE id = ? AND username = ?
            """,
            (
                alanlar["ad"], alanlar["iletisim"], alanlar["arac_tipi"],
                alanlar["kapasite_kg"], alanlar["hiz_carpani"],
                1 if aktif else 0,
                int(kurye_id), username,
            ),
        )
    if cur.rowcount == 0:
        return False, "Kurye bulunamadı veya bu hesap üzerinde değil."
    return True, "Kurye güncellendi."


def kurye_sil(username: str, kurye_id: int) -> bool:
    """Kurye kaydini siler (sadece sahibi silebilir)."""
    with _conn() as c:
        cur = c.execute(
            "DELETE FROM couriers WHERE id = ? AND username = ?",
            (int(kurye_id), username),
        )
    return cur.rowcount > 0


def kurye_durumunu_degistir(username: str, kurye_id: int, aktif: bool) -> bool:
    """Aktif/pasif bayragini gunceller (tekil toggle)."""
    with _conn() as c:
        cur = c.execute(
            "UPDATE couriers SET aktif = ? WHERE id = ? AND username = ?",
            (1 if aktif else 0, int(kurye_id), username),
        )
    return cur.rowcount > 0


# ── Rol & kurye-user baglantisi ──────────────────────────────────────────────

def get_role(username: str) -> str:
    """Kullanicinin rolunu doner (varsayilan 'admin')."""
    with _conn() as c:
        r = c.execute(
            "SELECT role FROM users WHERE username = ?", (username,),
        ).fetchone()
    if not r:
        return ROL_ADMIN
    return str(r[0] or ROL_ADMIN)


def set_role(username: str, role: str) -> bool:
    if role not in _GECERLI_ROLLER:
        raise ValueError(f"Gecersiz rol: {role!r}")
    with _conn() as c:
        cur = c.execute(
            "UPDATE users SET role = ? WHERE username = ?",
            (role, username),
        )
    return cur.rowcount > 0


def get_linked_courier(username: str) -> int | None:
    """Kurye rolundeki kullanicinin baglandigi couriers.id'sini doner."""
    with _conn() as c:
        r = c.execute(
            "SELECT linked_courier_id FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if not r or r[0] is None:
        return None
    return int(r[0])


def kurye_detayi(kurye_id: int) -> dict | None:
    """Couriers tablosundan tek kayit getirir (kurye paneli icin)."""
    with _conn() as c:
        c.row_factory = sqlite3.Row
        r = c.execute(
            "SELECT id, username, ad, iletisim, arac_tipi, kapasite_kg, "
            "hiz_carpani, aktif, created_at FROM couriers WHERE id = ?",
            (int(kurye_id),),
        ).fetchone()
    if r is None:
        return None
    return _kurye_row_to_dict(r)


def kurye_hesabi_olustur(
    admin_username: str,
    kurye_id: int,
    yeni_username: str,
    yeni_parola: str,
) -> tuple[bool, str]:
    """Admin'in sahip oldugu bir kurye profilini yeni bir user'a baglar.

    Olusturulan user:
      - role='kurye'
      - linked_courier_id=kurye_id
    Admin'in sahip olmadigi bir kurye_id ile cagri reddedilir (izolasyon).
    """
    kurye = kurye_detayi(kurye_id)
    if kurye is None or kurye["username"] != admin_username:
        return False, "Bu kurye profili bu hesaba ait değil."
    ok, msg = kayit(
        yeni_username, yeni_parola,
        role=ROL_KURYE, linked_courier_id=int(kurye_id),
    )
    return ok, msg


def courier_user_username(kurye_id: int) -> str | None:
    """Bir kurye profiline bagli kurye-rolundeki user'in username'ini doner.

    Yoksa None (kurye icin login hesabi henuz olusturulmamis demektir).
    """
    with _conn() as c:
        r = c.execute(
            "SELECT username FROM users WHERE linked_courier_id = ? AND role = ?"
            " LIMIT 1",
            (int(kurye_id), ROL_KURYE),
        ).fetchone()
    return str(r[0]) if r else None


def courier_admin_username(kurye_id: int) -> str | None:
    """Bir kurye profilinin sahibini (admin user) doner — kurye panelinde
    gorevleri admin'in DB scope'unda aramak icin gerekli.
    """
    with _conn() as c:
        r = c.execute(
            "SELECT username FROM couriers WHERE id = ?",
            (int(kurye_id),),
        ).fetchone()
    return str(r[0]) if r else None


# ── Liste yardımcısı: depo yeniden sıralama ──────────────────────────────────

def noktalari_depoya_gore_sirala(noktalar: list[dict], depot_id: int) -> list[dict]:
    """
    Verilen TUM_NOKTALAR listesini, depot_id 0. indeksde olacak şekilde yeniden sıralar.
    Eski depo (id=0) teslimat noktalarına düşer.
    Returns: yeni liste (orijinal değişmez).
    """
    if depot_id is None:
        return list(noktalar)

    yeni_depo = next((n for n in noktalar if n["id"] == depot_id), None)
    if yeni_depo is None:
        return list(noktalar)

    # Yeni depo 0. indekse, diğerleri sırasıyla
    diger = [n for n in noktalar if n["id"] != depot_id]
    yeni_liste = [{**yeni_depo, "agirlik": 0.0}]
    yeni_liste.extend(diger)
    return yeni_liste
