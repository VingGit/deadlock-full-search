@echo off
cd /d "%~dp0"
py -3 searchmod.py setup %*
if errorlevel 1 exit /b 1
py -3 searchmod.py install
if errorlevel 1 exit /b 1
pause
