<#
.SYNOPSIS
Clicks through the real GUI on Windows with real mouse events, and keeps a picture of each page.
.DESCRIPTION
It finds what it clicks on by its name, as a screen reader does. At the end it kills the GUI, then opens it again and
closes it: no server may be left after either.
.PARAMETER Plays
There is a player: also start a song. It goes on when the GUI is killed, and the next GUI asks about it when it closes.
.EXAMPLE
run.ps1 -Program musicctl-gui.exe -Config config.toml -Pictures pictures -Plays
#>
param(
    [Parameter(Mandatory)] [string]$Program,
    [Parameter(Mandatory)] [string]$Config,
    [Parameter(Mandatory)] [string]$Pictures,
    [switch]$Plays
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms
Add-Type -Namespace Native -Name User -MemberDefinition @"
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint what, uint x, uint y, uint data, UIntPtr extra);
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr window, int how);
"@
[void][Native.User]::SetProcessDPIAware()
$LeftDown, $LeftUp = 2, 4
$Maximised = 3
$PatienceSeconds = 60
$SecondsUntilNothingMoves = 2

function Wait-For([string]$What, [scriptblock]$Look) {
    $end = (Get-Date).AddSeconds($PatienceSeconds)
    while ((Get-Date) -lt $end) {
        if ($window.HasExited) { throw "The window ended with $($window.ExitCode) before: $What" }
        $found = & $Look
        if ($found) { return $found }
        Start-Sleep -Milliseconds 200
    }
    Save-Picture "failed"
    throw "Not there after $PatienceSeconds s: $What"
}

function Find-Element([string]$Name) {
    $is = { param($property, $value) New-Object Windows.Automation.PropertyCondition($property, $value) }
    $own = & $is ([Windows.Automation.AutomationElement]::ProcessIdProperty) $window.Id
    $named = & $is ([Windows.Automation.AutomationElement]::NameProperty) $Name
    $all = [Windows.Automation.TreeScope]::Descendants
    $top = [Windows.Automation.AutomationElement]::RootElement.FindFirst([Windows.Automation.TreeScope]::Children, $own)
    if ($top) { $top.FindAll($all, $named) | Where-Object { -not $_.Current.IsOffscreen } | Select-Object -First 1 }
}

function Invoke-Click([string]$Name, [int]$Times = 1) {
    $place = (Wait-For $Name { Find-Element $Name }).Current.BoundingRectangle
    [void][Native.User]::SetCursorPos($place.X + $place.Width / 2, $place.Y + $place.Height / 2)
    Start-Sleep -Milliseconds 200
    foreach ($i in 1..$Times) {
        [Native.User]::mouse_event($LeftDown, 0, 0, 0, [UIntPtr]::Zero)
        [Native.User]::mouse_event($LeftUp, 0, 0, 0, [UIntPtr]::Zero)
    }
}

function Save-Picture([string]$Name) {
    Start-Sleep -Seconds $SecondsUntilNothingMoves
    $screen = [Windows.Forms.Screen]::PrimaryScreen.Bounds
    $picture = New-Object Drawing.Bitmap($screen.Width, $screen.Height)
    $canvas = [Drawing.Graphics]::FromImage($picture)
    $canvas.CopyFromScreen($screen.Location, [Drawing.Point]::Empty, $screen.Size)
    $picture.Save((Join-Path $Pictures "$Name.png"))
    $canvas.Dispose(); $picture.Dispose()
}

function Get-Servers {
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*serve*--with-stdin*" }
}

function Assert-Server {
    if (-not (Get-Servers)) { throw "The GUI has no server of its own: the end cannot be tested" }
}

function Wait-ForNoServer {
    $end = (Get-Date).AddSeconds($PatienceSeconds)
    while ($left = Get-Servers) {
        if ((Get-Date) -gt $end) { throw "The server is still there: $($left.CommandLine)" }
        Start-Sleep -Milliseconds 200
    }
}

function Test-OnScreen {
    <# .SYNOPSIS
    Whether the whole window is on the screen, and not below the taskbar. The screen of CI is smaller than the window at first. #>
    $room = [Windows.Forms.Screen]::PrimaryScreen.WorkingArea
    $place = [Windows.Automation.AutomationElement]::FromHandle($window.MainWindowHandle).Current.BoundingRectangle
    Write-Host "The window: $place, the room: $room"
    $place.Left -ge $room.Left -and $place.Top -ge $room.Top -and $place.Right -le $room.Right -and $place.Bottom -le $room.Bottom
}

function Start-Gui {
    Start-Process $Program -ArgumentList "--config", "`"$Config`"" -PassThru
}

[void](New-Item -ItemType Directory -Force $Pictures)
$Pictures = (Resolve-Path $Pictures).Path
$window = Start-Gui
try {
    [void](Wait-For "the playlist in the sidebar" { Find-Element "Evening" })
    $window.Refresh()
    [void](Wait-For "all edges of the window on the screen" { Test-OnScreen })
    Save-Picture "0-first-start"
    [void][Native.User]::ShowWindow($window.MainWindowHandle, $Maximised)
    Save-Picture "1-home"
    Invoke-Click "Library"
    [void](Wait-For "a song" { Find-Element "Seven Windows" })
    Save-Picture "2-library"
    Invoke-Click "Evening"
    [void](Wait-For "the songs of the playlist" { Find-Element "Play" })
    Save-Picture "3-playlist"
    if ($Plays) {
        Invoke-Click "Play"
        [void](Wait-For "the song plays" { Find-Element "Pause" })
        Save-Picture "4-playing"
    }
    Invoke-Click "Library"
    Invoke-Click "Search"
    [Windows.Forms.SendKeys]::SendWait("glass")
    [void](Wait-For "what was found" { Find-Element "Glass Towers" })
    Save-Picture "5-search"
    Invoke-Click "Settings"
    [void](Wait-For "the settings" { Find-Element "When the GUI closes" })
    Save-Picture "6-settings"
    Assert-Server
} finally {
    if (-not $window.HasExited) { $window.Kill() }
}
Wait-ForNoServer

$window = Start-Gui
try {
    [void](Wait-For "the GUI again" { Find-Element "Evening" })
    Assert-Server
    $window.Refresh()
    if ($Plays) { [void](Wait-For "the song still plays" { Find-Element "Pause" }) }
    if (-not $window.CloseMainWindow()) { throw "The GUI cannot be closed" }
    if ($Plays) { Invoke-Click "Stop the music" }
    if (-not $window.WaitForExit($PatienceSeconds * 1000)) { Save-Picture "failed"; throw "The GUI does not close" }
} finally {
    if (-not $window.HasExited) { $window.Kill() }
}
Wait-ForNoServer
"Clicked through; no server is left."
