// Çoklu davranışlı sentetik videolar için sabit oda haritası ve akış düzeni (2026-11-22, kullanıcı kararı).
// Amaç: her senaryoda kesintisiz akış — bütün nesneler İLK KAREDEN itibaren odada, her nesne akışta gerektiği an
// yetişkinin elle taşımasıyla yerine gider; sonradan kadraja nesne eklenmez (Veo nesne çoğaltma/kaybetme yapıyor).
// Yalnız görünür yerleşim ve hareket; klinik eşik, sonuç veya tanı içermez. Nesneler varsayılan öneridir:
// istek bağlamında farklı nesne verilmişse o kullanılır (anlatı/klip istemleri bunu söyler).

// Kart grupları: aynı ortam düzenini paylaşan davranışlar. Akış grupları bu sırayla dolaşır.
const GROUPS = Object.freeze([
  { id: 'G1', title: 'Sosyal yönelim (yalnız ana oyuncak)', cards: ['D01', 'D07', 'D06'] },
  { id: 'G2', title: 'Ortak dikkat ve isteme (uzak raf)', cards: ['D02', 'D03', 'D05'] },
  { id: 'G3', title: 'Yönerge ve oyun (yetişkinin yanındaki sepet)', cards: ['D08', 'D04'] },
  { id: 'G4', title: 'Önüne getirilen malzemeyle ince motor', cards: ['D09', 'D10'] },
]);
// Akış sırası gerekçesi: D01 çocuk henüz oyuna dalmışken ilk; D01'de yetişkine dönen çocuk D07 için hazır;
// D06'da eller boşalır. D02/D03 uzak rafı kullanır; D03'te istenen oyuncak D05'te çocuğun elinde gösterilecek
// nesne olur. D08/D04 yan sepetten; D09/D10 masa başı malzeme en sona (önceki nesneleri örtmesin).
const FLOW_ORDER = Object.freeze(GROUPS.flatMap(g => g.cards));

// Bölgeler: ÖN = çocuğun önündeki halı; YAN = yetişkinin yanında, çocuğun erişebileceği halı/sepet;
// RAF = arka duvardaki alçak raf (kadrajda, çocuğun erişemeyeceği yükseklik ve uzaklıkta).
const MAIN_TOY = { tr: 'tek parça sade ahşap oyuncak tekne (ÖN)', en: 'a single plain wooden toy boat on the rug directly in front of the toddler' };
const CARD_OBJECTS = Object.freeze({
  D02: { tr: 'RAF: sol uçta kırmızı oyuncak araba, sağ uçta mavi top (birbirinden uzak; işaret hedefi biri)',
    en: 'a red toy car on the left end and a blue ball on the right end of a low wooden shelf against the far wall' },
  D03: { tr: 'RAF üst katında, kapağı kapalı şeffaf plastik kutu içinde sarı oyuncak ayı (görünür, erişilemez)',
    en: 'a small yellow teddy bear inside a closed clear plastic box on the top of the shelf' },
  D05: { tr: 'YAN sepette turuncu lastik ördek (D03 de seçiliyse ayrı nesne yok: D03 ayısı gösterilir)',
    en: 'an orange rubber duck in a low woven basket beside the adult' },
  D08: { tr: 'YAN halıda, çocuğun uzanabileceği yerde yeşil yumuşak oyuncak köpek',
    en: 'a small green plush toy dog on the rug beside the adult, within the toddler\'s reach' },
  D04: { tr: 'YAN sepette oyuncak çay fincanı ve kaşık',
    en: 'a toy teacup and a toy spoon in the woven basket beside the adult' },
  D09: { tr: 'YAN halıda dört tek renkli ahşap küp blok ve ağzı açık ahşap kutu',
    en: 'four single-colour wooden cube blocks and an open wooden box on the rug beside the adult' },
  D10: { tr: 'YAN sepette boş beyaz kâğıt ve tek kalın boya kalemi',
    en: 'a blank white sheet of paper and one thick crayon in the woven basket beside the adult' },
});
// Davranış bloğundan önceki nötr geçişte yapılacak hazırlık (yetişkinin sakin el hareketiyle). `prev` = önceki kart.
const PREP = Object.freeze({
  D01: () => 'Başlangıç: çocuk ana oyuncakla kendi başına oynar, yetişkine bakmaz; yetişkin yan-önde sakin oturur.',
  D07: prev => prev === 'D01' ? 'D01 sonunda yetişkine dönen çocuk ona bakarken yetişkin sakin bekler; ek hazırlık yok.'
    : 'Yetişkin çocuğa dönük sakin oturur; çocuk kendiliğinden başını kaldırıp yetişkinin yüzüne bakar.',
  D06: () => 'Çocuk ana oyuncağı önüne bırakır; iki eli boş ve görünür olur. Yetişkin ellerini göğüs hizasına getirir.',
  D02: () => 'Geçişte yetişkin yalnız oturuşunu hafifçe düzeltir; elleri kucağında kalır, kolunu kaldırmaz, işaret ETMEZ ve rafa bakmaz (geçiş klibinde "prepare pointing", "toward the shelf" gibi ifadeler video aracına erken işaret ettiriyor). İşaret yalnız uyaran klibinde "Bak!" ile birlikte başlar. Raf nesneleri ilk kareden beri yerinde. İşaret hedefi TEK nesnedir: rafın sağ ucundaki mavi top; kırmızı araba ve ayı işaret edilmez.',
  D03: () => 'Ek hazırlık yok: raftaki kapalı şeffaf kutudaki oyuncak ilk kareden beri görünür; yetişkin çocuğa dönük oturur.',
  D05: prev => prev === 'D03' ? 'Üç ayrı geçiş klibiyle (her klipte tek fiziksel adım; yetişkin uzanamaz, yürüyerek gider): (1) yetişkin kalkıp rafa yürür ve yanında durur, eli boş; (2) şeffaf kutuyu raftan iki eliyle alır (raf üstü boşalır), getirip çocuğun yanına diz çöker ve kutuyu halıya koyar; (3) kapağı açar, oyuncak ayıyı çıkarıp çocuğa verir, çocuk iki eliyle alır. Kutu ve ayı tektir; başka yerde yeniden belirmez.'
    : 'Yetişkin sepetten turuncu ördeği alıp çocuğa verir; çocuk onu elinde tutar.',
  D08: () => 'Çocuk elindekini önüne bırakır; yetişkin ellerini kucağına koyar; yeşil köpek ilk kareden beri yanda, erişilebilir yerde.',
  D04: () => 'Yetişkin sepetten oyuncak fincan ve kaşığı alıp çocuğun önüne koyar.',
  D09: () => 'Yetişkin dört bloğu ve ağzı açık kutuyu yandan çocuğun önüne kaydırır; önceki nesneleri yana alır.',
  D10: () => 'Yetişkin blokları/kutuyu ve önceki nesneleri yana alır; sepetten boş beyaz kâğıdı çocuğun önüne düz koyar, kalemi yanına bırakır.',
});

