@echo off
setlocal
where py.exe >nul 2>&1
if errorlevel 1 goto use_python
py -3 "%~dp0motionpack_gui.py"
goto finished
:use_python
python "%~dp0motionpack_gui.py"
:finished
if errorlevel 1 pause
