<#
.SYNOPSIS
Real mouse clicks in the window, for try.ps1 and gui/click-through/new-user.ps1. Things are found by their name, as a screen reader finds them.
#>
. $PSScriptRoot/own-window.ps1
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
Add-Type -Namespace Native -Name User -MemberDefinition @"
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint what, uint x, uint y, uint data, UIntPtr extra);
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr window, int how);
[DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr window);
"@
Add-Type @"
using System; using System.Collections.Generic; using System.IO; using System.Runtime.InteropServices; using System.Text;
public static class Evidence {
    delegate bool Found(IntPtr window, IntPtr of);
    [DllImport("user32.dll")] static extern bool EnumWindows(Found found, IntPtr of);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] static extern bool IsHungAppWindow(IntPtr window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassNameW(IntPtr window, StringBuilder name, int room);
    [DllImport("user32.dll")] static extern IntPtr SendMessageTimeoutW(IntPtr window, uint message, IntPtr w, IntPtr l, uint how, uint milliseconds, out IntPtr result);
    [DllImport("dbghelp.dll", SetLastError = true)] static extern bool MiniDumpWriteDump(IntPtr process, uint id, SafeHandle file, uint kind, IntPtr exception, IntPtr user, IntPtr callback);
    public static List<string> Windows(uint process) {
        var lines = new List<string>();
        EnumWindows((window, _) => {
            uint owner, thread = GetWindowThreadProcessId(window, out owner);
            if (owner != process) return true;
            var name = new StringBuilder(256);
            GetClassNameW(window, name, name.Capacity);
            IntPtr ignored;
            bool answers = SendMessageTimeoutW(window, 0, IntPtr.Zero, IntPtr.Zero, 0, 3000, out ignored) != IntPtr.Zero;
            lines.Add(string.Format("window {0} of thread {1}: {2} | visible {3} | hung {4} | answers {5}", window, thread, name, IsWindowVisible(window), IsHungAppWindow(window), answers));
            return true;
        }, IntPtr.Zero);
        return lines;
    }
    public static bool Dump(System.Diagnostics.Process process, string path) {
        using (var file = File.Create(path))
            return MiniDumpWriteDump(process.Handle, (uint)process.Id, file.SafeFileHandle, 0x1000, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero);
    }
}
"@
[void][Native.User]::SetProcessDPIAware()
$Debugger = "${env:ProgramFiles(x86)}\Windows Kits\10\Debuggers\x64\cdb.exe"
$PatienceSeconds = 90
$SecondsUntilNothingMoves = 1
$LeftDown, $LeftUp, $Maximised = 2, 4, 3
$Roles = @{ "link" = "ControlType.Hyperlink"; "page tab" = "ControlType.TabItem"; "button" = "ControlType.Button" }

function Wait-For([string]$What, [scriptblock]$Look) {
    $end = (Get-Date).AddSeconds($PatienceSeconds)
    while ((Get-Date) -lt $end) {
        $found = & $Look
        if ($found) { return $found }
        Start-Sleep -Milliseconds 200
    }
    Save-Evidence
    throw "Not there after $PatienceSeconds s: $What"
}

