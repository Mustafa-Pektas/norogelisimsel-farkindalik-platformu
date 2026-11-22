# Güncel durum — 21 Kasım 2026

## API / worker ara ilerleme düzeltmesi — 21 Kasım

- Kullanıcı fiziksel telefonda HTTPS → Windows worker işinin `d5bada11-4c3c-4c6e-b743-4b788ec58db6` için 52.441 sn'de göründüğünü, ara ilerlemenin görünmediğini bildirdi. Hedefli kod incelemesi: worker heartbeat yalnız kirayı yeniliyordu; API kendi diskindeki son state.json dosyasını okuyordu. Worker'ın aşama/kare bilgisi bağlantıda kayboluyor, panel de yalnız metin gösteriyordu.
- `backend/d01_worker.js` mevcut CLI state bilgisini isteğe bağlı heartbeat progress alanına aktarır; `d01_worker_transport.js` sahiplik doğrulamasıyla yalnız sınırlı aşama/kare alanlarını saklar ve kira bitince temizler; `d01_pilot_jobs.js` bunu mobil durum sorgusuna ekler. Eski worker/heartbeat/kayıtlar ve mevcut durum/sonuç sözleşmesi korunur. Genel waiting/queued aşaması var; sahte yüzde yok.
- `mobile_skeleton/lib/models/d01_pilot_result.dart` isteğe bağlı aşamayı kabul eder; `lib/widgets/d01_pilot_panel.dart` yükleme, worker bekleme, ses/model/görüntü/rapor aşaması ve geçen süreyi gösterir. Yalnız gerçek tracking kareleri için ölçülü oran; diğer durumlarda belirsiz gösterge. Tamamlanma/hata/iptalde kapanış ve takipten çıkış temizliği korundu.
- Hedefli kontroller: 34 backend + 49 mobil testi geçti; değişen iki mobil kaynak dosyasının statik analizi temiz. Ayrı API/worker süreçli gecikmeli gerçek HTTP fixture kabulünde queued → automatic_call → tracking 2/5 → completed gözlendi; geçersiz/eski progress ve kira sonrası sıfırlama kontrol edildi. Test dosyaları: `backend/test/{d01_worker.test.js,controlled_d01_runner.js,delayed_d01_runner.js}`, `mobile_skeleton/test/d01_pilot_panel_test.dart`. Loglar `outputs/d01_progress_{backend,mobile,analyze}_20261121.log`.
- Aktarım: sunucuya `backend/d01_pilot_jobs.js` + `d01_worker_transport.js`; Windows'a `backend/d01_worker.js` + `d01_pilot_jobs.js`; APK'ya iki mobil kaynak değişikliğiyle yeni derleme. Dağıtım arşivi kullanılacaksa mevcut build.py güncel kaynaklarla yeniden çalıştırılmalı. `docs/D01_WORKER.md` protokol notu güncellendi. Bu görevde canlı dosyalar, motor/eşikler değiştirilmedi; GPU/benchmark/commit/push yok.

## Bağımsız HTTPS API / worker dağıtım paketi — 21 Kasım

- Kaynak paket/komutlar: `deployment/d01-worker-trial/README.md`; arşiv `outputs/d01_worker_deploy_20261121/d01-worker-trial.tar.gz`, SHA256SUMS ve dosya manifesti aynı yerde. Hedef aday `https://31.77.69.171:18486` → `127.0.0.1:18086`; ayrı systemd API/TLS birimleri ve veri/ayar dizinleri. API worker modu, ayrı mobil/worker anahtarları, mevcut Windows GPU ayarları ve telefonun D01 adres alanı için komutlar hazır. Panel/preload/.env/model arşive dahil değil; mevcut servis yapılandırmalarına dokunulmaz.
- Güncel dış salt okuma: 443 sertifikası güvenilir Let's Encrypt YE1, IP SAN 31.77.69.171, bitiş 26 Kasım 2026 04:14:15 UTC; pilot GET 401, worker POST/health 404. HTTP panel metrics 200 ve pilot 401; genel HTTPS yönlendirmesi yok. Mevcut SSH anahtarı `Permission denied (publickey,password)` aldı; güncel iç servis/port/firewall ve sertifika dosya yolları doğrulanamadı. Gereken erişim: mertcan@31.77.69.171 için kabul edilen SSH kimliği/anahtar yolu ve hedefli sudo okuma yetkisi. Anahtar/parola loglanmadı.
- Yerelde 34 dosyalık arşivin modül yüklemesi, mobil/worker anahtar ayrımı, worker HTTPS zorunluluğu, panel/preload 404 ve shell/PowerShell sözdizimi kontrol edildi; log `outputs/d01_worker_deploy_20261121/check-package.log`. Caddy/systemd sunucu doğrulaması erişim sonrası install/preflight kapılarıdır; boş port ve sertifika/key/ömür kontrolü geçmeden başlatılmaz. Paket kurulmadı, sunucuda dosya/servis değişmedi; GPU/benchmark/commit/push yok.
- Geri alma yalnız iki deneme birimini durdurur/kaldırır ve yeni firewall kuralını geri çeker; veri/sırlar korunur. Sonraki fiziksel telefon kabulü: HTTPS health/auth → dışarı bağlanan Windows worker → Wi-Fi/mobil verili telefonda D01 adresi+mobil anahtar → tek Video2 işi → job/hash, CUDA görüntü/ses ve bilinmeyen çağrı zamanları kanıtı. Sertifika yenilemesi ve deneme TLS yeniden yüklemesi de dağıtım öncesinde doğrulanmalıdır.

## Gerçek CUDA API / worker bağlantı kabulü — 21 Kasım

- Ayrı süreçler: API `node backend/start_d01_api.js` (`PILOT_D01_EXECUTOR=worker`), worker `node backend/d01_worker.js`. `docs/D01_WORKER.md` ayarları, mevcut `.venv_full`/yerel modeller, Stride4 ve ses CUDA ayarları kullanıldı; loopback adresi ve anahtarsız ayar kaydı `outputs/d01_worker_real_20261121/configuration.json` içinde. Geçici mobil/worker anahtarları yalnız süreç ortamında tutuldu.
- Tek gerçek HTTP işi `d97cd4be-8596-47a8-8731-89973f92bece`: Video2 SHA256 `b6e12246983f8852f2cef4397b328ec9c0412294564a17212a4021a653eaf605` API/worker girdileri ve istemci sonucuyla eşleşti. API ve worker completed; analiz alanları eşit. Görüntü: 21 gerçek 6D çağrısı, ham profilden doğrulanmış 3.759 CUDA düğümü, 168/144 işlenen/geçerli kare. Ses: gerçek cuda/int8_float16; Deniz not_found, source=unknown, başlangıç/bitiş null; ses toplamı 9.867981 sn, transkripsiyon 3.371869 sn.
- Kanıt: `outputs/d01_worker_real_20261121/evidence.json`; API/worker/HTTP/poll logları ve ham işler aynı dizinde. İlk kabul betiğinin aşırı katı karşılaştırması API'ye özgü upload_s/child_process_s alanlarında durdu; mevcut kayıtlar üzerinden bu iki süreç zamanını ayırarak doğrulama geçti (`verification.log`, `profile_verification.log`), ikinci gerçek iş çalıştırılmadı. Motor/altyapı kodu düzeltmesi veya geniş test tekrarı gerekmedi. Eski GPU kanıtındaki genel cpuSteps/audio etiketi gerçek ses cihazı değildir; audio.runtime kaydı esas alındı.
- HTTPS dağıtımında kalan adım: sabit alan adı/sertifika ve loopback TLS proxy arkasındaki API'ye ayrı makinedeki worker ile bağlantı kabulü. Bu koşu geliştirme HTTP bağlantısıdır; Android/canlı sunucu/kurulum/benchmark/commit/push yok.

## İlk API / worker altyapısı — 21 Kasım

