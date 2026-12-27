# İki üretim çağrısı ve kodla plan — yerel kontrollü uygulama

Normal giriş: Ana Panel → Simülasyon ve Eğitim → Sunucu → alternatifli anlatı
ve süre hedefi → Senaryo üret. 120–180 sn seçimi artık ilk formun süre/klip
hedefleri altında yapılandırılmış ayardır (120–180 içindeki hedeflerde).
150 sn tercih edilen hedeftir; kapasite yalnız kabul aralığında başka bir
süreye yetiyorsa mevcut çözücü en yakın uygulanabilir süreyi seçer.

Bu giriş hedefli 2.0 üretiminde **Aşamalı senaryo ve üretim planı** ekranını açar.
Hedefsiz/linear26 ve eski kayıt yolları korunur. Kullanıcı dışarıda JSON
hazırlamaz veya model cevabını onarmaz.

1. **Olayları ve bütçeyi üret:** İlk model yalnız ortak olaylar, alternatifler,
   somut eylem açıklamaları, evre/tür ve min/tercih/max süreler üretir. Katalog,
   subjects, preconditions, effects ve audio bu aşamada istenmez. Kart ve
   mevcut fark-kısıt süre çözücüsü kapasiteyi kontrol eder. Statik doldurma,
   kısa hazırlık, kapanış, dal başına tek çağrı ve bitişik kart gözlemi kuralları
   sürer. Yetersiz kapasitede ikinci üretim çağrısı açılmaz.
2. Kullanıcı eylem çeşitliliğini, kapasiteyi ve fiziksel süreleri inceler.
   Olay açıklamaları uygulamada düzenlenebilir; değişiklik sonraki durumları,
   grafı ve planı geçersizleştirir. Önceki ham yanıt/geçmiş korunur. Bütçe
   yeniden doğrulanmadan ve kullanıcı incelemesi kaydedilmeden devam edilemez.
   Bu bütçe incelemesi kod işlemidir, model çağrısı değildir.
3. **Durumları ve geçişleri üret:** İkinci model katalog ve ilk durumlarla
   birlikte her olay kimliği için subjects/preconditions/effects/audio döndürür.
   Sunucu bunları kabul edilen taslağa ekler. Taslak olaylarının metni, sırası,
   türü ve bütçesi sağlayıcı yanıtından alınmaz. Eksik veya yinelenen kimlik
   ile sağlayıcının bildirdiği çözülemeyen ayrıntılar açık hata verir.
   Ardından mevcut 2.0 durum defteri ve tam süre doğrulaması çalışır. Metin ile
   etkilerin aynı hareket olması ve görünüm yeterliliği insan incelemesidir.
   Sağlayıcı şeması açık tipli iki liste kullanır. `changeStates` her
   değişim için en az bir etki ister. `eventStates` diğer olayları taşır.
   Etki ve eylem türü, tam kaynak kapsamı ve dallar backend'de denetlenir.
   Başlangıç ve bitiş defteri önceki açık etkilerden üretilir.
   Yalnız gerekli değişmeyen durumlar önkoşul olarak tekrarlanır.
   HTTP 400 zarfında mevcutsa güvenli şema alan yolu ve hata türü korunur.
4. Kullanıcı durumları inceleyip onaylar. **Klip planını kodla hazırla** mevcut
   doğrulanmış eylemlerden süreleri/klipleri ve kanonik görsel/ses alanlarını
   oluşturur; mevcut plan doğrulayıcıları tekrar kontrol eder. Plan ekranında
   birleşik ve ayrı prompt kopyaları kullanılabilir. Üçüncü model çağrısı yoktur.

Normal endpoint `/api/generate-scenario-input` üzerinden ayrı `outline`,
`states`, `plan` işlemleri kullanılır; ek `review` işlemi bütçeyi kodla denetler.
`plan`/`review` sağlayıcıya gitmez. Eski endpoint biçimleri korunur. Model
seçimi, kart kaynağı/getirme, kimlik doğrulama ve sağlayıcı kapasite sınırı
mevcut yoldadır; GPU/worker kapsam dışıdır.

## Gözlem ve eksik ayrıntı

Kaynak olaylarda tepki hareketi ayrı kısa `observe`, kalan pencere ayrı
etkisiz `observe` olarak açıkça planlanabilir. Tepki süresi iki saniyeye
sabitlenmez. Kontrollü örnekte **3 sn tepki + 7 sn kalan gözlem** ve ayrı
**2 sn isim çağrısı** doğrulanır. Her dalın gözlem toplamı karttan gelir;
olaylar bitişiktir. Etkili uzun gözlem sonradan sessizce bölünmez: klip
sınırını aşıyorsa reddedilir. Gerçek videodaki kesintisizlik insan kabulüdür.

