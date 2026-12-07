param([string]$DeviceId, [string]$EmulatorId, [switch]$D01Gpu)
$ErrorActionPreference = 'Stop'
if ($D01Gpu) {
    $key = Read-Host 'Yerel D01 oturum anahtari (uygulamadaki pilot anahtarina da girin)'
    @{accessKey=$key} | ConvertTo-Json -Compress | node (Join-Path $PSScriptRoot 'backend/start_d01_pilot_local.js') --mobile $(if ($DeviceId) { $DeviceId } else { 'emulator-5554' })
    exit $LASTEXITCODE
}
$flutterCommand = (Get-Command flutter -ErrorAction Stop).Source
# The retired remote server is no longer the development target. Start only
# the local video/scenario backend; no inference job is submitted at startup.
$videoApiPort = 18088
$videoApiReady = $false
try {
    $videoApiReady = (Invoke-RestMethod -Uri "http://127.0.0.1:$videoApiPort/health" -TimeoutSec 2).status -eq 'online'
} catch { }
if (-not $videoApiReady) {
    $videoNode = (Get-Command node -ErrorAction Stop).Source
    $videoBackendDir = Join-Path $PSScriptRoot 'backend'
    $videoLogDir = Join-Path $PSScriptRoot 'outputs/video_local_api'
    New-Item -ItemType Directory -Path $videoLogDir -Force | Out-Null
    $videoProcess = Start-Process -FilePath $videoNode -ArgumentList @('start_video_api.js') -WorkingDirectory $videoBackendDir `
        -WindowStyle Hidden -RedirectStandardOutput (Join-Path $videoLogDir 'stdout.log') `
        -RedirectStandardError (Join-Path $videoLogDir 'stderr.log') -PassThru
    $videoStartupDeadline = (Get-Date).AddSeconds(15)
    do {
        Start-Sleep -Milliseconds 250
        try { $videoApiReady = (Invoke-RestMethod -Uri "http://127.0.0.1:$videoApiPort/health" -TimeoutSec 1).status -eq 'online' } catch { }
    } until ($videoApiReady -or $videoProcess.HasExited -or (Get-Date) -gt $videoStartupDeadline)
    if (-not $videoApiReady) { throw 'Yerel backend baslatilamadi. outputs/video_local_api kayitlarini kontrol edin.' }
}
Push-Location (Join-Path $PSScriptRoot 'mobile_skeleton')
try {
    if (-not $DeviceId) {
        $devices = @((& $flutterCommand devices --machine | Out-String | ConvertFrom-Json) |
            Where-Object { $_.targetPlatform -like 'android*' })
        if ($LASTEXITCODE -ne 0) { throw 'Flutter cihaz listesi alinamadi.' }
        if ($devices.Count -eq 0) {
            $emulators = @(& $flutterCommand emulators | ForEach-Object {
                if ($_ -match '^\s*([A-Za-z0-9_.-]+)\s+.+\bandroid\s*$') {
                    [PSCustomObject]@{ id = $Matches[1] }
                }
            })
            $chosen = if ($EmulatorId) {
                $emulators | Where-Object { $_.id -eq $EmulatorId } | Select-Object -First 1
            } else { $emulators | Sort-Object id | Select-Object -First 1 }
            if (-not $chosen) { throw 'Android cihazi veya kayitli emulator bulunamadi.' }
            & $flutterCommand emulators --launch $chosen.id
            if ($LASTEXITCODE -ne 0) { throw 'Emulator baslatilamadi.' }
            $deadline = (Get-Date).AddMinutes(2)
            do {
                Start-Sleep -Seconds 2
                $devices = @((& $flutterCommand devices --machine | Out-String | ConvertFrom-Json) |
                    Where-Object { $_.targetPlatform -like 'android*' })
            } until ($devices.Count -gt 0 -or (Get-Date) -gt $deadline)
        }
        if ($devices.Count -ne 1) {
            throw ('Tek Android cihazi secilemedi. -DeviceId ile secin: ' + (($devices | ForEach-Object { $_.id }) -join ', '))
        }
        $DeviceId = $devices[0].id
    }
    Write-Host ('Uygulama baslatiliyor: ' + $DeviceId)
    $videoMobileUrl = "http://127.0.0.1:$videoApiPort"
    $videoSelectedDevice = @(& $flutterCommand devices --machine | Out-String | ConvertFrom-Json) |
        Where-Object { $_.id -eq $DeviceId } | Select-Object -First 1
    if ($videoSelectedDevice.targetPlatform -like 'android*' -and $DeviceId -match '^emulator-') {
        $videoMobileUrl = "http://10.0.2.2:$videoApiPort"
    } elseif ($videoSelectedDevice.targetPlatform -like 'android*') {
        $videoAdb = Join-Path $env:LOCALAPPDATA 'Android/sdk/platform-tools/adb.exe'
        if (-not (Test-Path -LiteralPath $videoAdb)) { throw 'Yerel fiziksel cihaz baglantisi icin adb bulunamadi.' }
        & $videoAdb -s $DeviceId reverse "tcp:$videoApiPort" "tcp:$videoApiPort"
        if ($LASTEXITCODE -ne 0) { throw 'USB yerel backend yonlendirmesi kurulamadi.' }
        $videoMobileUrl = "http://127.0.0.1:$videoApiPort"
    }
    Write-Host 'Akis: Simulasyon ve Egitim > Kayitli videolarla D01 senaryosu > Senaryoyu oynat'
    & $flutterCommand run -d $DeviceId --target lib/main.dart "--dart-define=SCENARIO_SERVER_URL=$videoMobileUrl"
    if ($LASTEXITCODE -ne 0) { throw 'Uygulama baslatilamadi; Flutter ciktisini kontrol edin.' }
} finally { Pop-Location }
