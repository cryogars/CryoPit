@echo off
rem Double-click to install CryoPit on Windows. The first time, Windows may say
rem it protected your PC: choose "More info", then "Run anyway".
rem
rem Safe to run again (to repair or after an update). It finds Python 3.11 to
rem 3.14, creates CryoPit's own environment (.venv), installs the pinned
rem packages (needs internet this once), creates %USERPROFILE%\CryoPit-data and
rem writes "Start CryoPit" and "Back up CryoPit" there. Data is never touched.
setlocal EnableExtensions EnableDelayedExpansion
for %%I in ("%~dp0..\..") do set "APP=%%~fI"
if defined CRYOPIT_DATA_HOME (set "DATA=%CRYOPIT_DATA_HOME%") else (set "DATA=%USERPROFILE%\CryoPit-data")
echo Installing CryoPit
echo   app:  %APP%
echo   data: %DATA%
echo.

rem 1. A supported Python: 3.12 first, then 3.13, 3.14, 3.11. 3.15+ is refused: the pinned packages
rem    have no ready-made Windows builds for it yet.
set "PYV="
where py >nul 2>&1 || goto nopython
for %%V in (3.12 3.13 3.14 3.11) do (
  if not defined PYV ( py -%%V -c "import sys" >nul 2>&1 && set "PYV=%%V" )
)
if not defined PYV goto nopython
echo Python: & py -%PYV% --version

rem 2. CryoPit's own environment and the pinned packages. One left half-made
rem    without pip by a failed attempt is rebuilt rather than reused.
if exist "%APP%\.venv\Scripts\python.exe" (
  "%APP%\.venv\Scripts\python.exe" -m pip --version >nul 2>&1 || rmdir /s /q "%APP%\.venv"
)
if not exist "%APP%\.venv\Scripts\python.exe" (
  py -%PYV% -m venv "%APP%\.venv" || goto failed
)
echo Installing packages (this needs internet the first time)...
"%APP%\.venv\Scripts\python.exe" -m pip install -q --upgrade pip || goto failed
"%APP%\.venv\Scripts\python.exe" -m pip install -q -r "%APP%\requirements.lock" || goto failed
pushd "%APP%" & "%APP%\.venv\Scripts\python.exe" -c "import cryopit.web" & set "RC=!errorlevel!" & popd
if not "!RC!"=="0" goto failed

rem 3 and 4. Data folder and launchers (rewritten each time; data untouched).
if not exist "%DATA%\exports" mkdir "%DATA%\exports"
if not exist "%DATA%\backups" mkdir "%DATA%\backups"
for %%T in ("Start CryoPit" "Back up CryoPit") do (
  powershell -NoProfile -Command "(Get-Content -Raw '%~dp0%%~T.bat.template').Replace('__APP__', $env:APP) | Set-Content -Encoding ASCII '%DATA%\%%~T.bat'" || goto failed
)
echo.
echo CryoPit is installed.
echo   Start it:   %DATA%\Start CryoPit.bat
echo   Back it up: %DATA%\Back up CryoPit.bat
start "" explorer "%DATA%"
pause
exit /b 0

:nopython
echo.
echo INSTALL STOPPED: CryoPit needs Python 3.11 to 3.14.
echo Install Python 3.12 from https://www.python.org/downloads/windows/
echo (the 64-bit installer), then run this installer again.
pause
exit /b 1

:failed
echo.
echo INSTALL STOPPED: see the messages above. Check the internet connection
echo and that the CryoPit folder is not inside OneDrive.
pause
exit /b 1
