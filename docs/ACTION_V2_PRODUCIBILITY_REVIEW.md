# 2.0 üretilebilirlik incelemesi — 22 Kasım

Bu çalışma yeni sağlayıcı çağrısı yapmaz. İki gerçek başarısız JSON, onlara
gerçekte gönderilen `scenario.provider_input.json` şema/istemleri ve güncel
backend/mobil kuralları karşılaştırıldı. Yanıtlar düzeltilmedi; aşağıdaki
adli inceleme bir kabul doğrulayıcısı değildir.

## Kural envanteri ve üretim karşılığı

Kaynaklar: `scenario_input_generation`, `scenario_events`,
`scenario_action_contract`, `scenario_action_duration`,
`scenario_clip_generation`; mobil `scenario_input`, `scenario_graph`,
`scenario_action_contract`, `scenario_clip_plan`. Aşağıdaki matris normal
2.0 senaryo → graf → hedef süreli plan yolundaki kuralları kapsar. İstek
yaş/kart/hedef şeması, eski sürümler, cihaz video davranışı değiştirilmedi.

| Kural (backend ve mobil) | Eski gerçek üretim şema/istemi | Bu turdaki karşılık / denetimin sınırı |
|---|---|---|
| Yapı/sürüm, dolu anlatılar, seçili davranışlar, bilinmeyen alan yok | Temel type/required/enum ve genel istem vardı | Korundu; boş metin/ek alan eklememe açıklaştırıldı. Nonempty/unknown-field runtime denetimi sürer. |
| Benzersiz olay/varlık kimlikleri, dolu ve tekrarsız subjects/bindings, geçerli referanslar | Array/string; benzersizlik tüm listeler üzerinde şemada yok | Katalog/subjects şema açıklamaları ve istem; dinamik referans/benzersizlik kodda. |
| Dolu ortak liste ve her alternatif listesi, serbest olay/dal sayısı; varsa closingEvents yalnız closure | Temel listeler ve sıralama istemi vardı | Sabit sayı eklenmedi. Ortak olaylar tek kez, bağlantılar mevcut dönüştürücüden. |
| DAG, erişilebilirlik, geçerli başlangıç/son, tekrar kenarı yok, en çok 1000 yol | Model olay listesi verir; graf kenarlarını uygulama üretir | Graf doğrulaması korunur. Modelden ayrı graf veya elle workspace istenmez. 1000 yol güvenlik sınırıdır. |
| child/adult: location/posture/gazeTarget; object: location/status | İlk şemada yalnız fact anahtarları required; ikinci istem/şemada kapsam açıklaması eklendi | Önceki düzeltme korundu. D01 isteğinin continuity şemasında nameCall da required oldu; zaten çağrı doğrulamasının gereğidir. |
| posture enum; gazeTarget/heldBy katalog id veya none; property altı izinli değerden biri | property ilk şemada serbest, ikincide fact enum; effect property hâlâ serbestti | Effects property de mevcut enum'u kullanır. Fact value açıklaması ve istem pending/resting örneklerinin geçersizliğini söyler; property'ye bağlı value koşulu kodda. |
| eventPhase ile actionKind yalnız iki çiftte bağlı: name_call↔name_call, response_observation↔observe | İki ayrı enum; eşleşmelerin bazıları istemde, bağımsız evre kavramı belirsiz | Her iki yönde bağ ve preparation/play/continuation/closure içinde change açıklandı. preparation=establish dayatması yok. |
| establish/hold/name_call effects=[]; change etkileri dolu ve tek varlığı değiştirmeli | Şema herhangi effects listesi kabul ediyor, istem statik türlerin boş etkisini söylemiyordu | Tür ve effects şema açıklamalarına açık matris; isteme örnek ve yasaklar. Koşullu dizi uzunluğu/tek-varlık kuralı kodda. |
| observe etkisiz veya görünür tepki etkili olabilir; etkiliyse tek klibe sığar | Gözlem türü yazılıydı; uzun etkili gözlemin sınırı açık değildi | Şema/istem açık. Uzun pencere kısa etkili tepki + kalan etkisiz observe ile taşınabilir; observe türü change'e çevrilmez. |
| Preconditions gelen duruma eşit; effect.from önceki değere eşit; to farklı; subjects içerir; tek property tek kez değişir | Genel nedensellik ve önceki tur ilk değer uyarısı vardı; bütün teknik koşullar yoktu | Effects/preconditions açıklaması ve istem tamamlandı. Yeni property örtük oluşturulamaz; bildirilmeyen durum değişmez. Kod aynı. |
| Bütün dallardan ortak düğüme gelen TAM durum aynı | İstem yalnız “uyumsuz dal birleşmesi reddedilir” diyordu | Tam defter eşitliği açık; farklı durumlar kalıyorsa dalın kendi kapanışı kullanılır. Otomatik eşitleme yok. |
| Aynı yolda aynı kind+subjects+effects imzası yinelenmez (call/observe istisnası) | “tekrar doldurma” genel uyarısı vardı, teknik imza belirtilmiyordu | İmza ve kimlik/precondition değiştirerek aşılmadığı açıklandı. Gerçek anlam çeşitliliği yine insan incelemesi. |
| Pozitif ms hassasiyetli min≤preferred≤max; atomik eylem max≤klip sınırı | Şema number, istem yalnız min/tercih/max adları | Açıklamalar ve istem tamamlandı; sayısal karşılaştırma kodda. |
| establish max4, hold max2, statik yol tercih toplam≤8; statik süre tercihe sabit | İlk istem sınırları söylüyor ama statik sabitlemeyi açık söylemiyordu | Sabit tercih ve padding yapılmadığı açık. Kapasite hesabında statik max ile süre kazanılamaz. |
| preparation kısa başlangıç; toplam≤min(15,hedef/10); closure son ek ve yol closure ile biter | Genel hazırlık/kapanış kuralları var; closure sonrası ve tüm yol kapasitesi yeterince açık değil | Prefix/suffix ve doğal kapanış açık; sabit 4 sn yok. Hazırlıktaki change bütçeye dahildir. |
| Her D01 yolunda tek çağrı, ortak listenin sonu veya her alternatifin başı; ardından bitişik gözlem; yalnız D01 bağı | İstemde vardı | Korundu; çağrı veya gözlem yaratılmaz/çoğaltılmaz. |
| Call min=pref=max2, audio kayıtlı yetişkin/isim; call effects boş; başka adult speech yok; silence yalnız kind | İlk şema audio.kind required, diğer koşullar kısmi istem | Silence/speech koşulları ve call matrisini şema açıklaması/istem tamamlar. nameCall speaker/child rolleri açık. |
| Kart gözlem toplamı tam pencere; her dalda min toplam≤pencere≤max toplam | “aralıklar pencereyi taşımalı” vardı, sayısal yeterlik/modelin 6–8 sn hatası görünmez kalıyordu | Karttan okunan gerçek pencere sayısı ve eşitsizlik açıkça isteme kondu. Klinik süre eşiği eklenmedi. |
| Yol başına yeterli eylem kapasitesi ve eşit toplam süre; kabul aralığı ile ortak uygulanabilir aralık kesişmeli | Genel hedef ve yetersizlik uyarısı vardı | Statik/çağrı/gözlem sabitlemesi, her dal kapasitesi, varsayılan tolerans ve açık aralık önceliği anlatıldı. Yalnız üst sınırların toplamı başarı kanıtı değildir; gerçek fark-kısıt çözücüsü aynıdır. |
| Plan id/scene/order/duration/budget/callTiming; sahne kapsamı; yaş ve üst klip süresi | Şema/istem + hesaplanmış taslak vardı | Korundu. Plan aşaması yeni eylem üretmez; kimlikler/süreler taslaktan kopyalanır. |
| 2.0 ortak metin ve beş klip içerik alanı birebir kanonik; extraStimulus yok | “Aynen kopyala” ile “Only fill distinct”, her klibe yeni transition ve görünüm ekle talimatları birlikteydi | 2.0'da yaratıcı doldurma talimatları kaldırıldı; statik/gözlem alanları aynen kopya. Diğer sürümlerin yönergesi korundu. D01 metni de bu sürümde hesaplanmış kaynaklara yönelir. |

