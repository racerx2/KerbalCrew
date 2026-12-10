@echo off
setlocal
cd /d "%~dp0"
title KerbalCrew builder

rem Double-click: opens the builder window.
rem With options (for example --ksp "D:\Games\Kerbal Space Program"): builds in this console window.

if not exist "runtime\pythonw.exe" (
  echo The runtime folder is missing. Unzip the whole download first ^(right-click the zip, Extract All^),
  echo then run "KerbalCrew Builder.bat" from the unzipped folder.
  pause
  exit /b 1
)

if "%~1"=="" (
  start "" "runtime\pythonw.exe" -E -s -X utf8 kerbalcrew_gui.py
  exit /b 0
)

"runtime\python.exe" -E -s -X utf8 build_kerbalcrew.py %*
set "ERR=%ERRORLEVEL%"
echo.
pause
exit /b %ERR%
