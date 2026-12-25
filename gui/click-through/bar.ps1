<#
.SYNOPSIS
The GUI has no bar of Windows, and does itself what that does: moves by its top, and has the buttons for the window.
.DESCRIPTION
For run.ps1, which has the window and finds things in it.
#>
Add-Type -Namespace Native -Name Bar -MemberDefinition @"
[DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr window);
[DllImport("user32.dll")] public static extern bool IsIconic(IntPtr window);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
[DllImport("user32.dll")] public static extern IntPtr SendMessageW(IntPtr window, uint message, IntPtr w, IntPtr l);
"@
$AsBefore = 9
$HitTest, $OnContent, $OnMaximize = 0x84, 1, 9
$DragSteps, $DragStep = 12, 5
$Tolerance = 10

function Get-Handle { [IntPtr](Get-OwnWindow $window).Current.NativeWindowHandle }

function Get-Hit([int]$X, [int]$Y) {
    <# .SYNOPSIS
    What Windows is told that it is at this point: Snap Layouts open over a maximize button. #>
    [int][Native.Bar]::SendMessageW((Get-Handle), $HitTest, [IntPtr]::Zero, [IntPtr](($Y -shl 16) -bor ($X -band 0xffff)))
}

function Move-ByTop {
    <# .SYNOPSIS
    Drags the window down by the empty top of its page. #>
    $before = (Get-OwnWindow $window).Current.BoundingRectangle
    $x, $y = [int]($before.X + $before.Width / 2), [int]($before.Y + 14)
    if ((Get-Hit $x $y) -ne $OnContent) { throw "The bar of Windows is still there" }
    [void][Native.User]::SetCursorPos($x, $y)
    Start-Sleep -Milliseconds 300
    [Native.User]::mouse_event($LeftDown, 0, 0, 0, [UIntPtr]::Zero)
    foreach ($step in 1..$DragSteps) {
        Start-Sleep -Milliseconds 50
        [void][Native.User]::SetCursorPos($x, $y + $step * $DragStep)
    }
    Start-Sleep -Milliseconds 300
    [Native.User]::mouse_event($LeftUp, 0, 0, 0, [UIntPtr]::Zero)
    [void](Wait-For "the window where it was dragged" {
        $now = (Get-OwnWindow $window).Current.BoundingRectangle
        [Math]::Abs($now.Y - $before.Y - $DragSteps * $DragStep) -le $Tolerance -and [Math]::Abs($now.X - $before.X) -le $Tolerance
    })
}

function Invoke-WindowButton([string]$Name) {
    <# .SYNOPSIS
    Clicks it, and takes the pointer away: Snap Layouts would open below it. #>
    Invoke-Click $Name
    $place = (Get-OwnWindow $window).Current.BoundingRectangle
    [void][Native.User]::SetCursorPos($place.X + $place.Width / 2, $place.Y + $place.Height / 2)
}

function Test-Bar {
    $title = (Get-OwnWindow $window).Current.Name
    if ($title -notlike "musicctl*") { throw "The taskbar and Alt+Tab call it '$title'" }
    Move-ByTop
    $place = (Wait-For "Maximize" { Find-Element "Maximize" }).Current.BoundingRectangle
    if ((Get-Hit ($place.X + $place.Width / 2) ($place.Y + $place.Height / 2)) -ne $OnMaximize) { throw "Windows does not know the maximize button" }
    Invoke-WindowButton "Maximize"
    [void](Wait-For "the maximized window" { [Native.Bar]::IsZoomed((Get-Handle)) })
    Save-Picture "0-maximized"
    Invoke-WindowButton "Restore"
    [void](Wait-For "the window as before" { -not [Native.Bar]::IsZoomed((Get-Handle)) })
    $handle = Get-Handle
    Invoke-Click "Minimize"
    [void](Wait-For "the minimized window" { [Native.Bar]::IsIconic($handle) })
    [void][Native.User]::ShowWindow($handle, $AsBefore)
    [void][Native.Bar]::SetForegroundWindow($handle)
    [void](Wait-For "the window again" { -not [Native.Bar]::IsIconic($handle) -and (Find-Element "Minimize") })
}
