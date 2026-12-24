<#
.SYNOPSIS
Goes the ways of the page "Programs" of the installer: a winget that fails, Cancel in between, a repair, a silent
installation. With -Winget the real one then installs all four, and a song plays.
.DESCRIPTION
Only for a machine that has winget, but no musicctl and none of the programs: CI.
.EXAMPLE
try-programs.ps1 -Setup musicctl-VERSION-windows-setup.exe -LargeText setup-large-text.exe
#>
param(
    [Parameter(Mandatory)] [string]$Setup,
    [Parameter(Mandatory)] [string]$LargeText,
    [switch]$Winget
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. $PSScriptRoot/window.ps1
$app = "$env:LOCALAPPDATA\Programs\musicctl"
$programs = "mpv", "yt-dlp", "spotdl", "ffmpeg"
$MinutesForAll = 15

function Assert([bool]$Holds, [string]$What) {
    if (-not $Holds) { Save-Picture "failed"; throw "Not so: $What" }
    "ok: $What"
}
function Get-States {
    $states = @{}
    & "$app\musicctl.exe" setup --programs | ForEach-Object { $name, $state, $text = $_ -split "`t"; $states[$name] = $state }
    $states
}
function Get-Line([string]$Begins) {
    <# .SYNOPSIS
    The checkbox of a program as a screen reader has it, also when it is grey. #>
    $of = [Windows.Automation.AutomationElement]
    $own = New-Object Windows.Automation.PropertyCondition($of::ProcessIdProperty, $script:window.Id)
    $everything = [Windows.Automation.TreeScope]::Descendants
    $top = $of::RootElement.FindFirst([Windows.Automation.TreeScope]::Children, $own)
    $top.FindAll($everything, [Windows.Automation.Condition]::TrueCondition) |
        Where-Object { $_.Current.Name -like "$Begins*" } | Select-Object -First 1
}
function Test-Ticked([string]$Begins) {
    $line = Get-Line $Begins
    $line.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState -eq "On"
}
function Open-ProgramsPage([string]$Program) {
    [void](Start-Process $Program)
    Join-Window "*setup*.tmp"
    if (-not $script:isRepair) { Wait-Shown "Select Destination Location"; Send-Key "{ENTER}" }
    Wait-Shown $(if ($script:isRepair) { "Repair musicctl" } else { "Ready to Install" })
    Send-Key "{ENTER}"
    [void](Wait-For "the page" { Get-Line "What musicctl works with" })
}
function Close-Setup {
    Wait-Shown "musicctl $version is installed"
    Invoke-Click "Open musicctl"
    Send-Key "{ENTER}"
    [void](Wait-For "the end of the setup" { $script:window.HasExited })
}
function Set-FailingWinget([int]$Seconds) {
    <# .SYNOPSIS
    A winget before the real one that fails after some time. #>
    [void](New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\no-internet")
    Set-Content "$env:RUNNER_TEMP\no-internet\winget.cmd" "@ping -n $($Seconds + 1) 127.0.0.1 >nul`r`n@echo There is no internet.`r`n@exit /b 1"
    $env:PATH = "$env:RUNNER_TEMP\no-internet;$realPath"
}

function Open-Guide {
    <# .SYNOPSIS
    The first start after the installer, which has run musicctl already. #>
    Open-Window "$app\musicctl-gui.exe"
    Wait-Shown "Welcome to musicctl"
}
function Stop-Musicctl {
    Get-Process "musicctl*" | Where-Object Path -like "$app\*" | Stop-Process -Force
    [void](Wait-For "the end of musicctl" { -not (Get-Process "musicctl*" | Where-Object Path -like "$app\*") })
}

function Install-All {
    Invoke-Click "yt-dlp"
    Save-Picture "programs-6-all"
    Send-Key "%i"
    Start-Sleep 5
    Save-Picture "programs-7-installing"
    $script:PatienceSeconds = 60 * $MinutesForAll
    [void](Wait-For "all programs" { (Get-Line "musicctl $version is installed") -or (Get-Line "Not everything was installed") })
    $script:PatienceSeconds = 90
    Save-Picture "programs-8-installed"
    Close-Setup
    $states = Get-States
    foreach ($name in $programs) { Assert ($states[$name] -eq "installed") "$name is found" }
    Open-Guide
    foreach ($button in "Set up", "Use this folder") { Invoke-Click $button }
    Wait-Shown "Your songs are in*"
    Invoke-Click "Next"
    Wait-Shown "Do you have songs already?"
    Invoke-Click "Next"
    Wait-Shown "What musicctl needs"
    Save-Picture "programs-9-guide"
    Stop-Musicctl

    [void](New-Item -ItemType Directory -Force "$env:APPDATA\mpv")
    Set-Content "$env:APPDATA\mpv\mpv.conf" "ao=null"
    $env:PATH = "$([Environment]::GetEnvironmentVariable('Path', 'User'));$([Environment]::GetEnvironmentVariable('Path', 'Machine'))"
    $songs = "$env:RUNNER_TEMP\songs"
    [void](New-Item -ItemType Directory -Force $songs)
    ffmpeg -v error -f lavfi -i "sine=duration=60" -metadata "title=Lanterns" -metadata "artist=Mira Vale" "$songs\Lanterns.mp3"
    musicctl setup --folder "$env:RUNNER_TEMP\library" --add $songs
    musicctl query "library | play --background"
    [void](Wait-For "a song" { (musicctl --json player | ConvertFrom-Json).data.state -eq "playing" })
    "ok: a song plays"
    musicctl player stop

    [void](Start-Process $Setup)
    Join-Window "*setup*.tmp"
    Wait-Shown "Repair musicctl"
    Send-Key "{ENTER}"
    [void](Wait-For "the end" { Get-Line "musicctl $version is installed" })
    "ok: with all of them there, the page is left out"
    Close-Setup
}

$version = (Split-Path $Setup -Leaf) -replace "^musicctl-(.+)-windows-setup.exe$", '$1'
$realPath = $env:PATH
$isRepair = $false
foreach ($name in $programs) { Assert (-not (Get-Command $name -ErrorAction SilentlyContinue)) "$name is not here" }

Set-FailingWinget 1
Open-ProgramsPage $LargeText
Save-Picture "programs-1-large-text"
Assert (Test-Ticked "mpv") "mpv is ticked"
Assert (Test-Ticked "ffmpeg") "ffmpeg is ticked"
Assert (Test-Ticked "spotdl") "spotdl is ticked"
Send-Key "{ENTER}"
[void](Wait-For "the end" { Get-Line "Not everything was installed" })
Save-Picture "programs-2-failed-large-text"
Assert ((Get-Line "mpv").Current.Name -like "*There is no internet.*") "the page says why"
Send-Key "{ENTER}"
Close-Setup
Assert ((Get-States)["mpv"] -eq "needed") "musicctl is installed and says that mpv is missing"
Open-Guide
Stop-Musicctl

$isRepair = $true
Set-FailingWinget 8
Open-ProgramsPage $Setup
Assert (Test-Ticked "yt-dlp") "what failed is ticked again"
Invoke-Click "yt-dlp"
Assert (-not (Test-Ticked "yt-dlp")) "a click unticks it"
Send-Key "%i"
Send-Key " "
Save-Picture "programs-3-stopping"
[void](Wait-For "the end" { Get-Line "Not everything was installed" })
Assert ((Get-Line "ffmpeg").Current.Name -notlike "*internet*") "the next one was not begun"
Save-Picture "programs-4-stopped"
Send-Key "{ENTER}"
Close-Setup

$env:PATH = $realPath
Open-ProgramsPage $Setup
Assert (-not (Test-Ticked "yt-dlp")) "what was unticked is not ticked by itself"
Assert (Test-Ticked "mpv") "what was cancelled is"
Save-Picture "programs-5-again"
if ($Winget) {
    Install-All
} else {
    foreach ($name in "mpv", "spotdl", "ffmpeg") { Invoke-Click $name }
    Send-Key "{ENTER}"
    Close-Setup
}

$run = Start-Process $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/PROGRAMS=mpv,no-such-program", "/LOG=`"$PWD\programs-silent.log`"" -PassThru
[void]$run.Handle
$run.WaitForExit()
Assert ($run.ExitCode -eq 0) "a program that nobody knows does not make a silent installation fail"
Assert ([bool](Select-String "invalid choice: 'no-such-program'" "$PWD\programs-silent.log")) "the log says why"
$run = Start-Process "$app\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru -Wait
Assert ($run.ExitCode -eq 0) "it is uninstalled"
if ($Winget) { Assert ([bool](Get-Command mpv, yt-dlp -ErrorAction SilentlyContinue)) "the programs stay when musicctl goes" }
