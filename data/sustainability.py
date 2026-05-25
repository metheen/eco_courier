"""Sürdürülebilirlik senaryosu yardımcıları."""

from __future__ import annotations

from env.delivery_env import ARAC_CO2


ARAC_ADLARI = {
    "bisiklet": "Bisiklet",
    "elektrikli": "Elektrikli",
    "motorsiklet": "Motosiklet",
    "dizel_arac": "Dizel Araç",
    "benzinli_arac": "Benzinli Araç",
}


def co2_senaryolari(
    toplam_mesafe_m: float,
    mevcut_co2_kg: float,
) -> list[dict]:
    """
    Aynı rota mesafesi tüm filo tek araç tipiyle yapılsaydı CO2 ne olurdu?

    Optimizasyon sonucunu değiştirmez; yalnızca var olan toplam rota mesafesi
    üzerinden karşılaştırmalı emisyon hesabı yapar.
    """
    mevcut = float(mevcut_co2_kg)
    rows: list[dict] = []
    for arac_tipi, katsayi in ARAC_CO2.items():
        co2 = float(toplam_mesafe_m) * float(katsayi)
        fark = co2 - mevcut
        tasarruf_yuzde = ((mevcut - co2) / mevcut * 100.0) if mevcut > 0 else 0.0
        rows.append({
            "arac_tipi": arac_tipi,
            "arac_adi": ARAC_ADLARI.get(arac_tipi, arac_tipi.replace("_", " ").title()),
            "co2_kg": co2,
            "fark_kg": fark,
            "tasarruf_yuzde": tasarruf_yuzde,
        })
    rows.sort(key=lambda r: r["co2_kg"])
    return rows