Eksik zorunlu durum, efekt/audio alanı veya çelişen bütçe açık ret verir.
Kod yeni olay, durum değeri, konuşma veya kamera ayrıntısı uydurmaz. Modelin
yeterince somut açıklama/görünüm vermemesi yapısal kontrollerden kaçabilir;
kullanıcı ikinci incelemede üretim yeterliliğini değerlendirmelidir.

## Kalıcılık ve başarısızlık

İstek, ham yanıtlar, ret/ölçüm bilgileri, incelemeler ve aşama ilerlemesi
ayrı SharedPreferences alanında, isteğin hash'iyle saklanır. Kaynak ham
yanıt yerel doğrulamadan önce geçmişe yazılır. Yetki anahtarları saklanmaz.
Stüdyodaki **Aşamalı çalışmaya devam et** kaydedilmiş isteği yeniden kurar;
aynı formu yeniden yazmak gerekmez. Kayıt yalnız otomatik değil, ekrandaki
**Aşamaları kaydet** ile de yazılabilir. Eski ScenarioDraftStore alanları silinmez.

Her üretim aşaması açık kullanıcı eylemiyle başlar. Ret veya bağlantı
hatasında otomatik tekrar yapılmaz. Yarım kalmış isteğin sonucu bilinmiyorsa
bu açıkça gösterilir. **Önceki çalışmayı koru ve yeni çalışma başlat** eski
kaydı ayrı kimlikle arşivler. Kullanıcı açıkça başlatmadan yeni çağrı yoktur.
İlk aşama değişikliğinde ikinci aşama yeniden gerekli olur; bu da açık
inceleme/devam eylemlerine tabidir. Kayıt yazımı başarısızsa devam edilmemelidir.

Tamamlanmış bir durum reddinden sonra **Aynı taslakla durumları yeniden dene**
eylemi önceki yanıtı geçmişte saklayarak yeni bir açık istek başlatır.
Ortak kapanışa farklı durumlarla gelen dallar için **Ortak kapanışı dallara ayır**
seçeneği gerekçeyi ve eski/yeni olay kimliklerini kaydeder. Her yolun kapanış
eylemleri ve süre aralıkları korunur. Ham taslak ve önceki yanıtlar geçmişte
kalır. Durumlar ve plan geçersizleşir, yeniden bütçe kontrolü gerekir.

## Kontrollü doğrulama ve sınırlar

- Backend: `scenario_staged_generation.test.js` ve mevcut action/events/
  duration/clip/input/comparison regresyonları. İlk bütçe reddinden sonra
  ikinci sağlayıcı çağrısı yok; ikinci aşama yapısal değişiklikleri reddedilir.
- Mobil: iki farklı grafın normal Home → form → aşamalar → kod planı →
  ayrı/birleşik pano akışı. İlk aşama, durum aşaması ve plan sonrasında
  normal devam girişinden yeniden açılır. 32/34 düğümlü kontrollü örneklerin
  iki yolu 150 sn, klipler≤8, tek çağrı ve toplam 10 sn gözlem sağlar.
- Başarılı kontrollü yolda tam **2 model callback'i**, plan sırasında **0**.
  Ham retlerin korunması, kesilmiş istek durumu, ilk aşama değişikliğiyle
  geçersizleşme ve eski kayıtların korunması ayrı model testlerindedir.

Gerçek sağlayıcı, fiziksel cihaz ve gerçek video kabulü yapılmadı. Testte
sağlayıcı ve mobil taşıma/SharedPreferences sınırı kontrollüdür. APK,
dağıtım, branch, stage/commit/push yapılmadı. Sonraki gerçek kabul bu iki
çağrılı yolu normal ekranda ayrıca sınamalıdır.

## R1 güncellemesi ve mevcut kayıttan deneme — 23 Kasım

Tek-varlık kardinalite kısıtı kaldırıldı. Tek tutarlı eylem, çocuk ve
nesne üzerinde ilişkili birden çok etki taşıyabilir; bütün etkiler mevcut
defter/önkoşul/from/to, süre ve dal birleşmesi denetimlerine tabidir.
İlişkili olma ve eylemi eksiksiz temsil etme kodla kanıtlanmaz; insan
incelemesi sürer. Katalog bütün sahneyi tek varlık yaparak daraltılmaz.

Mevcut31 olaylı gerçek outline korunarak normal ekrandan bir states çağrısı
yapıldı (yeni outline yok). HTTP502: e20_obs gelen block.status=taban iken
kutuda önkoşulu istiyor. Gerçek iki-aşama kabulü henüz geçmedi. Ayrıntı:
`outputs/real_staged_related_states_20261123/REPORT.md`. Başarılı kontrollü
kontroller ile bu gerçek ret ayrı tutulmalıdır.
