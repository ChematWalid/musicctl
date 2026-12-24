<#
.SYNOPSIS
Goes the way of a new user: installs an older version, follows the guide to a playing song, installs the new version
while the window is open, and uninstalls.
.DESCRIPTION
Only for a machine that has no musicctl and no library: CI. mpv and ffmpeg have to be on the PATH.
.EXAMPLE
try.ps1 -Older build/older/setup.exe -Setup dist/musicctl-VERSION-windows-setup.exe
#>
param([Parameter(Mandatory)] [string]$Older, [Parameter(Mandatory)] [string]$Setup)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. $PSScriptRoot/window.ps1
$app = "$env:LOCALAPPDATA\Programs\musicctl"
$menu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\musicctl.lnk"
$music = [Environment]::GetFolderPath("MyMusic")
$library = "$music\musicctl"

function Invoke-Setup([string]$Program, [string]$Log) {
    $run = Start-Process $Program -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$PWD\$Log`"" -PassThru -Wait
    if ($run.ExitCode) { Get-Content $Log; throw "$Program ended with $($run.ExitCode)" }
}
function Get-UserPath { @([Environment]::GetEnvironmentVariable("Path", "User") -split ";" | Where-Object { $_ }) }
function Get-Own { @(Get-Process musicctl, musicctl-gui -ErrorAction SilentlyContinue) }
function Assert([bool]$Holds, [string]$What) {
    if (-not $Holds) { Save-Picture "failed"; throw "Not so: $What" }
    "ok: $What"
}
function Get-Version { (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" | Where-Object { $_.PSObject.Properties["DisplayName"] -and $_.DisplayName -like "musicctl*" }).DisplayVersion }

function Set-PlayerWithoutSound {
    [void](New-Item -ItemType Directory -Force "$env:APPDATA\mpv")
    Set-Content "$env:APPDATA\mpv\mpv.conf" "ao=null"
}

function Add-OldSongs([string[]]$Titles) {
    [void](New-Item -ItemType Directory -Force "$music\Old songs")
    foreach ($title in $Titles) {
        ffmpeg -v error -f lavfi -i "sine=duration=120" -metadata "title=$title" -metadata "artist=Mira Vale" "$music\Old songs\$title.mp3"
    }
}

Add-Type -ReferencedAssemblies UIAutomationClient, UIAutomationTypes -TypeDefinition @"
public class Gone { public object GetCurrentPropertyValue(object of) { throw new System.Windows.Automation.ElementNotAvailableException(); } }
public class Broken { public object GetCurrentPropertyValue(object of) { throw new System.InvalidOperationException("another reason"); } }
"@
Assert ($null -eq (Get-Place (New-Object Gone) "x")) "TRY what vanished has no place"
$told = ""
try { Get-Place (New-Object Broken) "x" } catch { $told = "$_" }
Assert ($told -like "*another reason*") "TRY another error is shown: $told"
Assert (-not (Test-Path $library) -and -not (Test-Path "$env:APPDATA\musicctl")) "nobody has used musicctl here"
$before = Get-UserPath

Set-PlayerWithoutSound
Add-OldSongs "Lanterns", "Seven Windows", "Zo$([char]0xEB)"

Invoke-Setup $Older "install-older.log"
Assert (Test-Path $menu) "it is in the Start menu"
Assert (@(Get-UserPath)[-1] -eq $app) "the command is on the PATH"
$env:PATH = "$((Get-UserPath) -join ';');$env:PATH"
Assert ((Get-Command musicctl).Source -eq "$app\musicctl.exe") "the command is found"
Assert ((Get-Version) -eq "0.0.1") "Windows lists the older version"

Open-Window "$app\musicctl-gui.exe"
Wait-Shown "Welcome to musicctl"
Save-Picture "1-welcome"
Invoke-Click "Set up"
Invoke-Click "Use this folder"
Wait-Shown "Your songs are in"
Save-Picture "2-folder"
Invoke-Click "Next"
Invoke-Click "Take the songs in"
Invoke-Click "Add 3 songs"
Wait-Shown "3 songs added."
Save-Picture "3-songs"
Invoke-Click "Next"
Wait-Shown "mpv: found"
Wait-Shown "spotdl: missing"
Save-Picture "4-programs"
Invoke-Click "Next"
Wait-Shown "Your playlists"
Invoke-Click "Next"
Invoke-Click "Count what you play, all the time?"
Save-Picture "5-choices"
Invoke-Click "Next"
Wait-Shown "On: Count"
Invoke-Click "Play something"
Wait-Shown "Pause"
Save-Picture "6-playing"
$status = (musicctl --json player | ConvertFrom-Json).data
Assert ($status.state -eq "playing" -and $status.artist -eq "Mira Vale") "a song plays"
$config = Get-Content -Raw "$env:APPDATA\musicctl\config.toml"

Invoke-Setup $Setup "install.log"
Assert $window.HasExited "the window was closed for the new version"
Assert ((Get-Version) -ne "0.0.1") "Windows lists the new version"
Assert (-not (Test-Path "$app\_internal\of-the-older-version.txt")) "nothing of the older version is left"
Assert (@(Get-UserPath | Where-Object { $_ -eq $app }).Count -eq 1) "the command is on the PATH once"
Assert ((Get-Content -Raw "$env:APPDATA\musicctl\config.toml") -eq $config) "the settings are the same"
Open-Window "$app\musicctl-gui.exe"
Wait-Shown "Pause"
Save-Picture "7-new-version"
musicctl player stop
Assert ([bool](Get-ScheduledTask "musicctl*")) "the task that counts is there"

Invoke-Setup "$app\unins000.exe" "uninstall.log"
[void](Wait-For "the end of the program" { -not (Test-Path $app) })
Assert $window.HasExited "the window was closed"
Assert (@(Get-Own).Count -eq 0) "nothing of it runs"
Assert (-not (Get-ScheduledTask "musicctl*" -ErrorAction SilentlyContinue)) "no task is left"
Assert (-not (Test-Path $menu)) "the Start menu entry is gone"
Assert (((Get-UserPath) -join ";") -eq ($before -join ";")) "the PATH is as before"
Assert (@(Get-ChildItem "$library\Tracks\*.mp3").Count -eq 3) "the music is still there"
Assert ((Get-Content -Raw "$env:APPDATA\musicctl\config.toml") -eq $config) "the settings are still there"
Assert (Test-Path "$env:LOCALAPPDATA\musicctl\last_played.json") "what musicctl remembers is still there"
