<#
.SYNOPSIS
Which window of a program is the one that people see, for window.ps1 and gui/click-through/run.ps1.
.DESCRIPTION
The GUI has a second one for the messages of its event loop. Windows calls it visible, although nothing of it is seen, and
now and then it is in front: the first window of the program, and `CloseMainWindow`, are then the wrong one.
#>
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -Namespace Native -Name Message -MemberDefinition @"
[DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr window, uint message, IntPtr w, IntPtr l);
"@
$ForMessages = "Winit Thread Event Target"
$Close = 0x10

function Get-OwnWindow([Diagnostics.Process]$Of) {
    $element = [Windows.Automation.AutomationElement]
    $own = New-Object Windows.Automation.PropertyCondition($element::ProcessIdProperty, $Of.Id)
    $other = New-Object Windows.Automation.NotCondition(New-Object Windows.Automation.PropertyCondition($element::ClassNameProperty, $ForMessages))
    $element::RootElement.FindFirst([Windows.Automation.TreeScope]::Children, (New-Object Windows.Automation.AndCondition($own, $other)))
}

function Request-Close([Diagnostics.Process]$Of) {
    <# .SYNOPSIS
    Asks its window to close, as its button does. #>
    $top = Get-OwnWindow $Of
    if (-not $top) { throw "There is no window to close" }
    [void][Native.Message]::PostMessageW([IntPtr]$top.Current.NativeWindowHandle, $Close, [IntPtr]::Zero, [IntPtr]::Zero)
}
