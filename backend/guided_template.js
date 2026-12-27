'use strict';
// Kural tabanlı video planı (uretim_hatti/senaryo_sablon.py'nin uygulama içi karşılığı).
// Gemini kullanılmaz: yapı, zamanlama ve prompt metni denenmiş kart tariflerinden üretilir.
// Yapı (kullanıcı kararı 2026-12-12): sabit 3 × 45 sn = 135 sn, her parçada tam 3 uyaran, olaylar arası 4–9 sn,
// parça 1–2 sonunda 2 sn sakin kapanış (ek yeri), aradaki süre çocuğun kendi başına doğal oyunuyla dolar.
// HappyWan saniyeleri yaklaşık tutar (çoğunlukla 1–3 sn erken); etiketler plandan değil ölçülen zamanlardan çıkarılır.
const { crc32 } = require('node:zlib');

const SEGMENT_SECONDS = 45;
const SEGMENT_COUNT = 3;
const CUES_PER_SEGMENT = 3;
const BASE_SECONDS = 5;          // 1. parça başı sakin oyun
const OPEN_SECONDS = 4;          // 2. ve 3. parça başı (son kareden devam)
const CLOSE_SECONDS = 2;         // parça 1–2 sonu sakinleşme; yalnız son kare önemli
const FINAL_CLOSE_SECONDS = 3;   // parça 3 sonu (en az)
const MIN_GAP = 5;
const MAX_GAP = 9;
const GROUP = { D01: 0, D02: 0, D06: 0, D05: 1, D09: 1, D07: 1, D10: 2, D08: 2 };
const FORBIDDEN = /autis|atypical|delay|diagnos/i;
const REPEATABLE = ['D01', 'D07', 'D06'];

const PLAYS = [
  'stacks two or three cubes on top of each other and then gently knocks them over',
  'lines the cubes up in a row on the rug, one after another',
  'slides one cube slowly back and forth on the rug',
  'picks up a cube, turns it over in {P2} hands and puts it back in a different place',
  'sorts the cubes by colour, moving them into small groups in front of {P3}',
  'rolls a cube slowly between both hands and then sets it down next to the others',
];
const PLAY_RULE = 'during this free play, and only outside the events described above, the {C} does not look at the {A}, ' +
  'does not hold anything up toward the {A}, and does not touch the paper or the crayon; the {A} watches ' +
  'quietly without smiling, pointing, clapping or speaking.';
const CLOSING_POSES = [
  'the {C} quietly holds one toy in {P2} lap and looks down at it, moving very little; the {A} watches {P3} with a relaxed, neutral face, hands resting loosely on {A2} knees.',
  'the {C} sits calmly and gazes toward the window for a moment, hands resting on the rug; the {A} sits still and looks softly at {P3}.',
  'the {C} leans forward a little with both hands resting on the rug near the toys, looking at them without picking anything up; the {A} sits with {A2} hands loosely clasped in {A2} lap.',
  'the {C} sits back and rests {P2} hands in {P2} lap, looking at the toys in front of {P3}; the {A} glances down at the rug and then back at the {C}, otherwise still.',
  'the {C} slowly turns one toy in {P2} hands, almost still, looking at it; the {A} sits quietly with a calm face, one hand resting on {A2} knee.',
  'the {C} sits still and watches {P2} own hands resting on the rug; the {A} leans back slightly and sits quietly.',
];

