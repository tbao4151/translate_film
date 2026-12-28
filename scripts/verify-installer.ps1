[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if ($env:GITHUB_ACTIONS -ne 'true' -or $env:VSS_RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:RUNNER_OS -ne 'Windows' -or $env:GITHUB_EVENT_NAME -notin 'push', 'workflow_dispatch') {
    throw 'Installer verification requires a disposable GitHub-hosted Windows runner.'
}

$install = Join-Path $env:LOCALAPPDATA 'Programs\Vietsub Studio'
$projects = Join-Path $env:LOCALAPPDATA 'VietsubStudio\projects-net'
$credentials = Join-Path $env:LOCALAPPDATA 'VietsubStudio\credentials'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Vietsub Studio.lnk'
$registration = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{3CDE737D-5114-4FA9-A31F-705A92D2E4E1}_is1'
foreach ($item in $install, $projects, $credentials, $shortcut, $registration) {
    if (Test-Path -LiteralPath $item) { throw 'A clean installation profile is required.' }
}

function Find-InnoCompiler {
    foreach ($version in 7, 6) {
        foreach ($base in $env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs") {
            $file = Join-Path $base "Inno Setup $version\ISCC.exe"
            if (Test-Path -LiteralPath $file -PathType Leaf) { return Get-Item -LiteralPath $file }
        }
    }
}

$compiler = Find-InnoCompiler
if (!$compiler) {
    choco install innosetup -y --no-progress
    if ($LASTEXITCODE) { throw 'Inno Setup installation failed.' }
    $compiler = Find-InnoCompiler
    if (!$compiler) { throw 'Inno Setup compiler is missing.' }
}
Write-Host "Compiler version $($compiler.VersionInfo.FileVersion)"
# publish.ps1 returns the SHA-256 record of the freshly built installer last.
$build = & (Join-Path $PSScriptRoot 'publish.ps1') -Installer -Iscc $compiler.FullName
$setup = $build[-1]
if ($setup.Algorithm -ne 'SHA256' -or (Get-FileHash -LiteralPath $setup.Path).Hash -ne $setup.Hash) {
    throw 'Unexpected installer output.'
}
Write-Host "Installer SHA-256 $($setup.Hash)"

function Invoke-SilentSetup([string]$File) {
    $options = '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
    $process = Start-Process -FilePath $File -ArgumentList $options -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw "Setup failed with exit code $($process.ExitCode)." }
}

Invoke-SilentSetup $setup.Path
$exe = Join-Path $install 'VietsubStudio.exe'
$uninstall = Join-Path $install 'unins000.exe'
foreach ($item in $exe, $uninstall, $shortcut, $registration) {
    if (!(Test-Path -LiteralPath $item)) { throw "Missing installation entry $item" }
}
$app = Start-Process -FilePath $exe -WorkingDirectory $install -WindowStyle Hidden -PassThru
$timer = [Diagnostics.Stopwatch]::StartNew()
do {
    Start-Sleep -Milliseconds 250
    $app.Refresh()
    if ($app.HasExited) { throw "Installed app exited during launch with code $($app.ExitCode)." }
    if ($timer.Elapsed.TotalSeconds -gt 30) { throw 'Installed app failed to show its main window.' }
} until ($timer.Elapsed.TotalSeconds -ge 2 -and $app.MainWindowTitle -eq 'Vietsub Studio' -and $app.Responding)
if (!$app.CloseMainWindow() -or !$app.WaitForExit(15000) -or $app.ExitCode -ne 0) {
    throw 'Installed app did not close normally.'
}

$marker = Join-Path $projects 'synthetic\marker.txt'
$expected = [guid]::NewGuid().ToString()
New-Item -ItemType Directory -Path (Split-Path -Parent $marker) | Out-Null
Set-Content -LiteralPath $marker -Value $expected -NoNewline
Invoke-SilentSetup $uninstall
foreach ($item in $exe, $shortcut, $registration) {
    if (Test-Path -LiteralPath $item) { throw "Installation entry still present $item" }
}
if ((Get-Content -LiteralPath $marker -Raw) -ne $expected) { throw 'Uninstall changed project data.' }
Write-Host 'Install, WPF launch, clean exit, uninstall and project marker preservation passed.'
