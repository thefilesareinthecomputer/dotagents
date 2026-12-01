# install.ps1 - install nuke on Windows as a standalone command: a real copy in
# %LOCALAPPDATA%\nuke, never a link into this repo. Not yet run on Windows.
#
#   powershell -ExecutionPolicy Bypass -File install.ps1              install
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Check       exit 1 on drift from this folder
#   powershell -ExecutionPolicy Bypass -File install.ps1 -AddToPath   also add the folder to the user PATH
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall   remove the folder
#
# Files are staged, checked against their source checksums, then renamed into place, so a
# failed install leaves the previous copy working. It never asks for administrator rights.

param([switch]$Check, [switch]$Uninstall, [switch]$AddToPath, [switch]$DryRun, [string]$Dest)

$ErrorActionPreference = 'Stop'
$Src = $PSScriptRoot
$Files = 'nuke.cmd', 'nuke.ps1', 'nuke.py', 'catalog.json', 'fallback.tsv'
if (-not $Dest) { $Dest = Join-Path $env:LOCALAPPDATA 'nuke' }
$Version = ((Get-Content -LiteralPath (Join-Path $Src 'nuke.ps1')) -match "^\`$Version = '" | Select-Object -First 1) -replace ".*'(.*)'.*", '$1'

function Get-Manifest([string]$dir) {
    $lines = @("version $Version")
    foreach ($f in $Files) { $lines += "$((Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $dir $f)).Hash.ToLower())  $f" }
    return ($lines -join "`n") + "`n"
}

foreach ($f in $Files) { if (-not (Test-Path -LiteralPath (Join-Path $Src $f))) { Write-Error "missing $f in $Src"; exit 1 } }

function Remove-Folder([string]$path) {
    # a link is removed as a link; Windows PowerShell 5.1 would otherwise delete what it points at
    $item = Get-Item -LiteralPath $path -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { [IO.Directory]::Delete($path); return }
    Remove-Item -LiteralPath $path -Recurse -Force
}

function Test-NukeFolder([string]$path) {
    $m = Join-Path $path 'MANIFEST'
    return (Test-Path -LiteralPath $m) -and ((Get-Content -LiteralPath $m -TotalCount 1) -like 'version *')
}

if ($Check) {
    $m = Join-Path $Dest 'MANIFEST'
    if (-not (Test-Path -LiteralPath $m)) { [Console]::Error.WriteLine("install.ps1: nuke is not installed in $Dest"); exit 1 }
    $have = [IO.File]::ReadAllText($m)
    if ($have -ne (Get-Manifest $Src) -or $have -ne (Get-Manifest $Dest)) {
        [Console]::Error.WriteLine("install.ps1: $Dest differs from $Src; run install.ps1 to update"); exit 1
    }
    "install.ps1: $Dest holds nuke $Version, matching $Src"; exit 0
}
if ($Uninstall) {
    if (Test-Path -LiteralPath $Dest) {
        if (-not (Test-NukeFolder $Dest)) { [Console]::Error.WriteLine("install.ps1: $Dest has no nuke MANIFEST; left alone"); exit 1 }
        Remove-Folder $Dest
    }
    "install.ps1: removed $Dest (a PATH entry, if added, stays until you remove it)"; exit 0
}
if ((Test-Path -LiteralPath $Dest) -and -not (Test-NukeFolder $Dest)) {
    [Console]::Error.WriteLine("install.ps1: $Dest exists and is not a nuke install; choose another -Dest"); exit 1
}
if ($DryRun) { "install.ps1: would write $Dest ($($Files -join ', '), MANIFEST), nuke $Version"; exit 0 }

$stage = "$Dest.new.$PID"; $old = "$Dest.old.$PID"
try {
    if (Test-Path -LiteralPath $stage) { Remove-Folder $stage }
    New-Item -ItemType Directory -Path $stage | Out-Null
    foreach ($f in $Files) { Copy-Item -LiteralPath (Join-Path $Src $f) -Destination (Join-Path $stage $f) }
    $manifest = Get-Manifest $stage
    if ($manifest -ne (Get-Manifest $Src)) { throw 'the staged copy does not match its source; nothing was changed' }
    [IO.File]::WriteAllText((Join-Path $stage 'MANIFEST'), $manifest)
    if (Test-Path -LiteralPath $Dest) { Rename-Item -LiteralPath $Dest -NewName (Split-Path $old -Leaf) }
    try { Rename-Item -LiteralPath $stage -NewName (Split-Path $Dest -Leaf) }
    catch { if (Test-Path -LiteralPath $old) { Rename-Item -LiteralPath $old -NewName (Split-Path $Dest -Leaf) }; throw }
    if (Test-Path -LiteralPath $old) { Remove-Folder $old }
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Folder $stage }
}
"install.ps1: installed nuke $Version in $Dest"
if ($AddToPath) {
    # read and write the raw registry value, so %VAR% entries stay unexpanded
    $key = Get-Item -LiteralPath 'HKCU:\Environment'
    $user = [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
    if (($user -split ';') -notcontains $Dest) {
        $new = (($user.TrimEnd(';') + ";$Dest").TrimStart(';'))
        Set-ItemProperty -LiteralPath 'HKCU:\Environment' -Name 'Path' -Value $new -Type ExpandString
        "install.ps1: added $Dest to the user PATH; terminals started after you sign out and back in will find nuke"
    }
} else {
    "install.ps1: run $(Join-Path $Dest 'nuke.cmd'), or re-run with -AddToPath to type just nuke"
}
