# video_analizi karşılaştırması — 20 Kasım 2026

## İncelenen sürümler ve yöntem

- GitHub `video_analizi`: `606a42f404d276ce248588660bc9d8c29d4c7166` (15 Kasım).
- Bu commit'in ebeveyni rapor dalındaki `9957f5f`. `entegrasyon` ile ortak ata `b8aa559`; bu dal mobil/backend entegrasyon dalından ayrılmış bir özellik dalı değildir.
- Karşılaştırma tabanı: `entegrasyon` / `0d4d2bf` ve henüz commit edilmemiş D01 katalog/oynatıcı geliştirmesi.
- `git ls-remote` ile iki uzak uç doğrulandı. Yerel fetch ayarı yalnız `mobile-app` dalını izlediğinden `entegrasyon` ve `video_analizi` uzak referansları açık refspec ile güncellendi. Ana çalışma dalı değiştirilmedi; mevcut değişikliklere dokunulmadı.
- Kaynak Python ağacı `C:\Projeler\Norogelisim\calisma\video_analizi_606a42f_review` içine inceleme kopyası olarak açıldı; yeni worktree, merge veya cherry-pick yapılmadı.
- Üç noktalı fark 49 dosya / yaklaşık 5.385 ek satırdır; rapor/PDF/belgeler ile bağımsız `Isme_Tepki_GitHub` uygulamasını içerir. Bunların tamamını sisteme almak gerekli değildir.

## Karşılaştırma

| Konu | Güncel entegrasyon | video_analizi | Karar |
| --- | --- | --- | --- |
| Mobil ve API | Flutter ekranları, Bearer, iş kimliği, upload/süre sınırı, iptal, sonuç doğrulaması | Bağımsız Python CLI; mobil/API adaptörü yok | Mevcut servis sınırı korunur |
| Baş pozu | MediaPipe/PnP/akış; isteğe bağlı Stride4 ONNX; ayrı 6D araştırma referansı | DirectMHP + isteğe bağlı 6DRepNet360, CPU/CUDA seçimi | Yeni ağırlıklar ve gerçek karşılaştırma olmadan motor değiştirilmez |
| Hareket ve EMA | `motion_candidates.py`, `rotation_processing.py`, aynı protokol parametreleri | Bu üç dosyanın kopyası | Satır sonları dışında birebir aynı; ikinci kopya alınmadı |
| Ses zamanı | Hazırlanmış yerel Whisper modeli, analizde indirme yok; eksik/belirsiz zaman null | İsteğe bağlı Whisper; model adıyla yükleme, CPU; indirme/cache davranışı farklı | Mevcut offline ve kaynak korumaları korunur |
| Konuşmacı | Çağrı zamanı var; otomatik konuşmacı/baş hedefi iddiası yok | Ses seviyesi ve ağız açıklığı korelasyonuyla aday kişi seçimi | Yeni sahne/yüz bilgisi ve gerçek doğrulama gerekiyor |
| Bakış hedefi | `algorithmicTarget=not_determined` | Gaze-LLE/Gazelle + DINOv2, elle seçilmiş yüz/gövde/oyuncak bölgeleri | Ayrı deney; hedef tahmini göz teması veya klinik sonuç değildir |
| Optik akış | Takip fallback'i ve ayrı durma/yerleşme araştırmaları | Kamera hareketi düzeltilmiş akış, baktı/durdu/geri döndü olayları | Farklı ölçüm ve parametreler; mevcut olaylarla eşdeğer sayılmaz |
| Gözlem penceresi | D01 kartının pilot penceresi 10 saniye | Örnek ayarda çağrı başlangıcından 4 saniye | Doğrudan protokol eşdeğerliği yok |
| Çıktı | `d01-fast-result-1.0`; hash'li detaylar; backend/Flutter sözleşmeleri | `schema_version=1`, calls/methods/head_pose/optical_flow, HTML/CSV/MP4 | Doğrudan mevcut API yanıtı yerine konulamaz |
| Değerlendirme | Manuel adaylar ve zaman ilişkileri var | Tam incelenmiş aralıklarda bire bir eşleştirme, kapsama/boşluk ve hata raporu | Yararlı parça seçici olarak entegre edildi |

## Seçici entegrasyon

1. `isme_tepki/karsilastir.py` → `research/d01/label_agreement.py`.
2. Kaynak modülün testleri → `research/d01/test_label_agreement.py`; import adı uyarlandı.
3. `research/d01/evaluate_recorded_run.py`: mevcut tamamlanmış fast CLI kayıtlarını bu değerlendirme katmanına bağlayan adaptör.
4. `research/d01/test_evaluate_recorded_run.py`: kayıt sözleşmesi, hash, zaman, eksik veri, yanlış video, yön belirsizliği ve üzerine yazmama kontrolleri.

Kaynak commit ve LF-normalize SHA256 bilgisi alınan modüllerin başındadır. Algoritmanın mühendislik varsayılanları değiştirilmedi: başlangıç eşleştirme sınırı 0,75 s; sınır toleransı ±0,20 s; en az %80 kapsama ve en fazla 0,25 s ölçüm boşluğu. Bunlar doğrulanmış klinik veya doğruluk eşikleri değildir; raporda açıkça mühendislik varsayılanı olarak işaretlenir.

Adaptör:

