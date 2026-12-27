# Video API köprüsü — 6 Aralık 2026

## Senaryodan tek istekte HappyWan videosu

Stüdyo'nun sunucu formunda davranışları, yaş grubunu ve senaryoyu girip **Senaryodan video hazırla** seçin. Uygulama seçilen kartlara göre asgari süreyi gösterir. Süreyi bu alt sınır ile 45 saniye arasında belirleyebilir veya modelin önermesi için boş bırakabilirsiniz. D01 + D02 için asgari süre 24 saniyedir. Her seçilen davranışın bir olay kaydı, hedefi, zaman aralığı ve beklenen tepkisi bulunmalıdır. Mevcut klip planlarına ayrı akıştan erişilir.

1. **Gemini ile prompt ve görsel hazırla** seçeneği, Gemini 3.6 Flash ile kartlardan İngilizce planı çıkarır. Sunucu gözlem pencerelerini ve zaman çizelgesini doğruladıktan sonra Gemini 3.1 Flash Image ile geniş ilk kareyi üretir. Galeriden bir görsel yüklemek de mümkündür.
2. İlk kareyi ve promptu inceleyip video teklifini alın. **Onayla ve üret** seçilen görselle tek HappyWan isteğini başlatır. Sunucu yerelde çalıştığı sürece, uygulama kapansa bile kuyruğu takip eder. FFmpeg dosya bütünlüğünü ve süreyi denetler. Sesli uyaran planlanan videoda sessiz bir ses kanalı kabulü engeller.
3. Videoyu açıp her davranış için gözlenen zamanı ve bulguyu girin. Belirsiz bulguları incelemede tutabilirsiniz. Kabul edilen çıktı için **İndirme bağlantısını kopyala** seçeneği kullanılabilir. Bağlantı aynı API adresinden 15 dakika erişilebilir.

Plan veya ilk kare hazırlığı hata verirse veya işlem yarım kalırsa aynı projede bir kez yeniden denenebilir. Video isteği kesin olarak başarısız olursa veya çıktı incelemede reddedilirse, bütçe yeterliyse aynı plan ve ilk kareyle bir kez yeni teklif alınabilir. Yeni teklif yeniden onaylanır. Gönderim sonucu belirsizse mevcut kayıt ve rezerv uzlaştırma için saklanır.

Yerel kurulum için sunucudaki `GEMINI_API_KEY` ve `VIDEO_GUIDED_GEMINI_ENABLED=true` ayarları gerekir. Metin ve görsel modelleri `VIDEO_PROMPT_MODEL` ve `VIDEO_IMAGE_MODEL` ile değiştirilebilir. Gemini kullanımı Google hesabına aittir.

Yerel konuşma çözümü için `VIDEO_ASR_PYTHON` mevcut faster-whisper ortamının Python yolunu, `VIDEO_ASR_MODEL` yerel ağırlık klasörünü gösterir. Model çağrı sözcüklerini ve olası ek konuşmayı zaman damgalarıyla raporlar. Çıktıyı dinleyerek doğrulayın.

Yeni Fal hesabının anahtarı sunucu ortamında `FAL_KEY` olarak tutulur. `VIDEO_MODEL=happywan` ile `npm run video:prepare` komutu şema, güncel liste fiyatı ve medya araçlarını hazırlar. `VIDEO_HAPPYWAN_RESOLUTION` verilmezse 480p kullanılır. Örneğin `720p` seçildiğinde süre maliyeti o çözünürlükten hesaplanır. Yeni hesap için farklı `VIDEO_PRODUCTION_DIR` ve `VIDEO_FAL_ACCOUNT_ID` kullanın. Bu hesapla yerel canlı akışta `VIDEO_PROVIDER=fal`, `VIDEO_EXTERNAL_NETWORK=true`, `VIDEO_GUIDED_LIVE=true` ve `VIDEO_TOTAL_BUDGET_MINOR=10000` ayarları kullanılır. İlk pilot için toplam sınır daha düşük ayarlanabilir. Proje ve teklif etkin sağlayıcı hesabına bağlanır. Aynı veritabanındaki canlı proje rezervleri birlikte sayılır. `npm run video:check` modelin kendi giriş alanlarını, araçları ve HappyWan önkoşullarını sağlayıcıya çağrı yapmadan kontrol eder.

