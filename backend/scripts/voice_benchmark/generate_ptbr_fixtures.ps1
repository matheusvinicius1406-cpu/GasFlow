# Gera fixtures de audio sintetico em pt-BR usando a voz SAPI instalada no Windows.
# Uso (Windows): powershell -ExecutionPolicy Bypass -File generate_ptbr_fixtures.ps1
# Os arquivos gerados sao 100% sinteticos (nenhum audio de cliente).
param(
    [string]$OutDir = (Join-Path $PSScriptRoot "..\..\tests\fixtures\audio\pt_br"),
    [string]$VoiceName = "Microsoft Maria Desktop"
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$phrasesPath = Join-Path $PSScriptRoot "fixtures_phrases.json"
$phrases = [System.IO.File]::ReadAllText($phrasesPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json

$fixtureDir = [System.IO.Path]::GetFullPath($OutDir)
New-Item -ItemType Directory -Force -Path $fixtureDir | Out-Null
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SelectVoice($VoiceName)
$synth.Rate = 0

$manifest = @()
foreach ($p in $phrases) {
    $path = Join-Path $fixtureDir ($p.id + ".wav")
    $synth.SetOutputToWaveFile($path, $fmt)
    $synth.Speak($p.text)
    $synth.SetOutputToNull()
    $manifest += [pscustomobject]@{ id = $p.id; file = ($p.id + ".wav"); text = $p.text; voice = $VoiceName; synthetic = $true }
}
$synth.Dispose()
$manifestPath = Join-Path $fixtureDir "manifest.json"
[System.IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json -Depth 3), (New-Object System.Text.UTF8Encoding($false)))
Write-Output ("Generated {0} fixtures in {1}" -f $manifest.Count, $fixtureDir)
