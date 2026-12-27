# HappyWan araştırması ve 100 USD bütçeyle ilerleme önerisi

Araştırma tarihi: 11 Aralık 2026. Kapsam: resmi model/API belgeleri, herkese açık OpenAPI şemaları, fiyat hesabı ve mevcut uygulama kodunun salt okunur incelemesi. Yeni hesaba bağlantı, anahtar değişikliği, ücretli üretim, model kalite deneyi veya otomasyon uygulaması yapılmadı. Kullanıcının son talimatı önce araştırıp sonra karar vermektir; aşağıdaki çalışma sırası ve bütçe dağılımı öneridir.

## Sonuç

HappyWan tek istekte 45 saniyeye kadar üretim destekliyor. Bu proje için araştırılmaya değer: önceki kısa-klip/extend yaklaşımında biriken kaynak-video maliyetini ve klip sınırlarının sayısını azaltabilir. Ancak bu özellik, 45 saniye boyunca doğru kavrama, sabit işaret hedefi, anlaşılır Türkçe ve doğru davranış zamanlamasının gerçekleşeceğini kanıtlamaz. Kendi sahnemizde ücretli pilot yapılmadan kalite bakımından MiniMax'ten daha iyi olduğu söylenemez.

İlk öneri: kısa ve ölçülebilir 480p/720p pilotlardan sonra uygun senaryoyu tek 32–45 saniyelik istekle üretmeyi denemek; extend/edit'i gerektiğinde kullanmak. Süreyi sırf model 45 saniye destekliyor diye doldurmamak.

## Doğrulanan API yetenekleri

