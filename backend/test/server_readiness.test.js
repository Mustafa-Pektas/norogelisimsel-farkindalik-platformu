'use strict';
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
