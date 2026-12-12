# Seri üretim hattı (HappyWan, fal.ai)

Sentetik eğitim videolarını kart listesinden toplu üretir, birleştirir ve otomatik kalite kontrolünden geçirir.
Etiketler senaryodan değil, kalite kontrolün ölçtüğü **gerçekleşen zamanlardan** üretilmelidir.

| Dosya | Görev |
|---|---|
| `senaryo_sablon.py` | Video tanımı (kartlar + tipik/atipik + karakterler) → parça promptları + kalite tanımı + plan |
| `toplu_uret.py` | Plan → (`--onay` ile) parça parça üretim → son kare → birleştirme → kalite kontrol; `defter.jsonl` |
| `parca_birlestir.py` | Parçaları birleştirir; renk eşitleme (LUT), ses geçişi, ek yeri raporu |
| `kalite_kontrol.py` | Teknik, konuşma (beklenen ifadeler, sayı, kayma), ekranda yazı (OCR), konuşmacı, yüz |
| `konusmaci.py` | ECAPA konuşmacı gömmeleri; parçalar arası ses tutarlılığı |
| `ornek_senaryolar/` | Örnek tanım ve kalite tanımları |

## Kullanım
```
python toplu_uret.py ornek_senaryolar/ornek_babakiz_tanim.json            # yalnız plan + ücret
python toplu_uret.py ornek_senaryolar/ornek_babakiz_tanim.json --onay     # ücretli üretim
```
Ortam: Python 3.12; paketler `requirements.txt` içinde (torch ayrıca kurulur). Node ve `backend/.env` içinde `FAL_KEY`
gerekir (gönderim `backend/happywan_deneme.js` ile). GPU zorunlu değil; konuşma dökümü CPU'da da çalışır.

| Ortam değişkeni | Ne |
|---|---|
| `WHISPER_DIR` | faster-whisper model klasörü (ör. large-v3-turbo). Zorunlu (kalite kontrol). |
| `ECAPA_DIR` | `speechbrain/spkrec-ecapa-voxceleb` klasörü (konuşmacı tutarlılığı). |
| `URETIM_ASR_DEVICE` | `cpu` / `cuda` / `auto` (varsayılan `auto`). |
| `URETIM_CIKIS` | Çıktı klasörü; varsayılan depo içi `outputs/uretim_seri` (git dışı). `--cikis` ile de verilir. |
| `URETIM_GORSEL_DIR` | Tanımlardaki göreli `baslangic_gorseli` yollarının klasörü; yoksa tanım dosyasının klasörü. |

Başlangıç görselleri depoda tutulmaz; tanımlarda yalnız dosya adı yazılır. `rapidocr-onnxruntime` CPU `onnxruntime`
paketini çeker; GPU kullanılıyorsa onu kaldırıp `onnxruntime-gpu` bırakın (aynı modül adı çakışır).

## Video yapısı (2026-12-12 kararı)
- Her video sabit **3 × 45 sn = 135 sn**; parça başına en çok 3 uyaran (toplam 9 yer).
- `kartlar` verilirse malzemeye göre gruplanır: parça 1 D01/D02/D06 (nesnesiz), parça 2 D05/D09/D07 (küpler),
  parça 3 D10/D08 (+ boş yer). İstenirse `parcalar` ile düzen elle verilir. D08, D10'dan sonra gelmeli.
- Olaylar arası en az 4–5 sn (`bosluk_s`), en çok 9 sn; artan süre olaylar arasına eşit dağıtılır. Kapanış ayrıntıları
  aşağıda (güncel: son 2 sn).
- Aynı akış uygulamanın video stüdyosunda da var (`backend/guided_template.js`, `backend/video_seam.js`); prompt
  metni iki tarafta birebir aynı tutulmalı.

- **Sessizlik kuralı (2026-12-12):** Her promptta yetişkinin yalnız hangi saniyelerde konuştuğu ve öncesinde, arasında,
  sonrasında tamamen sessiz kaldığı, erken konuşmadığı ve cümleyi tekrarlamadığı açıkça yazılır. Sebep: seri 1 video 1
  parça 2'de yönerge 11 sn erken ve art arda iki kez söylendi. Henüz üretimde sınanmadı.

- **Kapanış ve israf (2026-12-12):** Parça 1–2 sonu 4 sn durgun kapanış (7 sn israftı). Kapanış pozu 6'lık havuzdan,
  videoya göre başlayıp her parçada bir sonraki → aynı videoda ardışık parçalar aynı pozla bitmez.
  "Zaman kuralı": hiçbir olay belirtilen saniyeden önce başlamaz (model olayları öne çekiyordu). Olaylar arası 5–9 sn
  (tepki penceresi; çocuk oynamaya devam eder). `parca_birlestir` her parçanın sonundaki ≥6 sn durgun+sessiz bölümü
  4 sn'ye kırpar (yalnız izlenen süre kısalır; ödenen süre değişmez).

- **Doğal oyun ve kısa kapanış (2026-12-12, güncel):** Olaylar arasında ve son olaydan sonra çocuk kendi başına küplerle
  oynar (6'lık oyun havuzu, parçaya göre dönüşümlü; kartlarla karışmasın diye yetişkine bakmaz/göstermez, kâğıt ve
  boyaya dokunmaz; yetişkin sessiz izler). Yalnız son 2 sn sakinleşme (poz havuzu). Kabul edilen parçanın son karesi
  hareketliyse `toplu_uret.ek_yeri_hazirla` son 5 sn'deki en son durgun karede keser; sonraki parça oradan başlar.
  Birleştirmede sondaki ≥3 sn donukluk 2 sn'ye kırpılır.

## Bilinen sınırlar
- Kart kütüphanesinde D03 ve D04 yok; D02/D05/D10 atipik ve D06 tipik tarifleri henüz denenmedi (plan uyarı verir).
- Kalite eşikleri geçicidir (kalibre edilmedi): plana göre kayma > 4 sn, konuşmacı benzerliği < 0,35, çocuk yüzü < 40 px.
- Konuşmacı ölçümü tek kelimelik konuşmalarda güvenilmez; parça başına birleşik konuşma kullanılır.

## Parça kapısı
Her parça indirilir indirilmez denetlenir (`toplu_uret.parca_kapisi`): teknik (ses, donma), ekranda yazı (OCR),
parçadaki her uyaranın beklenen sayıda söylenmesi ve plana göre kaymanın ≤ 4 sn olması, ardışık uyaranlar arasında
≥ 3 sn. Geçmeyen parça aynı başlangıç karesiyle en çok `--yeniden` (varsayılan 1) kez yeniden üretilir; yine geçmezse
video durdurulur (sonraki parçalara para harcanmaz). Her deneme ve red nedeni `defter.jsonl`'de; yalnız "kabul"
parçalar devam ederken atlanır. Plan, yeniden denemeler dahil en kötü durum tutarını da yazar.
Sınama (2026-12-12): 90 sn videonun parça 1'i geçti; parça 2 "Kalemi bana ver 2 kez söylendi" ile reddedildi.
Not: Kapı yalnız konuşmalı uyaranları ölçer; çocuğun tepkisi (gecikme, profil) henüz kapıda değil, sonda hat analiziyle.