function orderBehaviors(ids) {
  return [...ids].sort((a, b) => FLOW_ORDER.indexOf(a) - FLOW_ORDER.indexOf(b));
}
function objectsFor(ids) {
  const set = new Set(ids);
  return Object.entries(CARD_OBJECTS)
    .filter(([id]) => set.has(id) && !(id === 'D05' && set.has('D03')))   // D03+D05: aynı ayı kullanılır
    .map(([id, o]) => ({ id, ...o }));
}
// İngilizce oda haritası cümlesi: ilk kare görseline ve her klibin nesne kalıcılığı cümlesine aynen girer.
function roomMapEn(ids) {
  const parts = [MAIN_TOY.en, ...objectsFor(ids).map(o => o.en)];
  return `Room layout, unchanged in every frame: ${parts.join('; ')}.`;
}
function flowPlanTr(ids) {
  const ordered = orderBehaviors(ids);
  const groups = GROUPS.map(g => ({ ...g, cards: g.cards.filter(c => ordered.includes(c)) })).filter(g => g.cards.length);
  const objects = [`- ${MAIN_TOY.tr}`, ...objectsFor(ordered).map(o => `- ${o.id}: ${o.tr}`)];
  const steps = ordered.map((id, i) => `${i + 1}. ${id} — hazırlık: ${PREP[id](ordered[i - 1])}`);
  return { ordered, groups, text: `ODA HARİTASI VE AKIŞ (sabit; kesintisiz akış için):
Gruplar: ${groups.map(g => `${g.title}: ${g.cards.join(', ')}`).join(' | ')}.
Davranış blok sırası: ${ordered.join(' → ')} (bu sıradan sapma).
İlk kareden itibaren odada bulunan nesneler (yalnız bunlar; sonradan nesne ekleme, istekte farklı nesne verilmişse aynı bölgeye onu koy):
${objects.join('\n')}
Her blok öncesindeki nötr geçişte yapılacak hazırlık (nesneler yalnız yetişkinin sakin el hareketiyle yer değiştirir, kendiliğinden kaybolmaz/çoğalmaz):
${steps.join('\n')}
Kapanış: son kullanılan nesneler bırakıldığı yerde kalır; yeni nesne veya uyaran yok.` };
}

module.exports = { GROUPS, FLOW_ORDER, MAIN_TOY, CARD_OBJECTS, orderBehaviors, objectsFor, roomMapEn, flowPlanTr };
