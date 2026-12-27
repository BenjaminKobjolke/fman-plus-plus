@echo off
REM Sign one executable with the shared XIDA remote signing profile.
REM Usage: sign_exe.bat <path-to-exe>
REM RELEASE_TOOL_DIR sets the release-tool checkout. Default: next to the fman checkout.
setlocal DisableDelayedExpansion

if "%~1"=="" (
    >&2 echo ERROR: no exe path given. Usage: sign_exe.bat ^<path-to-exe^>
    exit /b 1
)
set "EXE_PATH=%~f1"
if not exist "%EXE_PATH%" goto missing_exe
if exist "%EXE_PATH%\" goto missing_exe

if not defined RELEASE_TOOL_DIR set "RELEASE_TOOL_DIR=%~dp0..\..\release-tool"
pushd "%RELEASE_TOOL_DIR%" || (
    >&2 echo ERROR: cannot enter release-tool checkout "%RELEASE_TOOL_DIR%"; set RELEASE_TOOL_DIR
    exit /b 1
)

REM Signer verification uses Windows PowerShell 5.1, which needs its own module path.
set "PSModulePath="
call uv run python -m release_tool sign "%EXE_PATH%" "xida remote"
set "SIGN_RESULT=%ERRORLEVEL%"
popd

if "%SIGN_RESULT%"=="0" (
    echo Signed: "%EXE_PATH%"
) else (
    >&2 echo ERROR: signing failed for "%EXE_PATH%" with exit code %SIGN_RESULT%
)
endlocal & exit /b %SIGN_RESULT%

:missing_exe
>&2 echo ERROR: exe not found "%EXE_PATH%"
exit /b 1
