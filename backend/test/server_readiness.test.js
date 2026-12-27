'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const assert = require('node:assert/strict');
const { runReadinessChecks, formatReport, isNonPlaceholderSecret } = require('../check_server_readiness');

test('check_server_readiness detects missing deployment secrets and never leaks configured secrets', async () => {
  assert.equal(isNonPlaceholderSecret('BURAYA_GEMINI_API_KEY_YAZIN'), false);
  assert.equal(isNonPlaceholderSecret('real-secret-token-123456'), true);

  const missing = await runReadinessChecks({
    BACKEND_MODE: 'deployment',
    AUTONOMOUS_ANALYSIS_ENABLED: 'false',
    VIDEO_PRODUCTION_ENABLED: 'false',
    VIDEO_FFMPEG: 'nonexistent-ffmpeg-binary-xyz',
    VIDEO_FFPROBE: 'nonexistent-ffprobe-binary-xyz',
  }, { checkNetwork: false });
  assert.equal(missing.ready, false);
  assert.ok(missing.items.some(i => i.name === 'TEAM_ACCESS_KEY' && i.status === 'fail'));

  const secret = 'ULTRA_SECRET_TOKEN_NEVER_PRINT_9999';
  const configured = await runReadinessChecks({
    BACKEND_MODE: 'deployment',
    TEAM_ACCESS_KEY: secret,
    GEMINI_API_KEY: secret,
    FAL_KEY: secret,
    VIDEO_ACCESS_TOKENS: JSON.stringify({ ekip: secret }),
    AUTONOMOUS_ANALYSIS_ENABLED: 'false',
    VIDEO_PRODUCTION_ENABLED: 'true',
    VIDEO_PROVIDER: 'fake',
    VIDEO_FFMPEG: 'nonexistent-ffmpeg-binary-xyz',
    VIDEO_FFPROBE: 'nonexistent-ffprobe-binary-xyz',
  }, { checkNetwork: false });
  const text = formatReport(configured);
  assert.doesNotMatch(text, /ULTRA_SECRET_TOKEN_NEVER_PRINT_9999/);
  assert.ok(configured.items.some(i => i.name === 'TEAM_ACCESS_KEY' && i.status === 'ok'));
  assert.ok(configured.items.some(i => i.name === 'VIDEO_ACCESS_TOKENS' && i.status === 'ok'));
});

