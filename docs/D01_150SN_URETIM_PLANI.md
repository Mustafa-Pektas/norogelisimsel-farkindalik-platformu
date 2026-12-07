# D01 — 150 saniyelik tek senaryo üretim planı

**Durum:** Dış video üretim aracına uygulanacak plan; bu belge video üretmez ve mevcut dosyaların içerik/sürekliliğini onaylamaz. Seçilen tek akış “tek çağrı → anneye yönelme → sessiz gözlem → açık bitiş”tir. “Oyuna devam” ve “başka yöne dönme” alternatifleri bu akışa eklenmez.

## Kaynak eşleşmesi ve süre temeli

`d01_scenario_graph.json` ile `d01_clip_plan.json` aynı `scenarioId=d01-elle-hazirlanmis-taslak-001`; plan kimliği `d01-elle-hazirlanmis-klip-plani-001`, yedi klip ve her plan klibi en çok 8 saniye kısıtına uyar. İki dosya blok oyunu ve 30 aylık Deniz tarif eder. `d01_scenario_input.json` aynı kaynak senaryo olarak görünse de ortak başlangıçta oyuncak araba der; graf/plan blok der. Üretim öncesi bu içerik çelişkisi çözülmelidir. Bu plan graf/planın blok sürekliliğini esas alır; giriş metni buna göre editoryal olarak uyarlanmalıdır.

`assets/videos/catalog.json` ise `sourceGraph=d01_name_turning_graph.json`, `sourcePlan=d01_name_turning_clip_plan.json` gösterir; bunların kimliği `d01-name-turning-video-example-20261024` / `d01-name-turning-video-plan-20261024` olup graf metadata’sında 36 ay yazar. Bu, 30 aylık blok planıyla aynı graph/plan çifti değildir. Katalog D01/0.2 için ortak video ve anne yönüne dönme kategorisinde sıralı iki video sağlar; katalog etiketi içerik, yaş veya süreklilik doğrulaması değildir. Bu üç aday video kullanılmadan önce görsel inceleme yapılmalı; özellikle yaşı ve blok/ortam devamı doğrulanamıyorsa yeni üretim başlangıcıyla bağlanmamalı.

Paketli D01 dosyaları OpenCV kurulu yerel ortamda kare sayısı/FPS ile ölçüldü (1280×720, 24 FPS): `20261024200425.mp4` **8.000 sn** (common), `20261024200833.mp4` **7.000 sn** ve `20261024204922.mp4` **7.000 sn** (catalog `toward_mother` sırası). Bunlar dosya süreleridir; planın `targetDurationS` değerleri değildir. Katalog kaynak planındaki yedi hedef 8 sn görünür, fakat video kataloğunun bütün D01 varlıkları ölçüldüğünde yalnız yedi D01 videosu vardır; bu seçilen yol için yukarıdaki üçü kullanılabilir adaydır. Katalogda her iki kategori videosunun sırası listede açıkça kayıtlıdır.

Dokümanlarda anılan `calisma/d01_ikinci_video_20261029_174815_c16efd45ec2d4ff7bdaae4d1b267c8ed` ve `calisma/d01_inceleme_20261029_001519_6423955a35554b9aa6fbf333c195d6fd` klasörlerini kontrol ettim: CSV/JSON işaret kayıtları dışında video dosyası yok; uzun video materyali olarak kullanılamaz. Kayıtlar aday işaretlerdir, içerik/süreklilik kanıtı değildir.

## Senaryo metni

**Başlangıç (sessiz ortak oyun):** 30 aylık sentetik Deniz, aynı salonun açık gri matında üç blokla oturarak oynar. Anne Deniz’in sağında, bir kol mesafesinin dışında sessizce oturur. Deniz bloklara bakar; anneye dönük değildir. Deniz doğal ahşap küpü sağ eliyle alıp diğer doğal küpe hafifçe dokundurur ve küpü elinde tutar. Çağrı henüz yoktur.

