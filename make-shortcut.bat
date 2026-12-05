@echo off
rem Put an "SC Shaker" shortcut on the Desktop that starts the app from this
rem folder. Run it again if this folder is ever moved.
rem
rem   make-shortcut.bat            Desktop shortcut
rem   make-shortcut.bat startup    also start SC Shaker when you sign in to Windows
rem
rem This is for a git clone. If you installed with Install-SC-Shaker.bat, the
rem installer made the shortcuts; use the "Start SC Shaker with Windows" switch at
rem the bottom of the control page instead.
setlocal
set "HERE=%~dp0"
set "WHERE=Desktop"
if /i "%~1"=="startup" set "WHERE=Startup"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath($env:WHERE); $p=Join-Path $d 'SC Shaker.lnk'; $s=(New-Object -ComObject WScript.Shell).CreateShortcut($p); $s.TargetPath=$env:HERE+'run-shaker.bat'; $s.WorkingDirectory=$env:HERE; $s.IconLocation=$env:HERE+'shaker\static\shaker.ico'; $s.WindowStyle=7; $s.Description='Start SC Shaker, or open its control page if it is already running'; $s.Save(); Write-Host ('Created ' + $p)"
