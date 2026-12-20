@echo off
rem Double-click to install CryoPit on Windows. The first time, Windows may say
rem it protected your PC: choose "More info", then "Run anyway".
rem
rem Safe to run again (to repair or after an update). It finds Python 3.11 to
rem 3.14 (or uses CRYOPIT_PYTHON), creates CryoPit's own environment (.venv),
rem installs the pinned packages (needs internet this once) and puts "Start
rem CryoPit" and "Back up CryoPit" in the CryoPit folder. It never touches CryoPit's data: CryoPit
rem keeps that in %USERPROFILE%\CryoPit-data (set CRYOPIT_DATA_DIR in .env to
rem keep it elsewhere) and creates the folder the first time it starts.
rem CRYOPIT_NO_PAUSE=1 runs it unattended (CI): no pauses, no folder window.
setlocal EnableExtensions EnableDelayedExpansion
for %%I in ("%~dp0..\..") do set "APP=%%~fI"
rem !APP! rather than %APP% in messages: a path with & or ( still prints.
echo Installing CryoPit in !APP!
echo.

rem 1. The Python to build CryoPit's environment from. CRYOPIT_PYTHON, when set
rem    (in the environment, else in this CryoPit folder's .env as a line
rem    CRYOPIT_PYTHON=C:\full\path\python.exe), names it. It is used as given
rem    or the install stops; there is no fallback to searching, so a line this
rem    cannot read (spaces around =) stops it too. Otherwise the py launcher's
rem    3.12, then 3.13, 3.14, 3.11. 3.15+ is refused: the pinned packages have
rem    no ready-made Windows builds for it yet.
set "CP_PY=%CRYOPIT_PYTHON%"
set "CP_FROM=set in the environment"
if not defined CP_PY if exist "%APP%\.env" (
  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%APP%\.env") do if "%%A"=="CRYOPIT_PYTHON" set "CP_PY=%%~B"
  set "CP_FROM=set in %APP%\.env"
)
if not defined CP_PY if exist "%APP%\.env" findstr /r /c:"^[ 	]*CRYOPIT_PYTHON[ 	]*=[ 	]*[^ 	]" "%APP%\.env" >nul && goto pythonunreadable
if not defined CP_PY goto search
"%CP_PY%" -c "import sys" >nul 2>&1 || goto pythoncannotrun
"%CP_PY%" -c "import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,14)))" || goto pythonunsupported
set PYCMD="%CP_PY%"
goto havepython
:search
set "PYV="
where py >nul 2>&1 || goto nopython
for %%V in (3.12 3.13 3.14 3.11) do (
  if not defined PYV ( py -%%V -c "import sys" >nul 2>&1 && set "PYV=%%V" )
)
if not defined PYV goto nopython
set "PYCMD=py -%PYV%"
:havepython
%PYCMD% -c "import sys; print('Python:', sys.version.split()[0], 'at', sys.executable)"

rem 2. CryoPit's own environment and the pinned packages. One left half-made
rem    without pip by a failed attempt is rebuilt rather than reused; so, when
rem    CRYOPIT_PYTHON is set, is one built from any other Python, so changing
rem    that setting takes effect. SAME_PY asks Python itself, so links resolve
rem    to the real interpreter (the macOS/Linux installers run the same line).
set "SAME_PY=import os,sys,subprocess;r=subprocess.run([sys.argv[1],'-c','import os,sys;print(os.path.realpath(sys._base_executable))'],capture_output=True,text=True);sys.exit(0 if r.returncode==0 and os.path.normcase(r.stdout.strip())==os.path.normcase(os.path.realpath(sys.executable)) else 1)"
if exist "%APP%\.venv\Scripts\python.exe" (
  "%APP%\.venv\Scripts\python.exe" -m pip --version >nul 2>&1 || rmdir /s /q "%APP%\.venv"
)
if defined CP_PY if exist "%APP%\.venv\Scripts\python.exe" %PYCMD% -c "%SAME_PY%" "%APP%\.venv\Scripts\python.exe" || (echo Rebuilding CryoPit's environment from CRYOPIT_PYTHON. & rmdir /s /q "%APP%\.venv")
if not exist "%APP%\.venv\Scripts\python.exe" (
  %PYCMD% -m venv "%APP%\.venv" || goto failed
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
if not defined CRYOPIT_NO_PAUSE start "" explorer "%APP%"
if not defined CRYOPIT_NO_PAUSE pause
exit /b 0

:pythonunreadable
echo.
echo INSTALL STOPPED: CRYOPIT_PYTHON is set in !APP!\.env, but not as a line
echo CRYOPIT_PYTHON=C:\full\path\python.exe (no spaces around =).
echo Correct or remove that line and run this installer again.
if not defined CRYOPIT_NO_PAUSE pause
exit /b 1

:pythoncannotrun
echo.
echo INSTALL STOPPED: CRYOPIT_PYTHON (!CP_FROM!) is !CP_PY!, which cannot be run.
echo Correct or remove that setting and run this installer again.
if not defined CRYOPIT_NO_PAUSE pause
exit /b 1

:pythonunsupported
echo.
echo INSTALL STOPPED: CRYOPIT_PYTHON (!CP_FROM!) is not Python 3.11 to 3.14. It is:
"!CP_PY!" --version
echo Correct or remove that setting and run this installer again.
if not defined CRYOPIT_NO_PAUSE pause
exit /b 1

:nopython
echo.
echo INSTALL STOPPED: CryoPit needs Python 3.11 to 3.14.
echo Install Python 3.12 from https://www.python.org/downloads/windows/
echo (the 64-bit installer), then run this installer again.
if not defined CRYOPIT_NO_PAUSE pause
exit /b 1

:failed
echo.
echo INSTALL STOPPED: see the messages above. Check the internet connection
echo and that the CryoPit folder is not inside OneDrive.
if not defined CRYOPIT_NO_PAUSE pause
exit /b 1
