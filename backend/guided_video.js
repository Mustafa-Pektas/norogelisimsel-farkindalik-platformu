'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const { validateRequest, loadCard, requestBehaviors } = require('./scenario_input_generation');
const { describeAgeGroup } = require('./scenario_age_group');
const { CARD_FILMING } = require('./video_staging');
const { extractLastFrame } = require('./video_media');
const { compileTemplatePlan, normalizeTemplate, SEGMENT_SECONDS: TEMPLATE_SEGMENT_SECONDS,
  SEGMENT_COUNT: TEMPLATE_SEGMENT_COUNT } = require('./guided_template');
const { speechGate, findSeamCut, trimVideo } = require('./video_seam');

const MAX_SEGMENT_SECONDS = 45;
const MAX_TOTAL_SECONDS = 180;
const timedCards = new Set(['D01', 'D02', 'D06', 'D07', 'D08']);
const string = { type: 'string' };
const integer = { type: 'integer' };
const object = properties => ({ type: 'object', properties, required: Object.keys(properties), additionalProperties: false });
const schema = object({
  duration: integer, characters: string, roomBackground: string, environment: string, opening: string,
  cues: { type: 'array', items: object({ behaviorId: string, start: integer, end: integer,
    observeUntil: integer, target: string, action: string, dialogue: string, response: string }) },
  ambientBeats: { type: 'array', items: object({ start: integer, end: integer, action: string }) },
});
const geminiSchema = (() => {
  const strip = node => {
    if (!node || typeof node !== 'object') return node;
    const copy = Array.isArray(node) ? node.map(strip) : {};
    if (!Array.isArray(node)) {
      for (const [k, v] of Object.entries(node)) if (k !== 'additionalProperties') copy[k] = strip(v);
    }
    return copy;
  };
  return strip(schema);
})();

function requireValue(value, code) {
  if (!value) throw Object.assign(new Error(code), { code });
}

function validText(value, max = 1500) {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= max;
}

function sanitizeNote(value, max = 400) {
  if (value == null) return null;
  requireValue(typeof value === 'string', 'guided_revision_invalid');
  const cleaned = value.replace(/[\r\n\t]+/g, ' ').trim();
  if (!cleaned) return null;
  requireValue(cleaned.length <= max, 'guided_revision_invalid');
  return cleaned;
}

function minimumDuration(request) {
  return 2 + requestBehaviors(request).reduce((seconds, ref) => seconds + (timedCards.has(ref.behaviorId) ? 11 : 2), 0);
}

