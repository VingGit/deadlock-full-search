@echo off
cd /d "%~dp0"
py -3 searchmod.py restore
if errorlevel 1 exit /b 1
pause
