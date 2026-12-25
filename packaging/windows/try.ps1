<#
.SYNOPSIS
Goes the way of a user: installs the first release, follows its guide to a playing song, updates while the GUI is open,
repairs, goes back to an older version, lets that one update itself, and uninstalls.
.DESCRIPTION
Only for a machine that has no musicctl and no library: CI. mpv and ffmpeg have to be on the PATH.
.EXAMPLE
try.ps1 -Released build/released/setup.exe -Next next/musicctl-99.0.0-windows-setup.exe -Setup dist/musicctl-VERSION-windows-setup.exe
#>
param(
    [Parameter(Mandatory)] [string]$Released,
    [Parameter(Mandatory)] [string]$Next,
    [Parameter(Mandatory)] [string]$Setup
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. $PSScriptRoot/window.ps1
. $PSScriptRoot/try-update.ps1
$app = "$env:LOCALAPPDATA\Programs\musicctl"
$menu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\musicctl.lnk"
$music = [Environment]::GetFolderPath("MyMusic")
$library = "$music\musicctl"
$settings = "$env:APPDATA\musicctl"
$remembered = "$env:LOCALAPPDATA\musicctl"
$documents = [Environment]::GetFolderPath("MyDocuments")
$steady = "musicctl-watch", "musicctl-phone"
$turnedOff = "musicctl-daily-recommend"
$safety = "musicctl-after-setup"

function Get-SetupCode([string]$Program, [string]$Log) {
    <# .SYNOPSIS
    What a silent setup ends with. Not -Wait: that also waits for the GUI that the setup opens. #>
    $run = Start-Process $Program -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$PWD\$Log`"" -PassThru
    [void]$run.Handle
    $run.WaitForExit()
    $run.ExitCode
}
function Invoke-Setup([string]$Program, [string]$Log) {
    if ($code = Get-SetupCode $Program $Log) { Get-Content $Log; throw "$Program ended with $code" }
}
function Get-Kept {
    <# .SYNOPSIS
    Each file that belongs to the user, with its contents: the library, the settings, the pinned playlists and the
    plays that were there before the music that plays now. #>
    $files = @(Get-ChildItem $library, $settings -Recurse -File) + @(Get-Item "$remembered\favourites.json", "$remembered\plays-imported.jsonl")
    @($files | Sort-Object FullName | ForEach-Object { "$($_.FullName) $((Get-FileHash $_.FullName).Hash)" })
}
function Assert-Kept([string]$After) {
    $changed = Compare-Object $kept (Get-Kept)
    $changed | Out-String | Write-Host
    Assert (-not $changed) "songs, playlists, likes, plays, settings, logins and keys are the same after $After"
}
function Start-TasksAllTheTime {
    <# .SYNOPSIS
    As if it were always the minute at which Windows starts them again. #>
    Start-Job { param($names) while ($true) { $names | ForEach-Object { schtasks /Run /TN $_ 2>&1 | Out-Null; if ($LASTEXITCODE) { "refused" } else { "started" } }; Start-Sleep -Milliseconds 200 } } -ArgumentList (, $steady)
}
function Stop-StartingTasks {
    $came = Receive-Job $starts -ErrorAction SilentlyContinue
    Remove-Job $starts -Force
    Assert ($came -contains "started" -and $came -contains "refused") "Windows started the tasks, but not while the files were replaced"
}
function Get-Task([string]$Name) {
    <# .SYNOPSIS
    Windows goes through all tasks for it, and gives up when one of them goes meanwhile. #>
    foreach ($try in 1..5) {
        try { return Get-ScheduledTask $Name -ErrorAction Stop } catch { $why = $_; Start-Sleep 1 }
    }
    throw $why
}
function Test-TasksAreOn { -not ($steady | Where-Object { (Get-Task $_).State -eq "Disabled" }) }
function Assert-Tasks([string]$After) {
    Assert (Test-TasksAreOn) "the tasks are on after $After"
    Assert ((Get-Task $turnedOff).State -eq "Disabled") "the one that the user turned off is off after $After"
    Assert (-not (Get-ScheduledTask $safety -ErrorAction SilentlyContinue)) "nothing is left to do for them after $After"
}
function Assert-TasksRun {
    $running = 4
    foreach ($task in $steady) { [void](Wait-For $task { (Get-Task $task).State -eq $running }) }
}
Add-Type -Namespace Native -Name Held -MemberDefinition '[DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr process);'
function Test-NothingComesBetween {
    <# .SYNOPSIS
    A setup is held while it replaces the files: neither another one nor the safety task touches them. #>
    Assert (Test-Path "$app\old-version") "the setup is held in the middle"
    $parts = @(Get-ChildItem "$app\old-version" -Name)
    Assert ((Get-SetupCode $Next "second.log") -ne 0) "a second setup ends at once"
    Assert (Select-String "currently running" "second.log" -Quiet) "its log says why"
    $notYet, $runs, $waits = 267011, 267009, 267045
    [void](Start-ScheduledTask $safety)
    [void](Wait-For "the end of the safety task" { (Get-ScheduledTaskInfo $safety).LastTaskResult -notin $notYet, $runs, $waits })
    Assert ([bool](Get-Task $safety)) "the safety task comes again"
    Assert (-not (Test-TasksAreOn)) "the tasks are still off"
    Assert (-not (Compare-Object $parts @(Get-ChildItem "$app\old-version" -Name))) "the old version is still kept"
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
        ffmpeg -v error -f lavfi -i "sine=duration=1200" -metadata "title=$title" -metadata "artist=Mira Vale" "$music\Old songs\$title.mp3"
    }
}

Assert (-not (Test-Path $library) -and -not (Test-Path "$env:APPDATA\musicctl")) "nobody has used musicctl here"
$before = Get-UserPath

Set-PlayerWithoutSound
Add-OldSongs "Lanterns", "Seven Windows", "Zo$([char]0xEB)"

Invoke-Setup $Released "install-released.log"
Assert (Test-Path $menu) "it is in the Start menu"
Assert (@(Get-UserPath)[-1] -eq $app) "the command is on the PATH"
$env:PATH = "$((Get-UserPath) -join ';');$env:PATH"
Assert ((Get-Command musicctl).Source -eq "$app\musicctl.exe") "the command is found"
Assert ((Get-Version) -eq "0.1.0") "Windows lists the first release"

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

musicctl playlist create "Evening"
musicctl playlist pin "Evening"
musicctl like "$((Get-ChildItem "$library\Tracks\*Lanterns*.mp3").Name)"
"made-up" | musicctl config secret listenbrainz.token
Set-Content "$settings\ytmusic_auth.json" '{"made-up": "login"}'
Set-Content "$remembered\plays-imported.jsonl" '{"played_at": "2025-06-01T12:00:00+00:00", "artist": "Mira Vale", "title": "Lanterns"}'
musicctl timer enable phone
musicctl timer enable daily
[void](Disable-ScheduledTask $turnedOff)
Set-Content "$app\_internal\of-the-older-version.txt" "The new one does not have this."
Invoke-Click "Settings"
Wait-Shown "When the GUI closes"
$kept = Get-Kept
$kept
$player = (Get-Process mpv).Id
$first = $window

$starts = Start-TasksAllTheTime
[void](Start-Process $Next -ArgumentList "/LOG=`"$PWD\update.log`"")
Join-Window "musicctl-*-setup.tmp"
Wait-Shown "Update musicctl 0.1.0 to 99.0.0"
Save-Picture "7-update"
Send-Key "{ENTER}"
Wait-Shown "yt-dlp, for"
Invoke-Click "yt-dlp"
Save-Picture "7-update-programs"
Send-Key "{ENTER}"
Wait-Shown "musicctl 99.0.0 is installed"
Stop-StartingTasks
Save-Picture "8-updated"
Assert-Tasks "the update"
Assert $first.HasExited "the GUI was closed for the new version"
Assert ((Get-Process mpv).Id -eq $player) "the music went on"
Send-Key "{ENTER}"
Join-Window "musicctl-gui"
Wait-Shown "Updated to musicctl"
Save-Picture "9-new-version"
if (Find-Place "What is new in musicctl") { Send-Key "{ESC}" }
Wait-Shown "Find a setting"
Wait-Shown "Pause"
Assert ((Get-Version) -eq "99.0.0") "Windows lists the new version"
Assert-Works "99.0.0" "the update"
Assert (-not (Test-Path "$app\_internal\of-the-older-version.txt")) "nothing of the older version is left"
Assert (@(Get-UserPath | Where-Object { $_ -eq $app }).Count -eq 1) "the command is on the PATH once"
Assert-TasksRun
Assert-Kept "the update"

$first = $window
$starts = Start-TasksAllTheTime
Invoke-Setup $Next "repair.log"
Stop-StartingTasks
Assert-Tasks "the repair"
Assert $first.HasExited "the GUI was closed for the repair"
Join-Window "musicctl-gui"
Wait-Shown "Find a setting"
Assert ((Get-Process mpv).Id -eq $player) "the music went on during the repair"
Assert-Kept "the repair"
Assert-Works "99.0.0" "the repair"

Assert ((Get-SetupCode $Setup "older.log") -ne 0) "an older version is refused"
Assert (-not $window.HasExited -and (Get-Version) -eq "99.0.0") "nothing happened then"

$version = (Split-Path $Setup -Leaf) -replace "^musicctl-(.+)-windows-setup.exe$", '$1'
[void](Start-Process $Setup -ArgumentList "/LOG=`"$PWD\way-back.log`"")
Join-Window "musicctl-*-setup.tmp"
Wait-Shown "musicctl 99.0.0 is installed, and this one is older"
Save-Picture "10-older"
Send-Key "%y"
Wait-Shown "Go back from musicctl 99.0.0"
$starts = Start-TasksAllTheTime
Send-Key "{ENTER}"
Wait-Shown "yt-dlp, for"
Send-Key "{ENTER}"
Wait-Shown "musicctl $version is installed"
Stop-StartingTasks
Assert-Tasks "the way back"
Assert ((Get-Version) -eq $version) "Windows lists the older version"
Assert-Works $version "the way back"
Assert (@(Get-ChildItem "$documents\musicctl-backup-99.0.0-*.zip").Count -eq 1) "a backup was made first"
Send-Key "{ENTER}"
Join-Window "musicctl-gui"
Wait-Shown "Find a setting"
Assert-Kept "the way back"
Test-UpdateByItself $version
$config = Get-Content -Raw "$settings\config.toml"
musicctl player stop

$cutOff = "is-CUTOFF.tmp"
[void](Start-Process $Next -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$PWD\cut-off.log`"")
[void](Wait-For "the files to be replaced" { Test-Path "$app\old-version" })
Get-Process "musicctl-*-setup*" | ForEach-Object { [void][Native.Held]::NtSuspendProcess($_.Handle) }
Test-NothingComesBetween
Get-Process "musicctl-*-setup*" | Stop-Process -Force
Assert (-not (Test-TasksAreOn)) "a setup that was ended could not turn the tasks on"
[void](Start-ScheduledTask $safety)
[void](Wait-For "the tasks" { (Test-TasksAreOn) -and -not (Get-ScheduledTask $safety -ErrorAction SilentlyContinue) })
Assert-Tasks "a setup that was ended"
Assert-Works "99.0.0" "a setup that was ended"

Set-Content "$app\$cutOff" "A setup that was ended while it copied leaves this."
Invoke-Setup $Next "after-failure.log"
Assert (-not (Test-Path "$app\$cutOff")) "the next setup clears up after one that was ended"
Open-Window "$app\musicctl-gui.exe"
Wait-Shown "Find a setting"

Set-Content "$app\$cutOff" "The same."
Set-Content "$app\_internal\$cutOff" "The same."
$run = Start-Process "$app\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$PWD\uninstall.log`"" -PassThru -Wait
Assert ($run.ExitCode -eq 0) "it is uninstalled"
Get-ChildItem $app -Recurse -Name -ErrorAction SilentlyContinue | ForEach-Object { "still there: $_" }
[void](Wait-For "the end of the program" { -not (Test-Path $app) })
Assert $window.HasExited "the window was closed"
Assert (@(Get-Own).Count -eq 0) "nothing of it runs"
Assert (-not (Get-ScheduledTask "musicctl*" -ErrorAction SilentlyContinue)) "no task is left"
Assert (-not (Test-Path $menu)) "the Start menu entry is gone"
Assert (((Get-UserPath) -join ";") -eq ($before -join ";")) "the PATH is as before"
Assert (@(Get-ChildItem "$library\Tracks\*.mp3").Count -eq 3) "the music is still there"
Assert ((Get-Content -Raw "$env:APPDATA\musicctl\config.toml") -eq $config) "the settings are still there"
Assert (Test-Path "$env:LOCALAPPDATA\musicctl\last_played.json") "what musicctl remembers is still there"
