@echo off
REM Run the whole fman_unittest suite. The phases live in run_tests.py, which
REM streams the output, saves all of it to tmp\run_tests.log and ends with a
REM summary of what failed. Does not run fman_integrationtest.
setlocal
REM Tickets Watcher starts this with its own venv first on PATH. Drop it so it
REM does not leak into child processes; fman's tests run on the project .venv.
if defined VIRTUAL_ENV call set "PATH=%%PATH:%VIRTUAL_ENV%\Scripts;=%%"
set "VIRTUAL_ENV="
call "%~dp0find_build_python.bat"
if errorlevel 1 exit /b 1
"%FMAN_PYTHON%" "%~dp0run_tests.py"
exit /b %ERRORLEVEL%
