$ErrorActionPreference='Stop'
Set-Location "$PSScriptRoot\.."
$dist="$PWD\build\portable"
$python="$env:ProgramFiles\KiCad\10.0\bin\python.exe"
if (Test-Path $dist) { throw 'Use a clean build directory' }
New-Item -ItemType Directory "$dist\bin","$dist\src","$dist\soldering\solder-helper","$dist\soldering\demo"
Copy-Item -Recurse assets,examples,native $dist
Copy-Item src\*.py "$dist\src"
Copy-Item windows\windows_check.py "$dist\src"
$version=(Get-Content VERSION -Raw).Trim()
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid VERSION' }
Copy-Item VERSION,LICENSE,LICENSE-CC-BY-4.0.txt,gui.py,grid.py,grid2.py,assist.py,docs\WINDOWS.md $dist
Copy-Item soldering\solder.html,soldering\solder-projects.js "$dist\soldering"
Copy-Item soldering\demo\divider.solder.js "$dist\soldering\demo"
Copy-Item soldering\solder-helper\export_board.py "$dist\soldering\solder-helper"
git rev-parse HEAD | Set-Content -Encoding ascii "$dist\revision.txt"
Push-Location windows
windres app.rc -O coff -o ..\build\utf8.o
if ($LASTEXITCODE) {throw 'windres'}
Pop-Location
foreach ($target in 'grid','grid2','anneal','microstrip','view3d','launcher') {
  $src="native\$target.cpp"
  $dest="$dist\bin\$target.exe"
  $extra=@()
  if ($target -eq 'grid2') { $extra=@('-DGRID2_FAST','-DGRID2_RELIEF') }
  if ($target -eq 'view3d') { $extra=@('-shared','-Wl,--export-all-symbols'); $dest="$dist\bin\view3d.dll" }
  if ($target -eq 'launcher') { $src='windows\launcher.cpp'; $extra=@('-municode','-mwindows'); $dest="$dist\PCB Assist.exe" }
  g++ -std=c++17 -O3 -static -s $src build\utf8.o @extra -o $dest
  if ($LASTEXITCODE) {throw $target}
}
& $python -m pip install --disable-pip-version-check --only-binary=:all: --no-compile --target "$dist\src" pycairo==1.29.1 scipy==1.15.3 numpy==2.2.6 PyQt6==6.10.0 PyQt6-Qt6==6.10.1 PyQt6-sip==13.10.2
if ($LASTEXITCODE) {throw 'Python packages'}
7z a -tzip build\PCB-Assist-Portable-x64.zip "$dist\*" -mx=3 -bso0
if ($LASTEXITCODE) {throw 'ZIP'}
$iscc="C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if (!(Test-Path $iscc)) {choco install innosetup --yes --no-progress}
& $iscc /Qp "/DAppRelease=$version" windows\setup.iss
if ($LASTEXITCODE) {throw 'Setup'}