function Get-SeenPart($Element) {
    <# .SYNOPSIS
    Where it is, without what is cut off by the things that it is in, such as a list that is scrolled. All of it, if
    nothing would be left: what floats is drawn outside of what it is in. #>
    $of = [Windows.Automation.AutomationElement]
    $whole = $seen = $Element.GetCurrentPropertyValue($of::BoundingRectangleProperty)
    $around = $Element
    while (($around = [Windows.Automation.TreeWalker]::RawViewWalker.GetParent($around)) -and $around -ne $of::RootElement) {
        $edge = $around.GetCurrentPropertyValue($of::BoundingRectangleProperty)
        if ($edge.Width -gt 0 -and $edge.Height -gt 0) { $seen = [Windows.Rect]::Intersect($seen, $edge) }
    }
    if ($seen.IsEmpty -or $seen.Width -lt 1 -or $seen.Height -lt 1) { $whole } else { $seen }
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
        Get-SeenPart $Element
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

function Save-Evidence {
    <# .SYNOPSIS
    What a failure leaves for whoever looks for its cause: a picture, the windows and threads of the program, its stacks,
    what UI Automation finds in it, and a second picture after a click, which shows whether it still draws anything new.
    A new process is asked too: it has kept nothing from before.
    .DESCRIPTION
    The dump has the stacks and no other memory, as everybody can download it. #>
    Save-Picture "failed"
    if (-not (Get-Variable window -Scope Script -ErrorAction SilentlyContinue)) { return }
    $script:window.Refresh()
    if ($script:window.HasExited) { Write-Host "The GUI has ended."; return }
    Write-Host "The GUI answers, says Windows: $($script:window.Responding)"
    $top = Get-OwnWindow $script:window
    Write-Host "Asked to close: $(if ($top) { "window $($top.Current.NativeWindowHandle)" } else { "none" })"
    [Evidence]::Windows($script:window.Id) | Write-Host
    Write-Host "What UI Automation gives to this process:"
    try { Show-Kinds "" } catch { Write-Host "It broke off: $_" }
    Write-Host "What it gives to a new one:"
    powershell -NoProfile -Command ". '$PSScriptRoot/window.ps1'; `$window = Get-Process -Id $($script:window.Id); Show-Kinds ''" | Write-Host
    $script:window.Threads | Select-Object Id, ThreadState, @{ n = "Why"; e = { if ($_.ThreadState -eq "Wait") { $_.WaitReason } } }, TotalProcessorTime | Format-Table | Out-String | Write-Host
    $dump = "$PWD\pictures\failed.dmp"
    if ([Evidence]::Dump($script:window, $dump) -and (Test-Path $Debugger)) {
        & $Debugger -z $dump -y "srv*$env:TEMP\symbols*https://msdl.microsoft.com/download/symbols;$(Split-Path $script:window.Path)" -c "~*k 60; q" | Write-Host
    }
    if (-not $top) { return }
    $place = $top.Current.BoundingRectangle
    [void][Native.User]::SetCursorPos($place.X + $place.Width * 0.05, $place.Y + $place.Height * 0.2)
    [Native.User]::mouse_event($LeftDown, 0, 0, 0, [UIntPtr]::Zero)
    [Native.User]::mouse_event($LeftUp, 0, 0, 0, [UIntPtr]::Zero)
    Save-Picture "failed-after-a-click"
}

function Open-Window([string]$Program) {
    <# .SYNOPSIS
    Opens it. What it draws and which events it gets are in a log beside the pictures. #>
    [void](New-Item -ItemType Directory -Force pictures)
    $env:CPUI_TRACE = "1"
    $script:window = Start-Process $Program -PassThru -RedirectStandardError "pictures\gui-$(Get-Date -Format HHmmss).log"
    [void](Wait-For "the window at its full size" {
        $top = Get-OwnWindow $script:window
        if (-not $top) { return $false }
        $handle = [IntPtr]$top.Current.NativeWindowHandle
        [void][Native.User]::ShowWindow($handle, $Maximised)
        Start-Sleep -Milliseconds 500
        [Native.User]::IsZoomed($handle)
    })
}

function Close-Window {
    <# .SYNOPSIS
    Closes it, as people do. #>
    Request-Close $script:window
    if (-not $script:window.WaitForExit($PatienceSeconds * 1000)) { Save-Evidence; throw "The window does not close" }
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

function Invoke-Steps($Steps) {
    <# .SYNOPSIS
    Does the steps of a tour in gui/click-through, which are the same on Linux. #>
    $keys = @{ enter = "{ENTER}" }
    foreach ($step in $Steps) {
        $what, $name, $role, $null = $step
        switch ($what) {
            "click" { Invoke-Click $name $role }
            "shows" { Wait-Shown $name }
            "type" { Send-Key $name }
            "key" { Send-Key $keys[$name] }
            { $_ -in "keep", "picture" } { Save-Picture $name }
            default { throw "Nobody knows how to do: $what" }
        }
    }
}
