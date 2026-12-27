"""Allowlisted source archive; no .env, panel, preload, dependencies or models."""
from pathlib import Path
import hashlib, json, tarfile

repo = Path(__file__).resolve().parents[2]
out = repo / 'outputs/d01_worker_deploy_20261121'
out.mkdir(parents=True, exist_ok=True)
names = '''server.js gemini_text.js scenario_input_generation.js
scenario_clip_generation.js scenario_comparison.js generation_capacity.js
generation_measurement.js scenario_age_group.js delta_t.js d01_fast_result.js
video_duration.js d01_pilot_jobs.js pilot_timing.js d01_worker_transport.js
start_d01_api.js package.json package-lock.json'''.split()
files = [repo / 'backend' / n for n in names]
for folder in ('validators', 'rag', 'services'):
    files += sorted((repo / 'backend' / folder).glob('*.js'))
files += [repo / p for p in (
    'backend/rag/clinical_knowledge_base.json',
    'backend/resources/Davranis_Kartlari_v02.md',
    'backend/resources/d01_pilot_profiles.json',
    'research/d01/pilot_cli.py', 'research/d01/parameters/pilot_v1.json')]
files += sorted(Path(__file__).parent.glob('*'))
files = sorted({p for p in files if p.is_file()})
manifest = {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
assert not any('panel/' in n or 'preload' in n or n.endswith('/.env') for n in manifest)
archive = out / 'd01-worker-trial.tar.gz'
with tarfile.open(archive, 'w:gz') as tar:
    for p in files:
        info = tar.gettarinfo(str(p), p.relative_to(repo).as_posix())
        info.mode = 0o644
        info.uid = info.gid = 0
        info.uname = info.gname = ''
        with p.open('rb') as stream:
            tar.addfile(info, stream)
(out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
(out / 'SHA256SUMS').write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + '  ' + archive.name + '\n', encoding='ascii')
print(f'{archive}: {len(files)} allowlisted files')
