@echo off
REM Run the whole fman_unittest suite in two phases. Tests named *_test.py each
REM get their own process because their QApplication state must not leak between
REM modules. Does not run fman_integrationtest.
setlocal EnableDelayedExpansion
for %%I in ("%~dp0..") do set ROOT=%%~fI
set "TESTROOT=%ROOT%\src\unittest\python\"
set PYTHONPATH=%ROOT%\src\main\python;%ROOT%\src\unittest\python;%ROOT%\src\main\resources\base\Plugins\Core
echo Running unit test suite: test*.py
call "%~dp0unittest_with_timeout.bat" discover -v -s "%ROOT%\src\unittest\python" -t "%ROOT%\src\unittest\python" -p "test*.py" 2>&1
set "TESTRESULT=%ERRORLEVEL%"
echo Running unit test suite: *_test.py (isolated QApplication per module)
for /R "%ROOT%\src\unittest\python" %%F in (*_test.py) do (
	set "MODULE=%%F"
	set "MODULE=!MODULE:%TESTROOT%=!"
	set "MODULE=!MODULE:\=.!"
	set "MODULE=!MODULE:.py=!"
	echo Running test module: !MODULE!
	call "%~dp0unittest_with_timeout.bat" -v !MODULE!
	if errorlevel 1 set "TESTRESULT=1"
)
exit /b %TESTRESULT%
