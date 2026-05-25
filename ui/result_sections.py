"""Sonuç ekranındaki tekrar kullanılabilir analiz bölümleri."""

from __future__ import annotations

import streamlit as st


def render_algorithm_comparison(karsilastirma: dict | None) -> None:
    """Algoritma karşılaştırma tablosu ve kazanan metrik kartları."""
    if not karsilastirma:
        return

    import pandas as pd

    st.markdown("<div style='height:20px'></div>", unsafe_allow_html=True)
    st.markdown("#### 🧪 Algoritma Karşılaştırması")

    kars_df = pd.DataFrame([
        {
            "Algoritma": ad,
            "Çözüm Süresi (s)": round(v["cozum_suresi_s"], 3),
            "Toplam Mesafe (km)": round(v["toplam_mesafe_km"], 2),
            "Toplam CO₂ (kg)": round(v["toplam_co2_kg"], 3),
            "Teslimat": v["teslim_edilen"],
            "Mesafe Std (km)": round(v["mesafe_std_km"], 2),
            "Gecikme (dk)": round(v.get("toplam_gecikme_dk", 0), 1),
            "Zaman İhlali": v.get("zaman_ihlali", 0),
        }
        for ad, v in karsilastirma.items()
    ])

    en_dusuk_co2 = kars_df["Toplam CO₂ (kg)"].min()
    en_hizli = kars_df["Çözüm Süresi (s)"].min()

    def _vurgu(row):
        stiller = ["" for _ in row.index]
        if row["Toplam CO₂ (kg)"] == en_dusuk_co2:
            idx = list(row.index).index("Toplam CO₂ (kg)")
            stiller[idx] = "background-color: #dcfce7; font-weight:700"
        if row["Çözüm Süresi (s)"] == en_hizli:
            idx = list(row.index).index("Çözüm Süresi (s)")
            stiller[idx] = "background-color: #dbeafe; font-weight:700"
        return stiller

    st.dataframe(
        kars_df.style.apply(_vurgu, axis=1),
        hide_index=True,
        use_container_width=True,
    )

    algos = list(karsilastirma.keys())
    if len(algos) >= 2:
        co2_pairs = sorted(
            ((karsilastirma[a]["toplam_co2_kg"], a) for a in algos),
            key=lambda t: t[0],
        )
        co2_min, en_az_co2 = co2_pairs[0]
        co2_next, en_yakin_rakip = co2_pairs[1]
        tasarruf = co2_next - co2_min
        yuzde = (tasarruf / max(co2_next, 1e-9)) * 100

        sure_pairs = sorted(
            ((karsilastirma[a]["cozum_suresi_s"], a) for a in algos),
            key=lambda t: t[0],
        )
        sure_min, en_hizli = sure_pairs[0]
        sure_next, _ = sure_pairs[1]

        mc1, mc2 = st.columns(2)
        with mc1:
            st.metric(
                label=f"🌱 En Az CO₂ — {en_az_co2}",
                value=f"{co2_min:.3f} kg",
                delta=f"-{tasarruf:.3f} kg ({yuzde:.1f}%) vs {en_yakin_rakip}",
                delta_color="inverse",
            )
        with mc2:
            st.metric(
                label=f"⚡ En Hızlı Çözüm — {en_hizli}",
                value=f"{sure_min:.3f} s",
                delta=f"vs {sure_next:.3f} s",
                delta_color="off",
            )

    st.caption(
        "🟩 = en düşük CO₂  ·  🟦 = en kısa çözüm süresi. "
        "RL süresi modelin önceden eğitildiği varsayımıyla yalnızca "
        "rota çıkarımını (inference) ölçer."
    )


def render_co2_what_if(senaryolar: list[dict] | None) -> None:
    """Araç tipi bazlı CO2 senaryo tablosu."""
    if not senaryolar:
        return

    import pandas as pd

    st.markdown("<div style='height:20px'></div>", unsafe_allow_html=True)
    st.markdown("#### 🌱 What-if CO₂ Analizi")
    sen_df = pd.DataFrame([
        {
            "Araç Tipi": s["arac_adi"],
            "Toplam CO₂ (kg)": round(float(s["co2_kg"]), 3),
            "Mevcut Seçime Göre Fark (kg)": round(float(s["fark_kg"]), 3),
            "Tasarruf / Artış (%)": round(float(s["tasarruf_yuzde"]), 1),
        }
        for s in senaryolar
    ])
    en_dusuk = sen_df["Toplam CO₂ (kg)"].min()

    def _co2_vurgu(row):
        stiller = ["" for _ in row.index]
        if row["Toplam CO₂ (kg)"] == en_dusuk:
            idx = list(row.index).index("Toplam CO₂ (kg)")
            stiller[idx] = "background-color: #dcfce7; font-weight:700"
        return stiller

    st.dataframe(
        sen_df.style.apply(_co2_vurgu, axis=1),
        hide_index=True,
        use_container_width=True,
    )
    en_iyi = min(senaryolar, key=lambda s: s["co2_kg"])
    st.caption(
        "Bu tablo mevcut rota sırasını değiştirmez; aynı toplam mesafenin "
        f"farklı araç tipleriyle yapılması halinde oluşacak emisyonu gösterir. "
        f"En düşük senaryo: {en_iyi['arac_adi']}."
    )
