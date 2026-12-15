@echo off
setlocal
cd /d "%~dp0.."
python -X utf8 plugin\prepare.py || exit /b 1
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%i\VC\Auxiliary\Build\vcvars64.bat"
)
where cl.exe >nul || exit /b 1
rc /nologo /fo work\previews.res work\previews.rc || exit /b 1
cl /nologo /std:c++17 /utf-8 /EHsc /MT /O2 /W4 /DUNICODE /D_UNICODE /Iwork /LD plugin\motionpack.cpp work\previews.res /Fo:work\motionpack.obj /Fe:work\MotionPack.aux2 /link /IMPLIB:work\MotionPack.lib /DYNAMICBASE /NXCOMPAT user32.lib gdi32.lib gdiplus.lib shlwapi.lib || exit /b 1
cl /nologo /std:c++17 /utf-8 /EHsc /MT /O2 /W4 /DUNICODE /D_UNICODE /Iwork plugin\host_test.cpp /Fo:work\host_test.obj /Fe:work\host_test.exe /link user32.lib gdi32.lib || exit /b 1
work\host_test.exe