- API: `node backend/start_d01_api.js`; ayrı worker: `node backend/d01_worker.js`. Ortam ayarları `docs/D01_WORKER.md` içinde. API'de `PILOT_D01_EXECUTOR=worker`, mutlak iş deposu ve ayrı mobil/worker anahtarları; worker'da API URL, kimlik, mutlak çalışma dizini ve mevcut Python/model yolları gerekir. `local` seçimi mevcut yerel yürütmeyi korur.
- Gerçek loopback HTTP üzerinden iki ayrı süreç doğrulandı: yükleme → worker claim/input/SHA256 → mevcut geçerli backend fixture'ıyla rapor → istemcinin API 1.2 sonucu sorgulaması. Tek aktif iş, dosya deposu ve mevcut CLI/sonuç doğrulaması kullanıldı; kuyruk/veritabanı eklenmedi.
- Süreli deneme/heartbeat, çift claim, kira bitişi/yeniden sahiplenme, eski sonuç 409, iptal, timeout, hata raporu ve bozuk artifact hash reddi geçti. Tam backend kontrolleri 171/171 (`outputs/d01_worker_all_backend.log`); son kapanış düzenlemesinden sonra iki süreçli kabul tekrar geçti (`outputs/d01_worker_final.log`).
- Canlı bağlantıda kalan adım: sabit HTTPS/TLS proxy ve ayrı makinedeki worker üzerinden gerçek GPU bağlantı kabulü. Geliştirme dışında HTTPS zorunlu; API loopback TLS proxy arkasında. GPU/Android/benchmark/canlı sunucu değişikliği yapılmadı. Yerel değişiklikler korundu; stage/commit/push yok.

## D01 yerel ses CUDA bağlantısı — 21 Kasım

- Yerel başlatıcı artık `PILOT_D01_AUDIO_DEVICE=cuda` varsayılanını backend → `--audio-device` → `detect_call` yoluyla aktarır: `int8_float16`, 4 CPU thread, yalnız yerel model. 16 Kasım `video2_three_configs_20261116_01/audio_cuda_probe.py` kaydındaki `onnxruntime.preload_dlls(directory='')` ses modeli yüklenmeden çağrılır. Python: `C:\Projeler\Norogelisim\calisma\video2_stride4_cpu_cuda_20261115_01\.venv_full\Scripts\python.exe`; model: `C:\Projeler\Norogelisim\calisma\models\d01_faster_whisper_small`.
- Açık CPU seçimi: PowerShell'de başlatmadan önce `$env:PILOT_D01_AUDIO_DEVICE='cpu'` (int8 isteği; gerçek tür ayrıca kaydedilir). CUDA hatası `audio_cuda_failed` ve yerel traceback ile bildirilir; otomatik CPU dönüşü yok, çağrı zamanı bilinmiyor kalır. Backend ve mobil sonuç modeli `cuda/int8_float16` çiftini kabul eder; ekran/görüntü motoru değiştirilmedi.
- Tek gerçek Video2 ses çıkarımı: **cuda / int8_float16**, toplam ses adımı **11.757410 sn**, model yükleme **3.659203 sn**, transkripsiyon **7.033495 sn**; Deniz **not_found**, 0 eşleşme, başlangıç/bitiş null, source=unknown. İkinci çıkarım/benchmark/Android kabulü yapılmadı; paket/model indirilmedi.
- İlgili kontroller: **33 backend**, **14 Python ses/orkestrasyon**, **7 mobil sonuç modeli** testi geçti; Node başlatıcı sözdizimi ve diff kontrolü geçti. Tam loglar ve gerçek çıkarım JSON'u depo içindeki `outputs/d01_audio_cuda_20261121/{backend,python,mobile_model,inference}.log`, `inference.json` ve yeniden üretim betiği `verify_audio.py` altında (git tarafından yok sayılır). Önceki yerel değişiklikler korundu; stage/commit/push yok.

## D01 ses + CUDA görüntü — 21 Kasım

- Geliştirme komutu aynı: `.\UYGULAMAYI_BASLAT.ps1 -D01Gpu -DeviceId emulator-5554` (çalışan emülatör). Komut ayrıca çalıştırılıp backend + normal debug APK açılışı doğrulandı (`audio_command_startup_20261121.log`); bu başlatma kontrolünde ek analiz yapılmadı. Normal **Video Analizi → D01 → Video seç → Hedef yüzü belirt → Hedef isim → Başlat** yolu kullanılır. Tek işte yerel faster-whisper small ve CUDA Stride4 çalışır. Başlatıcı artık mevcut `calisma/models/d01_faster_whisper_small` modelini varsayılan açar; modelin üç dosyası 16 Kasım SHA kayıtlarıyla eşleşti. Kurulum/indirme yok.
- D01 formundaki düzenlenebilir hedef kelime `targetName` → backend → `--target-name` → mevcut tam kelime eşleme koduna taşınır; eski isteklerin varsayılanı Deniz. Ses CPU/int8 isteğiyle, gerçekte **cpu / int8_float32** çalıştı. Cihaz ve gerçek hesaplama türü sonuçta/kayıtta gösterilir. Ses/model hatasında zaman bilinmiyor kalır ve görüntü sonucu korunur; eşikler ve zamansal protokol değiştirilmedi.
- Gerçek Android kabulünde tek Video2 kullanıldı: otomatik iş `9c106ed5-5bf2-4c08-8150-c115cd3ac5f0` için Deniz `not_found`, `source=unknown`, iki zaman ve aday farkları null. İstenen manuel yedek yolunu doğrulamak için aynı videoyla ikinci iş `35ebb192-314b-49cb-a948-56960cad7c7d`: `source=manual_user_input`, 0.400–1.100 sn; ilk raw aday 1.500 sn, farklar 1.100 / 0.400 sn. Bunlar kullanıcı aday işaretleridir; otomatik “isme tepki verdi” sınıfı üretilmez. Her iki işte 21 gerçek 6D çağrısı / 3.759 CUDA düğümü ve 168/144 işlenen/geçerli kare; benchmark karşılaştırması yapılmadı.
- Kontroller: 32 backend, 44 mobil, 6 ses + 7 model yüklemeyen orkestrasyon testi geçti; mobil statik analiz temiz. Gerçek galeri, ses cihazı, otomatik bilinmeyen zaman ve manuel kaynak ekranı `integration_test/d01_audio_flow_test.dart` ile geçti. Kanıtlar `C:\Projeler\Norogelisim\calisma\audio_{backend,mobile,python,pipeline,analyze,android,launcher}_20261121.log`, `audio_model_identity_20261121.json`, `audio_acceptance_evidence_20261121.json`; ham işler `outputs/d01_headpose_6drepnet360/emulator_api_20261121T092939686Z_71a03e78dcd70a07/jobs/` altında. ASR bu videoda çağrıyı bulamadı; manuel yol çalışıyor.

## Dağıtım hedefi ve sonraki en küçük altyapı teslimi

- **Kablosuz fiziksel telefon → sabit HTTPS D01 API → ayrı GPU worker**. Worker bugün Windows RTX 4050, ileride uzak GPU olacak; telefon GPU makinesinin adresini bilmeyecek. `10.0.2.2:8000` yalnız yerel emülatör geliştirme/kabul yoludur. Fiziksel telefonun sabit HTTPS üzerinden kabulü bu tur yapılmadı.
- Yeniden kullanılabilir parçalar: `HttpD01PilotApi` POST/poll/result/DELETE sözleşmesi; backend auth/yükleme sınırları, UUID + video SHA, kalıcı iş durumları, tek aktif iş/429 sınırı; `fast_cli.py`, ses ve CUDA izleri; `d01_fast_result.js` sonuç/zaman/fark doğrulaması. `createPilotJobs(...,{runner})` bugünkü süreç çalıştırma enjeksiyon noktasıdır; `launch/interrupt` ChildProcess ve yerel dosya sistemine bağlıdır.
- En küçük sonraki değişiklik: `launch/interrupt` arkasında yerel ve uzak yürütücü adaptörü oluştur; Python/model yol ve dosya kontrollerini worker'a taşı. API aynı jobId/videoHash ve isim/hedef/manuel zamanları worker'a iletsin; durum, doğrulanabilir sonuç/artifact hashleri ve açık iptal/timeout onayını alsın. Telefonun endpoint ve sonuç sözleşmesi korunur; mevcut tek iş sınırıyla başlanır. Bu tur yeni kuyruk, worker servisi veya canlı dağıtım yapılmadı; HTTPS API–worker bağlantısı ayrı teslimdir.

## Yerel Windows CUDA D01 mobil bağlantısı — 21 Kasım

