# WIP checkpoint — D01 GPU worker/API

## Mimari

Telefon D01 isteğini `PILOT_D01_ENABLED` açık API'ye gönderir. API tek aktif
işi diskte tutar; `PILOT_D01_EXECUTOR=worker` ise işi doğrudan yerelde
çalıştırmak yerine `/api/d01-worker/claim` ile alacak worker'ı bekler.
Windows worker claim/lease heartbeat akışıyla işi alır, girdiyi indirir ve
SHA256 doğrular; aynı backend pilot runner/CLI'ını yerelde çalıştırır. İlerleme
heartbeat ile, state/result/detail dosyaları ve hash'leri rapor endpoint'iyle
API'ye döner. Mobil sonuçları aynı pilot API'den okur. API TLS proxy arkasında
yalnız loopback'e bind edilebilir; worker'ın API adresi `D01_API_URL` ile
bağımsızdır.

## Çalıştırma

Geliştirme API'si: `node backend/start_d01_api.js`

Worker: `node backend/d01_worker.js`

Yerel GPU pilotu ve Android emülatörü birlikte başlatan giriş:
`powershell -File .\UYGULAMAYI_BASLAT.ps1 -D01Gpu -EmulatorId <id>`.
`-D01Gpu` olmadan aynı script normal Flutter app başlatıcısıdır. Geliştirme
modunda emülatör URL'si `http://10.0.2.2:8000`; gerçek telefon bu adresi
kullanamaz. Ayrı API/worker mimarisinde telefondaki API URL'si erişilebilir
sunucu/TLS adresi olmalı.

Trial yapılandırması `deployment/d01-worker-trial/README.md`'de API/TLS proxy'yi
uzak VDS'de, worker'ı Windows GPU bilgisayarında konumlandırıyor; telefon da
VDS'nin HTTPS adresine bağlanıyor. Bu yalnız yerel deneme yapılandırmasıdır.
Mevcut telefondaki gerçek API adresinin hangisi olduğu veya bu VDS
yapılandırmasının kurulup kullanılmakta olduğu kanıtlanmış değil; fiziksel
telefon kabulü yok.

## Ortam değişkenleri (yalnız adlar)

API: `BACKEND_MODE`, `PILOT_D01_EXECUTOR`, `PILOT_D01_JOBS_DIR`, `TEAM_ACCESS_KEY`,
`PILOT_D01_WORKER_KEY`, `PORT`, `D01_TLS_PROXY`, `PILOT_D01_REQUIRE_CUDA`,
`PILOT_D01_LEASE_MS`, `PILOT_D01_ENABLED`.

Worker: `D01_API_URL`, `PILOT_D01_WORKER_KEY`, `D01_WORKER_ID`, `D01_WORK_DIR`,
`BACKEND_MODE`, `PILOT_D01_PYTHON`, `PILOT_D01_WEIGHTS`,
`PILOT_D01_OFFICIAL_SOURCE`, `PILOT_D01_FAST_PYTHON`, `PILOT_D01_FACE_MODEL`,
`PILOT_D01_FAST_ENGINE`, `PILOT_D01_STRIDE4_SOURCE`, `PILOT_D01_ONNX_MODEL`,
`PILOT_D01_AUDIO_MODEL`, `PILOT_D01_AUDIO_DEVICE`, `PILOT_D01_REQUIRE_CUDA`.

## Doğrulama durumu

Detached worktree'de `node --test test/d01_worker.test.js
test/d01_pilot_jobs.test.js`: **31 geçti**. Gerçek süreç/HTTP worker
iletişimi test edilir; analiz runner'ı kontrollüdür, model çağrısı yoktur.
Servis başlatılmadı, model indirilmedi. Gerçek CUDA kullanımı kabul edilmedi;
kod/ayar/fixture kanıtı gerçek GPU inference kanıtı değildir. Fiziksel telefon,
uzak VDS ve HTTPS worker kabulü bekliyor. `PILOT_D01_REQUIRE_CUDA` sonucu
doğrulamak için gerçek çağrı ve CUDA düğüm kanıtı ister.