// (kart, profil) → süre, yetişkinin Türkçe sözü, prompt cümlesi, HappyWan'da denendi mi, gözlem hedefi.
const CARDS = {
  'D01:tipik': { seconds: 6, speech: '{N}', tried: true, target: 'adult face', text: 'the {A} says in Turkish the single word {N}, once. Within about one second the {C} turns {P2} head and looks at the {A}\'s face for about two seconds, then looks back down at what {P} was playing with.' },
  'D01:atipik': { seconds: 6, speech: '{N}', tried: true, target: 'adult face', text: 'the {A} says in Turkish the single word {N}, once. The {C} keeps looking down at what {P} is playing with and does not turn {P2} head or look at the {A}.' },
  'D02:tipik': { seconds: 8, speech: 'Bak', tried: true, target: 'shelf toy', text: 'the {A} says in Turkish the single word Bak, once, and at the same time extends {A2} arm and points at {T}. The {C} turns {P2} head and looks at {T} for about two seconds. The {A} lowers {A2} arm back to {A2} lap.' },
  'D02:atipik': { seconds: 8, speech: 'Bak', tried: true, target: 'shelf toy', text: 'the {A} says in Turkish the single word Bak, once, and at the same time extends {A2} arm and points at {T}. The {C} keeps looking down at what {P} is playing with and does not look where the {A} points. The {A} lowers {A2} arm back to {A2} lap.' },
  'D05:tipik': { seconds: 7, speech: null, tried: true, target: 'adult face', text: 'the {C} picks up one toy, holds it up toward the {A}, looks at the {A}\'s face for a moment as if showing it, then puts it back down.' },
  'D05:atipik': { seconds: 7, speech: null, tried: true, target: 'own toy', text: 'the {C} picks up one toy and looks at it closely in {P2} own hands, turning it over, without holding it up toward the {A} and without looking at the {A}, then puts it back down.' },
  'D06:tipik': { seconds: 7, speech: null, tried: false, target: 'adult hands', text: 'the {A} looks at the {C} and claps {A2} hands three times, then puts {A2} hands back in {A2} lap. About one second later the {C} looks at the {A} and claps {P2} own hands two or three times.' },
  'D06:atipik': { seconds: 7, speech: null, tried: true, target: 'adult hands', text: 'the {A} looks at the {C} and claps {A2} hands three times, then puts {A2} hands back in {A2} lap. The {C} does not clap and does not copy the {A}; {P} keeps playing.' },
  'D07:tipik': { seconds: 6, speech: null, tried: true, target: 'adult face', text: 'the {A} looks at the {C} and gives {P3} a big warm smile without speaking. About one second later the {C} looks up at the {A}\'s face and smiles back clearly, then looks down again.' },
  'D07:atipik': { seconds: 6, speech: null, tried: true, target: 'adult face', text: 'the {A} looks at the {C} and gives {P3} a big warm smile without speaking while the {C} is looking toward the {A}\'s face. The {C} holds a calm, completely neutral unsmiling face while looking at the {A}, then looks back down at the toys.' },
  'D08:tipik': { seconds: 8, speech: 'Kalemi bana ver', tried: true, target: 'adult hand', text: 'the {A} says in Turkish the short sentence Kalemi bana ver, once, with {A2} hands still resting in {A2} lap and without pointing or reaching. About two seconds later the {C} holds the crayon out toward the {A}; only then does the {A} lift one hand and take it.' },
  'D08:atipik': { seconds: 8, speech: 'Kalemi bana ver', tried: true, target: 'adult hand', text: 'the {A} says in Turkish the short sentence Kalemi bana ver, once, with {A2} hands staying in {A2} lap; {A3} does not reach out or point. The {C} does not give the crayon; {P} keeps holding it and keeps scribbling on the paper without looking at the {A}.' },
  'D09:tipik': { seconds: 8, speech: 'Blokları kutuya koy', tried: true, target: 'wooden box', text: 'the {A} says in Turkish the short sentence Blokları kutuya koy, once, without pointing. About one second later the {C} picks up one cube, moves it over the open wooden box and drops it inside.' },
  'D09:atipik': { seconds: 8, speech: 'Blokları kutuya koy', tried: true, target: 'wooden box', text: 'the {A} says in Turkish the short sentence Blokları kutuya koy, once, without pointing. The {C} picks up one cube, moves it toward the open wooden box and holds it above the box, but does not let go; {P} brings the cube back and keeps holding it.' },
  'D10:tipik': { seconds: 10, speech: null, tried: true, target: 'paper', text: 'the {C} picks up the red crayon from the floor next to the paper and scribbles back and forth on the blank white paper, leaving clearly visible red lines, and keeps holding the crayon in {P2} hand.' },
  'D10:atipik': { seconds: 10, speech: null, tried: false, target: 'paper', text: 'the {C} picks up the red crayon, looks at it, taps it lightly on the floor and puts it down again without making any marks on the white paper.' },
};

