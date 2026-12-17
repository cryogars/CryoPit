@echo off
rem Double-click to install CryoPit on Windows. The first time, Windows may say
rem it protected your PC: choose "More info", then "Run anyway".
rem
rem Safe to run again (to repair or after an update). It finds Python 3.11 to
rem 3.14, creates CryoPit's own environment (.venv), installs the pinned
rem packages (needs internet this once) and puts "Start CryoPit" and "Back up
rem CryoPit" in the CryoPit folder. It never touches CryoPit's data: CryoPit
rem keeps that in %USERPROFILE%\CryoPit-data (set CRYOPIT_DATA_DIR in .env to
rem keep it elsewhere) and creates the folder the first time it starts.
setlocal EnableExtensions EnableDelayedExpansion
for %%I in ("%~dp0..\..") do set "APP=%%~fI"
rem !APP! rather than %APP% in messages: a path with & or ( still prints.
echo Installing CryoPit in !APP!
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
rem Loading the app is the final check; it also says where the data will be.
pushd "%APP%" & "%APP%\.venv\Scripts\python.exe" -c "import cryopit.web; from cryopit.config import DATA_DIR; print(DATA_DIR)" > "%TEMP%\cryopit-data-dir.txt" & set "RC=!errorlevel!" & popd
if not "!RC!"=="0" goto failed
set /p DATA=<"%TEMP%\cryopit-data-dir.txt"
del "%TEMP%\cryopit-data-dir.txt" >nul 2>&1

rem 3. Start and Back up, each written from cryopit\launchers\<its name>.bat.template.
rem    They run CryoPit from the folder they sit in. Written as new files with
rem    type, not copy: a copy keeps the download's mark, and Windows would then
rem    show a security warning each time Start is opened.
for %%T in ("Start CryoPit" "Back up CryoPit") do (
  type "%APP%\cryopit\launchers\%%~T.bat.template" > "%APP%\%%~T.bat" || goto failed
)
echo.
echo CryoPit is installed. In the CryoPit folder:
echo   Start CryoPit      starts CryoPit and opens it in your browser
echo   Back up CryoPit    saves all of CryoPit's data to one verified ZIP
echo Your data is kept in !DATA!
start "" explorer "%APP%"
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
