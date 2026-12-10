const test = require('node:test');
const assert = require('node:assert/strict');
const layout = require('../video_scene_layout');

test('Akış sırası grupları kapsar ve seçimi sabit sıraya dizer', () => {
  assert.deepEqual([...layout.FLOW_ORDER].sort(), ['D01', 'D02', 'D03', 'D04', 'D05', 'D06', 'D07', 'D08', 'D09', 'D10']);
  assert.deepEqual(layout.orderBehaviors(['D10', 'D02', 'D01', 'D05', 'D03']), ['D01', 'D02', 'D03', 'D05', 'D10']);
});

test('Oda haritası yalnız seçilen kartların nesnelerini içerir; D03+D05 aynı nesneyi paylaşır', () => {
  const only01 = layout.roomMapEn(['D01']);
  assert.ok(only01.includes(layout.MAIN_TOY.en));
  assert.ok(!only01.includes('shelf') && !only01.includes('basket'));
  const both = layout.objectsFor(['D03', 'D05']).map(o => o.id);
  assert.deepEqual(both, ['D03']);
  const all = layout.roomMapEn(layout.FLOW_ORDER);
  for (const id of ['D02', 'D03', 'D04', 'D08', 'D09', 'D10']) assert.ok(all.includes(layout.CARD_OBJECTS[id].en), id);
  assert.doesNotMatch(all, /autis|atypical|delay|diagnos|\bno\b/i);
});

test('Akış metni her blok için hazırlık adımı verir; D05 öncesinde D03 varsa ayı verilir', () => {
  const { ordered, text } = layout.flowPlanTr(['D05', 'D03', 'D01']);
  assert.deepEqual(ordered, ['D01', 'D03', 'D05']);
  assert.match(text, /D01 → D03 → D05/);
  assert.match(text, /3\. D05 — hazırlık: .*oyuncak ayıyı/);
  assert.ok(!layout.flowPlanTr(['D05']).text.includes('ayıyı'));
});

// Not (2026-12-10): klip planı istemine "ilk kare/oda haritası" ekleyen yerel değişiklik, uzak entegrasyon
// sürümü alındığı için scenario_clip_generation.js'ten çıktı; o test yedekte (psikolojiksel_yerel_yedek_2026-12-10).