- Başlatma: çalışan Android emülatörüyle `.\UYGULAMAYI_BASLAT.ps1 -D01Gpu -DeviceId emulator-5554`. İstenen yerel oturum anahtarını pilot ekranına da girin. Başlatıcı mevcut loopback backend'i ve Flutter uygulamasını açar; debug uygulamasında pilot adresi `http://10.0.2.2:8000`. Node `--mobile` yolu ayrıca normal APK'yı derleyip uygulamayı açarak sınandı (`gpu_launcher_20261121.log`); yeni analiz başlatılmadı. Mevcut debug HTTP izni yeterli; release ağı değiştirilmedi. Önceki incelemedeki loopback için relay gerektiği ifadesi düzeltildi: emülatör bu adresten host loopback'e ulaştı.
- Mobil giriş: **Video Analizi → D01 · İsme tepki için baş hareketi analizi → Video seç → Galeri → Hedef yüzü belirt → ilk karede çocuk yüzü → Başlat**. `D01PilotApi` yükleme/poll/sonuç yolları ve `D01PilotResult`/`D01PilotPanel` kullanılır; genel davranış/klinik sonuç dönüşümü yapılmaz. Sonuçta CUDA 6D çağrı ve düğüm sayıları gösterilir.
- Ortam: mevcut `calisma/video2_stride4_cpu_cuda_20261115_01/.venv_full/Scripts/python.exe`; repo `headpose_benchmark` Stride4 kaynakları, stride=4, ONNX `outputs/d01_headpose_method_compare/onnx_cpu_13_20261108T161714/sixdrepnet360.onnx`. Yerel başlatıcı `PILOT_D01_REQUIRE_CUDA=true` aktarır; CUDA yoksa/gerçek CUDA düğümü veya 6D çağrısı yoksa GPU kabulü başarısız olur; sessiz CPU dönüşü yok.
- Gerçek kabul: Video2 (`20261024200833.mp4`, SHA b6e122…f605), hedef [0.3,0.46], 168 kare/144 geçerli poz. İş `6c301323-24f3-4720-8b5e-bc062afc8f7e`: **21 gerçek 6D çağrısı, 3.759 CUDA düğümü (1.113 Conv dahil)**; mobil sonuç ekranı ve CUDA kanıt alanı geçti. İlk koşuda sonuç yayımlanmadan ikinci kapatma hatası bulundu/düzeltildi; yalnız bu nedenle aynı videolu kabul tekrarlandı. Benchmark serisi tekrarlanmadı.
- CPU'da: video çözümleme, MediaPipe yüz takibi, PnP, optik akış ve hareket adayları. Bu kabulde ses modeli etkin değildi: çağrı zamanı `unknown/unavailable`; tepki veya klinik sınıf çıkarılmadı. Görüntü CUDA bağlantısında engel kalmadı; otomatik çağrı zamanı bu koşuyla doğrulanmadı.
- Kontroller: 31 backend pilot testi, 63 mobil test, 14 mevcut Stride4 + 2 CUDA kanıt testi geçti; mobil analiz temiz. Başlatıcı PowerShell ayrıştırması ve Node sözdizimi kontrol edildi. Ayrıntılar `C:\Projeler\Norogelisim\calisma\gpu_{backend_tests,mobile_tests,python_tests,evidence_tests,analyze,android_final}_20261121.log`; özet/ham profil bağlantısı `gpu_acceptance_evidence_20261121.json`. Başarılı iş ve ham profil `outputs/d01_headpose_6drepnet360/emulator_api_20261121T090824499Z_6c7be757adc7fe6a/jobs/6c301323-24f3-4720-8b5e-bc062afc8f7e/` altında korunur. Dağıtım/kurulum/commit/push yok.

## Eksik klipten yeniden kullanılabilir videoya — 21 Kasım

- Giriş: **Simülasyon ve Eğitim → Sunucudan senaryo üret → sonuca devam et → Graf oluştur → Klip ve prompt planı hazırla → Klip planını incele**. Eksik klibe dokununca `productionPrompt` ve ayrı `voiceoverInstructions` görülebilir/kopyalanabilir; video yalnız klibe veya kategori onayıyla kataloğa eklenebilir.
- `ScenarioWorkspaceDraft` / `SavedClipWorkspace`, `ScenarioGraphImportScreen` ve `ScenarioDraftStore`: graf, plan, kaynak istek ve kimlikler birlikte saklanır; üretilen plan otomatik kaydedilir. Eski taslaklar desteklenir; yeniden açılış üretim yapmaz. Başarısız kayıtta plan açılmaz; aynı plan tekrar kaydedilebilir. Kayıt sürerken plan üretimi, üretim sürerken elle kayıt/silme engellenir.
- `reusable_video.dart`, `ClipVideoStore`, `CatalogVideoMatchingService`: yazılabilir belge dizininde video ve onaylı kategori aynı indeks işlemiyle yayımlanır. Katalog sahipliği klip kaldırılınca korunur. Eşleme D01/0.2 kategori + dal içindeki sıra/sayı sözleşmesini kullanır; plan/klip adı kategori yerine geçmez. Mevcut eşlemeler önce gelir, ardından son kullanıcı onayı, sonra paket kataloğu. Eksik/değişmiş dosya açık hata verir.
- `ClipProductionPlanScreen`: doğrudan eksik klip erişimi, iki ayrı kopyalama eylemi ve uyumsuz kategoride kapalı onay. `main.dart`, `HomeScreen`, `SyntheticVideoStudioScreen`: normal girişten kontrollü kabul sağlayıcısı/dosya seçici aktarımı; varsayılan uygulama gerçek seçiciyi kullanır.
- Regresyonlar: `reusable_video_flow_test.dart`, `reusable_video_screen_test.dart`, `scenario_single_flow_test.dart`; mevcut plan/video test depoları yeni kayıt sınırına uyarlandı. **431 Flutter testi**, **10 dosya deposu kontrolü** geçti; `flutter analyze --no-pub` temiz. Backend/CI/GPU kontrolleri bu teslimde genişletilmedi.
- Android Pixel_6/API37: normal giriş, iki promptun panoya kopyalanması, gerçek Android galerisinden mevcut test videosunun seçilmesi, SHA256 doğrulaması ve kategori kaydı geçti. Uygulama süreci kapatılıp yeni koşuda aynı planın beş eşlemesi bulundu; farklı planId/scenarioId ile üretilen uyumlu planda kullanıcı videosu otomatik seçildi ve tipik dal üç gerçek native video ile sonuna ulaştı. Üretim sağlayıcısı kontrollü; yeni video üretilmedi. İki süreçli testte `--no-uninstall` zorunlu; koşucunun varsayılan temizliği uygulama verisini siler.
- Normal `lib/main.dart` debug APK'sı ayrıca derlenip `adb install -r` ile kuruldu. Ana panel → Simülasyon ve Eğitim → **Dallı senaryo → graf → klip planı** → **Klip planını incele** yolu kayıtlı planı açtı; iki planın beşer video dosyası ve bir kullanıcı katalog kaydı yerinde. Emülatör normal uygulamanın plan ekranında bırakıldı.
- Kanıtlar: `C:\Projeler\Norogelisim\calisma\reuse_flutter_final_20261121.log`, `reuse_store_checks_20261121.log`, `reuse_analyze_final_20261121.log`, `reuse_android_native_20261121.log`, `reuse_android_resume_20261121.log`, `reuse_normal_entry_20261121.log` / `.xml` / `.png`; Android kabul testi `mobile_skeleton/integration_test/reusable_video_flow_test.dart`. Mevcut yerel değişiklikler korundu; stage/commit/push/canlı dağıtım yok.

## 20 Kasım kapanışı ve çalışma anlaşması

- Kullanıcı bu çalışmayı kapattı. Dal incelemesinin kod/CI değişikliğine genişlemesi sonraki görevlerde tekrarlanmayacak; istenen teslim esas alınacak. Beş maddelik anlaşma `AGENTS.md` dosyasına eklendi.
- Son dal inceleme turunda eklenen dosyalar: `research/d01/label_agreement.py`, `evaluate_recorded_run.py`, `test_label_agreement.py`, `test_evaluate_recorded_run.py` ve `docs/VIDEO_ANALIZI_KARSILASTIRMA.md`. `.github/workflows/checks.yml` dosyasına Python değerlendirme işi eklendi; bu durum kaydı güncellendi. Önceki D01 uygulama değişiklikleri korunuyor; bu turda mobil/backend kodu değiştirilmedi.
- Çalıştırılan doğrulamalar: kaynak dalda 49 ana araç + 11 sahne/olay testi; uyarlama ve mevcut hareket/zaman kontrollerinde 52 test geçti. Önceden kaydedilmiş Video2 koşusundan çevrimdışı rapor üretildi ve kaynak hash'lerinin değişmediği doğrulandı. Yeni model çıkarımı, GPU benchmark'ı veya uzak CI koşusu yapılmadı.
- Bu kapanışta yalnız `AGENTS.md` ve bu belge düzenlendi; belge değişiklikleri için testler tekrarlanmadı. Kod geri alma, stage, commit, push veya canlı dağıtım yapılmadı. Kalan işler yeni görev kapsamıyla ele alınacak.

## Ekip ve çalışma noktası

