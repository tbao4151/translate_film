param(
    [ValidateSet("base","small")]
    [string] $Size = "base",
    [string] $Destination = (Join-Path $env:LOCALAPPDATA "VietsubStudio\models")
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$hashes = @{
    base = "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe"
    small = "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"
}

function Install-VerifiedWhisperModel([string] $Repository, [string] $File, [string] $Expected) {
    $path = Join-Path $Destination $File
    if (Test-Path -LiteralPath $path) {
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash -ne $Expected) {
            throw "Existing file has an unexpected SHA256. Select another destination: $path"
        }
    } else {
        $partial = "$path.$([guid]::NewGuid()).part"
        try {
            Write-Host "Downloading $File from $Repository on Hugging Face..."
            Invoke-WebRequest -UseBasicParsing -Uri "https://huggingface.co/$Repository/resolve/main/$File" -OutFile $partial
            if ((Get-FileHash -Algorithm SHA256 -LiteralPath $partial).Hash -ne $Expected) {
                throw "Unexpected SHA256 for $File"
            }
            [System.IO.File]::Move($partial, $path)
        } finally {
            if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial }
        }
    }
    Write-Host "Verified $path"
}

$Destination = [System.IO.Path]::GetFullPath($Destination)
[System.IO.Directory]::CreateDirectory($Destination) | Out-Null
Install-VerifiedWhisperModel "ggerganov/whisper.cpp" "ggml-$Size.bin" $hashes[$Size]
Install-VerifiedWhisperModel "ggml-org/whisper-vad" "ggml-silero-v6.2.0.bin" "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987"
