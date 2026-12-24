<#
.SYNOPSIS
Real mouse clicks in the window, for try.ps1 and gui/click-through/new-user.ps1. Things are found by their name, as a screen reader finds them.
#>
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms
Add-Type -Namespace Native -Name User -MemberDefinition @"
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint what, uint x, uint y, uint data, UIntPtr extra);
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr window, int how);
[DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr window);
"@
[void][Native.User]::SetProcessDPIAware()
$PatienceSeconds = 90
$SecondsUntilNothingMoves = 1
$LeftDown, $LeftUp, $Maximised = 2, 4, 3
$Roles = @{ "link" = "ControlType.Hyperlink"; "page tab" = "ControlType.TabItem" }

function Wait-For([string]$What, [scriptblock]$Look) {
    $end = (Get-Date).AddSeconds($PatienceSeconds)
    while ((Get-Date) -lt $end) {
        $found = & $Look
        if ($found) { return $found }
        Start-Sleep -Milliseconds 200
    }
    Save-Picture "failed"
    throw "Not there after $PatienceSeconds s: $What"
}

function Get-Place($Element, [string]$Begins, [string]$Role) {
    <# .SYNOPSIS
    Where it is, if its name begins like this, it is of this role (none: any) and it can be clicked. What vanishes meanwhile has no place.
    .DESCRIPTION
    Asked with a method: PowerShell hides the errors of properties, and gives nothing instead. #>
    $of = [Windows.Automation.AutomationElement]
    try {
        if ($Element.GetCurrentPropertyValue($of::NameProperty) -notlike "$([WildcardPattern]::Escape($Begins.TrimEnd('*')))*") { return }
        if ($Role -and $Element.GetCurrentPropertyValue($of::ControlTypeProperty).ProgrammaticName -ne $Roles[$Role]) { return }
        if ($Element.GetCurrentPropertyValue($of::IsOffscreenProperty)) { return }
        if (-not $Element.GetCurrentPropertyValue($of::IsEnabledProperty)) { return }
        $Element.GetCurrentPropertyValue($of::BoundingRectangleProperty)
    } catch [Windows.Automation.ElementNotAvailableException] { return }
}

function Find-Place([string]$Begins, [string]$Role) {
    <# .SYNOPSIS
    The place of the topmost thing in the window whose name begins like this: the player bar at the bottom has a "Next" too. #>
    $own = New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ProcessIdProperty, $script:window.Id)
    $tops = [Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children, $own)
    $all = $tops | ForEach-Object { $_.FindAll([Windows.Automation.TreeScope]::Descendants, [Windows.Automation.Condition]::TrueCondition) }
    $all | ForEach-Object { Get-Place $_ $Begins $Role } | Sort-Object Y | Select-Object -First 1
}

function Show-Kinds([string]$Begins) {
    <# .SYNOPSIS
    Everything in the window whose name begins like this, with its kind, for the log of a failure. #>
    $of = [Windows.Automation.AutomationElement]
    $own = New-Object Windows.Automation.PropertyCondition($of::ProcessIdProperty, $script:window.Id)
    $everything = [Windows.Automation.TreeScope]::Descendants
    foreach ($top in $of::RootElement.FindAll([Windows.Automation.TreeScope]::Children, $own)) {
        foreach ($it in $top.FindAll($everything, [Windows.Automation.Condition]::TrueCondition)) {
            $now = $it.Current
            if ($now.Name -like "$([WildcardPattern]::Escape($Begins.TrimEnd('*')))*") {
                Write-Host "There is: $($now.Name) | $($now.ControlType.ProgrammaticName) | enabled $($now.IsEnabled) | offscreen $($now.IsOffscreen)"
            }
        }
    }
}

function Wait-Shown([string]$Begins) { [void](Wait-For $Begins { Find-Place $Begins }); "shown: $Begins" }

function Wait-UntilNoJobRuns {
    <# .SYNOPSIS
    Waits until the line of a running job is gone: it moves the buttons above it when it goes. #>
    [void](Wait-For "the end of the job" { -not (Find-Place "Cancel") })
}

function Invoke-Click([string]$Begins, [string]$Role) {
    Wait-UntilNoJobRuns
    try { $place = Wait-For $Begins { Find-Place $Begins $Role } } catch { Show-Kinds $Begins; throw }
    [void][Native.User]::SetCursorPos($place.X + $place.Width / 2, $place.Y + $place.Height / 2)
    Start-Sleep -Milliseconds 300
    [Native.User]::mouse_event($LeftDown, 0, 0, 0, [UIntPtr]::Zero)
    [Native.User]::mouse_event($LeftUp, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 700
    "clicked: $Begins"
}

function Save-Picture([string]$Name) {
    Start-Sleep $SecondsUntilNothingMoves
    $screen = [Windows.Forms.Screen]::PrimaryScreen.Bounds
    $picture = New-Object Drawing.Bitmap($screen.Width, $screen.Height)
    $canvas = [Drawing.Graphics]::FromImage($picture)
    $canvas.CopyFromScreen($screen.Location, [Drawing.Point]::Empty, $screen.Size)
    [void](New-Item -ItemType Directory -Force pictures)
    $picture.Save("$PWD\pictures\$Name.png")
    $canvas.Dispose(); $picture.Dispose()
}

function Open-Window([string]$Program) {
    $script:window = Start-Process $Program -PassThru
    [void](Wait-For "the window at its full size" {
        $script:window.Refresh()
        $handle = $script:window.MainWindowHandle
        if ($handle -eq 0) { return $false }
        [void][Native.User]::ShowWindow($handle, $Maximised)
        Start-Sleep -Milliseconds 500
        $script:window.Refresh()
        $script:window.MainWindowHandle -eq $handle -and [Native.User]::IsZoomed($handle)
    })
}

function Close-Window {
    <# .SYNOPSIS
    Closes it, as people do. #>
    $script:window.Refresh()
    if (-not $script:window.CloseMainWindow()) { throw "The window cannot be closed" }
    if (-not $script:window.WaitForExit($PatienceSeconds * 1000)) { Save-Picture "failed"; throw "The window does not close" }
}

function Join-Window([string]$Process) {
    <# .SYNOPSIS
    Goes on in a window that another program opened. #>
    $script:window = Wait-For "the window of $Process" {
        Get-Process $Process -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1
    }
    [void]$script:window.Handle
}

function Send-Key([string]$Key) {
    <# .SYNOPSIS
    Presses a key in the window, as `SendKeys` names it. #>
    [Windows.Forms.SendKeys]::SendWait($Key)
    Start-Sleep -Milliseconds 700
    "pressed: $Key"
}
