<#
.SYNOPSIS
The part of try.ps1 in which a setup is held and then ended while it replaces the files. The task musicctl-after-setup
keeps away before that, and afterwards makes everything good.
#>
$SafetyLog = "$env:LOCALAPPDATA\Programs\musicctl\after-setup.log"
Add-Type -Namespace Native -Name Held -MemberDefinition '[DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr process);'

function Get-Setups { @(Get-Process "tarab-*-setup*" -ErrorAction SilentlyContinue) }

function Show-Safety {
    <# .SYNOPSIS
    All that the work of the safety task depends on, for the log of a failure. #>
    $mutex = $null
    "The mutex of a setup is there: $([Threading.Mutex]::TryOpenExisting("musicctl-setup", [ref]$mutex))"
    if ($mutex) { $mutex.Dispose() }
    Get-ScheduledTask "musicctl*", "tarab*" | Select-Object TaskName, State, Description | Format-List
    Get-ScheduledTask $safety -ErrorAction SilentlyContinue | ForEach-Object { $_.Actions; $_ | Get-ScheduledTaskInfo } | Format-List *
    Get-CimInstance Win32_Process | Where-Object { "$($_.Name) $($_.CommandLine)" -match "tarab|musicctl|after-setup|is-.*tmp" } |
        Select-Object ProcessId, ParentProcessId, CreationDate, CommandLine | Format-List
    Get-ChildItem $app, "$app\old-version" -ErrorAction SilentlyContinue | Select-Object FullName, Length, LastWriteTime | Format-Table -AutoSize
    "$SafetyLog has:"
    Get-Content $SafetyLog -ErrorAction SilentlyContinue
}

function Start-Safety {
    <# .SYNOPSIS
    Starts the task, and waits for the line that it leaves in its log. #>
    $before = @(Get-Content $SafetyLog -ErrorAction SilentlyContinue).Count
    [void](Start-ScheduledTask $safety)
    [void](Wait-For "a line of the safety task" { @(Get-Content $SafetyLog -ErrorAction SilentlyContinue).Count -gt $before })
    Get-Content $SafetyLog | Select-Object -Skip $before
}

function Test-NothingComesBetween {
    <# .SYNOPSIS
    A setup is held while it replaces the files: neither another one nor the safety task touches them. #>
    Assert (Test-Path "$app\old-version") "the setup is held in the middle"
    $parts = @(Get-ChildItem "$app\old-version" -Name)
    Assert ((Get-SetupCode $Next "second.log") -ne 0) "a second setup ends at once"
    Assert (Select-String "currently running" "second.log" -Quiet) "its log says why"
    $said = Start-Safety
    Assert ("$said" -like "*A setup runs, so nothing was done.*") "the safety task keeps away, and says why: $said"
    Assert ([bool](Get-Task $safety)) "the safety task comes again"
    Assert (-not (Test-TasksAreOn)) "the tasks are still off"
    Assert (-not (Compare-Object $parts @(Get-ChildItem "$app\old-version" -Name))) "the old version is still kept"
}

function Test-EndedSetup {
    try {
        [void](Start-Process $Next -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$PWD\cut-off.log`"")
        [void](Wait-For "the files to be replaced" { Test-Path "$app\old-version" })
        Get-Setups | ForEach-Object { [void][Native.Held]::NtSuspendProcess($_.Handle) }
        Test-NothingComesBetween
        Get-Setups | Stop-Process -Force
        [void](Wait-For "the end of the setup" { @(Get-Setups).Count -eq 0 })
        Assert (-not (Test-TasksAreOn)) "a setup that was ended could not turn the tasks on"
        Start-Safety
        [void](Wait-For "the tasks" { (Test-TasksAreOn) -and -not (Get-ScheduledTask $safety -ErrorAction SilentlyContinue) })
        Assert-Tasks "a setup that was ended"
        Assert-Works "99.0.0" "a setup that was ended"
    } catch {
        Show-Safety | Out-String -Width 400 | Write-Host
        throw
    } finally {
        Copy-Item $SafetyLog . -ErrorAction SilentlyContinue
    }
}
