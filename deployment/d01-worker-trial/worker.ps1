[CmdletBinding()]
param([string]$Repo = 'C:\Projeler\Norogelisim\mobil_rag_223bc7d')
$ErrorActionPreference = 'Stop'
$dataRoot = Split-Path -Parent $Repo
$env:BACKEND_MODE = 'deployment'
$env:NODE_OPTIONS = ''
$env:D01_CONTROLLED_RUNNER = ''
$env:D01_API_URL = 'https://31.77.69.171:18486'
$env:D01_WORKER_ID = 'windows-rtx4050-trial'
$env:D01_WORK_DIR = Join-Path $Repo 'outputs/d01_https_trial_worker'
$env:PILOT_D01_PYTHON = Join-Path $dataRoot '.venv_headpose/Scripts/python.exe'
$env:PILOT_D01_FAST_PYTHON = Join-Path $dataRoot 'calisma/video2_stride4_cpu_cuda_20261115_01/.venv_full/Scripts/python.exe'
$env:PILOT_D01_WEIGHTS = Join-Path $dataRoot 'araclar/6DRepNet360_Full-Rotation_300W_LP+Panoptic.pth'
$env:PILOT_D01_OFFICIAL_SOURCE = Join-Path $dataRoot 'dis_kaynaklar/6DRepNet360'
$env:PILOT_D01_FACE_MODEL = Join-Path $dataRoot 'calisma/Video Analizinin Feasibility Testi/face_landmarker.task'
$env:PILOT_D01_STRIDE4_SOURCE = Join-Path $Repo 'headpose_benchmark'
$env:PILOT_D01_ONNX_MODEL = Join-Path $dataRoot 'outputs/d01_headpose_method_compare/onnx_cpu_13_20261108T161714/sixdrepnet360.onnx'
$env:PILOT_D01_AUDIO_MODEL = Join-Path $dataRoot 'calisma/models/d01_faster_whisper_small'
$env:PILOT_D01_AUDIO_DEVICE = 'cuda'
$env:PILOT_D01_FAST_ENGINE = 'cascade_stride4_onnx'
$env:PILOT_D01_REQUIRE_CUDA = 'true'
$env:PILOT_D01_TIMEOUT_MS = '900000'
$env:D01_WORKER_ONCE = 'false'
$secret = Read-Host 'Ayrı worker anahtarı' -AsSecureString
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try {
    $env:PILOT_D01_WORKER_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    & node (Join-Path $Repo 'backend/d01_worker.js')
    if ($LASTEXITCODE -ne 0) { throw 'Worker kapandı; yerel logu kontrol edin.' }
} finally {
    $env:PILOT_D01_WORKER_KEY = $null
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
}
