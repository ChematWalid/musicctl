<#
.SYNOPSIS
The part of try.ps1 in which musicctl updates itself, from the GUI: first a broken file comes, then a setup that fails,
and at last the right one. releases.py stands in for GitHub.
.DESCRIPTION
try.ps1 loads it before it opens a GUI, because each GUI has to know the stand-in from its start.
#>
$Port = 48460
$Newer = "99.0.0"
$env:MUSICCTL_RELEASES = "http://127.0.0.1:$Port"
$Tour = Get-Content -Raw -Encoding UTF8 $PSScriptRoot/../../gui/click-through/update.json | ConvertFrom-Json

function Start-Releases([switch]$Broken) {
    <# .SYNOPSIS
    From now on $Newer is the newest release. #>
    $options = @("$PSScriptRoot/../releases.py", (Split-Path $Next), $Newer, $Port)
    if ($Broken) { $options += "--broken" }
    $said = "$PWD\releases-$(Get-Date -Format HHmmss)"
    $python = Get-Item "$env:RUNNER_TOOL_CACHE\Python\3.12.*\x64\python.exe" | Select-Object -Last 1
    $run = Start-Process $python.FullName -ArgumentList $options -WindowStyle Hidden -PassThru -RedirectStandardOutput "$said.log" -RedirectStandardError "$said-errors.log"
    [void]$run.Handle
    $why = @{ Last = "" }
    try {
        [void](Wait-For "the stand-in for GitHub" {
            if ($run.HasExited) { throw "The stand-in for GitHub ended with $($run.ExitCode)" }
            try { Invoke-RestMethod "$env:MUSICCTL_RELEASES/repos/ChematWalid/musicctl/releases/latest" -UseBasicParsing } catch { $why.Last = "$_"; $false }
        })
    } catch {
        Write-Host "Asked it: $($why.Last)"
        Get-Content "$said.log", "$said-errors.log" | Write-Host
        throw
    }
    $run
}

function Stop-Releases($Run) {
    Stop-Process $Run -Force
    $Run.WaitForExit()
}

function Start-WatchingWindows {
    <# .SYNOPSIS
    Remembers each black window and each question that comes up from now on. #>
    $watch = Start-Job {
        Add-Type @"
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Text;
public static class Screen {
    delegate bool Found(IntPtr window, IntPtr of);
    [DllImport("user32.dll")] static extern bool EnumWindows(Found found, IntPtr of);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassNameW(IntPtr window, StringBuilder name, int room);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowTextW(IntPtr window, StringBuilder text, int room);
    static readonly HashSet<string> Unwanted = new HashSet<string> { "ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "#32770" };
    public static List<string> Shown() {
        var lines = new List<string>();
        EnumWindows((window, _) => {
            var name = new StringBuilder(256);
            var text = new StringBuilder(256);
            GetClassNameW(window, name, name.Capacity);
            if (!IsWindowVisible(window) || !Unwanted.Contains(name.ToString())) return true;
            GetWindowTextW(window, text, text.Capacity);
            lines.Add(string.Format("{0} {1}: {2}", window, name, text));
            return true;
        }, IntPtr.Zero);
        return lines;
    }
}
"@
        $before = [Screen]::Shown()
        "watching"
        while ($true) {
            [Screen]::Shown() | Where-Object { $before -notcontains $_ }
            Start-Sleep -Milliseconds 30
        }
    }
    [void](Wait-For "the watch over the windows" { (Receive-Job $watch -Keep) -contains "watching" })
    $watch
}

function Assert-NoWindowCameUp($Watch) {
    $came = @(Receive-Job $Watch | Where-Object { $_ -ne "watching" } | Select-Object -Unique)
    Remove-Job $Watch -Force
    $came | Out-String | Write-Host
    Assert ($came.Count -eq 0) "no question and no black window came up"
}

function Invoke-Update {
    <# .SYNOPSIS
    Presses the buttons, and goes on in the GUI that is open afterwards. The log of the setup is kept in any case. #>
    $before = $script:window
    try {
        Invoke-Steps $Tour.update
        [void](Wait-For "the end of the GUI" { $before.HasExited })
        Join-Window "musicctl-gui"
    } finally {
        Get-ChildItem "$remembered\update" -Recurse -Filter *.log -ErrorAction SilentlyContinue |
            ForEach-Object { Copy-Item $_.FullName "update-$(Get-Date -Format HHmmss).log" }
    }
}

function Assert-Works([string]$Version, [string]$After) {
    <# .SYNOPSIS
    The files are those of $Version, whatever Windows lists. #>
    $command = & "$app\musicctl.exe" --version
    Assert ("$command".EndsWith(" $Version")) "the command is $Version after $After"
    Assert ((Get-Item "$app\musicctl-gui.exe").VersionInfo.ProductVersion -like "$Version*") "the GUI is $Version after $After"
}

function Assert-Installed([string]$Version, [string]$After) {
    Assert-Works $Version $After
    Assert ((Get-Version) -eq $Version) "Windows lists $Version after $After"
    Assert (@(Get-Process musicctl-gui).Count -eq 1) "one GUI is open after $After"
    Assert (@(Get-ChildItem $app -Filter "old-version*").Count -eq 0) "nothing of another version is left after $After"
    Assert ((Get-Process mpv).Id -eq $player) "the music went on during $After"
    Assert-Kept $After
}

function Test-BrokenFile([string]$Version) {
    $before = $script:window
    $releases = Start-Releases -Broken
    Invoke-Steps $Tour.broken
    Stop-Releases $releases
    Assert (-not $before.HasExited) "the GUI stays open for a broken file"
    Assert-Installed $Version "a broken file"
}

function Test-FailedSetup([string]$Version) {
    <# .SYNOPSIS
    The setup cannot write one file, when it has ended the old version already. #>
    Remove-Item "$app\LICENSE.txt" -Force
    [void](New-Item -ItemType Directory "$app\LICENSE.txt\in-the-way")
    Invoke-Update
    Invoke-Steps $Tour.failed
    Assert-Tasks "a failed update"
    Assert-Installed $Version "a failed update"
    Remove-Item "$app\LICENSE.txt" -Recurse -Force
}

function Test-UpdateByItself([string]$Version) {
    <# .SYNOPSIS
    From $Version, whose GUI is open, to $Newer. #>
    Test-BrokenFile $Version
    $releases = Start-Releases
    $watch = Start-WatchingWindows
    Test-FailedSetup $Version
    Invoke-Update
    Invoke-Steps $Tour.updated
    Wait-Shown "Pause"
    Assert-NoWindowCameUp $watch
    Stop-Releases $releases
    Assert-Tasks "an update from the GUI"
    Assert-TasksRun
    Assert-Installed $Newer "an update from the GUI"
}
