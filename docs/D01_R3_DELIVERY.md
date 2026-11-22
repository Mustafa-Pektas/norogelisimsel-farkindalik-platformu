# D01-20261122-R3 uygulama–senaryo teslimi

Başlangıç: `entegrasyon` / `bdd920d`; telefon ve sunucu R2. Bu görevde yeni sağlayıcı çağrısı, RAG/sağlayıcı değişikliği, GPU/worker çalışması veya sunucuya uygulama yapılmadı. Kullanıcı bu teslimin ilgili kaynak/test/fixture bağımlılıklarıyla commit ve normal push işlemini açıkça istedi; önceki commit yasağı yalnız bu teslim için bu talimatla geçersizdir. İlgisiz yerel/ekip değişiklikleri korunur ve commit'e katılmaz.

## Kayıtlı gerçek kaynak ve ayrı revizyon

Kabul edilmiş gerçek plan: `generated-local-stimulus-contract-1795333202207`, senaryo `generated-1795276947060433-1`. Özgün ham yanıt `outputs/local_stimulus_contract_acceptance_20261122/provider_raw.txt` altında değişmeden kalır; yeniden sağlayıcı çağrısı yoktur. Raw kayıtlar Git'e ve release APK'ya eklenmez.

Normal ekran yolu: **Simülasyon ve Eğitim → Dallı senaryo/graf içerik ekranı → Kayıtlı graf/planı panodan aç → Üretim metinlerini düzenle → Klip planını incele**. İçe aktarma graf, plan ve kaynak isteği uyumunu doğrular ve mevcut çalışma alanını değiştirmeden önce uygulama içinde açık onay ister. Video eşlemelerini silmez.

`SavedClipWorkspace.sourcePlanRaw` özgün metni, `revision` düzenlenmiş sürüm numarasını saklar. Revizyon 1 “Düzenlenmiş üretim revizyonu” etiketiyle görünür. Yalnız üretim metinleri değişir; yaş, kimlikler, klip sırası/süresi, D01 çağrı/ek uyaran zamanlaması değiştirilemez. Özgün ham kaynağı olmayan eski kayıtta editör açık hata verir; kaynaklı çalışma alanı içe aktarılmalıdır. Kaydetme başarısızsa ekrandaki revizyon korunur, kayıt tamamlanmadan plan açılmaz. Ham yanıtın tam metni ve sunucuya özgü durationBudget ayrı kaynak kaydında korunur; mobil modelin kendi plan serileştirmesi sunucu budget metadata'sını içermez.

Revizyonda kısa saç/açık mavi üst/lacivert pantolon, anne kıyafeti/konumu, ışık/oda/kamera, renkli blokların yapısı ve konumları sabitlenmiştir. Hazırlıkta taban–kiriş–çatı yapımı ve parçaları yerleştirme; devamda mor işaret küpü, rampa, disk denemesi, sepet düzenleme gibi somut hareketler tanımlanır. Tipik dal, anneye dönük başlangıçtan **gözlem bittikten sonra** oyuncağa dönüşü gösterir; önceden tamamlanmış dönüş başlangıç durumu kaldırılmıştır. Klip sonu nesne/el/bakış durumları sonraki başlangıca bağlanır.

Her yol 150 sn / 21 klip, toplam 33 benzersiz klip: hazırlık 0–67, çağrı bitişi 69, gözlem 69–79, devam 79–146, kapanış 146–150 sn. Çağrı 0–2 klip saniyesinde tek “Deniz”; tepki sonraki zaman aralığında; ek çağrı/uyaran yok. Klinik gecikme eşiği değildir.

Git'teki `mobile_skeleton/test/fixtures/d01_150_production_revision.json` editoryal üretim fixture'ıdır, ham sağlayıcı çıktısı değildir. Kaynağın SHA256'sı ve değişmez graf/istek/zamanlama referansları denetlenebilir. Backend'deki `d01_timeline_regression.json` sentetik yaş/zamanlama regresyonudur; önceki ham çıktı projeksiyonu commit'e katılmaz.

## Android ve eşleme kabulü

