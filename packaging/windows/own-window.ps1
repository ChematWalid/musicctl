<#
.SYNOPSIS
Which window of a program is the one that people see, for window.ps1 and gui/click-through/run.ps1.
.DESCRIPTION
The GUI has a second one for the messages of its event loop. Windows calls it visible, although nothing of it is seen, and
now and then it is in front: the first window of the program, and `CloseMainWindow`, are then the wrong one.

UI Automation reads what is in windows of others, such as the installer, with an assembly that it loads at its first call.
When PowerShell makes that call, this can fail without a word, and every button and line stays unknown until the end of the
process. So a compiled method makes it.
#>
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -ReferencedAssemblies UIAutomationClient, UIAutomationTypes -TypeDefinition @"
using System.Windows.Automation;
public static class FirstCall {
    public static void Make() { AutomationElement.RootElement.FindFirst(TreeScope.Children, Condition.TrueCondition); }
}
"@
[FirstCall]::Make()
if (-not ([AppDomain]::CurrentDomain.GetAssemblies() | Where-Object { $_.GetName().Name -like "UIAutomationClientsideProviders*" })) {
    throw "UI Automation cannot read the windows of other programs in this process"
}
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