**Gelişme (tek çağrı ve tek planlanan dal):** Anne, sabit yerinden doğal ve sakin sesle yalnız bir kez “Deniz” der. İşitsel çağrı tek ve anlaşılırdır; aynı anda dokunma, işaret, el sallama veya başka yönerge yoktur. Bu seçilmiş anlatı kolunda Deniz çağrıdan sonra başını anneye çevirir. Bu senaryo planıdır, gerçekleşmiş tepki iddiası değildir. Sonraki bütün kliplerde anne sessizdir ve çağrı tekrarlanmaz. Deniz annesine dönük kalır; elindeki küpü düşürmez, blokların miktarı ve yeri belirtilen durumdan sebepsiz değişmez.

**Sonuç (sessiz, aynı kadrajda kapanış):** Anne ve Deniz aynı kadrajda kalır. Deniz annesine dönük biçimde sakin oturur; yeni olay veya ikinci tepki eklenmez. Son klipte görüntü aynı sahnede biter. Video davranış değerlendirmesi veya klinik sonuç sunmaz. Birleştirme sınırları, çağrı sesi ve süreklilik insan tarafından incelenir.

## Tek graf yolu ve süre

Yeni, sürümlenmiş uzun plan için tek yol önerisi: `d01_150_start` → `d01_150_call_turn` → `d01_150_observe_01` … `d01_150_observe_17` → `d01_150_end`. Bu doğrusal yolda karar/alternatif düğümü yoktur. Toplam **150.000 sn hedef**: mevcut adaylar 8+7+7=22 sn; **16 yeni klip × 8 sn =128 sn**; toplam 19 klip. Bu sürenin tamamı klip hedeflerinin toplamıdır; render sonrası gerçek toplam, dosya sürelerinden yeniden hesaplanacaktır. Geçişte kare/ses üst üste bindirme veya eksiltme yapılmamalı; uygulanırsa ölçülen son süre 150 sn hedefinden sapar.

