param([string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$sourceRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $sourceRoot 'outputs/D01-20261122-R3' }
$outputRoot = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null
Push-Location (Join-Path $sourceRoot 'mobile_skeleton')
try {
    $ErrorActionPreference = 'Continue' # Windows PowerShell treats Java stderr warnings as error records.
    & flutter pub get --offline
    $pubExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($pubExit -ne 0) { throw 'Offline pub get failed.' }
    # Flutter currently retains this dev-only plugin in the ignored generated
    # Android registrant, although release excludes the plugin dependency.
    # Do not change the source/dependency configuration or another plugin.
    $registrant = Join-Path (Get-Location) 'android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java'
    if (Test-Path -LiteralPath $registrant) {
        $before = [IO.File]::ReadAllText($registrant)
        $pattern = '(?m)^    try \{\r?\n      flutterEngine\.getPlugins\(\)\.add\(new dev\.flutter\.plugins\.integration_test\.IntegrationTestPlugin\(\)\);\r?\n    \} catch \(Exception e\) \{\r?\n      Log\.e\(TAG, "Error registering plugin integration_test, dev\.flutter\.plugins\.integration_test\.IntegrationTestPlugin", e\);\r?\n    \}\r?\n'
        $after = [regex]::Replace($before, $pattern, '')
        if ($after -ne $before) {
            [IO.File]::WriteAllText((Join-Path $outputRoot 'generated_registrant_before_release.java'), $before)
            [IO.File]::WriteAllText($registrant, $after, (New-Object Text.UTF8Encoding($false)))
        }
        if ($after.Contains('dev.flutter.plugins.integration_test')) { throw 'Unexpected generated integration-test registration; inspect before release.' }
    }
    $ErrorActionPreference = 'Continue'
    & flutter build apk --release --no-pub --build-name=1.0.1-D01-20261122-R3 --build-number=4 --dart-define=SCENARIO_SERVER_URL=http://31.77.69.171 --dart-define=D01_PILOT_SERVER_URL=https://31.77.69.171:18486
    $buildExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($buildExit -ne 0) { throw 'R3 release build failed.' }
    Copy-Item -LiteralPath 'build/app/outputs/flutter-apk/app-release.apk' -Destination (Join-Path $outputRoot 'APK-D01-20261122-R3.apk')
    git rev-parse HEAD | Set-Content -LiteralPath (Join-Path $outputRoot 'APK_SOURCE_COMMIT.txt') -Encoding ascii
} finally { Pop-Location }
