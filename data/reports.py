"""Excel raporu üreticileri."""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd

from env.delivery_env import dk_to_saat


def build_vardiya_raporu_xlsx(
    sonuc: dict,
    rb: dict,
    noktalar: list[dict],
    username: str,
) -> bytes:
    """
    Kurumsal vardiya ve sürdürülebilirlik raporunu bellek içinde .xlsx üretir.

    Sheet'ler:
      1. Özet & Sürdürülebilirlik
      2. Kurye Vardiya Planı
      3. CO2 Senaryoları (varsa)
    """
    za = sonuc.get("zaman_analizi")
    has_tw = za is not None
    profiller = sonuc.get("kurye_profilleri", [])
    arac_ozeti = ", ".join(
        f"{p.get('ad', f'Kurye {i + 1}')}: {p.get('arac_tipi', 'dizel_arac')}"
        for i, p in enumerate(profiller)
    ) or str(sonuc["arac_tipi"]).replace("_", " ").title()

    ozet_satirlar: list[tuple[str, object]] = [
        ("Kullanılan Algoritma", sonuc.get("algoritma", "—")),
        ("Kurye Sayısı", sonuc["k_sayisi"]),
        ("Kurye Profilleri", arac_ozeti),
        ("Toplam Mesafe (km)", round(rb["toplam_mesafe_m"] / 1000.0, 2)),
        ("Toplam CO₂ Emisyonu (kg)", round(rb["toplam_co2_kg"], 3)),
        ("Dağıtılan Toplam Yük (kg)", round(float(sum(rb["kurye_yukleri_kg"])), 1)),
        ("İş Yükü Std Sapması (km)", round(rb.get("mesafe_std_m", 0.0) / 1000.0, 2)),
        ("Maks. Kurye Mesafe Farkı (km)",
            round(rb.get("maks_mesafe_farki_m", 0.0) / 1000.0, 2)),
        ("Tamamlanan Teslimat",
            f"{rb['teslim_edilen']} / {rb['teslim_edilen'] + rb['kalan_siparis']}"),
    ]
    if has_tw:
        ozet_satirlar.extend([
            ("Toplam Gecikme (dk)", round(za["toplam_gecikme_dk"], 1)),
            ("Zaman İhlali Sayısı", int(za["zaman_ihlali_sayisi"])),
            ("Pencere Uyumu (toplam)",
                f"{sum(za['kurye_pencere_uyum'])} / {sum(za['kurye_pencere_toplam'])}"),
        ])
    ozet_satirlar.extend([
        ("Rapor Tarihi", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Hazırlayan Kullanıcı", username),
    ])

    ozet_df = pd.DataFrame(ozet_satirlar, columns=["Metrik", "Değer"])
    co2_senaryo_df = pd.DataFrame([
        {
            "Araç Tipi": s["arac_adi"],
            "Toplam CO₂ (kg)": round(float(s["co2_kg"]), 3),
            "Mevcut Seçime Göre Fark (kg)": round(float(s["fark_kg"]), 3),
            "Tasarruf / Artış (%)": round(float(s["tasarruf_yuzde"]), 1),
        }
        for s in sonuc.get("co2_senaryolari", [])
    ])

    vardiya_satirlar: list[dict] = []
    for k in range(sonuc["k_sayisi"]):
        profil = profiller[k] if k < len(profiller) else {}
        kurye_adi = profil.get("ad", f"Kurye {k + 1}")
        kurye_arac = str(profil.get("arac_tipi", "dizel_arac")).replace("_", " ")
        kurye_kapasite = float(profil.get("kapasite", 50.0))
        kurye_hiz = float(profil.get("hiz_carpani", 1.0))
        rota = sonuc["rotalar"][k]
        varislar = (
            za["kurye_varislar"][k]
            if has_tw and k < len(za["kurye_varislar"])
            else None
        )

        for sira, dugum in enumerate(rota, start=1):
            if dugum == 0:
                durak_ad = "Depo"
                paket_kg = 0.0
                oncelik = "—"
            elif 0 < dugum <= len(noktalar):
                n = noktalar[dugum - 1]
                durak_ad = n["ad"]
                paket_kg = float(n.get("agirlik", 0.0))
                oncelik = str(n.get("oncelik", "normal"))
            else:
                durak_ad = f"?{dugum}"
                paket_kg = 0.0
                oncelik = "—"

            satir: dict = {
                "Kurye Adı": kurye_adi,
                "Araç Tipi": kurye_arac,
                "Kapasite (kg)": kurye_kapasite,
                "Hız Çarpanı": kurye_hiz,
                "Rota Sırası": sira,
                "Durak Adı": durak_ad,
                "Öncelik": oncelik,
                "Paket Ağırlığı (kg)": paket_kg,
            }
            if varislar is not None and (sira - 1) < len(varislar):
                _, varis_dk = varislar[sira - 1]
                satir["Tahmini Varış Saati"] = dk_to_saat(varis_dk)
            vardiya_satirlar.append(satir)

    vardiya_df = pd.DataFrame(vardiya_satirlar)

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
        ozet_sheet = "1. Özet & Sürdürülebilirlik"
        vardiya_sheet = "2. Kurye Vardiya Planı"
        co2_sheet = "3. CO2 Senaryoları"

        ozet_df.to_excel(writer, sheet_name=ozet_sheet, index=False)
        vardiya_df.to_excel(writer, sheet_name=vardiya_sheet, index=False)
        if not co2_senaryo_df.empty:
            co2_senaryo_df.to_excel(writer, sheet_name=co2_sheet, index=False)

        wb = writer.book
        hdr_fmt = wb.add_format({
            "bold": True, "bg_color": "#16a34a", "font_color": "#ffffff",
            "border": 1, "align": "center", "valign": "vcenter",
        })
        metric_key_fmt = wb.add_format({
            "border": 1, "bold": True, "bg_color": "#f0fdf4",
            "valign": "vcenter",
        })
        cell_fmt = wb.add_format({"border": 1, "valign": "vcenter"})

        sheets = [
            (ozet_sheet, ozet_df, True),
            (vardiya_sheet, vardiya_df, False),
        ]
        if not co2_senaryo_df.empty:
            sheets.append((co2_sheet, co2_senaryo_df, False))

        for sheet_name, df, ilk_kolon_vurgulu in sheets:
            ws = writer.sheets[sheet_name]
            for c, col in enumerate(df.columns):
                ws.write(0, c, col, hdr_fmt)

            for r in range(len(df)):
                for c in range(len(df.columns)):
                    val = df.iloc[r, c]
                    if pd.isna(val):
                        val = ""
                    fmt = metric_key_fmt if (ilk_kolon_vurgulu and c == 0) else cell_fmt
                    ws.write(r + 1, c, val, fmt)

            for c, col in enumerate(df.columns):
                icerik_max = df[col].astype(str).map(len).max() if len(df) > 0 else 0
                genislik = min(max(len(str(col)), int(icerik_max)) + 4, 40)
                ws.set_column(c, c, genislik)

            ws.freeze_panes(1, 0)
            ws.set_zoom(110)

    return buf.getvalue()
