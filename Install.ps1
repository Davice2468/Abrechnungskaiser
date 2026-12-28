param([string]$Archive, [int]$WaitPid = 0, [switch]$Launch)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'Programs\Abrechnungskaiser'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$stage = Join-Path $root ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $stage | Out-Null
if ($Archive) {
    Expand-Archive -LiteralPath $Archive -DestinationPath $stage
} else {
    Get-ChildItem -LiteralPath $PSScriptRoot -Force | Copy-Item -Destination $stage -Recurse
}
$exe = Join-Path $stage 'Abrechnungskaiser.exe'
if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Programmdatei fehlt.' }
if ($WaitPid) { Wait-Process -Id $WaitPid -Timeout 90 -ErrorAction SilentlyContinue }
$programs = [Environment]::GetFolderPath('Programs')
$link = Join-Path $programs 'Abrechnungskaiser.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = $stage
$shortcut.IconLocation = "$exe,0"
$shortcut.Save()
if ($Launch) { Start-Process -FilePath $exe -WorkingDirectory $stage }