| # | Olay / içerik | Hedef | Kategori | Sahne / slot | Bağlantı ve kaynak |
|---:|---|---:|---|---|---|
| 1 | Sessiz blok oyunu; çağrı öncesi durum | 8 s | `common` | `d01_150_start / common_01` | Yeni graf başlangıcı → #2. Mevcut aday: `20261024200425.mp4`, ölçülen 8 s; içerik yaş/nesne kontrolü bekliyor. |
| 2 | Tek “Deniz” çağrısı; anneye dönüş aynı çekimde | 7 s | `toward_mother` | `d01_150_call_turn / toward_mother_01` | #1’in bitiş durumundan → #3. Mevcut aday: `20261024200833.mp4`, ölçülen 7 s; çağrı/baş hareketi ve devamlılık görsel-işitsel olarak doğrulanmalı. |
| 3 | Sessiz gözlem; anneye dönük durum | 7 s | `toward_mother` | `d01_150_observe_01 / toward_mother_02` | #2’den kesmesiz durum eşlemesi → #4. Mevcut aday: `20261024204922.mp4`, ölçülen 7 s; ilk iki mevcut video farklı kaynak kliplerdir; sınır uyumu kontrol edilmeli. |
| 4 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_02 / toward_mother_03` | #3’ten → #5. **Yeni üretim.** |
| 5 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_03 / toward_mother_04` | #4’ten → #6. **Yeni üretim.** |
| 6 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_04 / toward_mother_05` | #5’ten → #7. **Yeni üretim.** |
| 7 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_05 / toward_mother_06` | #6’dan → #8. **Yeni üretim.** |
| 8 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_06 / toward_mother_07` | #7’den → #9. **Yeni üretim.** |
| 9 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_07 / toward_mother_08` | #8’den → #10. **Yeni üretim.** |
| 10 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_08 / toward_mother_09` | #9’dan → #11. **Yeni üretim.** |
| 11 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_09 / toward_mother_10` | #10’dan → #12. **Yeni üretim.** |
| 12 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_10 / toward_mother_11` | #11’den → #13. **Yeni üretim.** |
| 13 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_11 / toward_mother_12` | #12’den → #14. **Yeni üretim.** |
| 14 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_12 / toward_mother_13` | #13’ten → #15. **Yeni üretim.** |
| 15 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_13 / toward_mother_14` | #14’ten → #16. **Yeni üretim.** |
| 16 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_14 / toward_mother_15` | #15’ten → #17. **Yeni üretim.** |
| 17 | Aynı durumu sessiz sürdürme | 8 s | `toward_mother` | `d01_150_observe_15 / toward_mother_16` | #16’dan → #18. **Yeni üretim.** |
| 18 | Son sessiz gözlem; bitiş pozunu koru | 8 s | `toward_mother` | `d01_150_observe_16 / toward_mother_17` | #17’den → #19. **Yeni üretim.** |
| 19 | Aynı kadrajda kısa açık kapanış; yeni eylem yok | 8 s | `toward_mother` | `d01_150_end / toward_mother_18` | #18’den sonra son düğüm. **Yeni üretim.** |

**Adet özeti:** 3 mevcut aday klip +16 üretilecek klip =19. Mevcut üç klip yalnız metadata ve ölçülen sürelere göre adaydır; bunların birbirine, seçilen 30 aylık karaktere veya planlanan blok dizisine görüntü/ses açısından uyduğu doğrulanmış değildir. Uygun değillerse mevcut kullanılabilir klip sayısı düşer ve ilgili slotlar üretilir; süre hedefi değişmez.

## Ortak görsel/ses referansı

- **Deniz:** kurmaca 30 aylık sentetik çocuk; kısa koyu saç, düz krem tişört, lacivert pantolon, gri çorap. Yüz/saç, beden, kıyafet ve oturuş tüm kliplerde aynı olmalı. Referans kare #1’in insan tarafından onaylanmış karesi olsun; sonraki her üretime onaylı son kare ve aynı karakter referansı verilsin.
- **Anne:** aynı yetişkin, düz lacivert uzun kollu üst ve bej pantolon; Deniz’in sağında aynı noktada, bir kol mesafesinin dışında oturur. Çocuğa dokunmaz; tek çağrı dışında sessizdir.
- **Mekân/nesne:** aynı ev salonu, açık duvar, soldan sabit gün ışığı, açık gri mat. Tam iki doğal ahşap küp ve bir lacivert ahşap küp. Konumlar bir önceki klibin son karesinden sürdürülür; sahneye yeni eşya girmez.
- **Kamera:** sabit hafif çapraz orta geniş kadraj; Deniz’in yüzü/başı, elleri, üç blok ve annenin konumu görünür. Kamera, lens, yükseklik, kadraj, ışık, renk dengesi değişmez; kesme, geçiş efekti, zaman atlaması ve hız değiştirme yok.
- **Ses:** doğal, düşük gürültülü oda tonu; müzik ve anlatıcı yok. Yalnız #2’de anne bir kez, doğal Türkçe telaffuzla “Deniz” der. Diğer 18 klipte anne sessiz; çağrı sesi bindirme ile sonradan eklenirse tek kaynak ve sabit mekânsal yön kullanılsın, ses başka klipte tekrarlanmasın. Klipler arasında oda tonu düzeyini koruyun. Ses yönergeleri performans planıdır; gerçek kayıt/senkron ayrıca dinlenerek kontrol edilmeli.

## Eksik 16 klibin kopyalanabilir üretim girdileri

Aşağıdaki tüm klipler **8 saniyedir**, aynı `toward_mother` kategorisi ve yukarıdaki ortak referansı kullanır. Araç son kare/karakter referansını kabul ediyorsa önceki klibin onaylı son karesini verin. Promptlar tek sahne içindir; birden çok eylem veya yeni çağrı istemez.

### #4 — `d01_150_observe_02` / `toward_mother_03`
**Görüntü promptu:** `8 saniyelik tek, kesintisiz devam klibi. Onaylı önceki klibin son karesini ilk kare ve kesin devam referansı kullan. Aynı 30 aylık sentetik Deniz; kısa koyu saç, krem tişört, lacivert pantolon, gri çorap. Aynı anne lacivert uzun kollu üst ve bej pantolonla Deniz'in sağında aynı mesafede oturuyor. Aynı açık duvarlı salon, soldan sabit gün ışığı, açık gri mat; tam iki doğal ve bir lacivert ahşap küp, önceki son karedeki yerlerinde. Sabit hafif çapraz orta geniş kamera ve değişmeyen kadraj. Deniz annesine dönük oturuşunu ve sakin yüzünü korur; elindeki/önündeki blokların konumunu değiştirmez. Yeni olay, baş hareketi, çağrı, konuşma, dokunma, işaret, kamera kesmesi, yakınlaşma veya zaman atlaması ekleme. Son kare bu durumu bir sonraki klibe taşısın.`
**Ayrı ses yönergesi:** `Yalnız düşük ve sabit doğal oda tonu. Anne sessiz; Deniz'e isim çağrısı yok; müzik/anlatıcı/efekt yok. Önceki ve sonraki kliple aynı ortam sesini koru.`