Backend ile mobilin eylem matrisinde farklı bir preparation yasağı bulunmadı.
Backend ayrıca kartlı süre taslağını senaryo kabulünde çözer; mobil graf
modeli henüz plan yokken bu çözücüyü çalıştırmaz. Mobil kabul edilmiş planda
eylem sınırları, gözlem, hazırlık ve yol sürelerini denetler. Bu görev bu
mimari farkı veya kabul kriterlerini değiştirmedi. Yaşın metinden kontrolü
ve klip kimlik/sıra/süre denetimleri de mevcut plan doğrulamasında kalır.

## Şema olanaklarının açık sınırı

Kullanılan SDK, `backend/gemini_text.js` üzerinden `responseSchema` gönderiyor.
Yerel `@google/generative-ai/dist/generative-ai.d.ts` Schema arayüzü yalnız
type/format/description/nullable/items/enum/properties/required/example
alanlarını tanımlıyor. Bu entegrasyonda doğrulanmamış anyOf/oneOf/if-then,
uniqueItems/contains, sayısal minimum/maximum veya dizi uzunluğu anahtarları
eklenmedi. Bu, bütün uzak API sürümleri hakkında destek iddiası değildir;
kullanılan SDK ve mevcut entegrasyonun kanıtlanan sınırıdır.

