'use strict';
const path = require('node:path');
const dotenv = require('dotenv');
dotenv.config({ path: path.join(__dirname, '.env') });
dotenv.config({ path: path.join(__dirname, '.env.video.local'), override: true });
const { createApp } = require('./server');
const env = { ...process.env, PORT: process.env.VIDEO_PORT || '18088',
  BACKEND_MODE: 'development', PILOT_D01_ENABLED: 'false' };
if (env.VIDEO_PRODUCTION_ENABLED !== 'true') throw Error('Run npm run video:prepare first.');
const app = createApp({ env });
const server = app.listen(Number(env.PORT), '127.0.0.1', () => {
  console.log('Video API: http://127.0.0.1:' + env.PORT + ' (provider: ' + (env.VIDEO_PROVIDER || 'fake') + ')');
  console.log('Every generation and extend still requires its own server-side approval.');
});
server.requestTimeout = 7 * 60 * 1000;
server.headersTimeout = 65 * 1000;
for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => {
  server.close(() => { app.locals.videoProduction?.close(); });
});
