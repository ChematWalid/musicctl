<#
.SYNOPSIS
Builds dist/tarab-VERSION-windows-setup.exe: the window, the command and the Python that it needs.
.DESCRIPTION
Needs uv, cargo and Inno Setup 6. Everything is packed as one folder, not as one file: that starts faster, and virus
scanners suspect it less often. Both programs are there under their former names too: tasks, shortcuts and the update
of 0.4.2 start them. The helpers are in it as files, because the Python of spotDL runs them.
.PARAMETER Next
Build version 99.0.0 instead, for the tests: it is newer than whatever is installed. The version in the sources is as
before afterwards.
.PARAMETER LargeText
Also build build/large-text/setup.exe for the tests, whose pages look as on a screen at 150 %.
#>
param([switch]$Next, [switch]$LargeText)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "../..")
function Invoke-Checked { & $args[0] @($args | Select-Object -Skip 1); if ($LASTEXITCODE) { throw "$($args[0]) ended with $LASTEXITCODE" } }

function Get-SourceVersion { uv run --no-project python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])' }
function Set-SourceVersion([string]$To) { Invoke-Checked uv run --no-project python $PSScriptRoot/../set_version.py $To }

$present = Get-SourceVersion
$version = if ($Next) { "99.0.0" } else { $present }
$target = if ($env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR } else { "gui/target" }
Set-SourceVersion $version
try {
    Push-Location gui
    Invoke-Checked cargo build --release --locked
    Pop-Location
    $window = (Resolve-Path "$target/release/tarab-gui.exe").Path

    Invoke-Checked uv run --group windows pyinstaller --noconfirm --clean --log-level WARN --name tarab `
        --distpath build/windows --workpath build/pyinstaller --specpath build `
        --icon "$window,0" --collect-submodules tarab --collect-data tarab --hidden-import musicctl `
        --add-data "$PWD/tarab/helpers;tarab/helpers" `
        --add-data "$PWD/tarab/themes/ready;tarab/themes/ready" packaging/windows/start.py
    $folder = "build/windows/tarab"
    Copy-Item $window $folder
    Copy-Item $window "$folder/musicctl-gui.exe"
    Copy-Item "$folder/tarab.exe" "$folder/musicctl.exe"
    Copy-Item LICENSE "$folder/LICENSE.txt"
    Invoke-Checked uv run --group windows python packaging/windows/licences.py > "$folder/THIRD-PARTY-LICENSES.txt"
    Invoke-Checked "$folder/tarab.exe" --version
    Invoke-Checked "$folder/musicctl.exe" --version

    $compiler = Get-Command iscc -ErrorAction SilentlyContinue
    $compiler = if ($compiler) { $compiler.Source } else { "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe" }
    if ($LargeText) {
        Invoke-Checked $compiler /Qp "/DVersion=$version" /DLargeText /Obuild/large-text /Fsetup packaging/windows/tarab.iss
    }
    Invoke-Checked $compiler /Qp "/DVersion=$version" packaging/windows/tarab.iss
} finally {
    Set-SourceVersion $present
}
Get-Item "dist/tarab-$version-windows-setup.exe"