function fail(code) { throw Object.assign(new Error(code), { code }); }

function normalizeTemplate(raw, behaviorIds) {
  const t = raw && typeof raw === 'object' ? raw : fail('guided_template_invalid');
  const text = (v, max = 160) => typeof v === 'string' && v.trim().length > 0 && v.length <= max;
  if (!text(t.childName, 40) || !/^\p{L}+(?:[-'’]\p{L}+)*$/u.test(t.childName.trim())) fail('guided_template_name_invalid');
  if (!['she', 'he'].includes(t.pronoun) || !['father', 'mother'].includes(t.adult)) fail('guided_template_invalid');
  const pairs = Array.isArray(t.segments) ? t.segments.flat() : t.cards;
  if (!Array.isArray(pairs) || !pairs.every(p => Array.isArray(p) && CARDS[`${p[0]}:${p[1]}`])) fail('guided_template_cards_invalid');
  const used = new Set(pairs.map(p => p[0]));
  if (behaviorIds && (used.size !== behaviorIds.length || behaviorIds.some(id => !used.has(id)))) fail('guided_template_behaviors_mismatch');
  for (const key of ['child', 'voice', 'target', 'scene']) if (t[key] != null && !text(t[key], key === 'scene' ? 900 : 200)) fail('guided_template_invalid');
  return {
    childName: t.childName.trim(), pronoun: t.pronoun, adult: t.adult,
    child: t.child || (t.pronoun === 'she' ? 'toddler girl' : 'toddler boy'),
    voice: t.voice || (t.adult === 'father' ? 'a soft, warm, medium-low male voice speaking Turkish' : 'a soft, warm female voice speaking Turkish'),
    target: t.target || 'the toy on the shelf', scene: t.scene || null,
    cards: Array.isArray(t.cards) ? t.cards.map(p => [p[0], p[1]]) : null,
    segments: Array.isArray(t.segments) ? t.segments.map(s => s.map(p => [p[0], p[1]])) : null,
    bosluk: t.gapSeconds ?? MIN_GAP,
  };
}

function fill(s, t) {
  const map = {
    C: t.child, P: t.pronoun, P2: t.pronoun === 'she' ? 'her' : 'his', P3: t.pronoun === 'she' ? 'her' : 'him',
    A: t.adult, A2: t.adult === 'father' ? 'his' : 'her', A3: t.adult === 'father' ? 'he' : 'she', N: t.childName, T: t.target,
  };
  return s.replace(/\{(C|P3|P2|P|A3|A2|A|N|T)\}/g, (_, k) => map[k]);
}

function groupCards(t) {
  let layout;
  if (t.segments) layout = t.segments;
  else {
    layout = [[], [], []];
    for (const [card, profile] of t.cards) {
      let g = GROUP[card];
      if (g == null) fail('guided_template_card_unsupported');
      if (layout[g].length >= CUES_PER_SEGMENT) g = layout.findIndex(s => s.length < CUES_PER_SEGMENT);
      if (g < 0) fail('guided_template_too_many_cues');
      layout[g].push([card, profile]);
    }
    // Boş yerler malzeme gerektirmeyen uyaranların ikinci denemesiyle dolar (ör. ikinci seslenme, ikinci gülümseme);
    // her kart en çok 2 kez, aynı parçada tekrar etmez. Uzun boş bekleme bırakılmaz.
    const count = id => layout.flat().filter(p => p[0] === id).length;
    for (const segment of layout) {
      while (segment.length < CUES_PER_SEGMENT) {
        const filler = t.cards.find(([id]) => REPEATABLE.includes(id) && count(id) < 2 && !segment.some(p => p[0] === id));
        if (!filler) fail('guided_template_not_enough_cues');
        segment.push([filler[0], filler[1]]);
      }
    }
  }
  if (layout.length !== SEGMENT_COUNT || layout.some(s => s.length !== CUES_PER_SEGMENT)) fail('guided_template_layout_invalid');
  const order = layout.flat().map(p => p[0]);
  if (order.includes('D08') && order.includes('D10') && order.indexOf('D08') < order.indexOf('D10')) fail('guided_template_d08_before_d10');
  return layout;
}

function scheduleSegments(t) {
  const gap = Number(t.bosluk);
  if (!(gap >= 4 && gap <= 5)) fail('guided_template_gap_invalid');
  return groupCards(t).map((segment, i) => {
    const last = i === SEGMENT_COUNT - 1;
    const start = i === 0 ? BASE_SECONDS : OPEN_SECONDS;
    const tail = last ? FINAL_CLOSE_SECONDS : CLOSE_SECONDS;
    const events = segment.map(([card, profile]) => ({ card, profile, ...CARDS[`${card}:${profile}`] }));
    const busy = events.reduce((s, e) => s + e.seconds, 0);
    const slots = last ? events.length : events.length - 1;
    const spare = SEGMENT_SECONDS - start - busy - tail;
    if (spare < (events.length - 1) * gap) fail('guided_template_does_not_fit');
    const between = slots ? spare / slots : 0;
    if (between > MAX_GAP) fail('guided_template_gap_too_long');
    let clock = start;
    for (const e of events) { e.at = Math.round(clock); clock += e.seconds + between; }
    return events;
  });
}

function segmentPrompt(t, events, index, seed) {
  const first = index === 0;
  const last = index === SEGMENT_COUNT - 1;
  const A2 = fill('{A2}', t);
  const A3 = fill('{A3}', t);
  const lines = [
    `One continuous ${SEGMENT_SECONDS} second shot${first ? '' : ' that continues seamlessly from the first frame'}. ` +
    'Static locked camera with no camera movement, no zoom and no pan; the same room, the same two people and the same ' +
    'clothing as the first frame. Natural documentary realism, soft daylight, real-time motion, no cuts. ' +
    `The ${t.adult} stays seated on the floor the whole time; ${A2} hands rest in ${A2} lap unless stated otherwise and ` +
    `${A3} never touches the ${t.child}. ${A2[0].toUpperCase()}${A2.slice(1)} voice is ${t.voice}. ` +
    `The ${t.child} keeps a calm, neutral face and does not smile unless stated otherwise.`,
    first
      ? `From second 0 to second ${BASE_SECONDS} the ${t.child} calmly plays with the toys in front of ${fill('{P3}', t)}, looking down at them.`
      : `From second 0 to second ${OPEN_SECONDS} both stay calm and almost still, exactly as in the first frame, with no sudden movement.`,
  ];
  for (const e of events) {
    lines.push(`At second ${e.at} ${fill(e.text, t)}${e.speech ? ` The ${t.adult} says it only once and does not repeat it.` : ''}`);
  }
  const lastEnd = Math.max(...events.map(e => e.at + e.seconds)) + 1;
  const n = index + 1;
  lines.push(`Between the events the ${t.child} keeps playing naturally on ${fill('{P2}', t)} own, for example the ${t.child} ` +
    `${fill(PLAYS[(seed + n) % PLAYS.length], t)}; ${fill(PLAY_RULE, t)}`);
  const playUntil = last ? SEGMENT_SECONDS : SEGMENT_SECONDS - CLOSE_SECONDS;
  if (lastEnd < playUntil) {
    lines.push(`From second ${lastEnd} to second ${playUntil} the ${t.child} keeps playing naturally on ${fill('{P2}', t)} own: ` +
      `the ${t.child} ${fill(PLAYS[(seed + n + 3) % PLAYS.length], t)}. Nobody speaks.`);
  }
  if (!last) {
    lines.push(`Only in the last ${CLOSE_SECONDS} seconds, from second ${SEGMENT_SECONDS - CLOSE_SECONDS} to second ${SEGMENT_SECONDS}, ` +
      `the play settles into a calm, natural pause and nobody speaks: ${fill(CLOSING_POSES[(seed + n - 1) % CLOSING_POSES.length], t)} ` +
      'The very last frame is almost motionless.');
  }
  lines.push(`Timing rule: the events above happen in this order and none of them starts earlier than its stated second (${
    events.map(e => `second ${e.at}`).join(', ')}); between them the ${t.child} just keeps playing calmly and nothing new happens.`);
  const spoken = events.filter(e => e.speech).map(e => e.at);
  lines.push(spoken.length
    ? `Silence rule: the ${t.adult} speaks only at second ${spoken.join(' and at second ')}. Before that, in between and afterwards ` +
      `${A3} stays completely silent with ${A2} mouth closed; ${A3} never speaks early, never repeats or rephrases a sentence, and says nothing else.`
    : `Silence rule: nobody speaks at any time in this shot; the ${t.adult} stays completely silent with ${A2} mouth closed.`);
  lines.push(`Only the ${t.adult} speaks, and only the Turkish words described above. Quiet room ambience, no music. ` +
    'No on-screen text, no subtitles, no captions, no logos, no watermark.');
  const prompt = lines.join('\n');
  if (FORBIDDEN.test(prompt)) fail('guided_template_forbidden_term');
  return prompt;
}

// Uygulamanın plan sözleşmesine (contractVersion 2) uygun plan; source='template'.
function compileTemplatePlan(rawTemplate, behaviorIds, seed = 'video') {
  const t = normalizeTemplate(rawTemplate, behaviorIds);
  const seedNum = crc32(Buffer.from(String(seed)));
  const scheduled = scheduleSegments(t);
  const cues = [];
  const segments = scheduled.map((events, index) => {
    const startS = index * SEGMENT_SECONDS;
    const endS = startS + SEGMENT_SECONDS;
    const local = events.map((e, j) => ({
      behaviorId: e.card, profile: e.profile, start: e.at, end: e.at + e.seconds,
      observeUntil: j + 1 < events.length ? events[j + 1].at : SEGMENT_SECONDS,
      target: e.target, action: fill(e.text, t), dialogue: e.speech ? fill(e.speech, t) : '', response: e.profile, tried: e.tried,
    }));
    for (const c of local) cues.push({ ...c, start: c.start + startS, end: c.end + startS, observeUntil: c.observeUntil + startS });
    return { index, startS, endS, duration: SEGMENT_SECONDS, cues: local, videoPrompt: segmentPrompt(t, events, index, seedNum) };
  });
  const characters = `A ${t.child} named ${t.childName} and ${t.pronoun === 'she' ? 'her' : 'his'} ${t.adult}, both seated on the floor.`;
  const environment = t.scene || 'A bright living room with a rug, four colourful wooden cubes, an open wooden box, a blank white sheet of paper with a red crayon next to it, and a toy on a low shelf.';
  return {
    contractVersion: 2, source: 'template', duration: SEGMENT_SECONDS * SEGMENT_COUNT, characters, environment, cues, segments,
    untried: cues.filter(c => !c.tried).map(c => `${c.behaviorId} ${c.profile}`),
    imagePrompt: `Create a single photorealistic opening photograph of this fictional scene.\n${characters}\n${environment}\n` +
      `The ${t.child} plays with the cubes; the ${t.adult} sits about one metre away facing ${fill('{P3}', t)}, hands in ${fill('{A2}', t)} lap. ` +
      'Both faces visible in three-quarter view, fixed wide 16:9 shot at child eye level. No text, watermark, split screen or collage.',
    videoPrompt: segments[0].videoPrompt,
  };
}

module.exports = { compileTemplatePlan, normalizeTemplate, CARDS, SEGMENT_SECONDS, SEGMENT_COUNT };
