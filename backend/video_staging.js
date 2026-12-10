// Senaryodan bağımsız çekim kuralı: tüm sentetik video prompt'larına eklenir.
// Gerekçe (2026-11-22): tam yan profilde (çocuk yetişkine dönünce kamera ense/kulağı görür) baş pozu, göz yönü ve
// gülümseme modelleri ölçüm yapamıyor (D07'de ağız görünmüyor; D01/D02/D05 bakış kararları belirsizleşiyor).
// Kart D07 de "her iki yüz net seçilir" diyor. Bu yüzden çocuk ve yetişkin kameraya çapraz (yaklaşık 45°) oturur.
// Prompt kuralları: İngilizce, yalnız görünen düzen, olumlu kalıp (Veo olumsuz cümledeki öğeyi üretebiliyor),
// klinik terim yok.
// Sayı/açı yok: klip kuralları prompt'ta açı ve ölçü kullanımını robotik kalıp sayıp yasaklıyor.
const STAGING_LOCK =
  'Seating layout for the whole video: the toddler and the adult sit on the rug a short distance apart, both ' +
  'turned diagonally toward the camera, so both faces and both pairs of hands stay clearly visible in the frame. ' +
  'When the toddler turns to look at the adult, the toddler\'s face stays visible to the camera in a ' +
  'three-quarter view.';

// Video üretim aracının çocuk içeriğini reddetmesini azaltmak için eski hattan (server.js buildVeoPrompt) alınan
// başlık; kullanıcı kararı (2026-11-22): yeni klip planı hattında da her productionPrompt bununla başlar.
const SAFETY_HEADER =
  'CLINICAL PEDIATRIC MEDICAL TRAINING: STANDARDIZED DEVELOPMENTAL SCREENING AND PEDIATRIC RESEARCH. ' +
  'FULLY CLOTHED CHILD AND CLINICIAN. RAW UNEDITED LAB RECORDING.';

// Kart başına çekim gereksinimleri: analiz hatlarının (headpose_benchmark/tools/d0x_hatti.py) ölçebilmesi için
// görüntüde bulunması gereken düzen. Yalnız görünür yerleşim/hareket; klinik eşik veya sonuç içermez.
const CARD_FILMING = Object.freeze({
  D02: 'İşaret edilen hedef nesne çocuğun önündeki halıda/masada değil, odanın uzak bir noktasında (raf veya duvar dibi) dursun ve kadrajda görünsün. Yetişkin işaret ederken kolunu tam uzatsın; işaret parmağı ve kol kameradan net seçilsin.',
  D03: 'Çocuğun isteyeceği oyuncak görünür fakat çocuğun ERİŞEMEYECEĞİ yerde dursun (yüksek raf ya da kapağı kapalı şeffaf kap); çocuğun önünde aynı türden erişilebilir bir oyuncak bulunmasın. Yetişkin çocuğa dönük oturur; çocuk eli/parmağıyla oyuncağa doğru uzanabilir ve yetişkine bakabilir.',
  D05: 'Klibin başında oyuncak çocuğun ELİNDE olsun. Yetişkin çocuğun karşı çaprazında, yüzü görünür; çocuk oyuncağı yetişkine doğru kaldırıp gösterebilir. Oyuncak çocuğun elinde tek parça, kameradan net seçilen bir nesne olsun.',
  D06: 'Yetişkin el çırpmayı göğüs hizasında, vücudunun önünde, iki eli net ayrılıp birleşecek biçimde birkaç kez yapsın. Bu sırada çocuğun iki eli boş ve kadrajda görünür olsun (elinde oyuncak tutmasın).',
  D07: 'Yetişkin gülümsemeye başladığında çocuk yetişkinin yüzüne bakıyor olsun. İki yüz ve iki ağız kameradan net görünsün; yetişkin bu sırada konuşmaz, dokunmaz, gıdıklamaz.',
  D08: 'Yönerge söylenirken yetişkinin elleri kucağında hareketsiz dursun: işaret etmesin, el uzatmasın, avucunu açıp beklemesin, başını/gözünü nesneye çevirmesin. İstenen nesne çocuğun erişebileceği yerde, kadrajda görünsün. Çocuk nesneyi aldıktan SONRA yetişkin almak için elini uzatabilir.',
  D09: 'Çocuğun önünde birkaç tek renkli küp blok ve yanında AĞZI AÇIK bir kutu bulunsun; kutunun içi ve ağzı kameradan görünsün. Bloklar kutunun dışında başlasın.',
  D10: 'Başta tamamen BOŞ, düz beyaz bir kâğıt yere/masaya düz yatırılmış ve kameradan bütünüyle görünür olsun; yanında tek, kalın bir boya kalemi bulunsun. Çocuğun eli kâğıdın üstünü tamamen kapatmasın; çizilen iz kameradan seçilsin.',
});
// Kartın kendi nesne düzeni olduğu için "tek parça oyuncak" kuralının uygulanmadığı kartlar
const MULTI_OBJECT_CARDS = Object.freeze(['D02', 'D03', 'D05', 'D09', 'D10']);

module.exports = { STAGING_LOCK, SAFETY_HEADER, CARD_FILMING, MULTI_OBJECT_CARDS };
