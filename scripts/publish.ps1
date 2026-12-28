[CmdletBinding()]
param(
    [switch]$Installer,
    [string]$Iscc = 'ISCC.exe'
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if ($Installer) {
    $compiler = (Get-Command -Name $Iscc -CommandType Application -ErrorAction Stop).Source
}

$root = Split-Path -Parent $PSScriptRoot
$id = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fffffff')
$output = Join-Path $root "artifacts\$id"
$build = Join-Path $root "artifacts\build\$id"
$payload = Join-Path $output 'win-x64'
$source = Join-Path $root 'installer'

# A new directory prevents stale binaries or local data from entering the installer.
New-Item -ItemType Directory -Path $output | Out-Null
Push-Location -LiteralPath $root
try {
    dotnet publish src/VietsubStudio.App/VietsubStudio.App.csproj -c Release -r win-x64 --self-contained true --artifacts-path $build -o $payload -p:DebugType=None
    if ($LASTEXITCODE -ne 0) { throw 'dotnet publish failed.' }
    foreach ($required in 'VietsubStudio.exe', 'VietsubStudio.dll', 'coreclr.dll', 'PresentationFramework.dll') {
        if (-not (Test-Path -LiteralPath (Join-Path $payload $required) -PathType Leaf)) {
            throw "Missing published file: $required"
        }
    }
    foreach ($item in Get-ChildItem -LiteralPath $payload -Recurse -Force -File) {
        if ($item.Extension -ne '.dll' -and $item.Name -notin @(
            'VietsubStudio.exe', 'VietsubStudio.deps.json', 'VietsubStudio.runtimeconfig.json', 'createdump.exe'
        )) {
            throw "Review unexpected file before packaging: $($item.Name)"
        }
    }

    # Copy the notices from the exact runtime packs selected for this publish.
    $assets = Get-Content -LiteralPath (Join-Path $build 'obj\VietsubStudio.App\project.assets.json') -Raw | ConvertFrom-Json
    $packs = $assets.project.frameworks.PSObject.Properties.Value.downloadDependencies
    foreach ($name in 'Microsoft.NETCore.App.Runtime.win-x64', 'Microsoft.WindowsDesktop.App.Runtime.win-x64') {
        $pack = $packs | Where-Object { $_.name -eq $name }
        $version = $pack.version.TrimStart('[').Split(',')[0]
        $directory = $assets.packageFolders.PSObject.Properties.Name |
            ForEach-Object { Join-Path $_ "$name\$version" } |
            Where-Object { Test-Path -LiteralPath $_ -PathType Container } | Select-Object -First 1
        if (-not $directory) { throw "Missing runtime pack: $name" }
        $license = Join-Path $payload "licenses\$name"
        New-Item -ItemType Directory -Path $license | Out-Null
        $docs = Get-ChildItem -LiteralPath $directory -File | Where-Object {
            $_.Name -in 'LICENSE', 'LICENSE.TXT', 'THIRD-PARTY-NOTICES.TXT'
        }
        if (-not $docs) { throw "Missing notices for $name" }
        $docs | Copy-Item -Destination $license
    }
    Copy-Item -LiteralPath (Join-Path $source 'NOTICE.md') -Destination $payload
    Copy-Item -LiteralPath (Join-Path $source 'Apache-2.0.txt') -Destination (Join-Path $payload 'licenses')
    Write-Output "App: $payload\VietsubStudio.exe"

    if ($Installer) {
        & $compiler -q "-o$output" "-dPayload=$payload" (Join-Path $source 'VietsubStudio.iss')
        if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed.' }
        Get-FileHash -LiteralPath (Join-Path $output 'VietsubStudio-Setup-win-x64.exe') -Algorithm SHA256
    }
}
finally { Pop-Location }
