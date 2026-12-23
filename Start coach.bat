@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
if not exist "venv\Scripts\python.exe" goto not_installed
"venv\Scripts\python.exe" main.py
if errorlevel 1 (pause) else (timeout /t 30)
exit /b

:not_installed
echo The coach is not installed yet. Double-click Install.bat first.
pause