### #5 — `d01_150_observe_03` / `toward_mother_04`
**Görüntü promptu:** `8 saniye, tek kesintisiz çekim. #4'ün onaylı son karesini başlangıç referansı olarak aynen sürdür. Aynı Deniz, anne, kıyafet, üç ahşap blok, salon, mat, soldan gün ışığı ve sabit kamera. Deniz annesine dönük kalır; doğal ve ölçülü nefes dışında yeni hareket yapmaz. Anne aynı yerde hareketsiz ve sessiz oturur. Bloklar ve eller başlangıç karesindeki yerde kalır. Yeni çağrı, yeni davranış, nesne, kamera hareketi, kesme veya zaman atlaması yok. Son kare duruşu korusun.`
**Ayrı ses yönergesi:** `Sabit hafif oda tonu; konuşma ve müzik yok. Anne sessiz. Başlangıç/bitişte ses seviyesi değişmesin.`

### #6 — `d01_150_observe_04` / `toward_mother_05`
**Görüntü promptu:** `8 saniyelik devam; önceki onaylı son kareyi birebir başlangıç al. Aynı 30 aylık sentetik Deniz ve aynı anne; saç, yüz, kıyafet, beden, oturuş, blok sayısı/konumu, mat, oda ışığı, arka plan ve sabit orta geniş kamera değişmesin. Deniz anneye dönük kalır, yeni baş çevirme veya blok hareketi yok. Tek plan, gerçek zaman, kesme ve geçiş efekti yok. Son kare önceki durumla eşleşsin.`
**Ayrı ses yönergesi:** `Yalnız kesintisiz doğal oda tonu; konuşma, tekrar çağrı, müzik, efekt yok.`

### #7 — `d01_150_observe_05` / `toward_mother_06`
**Görüntü promptu:** `8 saniye. #6'nın onaylı son karesinden kesintisiz devam et. Aynı Deniz anneye dönük; aynı krem tişört, lacivert pantolon, gri çorap; anne lacivert üst/bej pantolonla aynı sağ konumda. Aynı üç küp aynı yerde, aynı salon ve ışık, kilitli hafif çapraz kamera. Deniz'in yönelme duruşunu değiştirmeden sakin biçimde sürdür; hiçbir yeni hareket/olay ekleme. Yeni çağrı, dokunma, işaret, kesme, kamera hareketi veya hız değişimi yok.`
**Ayrı ses yönergesi:** `Sabit oda tonu, konuşmasız; müzik ve efekt yok.`

### #8 — `d01_150_observe_06` / `toward_mother_07`
**Görüntü promptu:** `Önceki son kareyi referans alan, 8 saniyelik tek plan. Aynı sentetik Deniz ve anne, aynı kıyafet/saç/yüz, aynı blokların sayısı ve koordinatları, açık gri mat, açık duvarlı aynı salon, soldan aynı gün ışığı ve değişmeyen kamera. Deniz annesine dönük ve sakin kalır. Yalnız doğal küçük nefes hareketleri; yeni jest veya tepki yok. Çağrı yok. Zaman atlama/kesme/zoom yok; son kare aynı duruşu sürdürsün.`
**Ayrı ses yönergesi:** `Aynı düşük seviyeli oda tonu; konuşma, müzik, efekt yok.`

