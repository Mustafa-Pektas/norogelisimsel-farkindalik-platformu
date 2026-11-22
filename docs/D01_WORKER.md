# D01 API / dışarı bağlanan worker

Depo kökünden iki terminal açın. Anahtarları ortamın gizli değişken mekanizmasıyla sağlayın; belgeye veya komut argümanına yazmayın.

API ortamı: `BACKEND_MODE=development`, `PILOT_D01_EXECUTOR=worker`, mutlak `PILOT_D01_JOBS_DIR`, ayrı `TEAM_ACCESS_KEY` ve en az 32 karakterlik `PILOT_D01_WORKER_KEY`. `PORT` varsayılan 8000. Komut:

```powershell
node backend/start_d01_api.js
```

Worker ortamı: aynı worker anahtarı, `BACKEND_MODE=development`, `D01_API_URL=http://127.0.0.1:8000`, benzersiz `D01_WORKER_ID`, mutlak `D01_WORK_DIR`. Yerel analiz için mevcut `PILOT_D01_PYTHON`, `PILOT_D01_WEIGHTS`, `PILOT_D01_OFFICIAL_SOURCE`, `PILOT_D01_FAST_PYTHON`, `PILOT_D01_FACE_MODEL` yollarını verin. Stride4 için her iki süreçte `PILOT_D01_FAST_ENGINE=cascade_stride4_onnx`; worker'da `PILOT_D01_STRIDE4_SOURCE`, `PILOT_D01_ONNX_MODEL`, `PILOT_D01_AUDIO_MODEL`, `PILOT_D01_AUDIO_DEVICE=cuda`, `PILOT_D01_REQUIRE_CUDA=true` mevcut ayarlarını kullanın. GPU kanıtını zorunlu tutmak için API'de de `PILOT_D01_REQUIRE_CUDA=true`. Komut:

```powershell
node backend/d01_worker.js
```

Yerel süreç çalıştırma seçimi `PILOT_D01_EXECUTOR=local` (varsayılan); eski yerel başlatıcı çalışır. Worker aynı `createPilotJobs` ve mevcut CLI komutlarını kullanır; API model/Python dosyalarına ihtiyaç duymaz. Model indirme/kurulum yoktur.

`/api/d01-worker/claim`, `/:id/input`, `/:id/heartbeat`, `/:id/report` yalnız worker anahtarıyla açılır. Mobil anahtar worker yollarında geçmez. Deneme UUID'si ve worker kimliği her işlemde eşleşir. Varsayılan kira 30 sn (`PILOT_D01_LEASE_MS`, 1000–300000); heartbeat kira süresinin üçte birinde yeniler. Süre dolunca yeniden alınabilir; eski sonuç 409'dur. İptal, timeout ve API yeniden başlaması eski denemeyi geçersiz kılar. API tek aktif iş/429 sınırını ve disk sahiplik kilidini korur. Tek API süreci içindir; yeni kuyruk/veritabanı gerekmedi.

Worker girdinin SHA256'sını kontrol eder. Sonuç state/result ve referanslı detail dosyaları SHA256 ile gönderilir; API mevcut sonuç/zaman/hedef doğrulamasını yeniden yapar. Rapor JSON sınırı 48 MiB; çalışma dosyaları deneme dizininde korunur. İş kesilirse worker heartbeat reddini görünce yerel CLI'ı kapatır. Ağ belirsizliğinde eski işlem fiziksel olarak kısa süre çalışabilir; sonucu artık kabul edilmez.

Ara ilerleme: heartbeat isteğindeki isteğe bağlı `progress` nesnesi `stage`, `processedFrames`, `totalFrames` alanlarını taşır. Worker mevcut CLI state.json dosyasını okur; normal kirada en çok 2 saniyede bir günceller. API yalnız geçerli worker/deneme sahibinin sınırlı alanlarını saklar; kira bitince eski ilerlemeyi temizler. Mobil durum yanıtına isteğe bağlı `stage` ve mevcut kare alanları eklenir; `status=running` ve terminal durumlar değişmez. Worker beklenirken `stage=queued`, eski worker aşama göndermiyorsa genel `running` döner. Eski kayıtlar/heartbeat gövdeleri geçerlidir. Panel yüklemede ve ölçülmeyen aşamalarda belirsiz gösterge + geçen süre, yalnız tracking aşamasında gerçek kare oranı gösterir; bu oran toplam işin yüzdesi değildir. Sonuç/hata/iptalde gösterge kapanır. Eski API yeni progress alanını yok sayabildiğinden tam gösterim için API, Windows worker ve APK birlikte güncellenmelidir.

Geliştirme dışında `BACKEND_MODE=deployment`, `D01_API_URL=https://...`, API'de `D01_TLS_PROXY=loopback` kullanın. API yalnız loopback dinler; yerel TLS proxy HTTPS'i sonlandırıp `X-Forwarded-Proto=https` başlığını kendisi yazmalıdır. Sertifika doğrulaması ve yönlendirme reddi worker'da açıktır. Sonraki kabul: sabit HTTPS adresi/TLS proxy üzerinden ayrı makine ve gerçek GPU analizi; bu teslimde yapılmadı.

Kontrollü HTTP kabulü `node --test backend/test/d01_worker.test.js`: ayrı API/worker süreçleri, mevcut backend sonuç fixture'ı, gerçek HTTP ve SHA doğrulaması; model çağrısı yok. Kontrollü runner yalnız development'ta `D01_CONTROLLED_RUNNER` ile testte seçilir; normal worker süreç çalıştırır. Test anahtarları rastgele ve geçicidir.
