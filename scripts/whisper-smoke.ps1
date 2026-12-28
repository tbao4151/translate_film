param(
    [string] $ModelPath = (Join-Path $env:LOCALAPPDATA "VietsubStudio\models\ggml-base.bin")
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
if (-not (Test-Path -LiteralPath $ModelPath -PathType Leaf)) {
    throw "Model missing. Run scripts/whisper-models.ps1 first."
}

# AISHELL-1, SLR33, Apache-2.0 (https://www.openslr.org/33/).
# Use only the first three verified examples from this public Mandarin test split.
$digests = @(
    "46DBC998C9D1D48111267C40741DD3200F2E5BCF4075F8C4C97F4451160DCE50",
    "5760C7ACE0923A499F605D373011C7AAF658E304A0999A493C63669C756384E1",
    "2C566703C6B1B075568CAC56810846A48BB127C740D7A36DE66084816035DD42"
)
$folder = Join-Path ([IO.Path]::GetTempPath()) "vietsub-aishell-$([guid]::NewGuid())"
[IO.Directory]::CreateDirectory($folder) | Out-Null
$video = Join-Path $folder "test-aishell.mp4"
$files = @()
try {
    $source = "https://datasets-server.huggingface.co/rows?dataset=AudioLLMs%2Faishell_1_zh_test&config=default&split=test&offset=0&length=3"
    $data = Invoke-RestMethod -Uri $source
    for ($i = 0; $i -lt 3; $i++) {
        $uri = [Uri]$data.rows[$i].row.context[0].src
        if ($uri.Scheme -ne 'https' -or $uri.Host -ne 'datasets-server.huggingface.co') {
            throw "Unexpected dataset source."
        }
        $files += Join-Path $folder "$i.wav"
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $uri -OutFile $files[$i]
        } catch {
            throw "Unable to retrieve AISHELL sample $i."
        }
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $files[$i]).Hash -ne $digests[$i]) {
            throw "Unexpected SHA256 for AISHELL sample $i."
        }
    }
    ffmpeg -v error -nostdin -n -f lavfi -i "color=c=#214567:size=640x360:r=24:d=13" `
        -i $files[0] -i $files[1] -i $files[2] -filter_complex "[1:a][2:a][3:a]concat=n=3:v=0:a=1[a]" `
        -map 0:v -map "[a]" -c:v libx264 -c:a aac -metadata:s:a:0 language=zho $video
    if ($LASTEXITCODE -ne 0) { throw "Unable to create Mandarin test clip." }
} finally {
    foreach ($file in $files) {
        if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
    }
}
$env:VSS_WHISPER_VIDEO = $video
$env:VSS_WHISPER_MODEL = (Resolve-Path -LiteralPath $ModelPath).Path
Write-Host "Prepared $video. Run dotnet test in this PowerShell session."
