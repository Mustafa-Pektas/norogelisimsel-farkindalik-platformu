# Hedef süreli üretimde eylem bütçesi ve durum defteri

## Gerçek kabuldeki 134 + 2 + 10 + 4 nereden geldi?

İlk `eventStructureVersion=1.0` sözleşmesi yalnız olay fazını ve anlatıyı
taşıyordu. Somut eylem süresi, üst kapasite, başlangıç durumu veya durum etkisi
yoktu. `scenario_event_duration.js` çağrıyı 2 sn, gözlemi karttan 10 sn ve
her kapanışı `min(4, clipLimit)` olarak sabitliyordu. Diğer olaylarda yalnız
4 sn alt sınır vardı, üst sınır yoktu. İlk/son mümkün zamanların orta noktası
kalan boşluğu dağıtıyordu. Gerçek grafın iki esnek ortak olayı olduğundan
`150−2−10−4=134` sn, hazırlık ve oyuna 67'şer sn olarak yayıldı.
Bu, eylemlerin 67 sn'yi taşıdığının kanıtı değildi.

Gerçek senaryo/plan ve önceki kabul kanıtları değiştirilmedi. Bu kayıtlar
eski şemalarıyla açılır; onlardan olay veya süre türeten bir metin yaması yok.

## Yeni normal hedef süreli yol

Normal stüdyo formunda alternatifli anlatı ve süre hedefi seçildiğinde istek
`eventStructureVersion=2.0` kullanır. Hedefsiz v1 ve açıkça seçilmiş eski
linear26 düzeni korunur. V1 bir olaya sonradan uzun süre hedefi takılarak
yeni plan istenirse normal endpoint, sağlayıcıdan **önce**
`action_detail_required` hatası verir. Kullanıcı hedefli normal senaryo üretimiyle
v2 ayrıntısını üretmelidir; eski kaydın metni, ham yanıtı veya kabul durumu
sessizce değiştirilmez. Eski kayıt açma/plan okuma doğrulamaları korunur.

V2 aynı normal üretim cevabında şunları zorunlu taşır:

- `continuity.entities`: sabit kimlik, child/adult/object/environment rolü,
  görünüm. Görünüm alanı dinamik duruş/konum veya kurulmuş yapı değildir.
- `continuity.initialState`: entityId/property/value durumları. İnsanlarda
  location/posture/gazeTarget, nesnelerde location/status gerekir.
  Gaze/heldBy hedefleri kayıtlı varlık veya none olmalıdır.
- D01 için `continuity.nameCall`: speakerId, childId, tek ad.
- Her olayda `production`: actionKind, subjects,
  minDurationS/preferredDurationS/maxDurationS, açık preconditions,
  effects `{entityId,property,from,to}`, silence veya speaker/text taşıyan audio.
- `change` tek bir varlık üzerinde görünür etki üretir. Farklı varlıkları
  değiştiren bileşik işler ayrı olaylara bölünür. Statik establish/hold ve
  çağrı kendiliğinden nesne/karakter durumu değiştiremez.

Sayı doldurmak için sabit sayıda olay üretilmez. Model hedef süreye yetecek
somut eylem kapasitesini sağlamalıdır. Yeni sözleşme yalnız prompt değildir:
backend ve mobil model okuyucusu bu alanları ve durum bağlantılarını doğrular;
normal backend, senaryo yanıtını kabul etmeden önce zaman kapasitesini de çözer.
Yetersiz ham yanıt reddedilir ve korunur; otomatik olay ekleme/üretim tekrarı yok.

## Süre planlama kuralları

`scenario_action_duration.js` olay sınırlarını, süre alt/üst sınırlarını ve
dal bağlantılarını fark kısıtlarıyla çözer. Kör eşit dağıtım yoktur.