### #9 — `d01_150_observe_07` / `toward_mother_08`
**Görüntü promptu:** `8 saniyelik gerçek zamanlı sessiz gözlem. Başlangıç karesi önceki klibin onaylı son karesiyle eşleşsin. Aynı Deniz'in annesine dönük baş ve gövde yönünü, aynı oturuşu, kıyafeti ve el/üç blok yerleşimini koru. Anne aynı sağ konumda sessizdir. Salon, ışık ve kilitli orta geniş kamera aynı. Yeni eylem, yeni çağrı, kamera kesmesi, kaydırma veya yapay yavaşlatma ekleme.`
**Ayrı ses yönergesi:** `Konuşma yok; sabit oda tonu, müzik/efekt yok.`

### #10 — `d01_150_observe_08` / `toward_mother_09`
**Görüntü promptu:** `Önceki onaylı son kareden başlayan 8 saniyelik tek çekim. Aynı 30 aylık sentetik Deniz anneye dönük oturur; anne aynı kıyafetle sağında. Üç blok, mat, salon ışığı ve sabit kamera değişmez. Deniz sadece sakin doğal nefes alır; bloklara uzanmaz ve yeniden dönmez. Yeni olay, konuşma, ikinci isim çağrısı, kamera hareketi, kesme veya zaman sıçraması yok.`
**Ayrı ses yönergesi:** `Aynı sabit oda ambiyansı, sessizlik; anne/çocuk konuşması ve müzik yok.`

### #11 — `d01_150_observe_09` / `toward_mother_10`
**Görüntü promptu:** `8 saniye, kesintisiz devam. Verilen önceki son kareyi ilk kare olarak koru; yüz kimliği, saç, kıyafet, beden oranı, oturuş, annenin sağdaki yeri, üç küpün biçim ve yeri, mat, pencere ışığı ve kamera sabit kalsın. Deniz anneye dönük duruşunu sürdürür; yeni hareket/tepki yaratma. Konuşma ve çağrı yok. Kesme, geçiş, zum, ağır çekim yok.`
**Ayrı ses yönergesi:** `Düşük, sabit doğal oda tonu; sessiz anne; müzik ve efekt yok.`

### #12 — `d01_150_observe_10` / `toward_mother_11`
**Görüntü promptu:** `Önceki klibin onaylı son karesini referans al; aynı kadrajda 8 saniyelik devam üret. Deniz aynı anneye dönük sakin oturuşta, eller ve ahşap bloklar aynı yerlerinde. Anne aynı noktada sessiz. Aynı oda/ışık/kamera; yeni nesne yok. Tek kesintisiz gerçek zaman, yeni baş hareketi/çağrı/oyun eylemi yok. Başlangıç ve son durum eşleşsin.`
**Ayrı ses yönergesi:** `Kesintisiz aynı oda tonu, başka ses yok; isim çağrısı tekrarlanmaz.`

### #13 — `d01_150_observe_11` / `toward_mother_12`
**Görüntü promptu:** `8 saniyelik devam klibi. Önceki onaylı son kareyle aynı ilk kareyi kur. Aynı sentetik Deniz'in anneye dönük yüz/baş yönü, kıyafet ve duruş; anne aynı sağ konumda; üç küp ve mat aynı yerde. Salon ışığı ve kilitli kamera değişmesin. Deniz sakin biçimde duruşunu korusun; yeni eylem, çağrı, jest, kesme, zoom veya zaman atlaması ekleme.`
**Ayrı ses yönergesi:** `Sabit oda ambiyansı; konuşma, müzik, efekt yok.`

### #14 — `d01_150_observe_12` / `toward_mother_13`
**Görüntü promptu:** `Önceki klip son karesi referanslı, 8 saniye, tek ve sabit çekim. Aynı 30 aylık Deniz ile anne, aynı yüz/saç/kıyafet, salon, mat, üç blok, ışık ve kadraj. Deniz annesine bakar durumda kalır; yeni baş çevirme veya nesne kullanımı ekleme. Anne sessiz, dokunma/işaret yok. Gerçek zamanlı; kesme/geçiş/yavaşlatma yok.`
**Ayrı ses yönergesi:** `Doğal sabit oda tonu; ek konuşma veya çağrı yok.`

