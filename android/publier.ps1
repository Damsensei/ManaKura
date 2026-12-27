<#
  Compile l'APK signé et le dépose dans app/apk, d'où l'image Docker et la version GitHub le reprennent.
  Avant : augmenter versionCode et versionName dans android/app/build.gradle.kts.
  Usage : pwsh android/publier.ps1   (JAVA_HOME et ANDROID_HOME facultatifs, voir android/README.md)
#>
$ErrorActionPreference = "Stop"
if (-not $env:JAVA_HOME) { $env:JAVA_HOME = "$HOME\dev\jdk17" }
if (-not $env:ANDROID_HOME) { $env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk" }
if (-not $env:MANGATRACK_PYTHON -and (Get-Command uv -ErrorAction SilentlyContinue)) {
    $found = uv python find 3.13 2>$null  # sinon Chaquopy cherche « py -3.13 »
    if ($found) { $env:MANGATRACK_PYTHON = $found }
}

Push-Location $PSScriptRoot
try {
    & .\gradlew.bat --console=plain -q assembleRelease
    if ($LASTEXITCODE) { throw "Compilation échouée." }
    $out = "app\build\outputs\apk\release"
    if (-not (Test-Path "$out\app-release.apk")) { throw "APK non signé : clé introuvable (voir android/README.md)." }
    $built = (Get-Content "$out\output-metadata.json" -Raw | ConvertFrom-Json).elements[0]

    $target = "..\app\apk"
    New-Item -ItemType Directory -Force $target | Out-Null
    $previous = if (Test-Path "$target\MangaTrack.json") { Get-Content "$target\MangaTrack.json" -Raw | ConvertFrom-Json }
    $sha = (Get-FileHash "$out\app-release.apk" -Algorithm SHA256).Hash.ToLower()
    if ($previous -and $previous.sha256 -ne $sha -and $built.versionCode -le $previous.code) {
        throw "versionCode $($built.versionCode) déjà publié : l'augmenter dans app/build.gradle.kts."
    }
    Copy-Item "$out\app-release.apk" "$target\MangaTrack.apk" -Force
    # Même lecture que dans app/build.gradle.kts : version des données attendue par cet APK.
    $list = ((Get-Content "..\app\migrations.py" -Raw) -split "\nMIGRATIONS = \[", 2)[1] -split "LATEST", 2 | Select-Object -First 1
    $schema = ([regex]::Matches($list, "\((\d+), _v") | ForEach-Object { [int]$_.Groups[1].Value } | Measure-Object -Maximum).Maximum
    [ordered]@{ version = $built.versionName; code = $built.versionCode; schema = [int]$schema; sha256 = $sha } |
        ConvertTo-Json | Set-Content "$target\MangaTrack.json" -Encoding utf8NoBOM
    Write-Host "app/apk/MangaTrack.apk : version $($built.versionName) ($($built.versionCode)), SHA-256 $sha"
} finally { Pop-Location }
