# Kapsam: Bu imaj yalnızca Node.js senaryo/API katmanını çalıştırır; içinde
# Python, FFmpeg ve research/analysis/ otonom video analiz hattı bulunmaz.
# Otonom D01-D10 video analizi + GPU sunucu kurulumu için
# deployment/unified-server/install_ubuntu.sh kullanılır.
FROM node:24.21.0-bookworm-slim

ENV NODE_ENV=production \
    BACKEND_MODE=deployment \
    AUTONOMOUS_ANALYSIS_ENABLED=false \
    PORT=8000

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --omit=dev

# Yalnız sunucunun çalıştırdığı modüller, doğrulayıcı ve kanonik kart kaynağı.
COPY --chown=node:node server.js gemini_text.js scenario_input_generation.js \
  scenario_clip_generation.js scenario_comparison.js generation_capacity.js \
  generation_measurement.js d01_pilot_jobs.js pilot_timing.js \
  scenario_age_group.js delta_t.js d01_fast_result.js video_duration.js \
  video_production.js video_fal_provider.js video_media.js video_runtime.js video_inspection.js \
  guided_video.js guided_template.js video_seam.js video_staging.js video_scene_layout.js video_audio_probe.py \
  scenario_action_contract.js scenario_action_duration.js scenario_staged_generation.js \
  scenario_duration_draft.js scenario_event_duration.js \
  scenario_events.js d01_worker_transport.js \
  awareness_decision.js awareness_explainer.js autonomous_analysis_jobs.js ./
COPY --chown=node:node validators/ ./validators/
COPY --chown=node:node rag/ ./rag/
COPY --chown=node:node services/ ./services/
COPY --chown=node:node resources/Davranis_Kartlari_v02.md ./resources/
COPY --chown=node:node resources/d01_pilot_profiles.json ./resources/

USER node
EXPOSE 8000
CMD ["node", "server.js"]
