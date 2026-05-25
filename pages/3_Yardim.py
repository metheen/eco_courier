"""Yardım sayfası — son kullanıcı için kullanım kılavuzu."""

import streamlit as st

st.set_page_config(page_title="Yardım · EcoCourier", page_icon="❔", layout="wide")

from ui import apply_global_styles, sidebar_branding, panel_open, panel_close

apply_global_styles()
with st.sidebar:
    sidebar_branding()
    st.divider()
    st.markdown("### ❔ Yardım")

st.markdown(
    "<h2 style='color:#16a34a; margin-bottom:0'>❔ Kullanım Kılavuzu</h2>"
    "<p style='color:#64748b; margin-top:4px'>"
    "Sistemi 5 dakikada kullanmaya başlayın.</p>",
    unsafe_allow_html=True,
)
st.divider()

# ── 1. Adım ──────────────────────────────────────────────────────────────────
panel_open("1️⃣ Teslimat Noktalarını Ekleyin")
st.markdown(
    """
    Ana sayfada **interaktif haritaya tıklayarak** teslimat noktası ekleyin.
    Her tıklama yeni bir nokta oluşturur ve sağdaki listede görünür.

    **🗑 Kırmızı çöp kutusu:** Tek bir noktayı kaldırır.
    **Tümünü Sil:** Tüm listeyi sıfırlar.
    **Örnek Yükle:** Isparta için 25 noktalık demo senaryosu yükler.

    > 💡 Depo (Merkez) varsayılan olarak haritada vardır, eklemenize gerek yok.
    """
)
panel_close()

# ── 2. Adım ──────────────────────────────────────────────────────────────────
panel_open("2️⃣ Parametreleri Seçin")
st.markdown(
    """
    Sol panelden:

    - **Kurye Sayısı:** 1-5 arası (Görev dağıtılacak kurye).
    - **Araç Tipi:** 5 farklı seçenek, CO₂ katsayısını belirler:
        - 🚴 Bisiklet (0.00 kg/km) — Sıfır emisyon
        - 🛵 Elektrikli (0.05 kg/km)
        - 🏍 Motosiklet (0.12 kg/km)
        - 🚗 Dizel Araç (0.21 kg/km) — Varsayılan
        - 🚙 Benzinli Araç (0.24 kg/km)
    """
)
panel_close()

# ── 3. Adım ──────────────────────────────────────────────────────────────────
panel_open("3️⃣ Optimize Edin")
st.markdown(
    """
    **⚡ OPTİMİZE ET** butonuna basın. Sistem otomatik olarak:

    1. OpenStreetMap'ten gerçek mesafe matrisini çeker.
    2. Daha önce eğitilmiş model varsa hemen kullanır; yoksa eğitir (~30 sn).
    3. Her kuryeye en iyi rotayı atar.

    **Sonuç ekranında:**
    - Her kurye için **toplam mesafe**, **CO₂**, **yük** ve **rota listesi**.
    - **Haritada renkli çizgilerle** her kuryenin gideceği yol.
    - **CSV indir** ile atamaları dış sistemlere aktarın.
    """
)
panel_close()

# ── İpuçları ──────────────────────────────────────────────────────────────────
panel_open("💡 İpuçları")
st.markdown(
    """
    - **Daha az kurye = daha fazla mesafe / kurye.** İhtiyaca göre dengeleyin.
    - **Bisiklet seçerseniz CO₂ sıfır olur** ama mesafe limitleri varsa dikkat edin.
    - **Aynı kurye/sipariş sayısıyla optimizasyon hızlanır** — model cache'lenir.
    - **Yeni şehir için:** Haritayı kaydırarak farklı bir bölgeye gidin, oraya tıklayın.

    > 🔧 **Geliştirici ayarları:** Detaylı parametreler (episode sayısı, kapasite,
    > ödül ağırlıkları) için **Ayarlar** sayfasına bakın.
    """
)
panel_close()

# ── Sorun Giderme ────────────────────────────────────────────────────────────
panel_open("🛠 Sorun Giderme")
st.markdown(
    """
    | Sorun | Çözüm |
    |---|---|
    | "Optimize Et" butonu pasif | En az kurye sayısı kadar nokta ekleyin |
    | OSRM erişilemiyor hatası | İnternet bağlantınızı kontrol edin — Haversine fallback otomatik devreye girer |
    | Eski sonuç kaldı | Yeni nokta eklediğinizde sonuç otomatik sıfırlanır |
    | Sayfa beyaz / boş | Cmd+R ile yenileyin |
    """
)
panel_close()