Dolayısıyla farklı listelerdeki rol kapsamı/referanslar, actionKind'e göre
effects uzunluğu/audio alanları, önkoşul/etki eşitliği, dal defterleri,
tekrar imzası, süre aritmetiği ve bütün yolların uygunluğu şema required ile
ifade edilemiyor. Açıklamalar üretime yol gösterir, garanti oluşturmaz;
backend/mobil doğrulaması aynen sürer. Yeni biçim/sürüm veya yanıt tamamlama yok.

## İki gerçek yanıtın salt okunur ihlalleri

İnceleme aracı yalnız `backend/test/support/action_contract_read_only_audit.js`
içindedir; üretim kodu bunu import etmez. İlk hatadan sonraki diğer ihlalleri
görmek için kaynakta BİLDİRİLMİŞ etkileri takip eder, geçersiz türdeki etkiyi
de raporlayarak ilerler. Eksik ilk değere varsayılan vermez. Bu izleme bir
geçerli yürütme değildir; sonraki from/precondition karşılaştırmaları yalnız
bu bildirilmiş deftere göredir. Aynı pending hatasının farklı kullanımları
ayrı yerler olarak listelenir, bağımsız kök neden sayısı olarak sunulmaz.
Kapasite sınırları da diğer retleri yok sayan olanaksızlık kanıtlarıdır;
uygulanabilir/ölçülmüş plan süreleri değildir.

**İlk gerçek cevap** (`real_action_v2_acceptance_20261122`):

- Yedi zorunlu ilk fact eksik: child_deniz.location; adult_mother.location ve
  gazeTarget; kırmızı/mavi/sarı/yeşil blokların location alanları.
- evt_01 establish iken heldBy etkisi var. obj_red_cube.heldBy ilk defterde
  hiç yok; effect.from=none kaynaktan kurulmuş değil.
- evt_02 obj_red_cube.status için from=held diyor; önceki bildirilen etkiler
  bu status'ü değiştirmemiş, on_floor kalıyor.
- evt_04 name_call iken gazeTarget etkisi var; hem precondition hem from
  obj_blue_cube diyor, gelen bakış obj_red_cube. to=pending kayıtlı hedef değil;
  iki alternatifin gözlem precondition/from alanları da aynı geçersiz pending'i kullanıyor.
- evt_alt1_04 ve evt_alt2_04 establish iken posture değiştiriyor; to=resting
  izinli posture enum'unda yok.
- Her alternatif gözlemi [2,6] sn: 10 sn kart penceresini karşılamıyor.
- Statik süreleri tercihe sabitleyen, diğer retleri yok sayan yol üst sınırı
  iki dalda da **44 sn**; yapılandırılmış normal isteğin **142–158 sn**
  varsayılan aralığının ve yönergede istenen 120–180'in de altında. 150 sn
  için gereken eylem ayrıntısı yok. Bu sayılar kabul edilmiş süre değildir.
- İnsan incelemesi: annenin appearance alanı konum/duruş içeriyor; gözlenen
  devam aynı açıklamada baş dönüşü ve sarı blok yerleştirmeyi anlatırken etkiler
  yalnız bakış dönüşünü kaydediyor. Görünür rafa ilişkin durum/katalog yok.
  “Bakmayı sürdürür” denilen gözlenmeyen dalın bakış defteri öncekiyle uyumlu
  kurulmamış. Kapanış metnindeki oturmayı sürdürme ile resting etkisi de aynı
  eylemi anlatmıyor. Bunlar sayısal kabulden ayrı içerik sorunlarıdır.