Pixel_6 / Android API37 üzerinde debug kabulü normal `NeuroAwarenessApp` ana panelinden yapılır. Kayıtlı gerçek çalışma alanı yalnız debug uygulamasının belge dizinine test girdisi olarak verilir. Normal panodan içe aktarma, planı açma, JSON üretim revizyonunu uygulama, görsel prompt ve ayrı ses yönergesini gerçek Android panosundan okuma, gerçek SharedPreferences kaydı ve uygulamayı `am force-stop` sonrası yeni süreçte açma doğrulanır. İlk ve resume koşuları `--no-uninstall` kullanır. Mevcut çalışma alanı ayrı dosyaya yedeklenir; video indeksi korunur.

İki koşu da `RECORDED_PLAN_DEVICE_PASS` verdi: revizyon 1, aynı plan/33 klip, özgün ham metin eşit, 1 elle eşleme korundu, 32 eksik klip açık; provider_calls=0. Gerçek Android tercih dosyası ayrıca okunup ham kaynakla birebir karşılaştırıldı. Bu debug test kabulüdür; fiziksel telefon ve gerçek üretim videoları kabulü değildir.

Kategori/sıra metadata'sı: uzun planda ortak başlangıç 9, iki dalda 12'şer klip; paket kataloğunda ortak 1, ilgili kategori başına 2 video vardır. Tam kategori etiketiyle de 12 klip 2 videoya eşlenmez. Plan/klip adı veya dosya adından davranış/yaş çıkarılmaz. Mevcut katalog kapsamı klip bazında süre/görünüm/nesne sürekliliği onayı sağlamaz; bu yüzden uzun plan için uygun otomatik video bulunmuş sayılmaz. Mevcut elle eşleme korunur; video sessizce tekrar edilmez. Kontrol için bağlı tek video manuel koruma fixture'ıdır, üretim için onaylı video değildir.

## Kontroller ve yerel kanıtlar

- Backend: 66 hedefli test, gerçek sağlayıcı yok.
- Mobil: 77 hedefli test; ayrıca 10/10 dosya/eşleme kontrolü; tam statik analiz temiz.
- Android: ilk süreç ve force-stop sonrası resume geçti; yeniden üretim yok.
- Eski tek akış testindeki 8 sn ortak çağrı klibi/3 sn çağrı bitişi ve 8 sn tepki fixture'ı hizalı 8 sn ortak çağrı ve alternatif başına 12 sn'ye düzeltildi. Kısa katalog eşleşmesi beklenmez; kontrollü oynatıcı sınırı açıkça ayrıldı. Ürün doğrulamaları gevşetilmedi.
- Loglar: `outputs/extra_stimulus_contract_20261122/{revision_backend_checks,revision_mobile_all,revision_store_checks,revision_analyze_all,android_revision_first,android_revision_resume}.log`.
- Kaynak/ithal çalışma alanı/düzenlenmiş plan/Android'den alınmış kalıcı kayıt: `outputs/local_stimulus_contract_acceptance_20261122/`. Ham çıktı, cihaz kaydı ve test logları Git'e katılmaz.

Push öncesinde teslim commit'i ayrı **detached temiz worktree** içinde ilgili testlerle doğrulanır. Yeni geliştirme dalı açılmaz. Bu geçici çalışma alanı, kullanıcının temiz commit doğrulaması isteği içindir; ana kirli çalışma kopyası sıfırlanmaz.

Temiz kopyada tam analiz, değişmeyen `video_analysis_screen.dart` (3) ve `d01_pilot_service.dart` (1) dosyalarında önceden bulunan dört `curly_braces_in_flow_control_structures` bilgi düzeyi uyarısı gösterir. Ana çalışma kopyasındaki ilgisiz düzeltmeler teslim commit'ine taşınmaz. Teslime ait dosyalar ayrıca hedefli analiz edilir. Eski ham projeksiyona kalan mobil test bağımlılığı da sentetik fixture'a çevrilmiştir.