- Statik establish/hold kendi tercih süresinde kalır; hedef için uzatılmaz.
- Üretim koruma sınırları: establish ≤4 sn, gözlem dışı hold ≤2 sn;
  bunların yol toplam tercih süresi ≤8 sn. Hazırlık kısa bir önektir ve
  toplamı ≤min(15 sn, hedefin %10'u). Bunlar klinik eşik değildir.
- Somut değişim olayı klip üst sınırına sığar; tek değişimi çok sayıda
  aynı içerikli klibe bölüp süre doldurmak reddedilir.
- Kapanış sabit 4 sn değildir. Ayrı atomik kapanış eylemlerinin kendi
  min/tercih/max süreleri vardır. Kapanıştan sonra tekrar oyun eklenmez.
- Kısıtlar içinde tercih süreleri korunur; kalan pay yalnız mevcut somut
  eylemlerin beyan edilmiş sınırları içinde kullanılabilir. Kurulum/hold,
  kapanış ve gözlem tercihleri esnek oyun eylemlerinden önce sabitlenir.
- Her yol aynı zaman sınırında biter. Hedef mümkünse tam hedef seçilir;
  mümkün değil ama kabul aralığında kapasite varsa hedefe en yakın mümkün
  süre seçilir. Örnekte 144 sn kapasiteye 150 sn zorlanmaz. Aralık da
  karşılanamıyorsa `insufficient concrete action capacity` hatası gelir.
- D01 çağrısı mevcut 2 sn üretim dilimi; gözlem süresi yine **güncel karttan**
  alınır. Gözlem olaylarının toplamı tam kart penceresidir; her olaya ayrı
  pencere verilmez veya hedefi doldurmak için pencere uzatılmaz.

## Durum sürekliliği ve klip metinleri

Her yol başlangıç defterinden yürütülür. Preconditions mevcut durumla
eşleşmelidir. Her effect'in `from` değeri önceki durumla aynı olmalıdır;
yalnız açık etkiler sonraki durumu değiştirir. Kayıtlı olmayan durum özelliği
oluşturulamaz. Birleşen dallar aynı düğüme farklı durumlarla gelemez; önce
açık uzlaştırıcı eylem gerekir veya kapanışlar ayrı kalır.

Örnek: prizma upright iken sonraki olay `from=fallen → upright` ile başlayamaz.
Önceki bir somut olayın upright → fallen etkisi bulunmalıdır. Bu, “devrilmiş
say ve düzelt” geçişini kodla durdurur. Aynı yoldaki aynı etki/statik eylemin
tekrarı da önkoşulları veya liste sırasını değiştirerek süre dolduramaz.

Klip başlangıç/bitişleri defterden, ortak görünüm metni katalogdan üretilir.
Başlangıç/bitiş alanları ilgili varlıkları ve insanları gösterir; görsel
prompt eylem öncesi **bütün** nesne/karakter durumlarını da taşır ve değişmeyen
olguların korunmasını söyler. Ortak metin sonraki kurulmuş yapıyı ilk klibe
dayatmaz. Görsel prompt gereksiz kopyalarla kaynak durumunu çoğaltmaz;
normal birleşik kopya ortak görünüm + durum + eylem + ses yönergesini birleştirir.

Süre taslağındaki `slot.content` bu kaynak alanlarının yetkili izdüşümüdür.
Plan sağlayıcısı bu alanları ve ortak metni aynen kopyalar. Yeni bir oturma/
ayakta durma durumu, farklı nesne başlangıcı, ek uyaran veya konuşma üretirse
backend ve mobil doğrulayıcı reddeder. Ayrı ham sağlayıcı yanıtı değişmez;
reddedilen yanıt onarılmaz. Sessiz eylemlere ses eklenmez; yetişkinden ikinci
D01 çağrısı/yönergesi kabul edilmez. Özgün ayrı görsel/ses alanları ve birleşik
prompt yolu korunur.

## Kontrollü regresyon ve sınırlar

İki kontrollü normal ekran akışı boş test deposundan normal senaryo formu →
gerçek backend handler/kart/sözleşme → graf → süre taslağı → plan alanları →
mobil doğrulama → birleşik/ayrı pano kopyaları → kayıt/yeniden açma yolundan
geçer. Sağlayıcı callback'i ve HTTP taşıması kontrollüdür; gerçek sağlayıcı
veya Android/video kabulü değildir. Workspace içe aktarımı yapılmaz.

| Kontrollü yapı | Hazırlık | Çağrı öncesi oyun | Çağrı | Gözlem | Devam | Kapanış | Yol |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ortak çağrı / 2 dal, 32 düğüm | 4 | 64 | 2 | 10 | 56 | 14 | 150 |
| Dal başında çağrı / 2 dal, 34 düğüm | 4 | 56 | 2 | 10 | 64 | 14 | 150 |

Kontroller yetersiz kapasite, statik şişirme/tekrar, çağrı/gözlem hizası,
nedensiz fallen durumu, doğru tip→onarım sırası, uyumsuz duruş, ortak metnin
değiştirilmesi, eylem/başlangıç/bitiş/görsel/ses alanı sapması, plansız ayar
kalıcılığı ve eski kayıt uyumunu kapsar. Sonuç/loglar CURRENT_STATE'dedir.

**İnsan incelemesi gerekenler:** modelin min/max süre tahminlerinin fiziksel
gerçekçiliği; doğal dil açıklamasının beyan edilen etkiyle aynı eylem olması;
görünüm metnine dinamik durum saklanmaması; farklı nesnelere verilen eylemlerin
aslında monoton bir tekrar olup olmaması; kamera görünürlüğü, sesin doğallığı
ve gerçek videodaki kesintisiz gözlem. Kod, anlamsız bir açıklamaya verilmiş
farklı bir etiketi fiziksel/klinik doğruluk kanıtı saymaz. Yapısal ve sayısal
kabul, içerik/video yeterliliği onayı değildir. Bu tur gerçek sağlayıcı yoktur.

Backend değişiklikleri: yeni `scenario_action_contract.js`,
`scenario_action_duration.js`; olay/süre/girdi/plan modülleri. Karşılaştırma
yalnız zaten yüklenmiş kartı v2 doğrulamaya iletir; RAG kaynak/getirme veya
sağlayıcı seçimi değişmez. Mobilde yeni `scenario_action_contract.dart`,
model okuyucuları/seri hale getirme/plan doğrulaması ve normal formun hedefli
istek sürümü güncellenir. Sonraki teslim iki tarafı ve yeni modül bağımlılıklarını
birlikte içermelidir; bu tur APK/paket/dağıtım/commit/push yapılmadı.

### İlk durum kapsamı — mevcut 2.0 biçimi

`initialState` düz bir fact listesidir. JSON şemasındaki `required`, listenin
varlığını ve her fact'in `entityId/property/value` anahtarlarını zorunlu kılar;
başka listedeki her varlık/rol için gereken fact'lerin tamamını ifade etmez.
Bu çapraz kapsamı backend ve mobil doğrular: her child/adult için ayrı
location, posture, gazeTarget; her object için ayrı location, status.
`status=on_floor`, location yerine geçmez. Sonraki etkilerin `from` değerleri
de başlangıç defterinde veya önceki açık etkide mevcut olmalıdır.

Gerçek ilk 2.0 yanıtında yedi zorunlu fact eksikti. Eski istem rol kurallarını
söylüyor, şema ise bu kuralları açıklamıyordu. Aynı 2.0 biçiminde şemaya kapsam
açıklaması ve izinli property enum'u, isteme ayrı fact örneği ve kapsam kontrolü
eklendi. Şema tek başına rol kapsamını garanti ediyor diye yorumlanmamalı.
Doğrulayıcılar artık bütün eksik `entityId.property` çiftlerini tek hatada
bildirir; varsayılan konum üretmez. Özgün başarısız ham yanıt korunur;
`rejected_action_v2_initial_state.json`, aynı continuity'nin hash ile kaynak
bağlantılı negatif regresyon projeksiyonudur, onarılmış başarı örneği değildir.

2.0 üretim kurallarının tamamının gerçek şema/istemle karşılaştırması,
iki başarısız yanıtın bağımsız ihlalleri, desteklenen şema sınırları ve
kontrollü normal akış sonuçları: [Üretilebilirlik incelemesi](ACTION_V2_PRODUCIBILITY_REVIEW.md).
