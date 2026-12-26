'use strict';
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const fs = require('node:fs');
const path = require('node:path');
const run = promisify(execFile);

function imageType(bytes) {
  if (bytes.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))) return { extension: 'png', mimeType: 'image/png' };
  if (bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255) return { extension: 'jpg', mimeType: 'image/jpeg' };
  if (bytes.toString('ascii', 0, 4) === 'RIFF' && bytes.toString('ascii', 8, 12) === 'WEBP') return { extension: 'webp', mimeType: 'image/webp' };
  throw Error('reference_image_format_invalid');
}
async function inspectReferenceImage(file, { ffmpeg, ffprobe }) {
  if (!ffmpeg || !ffprobe) throw Error('media_tools_required');
  const { stdout } = await run(ffprobe, ['-v', 'error', '-show_streams', '-of', 'json', file], { timeout: 15000 });
  const streams = JSON.parse(stdout).streams;
  const v = streams.find(s => s.codec_type === 'video');
  if (!v || !(v.width > 0 && v.height > 0) || v.width > 4096 || v.height > 4096 ||
      v.width * v.height > 16000000 || v.width / v.height < 0.4 || v.width / v.height > 2.5) throw Error('reference_image_dimensions_invalid');
  await run(ffmpeg, ['-nostdin', '-v', 'error', '-xerror', '-i', file, '-frames:v', '1', '-f', 'null', '-'], { timeout: 15000 });
  return { width: v.width, height: v.height, decodable: true };
}

async function inspectMedia(file, { ffmpeg, ffprobe }) {
  if (!ffmpeg || !ffprobe) throw Error('ffmpeg_and_ffprobe_required');
  const { stdout } = await run(ffprobe, ['-v', 'error', '-show_streams', '-show_format', '-of', 'json', file]);
  const meta = JSON.parse(stdout); const v = meta.streams.find(s => s.codec_type === 'video');
  if (!v) throw Error('video_stream_required');
  const [n, d] = (v.avg_frame_rate || '0/1').split('/').map(Number);
  const durationSeconds = Number(meta.format.duration);
  if (!(durationSeconds > 0) || !(n / d > 0)) throw Error('invalid_video_timeline');
  const { stderr } = await run(ffmpeg, ['-nostdin', '-hide_banner', '-v', 'info', '-xerror', '-err_detect', 'explode', '-i', file,
    '-vf', 'freezedetect=n=-50dB:d=2', '-f', 'null', '-'], { maxBuffer: 16 * 1024 * 1024, timeout: 180000 });
  return { decodable: true, durationSeconds, fps: n / d, width: v.width, height: v.height,
    audioChannels: meta.streams.find(s => s.codec_type === 'audio')?.channels || 0,
    freezeChecked: true, freezeDetected: stderr.includes('freeze_start'),
    // Frame freeze analysis cannot establish nonadjacent semantic repetition or continuity.
    repeatChecked: false, transitionChecked: false, passed: false,
    findings: ['Nonadjacent repeats, transition and behavior require timestamped review.'] };
}

const TRANSCRIPT_MIN_CONFIDENCE = 0.20;
const UNEXPECTED_MIN_CONFIDENCE = 0.25;
const MIN_WORD_DURATION_SECONDS = 0.05;

function summarizeTranscriptWords(words, spoken) {
  const normalize = value => value.toLocaleLowerCase('tr').normalize('NFC').match(/[\p{L}\p{N}]+/gu) || [];
  const hasRealSpan = w => Number.isFinite(w.start) && Number.isFinite(w.end) && (w.end - w.start) >= MIN_WORD_DURATION_SECONDS;
  const tokens = words.flatMap(w => normalize(w.text).map(token => ({ ...w, token })));
  const expectedTokens = new Set(spoken.flatMap(c => normalize(c.dialogue)));
  const displayWords = words.filter(w => {
    const parts = normalize(w.text);
    if (!parts.length) return false;
    if (parts.some(token => expectedTokens.has(token))) return true;
    return hasRealSpan(w) && w.confidence >= TRANSCRIPT_MIN_CONFIDENCE;
  });
  const unexpectedWords = words
    .filter(w => hasRealSpan(w) && w.confidence >= UNEXPECTED_MIN_CONFIDENCE && normalize(w.text).some(token => !expectedTokens.has(token)))
    .slice(0, 20);
  return {
    transcript: displayWords.map(w => w.text).join(' '),
    unexpectedWords,
    cues: spoken.map(cue => {
      const phrase = normalize(cue.dialogue);
      const occurrences = [];
      for (let i = 0; phrase.length && i <= tokens.length - phrase.length; i++) {
        const match = tokens.slice(i, i + phrase.length);
        if (phrase.every((token, j) => token === match[j].token)) {
          occurrences.push({ start: match[0].start, end: match.at(-1).end,
            confidence: Math.min(...match.map(w => w.confidence)) });
        }
      }
      return { behaviorId: cue.behaviorId, expected: cue.dialogue, occurrences,
        inWindow: occurrences.filter(w => w.end >= cue.start - 0.25 && w.start <= cue.end + 0.25).length };
    }),
  };
}