- Üç kişilik ekip; ortak geliştirme dalı `entegrasyon`, rapor dalı `main`.
- Ana kopya: `C:\Projeler\Norogelisim\mobil_rag_223bc7d`. Taban: `0d4d2bf`.
- 20 Kasım `git fetch origin entegrasyon` sonrası yerel/uzak farkı 0/0 idi.
- Kullanıcı talimatı: commit en son birlikte yapılacak. Stage, commit, push veya canlı dağıtım yapılmadı.
- Önceden bulunan izlenmeyen `Norogelisim_Yeni_Sohbet_Devri.md` korunur. Tarihsel kayıtlarla bugünkü doğrulama karıştırılmaz.

## Teslim: kayıtlı D01 videolarıyla senaryo oynatma

Normal giriş: Ana panel → **Simülasyon ve Eğitim** → **Kayıtlı videolarla D01 senaryosu** → **Senaryoyu oynat**.

- `CatalogScenarioService`, mevcut kaynak örneğin anlatısını `ScenarioInput` ve `ScenarioGraphConverter` üzerinden yeni graf ve klip planına taşır.
- `assets/videos/catalog.json`: mevcut yedi D01 videosunun kategori/sırası, kaynak graf/planı ve SHA256 değerleri.
- Ekip onayı (20 Kasım): anneye yönelme → tipik; oyuna devam → atipik. Başka yöne dönme ayrı kategori. Bu eşleme model veya klinik analiz sonucu değildir.
- `CatalogVideoMatchingService` ortak başlangıç ve kategoriyle tanınan doğrusal devam yollarını eşler. Aynı girdi aynı videoları seçer; dosya adından veya serbest anlatıdan sınıf/yaş çıkarmaz.
- Kayıtlı senaryo seçilince yedi klip mevcut `ClipVideoStore` deposuna otomatik kaydedilir. Yeniden açılışta aynı plan kimliği kullanılır; elle seçilmiş eşlemeler korunur.
- Normal sunucu üretimi → editör → graf → klip planı yolundaki **Kayıtlı videoları otomatik eşle** eylemi aynı servisi kullanır.
- Eksik kategori, desteklenmeyen klip sayısı, bozuk/eksik asset ve kayıp yerel dosya açık gösterilir. Video tekrarıyla doldurma ve mevcut kaydı sessizce değiştirme yapılmaz.
- `GraphPlaybackController` gerçek video bitişiyle ilerler; dalı kullanıcı seçer.
- Katalog planı kayıtlı video oynatma planıdır; D01 üretim/gözlem zamanlamasının tamamlandığını iddia etmez. Yaş, ortam, video içeriği ve süreklilik ayrıca incelenmelidir.
- Katalog video/sırası değişirse `catalogId` sürümünü de değiştir; eski plan eşlemeleri yeni içerik olarak devralınmamalı.

## Son çalışma: video_analizi dalıyla karşılaştırma ve seçici entegrasyon

- GitHub `video_analizi` ucu `606a42f`; ebeveyni rapor dalındaki `9957f5f`, entegrasyonla ortak atası `b8aa559`.
- Mevcut çalışma dalı ve commit edilmemiş mobil/katalog değişiklikleri korundu. Merge/cherry-pick, stage, commit, push veya dağıtım yapılmadı.
- Kaynak dalda 49 ana araç ve 11 sahne/olay testi geçti. Bunlar gerçek model doğruluğu veya GPU hızlanma kanıtı değildir.
- Ortak hareket/EMA/parametre dosyaları satır sonları dışında aynı; kopyaları alınmadı.
- Manuel etiket karşılaştırması `research/d01/label_agreement.py` olarak kaynak commit/hash bilgisiyle alındı; mevcut tamamlanmış fast kayıtlar için `evaluate_recorded_run.py` adaptörü eklendi.
- Yeni/uyarlanan 25 değerlendirme testi; mevcut hareket ve zaman testleriyle birlikte 52 test geçti. NumPy/SciPy dışında yeni model bağımlılığı yok; paket kurulmadı.
- 16 Kasım Video2 CUDA koşusunun kaydı üzerinde model çalıştırmadan rapor üretildi. İnsan incelemesi olmadığı için sarı / inceleme gerekli döndü; kaynak dosyalar değişmedi, doğruluk oranı üretilmedi.
- `C:\Projeler\Norogelisim\calisma\video_analizi_recorded_evaluation_20261120\report.html` gerçek kayıt raporudur. Test kanıtı: aynı üst klasörde `video_analizi_branch_tests_20261120.log`, `video_analizi_scene_tests_20261120.log`, `video_analizi_regression_tests_20261120.log`.
- DirectMHP/Gaze/konuşmacı görüntü hattı farklı şema, model hazırlığı ve sahne bölgeleri gerektiriyor; mevcut backend/Flutter motoru değiştirilmedi. Örnek 4 saniyelik pencere mevcut D01 10 saniyelik protokolle eşdeğer değil.
- Ayrıntılı karar, karşılaştırma ve kullanım: [VIDEO_ANALIZI_KARSILASTIRMA.md](VIDEO_ANALIZI_KARSILASTIRMA.md).

## Çalıştırma ve doğrulama

Depo kökünden tek komut:

```powershell
.\UYGULAMAYI_BASLAT.ps1
```

Mevcut Android cihaz seçilir; yoksa kayıtlı emülatör açılır. Birden fazla cihazda `-DeviceId emulator-5554` gibi açık seçim gerekir. Eski BAT girişleri aynı başlatıcıyı kullanır; süreç kapatma veya emülatör kilidi silme yapmaz.

Yeni kurulumda testlerden önce `mobile_skeleton` içinde `flutter pub get`, backend içinde `npm ci` çalıştırılır.

```powershell
cd mobile_skeleton
flutter analyze --no-pub
flutter test --no-pub
flutter test --no-pub integration_test/catalog_scenario_flow_test.dart -d emulator-5554
```

```powershell
cd backend
npm test
```

20 Kasım sonuçları:

- Backend: **167 test geçti**. Docker COPY dosya düzeninden geçici paket oluşturup sunucunun yüklenmesini doğrulayan regresyon testi dahil. Gerçek Docker imajı oluşturulmadı.
- Araştırma girişlerinin 16 model yüklemeyen Python kontrolü de geçti; önceki iki dosya izni engeli yeni izinlerle ortadan kalktı. Kanıt: `python_review_final_20261120.log`.
- Mobil: **423 test geçti**; statik analizde sorun yok. Kalıcı kayıt, yeniden açılış, yanlış dal, eksik dosya, SHA256, iptal ve elle eşlemeyi koruma kontrol edildi.
- Normal üretim → kaydet → graf → klip planı → eşleme → dal bitişi, kontrollü HTTP sağlayıcı sınırıyla test edildi. Yeni ücretli sağlayıcı çağrısı yapılmadı.
- Pixel_6 Android emülatörü (Android 17/API37): normal ana panelden kayıtlı senaryo seçimi, yedi dosyanın kalıcı eşlenmesi, iki dalın gerçek native videolarıyla tamamlanması ve tekrar açılışta yedi kaydın korunması geçti.
- Üçüncü dal kontrollü oynatıcıyla geçti. Fiziksel telefon/iOS ve gerçek sağlayıcıdan yeni senaryo üretimi bu teslimde sınanmadı.
- Normal `lib/main.dart` debug APK'sı da derlenip emülatöre kuruldu. Tek komut başlatıcısı mevcut Android cihazla sınandı; kayıtlı emülatör listesi Pixel_6 olarak çözümlendi.
- `.github/workflows/checks.yml`: entegrasyon PR/push için Node testleri, Flutter analizi ve widget testleri hazır; uzak CI henüz çalıştırılmadı.
- Kanıtlar depo dışındaki `C:\Projeler\Norogelisim\calisma` içinde: `backend_tests_after_20261120.log`, `catalog_tests_20261120.log`, `catalog_analyze_20261120.log`, `catalog_android_integration_final_20261120.log`, `flutter_tests_final_20261120.log`.

## Sunucu: 20 Kasım canlı SSH denetimi

Salt okuma denetimi tamamlandı; servis/dosya değişikliği yok. Şifre/anahtar bu belgede tutulmaz.

| Giriş | Gerçek hedef / durum |
| --- | --- |
| HTTP 80 | `/opt/norogelisim/app/backend`, `norogelisim.service`, root, development, `63462e4` |
| HTTPS 443 | Yalnız `/api/pilot-d01/jobs` ve alt yolları → `127.0.0.1:18081` |
| Pilot 18081 | mertcan kullanıcı systemd servisi `norogelisim-d01.service`, `/home/mertcan/d01_candidate_13d9db5_TKnC1Q/app`, deployment, `06af886` |
| HTTPS 18443 | Eski oturum süreci; sertifikası süresi dolmuş; hedef 18082 dinlemiyor, pilot GET 502 |
| `/__panel/metrics` | HTTP 80'den dışarıdan kimlik doğrulamasız 200; `panel/preload.js` Express öncesinde ekliyor |