Aynı Fal hesabının BILLING anahtarı isteğe bağlı olarak `VIDEO_FAL_BILLING_KEY` alanına konabilir. Sunucu kesinleşen istekleri kimlikleriyle sorgular ve indirim sonrası bedelleri uygulamanın bütçe özetine işler. Bütçe kontrolü onaylanan rezervleri kullanmaya devam eder. [Fal Billing Events](https://fal.ai/docs/platform-apis/v1/models/billing-events)

Bu akışın 32 saniyelik kontrollü HTTP testinde model servislerinin cevapları taklit edildi ve gerçek yerel medya ölçüldü. Yeni hesapla canlı HappyWan üretimi, Türkçe konuşma içeriği ve modelin sahneye uyumu pilot incelemesine bağlıdır.

## Güncel akış: Codex + yerel RAG, İngilizce, tam 8 sn klipler

7 Aralık kullanıcı tercihi: Gemini bu yeni akışta kullanılmayacak. Codex, mevcut loadCard kaynağından D01 v0.2 + ortak kuralları seçip başlangıç görseli ve bütün video promptlarını İngilizce yazdı. Kaynak hash'i/metni ve authored tasarım tercihlerinin ayrımı d01_codex_rag_en8_source.json içinde saklanır. backend/prepare_codex_rag_video.js bu belirli authored planı yerel olarak yeniden hazırlar; model/embedding API'si çağırmaz. Tarihsel Gemini denemeleri aşağıda yalnız geçmiş olarak korunur.

Stüdyo → “RAG kaynaklı İngilizce plan · 8 saniyelik klipler” yeni girişidir. Sekiz klip, her biri tam 8 sn, toplam 64 planlanan saniye. İlk görseli kullanıcı sağlar; ilk video image-to-video, kalan yedi video son kabul edilmiş kaynak videodan extend. Her çıktı teknik kontrol ve insan kabulünden geçmeden sonraki teklif açılmaz. İngilizce grafın başlangıç ve birleşik prompt sarmalayıcıları da İngilizcedir; kaynak metinler çeviriyle değiştirilmez. Extend gönderimi tam sonraki productionPrompt'u ve gözlenen kaynak durumunu korur.

Tek isim çağrısı dördüncü klibin 6,8–8,0 saniyesinde, global bitiş 32 sn. Sonraki iki 8 sn klipte gözlem sürer: zorunlu 10 sn bölüm 32–42; 42–48 ek görünür kayıttır. Tepki zamanları senaryo hedefidir, klinik norm değildir. 7–8. klip sessiz oyun/kapanıştır. Başlangıç görseli yalnız ilk kareyi tarif eder, ilerideki küp kulesi/yönelme olaylarını içermez.

Kopyalanabilir İngilizce çıktılar outputs/codex_rag_en8_20261207/initial-image-prompt.txt, first-video-prompt.txt, all-video-prompts.txt ve tekil d01_en8_01.txt…d01_en8_08.txt. Kaynak mobil assetleri aynı ad kökünde _graph/_plan/_source.json dosyalarıdır. 24 backend ve 17 mobil test geçti; hedefli analiz temiz. Gerçek model/video üretimi doğrulanmadı, ücretli istek yapılmadı; kaynak görsel kullanıcıdan bekleniyor.

## Güncel gerçek Gemini denemesi

Chrome'da normal Sunucu/Stüdyo akışıyla yeni D01 senaryosu ve klip planı alındı. Kaynak senaryo generated-1796587968131000-1, plan generated-1796588148108000-3. Gerçek model gemini-3.5-flash-lite; 1 senaryo ve 3 plan çağrısı yapıldı. İlk iki plan mevcut çağrı/gözlem sınırlarını ihlal ettiği için reddedildi; explicit event promptu kuralı netleştirildi ve üçüncü plan yapısal doğrulamayı geçti. Doğrulayıcılar korunur. İlk karedeki boş mat/üç küp çelişkisi normal üretim metni revizyonunda yalnız initialState alanı değiştirilerek giderildi; özgün ham model yanıtı korunur. Plan henüz kullanıcı içerik veya gerçek video kabulü değildir.

İlk video clip_prep_1, 4 sn, sessizlik. Güncel planın iki promptu gerçek tarayıcıda kopyalanabildi: outputs/gemini_first_video_trial_20261206/initial-image-prompt.txt ve first-video-prompt.txt. Uygulama http://localhost:18110 üzerinde bu yeni planda açık bırakıldı. 30 backend kontrolü ve kaydedilmiş ret/başarı/revizyon tekrar doğrulaması geçti.

Fal'a gerçek, yalnız okuma amaçlı `/v1/account/billing?expand=credits` GET sorgusu 403 döndü. Bu sonuç bakiye veya üretim erişimi kanıtı değildir; bakiye okunamadı. Başlangıç görseli henüz kullanıcı tarafından sağlanmadığından Fal video üretim POST'u, approve/submit ve yeni teklif yapılmadı. Kaynak görseli kullanıcı sağlayınca aynı plandan görsele bağlı güncel somut teklif hazırlanarak tek deneme yapılabilir. Görsel üretimi Fal'a taşınmadı. Kanıtlar aynı çıktı klasöründeki trial-status.json, fal-balance-check.json ve ham senaryo/plan yanıtlarıdır.

## Önce görsel promptu, ardından ilk video promptu

Üretim planındaki kontrollü video panelinde iki ayrı yerel hazırlık alanı bulunur: “1. Başlangıç görseli promptu” ve “2. İlk video promptu”. Her alan açılarak okunabilir ve ayrı düğmeyle kopyalanabilir. Anahtar, sunucu bağlantısı, teklif veya üretim çağrısı gerekmez. İlk klip JSON liste sırasından değil grafın başlangıç sahnesinin sıralı kliplerinden seçilir.

Başlangıç görseli promptu karakter/ortam süreklilik notları, varsa görsel öneriler ve yalnız ilk klibin başlangıç durumundan oluşturulur. Eylem, bitiş durumu ve klibin video üretim promptu bu çıktıya eklenmez. Ortak notlar zaman/konuşma/sonraki klip bilgisi de içerebildiğinden, bu notlardan yalnız görünüm/ortam/kadraj alınması ve poz/nesne konumlarında başlangıç durumuna uyulması açıkça istenir. Bu bir metin hazırlığıdır; üretilmiş görselin uygunluğu ayrıca incelenmelidir.

İlk video promptu kullanıcının yüklediği görseli ilk kare olarak tanımlar ve mevcut birleşik görüntü/ses/zamanlama yönergelerini korur. Eski planda ayrı ses yönergesi yoksa tam prompt kopyalama kapalı kalır; eksiklik görünür ve mevcut video görüntü yönergesi ayrıca kopyalanabilir. Ses uydurulmaz; kaynak plan değiştirilmez. Genel klip ayrıntısındaki eski “görsel promptu” etiketi, durağan görselle karışmaması için “Video görüntü yönergesi” olarak düzeltildi. Bu hazırlık ekranı sağlayıcının gönderim sözleşmesini değiştirmez; ücretli üretim yine ayrı teklif/onay yolundadır.

Kullanım: görsel promptunu kopyala → görseli dışarıda üret → “Başlangıç görselini seç” → ilk video promptunu incele/kopyala. Fal üzerinden görsel üretimi yok. 16 hedefli Flutter testi geçti; beş dosyada analiz temiz. Gerçek uygulama/Android ve üretilmiş görsel/video kabulü bu kontrolde yapılmadı. Kanıtlar outputs/video_live_setup_20261206/prompt-preparation-{mobile,analyze}.log.

## Yerel sunucuya geçiş

Kullanıcı `31.77.69.171` sunucusunun kapandığını ve yerelde devam edileceğini belirtti. Uygulamanın varsayılan senaryo/video API adresi masaüstü/web için `http://127.0.0.1:18088`, Android emülatörü için `http://10.0.2.2:18088` oldu. SCENARIO_SERVER_URL derleme ayarı korunur. Kayıtlı eski sunucu adresleri (aynı IP'nin HTTP/HTTPS/port varyantları) yeni kod açılışında yerel varsayılana taşınır; diğer özel kullanıcı adresleri korunur. Tarihsel dağıtım dosyaları ve uzak servisler değiştirilmedi; eski IP'ye istek yapılmadı.

`UYGULAMAYI_BASLAT.ps1` yerel backend sağlık kontrolünü yapar, gerekirse ayrı yerel video backend'ini başlatır ve Flutter'a yerel adresi geçirir. Android emülatörü host loopback'i 10.0.2.2 ile kullanır. USB bağlı fiziksel Android için `adb reverse tcp:18088 tcp:18088` ve localhost derleme ayarı kullanılır. Masaüstü/web hedefi localhost kullanır. Mevcut -D01Gpu başlatma yolu değiştirilmedi. Başlatıcı PowerShell sözdizimi doğrulandı; bu görevde Android/APK/USB kabulü yapılmadı.

Yerel Node backend kontrollü oturumda **127.0.0.1:18088** üzerinde başlatıldı ve çalışır durumda bırakıldı. Sağlık 200/online; video readiness anahtarsız 401, oturum anahtarıyla 200; sağlayıcı fake. Ücretli çağrı/üretim yok. Kalıcı Windows servisi kurulmadı; yeniden başlatmak için backend altında `npm run video:start` veya normal mobil başlatıcı kullanılabilir. 18 hedefli mobil HTTP/panel testi ve hedefli iki dosya analizi geçti. Kanıtlar `outputs/video_live_setup_20261206/local-server-{http.json,mobile.log,analyze.log}`. Yeni mobil adres kodunun mevcut APK'ya geçmesi yeniden derleme/çalıştırma gerektirir.

## İlk görsel kullanıcı tarafından sağlanır

Kullanıcının son tercihi: başlangıç görseli dışarıda üretilecek ve uygulamaya yüklenecek; fal üzerinden görsel üretimi yapılmayacak. Mobil panelde “Başlangıç görselini seç” alanı ve önizleme eklendi. Önce kullanıcının seçtiği PNG/JPEG/WebP yerel sunucuya yüklenir; ardından bu görsel + ilk klibin video promptuyla teklif hazırlanır. Görsel seçilmeden mobil planlama, görsel sunucuda kayıtlı olmadan gerçek/fake ilk video teklifi engellenir. Image generation endpoint'i, otomatik görsel üretimi veya ek görsel harcaması yoktur.

Kimlik/sahiplik korumalı POST `/api/video-production/projects/:id/reference-image` multipart `image` alanını kabul eder. En fazla 8 MB; dosya imzası, gerçek decode ve boyut/en-boy oranı ffprobe/FFmpeg ile doğrulanır. Görsel içerik SHA256'sıyla kalıcı saklanır. İlk teklif `referenceImageHash` ile belirli görsele bağlıdır; orijinal baytlar sunucuda `image_url` data URI parametresine girer, telefona teklif/durum cevabında geri gönderilmez. Görsel değişikliği eski teklif ve tüketilmemiş onayları iptal eder. Dosya değişmişse gönderimden önce durur. Çalışan/sonucu belirsiz/incelemedeki veya kabul edilmiş videolu projede başlangıç görseli değiştirilemez.

Extend adımlarında `image_url` gönderilmez; yalnız son kabul edilmiş video `video_url` olur. İlk üretimde gerçek görsel zorunluluğu provider seviyesinde de kontrol edilir; eski metinden üretim teklifleri bu yoldan gönderilemez. Önceden hazırlanmış görselsiz `1ec581c7-c84e-44c8-a175-ac0738723d5b` işleminin projesi iptal edildi; teklif çıktısı CANCELLED olarak kaydedildi. Henüz kullanıcı görseli gelmedi ve yeni ücretli teklif oluşturulmadı.

Yerel komutla çalışma gerekiyorsa `npm run video:trial -- --image="C:/.../initial.png"` kullanılır. Bu komut yalnız kullanıcı dosyasını yerel olarak doğrular/yükler ve yeni teklif hazırlar; approve/submit veya görsel üretimi yapmaz. Eski iptal edilmiş teklif geçmişte saklanır ve yeni görsel için yeni proje/teklif açılır. Mobilde dosyadan seçim tercih edilen yoldur.

25 hedefli backend/paket/gerçek medya kontrolü ve 11 mobil kontrol geçti; değişen panel/test analizi temiz. Gerçek PNG ile HTTP yükleme (401/200), görselsiz teklif reddi, değişen görselde onay iptali, ilk video POST'unda tam görsel baytları ve extend POST'unda yalnız video baytları doğrulandı. Gerçek sağlayıcı çağrısı 0; test görselleri teknik fixture'dır, kullanıcının üretim görseli yerine atanmadı. Loglar `outputs/video_live_setup_20261206/user-image-{backend,mobile,analyze,preflight}.log`.

## Destek yanıtını beklemeden sınırlı ilk deneme

Kullanıcının beklemeden ilerleme tercihiyle, yalnız fiyatı sınırlandırılmış **ilk üretim** için belgeye dayalı retry/fallback kontrolü kullanılabilir hale getirildi. Sunucunun `X-Fal-No-Retry: 1` ve `x-app-fal-disable-fallback: true` başlıklarını göndermesi esas alınır. Bu, model içi davranışın deneysel doğrulaması veya sağlayıcı garantisi değildir; fallbackVerifiedAt boş ve empiricalModelVerification=false kalır. Mobil teklif bu ayrımı gösterir. Belirsiz fiyatlı/teyitsiz extend aynı istisnadan yararlanamaz; ayrı teklif/onay ve maliyet koşulları korunur. Destek e-postası ilk üretim için zorunlu değildir.

`npm run video:trial` mevcut elle yazılmış D01 örneğinin ortak oyun klibiyle, kalıcı sunucu teklifini oluşturur/yeniden açar. İlk klip özgün planıyla uyumlu olarak 6 sn, 768P; Deniz'in bir küpü alıp diğerine dokundurması, annenin sessiz kalması. Görsel/video referansı ve ek ücretli analiz yoktur. Tahmin 0,48 USD, onay rezervasyon üstü 0,54 USD; sağlayıcının sabit fiyat garantisi olarak sunulmaz. Proje sınırı tek deneme ve 54 senttir; bu onay extend/yeniden üretim için kullanılamaz. Teklif 15 dakika geçerlidir. Komut approve/submit çağırmaz; sonuç AWAITING_APPROVAL olarak kalır. Bu kısa test tam 60 saniyelik üretim kabulü değildir.

Teklif metni/kimliği: `outputs/video_live_setup_20261206/first-trial-proposal.json`. Anahtarlar dosyaya yazılmaz. Sınırlı belge politikası yalnız ilk üretimde ve bounded fiyatla çalıştığını, extend veya belirsiz fiyatı açmadığını sınayan kontrol dahil 25 backend/paket/yerel gerçek medya testi geçti; panel analizi temiz. Ücretli çağrı yapılmadı. Aşağıdaki önceki hazırlık bölümünün bütün zincir için yazılmış “canlı hazır değil” sonucu extend için geçerliliğini korur; ilk tek deneme artık ayrı onaya sunulabilir.

## Canlı bağlantı hazırlığı ve gerçek yerel medya kabulü

MiniMax H3 Max 768P için ilk üretim `minimax/h3-max/image-to-video`, gerçek uzatma `minimax/h3-max/extend-video` olarak ayrı yapılandırıldı. İlk uçta görsel verilmezse belgelenmiş text-to-video yolu kullanılabilir; yeni bir ücretli görsel üretimi otomatik başlatılmaz. İlk üretimde `prompt_expansion_mode=disabled`, extend'de `enable_prompt_expansion=false`, `output=extended`, `aspect_ratio=auto` ve güvenlik denetimi açık. Uzatma önceki videodan yapılır; bağımsız bir son-kare üretimi değildir.

`npm run video:prepare` yalnız GET ile resmi OpenAPI şemalarını, model fiyat belgelerini ve kimliği doğrulanmış fiyat API'sini okur. Model şemaları manifestte saklanır; optional/nullable alanlar, metin uzunlukları ve dizi sınırları doğrulanır. Gerçek anahtar backend/.env içinde kalır. Hazırlık `backend/video_fal_manifest.local.json` ve ayrı `backend/.env.video.local` oluşturur; mevcut oturum kimliğini/ayarlarını tekrar çalıştırmada değiştirmez. İki dosya Git tarafından dışlanır. İlk çalışma varsayılan fake ve dış üretim ağı kapalıdır.

`npm run video:check` kurulu araçları çalıştırır, gerçek model şemalarında 8 saniyelik ilk üretim/extend parametrelerini doğrular ve gönderim engellerini raporlar. Üretim veya başka bir sağlayıcı isteği yapmaz. `npm run video:start` yalnız yerel inceleme için ayrı 127.0.0.1:18088 API açar; mevcut sunucu/worker değiştirilmez. Mobilde “Sunucu hazırlığını kontrol et” aynı kimlik korumalı readiness yolunu okur. Mobil oturum anahtarı `.env.video.local` içindeki VIDEO_ACCESS_TOKENS kaydındadır; FAL_KEY mobil alana girilmez. Bu görevde kalıcı servis başlatılmadı/dağıtılmadı.

Kaynak taşıma `VIDEO_SOURCE_TRANSPORT=inline`: kabul edilmiş yerel videonun SHA256'sı doğrulanıp MP4 data URI'si olarak **onaylanan teklifin sunucu parametrelerine** eklenir. Her gönderimde bağımsız görsel yerine gerçek kaynak video gider. Bunun için herkese açık sunucu/TLS alanı veya geçici CDN bağlantısı gerekmez. 50 MB kaynak sınırı uygulanır. Tam parametreler sunucuda değişmez kalır; kaynak video baytları mobil teklif/durum yanıtlarında yeniden gönderilmez. Bozuk/değişmiş kaynak tekliften önce reddedilir. Parametre/model sözleşmesi değişmişse onay harcanmadan ve rezervasyon ayrılmadan gönderim reddedilir. Eski bir işin sonucu fiyat yenilenince kaybolmaz; sonuç yolu teklifte dondurulur.

FFmpeg ve ffprobe **9.1 essentials** proje içindeki `outputs/video_tools/verified` altına kuruldu. [Gyan dağıtımının](https://www.gyan.dev/ffmpeg/builds/) 36.671.021 baytlık 7z paketi yayınlanan SHA256 ile eşleşmeden çalıştırılmadı. Standart indirme bu ortamda yavaş kaldığından HTTP Range parçaları doğrulanıp birleştirildi; birleşik arşivin SHA256 kontrolü geçti. Binary yolları `outputs/video_tools/paths.json`; sistem PATH'i değiştirilmedi. Başka makinede VIDEO_FFMPEG/VIDEO_FFPROBE mutlak yolları kullanılabilir.

Gerçek yerel kabul `backend/test/video_media_real.test.js`: FFmpeg ile sesli hareketli test çizelgesi oluşturuldu; 8 sn kaynak + başında 1,625 sn örtüşme bulunan 9,625 sn devam parçası birleştirildi ve ffprobe **16,000 sn / 24 FPS / tek ses kanalı** ölçtü. Donmuş dosya, bozuk dosya ve uyumsuz ses kanalının reddi geçti. Gerçek HTTP adaptörünün kontrollü cevapları ve gerçek MP4 dosyalarıyla ilk üretim → denetim → kabul → inline kaynaklı extend → yeniden denetim → kabul zinciri 16 saniyeye ulaştı. Bu testte sağlayıcıya gerçek ağ çağrısı yapılmadı; davranış kanıtı test çizelgesidir, klinik/GPU doğrulaması değildir.

### Ücretli üretim için henüz doğrulanmamış iki koşul

1. Model bazında fallback davranışı: fal genel belgesi başlığın uygulamaya iletildiğini söylüyor. `X-Fal-No-Retry: 1` ve `x-app-fal-disable-fallback: true` gönderiliyor; ancak bu iki MiniMax ucunun başka modele geçmeyeceğine dair model bazında teyit yok. Manifestte fallbackVerifiedAt bilerek boş bırakıldı; gönderim engeli kaldırılmadı.
2. Extend üst bedeli: [resmi extend fiyat belgesi](https://fal.ai/models/minimax/h3-max/extend-video/llms.txt), 768p için 0,08 USD/üretilen saniyeye **referans token ücreti** eklendiğini söylüyor. 4.096 token dahil; fazlası 1.000 token başına 0,02 USD. Kaynak video tokenları [referans fiyat ayrıntılarına](https://fal.ai/models/minimax/h3-max/reference-to-video) göre en-boy oranı, kare sayısı ve paketlemeye bağlı; süre başına sabit çarpan yalnız yaklaşık. Fiyat API'si iki uçta da temel 0,05 USD/saniye döndürüyor; bu 768p toplam bedeli değildir. Kaynak tokenlarının güvenilir üst sınırı doğrulanmadan extend fiyatı bounded=true yapılmadı ve ücretli teklif engelleniyor.

İlk 8 sn üretimin yalnız bilinen çıktı fiyatı 0,64 USD; modelin belgelenmiş yaklaşık 0,7 sn fazlalığı için yerel rezervasyon üstü 0,70 USD olarak hesaplanır. Bu bir onaylanmış işlem teklifi veya sağlayıcı sabit fiyat garantisi değildir. Extend referans bedelini dışarıda bırakarak “60 saniye 4,80 USD” hesabı yapılmamalıdır. Net maliyet/fallback teyidi gelmeden kullanıcının kredi yüklemesi veya ücretli çağrı yapılması önerilmez. Fiyatlar 24 saatlik hazırlık kaydından sonra yenilenmek zorundadır; her teklif yine 15 dakikada sona erer.

Sağlayıcıdan teyit için hazır sorular (gönderilmedi): “768P, output=extended, enable_prompt_expansion=false ile H3 Max extend'de kaynak video referans tokenlarının üst sınırı işlemden önce nasıl hesaplanır; kaynak videonun tamamı mı, son bağlamı mı sayılır? Bu iki uç x-app-fal-disable-fallback=true başlığını uygulayarak farklı model/fatura yoluna geçişi kapatıyor mu?”

Sonuç: **medya araçları ve gerçek yerel medya akışı hazır; canlı ücretli gönderim henüz hazır değil.** `readiness.json` bunu readyForPaidSubmission=false olarak raporlar. 24 hedefli backend/paket/gerçek medya testi ve 11 mobil testi geçti; mobil analiz temiz. Tam backend 241/242: daha önce raporlanan `scenario_multi_generation.test.js:129` D01/D02 fixture hatası sürüyor; bu görev ayrı senaryo sözleşmesini değiştirmedi. Yerel HTTP readiness sorgusu anahtarsız 401, oturum anahtarıyla 200; ücretli çağrı 0. Kanıtlar: `outputs/video_live_setup_20261206/{readiness.json,http-readiness.json,local-media-evidence.json,prepare.log,preflight.log,tests.log,mobile.log,analyze.log,all-backend.log}`. Commit/push/dağıtım yapılmadı.

## Her üretim ve extend sonrası zorunlu denetim

Güncel akış: ilk video üretimi → CHECKING (yerel teknik denetim) → REVIEW_REQUIRED (davranış/geçiş incelemesi) → ACCEPTED → yeni teklif ve tek kullanımlık onay → son kabul edilmiş **videodan extend** → CHECKING. Son kareden bağımsız yeni video üretimi extend yerine kullanılmaz. Teknik ve insan incelemesi tamamlanmadan sonraki teklif oluşturulamaz.

`backend/video_inspection.js` her sonuç için ayrı kimlik, kaynak sürüm/hash, çıktı hash'i, hedef eylem, önceki gözlenen durum ve kontrol bulgularını kaydeder. Dosya bütünlüğü (canlı medyada), çözümleme, FPS/boyut/ses bilgileri, gerçek ek süre, donma ve kaynak sürüm kontrol edilir. Extend sırasında kaynakla FPS/boyut/ses kanalı uyumu da aranır. Teknik başarısızlıkta çıktı BLOCKED kalır; insan onayı bu hatayı geçersiz kılamaz. FFmpeg hata toleransı kapatıldı; çözümleme/montaj hatası sonsuz RUNNING yerine denetlenebilir başarısız çıktı olarak saklanır.

Otomatik teknik denetim davranışı doğrulamış sayılmaz. Olay sırası, karakter/nesne konumları, ortam, ses–tepki ilişkisi, tekrar ve extend sınırındaki hareket/ses devamlılığı zaman damgalı insan kanıtı ister. Her kabul mevcut denetim kimliğine bağlıdır; başka videonun veya eski denetimin onayı kullanılamaz. Yeni olayın kanıtı eklenen bölümde bulunmalıdır. Extend için önceki kabul edilmiş bölümün korunduğu ayrıca onaylanır ve geçişin iki tarafını kapsayan kanıt kaydı gerekir. Yalnız yeni teklifin sıradaki eylemi tamamlanmış sayılabilir; ilerideki olaylar topluca tamamlanamaz.

CHECKING sonucu ve medya kalıcıdır. Denetim sırasında süreç kesilirse kayıtlı çıktı tekrar denetlenir; sağlayıcıya yeni üretim veya sonuç indirme çağrısı yapılmaz. Düşük güvenli/başarısız insan değerlendirmeleri ayrı geçmişte saklanır; kabul işleminin geri alınması bu notları silmez. “Notları kaydet / incelemede tut” kararı kaydı açık bırakır ve sonraki extend'i kilitler. Reddedilen uzatma ana videoyu değiştirmez; yeni teklif aynı kabul edilmiş kaynaktan ve aynı eksik olaydan hazırlanır, yeniden ücretli işlem için yeni onay gerekir.

Mobil ekran açıkken yalnız RUNNING/CHECKING durumları otomatik takip edilir; inceleme/ret/kabul/iptalde takip durur. Bu takip yeni üretim başlatmaz. İncelemede beklenen eylem, teknik bulgular, kayıtlı notlar ve extend sınırına gitme düğmesi bulunur. Teknik başarısızlıkta kabul düğmesi kapalıdır.

Bu düzenlemenin kontrolleri: **22 backend/paket testi ve 11 Flutter testi geçti**, değişen iki mobil kaynak ve iki test dosyasının analizi temiz. Denetimden önce devam engeli, her videoya ayrı denetim, çökme sonrası ağsız denetim devamı, düşük güven/notların yeniden açılışı, eski denetim reddi, geçiş kanıtı zorunluluğu ve otomatik polling'in incelemede durması sınandı. Loglar: `outputs/video_inspection_{backend,mobile,analyze}_20261206.log`.

Bu sonuçlar kontrollü testlerdir; canlı üretim, gerçek video/FFmpeg kabulü veya GPU davranış analizi değildir. Genel otomatik VLM/D01 worker bağlantısı eklenmedi; davranış/geçiş kararı açık insan incelemesidir. Canlı sağlayıcı kapalı kaldı; harcama, dağıtım ve commit yapılmadı. Eski, denetim kimliği bulunmayan kabul kayıtları otomatik güvenilir sayılmaz; bunlardan yeni extend onayı kullanılamaz.

## Depo ve mevcut akış

Ana kopya `C:\Projeler\Norogelisim\mobil_rag_223bc7d`; AGENTS.md bunu belirtiyor. Yerel dal `entegrasyon`, HEAD `8298ea1ec04fc51485f1d287b8a6a52dd9a415b4`. GitHub `entegrasyon` dalı 6 Aralık salt okuma `git ls-remote` kontrolünde aynı committeydi. Yerelde çok sayıda önceden yapılmış değişiklik bulunuyor; bunlar korunmuştur. Başlangıç çalışma klasörü `videolar/video` boştur, yeni uygulama buraya kurulmadı.

Gerçek mevcut prompt örneği `mobile_skeleton/assets/scenarios/d01_clip_plan.json` içindeki `d01_oyuna_devam_01.productionPrompt`: annenin yalnız bir kez Deniz demesi ve çocuğun küpü bırakıp oyununu sürdürmesi. `voiceoverInstructions` ayrı alan olarak korunur. `PlannedClip` modeli ve `ClipProductionPlanScreen` bu sözleşmeyi tüketir. `scenario_staged_generation.js` / `scenario_clip_generation.js` planı üretir; bu sözleşmeler değiştirilmedi.

Yeni akış: plan ekranı → VideoProductionPanel → kimliği doğrulanmış `/api/video-production` → SQLite değiştirilemez teklif → ayrı onay → atomik onay tüketimi/bütçe rezervasyonu → tek queue POST → GET ile sonuç → kalıcı medya → ölçüm + zaman damgalı insan incelemesi → kabul edilmiş ana sürüm → yalnız sıradaki eksik olay için yeni teklif. Yeniden açılış yalnız kayıtlı projeyi okur. Dallar ayrı projelerdir; alternatif dalların süreleri toplanmaz.

## Eklenen dosyalar

- `backend/video_production.js`: proje, teklif, onay, işlem, maliyet, iptal ve sürüm kayıtları. SQLite WAL + BEGIN IMMEDIATE; tek kullanımlık onay. Tahmin, rezerve üst sınır ve doğrulanmış harcama ayrıdır. Belirsiz veya reddedilmiş işlemde rezervasyon otomatik iade edilmez. Son kabul edilmiş sürüm ret sırasında korunur.
- `backend/video_fal_provider.js`: fake/gerçek ayrımından bağımsız fal HTTP adaptörü; queue submit/status/result, POST tekrarı yok, `X-Fal-No-Retry: 1`, `x-app-fal-disable-fallback: true`. İmzalı webhook endpoint'i açılmadı; yalnız GET polling kullanılır. Medya yalnız HTTPS fal.media alanlarından, yönlendirmesiz ve boyut sınırlı indirilir.
- `backend/video_runtime.js`: sunucuya ait model/schema/fiyat manifesti, kapalı varsayılan ağ, süreli imzalı kaynak video URL'si, indirme/montaj/inceleme bağlantısı. Manifest değişikliği eski teklifin model sürümünü geçersiz kılar.
- `backend/video_media.js`: ffprobe gerçek süre/FPS/boyut/ses, FFmpeg çözümleme/donma kontrolü, devam parçasındaki örtüşmeyi çıkaran görüntü/ses montajı. Tam video tekrar kaynak videoya eklenmez. Tekrar ve geçiş için ayrıca insan kanıtı gerekir.
- `mobile_skeleton/lib/widgets/video_production_panel.dart`: planlama, kayıtlı işe dönme, teklif, onay, gönderim, polling, iptal ve kabul edilmiş klip aktarımı. Anahtar yalnız bellekte; kayıtlı proje kimliği SharedPreferences'ta.
- `mobile_skeleton/lib/widgets/video_production_review.dart`: gerçek medya önizlemesi, olay/konum/süreklilik, kanıt zamanları, güven ve ayrı davranış/teknik kontroller. Düşük güvende inceleme bekler. Kabul edilen ek aralıklar graf kliplerine ayrılır; uzun ana video her klibe topluca bağlanmaz. ClipVideoStore mevcut kullanıcı eşlemesini değiştirmez.
- `backend/server.js`, `backend/Dockerfile`, `clip_production_plan_screen.dart`: mevcut uygulama bağlantıları. Docker kontrolünde önceki yerel senaryo değişikliklerinin eksik runtime dosyaları da pakete eklendi; paket kontrolü geçti.

## Güvenli yerel kullanım

Node 24 gerekir. Yeni API varsayılan kapalıdır. Fake deneme için sunucu sürecine `VIDEO_PRODUCTION_ENABLED=true`, yazılabilir mutlak `VIDEO_PRODUCTION_DIR` ve `VIDEO_ACCESS_TOKENS` verilir. Sonuncusu sunucu yönetimli kullanıcı kimliği → en az 24 karakterlik ayrı oturum anahtarı JSON eşlemesidir. Gerçek anahtarları repoya veya rapora yazmayın. Mevcut TEAM_ACCESS_KEY model/video kullanıcısının kimliği sayılmaz; yeni yollar kendi kimlik kontrolünü geliştirme kipinde de uygular. Bu görev çalışan servis ayarlarını değiştirmedi.

Mobilde klip planındaki alandan oturum anahtarı, yol, senaryodaki karakter/ortam ve proje maliyet sınırı girilir. Sınır işlem onayı değildir. “Planla” üretim göndermez. “Yalnız bu teklifi onayla” yalnız teklif kaydını onaylar; gönderim ayrı düğmedir. Sonraki uzatma yeniden teklif ve onay ister. Varsayılan fake sağlayıcı video veya GPU ölçümü uydurmaz; sonucu teknik kabulden geçemez.

Canlı için ayrıca `VIDEO_PROVIDER=fal`, `VIDEO_EXTERNAL_NETWORK=true`, `FAL_KEY`, `VIDEO_FAL_MANIFEST`, `VIDEO_PUBLIC_BASE_URL` (HTTPS), `VIDEO_MEDIA_SIGNING_KEY` (en az 32 karakter), `VIDEO_FFMPEG`, `VIDEO_FFPROBE` gerekir. Medya araçlarının dosyaları yoksa canlı başlatma reddedilir. Uygulama bunları kendiliğinden ayarlamaz. Manifest örneği bilerek geçersizdir; model seçimi veya fiyat teklifi değildir.

Her generate/extend yeteneğinin resmi endpoint şeması, min/max ek süre, extend giriş sınırı, ses, sonuç yolu, full/continuation çıktı ve örtüşme davranışı ayrı doğrulanmalıdır. Manifestte `sourceParameter`, `durationParameter`, `parameters`, `schema`, `resultPath`, `maxInputSeconds` gerçek modele göre verilir. Bu ilk şema doğrulayıcı açık object/array/string/number/integer/boolean, required, enum ve sayı sınırlarını destekler; daha karmaşık şema için adaptör genişletilmeden canlı açılmamalıdır. Görsel/ses/ücretli analiz için doğrudan alternatif sağlayıcı yolu eklenmedi; ilk video onayı bu işlemlere taşınamaz.

Fiyat USD sent olarak yuvarlanır. `basis`: request, addedSeconds veya outputSeconds; full-video çıktısında kaynak süreyi de faturalayan model outputSeconds kullanmalıdır. `bounded=true`, güvenilir alt/üst birim bedeli, `pricedAt` ve `expiresAt` olmadan gönderilemez. Bu uygulama üst sınırı sağlayıcının sabit fiyat garantisi olarak sunmaz. Modelin fallback başlığını gerçekten uyguladığı doğrulanmadan manifest onaylanmamalıdır.

SUBMITTING sırasında çökme veya yanıt kaybı görünümde SUBMISSION_UNKNOWN olur; aynı POST tekrarlanamaz. Otomatik uzlaştırma/yeniden deneme yoktur. Sağlayıcı request ID/kayıtlarıyla belirsizlik çözülmeden yeni işlem oluşturulmaz. İptal yalnız sonraki gönderimleri kapatır; başlamış işin durması veya ücret iadesi vaat edilmez.

## Doğrulama ve gerçek sınırlar

- 16 hedefli backend/paket kontrolü geçti: yetkisiz/eskimiş/değişmiş teklif, iki bağlantılı aynı işlem yarışı, yanıt kaybı ve yeniden başlatma, yeni uzatma onayı, düşük güven, ret sonrası sürüm koruma, maliyet/deneme sınırı, full/örtüşmeli süre hesabı, sahte anahtar ile kapalı ağ, HTTP kimlik kapısı.
- Kontrollü sağlayıcıyla 8 ayrı teklif/onay ve gözlem kabulü üzerinden **64 simüle saniye** tamamlandı. Kontrollü teknik ölçümler test fixture'ıdır; bu gerçek 64 saniyelik video değildir. Varsayılan fake'in video yokken kabul edilemediği ayrıca sınandı.
- 8 Flutter kontrolü geçti: yeni panelde plan/onay/gönderim ayrımı ve yeniden açılış salt okuma; mevcut plan ekranı kontrolleri. Değişen 4 mobil kaynak/test dosyasında statik analiz temiz.
- Tam backend koşusu ilk kontrol anında 232 testten 231 geçti. Değiştirilmeyen `test/scenario_multi_generation.test.js:129` fixture'ı aynı D01 çağrı sahnesine D02'yi de bağladığı için mevcut `validateD01Observation` tarafından reddediliyor. Bu görev bu ayrı senaryo sözleşmesini veya fixture'ı gevşetmedi. Sonradan eklenen 2 video testi hedefli koşuda geçti.
- Loglar: `outputs/video_bridge_{targeted,backend,mobile,analyze}_20261206.log`.

Mevcut GPU yapısı `backend/d01_worker.js`, `d01_worker_transport.js`, `d01_pilot_jobs.js` ve `research/d01/fast_cli.py`, `automatic_call.py`, `stride4_tracking.py` üzerinden çalışır. CURRENT_STATE'deki 21 Kasım gerçek kabulünde görüntüde 21 6D çağrısı/3.759 CUDA düğümü, seste cuda/int8_float16 kaydı bulunur. Bunlar önceki ölçümlerdir; bu görevde yeniden çalıştırılmış gibi sunulmaz. Head pose tüm sahne davranışını doğrulamaz. Yeni gerçek video üretilmediği için bu köprüden GPU'ya yeni video gönderimi ve CUDA ölçümü yapılmadı; davranış değerlendirmesi şu an açık insan kanıtı üzerinden yürür. Genel yerel VLM/GPU davranış denetçisi ve D01 worker'a bu ekrandan otomatik analiz gönderimi henüz bağlı değildir.

Gerçek fal çağrısı, gerçek medya indirme/FFmpeg montajı, gerçek videodan kabul/uzatma ve Android native önizleme/klip aktarımı uçtan uca sınanmadı. FFmpeg/ffprobe PATH'te bulunmadı; araç/model kurulumu yapılmadı. Teklif/onay testleri bu doğrulamaların yerine geçmez. Sağlayıcıdan doğrulanmış maliyet henüz alınmadı; canlı adaptör bunu uydurmaz, alan doğrulanmamış kalır. Gerçek ilk teklif için model/schema/fiyat/fallback doğrulaması tamamlanmalı, ardından kullanıcı belirli teklifin tutarını ayrıca onaylamalıdır. Bu görev metni harcama onayı değildir.

Resmî belgeler bu çalışma sırasında salt okunarak kontrol edildi:

- [fal queue submit: retry/fallback başlıkları](https://fal.ai/docs/api-reference/inference-api/queue/submit). Fallback başlığı uygulamaya iletilir; tüm modeller için garanti değildir.
- [fal fiyat birimleri](https://fal.ai/docs/documentation/model-apis/pricing). Fiyatlar model ve birime bağlıdır; genel sabit fiyat kullanılmadı.

Commit, stage, push, dağıtım veya ücretli sağlayıcı çağrısı yapılmadı; anahtar değerleri okunmadı/yayımlanmadı.
