# Installs musicctl as a new user would, and tries it. For a machine that has none of it: CI.
# Usage: try.ps1 -Setup dist/musicctl-VERSION-windows-setup.exe
param([Parameter(Mandatory)] [string]$Setup)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$app = "$env:LOCALAPPDATA\Programs\musicctl"
$menu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\musicctl.lnk"

function Invoke-Setup([string]$Program, [string]$Log) {
    $run = Start-Process $Program -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=$Log" -PassThru -Wait
    if ($run.ExitCode) { Get-Content $Log; throw "$Program ended with $($run.ExitCode)" }
}
function Get-UserPath { @([Environment]::GetEnvironmentVariable("Path", "User") -split ";" | Where-Object { $_ }) }
function Assert([bool]$Holds, [string]$What) { if (-not $Holds) { throw "Not so: $What" }; "ok: $What" }

$before = Get-UserPath
Invoke-Setup $Setup "$PWD\install.log"
Assert (Test-Path $menu) "it is in the Start menu"
Assert ((Get-UserPath)[-1] -eq $app) "the command is on the PATH"
$env:PATH = "$((Get-UserPath) -join ';');$env:PATH"
Assert ((Get-Command musicctl).Source -eq "$app\musicctl.exe") "the command is found"
musicctl --version
$state = musicctl --json setup state | ConvertFrom-Json
Assert $state.ok "the command answers"
$window = Start-Process "$app\musicctl-gui.exe" -PassThru
Start-Sleep 10
Assert (-not $window.HasExited) "the window is open"
$servers = @(Get-Process musicctl | Where-Object Path -eq "$app\musicctl.exe")
Assert ($servers.Count -gt 0) "the window has started its server"

Invoke-Setup "$app\unins000.exe" "$PWD\uninstall.log"
Start-Sleep 3
Assert $window.HasExited "the window was closed"
Assert (-not (Test-Path $app)) "the program is gone"
Assert (-not (Test-Path $menu)) "the Start menu entry is gone"
Assert (-not (Compare-Object $before (Get-UserPath))) "the PATH is as before"