- Ana backend: eşzamanlı 1, kuyruk 8. Ana HTTPS sertifikası yenilenmişti; 26 Kasım'a kadar geçerliydi.
- Disk yaklaşık %24 dolu, 42 GB boş; RAM/CPU sıkışıklığı yoktu. GPU listesinde yalnız VMware SVGA var; GPU erişimi doğrulanmıyor.
- Pilot Python/Whisper/yüz modeli bağımlılıkları eski deney klasörlerinde; bu klasörler topluca silinemez.
- Kaynak dışı 6DRepNet360 ağacında üç değişmiş dosya var; sıfırlanmadı.
- Ana sunucu commit'i ile `0d4d2bf` arasındaki fark yalnız stres raporu Python dosyasındaydı. Bu teslimin değişiklikleri sunucuda değildir.
- Ayrıntılar: `C:\Projeler\Norogelisim\calisma\sunucu_canli_dogrulama_20261120.json`.

## Kalan işler

1. Panel erişimini koruma ve ana backend'i HTTPS'te doğru endpoint'lerle sunma: ekip erişimi ve geri dönüş planıyla ayrı canlı geçiş.
2. Normal Video Analizi eski `/api/analyze-video` yolunu kullanıyor; deployment'ta kapalı. Genel analiz servisi ile D01 pilot sınırı netleştirilmeli.
3. Varsayılan senaryo adresi hâlâ HTTP. Anahtarın şifresiz taşınması riski ve endpoint uyumu birlikte giderilmeli; mevcut 443 senaryo üretim API'sini sunmuyor.
4. Katalog ilk kapsamda D01/0.2 ve tek karar noktasından doğrusal devamlarla sınırlı. D02/D03 vb. ve çok aşamalı senaryolar için kaynaklı kategoriler eklenmeli. Fazla/eksik klip sayısı doldurulmaz.
5. Çoklu davranışta bütün ikili yolların çoğaltılması (10 davranış → 1024 sonuç) ayrı mimari iş.
6. Stüdyo hâlâ büyük; yeni eşleme ayrı model/servislerde tutuldu. Eski üretim yollarının ayrılması sonraki iş.
7. GPU yönü kabul edilmiş proje kararı. Önceki Windows CUDA ölçümleri korunur; yeni kurulum, benchmark veya kiralama yapılmadı.

- 21 Kasim: D01 icin 150 sn tek dal video uretim plani docs/D01_150SN_URETIM_PLANI.md dosyasina kaydedildi; 3 katalog adayi 22 sn dosya suresiyle olculdu, 16 yeni klip hedefi var. Icerik surekliligi insan incelemesi bekliyor.

## Normal uygulama senaryo üretimi 150 sn denemesi — 21 Kasım

- Normal akışta Simülasyon ve Eğitim → Senaryo hazırlama ekranından D01 / 24–36 ay / 150 sn hedefi ile tek uçtan uca deneme yapıldı. Senaryo sağlayıcı çıktısı geldi ve uygulama grafı 5 sahne / 4 bağlantı / 2 ayrı dal olarak gösterdi. Tipik Yönelme yolu seçildi; dallar birleştirilmedi.
- Klip planı isteği Gemini HTTP 503 geçici yoğunluk hatası verdi. Plan, promptlar ve seçilen yolun toplam klip süresi oluşmadı; ikinci deneme yapılmadı. Kanıtlar outputs/scenario_150_generation_20261121/ altındadır. Uygulamada mevcut senaryo+graf taslağı kaydedildi; klip planı kaydedilemedi.
- Hedef 150 sn seçeneği eklendi; backend tüm graf yolları için üretim hedefi denetimi ve promptta farklı anlamlı olay/tekrarlı doldurmama talimatı aldı. Yeni plan isteği önceki taslaktan kalmış ham plan cevabını temizler. backend_path_target_check.log (1/1), mobile_flow_check.log (7/7), clip_plan_flow_check.log (18/18), ilgili Flutter analizleri temiz; ilk backend tam kontrol 172/172 geçti.


## Klip plan? kurtarma ve a??k s?re aral??? ? 21 Kas?m

- ?nceki yeniden denemede 135 sn yol toplam? hedef tolerans?ndan reddedildi; hangi dal oldu?u kan?tlanmad?. Yanl?? koordinatla ikinci istek ba?lat?lm?? ve 503 d?nm??t?. Bu incelemede yeni sa?lay?c? ?a?r?s?/t?klama yap?lmad?. Tam plan JSON?u kan?t dosyalar?nda/API loglar?nda/cihaz tasla??nda bulunamad?; klip say?s?, Tipik Y?nelme toplam? ve i?erik/prompt s?reklili?i do?rulanamaz. Ger?ek plan kayd?/yeniden a?ma kabul? bekliyor; senaryo korunuyor. Kan?t: outputs/scenario_150_generation_20261121/recovery_review.json.
- ?retim iste?ine iste?e ba?l? acceptedDurationRangeS: {min:120,max:180} deste?i eklendi; 150 tercih hedefi kal?r. A??k aral?k yoksa mevcut hedef tolerans? korunur. Mobil model serile?tirme/geri okuma ve backend istek/prompt/yol denetimi g?ncellendi; ?zg?n istek geriye d?n?k de?i?tirilmedi. ?lgili backend 20/20, mobil do?rulama+kal?c?l?k 32/32 ge?ti; loglar ayn? kan?t dizinindeki range_* dosyalar?nda.

## Existing scenario single plan acceptance - 21 November

- Same saved scenario generated-1795276947060433-1 was opened through the normal app using widget keys (no coordinate clicks). Weekly range checkbox explicitly selects targetDurationS=150 and acceptedDurationRangeS={min:120,max:180}; absent selection preserves existing requests. The range control is offered for extended requests; legacy graph/request contracts remain unchanged.
- One real clip-plan request returned Gemini HTTP 503. No automatic retry or scenario generation occurred. Device result confirms sameScenario=true, planSaved=false, providerCallsRequested=1. No clip count, selected path duration, content/prompt review or saved-plan reopen acceptance is available.
- Optional SCENARIO_PLAN_EVIDENCE_DIR archives input plus exact provider raw plan before validation, including rejected plans. Controlled backend archival/validation checks: 21/21. Provider returned no plan on this attempt. Evidence: outputs/scenario_150_generation_20261121/{final_device_result.json,final_device_acceptance.log,final_api.stderr.log,archive_backend_check.log,final_range_ui_check.log,final_scope_diff.txt}.
- Scope diff reviewed: this task changes only plan range selection, raw response archive, focused checks and this record. Pre-existing server worker installation and workspace persistence edits remain; RAG sources/retrieval, provider/model choice, comparison flow and GPU/worker configuration were not changed by this task. Local API stopped after acceptance.
- Final focused mobile validation/persistence checks: 33/33 passed; backend archive checks 21/21; static analysis clean. Scope diff includes pre-existing worker/workspace changes, preserved as requested; no unexpected task changes found.

## Supplied 31-second plan review - 21 November

- Read-only code/evidence review for plan generated-1795280688883792-2, scenario generated-1795280656948103-1. Exact request and graph for these IDs were not found locally; emulator holds a different scenario. Request range transmission cannot be proven from plan JSON alone. Every apparent full path totals 31s (8+10+5+5+3). Current backend would reject this with target=150 or explicit 120-180 range; mobile only checks maximum clip duration, not full-path target. Studio duration goals default off; range checkbox is separate in workspace and defaults off.
- ageGroup metadata matching does not validate ages in prose. Selected 12_18 conflicts with generated 30-36 text. Source cards contain pilot 30-36 scope; conflation by provider is plausible, not proven without original request/graph. Production prompt text is only checked for nonempty content, copied unchanged; motion/state preservation is instructed but not semantically validated.
- D01 callEndS=2 in 4s clip leaves 2s plus 6s continuation = 8s before D02, not claimed 10s. Backend/mobile currently sum all later clips through ending (21s), including D02/D03 stimuli, so numeric check can pass. Minimum proposed corrections: explicit visible range transfer with mobile path check; reject prose age conflicts; assemble copyable visual prompt from action+initial/final+continuity with separate audio; stop D01 observation at next task/stimulus. No provider calls, tests, RAG edits or implementation changes performed.

## Production validation fixes - 21 November