Fal'ın indirilen OpenAPI şemalarında duration, 2–45 arası tamsayı veya null kabul ediyor. Uygulamada maliyeti ve zamanlamayı kontrol etmek için açık süre kullanılmalı. Güncel çözünürlük enum'u 480p,720p,1080p; varsayılan1080p olduğundan her gönderimde çözünürlüğü açık seçmek gerekir. Ses açılıp kapatılabilir. Bu kontroller gerçek üretim deneyi değildir. Kaynak: [Fal image-to-video API](https://fal.ai/models/alibaba/happy-wan/image-to-video/api).

| Yol | Projede olası kullanım | Önemli fark |
| --- | --- | --- |
| image-to-video | Sağlanan ilk görselden tek uzun sahne | İlk/son kare girdileri vardır; ana başlangıç adayı |
| text-to-video | Görselsiz keşif | Kimlik/kadrajı kullanıcı görseliyle sabitleyen mevcut tercihin doğrudan karşılığı değildir |
| reference-to-video | Kimlik, ortam veya ses referansları | Referans görsel, ilk kareyi aynen kilitlemekle aynı kavram değildir |
| extend-video | Kabul edilmiş videodan devam | Yalnız yeni parçayı döndürür; kaynakla yerelde birleştirilir |
| edit-video | Var olan videoda düzenleme | Çıktı kaynak uzunluğunu izler; küçük düzeltme isteği otomatik olarak küçük fatura anlamına gelmez |

Fal extend belgesi kaynak ve ek referans videoların toplamını en fazla45sn olarak tarif ediyor. Uzatılmış ana video45sn'yi aşarsa tam ana dosyayı tekrar kaynak verme varsayımı yapılamaz; ayrı kaynak penceresi ve tam ana video bağının doğrulanması gerekir. Mevcut araştırma bunu canlı olarak sınamadı. Kaynaklar: [extend API](https://fal.ai/models/alibaba/happy-wan/extend-video/api), [edit API](https://fal.ai/models/alibaba/happy-wan/edit-video/api).

İndirilen Fal şemalarında seed alanı yok. Aynı promptun tekrar çalıştırılması aynı çıktıyı garanti etmez. Kontrolsüz tekrarları modelin öğrenmesi olarak yorumlamamak gerekir. Girdi aktarımı için Fal belgeleri data URI ve URL açıklıyor; mevcut inline yöntemin HappyWan'da gerçekten işlediği pilotta ayrıca kontrol edilmelidir.

## Fiyat, kampanya ve kaynak maliyeti

Fal endpoint belgeleri aşağıdaki liste fiyatlarını ve %50 kampanyayı yayımlıyor. Güncel image-to-video,extend-video ve text-to-video sayfalarındaki bitiş14Ocak2027 00:00UTC. Genel tanıtım sayfası ise ilk7gün ifadesini koruyor; dış fiyat karşılaştırmalarında14Aralık tarihi görülebiliyor. Uç noktaya özel güncel belge öncelikli alınmalı, yeni hesabın gerçek tarifesi gönderimden önce doğrulanmalı. Yeni hesabın kampanya uygunluğu/bakiyesi bu araştırmada doğrulanmadı. Kaynaklar: [I2V fiyat/kampanya](https://fal.ai/models/alibaba/happy-wan/image-to-video), [extend fiyat/kampanya](https://fal.ai/models/alibaba/happy-wan/extend-video), [genel tanıtım](https://fal.ai/happy-wan).

| Çözünürlük | Liste USD/sn | %50 kampanya USD/sn | 10sn kampanya | 45sn kampanya | 45sn liste |
| --- | ---: | ---: | ---: | ---: | ---: |
| 480p | 0,05 | 0,025 | 0,25 | 1,125 | 2,25 |
| 720p | 0,10 | 0,05 | 0,50 | 2,25 | 4,50 |
| 1080p | 0,20 | 0,10 | 1,00 | 4,50 | 9,00 |

Bunlar belge fiyatından yapılan hesaplardır; hesap ekstresi değildir. Ek referans-video süreleri, yeniden denemeler, diğer API'ler ve vergiler dahil değildir. Sent cinsinden rezerv tutulurken kesir yukarı yuvarlanmalıdır:1,125USD için en az113cent. Kampanya sona ererse yeni teklifler güncellenmelidir; indirimli sınırsız/fiyatı belirsiz onay taşınmamalıdır.

Extend/edit/reference-to-video yollarında çıktı saniyesinin yanında kaynak/referans-video saniyesi de faturaya katılır. Görsel ve ses referansları için bu belgelerde ek ücret belirtilmiyor. Yerel ses susturma/kırpma sağlayıcı üretim çağrısı değildir.

720p ve %50 kampanya varsayımıyla:

| Yaklaşım | Faturalanan saniye hesabı | Tahmini USD |
| --- | --- | ---: |
| Tek45sn image-to-video | 45 | 2,25 |
| 15sn ilk üretim+15sn extend+15sn extend | 15+(15+15)+(30+15)=90 | 4,50 |
| Var olan45sn videoyu45sn çıktı olarak edit etme | 45+45=90 | 4,50 |

Bu karşılaştırma yalnız faturalama yapısıdır. Tek uzun çıktının kabul oranı daha düşük çıkarsa kullanılabilir video başına maliyet tersine dönebilir. Esas ölçüm: bütün denemelerin toplam maliyeti / kabul edilen kullanılabilir saniye. Yanlış sonucu uzun üretmeye devam ederek düzeltmeye çalışmak bütçeyi verimsiz tüketebilir.

## Prompt yaklaşımı

Resmi üretici rehberi; kimlik/ortam, varlıkların rolleri, eylem sırası, kamera, ses ve kısıtların açık yazılmasını öneriyor. Bu projede tek kesintisiz çekim, sabit kadraj, görünür yüzler/eller/oyuncaklar ve kısa diyalog zamanları esas alınmalı; pazarlama örneklerindeki çok çekimli sinematik kurgu doğrudan kopyalanmamalı. Kaynak: [Alibaba prompt rehberi](https://docs.modelstudio.console.alibabacloud.com/en/model-studio/happywan-video-generation-prompt-guide).

- Planlama olayları ile sağlayıcı isteği ayrılmalı: 8sn'lik mantıksal olayların birkaçını tek uzun istek kapsayabilir. Böylece olay kanıtları ve zamanları korunurken her olaya ayrı extend ücreti ödenmez.
- Uzun prompt; başlangıç durumu, nesne/kişi kimlikleri, zaman sıralı eylemler, kamera/görünürlük ve tam konuşma metni olarak yapılandırılabilir. Aynı talimatları çelişen bloklarda tekrarlamamak gerekir.
- İki davranış için tam gözlem pencereleri, eski uyaranlar-arası-en-fazla8sn tercihiyle otomatik olarak birleştirilemez. Önceki kısa planda ilk pencere kısmi kalmıştı. Kullanıcı zamanlama seçimini araştırma sonrasına bıraktı; yeni zamanlama burada kabul edilmiş sayılmaz.
- audio=false taslakları el/nesne/kadrajı test etmek için uygun olabilir; gerçek çağrı-tepki pilotunda duyulur tek çağrı ayrıca sınanmalıdır. Ses kapatılıp sonradan eklenmesi tek başına doğru dudak eşleşmesini sağlamaz.
- Türkçe üretim, tek sözcük sayısı ve doğru hedefe işaret bu sahne için henüz doğrulanmadı. Modelin çok dilli tanıtımı bunların garantisi değildir.
- Başlangıç görselini kullanıcının sağladığı önceki tercih değişmedi. Yeni görsel üretimi veya Gemini kullanımı bu araştırmayla açılmadı.

## 100 USD için önerilen pilot ve harcama düzeni

100USD yükleme planı, yüklenmiş bakiye veya tamamını harcama onayı değildir. Önerilen dağılım: en fazla10USD pilot; sonuçlara göre70USD üretim;20USD yedek. Pilot başarısızsa sırf ayrıldı diye10USD'nin tamamını tüketmek gerekmez. Dağılım henüz uygulanmadı.

1. Aynı referans görselde kısa480p el-küp/kadraj denemesi; belirsizlikte sınırlı ikinci örnek.
2. Aynı sahnenin720p karşılığı; yüz/el okunabilirliğini ve nesne temasını karşılaştırmak.
3. Kısa Türkçe tek-sözcük/ses ve dudak denemesi. Bu kısa teknik ses testi tam D01 gözlem denemesi olarak etiketlenmez.
4. Ancak önceki basamaklar kabul edilirse iki uyaranlı tek32–45sn istek. Gözlem zamanlaması ve hedef toplam süre önce kararlaştırılır.
5. İlk uzun çıktı sonunda kayıt: deneme bedeli, kullanılabilir saniye, kadraj/el/nesne hataları, fazladan konuşma, çağrı/tepki aday zamanları ve inceleme kararı.

Örnek pilot paketi: iki10sn480p motor denemesi+iki10sn720p karşılığı+iki10sn480p ses denemesi+bir40sn720p uzun örnek. Kampanya hesabıyla yaklaşık4,00USD, listeyle8,00USD; referans video kullanılmayan ve her isteğin bir kez üretildiği varsayımıdır. Bu bir gönderim planı/onayı değildir. Önceki32sn MiniMax üretiminin9,62USD ön hesabı başka model ve akıştır; HappyWan kalite tasarrufu ölçümü sayılmaz.

## Mevcut uygulamada bulunanlar ve gereken değişiklikler

İncelenen depo HEAD:2a2811e. Çalışma başlangıcında Git durumu temizdi. HappyWan için prepare_video_live.js içinde ön profil zaten bulunuyor: start_image_url, continuation çıktısı, kaynak dahil fiyat ve45sn sınırı tanımlı. Bu araştırmada yazılmış yeni entegrasyon veya canlı kabul değildir.

| Alan | Gözlenen mevcut durum | Otomasyon için gerekli çalışma |
| --- | --- | --- |
| Model/süre | HappyWan ön profili var; mobil PlannedClip ve backend senaryo girdisi en fazla8sn; mobil sonraki teklif 8sn sabit | Mantıksal olay ile üretim isteğini ayıran, modele göre uzunluk seçen katman |
| Bir istekte olaylar | İşlem tek eventId'ye bağlı; kabul bir seferde yalnız bir tamamlanmış olay ekleyebiliyor | Çok olaylı tek üretim ve olay başına zamanlı kanıt sözleşmesi |
| Prompt üretimi | Codex+RAG hazırlık komutu belirli yazılmış örneği üretiyor | Kullanıcının farklı senaryolarını modelden bağımsız doğrulayan genel prompt derleyici; statik örnek genel LLM değildir |
| Hesap değişimi | Sağlayıcı anahtarı sunucu ortamından okunuyor; teklif yeni hesap/credential revizyonuna bağlanmıyor | Yeni hesabı ayırma; eski onayların yeni hesapla tüketilmesini engelleme; anahtarı gizli tutma |
| Bütçe | Proje bazlı rezerv ve deneme sınırı mevcut | Bütün projelerde aynı100USD çalışma bütçesini atomik paylaşan kayıt; eşzamanlı işlerde toplam sınır; belirsiz tahsilatı koruma |
| Kullanıcı onayı | Her işlem için değişmez teklif ve tek onay var | Tam otomasyon için ayrıca tanımlanmış sınırlı çalışma onayı; değişmez alt teklifler, model/hesap/toplam/tekrar sınırları |
| İnceleme | Teknik kontroller var; görsel/davranış kabulü elle giriliyor | FFmpeg+ASR+uygun görüntü analizleri; belirsiz/hatalı çıktıyı otomatik başarı saymadan durdurma |
| Ses/kırpma | Önceki örneklerde çıktılara özel yerel betikler kullanıldı | Tekrar kullanılabilir yerel işlem ve ham/türev dosya kaydı |
| Dayanıklılık | Kalıcı kuyruk/işlem ve tek POST koruması mevcut | Sınırlı otomatik iş düzenleyici; yeniden açılışta kayıttan devam, otomatik ücretli tekrar yok |
| API çıktısı | HappyWan extend yalnız yeni parçayı döndürüyor; mevcut continuation montaj yolu var | Gerçek model çıktısında süre/FPS/ses/örtüşme ve kaynak koruma kontrolü |

Koddaki somut noktalar: backend/prepare_video_live.js; backend/video_runtime.js; backend/video_fal_provider.js; backend/video_production.js; backend/scenario_input_generation.js; backend/scenario_clip_generation.js; mobile_skeleton/lib/models/scenario_clip_plan.dart; mobile_skeleton/lib/widgets/video_production_panel.dart.

Genel otomasyon hedefi: senaryo+onaylı görsel → RAG/olay doğrulaması → modele uygun üretim planı → toplam fiyat/bütçe kaydı → kullanıcı tarafından sınırları onaylanmış çalışma → kuyruk → indirme → teknik/ses/görsel denetim → gerekirse kayıtlı yerel temizlik → çıktı ve inceleme raporu. Yalnız teknik kontrollerle her davranışın otomatik doğrulandığı söylenemez. Yeni hesap/bütçe onayı ve küçük pilot olmadan bu akışın gerçek üretimi açılmamalı.

## Karar ve sonraki aşama

Araştırma sonucu: HappyWan pilotuna geçmek makul;45sn özelliği gerçek API desteğidir. Öncelik tek uzun üretimin fizibilitesidir.45sn sürekli extend zorunluluğu veya kalite başarısı anlamına gelmez. Sıradaki kararlar: yeni hesabın etkin fiyatı; pilot kapsamı; onaylı başlangıç görseli; gözlem zamanlaması; toplam ve deneme başına harcama sınırları. Bunlar araştırma sonrasında kullanıcıyla netleştirilecek.

Kanıtlar: outputs/happywan_research_20261211 altındaki herkese açık llms.txt/OpenAPI kopyaları ve research-summary.json. Ücretli çağrı0; eski/yeni API anahtarı değişikliği0; çalışan servis değişikliği0. Uygulama/backend kaynak kodu bu aşamada değiştirilmedi. Stage/commit/push/dağıtım yok.
