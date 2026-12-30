<#
.SYNOPSIS
The last release that was called musicctl updates itself to Tarab, while its GUI is open: the settings, the playlists and
the task stay, one GUI is open afterwards, and both names start the new version. Then it is uninstalled.
.DESCRIPTION
Only for a machine that has no Tarab and no library: CI.
.EXAMPLE
try-former.ps1 -Released build/released/setup.exe -Next next/tarab-99.0.0-windows-setup.exe
#>
param(
    [Parameter(Mandatory)] [string]$Released,
    [Parameter(Mandatory)] [string]$Next
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. $PSScriptRoot/window.ps1
. $PSScriptRoot/try-update.ps1
$env:MUSICCTL_RELEASES = $env:TARAB_RELEASES
$app = "$env:LOCALAPPDATA\Programs\musicctl"
$menus = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"
$settings = "$env:APPDATA\musicctl\config.toml"
$options = "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"

function Assert([bool]$Holds, [string]$What) {
    if (-not $Holds) { Save-Picture "failed"; throw "Not so: $What" }
    "ok: $What"
}
function Invoke-Program([string]$Program, [string]$Log) {
    $run = Start-Process $Program -ArgumentList ($options + "/LOG=`"$PWD\$Log`"") -PassThru
    [void]$run.Handle
    $run.WaitForExit()
    Assert ($run.ExitCode -eq 0) "$Program works"
}
function Get-Listed { Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\02BF0DEA*", "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{02BF0DEA*" }
function Get-Guis { @(Get-Process tarab-gui, musicctl-gui -ErrorAction SilentlyContinue) }

Assert (-not (Test-Path $app) -and -not (Test-Path $settings)) "nobody has used Tarab here"
Copy-Item $Next (Join-Path (Split-Path $Next) "musicctl-$Newer-windows-setup.exe")
Invoke-Program $Released "former-released.log"
& "$app\musicctl.exe" playlist create "Evening"
& "$app\musicctl.exe" config set gui.theme Nord
& "$app\musicctl.exe" timer enable watch
$kept = Get-Content -Raw $settings
Open-Window "$app\musicctl-gui.exe"
$first = $window

$releases = Start-Releases
& "$app\musicctl.exe" update check
& "$app\musicctl.exe" update install --open-gui
[void](Wait-For "the new version" { @(Get-Listed | Where-Object DisplayVersion -eq $Newer).Count })
[void](Wait-For "the GUI again" { $first.HasExited -and @(Get-Guis).Count })
Start-Sleep 10
Save-Picture "former-updated"
Stop-Releases $releases

Assert (@(Get-Guis).Count -eq 1) "one GUI is open"
Assert ("$(& "$app\tarab.exe" --version)" -eq "tarab $Newer") "the command is new"
Assert ("$(& "$app\musicctl.exe" --version)" -eq "musicctl $Newer") "so is that of the former name"
Assert ((Get-Listed).DisplayName -like "Tarab*") "Windows lists Tarab"
Assert ((Test-Path "$menus\Tarab.lnk") -and -not (Test-Path "$menus\musicctl.lnk")) "only Tarab is in the Start menu"
Assert ((Get-Content -Raw $settings) -eq $kept) "the settings are the same"
Assert ("$(& "$app\tarab.exe" config path)" -eq $settings) "Tarab uses them"
Assert ([bool](& "$app\tarab.exe" list --names | Select-String "Evening")) "Tarab has the playlist"
Assert (-not (Test-Path "$env:APPDATA\tarab") -and -not (Test-Path "$env:LOCALAPPDATA\tarab")) "there are no other folders"
[void](Wait-For "the task" { (Get-ScheduledTask musicctl-watch).State -eq 4 })
Assert (-not (Get-ScheduledTask "tarab*")) "there is no second task"

Get-Guis | Stop-Process -Force
Invoke-Program "$app\unins000.exe" "former-uninstall.log"
[void](Wait-For "the end of the program" { -not (Test-Path $app) })
Assert (-not (Get-ScheduledTask "musicctl*", "tarab*")) "no task is left"
Assert (Test-Path $settings) "the settings are still there"
