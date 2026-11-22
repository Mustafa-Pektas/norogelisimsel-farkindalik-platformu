// Controlled acceptance runner, reused from the existing valid backend fixture. Never runs inference.
const fs=require('node:fs'),path=require('node:path');
const {EventEmitter}=require('node:events');const {PassThrough}=require('node:stream');
const {createHash}=require('node:crypto');const hash=b=>createHash('sha256').update(b).digest('hex');
  function runner(executable, args, options) {
    const child = new EventEmitter(); child.stdout = new PassThrough(); child.stderr = new PassThrough(); child.signals = [];
    child.kill = signal => { child.signals.push(signal); return true; }; child.args = args; child.options = options;
    child.finish = (kind = 'completed', callTiming) => {
      const at = key => args[args.indexOf(key) + 1]; const run = at('--output-dir'); fs.mkdirSync(run,{recursive:true});
      fs.mkdirSync(path.join(run, 'details')); fs.writeFileSync(path.join(run, 'details', 'controlled.json'), '{}');
      const manual = args.includes('--manual') ? JSON.parse(fs.readFileSync(at('--manual'))).marks : {};
      if (args.some(a => a.endsWith('fast_cli.py'))) {
        const callStart = manual.call_start_s ? manual.call_start_s.media_time_ms / 1000 : undefined;
        const callEnd = manual.call_end_s ? manual.call_end_s.media_time_ms / 1000 : undefined;
        const candidate = { candidate_id: 'candidate_001', movement_start_s: .05, movement_end_s: .1,
          start_confirmation_time_s: .08, end_confirmation_time_s: .12,
          start_minus_manual_call_start_s: callStart === undefined ? null : .05-callStart,
          start_minus_manual_call_end_s: callEnd === undefined ? null : .05-callEnd,
          callPhase: callStart === undefined ? 'call_unknown' : .05 < callStart ? 'before_call' : .05 <= callEnd ? 'during_call' : 'after_call' };
        fs.writeFileSync(path.join(run,'state.json'), JSON.stringify({status:kind,method:'mediapipe_pnp_flow',model_loaded:true,processed_frames:5,valid_frames:3,invalid_frames:2}));
        fs.writeFileSync(path.join(run,'result.json'), JSON.stringify({schema_version:'d01-fast-result-1.0',method:'mediapipe_pnp_flow',video_hash:hash(fs.readFileSync(at('--video'))),
          video_metadata:{width:640,height:480,fps:24,decoded_frame_count:5,duration_s:5/24},counts:{processed:5,valid:3,invalid:2},
          manualTimes:Object.fromEntries(['call_start_s','call_end_s','response_start_s','response_end_s'].map(k=>[k,{time_s:manual[k] ? manual[k].media_time_ms/1000:null}])),
          movements:{raw:[candidate],ema_050:[candidate]},coverage:{poseFrames:3,flowOnlyFrames:1,lostFrames:1,ambiguousFrames:0,totalFrames:5},
          missingPoseIntervals:[{startS:0,endS:.04,frames:2}],targetSelection:args.includes('--target-point')?'manual_initial_point':'single_face_candidate_role_unverified',identityStatus:'continuity_candidate_not_biometric_identity',
          timings:{media_preflight_s:.01,model_load_s:.02,tracking_pnp_s:.03,candidate_postprocess_s:.01,report_preparation_s:.01,total_s:.08},
          detail_files:{frames:{path:'details/controlled.json',sha256:hash(Buffer.from('{}'))}}}));
        if (args.includes('--pose-engine')) {
          const file=path.join(run,'result.json');const result=JSON.parse(fs.readFileSync(file));
          result.poseEngine=at('--pose-engine');fs.writeFileSync(file,JSON.stringify(result));
          const stateFile=path.join(run,'state.json');const state=JSON.parse(fs.readFileSync(stateFile));
          state.pose_engine=result.poseEngine;fs.writeFileSync(stateFile,JSON.stringify(state));
        }
        if (callTiming) {
          const file=path.join(run,'result.json');const result=JSON.parse(fs.readFileSync(file));
          result.callTiming=callTiming;result.timings.audio_s=.04;
          for (const mode of ['raw','ema_050']) for (const c of result.movements[mode]) {
            const a=callTiming.startS,b=callTiming.endS;
            c.start_minus_manual_call_start_s=a===null?null:c.movement_start_s-a;
            c.start_minus_manual_call_end_s=b===null?null:c.movement_start_s-b;
            c.callPhase=a===null?'call_unknown':c.movement_start_s<a?'before_call':c.movement_start_s<=b?'during_call':'after_call';
          }
          fs.writeFileSync(file,JSON.stringify(result));
        }
        child.emit('close', kind === 'completed' ? 0 : 1); return;
      }
      fs.writeFileSync(path.join(run, 'state.json'), JSON.stringify({ status: kind, mode: 'cpu_inference', model_loaded: true, processed_frames: 5, valid_frames: 5, invalid_frames: 0 }));
      const candidate = { candidate_id: 'candidate_001', movement_start_s: 1, movement_end_s: 2,
        start_confirmation_time_s: 1.1, end_confirmation_time_s: 2.2,
        start_minus_manual_call_start_s: manual.call_start_s ? 1 - manual.call_start_s.media_time_ms / 1000 : null,
        start_minus_manual_call_end_s: manual.call_end_s ? 1 - manual.call_end_s.media_time_ms / 1000 : null };
      fs.writeFileSync(path.join(run, 'result.json'), JSON.stringify({ schema_version: 'd01-pilot-result-1.0', protocol_version: 'd01-pilot-fixed-1.0', model_inference_performed: true,
        user_marked_input: args.includes('--user-marked') ? { schema_version: 'd01-user-marked-input-1.0', source_type: 'user_marked',
          roi: JSON.parse(fs.readFileSync(at('--roi'))), video_metadata: { width: 640, height: 480, fps: 24, decoded_frame_count: 5, duration_s: 5 / 24 } } : null,
        detail_files: { controlled: { path: 'details/controlled.json', sha256: hash(Buffer.from('{}')) } },
        video: { sha256: hash(fs.readFileSync(at('--video'))), path: '/private/path-not-for-api' },
        manual: { marks: Object.fromEntries(['call_start_s', 'call_end_s', 'response_start_s', 'response_end_s'].map(k => [k, { time_s: manual[k] ? manual[k].media_time_ms / 1000 : null }])) },
        movement_results: Object.fromEntries(['raw', 'ema_050'].map(m => [m, { settings: { base: { candidates: [candidate] } } }])),
        settling: { conditions: [] }, secretFixture: 'must-not-be-returned' }));
      child.emit('close', kind === 'completed' ? 0 : 1);
    };
    setImmediate(()=>child.finish()); return child;
  }

module.exports=runner;