async function inspectGuidedAudio(file, cues, tools) {
  const spoken = cues.filter(c => c.dialogue);
  let peakDb;
  try {
    const { stderr } = await run(tools.ffmpeg, ['-nostdin', '-hide_banner', '-i', file,
      '-map', '0:a:0', '-af', 'volumedetect', '-vn', '-f', 'null', '-'], { timeout: 25000, windowsHide: true });
    const match = /max_volume:\s*(-?[\d.]+) dB/.exec(stderr);
    if (match) peakDb = Number(match[1]);
  } catch (_) { /* Audio-track and media checks handle missing or invalid tracks. */ }
  const silent = Number.isFinite(peakDb) ? peakDb <= -55 : null;
  const summary = { peakDb: peakDb ?? null, silent, status: silent ? 'silent' : 'unavailable' };
  if (silent || !tools.python || !tools.model || !fs.existsSync(tools.python) ||
      !fs.existsSync(path.join(tools.model, 'model.bin'))) return summary;
  try {
    const { buildSafeChildEnv } = require('./autonomous_analysis_jobs');
    const { stdout } = await run(tools.python, [path.join(__dirname, 'video_audio_probe.py'), file, tools.model],
      { timeout: 120000, maxBuffer: 512 * 1024, windowsHide: true, env: buildSafeChildEnv(process.env) });
    const words = JSON.parse(stdout);
    if (!Array.isArray(words) || words.length > 1500 || !words.every(w => typeof w.text === 'string' &&
      Number.isFinite(w.start) && Number.isFinite(w.end) && w.end >= w.start && Number.isFinite(w.confidence))) return summary;
    return { ...summary, status: 'transcribed', ...summarizeTranscriptWords(words, spoken) };
  } catch (_) { return summary; }
}

