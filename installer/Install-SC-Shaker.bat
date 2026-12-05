@echo off
rem Install SC Shaker: double-click this file. It fetches the installer script
rem of the latest release from GitHub and runs it, so this file never goes
rem stale. Running it again repairs or upgrades the installed copy.
rem
rem   Install-SC-Shaker.bat                        the latest release's install.ps1
rem   Install-SC-Shaker.bat <path or URL> [args]   that install.ps1 instead (for
rem                                                testing); further arguments are
rem                                                passed to it, e.g. -Source <zip>
setlocal
rem Run from a PowerShell 7 window, this would hand Windows PowerShell 7's
rem module folders; an empty value makes it use its own.
set "PSModulePath="
set "SC_PS1_URL=https://github.com/poxin13/sc-shaker/releases/latest/download/install.ps1"
set "SC_PS1=%TEMP%\sc-shaker-install.ps1"
set "SC_LOCAL="
set "SC_ARGS="

if "%~1"=="" goto :fetch
set "SC_FIRST=%~1"
if "%SC_FIRST:~0,1%"=="-" goto :collect
if /i "%SC_FIRST:~0,7%"=="http://" goto :url
if /i "%SC_FIRST:~0,8%"=="https://" goto :url
set "SC_LOCAL=1"
set "SC_PS1=%~f1"
shift
goto :collect
:url
set "SC_PS1_URL=%~1"
shift

rem Everything else goes to install.ps1, each argument quoted.
:collect
if "%~1"=="" goto :fetch
set SC_ARGS=%SC_ARGS% "%~1"
shift
goto :collect

:fetch
if defined SC_LOCAL goto :run
echo Downloading the SC Shaker installer...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference = 'Stop'; [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12; $c = New-Object Net.WebClient; $c.Headers['User-Agent'] = 'sc-shaker/installer'; $c.DownloadFile($env:SC_PS1_URL, $env:SC_PS1)"
if not "%errorlevel%"=="0" goto :nodownload

rem Any exit code but 0 is a failure (PowerShell's own errors can be negative).
:run
powershell -NoProfile -ExecutionPolicy Bypass -File "%SC_PS1%" %SC_ARGS%
if not "%errorlevel%"=="0" goto :failed
exit /b 0

:nodownload
echo.
echo Could not download the SC Shaker installer from GitHub. Check your internet
echo connection, then double-click Install-SC-Shaker.bat again.
pause
exit /b 1

:failed
echo.
echo SC Shaker was not installed. Read the message above, then double-click
echo Install-SC-Shaker.bat again.
pause
exit /b 1
