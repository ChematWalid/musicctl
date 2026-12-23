# Clicks through the real window on Windows with real mouse events, and keeps a picture of each page.
# It finds what it clicks on by its name, as a screen reader does. At the end it kills the window: no server
# may be left. Usage: run.ps1 -Program musicctl-gui.exe -Config config.toml -Pictures FOLDER [-Plays]
param(
    [Parameter(Mandatory)] [string]$Program,
    [Parameter(Mandatory)] [string]$Config,
    [Parameter(Mandatory)] [string]$Pictures,
    [switch]$Plays # there is a player: also start a song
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
$Patience = 60 # seconds: the machines of the CI are slow

function Wait-For([string]$What, [scriptblock]$Look) {
    $end = (Get-Date).AddSeconds($Patience)
    while ((Get-Date) -lt $end) {
        if ($window.HasExited) { throw "The window ended with $($window.ExitCode) before: $What" }
        $found = & $Look
        if ($found) { return $found }
        Start-Sleep -Milliseconds 200
    }
    Save-Picture "failed"
    throw "Not there after $Patience s: $What"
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
    Start-Sleep -Seconds 2 # covers and movements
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

[void](New-Item -ItemType Directory -Force $Pictures)
$Pictures = (Resolve-Path $Pictures).Path
$window = Start-Process $Program -ArgumentList "--config", "`"$Config`"" -PassThru
try {
    [void](Wait-For "the playlist in the sidebar" { Find-Element "Evening" })
    $window.Refresh()
    [void][Native.User]::ShowWindow($window.MainWindowHandle, $Maximised) # the screen of the CI is small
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
    [void](Wait-For "the settings" { Find-Element "When the window closes" })
    Save-Picture "6-settings"
    if (-not (Get-Servers)) { throw "The window has no server of its own: the end cannot be tested" }
} finally {
    if (-not $window.HasExited) { $window.Kill() }
}
$end = (Get-Date).AddSeconds($Patience)
while (Get-Servers) {
    if ((Get-Date) -gt $end) { throw "The server is still there: $((Get-Servers).CommandLine)" }
    Start-Sleep -Milliseconds 200
}
"Clicked through; no server is left."
