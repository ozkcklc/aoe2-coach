@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
venv\Scripts\python main.py
if errorlevel 1 (pause) else (timeout /t 30)