- Workspace now displays outgoing age, preferred duration and effective acceptance bounds next to plan generation. Existing saved request settings are retained. Mobile HTTP, workspace and saved-plan validation calculate each complete graph path separately with the same target/range/tolerance rules as backend; no target means no forced 120-180 range.
- Backend and mobile reject explicit conflicting month/year ages in continuity, visual suggestions and clip action/state/prompt fields. Card pilot scope is explicitly separated from character age in generation instructions; sources/retrieval remain unchanged. This is a lexical consistency check, not full semantic age assessment.
- Display/copy/export visual prompt now combines shared continuity, visual suggestions, clip duration, initial state, action, final state and original visual prompt. Voiceover content remains separately copied; original plan text is not rewritten.
- D01 observation stops before the next task inferred from scene behavior metadata, or at optional clip-local extraStimulusStartS. D02/D03 time is excluded. Mixed-task call scenes are rejected as ambiguous. Window length still comes from the existing card, with missing/nonpositive values rejected. Unstructured unmarked stimuli still require content review; no semantic certification is claimed.
- Controlled checks only: backend scenario_clip_generation 23/23, mobile clip_plan_generation + scenario_workspace_draft + clip_production_plan_screen 45/45; related static analysis clean, git diff --check passed. Tests include 135s explicit-range acceptance, strict-target rejection, missing target, age conflict, extra stimulus/next task cutoff, clipboard content, saved selections and reopening.
- Logs and scoped diff: outputs/scenario_150_generation_20261121/fixes_{backend.log,mobile.log,analyze_final.log,scope_diff.txt}. Scope diff contains pre-existing workspace/video edits that were preserved. This task changes plan validation/prompt assembly/settings display and focused tests only; no RAG retrieval/source, provider selection, comparison or GPU/worker change; no provider call, generation, benchmark or deployment.

## Wireless phone release package - 21 November

- Verified scenario backend http://31.77.69.171: /health 200; malformed clip request 400 with providerStarted=false. HTTPS 443 scenario endpoints return 404; HTTPS :18486 health 200 but scenario endpoint 404 (D01 service). Explicit acceptedDurationRangeS probe is rejected as unknown production settings remotely, while local code recognizes it and rejects its invalid bounds: remote scenario code is not current. No provider calls or server/worker changes. SSH mertcan access with existing key rejected; remote hashes/service paths could not be read.
- Built current APK with flutter build apk --release --no-pub --dart-define=SCENARIO_SERVER_URL=http://31.77.69.171. Artifact: outputs/phone_release_20261121/download/app-release.apk (85,852,494 bytes), package com.neuroapp.neuro_awareness_app, version 1.0.1+2, ARM64/ARMv7/x86_64. URL confirmed in all AOT libraries. SHA256 7ee45fb502297e7c3dbccf17d8d03957c121c2c23633e7e80fc37ae7a85c083b; apksigner verification passed. Same existing debug certificate as previous local release; physical phone absent from ADB, installed certificate/version compatibility not verified. Do not uninstall on mismatch.
- Initial release build failed because ignored generated plugin registrant retained integration_test from Android acceptance. Offline pub get left dependency lock unchanged but did not remove the entry; backed up generated file and removed only dev-only integration test registration for release. Final Gradle assembleRelease succeeded; source/dependency versions/signing settings unchanged. Logs, signature/package metadata and verification.json in outputs/phone_release_20261121/.
- Wireless transfer instructions: outputs/phone_release_20261121/README.txt. Same Wi-Fi PC command: python -m http.server 8765 --bind 192.168.1.122 --directory outputs/phone_release_20261121/download; phone opens http://192.168.1.122:8765/app-release.apk and chooses Update. Temporary download server not started by this task. Existing custom scenario URL overrides APK default; Studio advanced connection settings can set the verified scenario address.
- Backend follow-up is separate: restore authorized SSH access, identify scenario service/source directory, back up, deploy only scenario_clip_generation.js + scenario_input_generation.js changes and optional server.js raw-archive wiring, focused checks, restart only identified scenario service. Preserve unrelated worker/server changes and D01/GPU services. No live deployment performed.

## Scenario backend update package - 21 November

- Historical source verified locally: calisma/sunucu_canli_dogrulama_20261120.json records norogelisim.service, root, /opt/norogelisim/app/backend, direct Node, HTTP 80, baseline 63462e4. Exact ExecStart was not recorded; package preflight validates current WorkingDirectory/User/Node executable/server.js without printing arguments. No SSH or remote writes/restarts performed in this task.
- Package: outputs/scenario_backend_update_20261121/scenario-update-20261121.tar.gz; checksum file scenario-update-20261121.sha256. Operator commands and safeguards: deployment/scenario-update-20261121/README.md. Password SSH/SCP instructions included; no keys/env/RAG data shipped.
- Only scenario_input_generation.js and scenario_clip_generation.js replace live files. Existing scenario_age_group.js and generation_measurement.js dependencies are hash-checked, reference copies included for review only. Baseline file mismatch aborts. server.js/service config, provider/model settings, RAG retrieval/data, package lock, comparison and GPU/worker services preserved. Optional archive callback remains unwired because server.js is not replaced; full prompt assembly is already in APK.
- Preflight stages candidate and runs 23 controlled checks; apply creates root-only targeted backup plus protected-file hashes, updates only two modules, starts only norogelisim.service and checks health/range rejection with providerStarted=false. Failure restores original modules; explicit verify/rollback commands included. Runtime service/rollback acceptance must be performed by user after preflight; not claimed locally.
- Local verification: deploy.cjs syntax, staged 23/23 tests, baseline review.patch exact payload reconstruction, archive content/hash verification and git diff --check passed. Evidence: outputs/scenario_backend_update_20261121/{package_check.log,verification.json}. No provider call, npm install, environment, RAG, live service or GPU changes.

## Reported plan age and response alignment - 21 November

- Plan generated-1795289851828778-2 (scenario generated-1795289817046222-1): original request, installed validator version and acceptance state were not found. Supplied output group is 18_24; both exact 24-36 age strings are already rejected by current local month/year validator. No regex hole was demonstrated. Age errors now identify selected group and offending expression. Raw JSON can be displayed even after rejection; UI now labels rejected raw as not a valid/saved plan. No historical deployment cause is asserted.
- Actual timeline: 16 shared clips = 128s; call ends at 8+5=13s; branch starts at 128s, 115s later; complete paths 151s, old remaining-time sum 138s. Old observation sufficiency check missed response placement. New backend and mobile generation validation require shared-call fork at call completion, or same call-prefix timing in first clips of alternatives. Card window must fit response/observation branch before continuation/closure. Preparation belongs before call; natural continuation follows observation. No clinical latency threshold introduced. Existing saved plans are not rewritten; plan view warns on structural timing failure.
- Regression fixture backend/test/fixtures/reported_d01_1795289851828778.json stores exact relevant text and clip ID/duration projection. Tests use explicit graph/scaffold separately; it is not claimed to be the original full request/graph. Existing controlled positive fixtures were updated for aligned calls; old arithmetic-only cases remain explicitly tested.
- Focused checks: backend 26/26, mobile plan/workspace/prompt 46/46, exact mobile regression 1/1; related static analysis clean and diff check passed. Evidence outputs/reported_d01_timeline_20261121/{review.json,response_alignment_*.log}. No provider call, new plan/scenario, actual-plan repair, RAG/provider/GPU changes or deployment. Previous APK and prepared deployment archive do not include this new fix and were not silently replaced.

## Unified delivery D01-20261121-R2 - 21 November

- Release APK outputs/D01-20261121-R2/APK-D01-20261121-R2.apk built; versionName 1.0.1-D01-20261121-R2, versionCode 3. Existing release certificate matches previous APK. Scenario http://31.77.69.171 and D01 https://31.77.69.171:18486 included and verified in all ARM64/ARMv7/x86_64 AOT libraries; existing custom address behavior retained. No keys embedded.
- Backend package outputs/D01-20261121-R2/backend-D01-20261121-R2.tar.gz has same DELIVERY_ID/manifest identity. Baseline is user-reported installed scenario-update-20261121 archive (SHA256 551fd54ecf23b1b5611e2bf04b142cca53fdee0e6299348865dae33f37bf5420), checked against actual archived payload. It does NOT reuse 63462e4 baseline. Only scenario_clip_generation.js changes; input-generation, age-group and measurement dependencies are hash-checked and retained. Prior deployed module hash c792c9b9016b984440e05d80c66aea2c18cc9adbf2589562794ff02480e60d36 is required before apply.
- Commands: deployment/D01-20261121-R2/README.md (also copied to output directory). Root-only targeted backup, preflight, apply, verification and rollback to prior installed package included. RAG/env/provider/comparison/GPU/worker/service definitions remain untouched. No remote application, service restart, provider request or new generation performed.
- Package syntax and staged controlled tests 26/26, prior-package incremental patch reproduction, package checksums, APK signature/version/shared identity/address checks passed; verification.json and logs in outputs/D01-20261121-R2/. Current phone installation and server apply/rollback are operator steps, not claimed verified here.

