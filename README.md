# EcoCourier

> Çok kuryeli teslimat rotalarını **mesafe, karbon emisyonu ve kuryeler
> arası yük adaleti** için birlikte optimize eden bir pekiştirmeli öğrenme
> ortamı — ve aynı ortamda kıyaslanan üç referans çözücü.

*A reinforcement learning environment for multi-courier delivery routing that
optimizes distance, CO₂ emissions and workload fairness together — benchmarked
against Ant Colony Optimization, OR-Tools and a greedy baseline on the exact
same environment.*

---

## Neden bir baseline değil de üçü birden?

"RL ajanım iyi çalışıyor" cümlesinin, karşılaştırılacak bir şey olmadan
ölçülebilir bir anlamı yok. Bu yüzden aynı `KuryeEnv` ortamı üzerinde dört
çözücü çalışır ve aynı metriklerle raporlanır:

| Ajan | Yöntem | Rolü |
|---|---|---|
| `rl_agent.py` | Multi-Agent Q-Learning (kurye başına bağımsız Q-tablosu) | Asıl yaklaşım |
| `aco_agent.py` | Karınca Kolonisi Optimizasyonu | Meta-sezgisel referans |
| `ortools_agent.py` | Google OR-Tools VRPTW çözücü | Endüstri standardı referans |
| `baseline.py` | Nearest-Neighbor + yük dengeli atama | Alt sınır referansı |

OR-Tools **opsiyonel bağımlılıktır**: kurulu değilse modül import edilebilir
kalır, yalnızca çözüm çağrısı açıklayıcı bir `ImportError` yükseltir.

## Ortam: `KuryeEnv`

Gymnasium API'sine uyan özel bir çevre. Ödül fonksiyonu, ajanın kolay yoldan
puan toplamasını (reward hacking) engelleyecek şekilde tasarlandı:

- **Teslimat ödülü** — her başarılı teslimat pozitif sinyal üretir.
- **Bitirememe cezası** — episode adım sınırında kalan her sipariş ağır ceza.
  Ajanın "hiç hareket etmeyerek ceza almama" stratejisi böylece kapanır.
- **Aksiyon maskeleme** — teslim edilmiş bir noktayı yeniden seçmek cezalıdır
  ve konumu değiştirmez. Ajan `env.aksiyon_maskesi()` ile geçerli hamleleri
  önceden okuyabilir.
- **Adaletsizlik cezası** — kuryeler arası mesafe dağılımının standart sapması
  cezalandırılır. Tek kuryeye bütün yükü bindiren çözüm, toplam mesafesi kısa
  olsa bile kaybeder.
- **CO₂ cezası** — araç tipine göre emisyon katsayısıyla hesaplanır.

### Araç tipleri ve emisyon katsayıları

| Araç | kg CO₂ / km |
|---|---|
| Bisiklet | 0 |
| Elektrikli | ~0,05 |
| Motosiklet | ~0,12 |
| Dizel araç *(varsayılan)* | ~0,21 |
| Benzinli araç | ~0,24 |

Paket ağırlığı ile araç uygunluğu da eşleşir: hafif paket + çevreci araç
kombinasyonu atama skorunda bonus alır.

## Arayüz

Streamlit tabanlı, çok kiracılı bir panel. Oturum akışı dört aşamalı:
giriş/kayıt → depo seçimi (onboarding) → harita ve optimizasyon paneli → çıkış.

Sayfalar: rapor, ayarlar, yardım, geçmiş, model laboratuvarı, kurye
profilleri, bildirimler, yönetici paneli.

**Kimlik doğrulama:** şifreler PBKDF2-HMAC-SHA256 ile, kayıt başına rastgele
salt kullanılarak saklanır; doğrulama `secrets.compare_digest` ile
zamanlama saldırısına kapalı yapılır. Roller: `admin`, `kurye`.

## Kurulum

**Gereksinim:** Python 3.11+

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Çalıştırma

```bash
streamlit run app.py               # arayüz
python train.py                    # ajanı eğit (Q-tablosu .npz olarak kaydedilir)
pytest                             # testler
```

İlk açılışta kullanıcı veritabanı ve şema otomatik oluşturulur; ayrıca bir
kurulum adımı gerekmez.

## Proje yapısı

```
app.py             Streamlit giriş noktası (4 aşamalı oturum akışı)
train.py           Eğitim döngüsü
env/
  delivery_env.py  KuryeEnv — Gymnasium ortamı, ödül tasarımı
  atama.py         Sipariş-kurye atama mantığı
agents/
  rl_agent.py      Multi-Agent Q-Learning + .npz persistansı
  aco_agent.py     Karınca Kolonisi
  ortools_agent.py OR-Tools VRPTW (opsiyonel bağımlılık)
  baseline.py      Greedy referans
data/auth.py       PBKDF2 tabanlı kimlik doğrulama
pages/             8 Streamlit sayfası
tests/             pytest paketi
```

## Lisans

MIT — ayrıntı için [LICENSE](LICENSE).