Son APK karşılaştırmasında R2'nin hedef isim, ses CUDA türü, GPU kanıtı ve ilerleme gösterimi mobil kaynaklarının henüz Git'e girmediği saptandı. Bu beş mevcut mobil dosya (`d01_marked_input`, `d01_pilot_result`, `d01_pilot_service`, `d01_pilot_panel`, `video_analysis_screen`) ve iki mevcut testi, **içerikleri değiştirilmeden gerekli R2 mobil tabanı** olarak teslim kapsamına alındı. Başlangıç hash'leri korunur; dosya tarihleri R2 APK'dan öncedir ve durum kaydındaki önceki kabul bunları açıklar. Aksi halde yalnız ilk temiz commit'ten üretilen APK mevcut R2 istemci davranışını geriye götürürdü. Yeni GPU/worker özelliği veya yeni model çalışması değildir; backend/worker/araştırma değişiklikleri taşınmaz. R2 tabanındaki mevcut parantez düzeltmeleri de bu beş dosyanın aynen korunmasının parçasıdır; tam analizdeki dört eski bilgi uyarısı böylece kapanır.

Temiz detached worktree sonucu: **81 mobil test**, **66 backend**, **10 dosya deposu kontrolü** geçti; teslime ait **21 dosyanın analizi temiz**. Clean logları aynı kanıt klasöründe `clean_{mobile_final,backend,store_checks,scoped_analyze,package_check}.log` adlarıyla tutulur. R2'de de görülen dev-only integration_test Java kaydı release derlemesinde engel olduğundan yalnız ignore edilen generated kayıt için tekrar üretilebilir `build_apk.ps1` eklendi; ürün kaynakları ve bağımlılık sürümleri değiştirilmez.

Backend paketinin dört ek kontrollü geri alma testi gerçek dosya/servis sınırlarını izole ederek eski içeriğin/izin/sahipliğin geri gelmesini, yeni modül eklenmeden kesilen kurulumu ve sonradan değişmiş eski/yeni/korunan dosyalarda servis durmadan işlemin reddini doğrular. Gerçek sunucuda uygulama/rollback testi yapıldığı anlamına gelmez.

R2 mobil tabanı dahil son temiz kaynak kabulü **152 mobil + 66 backend + 4 rollback + 10 depo kontrolü**, tam Flutter analizi temiz. Kaynak paneli özgün ham metin eşitliği ve final R2 tabanıyla yeni süreç Android resume kabulü de geçti. `targetName`, `gpuEvidence`, `audioRuntime`, `int8_float16` kayıt anahtarları önceki R2 APK AOT'sinde ayrıca doğrulandı. Emülatöre R3 release kurulduktan sonraki debug kabulünde yalnız test süresince manifest sürüm kodu 4 kullanılıp dosyanın özgün baytları geri kondu; uygulama kaldırılmadı ve veri korunarak aynı revizyon açıldı. Son kanıtlar `clean_final_with_r2_baseline.log`, `clean_full_analyze_final.log`, `android_source_final_first.log`, `android_source_final_resume.log`, `android_r2_preserved_resume.log` içindedir.

## APK ve backend paketi

Kimlik `D01-20261122-R3`, Android versionCode 4. Güncel APK temiz teslim commit'inden derlenir; önceki sertifikayla uyumu ve adresleri denetlenir. Hedefli paket R2'nin hash'i doğrulanmış arşivini taban alır, mevcut `scenario_clip_generation.js` değişir ve `scenario_duration_draft.js` eklenir. R2 ile aynı input-generation modülü ve yaş/ölçüm/SDK yardımcıları hash ile korunur. `.env`, server.js, RAG, servis tanımı, GPU/worker dosyaları değiştirilmez.

Paket oluşturma, ön kontrol/uygulama/geri alma komutları: [deployment/D01-20261122-R3/README.md](../deployment/D01-20261122-R3/README.md). Sunucuya aktarım veya uygulama bu görevde yapılmaz. Uzak R2 hash'leri farklıysa ön kontrol durur; zorla kopyalama yok.

Kalan kabul: fiziksel telefonda sürüm güncellemesi, operatörün sunucu ön kontrol/uygulaması, üretilmiş gerçek videoların yaş/süre/çağrı–tepki/süreklilik incelemesi. Video üretimi bu teslimde yapılmadı.