### #15 — `d01_150_observe_13` / `toward_mother_14`
**Görüntü promptu:** `8 saniye. Onaylı önceki son kareden kesintisiz devam: aynı karakterler ve beden konumları, aynı üç blok, aynı oda ve sabit kamera. Deniz anneye dönük sakin duruşu sürdürür. Duruşu değiştirecek yeni hareket, tekrar çağrı, yeni nesne, yetişkin müdahalesi, kesme veya zaman atlaması yok. Son kare bir sonraki klibe doğrudan bağlanabilsin.`
**Ayrı ses yönergesi:** `Konuşmasız düşük oda tonu; ses düzeyi sabit, müzik/efekt yok.`

### #16 — `d01_150_observe_14` / `toward_mother_15`
**Görüntü promptu:** `Önceki son kareyi kesin devam referansı alarak 8 saniye üret. Deniz aynı kıyafetle anneye dönük oturur, anne aynı sağ noktada; mat ve üç blok aynı yerde. Açık duvar ve soldan ışık değişmez; sabit orta geniş kamera aynı. Yalnız doğal nefes; yeni tepki veya eylem yok. Tek plan ve gerçek zaman; çağrı, konuşma, kesme, zoom yok.`
**Ayrı ses yönergesi:** `Aynı sessiz oda ambiyansı; anne suskun; yeni isim çağrısı ve müzik yok.`

### #17 — `d01_150_observe_15` / `toward_mother_16`
**Görüntü promptu:** `8 saniyelik sessiz gözlem devamı. Başlangıç karesi önceki onaylı bitiş karesiyle aynı olsun. Aynı sentetik Deniz'in anneye dönük duruşunu, annenin sağdaki yerini, üç küpün yerlerini, kıyafetleri, ışığı ve sabit kamera kadrajını koru. Yeni hareket/olay veya tekrar çağrı ekleme. Kesintisiz gerçek zaman; görüntü kesmesi ya da yapay yavaşlatma yok.`
**Ayrı ses yönergesi:** `Konuşma/müzik/efekt olmadan aynı doğal oda tonu.`

### #18 — `d01_150_observe_16` / `toward_mother_17`
**Görüntü promptu:** `Önceki klip onaylı son karesinden 8 saniye tek plan devam et. Aynı yüz/saç/kıyafet ve aynı anne-mat-blok yerleşimi; Deniz anneye dönük sakin oturmayı sürdürür. Kamera, ışık, renk ve oda değişmez. Yeni eylem, çağrı, konuşma, temas, işaret, kesme veya zaman atlaması yok. Bir sonraki son klip için aynı pozu koru.`
**Ayrı ses yönergesi:** `Sabit doğal oda tonu; tüm konuşma ve müzik yok.`

### #19 — `d01_150_end` / `toward_mother_18`
**Görüntü promptu:** `8 saniyelik açık bitiş. Önceki son kareyi ilk kare olarak sürdür. Aynı sentetik Deniz annesine dönük oturur; anne aynı sağ konumda sessizdir; üç blok, mat, kıyafet, salon, gün ışığı ve sabit orta geniş kamera aynı. Yeni olay veya hareket ekleme. Son birkaç saniyede ikisi aynı kadrajda sakin kalırken klip doğal biçimde bitsin; kararma/geçiş/başka sahne ekleme.`
**Ayrı ses yönergesi:** `Önceki kliple aynı sabit oda tonu; yeni çağrı/konuşma/müzik/efekt yok. Dosya sonuna kadar ses seviyesi doğal ve sabit kalsın.`

## Otomatik katalog kaydı için metadata

Mevcut katalog eşleyicisi grafın başlangıçtan kategoriye geçiş etiketini/başlığını bulur, o dalın bitişe kadar doğrusal kliplerini toplar ve sayının kategori `videos` uzunluğuna **tam eşit** olmasını şart koşar. Uzun dalın 18 devam klibi mevcut iki `toward_mother` slotuyla eşleşmez; eşleyici dalı sessizce eşlememeli veya video tekrar etmemelidir. Üretim tamamlanınca eşleyici için ayrıca uygulama değişikliği gerekecektir: kategori başına açık slot metadata’sını plan `sceneId + orderInScene` ile bağlayıp 18 sıralı slotu kabul etsin; kategori/toplam klip sayısı eşitliği yerine slot başına benzersiz atama yapsın; boş slotu açık eksik göstersin; mevcut elle eşlemeyi korusun. Graf ve plan yeni, eşleşen `scenarioId`/`planId` ile sürümlenmeli; plan başına 8 saniye klip sınırı korunur.

