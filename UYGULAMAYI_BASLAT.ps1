param([string]$DeviceId, [string]$EmulatorId, [switch]$D01Gpu)
$ErrorActionPreference = 'Stop'
if ($D01Gpu) {
    $key = Read-Host 'Yerel D01 oturum anahtari (uygulamadaki pilot anahtarina da girin)'
    @{accessKey=$key} | ConvertTo-Json -Compress | node (Join-Path $PSScriptRoot 'backend/start_d01_pilot_local.js') --mobile $(if ($DeviceId) { $DeviceId } else { 'emulator-5554' })
    exit $LASTEXITCODE
}
$flutterCommand = (Get-Command flutter -ErrorAction Stop).Source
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
    Write-Host 'Akis: Simulasyon ve Egitim > Kayitli videolarla D01 senaryosu > Senaryoyu oynat'
    & $flutterCommand run -d $DeviceId --target lib/main.dart
    if ($LASTEXITCODE -ne 0) { throw 'Uygulama baslatilamadi; Flutter ciktisini kontrol edin.' }
} finally { Pop-Location }
