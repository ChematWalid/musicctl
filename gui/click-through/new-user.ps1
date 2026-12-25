<#
.SYNOPSIS
Goes the ways of new_user.json through the real GUI on Windows: a user without songs, plays, logins and programs. At the
end spotDL is installed for a login that needs it, and the login goes on by itself.
.DESCRIPTION
Only for a machine that has no musicctl, no library and no spotDL: CI. The GUI is closed after each part and opened again.
The command that the GUI runs is in MUSICCTL.
.EXAMPLE
new-user.ps1 -Program musicctl-gui.exe
#>
param([Parameter(Mandatory)] [string]$Program)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. $PSScriptRoot/../../packaging/windows/window.ps1
$MinutesToInstall = 10
$Keys = @{ enter = "{ENTER}" }
if (Test-Path "$env:APPDATA\musicctl") { throw "Somebody has used musicctl here" }

$parts = Get-Content -Raw -Encoding UTF8 $PSScriptRoot/new_user.json | ConvertFrom-Json
if ($parts.Count -lt 2) { throw "The parts were not read one by one" }
foreach ($part in $parts) {
    "Part: $($part.part)"
    Open-Window $Program
    foreach ($step in $part.steps) {
        $what, $name, $role, $null = $step
        switch ($what) {
            "click" { Invoke-Click $name $role }
            "shows" { Wait-Shown $name }
            "type" { Send-Key $name }
            "key" { Send-Key $Keys[$name] }
            { $_ -in "keep", "picture" } { Save-Picture $name }
            default { throw "Nobody knows how to do: $what" }
        }
    }
    Close-Window
}

"Part: the same login, and spotDL is installed for it"
Open-Window $Program
Invoke-Click "Settings" "link"
Invoke-Click "Accounts settings" "link"
Invoke-Click "Log in to YouTube Music"
Wait-Shown "Not now"
Invoke-Click "Install spotDL" "button"
$PatienceSeconds = 60 * $MinutesToInstall
[void](Wait-For "the end of the installation" { (Find-Place "1. Open the page") -or (Find-Place "Try again") })
$PatienceSeconds = 90
Save-Picture "nobody-program-3-installed"
Wait-Shown "1. Open the page"
if (-not (& $env:MUSICCTL setup --programs | Select-String "^spotdl\tinstalled")) { throw "musicctl does not find spotDL" }
Close-Window