async function assembleContinuation(source, continuation, destination, overlapSeconds, { ffmpeg, ffprobe, seamlessJoin = false }) {
  if (!ffmpeg || !Number.isFinite(overlapSeconds) || overlapSeconds < 0) throw Error('invalid_assembly');
  // Re-encode both streams to one consistent timeline; never append a full-video output.
  const infos = await Promise.all([source, continuation].map(async file => {
    const { stdout } = await run(ffprobe, [
      '-v', 'error', '-show_entries', 'stream=codec_type,width,height,r_frame_rate,avg_frame_rate,duration,channels',
      '-show_entries', 'format=duration', '-of', 'json', file,
    ]);
    const parsed = JSON.parse(stdout);
    const v = (parsed.streams || []).find(s => s.codec_type === 'video') || {};
    const a = (parsed.streams || []).find(s => s.codec_type === 'audio') || null;
    const rateStr = (v.avg_frame_rate && v.avg_frame_rate !== '0/0') ? v.avg_frame_rate : (v.r_frame_rate || '24/1');
    const [num, den = 1] = String(rateStr).split('/').map(Number);
    const fps = (Number.isFinite(num) && Number.isFinite(den) && den > 0 && num > 0) ? num / den : 24;
    const duration = Number(v.duration) || Number(parsed.format?.duration) || 0;
    return { hasAudio: Boolean(a), channels: a?.channels || 0, width: Number(v.width) || 0, height: Number(v.height) || 0, fps, duration };
  }));
  if (infos[0].hasAudio !== infos[1].hasAudio) throw Error('audio_track_discontinuity');
  const audio = infos[0].hasAudio;
  // For last-frame I2V continuations, drop the duplicate opening frame of the next clip and apply a
  // subtle 160ms video+audio crossfade to eliminate 1-frame micro-stutter, exposure jump, and audio pop.
  const fadeSec = 0.16;
  const canSeamless = seamlessJoin && overlapSeconds === 0 && infos[0].duration >= 1.0 && infos[1].duration >= 1.0 &&
    infos[0].width > 0 && infos[0].height > 0;
  if (canSeamless) {
    const fps = Math.max(12, Math.min(60, Math.round(infos[0].fps || 24)));
    const frameSec = 1 / fps;
    const offset = Math.max(0.1, infos[0].duration - fadeSec);
    const chLayout = infos[0].channels === 1 ? 'mono' : 'stereo';
    const vPrep0 = `[0:v]fps=${fps},scale=${infos[0].width}:${infos[0].height}:flags=lanczos,setsar=1,format=yuv420p,settb=AVTB,setpts=PTS-STARTPTS[v0]`;
    const vPrep1 = `[1:v]fps=${fps},scale=${infos[0].width}:${infos[0].height}:flags=lanczos,setsar=1,format=yuv420p,trim=start_frame=1,settb=AVTB,setpts=PTS-STARTPTS[v1]`;
    const vBlend = `[v0][v1]xfade=transition=fade:duration=${fadeSec.toFixed(3)}:offset=${offset.toFixed(3)},format=yuv420p[v]`;
    const filter = audio
      ? `${vPrep0};${vPrep1};${vBlend};` +
        `[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=${chLayout},asetpts=PTS-STARTPTS[a0];` +
        `[1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=${chLayout},atrim=start=${frameSec.toFixed(4)},asetpts=PTS-STARTPTS[a1];` +
        `[a0][a1]acrossfade=d=${fadeSec.toFixed(3)}:c1=tri:c2=tri[a]`
      : `${vPrep0};${vPrep1};${vBlend}`;
    await run(ffmpeg, ['-nostdin', '-y', '-i', source, '-i', continuation,
      '-filter_complex', filter, '-map', '[v]', ...(audio ? ['-map', '[a]', '-c:a', 'aac', '-b:a', '128k'] : ['-an']),
      '-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', destination], { timeout: 180000 });
    return destination;
  }
  const filter = `[0:v]setpts=PTS-STARTPTS[v0];[1:v]trim=start=${overlapSeconds},setpts=PTS-STARTPTS[v1];` +
    (audio ? `[0:a]asetpts=PTS-STARTPTS[a0];[1:a]atrim=start=${overlapSeconds},asetpts=PTS-STARTPTS[a1];[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]` :
      '[v0][v1]concat=n=2:v=1:a=0[v]');
  await run(ffmpeg, ['-nostdin', '-y', '-i', source, '-i', continuation,
    '-filter_complex', filter, '-map', '[v]', ...(audio ? ['-map', '[a]', '-c:a', 'aac'] : ['-an']),
    '-c:v', 'libx264', destination], { timeout: 180000 });
  return destination;
}
async function extractLastFrame(source, destination, { ffmpeg, ffprobe }) {
  if (!ffmpeg || !ffprobe) throw Error('ffmpeg_and_ffprobe_required');
  const { stdout } = await run(ffprobe, ['-v', 'error', '-select_streams', 'v:0',
    '-show_entries', 'stream=duration', '-of', 'json', source],
  { timeout: 15000, windowsHide: true });
  const videoDuration = Number(JSON.parse(stdout)?.streams?.[0]?.duration);
  const extract = async seekArgs => {
    try { fs.rmSync(destination, { force: true }); } catch (_) { /* ignore */ }
    await run(ffmpeg, ['-nostdin', '-v', 'error', '-y', ...seekArgs, '-i', source,
      '-map', '0:v:0', '-fps_mode', 'passthrough', '-update', '1', destination],
    { timeout: 30000, windowsHide: true });
  };
  // Seek relative to the video stream duration (not container EOF, which may be longer due to audio).
  const seekArgs = Number.isFinite(videoDuration) && videoDuration > 2
    ? ['-ss', Math.max(0, videoDuration - 1.5).toFixed(3)] : [];
  await extract(seekArgs);
  if (!fs.existsSync(destination) || fs.statSync(destination).size === 0) {
    // Fallback to full-stream pass if seek overshot due to inaccurate container metadata.
    await extract([]);
  }
  const bytes = fs.readFileSync(destination);
  imageType(bytes);
  return bytes;
}
function uniqueDuration({ mode, measuredSeconds, previousSeconds = 0, overlapSeconds = 0 }) {
  if (![measuredSeconds, previousSeconds, overlapSeconds].every(Number.isFinite) || measuredSeconds <= 0 ||
      previousSeconds < 0 || overlapSeconds < 0 || (mode === 'continuation' && measuredSeconds <= overlapSeconds)) throw Error('invalid_duration');
  if (mode === 'full') return measuredSeconds;
  if (mode === 'continuation') return previousSeconds + measuredSeconds - overlapSeconds;
  throw Error('unknown_output_mode');
}
module.exports = { inspectMedia, inspectGuidedAudio, summarizeTranscriptWords, assembleContinuation, extractLastFrame, uniqueDuration, imageType, inspectReferenceImage };