test('check_server_readiness rejects short/placeholder VIDEO_ACCESS_TOKENS and expired/unverified Fal manifests', async t => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'readiness-test-'));
  t.after(() => fs.rmSync(tmpDir, { recursive: true, force: true }));

  const expiredPath = path.join(tmpDir, 'expired.json');
  fs.writeFileSync(expiredPath, JSON.stringify({
    generate: {
      endpoint: 'alibaba/happy-wan/image-to-video',
      schemaVerifiedAt: Date.now() - 86400000,
      schema: { type: 'object', properties: {} },
      price: { bounded: true, currency: 'USD', basis: 'addedSeconds', expiresAt: Date.now() - 60000 },
    },
  }));

  const unverifiedPath = path.join(tmpDir, 'unverified.json');
  fs.writeFileSync(unverifiedPath, JSON.stringify({
    generate: {
      endpoint: 'alibaba/happy-wan/image-to-video',
      price: { expiresAt: Date.now() + 3600000 },
    },
  }));

  const freshPath = path.join(tmpDir, 'fresh.json');
  fs.writeFileSync(freshPath, JSON.stringify({
    generate: {
      endpoint: 'alibaba/happy-wan/image-to-video',
      schemaVerifiedAt: Date.now(),
      durationParameter: 'duration',
      resultPath: 'video.url',
      schema: { type: 'object', properties: {} },
      price: {
        bounded: true,
        currency: 'USD',
        basis: 'addedSeconds',
        estimateMinorPerUnit: 5,
        ceilingMinorPerUnit: 6,
        expiresAt: Date.now() + 3600000,
      },
    },
  }));

  const bad = await runReadinessChecks({
    BACKEND_MODE: 'deployment',
    TEAM_ACCESS_KEY: 'valid-team-key-1234567890',
    AUTONOMOUS_ANALYSIS_ENABLED: 'false',
    VIDEO_PRODUCTION_ENABLED: 'true',
    VIDEO_PROVIDER: 'fal',
    VIDEO_EXTERNAL_NETWORK: 'false',
    FAL_KEY: 'fal-valid-secret-key-123456',
    VIDEO_ACCESS_TOKENS: JSON.stringify({ ekip: 'too-short-16char' }),
    VIDEO_FAL_MANIFEST: expiredPath,
    VIDEO_FFMPEG: 'nonexistent-ffmpeg-binary-xyz',
    VIDEO_FFPROBE: 'nonexistent-ffprobe-binary-xyz',
  }, { checkNetwork: false });
  assert.ok(bad.items.some(i => i.name === 'VIDEO_ACCESS_TOKENS' && i.status === 'fail' && i.detail.includes('24 karakter')));
  assert.ok(bad.items.some(i => i.name === 'VIDEO_EXTERNAL_NETWORK' && i.status === 'fail'));
  assert.ok(bad.items.some(i => i.name === 'VIDEO_PUBLIC_BASE_URL' && i.status === 'fail'));
  assert.ok(bad.items.some(i => i.name === 'VIDEO_FAL_MANIFEST' && i.status === 'fail'));

  const placeholderAndUnverified = await runReadinessChecks({
    BACKEND_MODE: 'deployment',
    TEAM_ACCESS_KEY: 'BURAYA_UZUN_YER_TUTUCU_ANAHTAR_123456',
    AUTONOMOUS_ANALYSIS_ENABLED: 'false',
    VIDEO_PRODUCTION_ENABLED: 'true',
    VIDEO_PROVIDER: 'fal',
    VIDEO_EXTERNAL_NETWORK: 'true',
    VIDEO_SOURCE_TRANSPORT: 'inline',
    FAL_KEY: 'fal-valid-secret-key-123456',
    VIDEO_ACCESS_TOKENS: JSON.stringify({ ekip: 'BURAYA_EN_AZ_24_KARAKTER_RASTGELE_ANAHTAR' }),
    VIDEO_FAL_MANIFEST: unverifiedPath,
    VIDEO_FFMPEG: 'nonexistent-ffmpeg-binary-xyz',
    VIDEO_FFPROBE: 'nonexistent-ffprobe-binary-xyz',
  }, { checkNetwork: false });
  assert.ok(placeholderAndUnverified.items.some(i => i.name === 'TEAM_ACCESS_KEY' && i.status === 'fail'));
  assert.ok(placeholderAndUnverified.items.some(i => i.name === 'VIDEO_ACCESS_TOKENS' && i.status === 'fail' && i.detail.includes('yer tutucu')));
  assert.ok(placeholderAndUnverified.items.some(i => i.name === 'VIDEO_FAL_MANIFEST' && i.status === 'fail' && i.detail.includes('unverified_manifest')));

  const good = await runReadinessChecks({
    BACKEND_MODE: 'deployment',
    TEAM_ACCESS_KEY: 'valid-team-key-1234567890',
    AUTONOMOUS_ANALYSIS_ENABLED: 'false',
    VIDEO_PRODUCTION_ENABLED: 'true',
    VIDEO_PROVIDER: 'fal',
    VIDEO_EXTERNAL_NETWORK: 'true',
    VIDEO_SOURCE_TRANSPORT: 'inline',
    FAL_KEY: 'fal-valid-secret-key-123456',
    VIDEO_ACCESS_TOKENS: JSON.stringify({ ekip: 'a-very-long-valid-token-at-least-24-chars' }),
    VIDEO_FAL_MANIFEST: freshPath,
    VIDEO_FFMPEG: 'nonexistent-ffmpeg-binary-xyz',
    VIDEO_FFPROBE: 'nonexistent-ffprobe-binary-xyz',
  }, { checkNetwork: false });
  assert.ok(good.items.some(i => i.name === 'VIDEO_ACCESS_TOKENS' && i.status === 'ok'));
  assert.ok(good.items.some(i => i.name === 'VIDEO_EXTERNAL_NETWORK' && i.status === 'ok'));
  assert.ok(good.items.some(i => i.name === 'VIDEO_FAL_MANIFEST' && i.status === 'ok'));

  const badProvider = await runReadinessChecks({
    BACKEND_MODE: 'deployment',
    TEAM_ACCESS_KEY: 'valid-team-key-1234567890',
    AUTONOMOUS_ANALYSIS_ENABLED: 'false',
    VIDEO_PRODUCTION_ENABLED: 'true',
    VIDEO_PROVIDER: 'unknown_provider',
    VIDEO_ACCESS_TOKENS: JSON.stringify({ ekip: 'a-very-long-valid-token-at-least-24-chars' }),
    VIDEO_FFMPEG: 'nonexistent-ffmpeg-binary-xyz',
    VIDEO_FFPROBE: 'nonexistent-ffprobe-binary-xyz',
  }, { checkNetwork: false });
  assert.ok(badProvider.items.some(i => i.name === 'VIDEO_PROVIDER' && i.status === 'fail'));
});