Her kataloğa alınacak video kaydı şu metadata ile oluşturulmalı (örnek şema, uygulanmış kayıt değildir):

```json
{
  "assetPath": "assets/videos/d01_name_turning/<benzersiz-dosya>.mp4",
  "sha256": "<dosyanın gerçek SHA256 değeri>",
  "durationS": "<kare sayısı / gerçek FPS ile ölçülen süre>",
  "fps": "<dosyadan ölçülen FPS>",
  "width": "<ölçülen genişlik>",
  "height": "<ölçülen yükseklik>",
  "behaviorId": "D01",
  "cardVersion": "0.2",
  "categoryId": "toward_mother",
  "scenarioId": "d01-150s-<sürümlü-kimlik>",
  "planId": "d01-150s-<sürümlü-plan>",
  "sceneId": "d01_150_observe_02",
  "slot": 3,
  "clipCount": 18,
  "continuityReview": "pending_human_review",
  "contentReview": "pending_human_review"
}
```

Katalog kategori sırası `slot` ile açık kaydedilir; dosya adı/tarih sıralama veya kategori kaynağı değildir. Mevcut video kimliği, SHA ve sıra değişirse `catalogId` sürümü de artırılır. İçerik, karakter/nesne devamı, çağrı sayısı/senkronu ve geçişler insan incelemesinden sonra `approved` yapılır. Gerçek süre, FPS, çözünürlük ve SHA çıktı dosyasından ölçülür; JSON’daki hedef süre kopyalanmaz.

## Üretim öncesi gereken kullanıcı kararları ve inceleme

1. Tek anlatıdaki seçilmiş anneye yönelme dalını ve karakter yaşını (bu öneride 30 ay kurmaca) onaylayın; oyuna devam/başka yöne dönme kliplerini bu filme katmayın.
2. Ortak başlangıç çelişkisini çözün: senaryo girdisindeki araba yerine graf/planın blok oyununu mu kullanacağız? Bu taslak blokları seçti. D01 katalogdaki 36 ay kaynak grafıyla 30 ay plan arasındaki kimlik farkı nedeniyle katalogdaki üç kısa video yeni anlatıya bağlanmadan önce tek tek insan tarafından görüntü/ses açısından incelenmeli; uygun değilse mevcut klip sayısı daha az kabul edilip slotlar üretilmeli.
3. Her klibin üretim aracı/karakter referansını ve 8 saniye üst sınırını, ayrı ses üretimi veya #2 çağrı kaydı/diğer kliplerde oda tonu yöntemini kararlaştırın.
4. Görsel süreklilik, tek çağrı, çağrı sesinin anlaşılabilirliği, kesintisiz gözlem ve birleştirme sınırları render sonrası inceleme bekler. Metadata bu onayı vermez.

**Kaynak yolları:** `mobile_skeleton/assets/scenarios/d01_scenario_input.json`, `d01_scenario_graph.json`, `d01_clip_plan.json`, `d01_name_turning_graph.json`, `d01_name_turning_clip_plan.json`; `mobile_skeleton/assets/videos/catalog.json` ve `assets/videos/d01_name_turning/`; `mobile_skeleton/lib/services/catalog_video_matching_service.dart`; `mobile_skeleton/lib/models/scenario_clip_plan.dart`; `mobile_skeleton/docs/KULLANIM_REHBERI.md`, `DEVAM_NOTU.md`; ilgili kayıt klasörleri `C:\Projeler\Norogelisim\calisma\d01_ikinci_video_20261029_174815_c16efd45ec2d4ff7bdaae4d1b267c8ed` ve `d01_inceleme_20261029_001519_6423955a35554b9aa6fbf333c195d6fd`.
