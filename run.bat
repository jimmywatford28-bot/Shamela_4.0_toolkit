@echo off
rem ============================================================================
rem  shamela editor - start the local server and open the interface   (Windows)
rem
rem    run.bat                                  auto-detect the library
rem    run.bat --app-home C:\shamela            the folder holding database\master.db
rem    run.bat --port 9000 --host 0.0.0.0       reachable from a phone on the wifi
rem
rem  Which python matters for .bok files: the wheel access_parser must be inside
rem  that interpreter. This launcher picks, in this order:
rem    1. %SHAMELA_PYTHON%                        an explicit choice always wins
rem    2. .venv\Scripts\python.exe                a venv beside this file
rem    3. <app-home>\.venv\Scripts\python.exe     a venv beside database\
rem    4. py -3, then python                      whatever Windows has
rem  Java: %SHAMELA_JAVA%, then %JAVA_HOME%\bin\java.exe, then <app-home>\jre\bin,
rem  then java on PATH. Java 21 or newer is what the search-index tool needs.
rem ============================================================================
setlocal enableextensions enabledelayedexpansion
set "HERE=%~dp0"
set "APPHOME="
set "PYARGS="

rem ---- read --app-home out of the arguments --------------------------------
set "PREV="
for %%A in (%*) do (
    set "THIS=%%~A"
    if /I "!PREV!"=="--app-home" set "APPHOME=!THIS!"
    if /I "!THIS:~0,11!"=="--app-home=" set "APPHOME=!THIS:~11!"
    set "PREV=!THIS!"
)

rem ---- choose the python --------------------------------------------------
set "PY="
if defined SHAMELA_PYTHON if exist "%SHAMELA_PYTHON%" set "PY=%SHAMELA_PYTHON%"
if not defined PY if exist "%HERE%.venv\Scripts\python.exe" set "PY=%HERE%.venv\Scripts\python.exe"
if not defined PY if defined APPHOME if exist "%APPHOME%\.venv\Scripts\python.exe" set "PY=%APPHOME%\.venv\Scripts\python.exe"
if not defined PY (
    where py >nul 2>nul
    if not errorlevel 1 (
        set "PY=py"
        set "PYARGS=-3"
    )
)
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo error: python 3 was not found - install python 3.8+ from python.org
    echo        ^(tick "Add python to PATH" during the setup^)
    echo        or set SHAMELA_PYTHON to the full path of python.exe
    exit /b 1
)

rem ---- choose java (21+ is what the search-index tool needs) --------------
if not defined SHAMELA_JAVA if defined JAVA_HOME if exist "%JAVA_HOME%\bin\java.exe" set "SHAMELA_JAVA=%JAVA_HOME%\bin\java.exe"
if not defined SHAMELA_JAVA if defined APPHOME if exist "%APPHOME%\jre\bin\java.exe" set "SHAMELA_JAVA=%APPHOME%\jre\bin\java.exe"

rem ---- go ----------------------------------------------------------------
echo.
echo shamela editor - python: %PY% %PYARGS%
"%PY%" %PYARGS% "%HERE%tools\shamela_editor.py" %*
if errorlevel 1 (
    echo.
    echo the editor stopped with an error - run:  run.bat --diagnose
    pause
)
endlocal