**İkinci gerçek cevap** (`real_action_v2_initial_state_20261122`):

- Zorunlu ilk rol fact'leri tamam. Bu, diğer kuralları geçtiği anlamına gelmez.
- e_prep_01 establish iken block1.status loose→touched etkisi var.
- e_name_call_01 name_call iken adult.orientation forward→toward_child etkisi var.
- Her dalın gözlemi [5,8] sn: 10 sn kart penceresini karşılamıyor.
- Aynı iyimser incelemede iki yolun üst sınırı **33 sn**; hem 142–158 hem
  120–180 altında. Tek blok üzerinde birkaç genel olay hedef kapasitesini taşımıyor.
- İnsan incelemesi: istenen dört renk/biçimden yalnız kırmızı block1 katalogda.
  e_play_01 “eline aldığı” diyor, önceki eylem/defter yalnız inceleme/dokunma
  içeriyor. e_cont_unobserved “başka bir blok” diyor ama etkisi aynı block1'i
  held→placed yapıyor. Genel oyun devamı/kapanış metinleri somut eylemle
  örtüşmüyor; kapanış description kamera sonlandırılması derken effects çocuğu
  sitting→standing yapıyor. Bunlar insan incelemesi bulgularıdır, yeni regex
  veya üretim doğrulayıcısı kuralı eklenmedi.

İlk yanıtta 26, ikincide 6 konumlandırılmış yapısal bulgu raporlandı. Tam
liste, alanlar ve bağlam `outputs/action_v2_producibility_20261122/*.audit.json`
içinde; tekrar eden pending referansları bu sayıya dahildir. İlk retler aynı
kaldı; hiçbir yanıt “başarıya” dönüştürülmedi. Hamlar ve gönderilen gerçek
şema/istemlerin hash'leri korunma raporunda aynı.

## Düzeltme, kontrol ve hazır oluş

Üretim değişiklikleri şema/istem açıklamaları, D01'in zaten gerekli nameCall
şema anahtarı ve 2.0 plan isteminin kendi içindeki çelişkilerin giderilmesidir.
Backend/mobil eylem doğrulayıcıları ve süre çözücüsü değiştirilmedi; işlev
hash'leri ve mobil dosya hash'i bunu doğrular. Diğer sürümler yaratıcı plan
yönergelerini korur. RAG kaynak/getirme, sağlayıcı seçimi, GPU/worker aynı.

Kontrollü iki normal UI akışı kullanılır: ortak çağrılı/static hazırlıklı
32 düğüm ve dal çağrılı/preparation+change hazırlıklı 34 düğüm. Olay sayısı
zorunlu değildir; bunlar farklı test örnekleridir. Her iki yolda 150 sn,
≤8 sn klip, 2 sn çağrı ve toplam 10 sn gözlem; graf → plan → birleşik/ayrı
pano → kayıt/yeniden açma doğrulanır. Kontrol sağlayıcı callback'leri ve
SharedPreferences sınırı test doubles'dır; gerçek ekran/cihaz/sağlayıcı kabulü değildir.

Bu tur 99 backend, 30 hedefli mobil test ve değişen iki mobil test dosyasının
analizi geçti. Testler hazırlıkta change'i, statik/call etkilerinin reddini,
boş/çok-varlıklı change reddini, bağımsız incelemenin mutasyonsuzluğunu ve
güncel üretim payload'ındaki açıklamaları kapsar. Üretime gönderilmemiş güncel
payload da `current_narrative_provider_payload_NOT_SENT.json` olarak saklandı.

Kontrollü düzeyde teknik hazırlık tamam; gerçek üretilebilirlik kanıtlanmış
değil. Bir sonraki gerçek denemede modelin yeterli ve anlamlı eylem kapasitesi,
gerçekçi süreler, metin–etki örtüşmesi ve görünüm sürekliliği ayrıca incelenmeli.
Salt yönerge iyileştirmesi bu içerik problemlerinin çözüldüğünün kanıtı değildir.
Bu tur gerçek sağlayıcı/Android/video yok; APK/dağıtım/stage/commit/push yok.
