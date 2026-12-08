$ErrorActionPreference = 'Stop'
$buildRoot = Join-Path ([IO.Path]::GetTempPath()) ('ohm-generator-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($buildRoot)

Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'ohm_generator.py') -Destination $buildRoot
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'ohm') -Destination $buildRoot -Recurse
python -m venv (Join-Path $buildRoot 'venv')
if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python build environment.' }
$builder = Join-Path $buildRoot 'venv\Scripts\python.exe'
& $builder -m pip install -r (Join-Path $PSScriptRoot 'requirements-build.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not install PyInstaller.' }

$options = @(
    '--noconfirm', '--clean', '--windowed', '--onefile', '--name', 'OHM-Generator',
    '--distpath', (Join-Path $buildRoot 'dist'), '--workpath', (Join-Path $buildRoot 'build'),
    '--specpath', $buildRoot, (Join-Path $buildRoot 'ohm_generator.py')
)
& $builder -m PyInstaller @options
if ($LASTEXITCODE -ne 0) { throw 'Could not build OHM-Generator.' }

$executable = Join-Path $PSScriptRoot 'OHM-Generator.exe'
Copy-Item -LiteralPath (Join-Path $buildRoot 'dist\OHM-Generator.exe') -Destination $executable -Force
Write-Output $executable
