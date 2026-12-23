# Builds dist/musicctl-VERSION-windows-setup.exe: the window, the command and the Python that it needs.
# Needs uv, cargo and Inno Setup 6. Used by .github/workflows/windows-installer.yml.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "../..")
function Invoke-Checked { & $args[0] @($args | Select-Object -Skip 1); if ($LASTEXITCODE) { throw "$($args[0]) ended with $LASTEXITCODE" } }

$version = uv run --no-project python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])'
$target = if ($env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR } else { "gui/target" }
Push-Location gui
Invoke-Checked cargo build --release --locked
Pop-Location
$window = (Resolve-Path "$target/release/musicctl-gui.exe").Path

# One folder, not one file: that starts faster, and virus scanners suspect it less often.
# The helpers run in the Python of spotDL, so they have to be there as files.
Invoke-Checked uv run --group windows pyinstaller --noconfirm --clean --log-level WARN --name musicctl `
    --distpath build/windows --workpath build/pyinstaller --specpath build `
    --icon "$window,0" --collect-submodules musicctl --collect-data musicctl `
    --add-data "$PWD/musicctl/helpers;musicctl/helpers" packaging/windows/musicctl.py
$folder = "build/windows/musicctl"
Copy-Item $window $folder
Copy-Item LICENSE "$folder/LICENSE.txt"
Invoke-Checked "$folder/musicctl.exe" --version

$compiler = Get-Command iscc -ErrorAction SilentlyContinue
$compiler = if ($compiler) { $compiler.Source } else { "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe" }
Invoke-Checked $compiler /Qp "/DVersion=$version" packaging/windows/musicctl.iss
Get-Item "dist/musicctl-$version-windows-setup.exe"