## Clip duration budget prompt - 21 November

- Phone target/range 150s / 120-180s confirmed by user; 47s reply was correctly rejected. Existing prompt carried production JSON and generic per-path sum instruction, without explicit scene budgets or path clip counts. Scope: scenario_clip_generation.js and focused test only; existing scenario/plan unchanged.
- Targeted prompt now lists complete paths, requests per-scene duration/clip-count allocation and enough distinct clips per path (150/8 => at least 19 to reach preferred target). Preparation precedes call, aligned response/observation stays in alternatives, natural continuation/closure follows observation. Repetition/static poses/slow motion/loops and extra stimuli are prohibited as padding. Graph and scenario events remain fixed.
- Duration-targeted provider schema requires durationBudget.scenes and durationBudget.paths. Backend independently verifies every declared scene/path sum and count against actual clips, graph coverage/order and duplicate references. Existing acceptance/tolerance logic unchanged; targetless requests gain no mandatory range/budget. Existing mobile parser accepts the additional provider metadata; no mobile source/feature change made here.
- Focused backend checks 29/29 and syntax/diff checks passed: 47s actual-clip controlled example still rejected even with 150s declaration, false scene/path sums/counts and missing/duplicate coverage rejected; existing 125s/150s range cases retained. Evidence outputs/scenario_duration_budget_20261121/{backend_check.log,review.json,scope_diff.txt}. No provider call, API request, deployment, RAG/retrieval, provider/model selection or GPU/worker change; D01-20261121-R2 artifacts were not replaced.

## Single local duration-budget endpoint acceptance - 21 November

- No APK build/deployment. Focused existing mobile parser + normal HTTP transport check passed 1/1 with durationBudget. Application source unchanged; unknown server-validated budget metadata is ignored in parsed plan serialization, while raw HTTP text is retained.
- Used saved D01 scenario/graph generated-1795276947060433-1 from outputs/scenario_150_generation_20261121/clip_plan_request_context.json; graph equality checked against saved graph.json. Only production settings selected: target 150s, accepted range 120-180s, max clip 8s. Scenario not regenerated or edited. Initial evidence-file BOM parsing stopped before HTTP; corrected only the read wrapper. Exactly one POST was subsequently sent to current local createApp normal /api/generate-clip-plan, loopback ephemeral port; existing configured gemini-3.5-flash-lite, no mock/model fallback/retry. Local API closed after response; GPU/worker unaffected.
- Plan request generated-local-budget-1795292187102: HTTP 502 validation_error; provider finished in 11.093136s, endpoint 11.1086s. Actual selected Tipik Yonelme path start -> alternative_1 -> ending_1 is 55+31+23=109s, 14 clips; total across mutually exclusive branches 21 clips. Both model-declared paths also say 109s. Rejected because 109 < explicit minimum 120, not a provider 503. No usable plan was accepted/saved or manually extended; no retry.
- Exact request saved before validation/transmission; server archive hook wrote complete raw provider text before plan validation. Evidence outputs/local_duration_budget_acceptance_20261121/{full_request.json,raw_before_validation/generated-local-budget-1795292187102.json,provider_raw.txt,http_response_body.json,result.json,review.json,configuration.json,acceptance.log,mobile_budget_compatibility.log}. No credentials in evidence. Independent diagnostic checks of explicit age consistency, budget arithmetic and structural call/fork alignment pass; duration failure remains decisive and no overall content acceptance is claimed.

## Code-computed duration draft - 21 November

- Duration allocation moved from provider arithmetic to pure backend/scenario_duration_draft.js. For targeted requests, graph edge boundaries and shared ending boundaries are unioned, minimum scene/card-window constraints checked, earliest/latest feasible timelines computed and slack allocated to preparation/play/closure. Existing graph stays unchanged; each complete path reaches a code-selected total within existing acceptance bounds. Shared slots are stored once. Unsupported/ambiguous call placement or impossible positive scene timing fails before provider; no graph or content repair. Targetless prompt/schema behavior retained.
- D01 card window remains fixed, with a 2s-or-clip-limit production name-call prefix (not a clinical response threshold). Response/observation slots are separated from preparation and post-observation continuation/closure. The model receives authoritative IDs, scene IDs, order, durations, phases and absolute timestamps; it fills only meaningful event/state/visual/audio text. Backend rebuilds the draft and rejects slot/count/order/duration/call-time deviations even if totals remain in range, then independently checks budget and existing D01 rules.
- Existing saved graph example: both paths 150s/21 clips; start preparation 67s/9 shared clips, alternative call+observation 12s/2 clips, ending continuation 67s/9 clips + closure 4s/1 clip. Calls end at path time 69s; card observation 69-79s; continuation 79-146s, closure 146-150s. 33 unique graph slots, never sum mutually exclusive paths. Evidence outputs/code_duration_draft_20261121/{computed_duration_draft.json,EXAMPLE.md,verification.json,backend_checks.log}.
- Focused checks 36/36 passed; syntax and diff checks passed. Covers deterministic source-graph preservation, unequal branches and merge, 120/150/180 targets and 1/2/3/8s limits, card-window change, shared/alternative call placements, pre-provider infeasibility, exact returned-slot enforcement, controlled normal handler input echo and targetless compatibility. No provider/API call, APK, deployment, RAG/provider/GPU change. Archived 109s reply hash verified unchanged; no actual plan was lengthened or accepted.
- Source changes: scenario_duration_draft.js (new required backend module), scenario_clip_generation.js, focused test files/fixture and this record. Previous prepared delivery archives were not replaced; future packaging must include the new module dependency. Semantic event quality and real audiovisual continuity still require review; code only schedules production slots.

## Single real fixed-draft generation - 21 November

- Existing D01 scenario/graph generated-1795276947060433-1 used unchanged. One real POST to current local normal /api/generate-clip-plan, target 150s / accepted 120-180s / max clip 8s. Plan request generated-local-fixed-draft-1795293107637. Existing configured gemini-3.5-flash-lite; no retry/fallback, new scenario, source development, APK or deployment. Local API closed after completion. An initial local preparation read used a blank card-path value and stopped before HTTP; only execution-wrapper fallback was corrected, no provider request occurred at that point.
- Full request, computed draft and provider prompt saved before request; exact raw provider response archived by existing hook before validation. Result HTTP 502 validation_error, provider 12.866156s, endpoint 12.88796s. Actual returned slots match draft: each path 150s/21 clips, 33 unique graph clips; age/draft/budget validation preceded the D01 error. No response modification or manual extension. Old 109s response hash still matches.
- Exact blocker: both draft-alternative_1-1 and draft-alternative_2-1 are 6s call clips with callEndS=2 and extraStimulusStartS=0. Structured zero means an extra stimulus starts before the call ends; validator calculates zero usable post-call observation, required card window 10s. No evidence why provider emitted zero; it was not treated as absent or repaired. No usable plan accepted; success-only real mobile parser/content-continuity checks and accepted-prompt export were not claimed/run.
- Evidence outputs/local_fixed_draft_acceptance_20261121/{full_request.json,computed_duration_draft.json,provider_prompt.json,raw_before_validation/generated-local-fixed-draft-1795293107637.json,provider_raw.txt,http_response_body.json,result.json,review.json,acceptance.log}. Keys not saved. RAG/provider selection/GPU/worker configuration unchanged.

## Recorded zero extra-stimulus timing review - 21 November

- Read-only source/raw inspection: both alternative call clips describe only the single planned name call; voiceover says no further sound. Both nevertheless contain extraStimulusStartS=0 while d01CallTiming says callEndS=2. The record does not establish why the provider emitted zero or prove it meant "none".
- extraStimulusStartS is optional in the provider schema but typed number, so omission is supported there while explicit null is outside that schema. Backend and mobile validators/parsers also tolerate null/omission; zero is a real clip-local timestamp. The prompt says to set it when an additional stimulus occurs but does not explicitly say to omit it when none occurs. Backend and mobile observation loops use stopAt=0, calculate max(0,0-2)=0 for the call clip, and stop all following clips on any non-null value, including a pre-call one. This explains the reported 0/10s rejection but conflates a pre-call marker with a post-call interruption.
- Smallest future correction: define this field explicitly as only a *separate* additional stimulus, state that absence uses omission (never zero), and reject a call-clip value at or before callEndS with a specific chronology error before observation arithmetic. Preserve the archived response and its invalid status; no validation relaxation or new provider call in this review.

