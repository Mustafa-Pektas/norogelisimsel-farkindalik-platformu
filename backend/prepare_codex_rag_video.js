'use strict';
// Codex-authored D01 production draft. Retrieves the current card locally;
// never calls Gemini, an image model, or a video provider.
const fs = require('node:fs');
const path = require('node:path');
const { validateRequest, loadCard } = require('./scenario_input_generation');
const { validatePlanRequest, validatePlan, requiredD01ObservationSeconds } = require('./scenario_clip_generation');

async function prepare() {
  const request = validateRequest({ requestVersion: '3.0',
    behaviors: [{ behaviorId: 'D01', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' }, eventStructureVersion: '1.0',
    sceneContext: 'Codex-authored synthetic D01 block-play scene. English prompts; exactly eight seconds per clip; video extensions after the first image-to-video clip. No Gemini.' });
  const card = await loadCard(request);
  if (requiredD01ObservationSeconds(card) !== 10) throw Error('Card observation window changed; reauthor the schedule before use.');
  const safeFrame = 'FRAMING FIRST: Landscape 16:9 WIDE TWO-PERSON SHOT, not a portrait or close-up. Pull the camera back until BOTH complete seated bodies, BOTH entire heads including the tops of their hair, and the play area fit comfortably inside the image. Leave AT LEAST 15 percent of the image height as empty room ABOVE THE HIGHER HEAD, and at least 10 percent of the image width as clear space to the RIGHT of mother and to the LEFT of the child. Leave a small floor margin below their seated bodies and the cubes. Mother must not be enlarged in the foreground or touch any image edge. Aim the camera at the CENTER OF THE TWO-PERSON GROUP, not only at the lower child. Set its height between their seated face heights, with only a mild downward angle. Preserve readable faces with sharp focus and adequate image detail, rather than cropping or zooming in. The mother\'s entire hair, forehead, eyes, nose, mouth and chin must remain inside the frame throughout.';
  const framing = 'MANDATORY CAMERA-RELATIVE PLACEMENT: Put Deniz on the LEFT diagonal of the image and mother on the RIGHT diagonal, at a comparable distance from the camera and beyond the child\'s arm\'s reach. Arrange their seated bodies in an OPEN V toward the camera and the shared play mat, not directly face-to-face. Leave a clear gap between their silhouettes. Camera-relative left/right in this placement does not redefine the child-relative cube positions below. Choose the seat angles and the camera position within the open side of the V so that BOTH faces are visible in natural THREE-QUARTER views. Keep the entire group inside the safe frame defined above. BOTH faces must be sharp and evenly lit: eyes, eyebrows, cheeks, nose, mouth and chin must remain readable. Use enough depth of field for both people; no blurred mother, face-covering hair, back view, over-the-shoulder view or cropped heads. Plan the geometry so that the child\'s natural head turn toward mother still leaves the eyes, cheek and mouth visible to the camera instead of showing the back of the head or a profile-only silhouette. Preserve readable eye direction, lip movements and any naturally occurring smile throughout the video. Do not force a smile, eye contact or looking into the lens, and do not add an adult smile, gesture or other cue to provoke the response. Initially Deniz looks down at the cubes, not at mother or the camera. Preserve these seat positions, viewing angles, focus, light and framing in every extension; do not pan or zoom to compensate.';
  const continuity = safeFrame + ' A fictional 30-month-old child named Deniz has short dark hair, a plain cream T-shirt, navy trousers and grey socks. Mother wears a plain navy long-sleeved top and beige trousers. Deniz sits on a light-grey mat in a quiet living room. Mother sits to the child\'s right, beyond arm\'s reach and outside the child\'s initial forward gaze, fully visible to the camera. Soft steady daylight comes from the left window. Exactly three wooden cubes: light natural-wood cube A, slightly darker natural-wood cube B, and one navy cube. A and B are design identifiers, never visible labels. All object directions are relative to the child. A fixed oblique wide 16:9 shot keeps both complete seated bodies, both heads and faces, the child\'s hands and all cubes inside the safe frame. Preserve identities, anatomy, clothes, camera, light and room throughout. ' + framing;
  const start = 'Deniz is already seated on the camera-left diagonal, looking down at the cubes, with empty hands resting near the knees; the face remains visible in three-quarter view. All three cubes rest separately on the mat: cube B in front of Deniz, cube A 12 cm to B\'s right, and the navy cube 15 cm to B\'s left. Mother is seated quietly on the camera-right diagonal, at a comparable camera distance and beyond arm\'s reach, with her body open toward the camera and play mat and her entire head and face clearly visible in three-quarter view, with the required top and right margins. Deniz is not looking at her. Neither person looks into the lens.';
  const states = [start,
    'Deniz looks down, holding cube A in the right hand 3 cm above its original position. Cube B and the navy cube remain on the mat in their original positions. The left hand rests near the left knee; mother stays seated and silent.',
    'Cube A rests on the mat immediately to the right of cube B, with their side faces 2 cm apart. The navy cube remains 15 cm to B\'s left. Both hands are empty near the knees. Deniz looks at the two natural-wood cubes. Mother stays seated and silent.',
    'Cube A is balanced squarely on cube B, making a two-cube tower in front of Deniz. The navy cube remains on the mat to the left. Both hands rest near the knees. Deniz looks at the tower; mother stays seated in the same position.',
    'The two-cube tower and navy cube are unchanged. Deniz still looks toward the tower with both hands near the knees. Mother has just finished the single name call; no physical cue occurred.',
    'Deniz has turned the head and gaze toward mother on the right. The torso remains seated in place; hands stay near the knees. Cube A remains on B, and the navy cube remains to the left. Mother stays quiet and still.',
    'Deniz remains comfortably seated with the head and gaze toward mother. All three cubes and both hands remain in their previous locations. Mother has provided no further stimulus.',
    'Deniz looks down at the mat again. The tower has been dismantled: cube B is on the mat at its original base position, cube A is 10 cm to its right, and the navy cube is now between them. Both hands are empty near the cubes; mother remains seated and silent.',
    'The three cubes form a compact row on the mat: cube B on the left, navy cube in the middle, cube A on the right, with small gaps and no stacking. Deniz looks down at the row, both empty hands resting near the knees. Mother remains seated quietly in the same place.'
  ];
  const specs = [
    ['Pick up the first cube', 'preparation', '0-2 s: keep the initial seated pose and gaze on the blocks, with natural breathing and small spontaneous blinks. 2-6 s: Deniz reaches with the right hand and gently grasps cube A. 6-8 s: lift A to 3 cm above its original mat position and finish holding it steadily. Do not move the other cubes or turn toward mother.'],
    ['Place two cubes side by side', 'play', 'Starting from the accepted previous video, lower cube A and place it immediately to the right of cube B with a 2 cm gap. Release it naturally and return the empty right hand toward the knee by the end of the eight seconds. Keep the navy cube, mother and gaze target unchanged.'],
    ['Build the two-cube tower', 'play', 'Deniz grasps cube A with the right hand, lifts it over cube B and carefully places A squarely on B. Release the cube only after contact, then withdraw the empty hand near the knee. Complete this one natural stacking action within eight seconds. The navy cube does not move; mother stays silent.'],
    ['One natural name call', 'name_call', '0-6.8 s: Deniz remains interested in the completed tower, with natural breathing, blinks and tiny finger adjustments, without moving any cube. 6.8-8.0 s: mother naturally says the single name "Deniz" exactly once, finishing precisely at local 8.0 s. Do not stretch or sing the name. Deniz remains focused on the tower until this call ends. Mother does not touch, wave, point, lean closer or add another instruction.'],
    ['Observe the planned head turn', 'response_observation', 'Continue directly from the accepted call clip, with no cut or time jump. After the call has ended, Deniz begins a natural head and gaze turn toward mother, beginning around local 0.4 s and completing around 2.0 s. These are fictional production timings, not clinical response thresholds. For the rest of this eight-second extension, preserve the orientation with ordinary breathing and blinks. Full-body turning, eye contact and a spoken response are not required. No cube moves; mother remains silent.'],
    ['Continue the uninterrupted observation', 'response_observation', 'Extend the same accepted recording for eight more seconds. Deniz remains comfortably oriented toward mother with subtle natural breathing and blinking, without a new cue or repeated head turn. Hands and cubes remain where they were. The first two seconds complete the card\'s ten-second post-call observation window when joined to the preceding eight-second observation clip; the remaining six seconds are additional visible footage, not a new clinical deadline. Do not restart the observation or repeat the name.'],
    ['Dismantle the tower and place the navy cube', 'continuation', 'After the completed observation, Deniz naturally returns the gaze to the blocks. With the right hand, lift cube A off B and place A 10 cm to B\'s right. Then use the left hand to move the navy cube from the left into the gap between B and A. Keep cube B fixed at the old tower base position. Finish with all three cubes on the mat and empty hands. Mother gives no instruction.'],
    ['Align the row and finish', 'closure', 'Using small natural hand movements, Deniz gently aligns the existing three cubes into a compact row, preserving the order B, navy, A from left to right relative to the child. Do not stack them or introduce a new object. Finish with both empty hands near the knees and gaze on the row. Mother stays quiet; hold the final framing naturally without fading out or cutting.']
  ];
  const scenarioId = 'generated-codex-rag-d01-en8-20261207';
  const clips = specs.map(([title, phase, action], i) => {
    const id = 'd01_en8_' + String(i + 1).padStart(2, '0');
    const audio = i === 3
      ? 'Mother says "Deniz" exactly ONCE, naturally, during local 6.8-8.0 seconds, ending at 8.0 seconds. No other speech, narrator, music, sound effects or extra cue.'
      : 'Silence. No name call, speech, narrator, music, added sound effects or additional adult cue.';
    const input = i === 0
      ? 'Create the FIRST eight-second video from the user-provided initial image. Use that image as the exact starting frame.'
      : 'Extend the latest ACCEPTED source video by exactly eight NEW seconds. Continue its actual last frame and audio timeline; do not generate a separate image-to-video clip, replay earlier footage or restart the scene. If the accepted last state differs from the required starting state, stop for review instead of teleporting or silently resetting objects.';
    return { id, sceneId: id, orderInScene: 1, targetDurationS: 8,
      plannedAction: action, initialState: states[i], finalState: states[i + 1], voiceoverInstructions: audio,
      productionPrompt: [input, continuity, 'START STATE: ' + states[i], 'ACTION: ' + action,
        'END STATE: ' + states[i + 1], 'AUDIO: ' + audio,
        'One continuous realistic shot. No cuts, transitions, zoom, camera movement, slow motion, loops, floating objects, identity changes, text or watermarks. Do not execute any later clip\'s action early.'].join('\n\n') };
  });
  const graph = { schemaVersion: '1.2', scenarioId, title: 'D01 - Codex RAG draft, eight-second English video extensions',
    language: 'en', ageGroup: request.ageGroup, behaviorId: 'D01', cardVersion: '0.2', behaviors: request.behaviors,
    eventStructureVersion: '1.0', startSceneId: clips[0].sceneId,
    scenes: clips.map((c, i) => ({ id: c.sceneId, title: specs[i][0], description: c.plannedAction,
      eventPhase: specs[i][1], behaviorIds: ['D01'] })),
    transitions: clips.slice(1).map((c, i) => ({ fromSceneId: clips[i].sceneId, toSceneId: c.sceneId,
      description: 'Continue from the accepted previous video without a cut or repeated stimulus.', label: 'Extend' })),
    endSceneIds: [clips.at(-1).sceneId],
    authoringNote: 'Authored by Codex using local retrieval of D01 card v0.2 and its common rules. No Gemini. Fictional production targets, not observed behaviour or clinical conclusions.' };
  const plan = { schemaVersion: '1.1', planId: scenarioId + '-plan', scenarioId, ageGroup: request.ageGroup,
    authoringNote: graph.authoringNote + ' All eight clips are exactly eight seconds: 64 planned seconds. Every extension requires technical inspection, human acceptance and its own operation approval. Character appearance and block layout are authored design choices, not retrieved clinical facts.',
    continuityNotes: continuity,
    visualSuggestions: 'Authored visual design: realistic synthetic people, natural anatomy, matte wooden cubes, uncluttered room, fixed soft daylight. No written cube labels.',
    clips, d01CallTiming: [{ clipId: clips[3].id, callEndS: 8 }] };
  const input = validatePlanRequest({ request, graph, planId: plan.planId });
  validatePlan(JSON.stringify(plan), input, card);
  const output = path.resolve(__dirname, '../outputs/codex_rag_en8_20261207');
  const assetDir = path.resolve(__dirname, '../mobile_skeleton/assets/scenarios');
  fs.mkdirSync(output, { recursive: true });
  const source = { source: 'codex_rag_authored', author: 'Codex', geminiUsed: false, modelApiCalls: 0,
    retrieval: { method: 'Existing loadCard: behavior ID, version and age-group selection; no embedding API',
      sourceId: card.sourceId, cardVersion: card.version, sha256: card.sha256,
      commonRules: card.commonRules, selectedCards: card.selectedCards },
    schedule: { clipSeconds: 8, clips: 8, totalSeconds: 64, callEndGlobalS: 32,
      requiredObservationSeconds: 10, observationWindowGlobalS: [32, 42], plannedVisibleObservationGlobalS: [32, 48] },
    cameraLayout: { child: 'Camera-left diagonal', mother: 'Camera-right diagonal, comparable camera distance; not enlarged in foreground',
      minimumTopMarginPercent: 15, minimumOuterSideMarginPercent: 10, framingTarget: 'Both entire seated bodies and heads, including hair, inside a wide group shot',
      bodyArrangement: 'Open V toward camera and play mat; beyond arm reach', faces: 'Both in visible three-quarter views, including during the child head turn',
      initialGaze: 'Child looks down at cubes; neither person looks into the lens',
      expressions: 'Smiles and eye direction must be readable when present; no forced smile or extra adult cue' },
    request, designChoices: 'Character identity, room, camera/seat geometry, three-cube layout and movement choreography are Codex-authored. The retrieved card defines stimulus and observation rules only.' };
  for (const [name, value] of [['d01_codex_rag_en8_graph.json', graph], ['d01_codex_rag_en8_plan.json', plan], ['d01_codex_rag_en8_source.json', source]]) {
    fs.writeFileSync(path.join(assetDir, name), JSON.stringify(value, null, 2) + '\n');
    fs.writeFileSync(path.join(output, name), JSON.stringify(value, null, 2) + '\n');
  }
  for (const c of clips) fs.writeFileSync(path.join(output, c.id + '.txt'), c.productionPrompt + '\n');
  fs.writeFileSync(path.join(output, 'first-video-prompt.txt'), clips[0].productionPrompt + '\n');
  fs.writeFileSync(path.join(output, 'initial-image-prompt.txt'), [
    'Create one realistic synthetic 16:9 still image, the exact initial frame for an eight-second video.',
    continuity, 'EXACT INITIAL STATE: ' + start,
    'Deniz has not reached for a cube yet. Both hands are empty, every cube is on the mat, and the child is not oriented toward mother. Do not show the later tower, head turn or name call. No movement sequence, collage, text, labels, speech bubbles or watermark.'
  ].join('\n\n') + '\n');
  fs.writeFileSync(path.join(output, 'all-video-prompts.txt'), clips.map(c => c.id + ' - 8 seconds\n\n' + c.productionPrompt).join('\n\n====================\n\n'));
  console.log(JSON.stringify({ scenarioId, clips: clips.length, secondsPerClip: 8, totalSeconds: 64, geminiCalls: 0, validation: 'PASS', output }));
  return { request, graph, plan, source };
}
if (require.main === module) prepare().catch(e => { console.error(e.message); process.exitCode = 1; });
module.exports = { prepare };
