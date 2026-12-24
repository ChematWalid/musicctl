<#
.SYNOPSIS
Goes the ways of new_user.json through the real GUI on Windows: a user without songs, plays, logins and programs.
.DESCRIPTION
Only for a machine that has no musicctl and no library: CI. The GUI is closed after each part and opened again.
.EXAMPLE
new-user.ps1 -Program musicctl-gui.exe
#>
param([Parameter(Mandatory)] [string]$Program)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
. $PSScriptRoot/../../packaging/windows/window.ps1
$Keys = @{ enter = "{ENTER}" }
if (Test-Path "$env:APPDATA\musicctl") { throw "Somebody has used musicctl here" }

foreach ($part in Get-Content -Raw -Encoding UTF8 $PSScriptRoot/new_user.json | ConvertFrom-Json) {
    "Part: $($part.part)"
    Open-Window $Program
    foreach ($step in $part.steps) {
        $what, $name, $role = @($step) + $null
        switch ($what) {
            "click" { Invoke-Click $name $role }
            "shows" { Wait-Shown $name }
            "type" { Send-Key $name }
            "key" { Send-Key $Keys[$name] }
            "keep" { Save-Picture $name }
            default { throw "Nobody knows how to do: $what" }
        }
    }
    Close-Window
}
