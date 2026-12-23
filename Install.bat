@echo off
setlocal
title AoE2 Coach - installation
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
chcp 65001 >nul

echo.
echo  AoE2 Coach - installation
echo  =========================
echo  This will:
echo    1. Install Python 3.12 and ffmpeg with winget, if you do not have them
echo       (this accepts their license terms on your behalf)
echo    2. Install the Python packages in this folder
echo    3. Create icons from your own copy of the game, and the speech files
echo.
echo  It needs an internet connection and about 1 GB of free space.
echo  You can run it again at any time. It continues where it stopped.
echo.
echo  Press any key to start, or close this window to cancel.
pause >nul

echo.
echo [1/5] Python 3.12
call :find_python
if defined PY goto python_ok
call :need_winget Python || goto failed
call winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
call :find_python
if defined PY goto python_ok
echo.
echo  Python 3.12 was not found after the installation.
echo  Restart the PC and run Install.bat again, or install it from https://www.python.org/downloads/
goto failed
:python_ok
echo  OK

echo.
echo [2/5] ffmpeg
set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links"
where ffmpeg >nul 2>nul && goto ffmpeg_ok
call :need_winget ffmpeg || goto failed
call winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
where ffmpeg >nul 2>nul && goto ffmpeg_ok
echo.
echo  ffmpeg was not found after the installation.
echo  Restart the PC and run Install.bat again.
goto failed
:ffmpeg_ok
echo  OK

echo.
echo [3/5] Python packages (this can take a few minutes)
if exist "venv\Scripts\python.exe" goto venv_ok
%PY% -m venv venv
if errorlevel 1 goto failed
:venv_ok
"venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
echo  OK

echo.
echo [4/5] Icons from the game
"venv\Scripts\python.exe" make_icons.py >nul
if errorlevel 1 goto no_game
"venv\Scripts\python.exe" make_units.py
if errorlevel 1 goto no_game
echo  OK

echo.
echo [5/5] Speech files (about 1,300 the first time, so this takes a while)
set TRIES=0
:sounds
set /a TRIES+=1
"venv\Scripts\python.exe" generate_sounds.py
if not errorlevel 1 goto done
if %TRIES% LSS 3 goto sounds
echo.
echo  Some speech files are still missing. Check your internet connection and run Install.bat again.
goto failed

:done
echo.
echo  =========================
echo  Finished. Double-click "Start coach.bat" to start the coach.
echo.
pause
exit /b 0

:no_game
echo.
echo  The icons could not be created. Age of Empires II: Definitive Edition must be installed through Steam.
goto failed

:failed
echo.
echo  The installation is NOT finished. Read the message above, and run Install.bat again when it is fixed.
echo.
pause
exit /b 1

:find_python
set "PY="
py -3.12 -c "" >nul 2>nul && set "PY=py -3.12" && exit /b 0
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%ProgramFiles%\Python312\python.exe" set PY="%ProgramFiles%\Python312\python.exe"
exit /b 0

:need_winget
where winget >nul 2>nul && exit /b 0
echo.
echo  %1 is missing, and winget was not found on this PC, so it must be installed by hand.
echo  See "Manual installation" in README.md.
exit /b 1