- Yalnız `completed` durumlu `d01-fast-result-1.0` kayıtlarını okur.
- `frames.jsonl`, `raw.json`, `ema_050.json` dosyalarının kayıtlı SHA256 değerlerini kontrol eder.
- Video hash'i, CFR24 zaman çizgisi, kare sayısı, aday kimlikleri ve zaman aralıklarını doğrular.
- Ham/EMA adaylarını değiştirmez; yeniden model veya dedektör çalıştırmaz; ağ erişimi veya paket/model indirmesi yapmaz.
- Baş pozundan hedef yönü çıkarmaz. Manuel yön etiketi olsa da mevcut pilotta yön tahmini yoksa sonuç belirsiz kalır.
- Manuel etiketleri ancak `reviewed=true`, inceleyen adı dolu ve aralık `complete=true` ise referans kabul eder. İncelenmemiş boş listeyi negatif ground truth yapmaz.
- Kaynak kayıt içine yazmayı ve mevcut çıktı klasörünü ezmeyi reddeder; kaynakların değişmediğini işlem sonunda tekrar kontrol eder.
- `comparison.json`, `errors.csv`, `report.html` ve gerekirse incelenmemiş `label_template.json` üretir.
- Renkler çocuğun gelişimi veya klinik riski değil, etiket/algoritma uyumu ve değerlendirme yeterliliğidir. Mobildeki klinik gösterge alanlarına bağlanmadı.

## Kullanım

Mevcut NumPy/SciPy içeren araştırma ortamıyla, depo kökünden:

```powershell
& C:\Projeler\Norogelisim\.venv_headpose\Scripts\python.exe -B research/d01/evaluate_recorded_run.py `
  --run C:\Projeler\Norogelisim\calisma\video2_three_configs_20261116_01\stride4_cuda_cuda_audio_1\analysis `
  --output C:\Projeler\Norogelisim\calisma\YENI_DEGERLENDIRME_KLASORU
```

İlk çıktının `label_template.json` dosyası tamamlanıp gerçekten incelendikten sonra, farklı ve yeni bir çıktı klasörüyle `--labels TAMAMLANMIS_ETIKET.json` verilir. Var olan çağrı kaydına yön etiketi bağlanacaksa `call_id=call_1` kullanılır. Kayıtta çağrı zamanı bilinmiyorsa çağrı uydurulmaz; yalnız hareket zamanları değerlendirilebilir. Önceki aday etiketleri otomatik olarak eksiksiz inceleme sayılmaz.

## Doğrulama

- Kaynak dal: ana araçta **49**, sahne/olay katmanında **11** kontrollü test geçti. Gerçek Gaze/DirectMHP/konuşmacı doğruluğu bu testlerden çıkarılamaz.
- Uyarlama: **25** test geçti; 16 kaynak değerlendirme testi ve 9 adaptör testi. Mevcut hareket/zaman kontrolleriyle birlikte **52** test geçti. Kontrol ortamı Python 3.11, NumPy 2.4.6, SciPy 1.17.1.
- Mevcut 16 Kasım Video2 CUDA koşusu üzerinde yalnız kayıt okuyan gerçek dosya denemesi yapıldı. Kaynak hash/kare/zaman bilgileri kabul edildi; kaynaklar değişmedi.
- İnsan tarafından tamamlanmış aralık etiketleri verilmediği için sonuç **sarı / inceleme gerekli** oldu. Doğruluk oranı, hedef doğruluğu veya yeni hızlanma sonucu üretilmedi.
- Gerçek dosya çıktısı: `C:\Projeler\Norogelisim\calisma\video_analizi_recorded_evaluation_20261120\report.html`.
- Loglar: `video_analizi_branch_tests_20261120.log`, `video_analizi_scene_tests_20261120.log`, `video_analizi_adaptation_tests_20261120.log` (`calisma` altında).
- CI dosyasına yalnız NumPy/SciPy ile çalışan değerlendirme/temel D01 kontrolleri eklendi. Uzak CI commit/push olmadığı için henüz çalışmadı.

## Tam görüntü hattı için kalanlar

1. DirectMHP ağırlığı, ihracı, kaynak sürümü ve cihaz çalışma ortamı hazırlanıp hash'lenmeli; yeni paketler mevcut çalışan CUDA/ONNX ortamına kontrolsüz kurulmamalı.
2. Gaze yükleyicisindeki çalışma sırasında model/kaynak indirme davranışı kaldırılıp yerel hazırlık adımına alınmalı.
3. Çocuk/yetişkin yüzü, arama bölgeleri ve hedef alanları mevcut mobil girişte bulunmuyor; kaynakları ve kimlik sürekliliği tanımlanmalı.
4. 4 saniyelik örnek pencere ile mevcut D01 protokolü arasındaki fark çözülmeli.
5. Yeni motor için backend iş/süre/iptal sınırları, sonuç adaptörü ve Flutter sözleşmesi hazırlanmalı; eski motor açıkça seçilebilir kalmalı.
6. İki mevcut videoda kaynakları sabit tutan CPU/GPU ve manuel etiket karşılaştırması yapılmalı. Bu çalışmada yeni model çıkarımı veya benchmark tekrarı yapılmadı.

Karar: Değerlendirme katmanı mevcut sisteme eklendi. Ayrı model/sahne/protokol gerektiren görüntü hattı otomatik olarak canlı sisteme alınmadı. Mevcut katalog, mobil oynatıcı ve üretim servisleri değişmedi; commit, push veya sunucu dağıtımı yapılmadı.
