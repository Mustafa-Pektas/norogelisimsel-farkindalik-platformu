'use strict';
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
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

async function assembleContinuation(source, continuation, destination, overlapSeconds, { ffmpeg, ffprobe }) {
  if (!ffmpeg || !Number.isFinite(overlapSeconds) || overlapSeconds < 0) throw Error('invalid_assembly');
  // Re-encode both streams to one consistent timeline; never append a full-video output.
  const tracks = await Promise.all([source, continuation].map(async file => {
    const { stdout } = await run(ffprobe, ['-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'json', file]);
    return JSON.parse(stdout).streams.length > 0;
  }));
  if (tracks[0] !== tracks[1]) throw Error('audio_track_discontinuity');
  const audio = tracks[0];
  const filter = `[0:v]setpts=PTS-STARTPTS[v0];[1:v]trim=start=${overlapSeconds},setpts=PTS-STARTPTS[v1];` +
    (audio ? `[0:a]asetpts=PTS-STARTPTS[a0];[1:a]atrim=start=${overlapSeconds},asetpts=PTS-STARTPTS[a1];[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]` :
      '[v0][v1]concat=n=2:v=1:a=0[v]');
  await run(ffmpeg, ['-nostdin', '-y', '-i', source, '-i', continuation,
    '-filter_complex', filter, '-map', '[v]', ...(audio ? ['-map', '[a]', '-c:a', 'aac'] : ['-an']),
    '-c:v', 'libx264', destination], { timeout: 180000 });
  return destination;
}
function uniqueDuration({ mode, measuredSeconds, previousSeconds = 0, overlapSeconds = 0 }) {
  if (![measuredSeconds, previousSeconds, overlapSeconds].every(Number.isFinite) || measuredSeconds <= 0 ||
      previousSeconds < 0 || overlapSeconds < 0 || (mode === 'continuation' && measuredSeconds <= overlapSeconds)) throw Error('invalid_duration');
  if (mode === 'full') return measuredSeconds;
  if (mode === 'continuation') return previousSeconds + measuredSeconds - overlapSeconds;
  throw Error('unknown_output_mode');
}
module.exports = { inspectMedia, assembleContinuation, uniqueDuration, imageType, inspectReferenceImage };