const FROZEN_POSE_RE = /\b(motionless|frozen|statue|unmoving|staring blankly|rigidly still|completely still)\b/i;
const SIDE_PROFILE_RE = /\b(sits? opposite|sitting opposite|facing each other across|across from each other|strict side profile)\b/i;
const FORBIDDEN_CLINICAL_RE = /\b(autis\w*|atypical|neurodivergent|developmental delay|disorder|diagnos\w*|unhealthy|impaired)\b/i;
const VALID_BEHAVIOR_PROFILES = new Set(['tipik', 'atipik', 'belirsiz']);
const PROFILE_FIXED_RESPONSE = Object.freeze({ tipik: 'orient', atipik: 'remain', belirsiz: 'unclear' });
// Strip negated clauses ("without smiling", "does not clap", "never dropping", "zero marks") before checking
// whether an "atipik" response accidentally describes completing the typical target action.
const NEGATED_CLAUSE_RE = /\b(?:without|never|no|not|neither|nor|zero|refrains?\s+from|avoids?)\b[^.,;()]*/gi;
const CHILD_ACTOR_RE = /\b(?:child|toddler|girl|boy|he|she|they)\b/i;
const ATYPICAL_ACCIDENTAL_COMPLETION_RE = Object.freeze({
  D03: /\b(?:extends?\s+(?:an?\s+)?index\s+finger|points?\s+(?:clearly\s+)?(?:with\s+(?:an?\s+)?index\s+finger\s+)?(?:at|toward))\b/i,
  D04: /\b(?:pretend\s+feed\w*|feeds?\s+the\s+doll|tilts?\s+(?:the\s+)?(?:empty\s+)?(?:toy\s+)?cup\s+(?:at|to|toward)\s+the\s+doll'?s?\s+mouth)\b/i,
  D05: /\b(?:lifts?\s+(?:and\s+)?(?:holds?\s+|shows?\s+)?(?:the\s+)?\w+\s+(?:up\s+)?toward\s+the\s+(?:adult|mother|father|grandmother|grandfather|teacher|aunt|uncle|caregiver)|shows?\s+(?:the\s+)?\w+\s+to\s+the\s+(?:adult|mother|father|caregiver))\b/i,
  D06: /\b(?:claps?\s+back|claps?\s+(?:both\s+|their\s+|his\s+|her\s+)?hands|imitates?\s+the\s+clap\w*)\b/i,
  D07: /\b(?:smiles?\s+back|returns?\s+(?:a\s+|the\s+)?(?:warm\s+|broad\s+)?smile|gives?\s+(?:a\s+|the\s+)?(?:warm\s+|broad\s+)?smile)\b/i,
  D08: /\b(?:hands?\s+(?:it|the\s+[\w\s]{1,25}?)\s+(?:over\s+)?to\s+the\s+(?:adult|mother|father|grandmother|grandfather|teacher|aunt|uncle|caregiver)|gives?\s+(?:it|the\s+[\w\s]{1,25}?)\s+to\s+the\s+(?:adult|mother|father|caregiver)|delivers?\s+(?:it|the\s+[\w\s]{1,25}?)\s+to)\b/i,
  D09: /\b(?:drops?\s+(?:it|the\s+[\w\s]{1,25}?)\s+(?:clearly\s+)?(?:in|into|inside)\s+the\s+(?:box|bucket|basket|container)|places?\s+(?:it|the\s+[\w\s]{1,25}?)\s+(?:in|into|inside)\s+the\s+(?:box|bucket|basket|container))\b/i,
  D10: /\b(?:scribbles?\s+(?:across|on|back\s+and\s+forth)|draws?\s+(?:visible\s+|colored\s+)?(?:lines?|marks?|scribbles?)\s+on\s+the\s+paper|leaves?\s+(?:clearly\s+)?(?:visible\s+)?(?:colored\s+)?(?:scribble|lines?|marks?))\b/i,
});

const ADULT_SUBJECT_RE = /^\s*(?:the\s+)?(?:adult|mother|father|grandmother|grandfather|aunt|uncle|teacher|caregiver)\b/i;

function violatesAtypicalOutcome(behaviorId, responseText) {
  const re = ATYPICAL_ACCIDENTAL_COMPLETION_RE[behaviorId];
  if (!re || typeof responseText !== 'string') return false;
  for (const rawClause of responseText.split(/[.;,]+|\b(?:while|as|when)\b/i)) {
    const clause = rawClause.replace(NEGATED_CLAUSE_RE, ' ').trim();
    if (!clause) continue;
    const match = re.exec(clause);
    if (!match) continue;
    const before = clause.slice(0, match.index);
    // Ignore adult stimulus clauses ("Adult claps hands...", "while the mother gives a broad warm smile")
    // unless a child subject appears later before the matched verb.
    if (ADULT_SUBJECT_RE.test(before) && !CHILD_ACTOR_RE.test(before)) continue;
    return true;
  }
  return false;
}

function normalizeBehaviorProfiles(raw, behaviorIds) {
  if (raw == null) return null;
  requireValue(typeof raw === 'object' && !Array.isArray(raw), 'guided_behavior_profiles_invalid');
  const allowed = new Set(behaviorIds);
  const entries = Object.entries(raw);
  if (!entries.length) return null;
  const out = {};
  for (const [id, value] of entries) {
    requireValue(allowed.has(id) && typeof value === 'string' && VALID_BEHAVIOR_PROFILES.has(value), 'guided_behavior_profiles_invalid');
    out[id] = value;
  }
  for (const id of behaviorIds) {
    if (!out[id]) out[id] = 'tipik';
  }
  return out;
}

// Purely observable, non-clinical filming/action guidance per card & target outcome.
// Every "atipik" (not_observed) and "belirsiz" (uncertain) case MUST still satisfy the card's valid observation
// opportunity (e.g., child clearly sees adult smile in D07, child shows interest in D03, toys in reach for D04/D09/D10)
// so downstream evaluators score not_observed/uncertain rather than not_assessable.
const CARD_PROFILE_GUIDANCE = Object.freeze({
  D01: {
    tipik: 'response="orient": adult calls name once with still hands; child briskly turns head toward speaker within 1–2 s.',
    atipik: 'response="remain": adult calls name once clearly with still hands while child plays; child stays deeply absorbed in the foreground toy for the full 10 s without turning toward speaker.',
    belirsiz: 'response="unclear": adult calls name once with still hands; child ignores the call for 6 s, then gives only a brief slight late sideways glance.',
  },
  D02: {
    tipik: 'response="orient": adult points clearly at distant opposite-side shelf target and says "Bak"; child turns head toward that distant target.',
    atipik: 'response="remain": adult clearly extends arm pointing at the distant opposite-side shelf target and says "Bak"; child keeps looking down at foreground toy (or glances only at adult) and never turns toward the distant shelf target.',
    belirsiz: 'response="unclear": adult points and says "Bak"; child shifts head slightly without settling clearly on the distant target.',
  },
  D03: {
    tipik: 'Child notices the inaccessible toy in the closed clear box/high shelf and clearly extends an index finger pointing toward it to request it.',
    atipik: 'Child visibly looks up at the inaccessible toy inside the closed clear box/high shelf showing clear interest (staring intently or briefly reaching open-handed), then turns back to foreground toys WITHOUT extending an index-finger point.',
    belirsiz: 'Child lifts an open hand vaguely toward the upper shelf area without forming a clear index-finger point.',
  },
  D04: {
    tipik: 'Child grasps the completely dry, empty miniature toy cup, brings it up to the doll\'s mouth, tilts it silently in clear pretend feeding, and sets it down.',
    atipik: 'With the doll and dry empty toy cup directly in front, child handles them non-symbolically (turns the empty cup upside down, taps it on the surface, or holds the doll by the arm) WITHOUT ever bringing the cup to the doll\'s mouth or pretending to feed.',
    belirsiz: 'Child briefly moves the empty cup near the doll\'s lap/chest without clearly tilting it at the doll\'s mouth.',
  },
  D05: {
    tipik: 'Child lifts the foreground toy forward toward the adult\'s view while orienting toward the adult to share it, then sets it back down.',
    atipik: 'Child holds and closely examines the foreground toy in their own hands near their chest/lap (turning wheels or rotating it) for the whole window WITHOUT lifting it toward the adult or glancing up at the adult.',
    belirsiz: 'Child briefly raises the toy in mid-air while looking only at the toy itself, never orienting toward the adult.',
  },
  D06: {
    tipik: 'Adult claps hands three times clearly at chest height (hands visibly opening wide and meeting); child notices, lifts both empty hands, and claps back clearly.',
    atipik: 'Adult claps hands three times clearly and rhythmically at chest height in child\'s view (hands visibly opening wide and meeting) while child\'s hands are empty; child briefly looks toward the clapping hands (clearly seeing the model), then does NOT clap and keeps hands down calmly on the lap or surface.',
    belirsiz: 'Adult claps hands three times clearly at chest height; child notices and lifts both hands slightly near chest without bringing palms together.',
  },
  D07: {
    tipik: 'Child looks toward the adult\'s face while the adult gives a broad warm silent smile (no speaking or touching); child clearly smiles back.',
    atipik: 'Child looks directly toward the adult\'s face while the adult gives a broad warm silent smile (no speaking or touching); while visibly looking at the adult\'s face (both faces and mouths sharp in three-quarter view), the child maintains a completely calm, neutral, unsmiling expression, then calmly looks back down at the toys.',
    belirsiz: 'Child looks at the adult\'s smiling face with a faint ambiguous lip movement that is neither a clear smile nor fully neutral.',
  },
  D08: {
    tipik: 'Adult speaks the short Turkish request once keeping both hands still; child picks up the requested toy right-side up and hands it to the adult (adult extends hand only after child lifts the toy).',
    atipik: 'Adult speaks the short Turkish request clearly once while keeping BOTH hands completely still on the lap/table edge for the entire 10 s window (never reaching out or opening palm); child stays calmly focused holding or resting hands on the toy in place with minimal movement, without extending or handing it to the adult.',
    belirsiz: 'Adult speaks the short Turkish request with both hands still; child lifts the requested toy slightly toward the middle then sets it right back down without delivering it.',
  },
  D09: {
    tipik: 'Child picks up a block beside the wide open box/bucket, carries it over the rim, and drops it clearly inside the container.',
    atipik: 'Child actively picks up a block right beside the wide open empty box/bucket, rotates or taps it on the table/rim, and sets it back down OUTSIDE the container — never dropping it inside.',
    belirsiz: 'Child holds the block briefly hovering above the open container rim, then pulls it back out without releasing it inside.',
  },
  D10: {
    tipik: 'Child grasps the thick crayon beside the blank white paper and moves the tip firmly across the paper, leaving clearly visible colored scribble lines.',
    atipik: 'Child picks up the thick crayon right beside the completely blank white paper, rolls and inspects it in their fingers or taps it gently on the table edge, and sets it back down beside the completely clean unmarked white paper — zero marks drawn on the paper.',
    belirsiz: 'Child touches the crayon tip once lightly to a single spot on the blank paper without moving it to draw a clear line.',
  },
});

const responseActions = {
  orient: 'The child briskly turns their head toward the specified target at normal everyday speed (never slow motion), holds brief visual focus, then naturally looks back to play.',
  remain: 'The child remains deeply absorbed looking steadily down at their foreground toy in their hands at normal everyday speed, keeping their head and eyes fixed on the toy without turning toward or glancing at the specified target for the entire window.',
  unclear: 'The child stays absorbed in their foreground toy for the first 6 seconds without reacting, then gives only a brief, slight, delayed partial head shift sideways (never clearly orienting to the specified target) before returning to play. Keep the face and direction of the glance clearly visible.',
};

const WIDE_FRAMING =
  'Fixed wide 16:9 candid shot stepped well back at child eye level with generous margins so every head, shoulder, and target stays uncropped; natural open-V seating with child center-front in three-quarter view, every face and pair of hands fully visible and separate, soft frontal daylight.';

const STILL_CAMERA_LEAD =
  'Wide 16:9 candid photo stepped well back at child eye level (deep-focus 35mm lens, f/8), open-V three-quarter seating angled forward toward the camera (side-by-side behind any table, never opposite ends, unposed, adults calm/unsmiling, neither looking at camera), leaving 12–15 percent clear space above heads and 8–10 percent clear margin on left and right so heads, shoulders, elbows, and shelf targets stay uncropped.';

const STILL_FRAMING =
  'Child upright center-front in three-quarter view; every face and pair of hands fully visible and separate and tack-sharp; interactive toys arranged in unobstructed foreground right in front of the child at true toddler scale (tiny palm-sized (5–6 cm) pieces smaller than the child\'s hand, compact shoebox-sized containers, single-copy items matching exact counts). Even soft frontal daylight across every face against a solid matte rear wall behind participants. Room layout, unchanged in every frame: clean unedited candid photograph at time zero.';

function buildImagePrompt(plan) {
  const roomBg = plan.roomBackground?.trim();
  const distantTargets = Array.isArray(plan.cues)
    ? [...new Set(plan.cues
        .filter(c => ['D02', 'D03'].includes(c.behaviorId) && typeof c.target === 'string' && c.target.trim())
        .map(c => c.target.trim()))]
    : [];
  return [
    STILL_CAMERA_LEAD,
    `Characters: ${plan.characters}`,
    `Setting: ${roomBg ? `${roomBg} ` : ''}${plan.environment}`,
    `Initial pose and objects: ${plan.opening}`,
    ...(distantTargets.length ? [`Must stay clearly visible in background: ${distantTargets.join('; ')}.`] : []),
    STILL_FRAMING,
  ].join('\n');
}

const NATURAL_TRANSITIONS = 'Real-time 24fps candid home-video motion at brisk everyday speed — never slow motion, stiff posture, or held poses. Perform each event once at its stated time. When an active response occurs, it finishes crisply in 1–2 seconds and ends as soon as the movement is complete; for non-response or delayed-response observation windows, strictly follow the stated wait, gaze, and neutral-expression instructions for the entire window. Outside cue windows, natural play continues actively with the current toy (never picking up a different cue\'s untouched prop ahead of schedule), while every visible person stays genuinely alive and expressive — eyes following the play, natural posture/weight shifts, relaxed neutral-to-pleasant facial expressions (smiling ONLY during an explicit D07 cue), and casual unforced hand adjustments — never freezing hands motionless on knees or sitting woodenly.';

function buildSoundRule(hasD06 = false) {
  const foley = hasD06
    ? 'soft realistic toy taps, gentle cloth or paper rustle, natural hand claps ONLY during the explicit D06 clapping cue, and quiet everyday playroom ambience'
    : 'soft realistic toy taps, gentle cloth or paper rustle, and quiet everyday playroom ambience (no clapping sounds)';
  return `Sound: natural everyday room acoustics with ${foley} — strictly no background music, no intro chords, no audible sighing, sniffing, or loud rattling. Speak only the scripted Turkish dialogue once clearly in a warm natural everyday voice at its stated time. One continuous static camera shot: no cuts, zoom, subtitles, captions, or object teleportation.`;
}
const SOUND_RULE = buildSoundRule(false);

function buildCueLines(cues, ambientBeats = [], segmentDuration = null) {
  const lines = cues.map(c => {
    const spoken = c.dialogue
      ? ` Dialogue: ${JSON.stringify(c.dialogue)} once in warm, clear everyday Turkish (audio only, no text).`
      : '';
    return {
      start: c.start,
      end: c.observeUntil,
      line: `${c.start}–${c.end} s: ${c.action}${spoken}\nObservation window ${c.end}–${c.observeUntil} s: ${c.response} Target: ${c.target}.`,
    };
  });
  for (const beat of ambientBeats) {
    lines.push({ start: beat.start, end: beat.end, line: `Quiet play at ${beat.start}–${beat.end} s: ${beat.action}` });
  }
  lines.sort((a, b) => a.start - b.start);
  const out = [];
  if (lines.length && lines[0].start >= 2) {
    out.push(`0–${lines[0].start} s: Natural everyday play begins right from the opening frame with the current foreground toy before any cue or speech.`);
  }
  for (const item of lines) out.push(item.line);
  const lastEnd = lines.reduce((m, item) => Math.max(m, item.end ?? item.start), 0);
  if (Number.isInteger(segmentDuration) && lines.length && segmentDuration - lastEnd >= 3) {
    out.push(`${lastEnd}–${segmentDuration} s: Calm, steady natural play continues with the current toy in resting positions through the end of the segment.`);
  }
  return out;
}

function buildSegments(totalDuration, cues, setup, continuationSetup = setup, ambientBeats = []) {
  // Exact DP over [0, totalDuration]: every segment in [2, MAX_SEGMENT_SECONDS],
  // never cuts any cue or observation window, minimizes segment count then sum of squares (most balanced).
  const validCut = t => !cues.some(c => c.start < t && c.observeUntil > t);
  const minSegs = new Array(totalDuration + 1).fill(Infinity);
  const minCost = new Array(totalDuration + 1).fill(Infinity);
  const prev = new Array(totalDuration + 1).fill(-1);
  minSegs[0] = 0;
  minCost[0] = 0;
  for (let t = 2; t <= totalDuration; t++) {
    if (!validCut(t)) continue;
    const minP = Math.max(0, t - MAX_SEGMENT_SECONDS);
    for (let p = minP; p <= t - 2; p++) {
      if (minSegs[p] === Infinity) continue;
      const segLen = t - p;
      const candSegs = minSegs[p] + 1;
      const candCost = minCost[p] + segLen * segLen;
      if (candSegs < minSegs[t] || (candSegs === minSegs[t] && candCost < minCost[t])) {
        minSegs[t] = candSegs;
        minCost[t] = candCost;
        prev[t] = p;
      }
    }
  }
  requireValue(minSegs[totalDuration] < Infinity, 'guided_timeline_invalid');
  const ranges = [];
  for (let cur = totalDuration; cur > 0; cur = prev[cur]) {
    ranges.push({ startS: prev[cur], endS: cur });
  }
  ranges.reverse();
  for (const cue of cues) {
    requireValue(ranges.some(r => cue.start >= r.startS && cue.observeUntil <= r.endS), 'guided_timeline_invalid');
  }
  requireValue(ranges.every(r => r.endS - r.startS >= 2 && r.endS - r.startS <= MAX_SEGMENT_SECONDS), 'guided_timeline_invalid');
  // Assign each ambientBeat to the single segment containing its largest overlap so boundary-straddling beats
  // neither vanish nor duplicate across a seam.
  const assignedBeats = ranges.map(() => []);
  for (const beat of ambientBeats) {
    let bestIdx = -1;
    let bestOverlap = 0;
    for (let i = 0; i < ranges.length; i++) {
      const overlap = Math.min(beat.end, ranges[i].endS) - Math.max(beat.start, ranges[i].startS);
      if (overlap > bestOverlap) {
        bestOverlap = overlap;
        bestIdx = i;
      }
    }
    if (bestIdx >= 0) {
      const r = ranges[bestIdx];
      const clampedStart = Math.max(beat.start, r.startS);
      const clampedEnd = Math.min(beat.end, r.endS);
      if (clampedEnd > clampedStart) {
        assignedBeats[bestIdx].push({ ...beat, start: clampedStart - r.startS, end: clampedEnd - r.startS });
      }
    }
  }
  return ranges.map((range, index) => {
    const duration = range.endS - range.startS;
    const segCues = cues
      .filter(c => c.start >= range.startS && c.observeUntil <= range.endS)
      .map(c => ({
        ...c,
        start: c.start - range.startS,
        end: c.end - range.startS,
        observeUntil: c.observeUntil - range.startS,
      }));
    const header = index === 0
      ? `Generate ${duration} seconds from the supplied opening image as one continuous natural shot.`
      : `Continue seamlessly for ${duration} seconds from the supplied opening image (the exact final frame of segment ${index} of ${ranges.length}).`;
    const segBeats = assignedBeats[index];
    const bodyLines = segCues.length || segBeats.length
      ? [NATURAL_TRANSITIONS, ...buildCueLines(segCues, segBeats, duration)]
      : ['Continue calm, natural play in the same room without introducing any new cue or speech.'];
    const segSoundRule = buildSoundRule(segCues.some(c => c.behaviorId === 'D06'));
    const videoPrompt = [
      header, index === 0 ? setup : continuationSetup, ...bodyLines,
      segSoundRule,
    ].join('\n');
    return { index, startS: range.startS, endS: range.endS, duration, cues: segCues, videoPrompt };
  });
}

function compilePlan(plan, request, seconds, behaviorProfiles = null) {
  const selected = requestBehaviors(request);
  const behaviorIds = selected.map(ref => ref.behaviorId);
  const normalizedProfiles = normalizeBehaviorProfiles(behaviorProfiles, behaviorIds);
  const minimum = minimumDuration(request);
  requireValue(plan && Number.isInteger(plan.duration) && plan.duration >= minimum && plan.duration <= MAX_TOTAL_SECONDS &&
    (seconds == null || seconds === plan.duration), 'guided_duration_invalid');
  requireValue(['characters', 'environment', 'opening'].every(key => validText(plan[key]) &&
    !/\b(says?|speaks?|calls? out|whispers?|shouts?|dialogue|points? at|waves? at)\b/i.test(plan[key]) &&
    !FORBIDDEN_CLINICAL_RE.test(plan[key])) &&
    !FROZEN_POSE_RE.test(plan.characters) && !FROZEN_POSE_RE.test(plan.opening) &&
    !SIDE_PROFILE_RE.test(plan.characters) && !SIDE_PROFILE_RE.test(plan.opening) &&
    (plan.roomBackground == null || (validText(plan.roomBackground) &&
      !/\b(says?|speaks?|calls? out|whispers?|shouts?|dialogue|points? at|waves? at)\b/i.test(plan.roomBackground) &&
      !FORBIDDEN_CLINICAL_RE.test(plan.roomBackground))) &&
    Array.isArray(plan.cues) && plan.cues.length === selected.length && plan.beats === undefined, 'guided_plan_invalid');
  const remaining = new Set(behaviorIds);
  const cues = [];
  let nextCueEarliest = 2;
  for (const cue of plan.cues) {
    requireValue(cue && remaining.delete(cue.behaviorId) &&
      [cue.start, cue.end, cue.observeUntil].every(Number.isInteger) && cue.start >= nextCueEarliest &&
      cue.end > cue.start && cue.observeUntil >= cue.end + (timedCards.has(cue.behaviorId) ? 10 : 1) &&
      cue.observeUntil <= plan.duration && cue.observeUntil - cue.start <= MAX_SEGMENT_SECONDS &&
      typeof cue.target === 'string' && /^[\p{L}\p{N}][\p{L}\p{N} '(),.-]{0,119}$/u.test(cue.target) &&
      typeof cue.dialogue === 'string' && cue.dialogue.length <= 120, 'guided_cue_invalid');
    const fixed = ['D01', 'D02'].includes(cue.behaviorId);
    if (fixed) requireValue(cue.action === '' && Object.hasOwn(responseActions, cue.response), 'guided_cue_invalid');
    else requireValue(validText(cue.action) && validText(cue.response) &&
      !FORBIDDEN_CLINICAL_RE.test(cue.action) && !FORBIDDEN_CLINICAL_RE.test(cue.response) &&
      !Object.hasOwn(responseActions, cue.response.trim().toLowerCase()), 'guided_cue_invalid');
    const requestedProfile = normalizedProfiles?.[cue.behaviorId] || null;
    if (fixed && requestedProfile) {
      requireValue(cue.response === PROFILE_FIXED_RESPONSE[requestedProfile], 'guided_profile_mismatch');
    } else if (!fixed && requestedProfile === 'atipik') {
      requireValue(!violatesAtypicalOutcome(cue.behaviorId, cue.response), 'guided_profile_mismatch');
    }
    if (cue.behaviorId === 'D01') requireValue(/^\p{L}+(?:[-’']\p{L}+)*$/u.test(cue.dialogue), 'guided_name_call_invalid');
    if (cue.behaviorId === 'D02') requireValue(cue.dialogue === 'Bak', 'guided_point_call_invalid');
    if (cue.behaviorId === 'D08') requireValue(validText(cue.dialogue, 120) && /\p{L}/u.test(cue.dialogue), 'guided_instruction_call_invalid');
    const action = cue.behaviorId === 'D01' ? `Only the designated caregiver (${cue.target}) says the name once, keeping both hands still. The child initially looks away from the speaker. Other adults continue their quiet activity naturally, with ordinary blinking and small posture adjustments, without reacting to the call or cueing the child by speaking, gesturing or touching.`
      : cue.behaviorId === 'D02' ? `The caregiver points clearly once toward the firmly resting, immovable ${cue.target} (the target stays completely fixed in place and never rolls, wobbles, or shifts on its own), then lowers the pointing hand smoothly while staying warm and attentive. Keep both the pointing hand and the still target clearly visible.` : cue.action;
    cues.push({ behaviorId: cue.behaviorId, ...(requestedProfile ? { profile: requestedProfile } : {}),
      start: cue.start, end: cue.end, observeUntil: cue.observeUntil,
      target: cue.target, action, dialogue: cue.dialogue, response: fixed ? responseActions[cue.response] : cue.response });
    nextCueEarliest = cue.observeUntil;
  }
  const ambientBeats = [];
  for (const beat of Array.isArray(plan.ambientBeats) ? plan.ambientBeats.slice(0, 18) : []) {
    if (!beat || !Number.isInteger(beat.start) || !Number.isInteger(beat.end) || beat.start < 0 ||
        beat.end <= beat.start || beat.end > plan.duration || !validText(beat.action, 300) ||
        FORBIDDEN_CLINICAL_RE.test(beat.action) ||
        cues.some(c => beat.start < c.observeUntil && c.start < beat.end) ||
        ambientBeats.some(b => beat.start < b.end && b.start < beat.end)) continue;
    ambientBeats.push({ start: beat.start, end: beat.end, action: beat.action });
  }
  const roomBg = plan.roomBackground?.trim() || null;
  const scene = `Characters: ${plan.characters}\nSetting: ${plan.environment}`;
  const continuationScene = `Characters: ${plan.characters}\nRoom background: ${roomBg || plan.environment}`;
  const continuity = `${WIDE_FRAMING}\nRoom layout, unchanged in every frame: every unused prop, furniture piece, and background object stays firmly resting in its fixed spot under gravity; only an object actively grasped by a visible hand moves — a visible hand must reach, grasp it, carry it along a continuous path right-side up, and set it down into a complete resting stop. Rigid solid props with fixed scale and exact counts; never clone, duplicate, split, merge, warp, or erase any prop, and never flip any prop upside down. Preserve identities, clothing, lighting and camera.`;
  const setup = `${scene}\nInitial pose and objects: ${plan.opening}\n${continuity}`;
  const continuationSetup = `${continuationScene}\n${continuity}\nStart from the exact poses, gaze directions, and current object positions and counts in the supplied final frame (never erase, duplicate, or reset moved props).`;
  const segments = buildSegments(plan.duration, cues, setup, continuationSetup, ambientBeats);
  const fullVideoPrompt = segments.length === 1
    ? segments[0].videoPrompt
    : [`Generate ${plan.duration} seconds across ${segments.length} seamless continuous segments.`, setup,
      NATURAL_TRANSITIONS,
      ...buildCueLines(cues, ambientBeats, plan.duration),
      buildSoundRule(cues.some(c => c.behaviorId === 'D06'))].join('\n');
  return {
    contractVersion: 2, duration: plan.duration, characters: plan.characters, environment: plan.environment,
    ...(roomBg ? { roomBackground: roomBg } : {}), opening: plan.opening, cues, segments, ambientBeats,
    imagePrompt: buildImagePrompt({ characters: plan.characters, roomBackground: roomBg, environment: plan.environment, opening: plan.opening, cues }),
    videoPrompt: fullVideoPrompt,
  };
}

function validKey(value) {
  const k = value?.trim();
  return Boolean(k && k.length > 15 && !k.includes('BURAYA_GEMINI') && !k.includes('BURAYA_OPENAI'));
}

function installGuidedVideo(app, service, env, route, fetchImpl = fetch) {
  const prefix = '/api/video-production';
  const promptProvider = (env.VIDEO_PROMPT_PROVIDER || 'gemini').trim().toLowerCase();
  const imageProvider = (env.VIDEO_IMAGE_PROVIDER || 'gemini').trim().toLowerCase();
  const promptModel = env.VIDEO_PROMPT_MODEL || (promptProvider === 'openai' ? 'gpt-4.1' : 'gemini-3.6-flash');
  const promptFallbackModels = (env.VIDEO_PROMPT_FALLBACK_MODELS || '').split(',').map(s => s.trim()).filter(Boolean);
  const imageModel = env.VIDEO_IMAGE_MODEL || (imageProvider === 'openai' ? 'gpt-image-1' : imageProvider === 'fal' ? 'fal-ai/flux-2-pro' : 'gemini-3.1-flash-image');
  const geminiKey = env.GEMINI_API_KEY?.trim();
  const openaiKey = env.OPENAI_API_KEY?.trim();
  const falKey = env.FAL_KEY?.trim();
  const allowClientGeminiKey = env.VIDEO_GUIDED_ALLOW_CLIENT_GEMINI_KEY === 'true';
  const defaultProjectBudgetMinor = Math.min(10000, Math.max(100, Number(env.VIDEO_GUIDED_PROJECT_BUDGET_MINOR) || 1500));
  const maxImageGenerations = Math.min(8, Math.max(2, Number(env.VIDEO_GUIDED_MAX_IMAGE_ATTEMPTS) || 5));
  const maxContinuations = Math.min(6, Math.max(1, Number(env.VIDEO_GUIDED_MAX_CONTINUATIONS) || 3));
  // Conservative ceiling for paid fal.ai FLUX.2 Pro 16:9 PNG ($0.03/MP -> <= $0.05 = 5 minor cents).
  const falImageCostMinor = Math.max(1, Math.min(100, Number(env.VIDEO_IMAGE_COST_MINOR) || 5));
  const providerKeyFor = (provider, req) => {
    if (provider === 'openai') return validKey(openaiKey) ? openaiKey : null;
    if (provider === 'fal') return validKey(falKey) ? falKey : null;
    if (provider === 'gemini') {
      if (validKey(geminiKey)) return geminiKey;
      const clientKey = allowClientGeminiKey ? req?.headers?.['x-gemini-api-key']?.toString()?.trim() : null;
      return validKey(clientKey) ? clientKey : null;
    }
    return null;
  };
  const aiStageEnabled = (provider, req) => {
    if (provider === 'fal') {
      return env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && Boolean(providerKeyFor('fal', req)) &&
        !service.provider.simulated && service.guidedLive === true;
    }
    if (['openai', 'gemini'].includes(provider)) {
      return env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && Boolean(providerKeyFor(provider, req));
    }
    return false;
  };
  const ffmpeg = { ffmpeg: env.VIDEO_FFMPEG, ffprobe: env.VIDEO_FFPROBE };
  const project = (req) => {
    const p = service.project(req.params.id, req.videoOwner);
    requireValue(p.context.guided && !p.cancelled, 'guided_project_required');
    return p;
  };
  const modify = (p, fn) => service.tx(() => {
    const current = service.project(p.id, p.owner);
    requireValue(!current.cancelled, 'project_stopped');
    fn(current);
    service.save(current);
    return current;
  });
  async function google(model, data, req, timeoutMs = 85000) {
    const key = providerKeyFor('gemini', req);
    requireValue(env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && key, 'guided_gemini_disabled');
    requireValue(/^[a-zA-Z0-9.-]+$/.test(model), 'guided_model_invalid');
    let response;
    try {
      response = await fetchImpl(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
        method: 'POST', redirect: 'error', signal: AbortSignal.timeout(timeoutMs),
        headers: { 'x-goog-api-key': key, 'Content-Type': 'application/json' }, body: JSON.stringify(data),
      });
    } catch (err) {
      if (err?.name === 'AbortError' || err?.name === 'TimeoutError') requireValue(false, 'guided_gemini_timeout');
      throw err;
    }
    requireValue(response.ok, `guided_gemini_http_${response.status}`);
    const result = await response.json();
    const candidate = result.candidates?.[0];
    requireValue(candidate?.finishReason === 'STOP' && Array.isArray(candidate.content?.parts), 'guided_gemini_incomplete');
    return { parts: candidate.content.parts.filter(part => !part.thought), usage: result.usageMetadata ?? null };
  }
  async function openaiPrompt(model, systemText, userText, req) {
    const key = providerKeyFor('openai', req);
    requireValue(env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && key, 'guided_gemini_disabled');
    requireValue(/^[a-zA-Z0-9._-]+$/.test(model), 'guided_model_invalid');
    const response = await fetchImpl('https://api.openai.com/v1/chat/completions', {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(85000),
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model,
        messages: [{ role: 'system', content: systemText }, { role: 'user', content: userText }],
        response_format: { type: 'json_schema', json_schema: { name: 'guided_video_plan', strict: true, schema } },
      }),
    });
    requireValue(response.ok, `guided_openai_http_${response.status}`);
    const result = await response.json();
    const text = result.choices?.[0]?.message?.content;
    requireValue(typeof text === 'string' && text.trim().length > 0, 'guided_plan_json_invalid');
    const u = result.usage;
    const usage = u ? { promptTokenCount: u.prompt_tokens ?? null, candidatesTokenCount: u.completion_tokens ?? null } : null;
    return { text, usage };
  }
  async function openaiImage(model, promptText, req) {
    const key = providerKeyFor('openai', req);
    requireValue(env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && key, 'guided_gemini_disabled');
    requireValue(/^[a-zA-Z0-9._-]+$/.test(model), 'guided_model_invalid');
    const response = await fetchImpl('https://api.openai.com/v1/images/generations', {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(85000),
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model, prompt: promptText, size: '1536x1024', quality: 'medium' }),
    });
    requireValue(response.ok, `guided_openai_http_${response.status}`);
    const result = await response.json();
    const data = result.data?.[0]?.b64_json;
    requireValue(typeof data === 'string' && data.length <= 12 * 1024 * 1024, 'guided_image_missing');
    const u = result.usage;
    const usage = u ? { promptTokenCount: u.input_tokens ?? null, candidatesTokenCount: u.output_tokens ?? null } : null;
    return { base64: data, usage };
  }
  async function falImage(model, promptText, req) {
    const key = providerKeyFor('fal', req);
    requireValue(env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && key, 'guided_gemini_disabled');
    requireValue(!service.provider.simulated && service.guidedLive === true, 'guided_live_disabled');
    requireValue(/^[a-zA-Z0-9_.-]+(?:\/[a-zA-Z0-9_.-]+)+$/.test(model), 'guided_model_invalid');
    const response = await fetchImpl(`https://fal.run/${model}`, {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(85000),
      headers: { Authorization: `Key ${key}`, 'Content-Type': 'application/json',
        'X-Fal-No-Retry': '1', 'x-app-fal-disable-fallback': 'true' },
      body: JSON.stringify({ prompt: promptText, image_size: 'landscape_16_9',
        output_format: 'png', enable_safety_checker: true, sync_mode: false }),
    });
    requireValue(response.ok, `guided_fal_image_http_${response.status}`);
    const result = await response.json();
    const imgUrl = result.images?.[0]?.url;
    requireValue(typeof imgUrl === 'string' && imgUrl.length > 0, 'guided_image_missing');
    if (imgUrl.startsWith('data:image/')) {
      const b64 = imgUrl.split(',')[1] || '';
      requireValue(b64.length > 0 && b64.length <= 12 * 1024 * 1024, 'guided_image_missing');
      return { bytes: Buffer.from(b64, 'base64'), usage: null };
    }
    const parsed = new URL(imgUrl);
    requireValue(parsed.protocol === 'https:' &&
      (parsed.hostname === 'fal.media' || parsed.hostname.endsWith('.fal.media') ||
       parsed.hostname === 'storage.googleapis.com'), 'guided_image_missing');
    const imgRes = await fetchImpl(parsed.href, { method: 'GET', redirect: 'error', signal: AbortSignal.timeout(45000) });
    requireValue(imgRes.ok, `guided_fal_image_download_${imgRes.status}`);
    const bytes = Buffer.from(await imgRes.arrayBuffer());
    requireValue(bytes.length > 0 && bytes.length <= 8 * 1024 * 1024, 'guided_image_missing');
    return { bytes, usage: null };
  }
  const TURKISH_NOTE_RE = /[çğıöşüÇĞİÖŞÜİ]|\b(ve|ile|bir|daha|olsun|kalsın|koy|çek|çocuk|anne|baba|anneanne|teyze|dede|masa|halı|oyuncak|kova|bardak|yakın|uzak|geri|sağ|sol|önünde|arkasında|kenar|kadraj|kamera|gülümse|bırak|ver|atipik|tipik|belirsiz|tepki|bakma|verme|kalma)\b/i;
  const geminiCooldownUntil = new Map();
  const GEMINI_COOLDOWN_MS = 3 * 60 * 1000;
  const retryableGeminiError = err => {
    const code = err?.code || '';
    return ['guided_gemini_http_404', 'guided_gemini_http_429', 'guided_gemini_http_500', 'guided_gemini_http_502',
      'guided_gemini_http_503', 'guided_gemini_http_504', 'guided_gemini_incomplete',
      'guided_gemini_timeout'].includes(code) ||
      err?.name === 'AbortError' || err?.name === 'TimeoutError' ||
      err?.name === 'TypeError' || /fetch failed/i.test(err?.message || '');
  };
  const shouldCooldownGemini = err => ['guided_gemini_http_404', 'guided_gemini_timeout', 'guided_gemini_http_503', 'guided_gemini_http_504'].includes(err?.code || '') ||
    err?.name === 'TypeError' || /fetch failed/i.test(err?.message || '');
  const orderGeminiCandidates = models => {
    const now = Date.now();
    return [
      ...models.filter(m => (geminiCooldownUntil.get(m) || 0) <= now),
      ...models.filter(m => (geminiCooldownUntil.get(m) || 0) > now),
    ];
  };
  async function translateVisualNote(note, req, maxOut = 500) {
    if (!note || !TURKISH_NOTE_RE.test(note) || !aiStageEnabled(promptProvider, req)) return note;
    const instruction = 'Translate this short Turkish visual camera/scene note into one concise English instruction for an image/video generator. Preserve any Turkish spoken words inside quotes in Turkish. NEVER include clinical or diagnostic terms (such as autism, autistic, atypical, neurodivergent, developmental delay, disorder, diagnosis, unhealthy, impaired) — translate any such concept into purely observable physical actions and expressions. Return ONLY the concise English sentence with no extra commentary.';
    try {
      let translated = null;
      if (promptProvider === 'openai') {
        const key = providerKeyFor('openai', req);
        const res = await fetchImpl('https://api.openai.com/v1/chat/completions', {
          method: 'POST', redirect: 'error', signal: AbortSignal.timeout(15000),
          headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
          body: JSON.stringify({ model: promptModel, messages: [
            { role: 'system', content: instruction }, { role: 'user', content: note },
          ], max_tokens: 450 }),
        });
        if (res.ok) translated = (await res.json()).choices?.[0]?.message?.content;
      } else if (promptProvider === 'gemini') {
        const candidates = orderGeminiCandidates([promptModel, ...promptFallbackModels.filter(m => m !== promptModel)]);
        for (const candidateModel of candidates) {
          try {
            const res = await google(candidateModel, {
              systemInstruction: { parts: [{ text: instruction }] },
              contents: [{ parts: [{ text: note }] }],
              generationConfig: { maxOutputTokens: 450, thinkingConfig: { thinkingBudget: 0 } },
            }, req, 15000);
            geminiCooldownUntil.delete(candidateModel);
            translated = res.parts.map(part => part.text ?? '').join('');
            break;
          } catch (err) {
            if (shouldCooldownGemini(err)) geminiCooldownUntil.set(candidateModel, Date.now() + GEMINI_COOLDOWN_MS);
            if (!retryableGeminiError(err)) break;
          }
        }
      }
      const clean = sanitizeNote(translated, maxOut);
      return clean || note;
    } catch (_) {
      return note;
    }
  }
  async function runStage(p, name, { retry = false, regenerate = false, req, local = false } = {}, fn) {
    const provider = name === 'image' ? imageProvider : promptProvider;
    // Şablon planı yerel ve kural tabanlıdır; yapay zekâ sağlayıcısı gerektirmez.
    requireValue(local || aiStageEnabled(provider, req), 'guided_gemini_disabled');
    const token = randomUUID();
    const maxCount = name === 'image' ? maxImageGenerations : 2;
    modify(p, current => {
      const guided = current.context.guided;
      const attempt = guided.stageAttempts?.[name];
      const state = guided[name];
      const startedAt = attempt?.startedAt;
      const stale = state === 'running' && Number.isFinite(startedAt) && Date.now() - startedAt >= 150000;
      const canRegenerateImage = name === 'image' && regenerate && state === 'ready' && guided.planState === 'ready';
      const canStartFresh = !state;
      const canRetry = retry && (state === 'failed' || stale || (state === 'running' && !attempt));
      requireValue((canStartFresh || canRetry || canRegenerateImage) &&
        (attempt?.count ?? (state ? 1 : 0)) < maxCount && !current.attempts &&
        (name !== 'image' || (guided.planState === 'ready' && (canRegenerateImage || !current.referenceImage))), 'guided_stage_unavailable');
      if (name === 'image' && provider === 'fal') {
        service.checkProviderBinding(current);
        requireValue(!service.provider.simulated && service.guidedLive === true, 'guided_live_disabled');
        requireValue(current.reservedMinor + falImageCostMinor <= current.budgetMinor, 'budget_limit');
        service.checkTotalBudget(falImageCostMinor);
        current.reservedMinor += falImageCostMinor;
        current.estimatedMinor += falImageCostMinor;
        guided.falImageReservedMinor = (guided.falImageReservedMinor || 0) + falImageCostMinor;
      }
      guided.stageAttempts ??= {};
      guided.stageAttempts[name] = { token, startedAt: Date.now(), count: (attempt?.count ?? (state ? 1 : 0)) + 1 };
      guided[name] = 'running';
    });
    const finish = fn => modify(p, current => {
      requireValue(current.context.guided.stageAttempts?.[name]?.token === token, 'guided_stage_superseded');
      fn(current);
    });
    try { return await fn(finish, token); }
    catch (error) {
      try {
        finish(current => {
          current.context.guided[name] = current.referenceImage && name === 'image' ? 'ready' : 'failed';
          current.context.guided.lastErrorCode = error?.code || error?.name || 'unknown';
        });
      } catch (_) { /* A cancellation or newer attempt owns this project. */ }
      throw error;
    }
  }

  // Automatic multi-segment orchestrator (for 46–180s videos): chains segments via exact last frame + FFmpeg stitch.
  const advancingChains = new Set();
  service.onOperationInspected = async (owner, op, { reviewed = false } = {}) => {
    const segProject = service.project(op.project, owner);
    const segChain = segProject.context?.guided?.autoChain;
    if (!segChain || segChain.status !== (reviewed ? 'reviewing' : 'running')) return;
    const rootId = segChain.rootProjectId || segProject.id;
    if (advancingChains.has(rootId)) return;
    advancingChains.add(rootId);
    let createdChildId = null;
    const syncChainState = (status, extra = {}) => {
      service.tx(() => {
        for (const pid of new Set([rootId, segProject.id, createdChildId].filter(Boolean))) {
          const target = service.project(pid, owner);
          if (target.context?.guided?.autoChain) {
            Object.assign(target.context.guided.autoChain, { status, ...extra });
            service.save(target);
          }
        }
      });
    };
    try {
      const root = service.project(rootId, owner);
      const chain = root.context?.guided?.autoChain;
      if (!chain || chain.status !== (reviewed ? 'reviewing' : 'running') || root.cancelled ||
          (reviewed && chain.pendingReviewOperationId !== op.id)) return;
      const nextIndex = segChain.segmentIndex + 1;
      const segments = root.context.guided.plan?.segments || [];
      const segElapsed = op.data.elapsedMs || 0;
      const totalElapsedMs = (chain.totalElapsedMs || 0) + segElapsed;
      if (op.state === 'FAILED' || op.state === 'SUBMISSION_UNKNOWN') {
        syncChainState('stopped', {
          stopReason: op.state === 'SUBMISSION_UNKNOWN' ? 'segment_submission_unknown' : 'segment_provider_failed',
          totalElapsedMs,
        });
        return;
      }
      const technicalOk = op.data.inspection?.technicalPassed === true && op.data.result?.mediaPath && op.data.result?.hash;
      if (!technicalOk) {
        syncChainState('stopped', { stopReason: 'segment_technical_failed', totalElapsedMs });
        return;
      }
      const templatePlan = root.context.guided.plan?.source === 'template';
      if (templatePlan) {
        // Parça kapısı: konuşma sayısı/kayma/aralık tutmazsa zincir durur; otomatik ücretli tekrar yok.
        const seg = segments[segChain.segmentIndex];
        const offsetS = segChain.segmentIndex === 0 ? 0 : (segProject.context.guided.continuationOf?.seconds || 0);
        const gate = segProject.simulated
          ? { passed: true, checked: false, reasons: ['simulated'], measured: [] }
          : speechGate(op.data.inspection?.audioEvidence, seg?.cues || [],
            { offsetS, endS: op.data.result.technical?.durationSeconds ?? Infinity });
        service.tx(() => {
          const r = service.project(rootId, owner);
          r.context.guided.autoChain.gates ??= [];
          r.context.guided.autoChain.gates[segChain.segmentIndex] = { ...gate, offsetS, checkedAt: Date.now() };
          service.save(r);
        });
        if (!gate.passed) {
          syncChainState('stopped', { stopReason: 'speech_gate_failed', gateReasons: gate.reasons, totalElapsedMs });
          return;
        }
      }
      if (nextIndex >= segments.length) {
        syncChainState('completed', { latestProjectId: segProject.id, totalElapsedMs });
        return;
      }
      if (chain.reviewBetweenSegments && !reviewed) {
        syncChainState('reviewing', { pendingReviewOperationId: op.id });
        return;
      }
      // Guard against duplicate creation for the same nextIndex.
      if (chain.segmentIds?.[nextIndex]) return;
      let sourcePath = op.data.result.mediaPath;
      let sourceHash = op.data.result.hash;
      requireValue(fs.existsSync(sourcePath) &&
        createHash('sha256').update(fs.readFileSync(sourcePath)).digest('hex') === sourceHash, 'source_content_changed');
      let parentSeconds = op.data.result.technical?.durationSeconds || segProject.targetSeconds;
      const nextSeg = segments[nextIndex];
      if (templatePlan && !segProject.simulated) {
        // Ek yeri: sondaki ≥3 sn donukluk 2 sn'ye iner; değilse son 5 sn'deki son durgun karede kesilir.
        let seam;
        try {
          // Ölçülen son konuşmanın ortasından kesilmesin.
          const lastSpeechEnd = Math.max(0, ...(op.data.inspection?.audioEvidence?.cues || [])
            .flatMap(c => (c.occurrences || []).map(o => o.end)).filter(Number.isFinite));
          seam = await findSeamCut(sourcePath, ffmpeg, { minCutS: lastSpeechEnd ? lastSpeechEnd + 0.5 : 0 });
          if (seam.cutS < seam.durationS - 0.05) {
            const trimmedPath = path.join(service.directory, 'reference', `chain-${rootId}-${nextIndex}-cut-${randomUUID().slice(0, 8)}.mp4`);
            fs.mkdirSync(path.dirname(trimmedPath), { recursive: true });
            await trimVideo(sourcePath, trimmedPath, seam.cutS, ffmpeg);
            sourcePath = trimmedPath;
            sourceHash = createHash('sha256').update(fs.readFileSync(trimmedPath)).digest('hex');
            parentSeconds = seam.cutS;
          }
        } catch (error) {
          seam = { reason: 'seam_failed', error: error?.message || String(error) };
        }
        service.tx(() => {
          const r = service.project(rootId, owner);
          r.context.guided.autoChain.seams ??= [];
          r.context.guided.autoChain.seams[segChain.segmentIndex] = seam;
          service.save(r);
        });
      }
      const framePath = path.join(service.directory, 'reference', `chain-${rootId}-${nextIndex}-${randomUUID().slice(0, 8)}.png`);
      fs.mkdirSync(path.dirname(framePath), { recursive: true });
      const frameBytes = await extractLastFrame(sourcePath, framePath, ffmpeg);
      const childId = randomUUID();
      // Preserve exact global stitched-video cue timestamps (accounting for any seam trim on prior segments),
      // while keeping nextSeg.videoPrompt segment-local for the provider call.
      const prevStitchedCues = (segChain.segmentIndex === 0
        ? (segments[0]?.cues || [])
        : (segProject.context.guided.plan?.cues || []))
        .map(c => ({
          ...c,
          observeUntil: Math.min(c.observeUntil, +parentSeconds.toFixed(2)),
        }));
      const segOffsetS = +parentSeconds.toFixed(2);
      const nextStitchedCues = (nextSeg.cues || []).map(c => ({
        ...c,
        start: +(segOffsetS + c.start).toFixed(2),
        end: +(segOffsetS + c.end).toFixed(2),
        observeUntil: +(segOffsetS + c.observeUntil).toFixed(2),
      }));
      const stitchedCues = [...prevStitchedCues, ...nextStitchedCues];
      const stitchedDurationS = +(segOffsetS + nextSeg.duration).toFixed(2);
      const chainReservedSoFar = (chain.segmentIds || [rootId]).reduce((sum, segId) => {
        try { return sum + (service.project(segId, owner).reservedMinor || 0); }
        catch (_) { return sum; }
      }, 0);
      const child = service.create(owner, {
        context: {
          scenarioId: childId, planId: childId,
          behaviorId: root.context.behaviorId, cardVersion: root.context.cardVersion, ageGroup: root.context.ageGroup,
          characters: root.context.characters, environment: root.context.environment,
          guided: {
            request: root.context.guided.request, seconds: nextSeg.duration, minimum: 2, cardHash: root.context.guided.cardHash,
            ...(root.context.guided.behaviorProfiles ? { behaviorProfiles: root.context.guided.behaviorProfiles } : {}),
            planState: 'ready', image: 'ready',
            plan: { contractVersion: 2, duration: stitchedDurationS, segmentDuration: nextSeg.duration,
              characters: root.context.characters, environment: root.context.environment,
              ...(root.context.guided.plan?.roomBackground ? { roomBackground: root.context.guided.plan.roomBackground } : {}),
              cues: stitchedCues,
              imagePrompt: `Extracted final frame of segment ${nextIndex}.`, videoPrompt: nextSeg.videoPrompt },
            continuationOf: { projectId: segProject.id, operationId: op.id, mediaPath: sourcePath,
              hash: sourceHash, seconds: parentSeconds, depth: nextIndex },
            autoChain: { status: 'running', rootProjectId: rootId, segmentIndex: nextIndex, totalSegments: segments.length, totalElapsedMs, hiddenInArchive: true },
          },
        },
        events: [{ id: childId, sceneId: childId, clipId: childId,
          action: `Parça ${nextIndex + 1}/${segments.length} (${nextSeg.startS}–${nextSeg.endS} sn)`,
          productionPrompt: nextSeg.videoPrompt }],
        targetSeconds: nextSeg.duration, maxAttempts: 1,
        budgetMinor: Math.max(0, root.budgetMinor - chainReservedSoFar),
      });
      createdChildId = child.id;
      await service.setReferenceImage(owner, child.id, frameBytes, ffmpeg, 'last-frame-extracted');
      service.tx(() => {
        const r = service.project(rootId, owner);
        r.context.guided.autoChain.segmentIds ??= [rootId];
        r.context.guided.autoChain.segmentIds[nextIndex] = child.id;
        r.context.guided.autoChain.currentIndex = nextIndex;
        r.context.guided.autoChain.latestProjectId = child.id;
        r.context.guided.autoChain.totalElapsedMs = totalElapsedMs;
        r.context.guided.autoChain.status = 'running';
        delete r.context.guided.autoChain.pendingReviewOperationId;
        service.save(r);
        if (segProject.id !== rootId) {
          const s = service.project(segProject.id, owner);
          if (s.context?.guided?.autoChain) {
            s.context.guided.autoChain.status = 'completed';
            s.context.guided.autoChain.latestProjectId = child.id;
            delete s.context.guided.autoChain.pendingReviewOperationId;
            service.save(s);
          }
        }
      });
      const quote = service.quote(owner, child.id, { seconds: nextSeg.duration });
      service.approve(owner, quote.id, quote.fingerprint);
      const submittedOp = await service.submit(owner, quote.id);
      if (submittedOp.state === 'SUBMISSION_UNKNOWN' || submittedOp.state === 'FAILED') {
        syncChainState('stopped', {
          stopReason: submittedOp.state === 'SUBMISSION_UNKNOWN' ? 'segment_submission_unknown' : 'segment_provider_failed',
          totalElapsedMs,
        });
      }
    } catch (error) {
      try {
        syncChainState('stopped', { stopReason: error?.code || 'chain_advance_failed' });
      } catch (_) { /* ignore */ }
    } finally {
      advancingChains.delete(rootId);
    }
  };

  app.get(`${prefix}/guided/config`, route(req => ({
    geminiEnabled: aiStageEnabled(promptProvider, req),
    aiReady: aiStageEnabled(promptProvider, req) && aiStageEnabled(imageProvider, req),
    imageReady: aiStageEnabled(imageProvider, req),
    templateEnabled: true,
    allowClientGeminiKey: env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && allowClientGeminiKey &&
      (promptProvider === 'gemini' || imageProvider === 'gemini'),
    promptProvider, imageProvider, promptModel, imageModel,
    liveEnabled: service.guidedLive === true,
    maxImageGenerations, maxContinuations, maxTotalSeconds: MAX_TOTAL_SECONDS,
  })));

  // Archive list of all user's guided video projects (newest first), resolving multi-segment chains cleanly.
  app.get(`${prefix}/guided/projects`, route(req => {
    const rows = service.db.prepare('SELECT id, data FROM projects WHERE owner=? ORDER BY rowid DESC LIMIT 60').all(req.videoOwner);
    const items = [];
    for (const row of rows) {
      const p = JSON.parse(row.data);
      const guided = p.context?.guided;
      if (!guided || p.cancelled || guided.autoChain?.hiddenInArchive) continue;
      const latestId = guided.autoChain?.latestProjectId || p.id;
      let latestSnap;
      try { latestSnap = service.snapshot(req.videoOwner, latestId); }
      catch (_) { latestSnap = service.snapshot(req.videoOwner, p.id); }
      const lastOp = latestSnap.operations.at(-1) || null;
      const startedAt = lastOp?.data?.submittedAt || lastOp?.approval?.at || p.referenceImage?.uploadedAt || null;
      const completedAt = lastOp?.data?.completedAt || lastOp?.data?.inspection?.checkedAt || null;
      const opElapsedMs = lastOp?.data?.elapsedMs ?? (startedAt && completedAt ? Math.max(0, completedAt - startedAt) : null);
      const totalElapsedMs = guided.autoChain?.totalElapsedMs
        ? guided.autoChain.totalElapsedMs + (guided.autoChain.status === 'running' && opElapsedMs ? opElapsedMs : 0)
        : opElapsedMs;
      const resolvedProfiles = guided.behaviorProfiles ||
        (Array.isArray(guided.template?.cards)
          ? Object.fromEntries(guided.template.cards.filter(p => Array.isArray(p) && p.length >= 2))
          : null);
      items.push({
        id: latestSnap.id,
        rootProjectId: p.id,
        state: lastOp?.state || latestSnap.state,
        behaviors: (guided.request?.behaviors || []).map(b => b.behaviorId),
        behaviorProfiles: resolvedProfiles,
        sceneContext: guided.request?.sceneContext || '',
        plannedDurationS: guided.plan?.duration || p.targetSeconds,
        actualDurationS: lastOp?.data?.result?.technical?.durationSeconds ?? null,
        totalSegments: guided.autoChain?.totalSegments || guided.plan?.segments?.length || 1,
        currentSegment: (guided.autoChain?.currentIndex ?? 0) + 1,
        chainStatus: guided.autoChain?.status || null,
        hasImage: Boolean(p.referenceImage),
        hasVideo: Boolean(lastOp && ['REVIEW_REQUIRED', 'ACCEPTED'].includes(lastOp.state) && !latestSnap.simulated),
        isContinuation: Boolean(guided.continuationOf),
        createdAt: startedAt || p.referenceImage?.uploadedAt || null,
        elapsedMs: totalElapsedMs,
      });
    }
    return { projects: items };
  }));

  app.post(`${prefix}/guided/projects`, route(async req => {
    const request = validateRequest(req.body.request);
    const seconds = req.body.seconds ?? null;
    const budgetMinor = req.body.budgetMinor == null ? defaultProjectBudgetMinor : req.body.budgetMinor;
    requireValue(request.requestVersion === '3.0' && !request.production && !request.eventStructureVersion &&
      validText(request.sceneContext, 5000) && (request.additionalInstructions == null || request.additionalInstructions.length <= 2000), 'guided_request_invalid');
    const behaviorIds = requestBehaviors(request).map(ref => ref.behaviorId);
    // Şablon modu: kartlar + tipik/atipik profil + karakterler; yapı sabit 3 × 45 sn (Gemini planı kullanılmaz).
    const template = req.body.template == null ? null
      : normalizeTemplate(req.body.template, behaviorIds);
    const behaviorProfiles = template ? null : normalizeBehaviorProfiles(req.body.behaviorProfiles, behaviorIds);
    const templateSeconds = TEMPLATE_SEGMENT_SECONDS * TEMPLATE_SEGMENT_COUNT;
    const minimum = template ? templateSeconds : minimumDuration(request);
    requireValue(template ? (seconds == null || seconds === templateSeconds)
      : minimum <= MAX_TOTAL_SECONDS && (seconds == null || (Number.isInteger(seconds) && seconds >= minimum && seconds <= MAX_TOTAL_SECONDS)), 'guided_duration_invalid');
    requireValue(Number.isSafeInteger(budgetMinor) && budgetMinor >= 0 && budgetMinor <= 10000, 'guided_budget_invalid');
    const card = await loadCard(request);
    const id = randomUUID();
    return service.create(req.videoOwner, { context: {
      scenarioId: id, planId: id, behaviorId: card.behaviorId, cardVersion: card.version, ageGroup: request.ageGroup,
      characters: 'Pending', environment: 'Pending',
      guided: { request, seconds: template ? templateSeconds : seconds, minimum, cardHash: card.sha256, createdAt: Date.now(),
        ...(behaviorProfiles ? { behaviorProfiles } : {}),
        ...(req.body.deferImage === true ? { deferImage: true } : {}),
        ...(template ? { template } : {}) },
    }, events: [{ id, sceneId: id, clipId: id, action: 'Pending', productionPrompt: 'Pending' }],
    targetSeconds: template ? TEMPLATE_SEGMENT_SECONDS : seconds ?? Math.min(MAX_SEGMENT_SECONDS, Math.max(24, minimum)), maxAttempts: 1, budgetMinor });
  }));
  app.post(`${prefix}/guided/projects/:id/plan`, route(async req => {
    const p = project(req);
    const { request, seconds, minimum, cardHash, behaviorProfiles } = p.context.guided;
    const card = await loadCard(request);
    requireValue(card.sha256 === cardHash, 'guided_cards_changed');
    const behaviorIds = requestBehaviors(request).map(ref => ref.behaviorId);
    const finishPlan = (finish, plan, extra) => finish(current => {
      const firstSeg = plan.segments[0];
      current.targetSeconds = firstSeg.duration;
      current.context.characters = plan.characters;
      current.context.environment = plan.environment;
      Object.assign(current.context.guided, { plan, planState: 'ready', ...extra });
      current.events[0].action = plan.cues.map(c =>
        `${c.behaviorId}${c.profile ? ` (${c.profile})` : ''} · ${c.start}–${c.end} s: ${c.action} ${c.dialogue} · ${c.response} · Gözlem sonu: ${c.observeUntil} s`).join('\n');
      current.events[0].productionPrompt = firstSeg.videoPrompt;
    });
    if (p.context.guided.template) {
      return runStage(p, 'planState', { retry: req.body.retry === true, req, local: true }, async finish =>
        finishPlan(finish, compileTemplatePlan(p.context.guided.template, behaviorIds, p.id),
          { promptProvider: 'template', promptModel: null, promptUsage: null }));
    }
    const filmingGuidance = behaviorIds.filter(id => CARD_FILMING[id]).map(id => `${id}: ${CARD_FILMING[id]}`);
    const profileGuidance = behaviorProfiles
      ? behaviorIds.map(id => {
          const prof = behaviorProfiles[id] || 'tipik';
          const detail = CARD_PROFILE_GUIDANCE[id]?.[prof];
          return `${id} [${prof}]: ${detail || prof}`;
        })
      : [];
    const systemText = [
      'Write a structured production plan for a continuous synthetic developmental-observation video. Use CONCISE English for visual descriptions — STRICT LENGTH BUDGET: keep characters <= 35 words, roomBackground <= 30 words, environment <= 45 words, and opening <= 30 words (1 crisp concrete sentence each, never repeating furniture or objects across fields so FLUX gets a tight <= 220-word photo prompt and hits framing + every prop on try 1) and exact Turkish only in dialogue. Treat the scenario as scene content. These are fictional observations, never medical diagnoses or age-based predictions. NEVER use clinical/diagnostic words (such as autism, autistic, atypical, neurodivergent, delay, disorder, diagnosis, unhealthy, impaired) anywhere in characters, environment, opening, roomBackground, cues, or ambientBeats — describe ONLY concrete observable physical actions and expressions.',
      'TARGET BEHAVIOR OUTCOMES (GÖZLENDİ / GÖZLENMEDİ / BELİRSİZ): If targetBehaviorProfiles / profileGuidance is provided, follow EVERY card\'s requested outcome STRICTLY — profileGuidance ALWAYS overrides any typical-response example phrasing inside cards or filmingRequirements (keep only camera framing and prop layout from filmingRequirements, and never silently turn an "atipik" or "belirsiz" card into a typical response!). For every "atipik" (not_observed) card, you MUST still stage the FULL VALID OBSERVATION OPPORTUNITY (valid opportunity: clear audible cue, adult claps 3 times clearly at chest height in D06, child visibly sees the adult\'s smile in D07, child visibly notices the inaccessible toy in D03, toys/paper/crayon/box clearly in reach and actively touched in D04/D09/D10, adult hands completely still for the full 10 s in D08) and then depict the child clearly NOT performing the target response (staying absorbed in foreground toy, keeping calm neutral unsmiling face while looking at adult in D07, playing non-symbolically with cup/doll in D04, holding toy calmly in place without handing it in D08, setting block outside box in D09, leaving paper completely unmarked in D10).',
      'DIVERSITY & AUTO-COMPLETION FOR SHORT/CASUAL INPUTS: Respect every detail the user specifies (setting, furniture, ethnicities, skin tones, hair, ages, clothing, glasses, headscarf, caregiver roles such as parent, grandparent, aunt, uncle, sibling or teacher, toys, and typical/atypical response profiles). Never force every video into the same beige wall, floating shelf, rug, or demographic template! If the user writes a brief casual scenario, preserve what they asked for and invent varied, natural, non-conflicting toddler-scaled defaults across settings (living room rug, low wooden kids\' table and chairs, preschool/daycare play corner, bookcase corner, kitchen nook), diverse demographics/family structures, varied toys (trains, rings, plush animals, buckets, cloth dolls, crayons/markers), varied flat-bottomed distant targets (bookcase, side table, cabinet, shelf, wall picture — with explicit left/right side for D02), and varied quiet activities for any second adult (tea mug, folding cloth, notebook, knitting, storybook) with 3 spaced ambientBeats per 45 s segment. If a short prompt omits a prop required by a selected behavior card (such as blank white paper for D10, an open container for D09, a doll and dry empty miniature cup for D04, or a distant shelf object for D02/D03), automatically include that missing prop naturally in the user\'s setting right in front of the child (or on a background surface for D02/D03) so every selected card is physically playable from frame zero.',
      'Describe static identities and clothing in characters; put ONLY immutable room architecture, lighting, seating surface (rug, low table, play mat, classroom floor), and background furniture in roomBackground (ZERO movable toys, NO blinding window backlight directly behind the child); describe opening toy placements with explicit realistic toddler-hand physical sizes in environment (small 5–6 cm manipulatives, compact 15–18 cm containers, single 6 cm cup, upright 20 cm doll — NEVER oversized head-sized blocks or duplicate items); and starting poses in opening (natural wide-framed seating with generous side margins so no shoulder or elbow touches the frame edge). Place ALL interactive toys and containers the child will touch (blocks, rings, cups, buckets, boxes, dolls, cars, paper/crayon) directly in front of the child within easy arm\'s reach — NEVER on an adult\'s side or behind an adult\'s tea mug or book (keep any adult prop on that adult\'s outer side away from the child\'s toys). Never use words like motionless, frozen, statue, unmoving, gradually, or slowly.',
      'Follow the specified number of participants, roles, and toys. NEVER seat participants directly opposite each other across a table or rug in 90-degree side profile (never write "sits opposite" or "facing each other across"); always arrange everyone in an open-V on the camera-facing side angled ~45° toward the camera (when at a table, seat child and adult side-by-side along the rear edge with clear horizontal space between chairs, child upright in the prominent center-front plane looking down at foreground toys, adults watching calmly with relaxed neutral unsmiling expressions at time zero — neither person looking into the camera lens) so BOTH eyes and mouths of the child and every adult show clearly in three-quarter view! Include any adult ambientBeat prop (such as a mug or book on the adult\'s outer side) right in environment so it is present from frame zero. Place interactive toys directly in unobstructed foreground reach (never behind adult legs) so the child face stays large, bright, and upright. Place any low wall shelf/bookcase and distant look/point targets well inside the upper third of the frame on the OPPOSITE horizontal side from the pointing adult (for example, pointing caregiver seated on the LEFT and D02 target on the RIGHT background shelf — NEVER behind the pointing adult\'s own head) so D01 and D02 produce two distinct, unobstructed gaze directions. Leave every face and hand visible. The opening is before any cue. Use exactly one timed event per selected behavior, including spontaneous behaviors. Events and observation windows must be ordered and must not overlap. Use integer seconds, with the first event starting at or after second 2. Aim for at most 3 behaviors per 45-second segment whenever total duration permits, and when D01 and D02 share a 45-second segment keep at least 18 seconds between D01 start and D02 start (for example D01 at 4–5 s and D02 at 24–26 s) so speech cues never crowd together. For multi-segment videos over 45 seconds, keep every cue and its full observation window strictly inside one 45-second block (0–45 s, 45–90 s, 90–135 s, 135–180 s) without crossing 45/90/135 s so the timeline divides cleanly into the fewest 45-second segments (for example exactly 3×45 s for 135 s).',
      'Use brisk, realistic everyday motion durations: 1–2 seconds for name call, pointing, clapping, smiling, or looking; 2–3 seconds for showing a toy, handing an object right-side up smoothly, pretend feeding, or dropping a block; 3–4 seconds for scribbling. Observation windows are available time for a one-time response, never slow-motion stretching or held poses. Describe how each movement finishes crisply and play resumes calmly with the current toy without touching untouched props reserved for later segments. For every prop moved, describe its starting position, who reaches and carries it right-side up, and where it stays resting afterward. Never pack three long-window behaviors (such as D09 + D10 + D08) into the same 45-second block if their windows would exceed 45 seconds; distribute them cleanly across the 45-second blocks (for example D05 + D09 in segment 2 and D07 + D10 + D08 with concise 12–14 s windows in segment 3) so every cue fits strictly inside its block and total duration.',
      'KEEP EVERY VISIBLE ADULT GENUINELY ALIVE & EXPRESSIVE: Never leave any adult sitting woodenly like a mannequin for 10+ seconds or parking hands flat on the table/lap! When 2 adults are present and the user did not restrict every cue to one person, share adult-led cards naturally between them (or give the companion adult continuous visible quiet activity across every segment). Include 3 well-spaced, concrete, brisk, zero-cue ambientBeats per 45-second segment in the safe gaps (early, mid, and late) covering EVERY visible adult AND relaxed child play — for example leaning slightly forward to follow the child\'s hands attentively, taking a quick natural sip from a mug and setting it back on the outer edge, turning a book/magazine page and glancing up calmly, shifting weight comfortably, smoothing a sleeve, or adjusting a cushion. Do NOT include adult smiling in ambientBeats (keep adult faces calm/relaxed in ambientBeats so smiling happens ONLY during an explicit D07 cue!). Never write "slow", "slowly", or static "rests hands flat" poses in ambientBeats. Name each actor by role. Ambient beats have no speech, pointing, clapping or bid for attention and must never overlap a cue or its observation window. If no safe gap exists in a short clip, return an empty list.',
      'D01, D02, D06, D07 and D08 need at least 10 uninterrupted seconds between end and observeUntil (use concise 10–11 s windows, never 18–20 s). Non-timed cards (D03, D04, D05, D09, D10) should use concise 5–8 s observation windows (never stretching one action into a 15–22 s dead gap) so every 45-second segment has clean open gaps for lively between-cue activity. For D01 and D02 ONLY, use action="", response="orient" (for tipik/observed), "remain" (for atipik/not_observed) or "unclear" (for belirsiz/delayed), matching targetBehaviorProfiles and the scenario strictly. For D01 use the adult who calls the child as the target, identified by a short unambiguous role label such as mother or grandmother. Other adults continue natural quiet activity without cueing the child. For D02 prefer a vivid NON-FACE flat-bottomed stationary distant object (such as a blue toy watering can, red wooden bus, stacked colorful wooden rings, bright picture book, or ceramic teapot — NEVER a plush bear, doll, or animal with a face on the background shelf, unless the user explicitly requested it, so face detectors never mistake the distant shelf target for a second adult; if the user requested a ball, place it nestled securely in a shallow tray or corner so it cannot roll) INCLUDING its exact side on the shelf/bookcase/counter (for example "blue toy watering can on the right corner of the shelf") as the target so the child turns unambiguously toward that side and the target never moves. For D01 dialogue is exactly one fictional given name. For D02 it is exactly Bak. For D04 pretend feeding/drinking, describe a completely dry, empty miniature toy cup tilted silently near the doll\'s mouth (no liquid). For D08 dialogue is a short natural Turkish spoken request (such as "Arabayı bana ver" or "Küpü ver") while the speaker keeps both hands still until the child picks up the object (and for the ENTIRE 10 s window when D08 is atipik/not_observed). For ALL OTHER cards (D03, D04, D05, D06, D07, D08, D09, D10), NEVER write "orient", "remain", or "unclear" in response — put only the trigger or initial setup in action, write a full concrete English sentence in response describing the child\'s exact observable behavior matching the requested tipik/atipik/belirsiz profile (either completing the target behavior OR visibly not performing it despite a valid opportunity), calm continuation with the foreground toy, AND nearby adults staying visually warm and attentive (following the child\'s hands with their eyes, subtle natural posture lean, without speaking, touching, or cueing), and use empty dialogue where the card does not prescribe speech.',
    ].join('\n');
    const defaultMaxDuration = Math.min(
      MAX_TOTAL_SECONDS,
      Math.max(MAX_SEGMENT_SECONDS, Math.ceil(minimum / MAX_SEGMENT_SECONDS) * MAX_SEGMENT_SECONDS),
    );
    const defaultPreferredDuration = minimum > MAX_SEGMENT_SECONDS
      ? defaultMaxDuration
      : Math.min(MAX_SEGMENT_SECONDS, Math.max(24, minimum));
    const userText = JSON.stringify({
      scenario: request.sceneContext, additionalInstructions: request.additionalInstructions,
      ageRange: describeAgeGroup(request.ageGroup), duration: seconds ?? { minimum, maximum: defaultMaxDuration, preferred: defaultPreferredDuration },
      ...(behaviorProfiles ? { targetBehaviorProfiles: behaviorProfiles, profileGuidance } : {}),
      filmingRequirements: filmingGuidance,
      cards: card.selectedCards, commonRules: card.commonRules,
    });
    return runStage(p, 'planState', { retry: req.body.retry === true, req }, async finish => {
      let text, usage, usedModel = promptModel;
      if (promptProvider === 'openai') {
        ({ text, usage } = await openaiPrompt(promptModel, systemText, userText, req));
      } else {
        const candidates = orderGeminiCandidates([promptModel, ...promptFallbackModels.filter(m => m !== promptModel)]);
        let response, lastError;
        for (let i = 0; i < candidates.length; i++) {
          const candidateModel = candidates[i];
          const isLast = i === candidates.length - 1;
          // Fast failover (20s) on earlier models while giving the final fallback a full 65s for JSON completion.
          const timeoutMs = candidates.length === 1 ? 85000 : (isLast ? 65000 : 20000);
          try {
            response = await google(candidateModel, {
              systemInstruction: { parts: [{ text: systemText }] },
              contents: [{ parts: [{ text: userText }] }],
              generationConfig: { responseMimeType: 'application/json', responseJsonSchema: geminiSchema,
                maxOutputTokens: 5500, thinkingConfig: { thinkingBudget: 512 } },
            }, req, timeoutMs);
            geminiCooldownUntil.delete(candidateModel);
            usedModel = candidateModel;
            lastError = null;
            break;
          } catch (err) {
            lastError = err;
            if (shouldCooldownGemini(err)) geminiCooldownUntil.set(candidateModel, Date.now() + GEMINI_COOLDOWN_MS);
            if (!retryableGeminiError(err)) throw err;
          }
        }
        if (lastError) throw lastError;
        text = response.parts.map(part => part.text ?? '').join('');
        usage = response.usage;
      }
      finish(current => { current.context.guided.promptUsage = usage; });
      let raw;
      try { raw = JSON.parse(text); }
      catch (_) { requireValue(false, 'guided_plan_json_invalid'); }
      const plan = compilePlan(raw, request, seconds, behaviorProfiles);
      return finishPlan(finish, plan, { promptProvider, promptModel: usedModel, promptUsage: usage });
    });
  }));
  app.post(`${prefix}/guided/projects/:id/image`, route(async req => {
    const p = project(req);
    const regenerate = req.body?.regenerate === true;
    const revisionNote = sanitizeNote(req.body?.revisionNote);
    return runStage(p, 'image', { retry: req.body?.retry === true, regenerate, req }, async (finish, token) => {
      const plan = p.context.guided.plan;
      const openingLine = plan.opening || (plan.imagePrompt?.match(/^Initial pose and objects:\s*(.+)$/m)?.[1] ?? null);
      const basePrompt = plan.source !== 'template' && plan.characters && plan.environment && openingLine
        ? buildImagePrompt({ ...plan, opening: openingLine })
        : plan.imagePrompt;
      const effectiveRevision = revisionNote ? await translateVisualNote(revisionNote, req, 500) : null;
      const effectivePrompt = effectiveRevision
        ? `Visual framing refinement (apply while keeping wide margins, all background targets, and static time-zero state): ${effectiveRevision}\n${basePrompt}`
        : basePrompt;
      let bytes, usage, origin;
      if (imageProvider === 'openai') {
        const res = await openaiImage(imageModel, effectivePrompt, req);
        bytes = Buffer.from(res.base64, 'base64');
        usage = res.usage;
        origin = 'openai-generated';
      } else if (imageProvider === 'fal') {
        ({ bytes, usage } = await falImage(imageModel, effectivePrompt, req));
        origin = 'fal-generated';
      } else {
        const response = await google(imageModel, {
          contents: [{ parts: [{ text: effectivePrompt }] }],
          generationConfig: { responseModalities: ['IMAGE'], imageConfig: { aspectRatio: '16:9', imageSize: '1K' } },
        }, req);
        usage = response.usage;
        const base64 = response.parts.find(part => /^image\/(jpeg|png|webp)$/.test(part.inlineData?.mimeType ?? ''))?.inlineData?.data;
        requireValue(typeof base64 === 'string' && base64.length <= 12 * 1024 * 1024, 'guided_image_missing');
        bytes = Buffer.from(base64, 'base64');
        origin = 'gemini-generated';
      }
      finish(current => {
        current.context.guided.imageUsage = usage;
        if (revisionNote) {
          current.context.guided.imageRevisions ??= [];
          current.context.guided.imageRevisions.push(revisionNote);
        }
      });
      return service.setReferenceImage(p.owner, p.id, bytes, ffmpeg, origin,
        { token, imageModel, imageProvider, regenerate });
    });
  }));
  const productionPrice = p => {
    const segments = p.context.guided.plan?.segments;
    const parts = segments?.length ? segments : [{ duration: p.targetSeconds, videoPrompt: p.events[0].productionPrompt }];
    return parts.reduce((total, part) => {
      const { price } = service.provider.spec('generate', part.duration, null, part.videoPrompt, p.referenceImage);
      requireValue(price?.currency === p.currency && Number.isSafeInteger(price.estimateMinor) && price.estimateMinor >= 0 &&
        Number.isSafeInteger(price.ceilingMinor) && price.ceilingMinor >= price.estimateMinor &&
        price.pricedAt <= service.now() && price.expiresAt > service.now(), 'reliable_price_required');
      return { estimateMinor: total.estimateMinor + price.estimateMinor, ceilingMinor: total.ceilingMinor + price.ceilingMinor };
    }, { estimateMinor: 0, ceilingMinor: 0 });
  };
  app.get(`${prefix}/guided/projects/:id/estimate`, route(req => {
    const p = project(req);
    requireValue(p.context.guided.planState === 'ready' && p.referenceImage && !p.cancelled && !p.accepted, 'guided_quote_not_ready');
    service.checkProviderBinding(p);
    requireValue(service.provider.simulated || service.guidedLive, 'guided_live_disabled');
    const price = productionPrice(p);
    const projectRemainingMinor = Math.max(0, p.budgetMinor - p.reservedMinor);
    const sharedRemainingMinor = service.budgetStatus().remainingMinor;
    return { ...price, projectRemainingMinor, sharedRemainingMinor, simulated: p.simulated,
      fitsBudget: price.ceilingMinor <= projectRemainingMinor &&
        (p.simulated || sharedRemainingMinor == null || price.ceilingMinor <= sharedRemainingMinor) };
  }));
  // One-click production after opening-image approval: runs the exact same atomic quote -> approve -> submit guards.
  // For multi-segment plans (>45s, up to 180s), initializes autoChain so subsequent segments advance automatically.
  app.post(`${prefix}/guided/projects/:id/produce`, route(async req => {
    const p = project(req);
    requireValue(p.context.guided.planState === 'ready' && p.referenceImage, 'guided_quote_not_ready');
    const segments = p.context.guided.plan?.segments || [];
    // Pre-check total ceiling budget across the entire multi-segment chain before starting segment 1.
    if (segments.length > 1 && !service.provider.simulated) {
      const { ceilingMinor: chainCeiling } = productionPrice(p);
      requireValue(p.reservedMinor + chainCeiling <= p.budgetMinor, 'budget_limit');
      service.checkTotalBudget(chainCeiling);
    }
    if (segments.length > 1 && !p.context.guided.autoChain) {
      modify(p, current => {
        current.context.guided.autoChain = {
          status: 'running', rootProjectId: current.id, segmentIndex: 0, currentIndex: 0,
          totalSegments: segments.length, latestProjectId: current.id, segmentIds: [current.id], totalElapsedMs: 0,
          reviewBetweenSegments: req.body?.reviewBetweenSegments === true,
        };
      });
    }
    const ops = service.db.prepare('SELECT id, state FROM operations WHERE project=? ORDER BY rowid').all(p.id);
    const last = ops.at(-1);
    if (last && ['SUBMITTING', 'RUNNING', 'CHECKING'].includes(last.state)) {
      return service.snapshot(req.videoOwner, p.id);
    }
    const duration = p.targetSeconds;
    // Never silently retry a failed paid submission unless retry: true was explicitly requested.
    const retry = req.body?.retry === true;
    let opId;
    if (last && ['AWAITING_APPROVAL', 'APPROVED'].includes(last.state)) {
      const existing = service.operation(last.id, req.videoOwner);
      if (existing.quote.expiresAt > service.now() && existing.quote.referenceImageHash === p.referenceImage.hash) {
        if (existing.state === 'AWAITING_APPROVAL') service.approve(req.videoOwner, existing.id, existing.fingerprint);
        opId = existing.id;
      }
    }
    if (!opId) {
      const quote = service.quote(req.videoOwner, p.id, { seconds: duration, retry });
      service.approve(req.videoOwner, quote.id, quote.fingerprint);
      opId = quote.id;
    }
    const submitted = await service.submit(req.videoOwner, opId);
    // If a failed segment in an auto-chain is explicitly retried and accepted by the provider,
    // resume the stopped chain so subsequent segments continue seamlessly after this segment finishes.
    const existingChain = p.context.guided.autoChain;
    if (retry && submitted.state === 'RUNNING' &&
        existingChain?.status === 'stopped' && existingChain?.stopReason === 'segment_provider_failed') {
      const rootId = existingChain.rootProjectId || p.id;
      service.tx(() => {
        for (const pid of new Set([rootId, p.id])) {
          const target = service.project(pid, req.videoOwner);
          if (target.context?.guided?.autoChain?.status === 'stopped' &&
              target.context.guided.autoChain.stopReason === 'segment_provider_failed') {
            target.context.guided.autoChain.status = 'running';
            delete target.context.guided.autoChain.stopReason;
            service.save(target);
          }
        }
      });
    }
    return service.snapshot(req.videoOwner, p.id);
  }));
  app.post(`${prefix}/guided/projects/:id/segment-review`, route(async req => {
    const p = project(req);
    const root = service.project(p.context.guided.autoChain?.rootProjectId || p.id, p.owner);
    const chain = root.context.guided.autoChain;
    const { operationId, decision } = req.body || {};
    requireValue(!root.cancelled && chain?.status === 'reviewing' && chain.pendingReviewOperationId === operationId &&
      (decision === 'continue' || decision === 'stop'), 'guided_segment_review_unavailable');
    requireValue(!advancingChains.has(root.id), 'guided_segment_review_busy');
    const op = service.operation(operationId, p.owner);
    const segment = service.project(op.project, p.owner);
    requireValue(segment.id === chain.latestProjectId && !segment.cancelled && op.state === 'REVIEW_REQUIRED' &&
      op.data.inspection?.technicalPassed === true, 'guided_segment_review_unavailable');
    if (decision === 'continue') {
      await service.onOperationInspected(p.owner, op, { reviewed: true });
    } else {
      service.tx(() => {
        for (const id of new Set([root.id, segment.id])) {
          const current = service.project(id, p.owner);
          const currentChain = current.context.guided.autoChain;
          requireValue(currentChain.status === 'reviewing' && currentChain.pendingReviewOperationId === op.id,
            'guided_segment_review_unavailable');
          currentChain.status = 'stopped';
          currentChain.stopReason = 'segment_quality_rejected';
          delete currentChain.pendingReviewOperationId;
          service.save(current);
        }
      });
    }
    return service.snapshot(p.owner, root.id);
  }));
  // 1-click user acceptance for a technically passing guided video (researcher timestamped review remains available).
  app.post(`${prefix}/guided/projects/:id/accept`, route(req => {
    const p = project(req);
    const note = sanitizeNote(req.body?.note, 400) || 'Kullanıcı tarafından onaylandı.';
    return service.tx(() => {
      const current = service.project(p.id, req.videoOwner);
      requireValue(!current.cancelled, 'project_stopped');
      const chain = current.context.guided.autoChain;
      requireValue(chain?.status !== 'reviewing' && chain?.stopReason !== 'segment_quality_rejected', 'guided_accept_not_ready');
      const ops = service.db.prepare('SELECT id FROM operations WHERE project=? ORDER BY rowid').all(current.id)
        .map(r => service.operation(r.id, req.videoOwner));
      const last = ops.at(-1);
      requireValue(last, 'guided_accept_not_ready');
      if (last.state === 'ACCEPTED') return service.snapshot(req.videoOwner, current.id);
      requireValue(last.state === 'REVIEW_REQUIRED' && last.data.inspection?.technicalPassed === true &&
        last.data.result?.mediaPath && last.data.result?.hash, 'guided_accept_not_ready');
      const t = last.data.result.technical;
      const previous = last.quote.context?.guided?.continuationOf?.seconds || 0;
      const version = {
        id: randomUUID(), operationId: last.id, hash: last.data.result.hash, mediaPath: last.data.result.mediaPath,
        inspectionId: last.data.inspection.id, technical: t, seconds: t.uniqueSeconds,
        observed: { positions: { description: note }, continuity: note, completedEvents: [last.quote.eventId] },
        timestamps: [{ eventId: last.quote.eventId, start: previous, end: t.uniqueSeconds, finding: note }],
        simulated: current.simulated,
        acceptance: { mode: 'user-quick-accept', clinicalGroundTruth: false, note },
        addedStartSeconds: previous, eventId: last.quote.eventId,
        clipIds: current.events.map(e => e.clipId),
      };
      current.accepted = version;
      current.versions.push(version);
      last.state = 'ACCEPTED';
      last.data.inspection = { ...last.data.inspection, status: 'ACCEPTED', reviewedBy: req.videoOwner,
        reviewedAt: service.now(), acceptance: version.acceptance };
      current.state = 'COMPLETED';
      service.update(last);
      service.save(current);
      return service.snapshot(req.videoOwner, current.id);
    });
  }));
  // Last-frame I2V continuation: requires human-accepted source, idempotently reuses existing continuation for duplicate requests,
  // extracts the exact final decodable frame via FFmpeg, runs linear-cost I2V, and auto-stitches via FFmpeg.
  app.post(`${prefix}/guided/projects/:id/continue`, route(async req => {
    const parent = project(req);
    const continuationPrompt = sanitizeNote(req.body?.continuationPrompt, 2000);
    const seconds = Number(req.body?.seconds);
    requireValue(continuationPrompt, 'guided_continuation_prompt_required');
    requireValue(Number.isInteger(seconds) && seconds >= 2 && seconds <= MAX_SEGMENT_SECONDS, 'guided_duration_invalid');
    const depth = (parent.context.guided.continuationOf?.depth ?? 0) + 1;
    requireValue(depth <= maxContinuations, 'guided_continuation_limit');
    const claimToken = randomUUID();
    const claimed = service.tx(() => {
      const current = service.project(parent.id, req.videoOwner);
      requireValue(!current.cancelled, 'project_stopped');
      const accepted = current.accepted;
      requireValue(accepted?.operationId && accepted.inspectionId && accepted.mediaPath && accepted.hash,
        'guided_continuation_review_required');
      const sourceOp = service.operation(accepted.operationId, req.videoOwner);
      requireValue(sourceOp.state === 'ACCEPTED' && sourceOp.data.inspection?.status === 'ACCEPTED' &&
        sourceOp.data.inspection.id === accepted.inspectionId && sourceOp.data.inspection.technicalPassed &&
        sourceOp.data.inspection.outputHash === accepted.hash && sourceOp.data.result?.mediaPath === accepted.mediaPath &&
        sourceOp.data.result?.hash === accepted.hash, 'guided_continuation_review_required');
      const requestKey = createHash('sha256')
        .update(JSON.stringify({ sourceOpId: sourceOp.id, seconds, continuationPrompt })).digest('hex');
      current.context.guided.continuations ??= {};
      const existing = current.context.guided.continuations[requestKey];
      if (existing?.childId) {
        try {
          const childProject = service.project(existing.childId, req.videoOwner);
          if (!childProject.cancelled) return { existingChildId: existing.childId };
        } catch (_) { /* Recreate if child was removed. */ }
      }
      requireValue(!(existing?.status === 'creating' && Date.now() - (existing.startedAt || 0) < 60000),
        'guided_continuation_in_progress');
      const inFlight = Object.values(current.context.guided.continuations).some(entry =>
        entry.sourceOpId === sourceOp.id && entry.status === 'creating' && Date.now() - (entry.startedAt || 0) < 60000);
      requireValue(!inFlight, 'guided_continuation_in_progress');
      current.context.guided.continuations[requestKey] = {
        status: 'creating', token: claimToken, sourceOpId: sourceOp.id, startedAt: Date.now(),
      };
      service.save(current);
      return {
        requestKey, sourceOpId: sourceOp.id, sourcePath: accepted.mediaPath,
        sourceHash: accepted.hash, parentSeconds: accepted.seconds || current.targetSeconds,
        characters: current.context.characters, environment: current.context.environment,
        roomBackground: current.context.guided.plan?.roomBackground || null,
        behaviorId: current.context.behaviorId, cardVersion: current.context.cardVersion,
        ageGroup: current.context.ageGroup, request: current.context.guided.request,
        behaviorProfiles: current.context.guided.behaviorProfiles || null,
        cardHash: current.context.guided.cardHash,
      };
    });
    if (claimed.existingChildId) {
      const existingChild = service.snapshot(req.videoOwner, claimed.existingChildId);
      if (req.body?.autoProduce !== false && existingChild.attempts === 0 && existingChild.operations.length === 0 &&
          !existingChild.cancelled) {
        const contParent = existingChild.context?.guided?.continuationOf;
        if (contParent?.mediaPath) {
          requireValue(fs.existsSync(contParent.mediaPath) &&
            createHash('sha256').update(fs.readFileSync(contParent.mediaPath)).digest('hex') === contParent.hash,
          'source_content_changed');
        }
        const quote = service.quote(req.videoOwner, existingChild.id, { seconds });
        service.approve(req.videoOwner, quote.id, quote.fingerprint);
        await service.submit(req.videoOwner, quote.id);
        return service.snapshot(req.videoOwner, existingChild.id);
      }
      return existingChild;
    }
    let createdChildId = null;
    const verifySourceFileIntegrity = () => {
      requireValue(fs.existsSync(claimed.sourcePath), 'source_content_changed');
      const currentHash = createHash('sha256').update(fs.readFileSync(claimed.sourcePath)).digest('hex');
      requireValue(currentHash === claimed.sourceHash, 'source_content_changed');
    };
    try {
      verifySourceFileIntegrity();
      const framePath = path.join(service.directory, 'reference', `last-frame-${claimed.sourceOpId}-${randomUUID().slice(0, 8)}.png`);
      fs.mkdirSync(path.dirname(framePath), { recursive: true });
      const frameBytes = await extractLastFrame(claimed.sourcePath, framePath, ffmpeg);
      const childId = randomUUID();
      const translatedCont = await translateVisualNote(continuationPrompt, req, 2000);
      const englishContinuation = FORBIDDEN_CLINICAL_RE.test(translatedCont)
        ? translatedCont.replace(new RegExp(FORBIDDEN_CLINICAL_RE.source, 'gi'), '').replace(/\s{2,}/g, ' ').trim()
        : translatedCont;
      requireValue(englishContinuation.length > 0, 'guided_continuation_prompt_required');
      const fullPrompt = [
        `Continue seamlessly for ${seconds} seconds from the supplied opening image (the exact final frame of the preceding continuous shot).`,
        `Characters: ${claimed.characters}`,
        `Room background: ${claimed.roomBackground || claimed.environment}`,
        WIDE_FRAMING,
        NATURAL_TRANSITIONS,
        'Every unused prop, furniture piece, and background object stays firmly resting in its fixed spot under gravity; only an object actively grasped by a visible hand moves along a continuous path right-side up into a complete resting stop. Start from the exact object positions, fixed scales, counts, and open/closed states in the supplied final frame without erasing, cloning, warping, or flipping any prop.',
        `Next scene action: ${englishContinuation}`,
        SOUND_RULE,
      ].join('\n');
      const child = service.create(req.videoOwner, {
        context: {
          scenarioId: childId, planId: childId,
          behaviorId: claimed.behaviorId, cardVersion: claimed.cardVersion, ageGroup: claimed.ageGroup,
          characters: claimed.characters, environment: claimed.environment,
          guided: {
            request: claimed.request, seconds, minimum: 2, cardHash: claimed.cardHash,
            ...(claimed.behaviorProfiles ? { behaviorProfiles: claimed.behaviorProfiles } : {}),
            planState: 'ready', image: 'ready',
            plan: { contractVersion: 2, duration: seconds, characters: claimed.characters,
              environment: claimed.environment,
              ...(claimed.roomBackground ? { roomBackground: claimed.roomBackground } : {}),
              cues: [], imagePrompt: 'Extracted final frame of preceding clip.',
              videoPrompt: fullPrompt },
            continuationOf: { projectId: parent.id, operationId: claimed.sourceOpId, mediaPath: claimed.sourcePath,
              hash: claimed.sourceHash, seconds: claimed.parentSeconds, depth },
          },
        },
        events: [{ id: childId, sceneId: childId, clipId: childId, action: continuationPrompt, productionPrompt: fullPrompt }],
        targetSeconds: seconds, maxAttempts: 1,
        budgetMinor: req.body?.budgetMinor == null ? defaultProjectBudgetMinor : req.body.budgetMinor,
      });
      createdChildId = child.id;
      await service.setReferenceImage(req.videoOwner, child.id, frameBytes, ffmpeg, 'last-frame-extracted');
      service.tx(() => {
        const current = service.project(parent.id, req.videoOwner);
        current.context.guided.continuations ??= {};
        current.context.guided.continuations[claimed.requestKey] = {
          status: 'created', childId: child.id, sourceOpId: claimed.sourceOpId, createdAt: Date.now(),
        };
        service.save(current);
      });
      if (req.body?.autoProduce !== false) {
        verifySourceFileIntegrity();
        const quote = service.quote(req.videoOwner, child.id, { seconds });
        service.approve(req.videoOwner, quote.id, quote.fingerprint);
        await service.submit(req.videoOwner, quote.id);
      }
      return service.snapshot(req.videoOwner, child.id);
    } catch (error) {
      if (!createdChildId) {
        try {
          service.tx(() => {
            const current = service.project(parent.id, req.videoOwner);
            if (current.context.guided.continuations?.[claimed.requestKey]?.token === claimToken) {
              delete current.context.guided.continuations[claimed.requestKey];
              service.save(current);
            }
          });
        } catch (_) { /* Ignore cleanup failure if parent was cancelled. */ }
      }
      throw error;
    }
  }));
}

module.exports = {
  installGuidedVideo, compilePlan, buildSegments, normalizeBehaviorProfiles, CARD_PROFILE_GUIDANCE,
  violatesAtypicalOutcome, WIDE_OPEN_V_FRAMING: WIDE_FRAMING,
};
