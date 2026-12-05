@echo off
rem Start SC Shaker with no console window. It shows an icon in the notification
rem area; starting it again opens the control page of the copy already running.
rem
rem Settings, certificates, recordings and the log live in the shared data folder
rem (%LOCALAPPDATA%\SC Shaker\data), the same one the installed app uses. Files from
rem an older clone are moved there on the first start.
rem
rem Python packages live under %USERPROFILE%\.sc-shaker, outside this folder, so
rem this folder can be moved. They are installed on the first start and again
rem whenever shaker\requirements.txt changes.
setlocal
set "VENV=%USERPROFILE%\.sc-shaker\venv"
set "REQ=%~dp0shaker\requirements.txt"
if /i "%~1"=="--setup" goto :setup

fc /b "%REQ%" "%VENV%\installed.txt" >nul 2>&1
if errorlevel 1 start "SC Shaker setup" /wait cmd /c ""%~f0" --setup"
if not exist "%VENV%\Scripts\pythonw.exe" exit /b 1
cd /d "%~dp0"
start "" "%VENV%\Scripts\pythonw.exe" -m shaker %*
exit /b 0

:setup
echo Setting up SC Shaker. This takes about a minute and only happens on the
echo first start or after an update.
echo.
if not exist "%VENV%\Scripts\python.exe" python -m venv "%VENV%"
if errorlevel 1 goto :fail
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt" -r "%REQ%"
if errorlevel 1 goto :fail
copy /y "%REQ%" "%VENV%\installed.txt" >nul
exit /b 0

:fail
echo.
echo Setup failed. Python 3.11 or newer must be installed and on PATH.
pause
exit /b 1
