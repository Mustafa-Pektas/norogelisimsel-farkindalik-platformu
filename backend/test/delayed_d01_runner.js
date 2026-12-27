// Real worker process with controlled delays; no Python/model execution.
const fs=require('node:fs'),path=require('node:path');
const base=require('./controlled_d01_runner');
module.exports=(executable,args,options)=>{
  const child=base(executable,args,options),finish=child.finish;
  child.finish=()=>{
    const run=args[args.indexOf('--output-dir')+1];fs.mkdirSync(run,{recursive:true});
    const state=path.join(run,'state.json');
    fs.writeFileSync(state,JSON.stringify({stage:'automatic_call',processed_frames:0,video_metadata:{decoded_frame_count:5}}));
    setTimeout(()=>fs.writeFileSync(state,JSON.stringify({stage:'tracking',processed_frames:2,video_metadata:{decoded_frame_count:5}})),550);
    setTimeout(()=>finish(),1600);
  };
  return child;
};
