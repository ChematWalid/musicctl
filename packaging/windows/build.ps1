<#
.SYNOPSIS
Builds dist/musicctl-VERSION-windows-setup.exe: the window, the command and the Python that it needs.
.DESCRIPTION
Needs uv, cargo and Inno Setup 6. Everything is packed as one folder, not as one file: that starts faster, and virus
scanners suspect it less often. The helpers are in it as files, because the Python of spotDL runs them.
.PARAMETER Next
Also build two for the tests in build/next: setup.exe, the same as version 99.0.0, so that it is newer than whatever is
installed, and setup-large-text.exe, whose pages look as on a screen at 150 %.
#>
param([switch]$Next)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "../..")
function Invoke-Checked { & $args[0] @($args | Select-Object -Skip 1); if ($LASTEXITCODE) { throw "$($args[0]) ended with $LASTEXITCODE" } }

$version = uv run --no-project python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])'
$target = if ($env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR } else { "gui/target" }
Push-Location gui
Invoke-Checked cargo build --release --locked
Pop-Location
$window = (Resolve-Path "$target/release/musicctl-gui.exe").Path

Invoke-Checked uv run --group windows pyinstaller --noconfirm --clean --log-level WARN --name musicctl `
    --distpath build/windows --workpath build/pyinstaller --specpath build `
    --icon "$window,0" --collect-submodules musicctl --collect-data musicctl `
    --add-data "$PWD/musicctl/helpers;musicctl/helpers" `
    --add-data "$PWD/musicctl/themes/ready;musicctl/themes/ready" packaging/windows/start.py
$folder = "build/windows/musicctl"
Copy-Item $window $folder
Copy-Item LICENSE "$folder/LICENSE.txt"
Invoke-Checked uv run --group windows python packaging/windows/licences.py > "$folder/THIRD-PARTY-LICENSES.txt"
Invoke-Checked "$folder/musicctl.exe" --version

$compiler = Get-Command iscc -ErrorAction SilentlyContinue
$compiler = if ($compiler) { $compiler.Source } else { "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe" }
if ($Next) {
    Invoke-Checked $compiler /Qp /DVersion=99.0.0 /Obuild/next /Fsetup packaging/windows/musicctl.iss
    Invoke-Checked $compiler /Qp "/DVersion=$version" /DLargeText /Obuild/next /Fsetup-large-text packaging/windows/musicctl.iss
}
Invoke-Checked $compiler /Qp "/DVersion=$version" packaging/windows/musicctl.iss
Get-Item "dist/musicctl-$version-windows-setup.exe"