## Integration checkpoint status - 21 November

- Server and phone are on delivery D01-20261121-R2. Later code-computed duration-draft work is local only and is not included in R2 or any server deployment.
- The single real local provider response followed the deterministic draft at 150 seconds and 21 clips on each graph path. The plan is still rejected and is not a usable accepted plan: both call clips return extraStimulusStartS=0 before callEndS=2, leaving no validated 10-second observation window.
- extraStimulusStartS semantics remain an open contract issue. Usable plan acceptance and video production are not complete. Archived raw response remains unchanged.

## Clean checkout follow-up for 487f298 - 21 November

- Seven original failures: the 10-second boundary fixture put its shared call end at 3s but fork at 4s; age-contract, clip-schema, third-alternative and endpoint-success fixtures used a 12s shared scene with call end at 3s. These are stale fixtures under the intentional response-alignment rule. Shared call now ends at the fork; each alternative independently supplies at least 10s. The original 9s arithmetic rejection remains unchanged.
- Two duration-handler failures had one production dependency cause: validateRequest rejected acceptedDurationRangeS before prompt preparation. The existing buildPlanPrompts already invokes durationDraftFor before provider execution. Only range validation was added, retaining target containment, integer/positive bounds and unknown-field rejection; no new retrieval/handler path, provider selection or validation relaxation.
- Focused tests: 55/55 pass across scenario_clip_generation, scenario_duration_draft and scenario_input_generation. Controlled endpoint success remains 200; missing-scene and changed-duration outputs return 502 with raw response and no accepted plan; invalid ranges return 400 without invoking the provider. Real provider not called.
- Full failure and success logs retained locally in the isolated follow-up worktree audit/failures.log and audit/passed.log. R2 deployment and extraStimulusStartS blocker remain as recorded above. Follow-up scope: range-validation dependency, corrected fixtures, targeted endpoint/range tests and this record.

## Extra-stimulus contract and single accepted local plan — 22 November

- Resumed main working copy on `entegrasyon`, HEAD `bdd920d`; existing team/local modifications retained. Backend prompt/schema now explicitly define `extraStimulusStartS` as a separate additional stimulus, never the primary name call. No extra stimulus means omit the field; zero remains a real timestamp. Backend and mobile reject a call-clip marker at/before `callEndS` with clip ID, both times and an actionable chronology error before observation arithmetic. Later markers still cut observation; no validation relaxation or raw-response repair.
- Focused checks: **66 backend tests**, **48 mobile tests**, changed-file Flutter/Dart analysis clean. Node/Flutter subprocesses initially hit sandbox restrictions; permitted runs completed. Logs: `outputs/extra_stimulus_contract_20261122/`. One stalled sandbox Flutter launcher from this task was stopped; team processes untouched.
- Exactly **one real POST**, same saved scenario/graph `generated-1795276947060433-1`, current normal local endpoint, existing `gemini-3.5-flash-lite`: **HTTP 200**, provider 14.580 s, endpoint 14.592 s. Plan `generated-local-stimulus-contract-1795333202207`. Request saved before validation/transmission, full raw provider response archived before validation. One-shot lock prohibits rerun; no retry/fallback. All extra-stimulus fields omitted. Old rejected raw response remains unchanged (SHA256 `662c6f962653db54d37df240447c7caba323892d2534bbe34f23a529a14bb649`).
- Both paths **150 s / 21 clips**, 33 unique slots; age group `24_36`, prose character age 30 months. Preparation 0–67 s; calls end 69 s; fixed response/observation 69–79 s; continuation 79–146 s; closure 146–150 s. This is planned timing, not measured video or a clinical latency threshold.
- Exact real response passed normal mobile HTTP parser and existing SavedClipWorkspace/ScenarioDraftStore save → serialized preferences → fresh test store reopen (**1 additional replay test passed**, no provider call). All clip, visual/audio, call timing, graph/request and supported mobile plan fields retained. SharedPreferences platform boundary was mocked; no Android/device restart or real platform disk claim. Mobile still drops server-only durationBudget on model serialization; complete original raw remains in evidence archives. Existing phone workspace was not overwritten.
- Evidence: `outputs/local_stimulus_contract_acceptance_20261122/` includes full_request, provider_prompt, raw_before_validation, provider_raw, validated_plan, result, mobile_saved_workspace, mobile_verification and replay log. Selected Tipik Yönelme path exports: `selected_path_visualPrompt.txt`, `selected_path_voiceoverInstructions.txt`, `selected_path_prompts.json` (21 ordered clips).
- Content review in `REVIEW.md`: overall character/room/blocks continuity and single call are consistent, but `alternative_1-2` ends facing mother while `ending_1-1` starts already facing toys. Several continuation clips have generic/repeated tower-building events and insufficient object/clothing detail. Technical 150 s plan accepted; fully meaningful, seamless production content is **not** certified. Remaining work: editorial clarification of this state transition and distinct concrete events before video production; raw output was not changed or regenerated.
- Needed local normal backend restarted with existing `.env` at port 8000; acceptance's isolated loopback API closed after its single request. No APK/build/deployment/push/stage/commit. RAG retrieval/sources, provider selection and GPU/worker settings preserved. Phone/server remain R2; these changes are local only.

## Application–scenario delivery D01-20261122-R3 — 22 November

- User explicitly authorized committing/pushing this delivery on `entegrasyon`, superseding the earlier no-commit rule for this task. Unrelated team/local files remain outside the delivery. No new provider call, scenario regeneration, RAG/provider selection or GPU/worker change. Remote phone/server still R2 until operator updates them.
- Normal workspace now imports a saved graph/plan/request from clipboard with in-app replacement confirmation, and edits production text in a separately labelled revision. Exact original `sourcePlanRaw` is persisted separately. IDs, age, clip order/duration, call/extra-stimulus timing remain immutable; absent original raw is an explicit editing error. Existing video bindings persist across revision, and failed saves leave a retryable unsaved revision.
- Edited revision 1 of accepted actual plan `generated-local-stimulus-contract-1795333202207`: concrete block/roof/ramp/disc events, fixed character/room/clothes/camera and connected object states; mother-to-toy return begins still facing mother, after observation. Both paths remain 150s/21 clips, 33 unique clips; calls end 69s, fixed observation 69–79s. Original raw unchanged; no automatic regeneration.
- Pixel_6/API37 Android: normal app entry → recorded source import → production edit → plan → real clipboard visual/audio copy → actual preferences save; force-stop/new-process resume preserves revision/source/plan and manual mapping. Both first/resume passed with `provider_calls=0`, one manual preservation fixture and 32 explicit missing clips. Actual Android preference JSON was independently pulled and compared to original raw. No physical-phone or real-production-video acceptance claimed.
- Long plan metadata/category/order check safely finds no short-catalog match (common 9 vs 1, branch 12 vs 2); even exact category labels cannot fit. No duration padding/repeated videos. Current catalog does not establish clip duration/appearance/event continuity; missing production videos remain an explicit gap.
- Checks: 66 backend, 77 mobile, 10 file-store checks; full mobile analysis clean. Android first/resume evidence `outputs/extra_stimulus_contract_20261122/android_revision_{first,resume}.log`. Clean detached worktree verification is required before normal push; main local changes are not reset. Scope includes only required scenario/catalog source/tests/curated fixtures and delivery docs, not raw outputs/binaries/GPU work.
- Shared identity R3 artifacts: `outputs/D01-20261122-R3/APK-D01-20261122-R3.apk`, `backend-D01-20261122-R3.tar.gz`; backend baseline is installed R2 archive SHA256 `6c90e3886ef5984b9026ffadf2860f870801c7388626cec1329583f7e57f2f4c`. Only clip-generation changes and duration-draft is added; identical input-generation/other dependencies hash-checked. Operator preflight/apply/verify/rollback commands in `deployment/D01-20261122-R3/README.md`. No remote apply. Details and limits: `docs/D01_R3_DELIVERY.md`.
- Clean-checkout follow-up: mobile regression still referenced the intentionally excluded old raw projection. It now uses the committed synthetic fixture and a synthetic plan ID. Full analysis in the clean checkout also exposes four pre-existing curly-braces style infos in unchanged video_analysis_screen.dart/d01_pilot_service.dart; scoped delivery analysis is used separately, without importing those unrelated local fixes. No production behavior changed for this follow-up.
