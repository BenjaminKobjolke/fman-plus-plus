@echo off
REM Upload the completed build to the website: target\fmanSetup.exe and
REM target\fmanPortable.zip go to /downloads/fman-plus-plus/ under these stable names.
REM Usage: publish_release.bat [previous-version]
REM   previous-version  the version online now; release-tool moves its files into
REM                     versions\<previous-version>\ before uploading. Default:
REM                     tools\previous_version.txt (written by release_create.bat).
REM release_create.bat calls it with no arguments as its Website publish gate, before
REM the tag is pushed. Run it by hand to retry a failed upload. It never prompts.
REM Needs tools\publish_settings.ini (copy publish_settings_example.ini).
setlocal
set "ROOT=%~dp0.."
set "SETTINGS=%~dp0publish_settings.ini"

if defined FMAN_RELEASE_INTERNAL (
    echo Skipping website upload: internal test build.
    exit /b 0
)

if not exist "%SETTINGS%" (
    echo ERROR: %SETTINGS% is missing. Copy tools\publish_settings_example.ini to it.
    exit /b 1
)

set "PREV=%~1"
if not defined PREV if exist "%~dp0previous_version.txt" for /f "usebackq delims=" %%V in ("%~dp0previous_version.txt") do set "PREV=%%V"
if not defined PREV (
    echo ERROR: previous online version unknown. Pass it as the first argument.
    exit /b 1
)

REM Same pair as [GitHubRelease] assets in release_create.ini and github_release.bat.
set "SETUP=%ROOT%\target\fmanSetup.exe"
set "PORTABLE=%ROOT%\target\fmanPortable.zip"
REM Both are checked before the first upload, so a missing one cannot leave half a pair online.
for %%F in ("%SETUP%" "%PORTABLE%") do if not exist "%%~F" (
    echo ERROR: build output not found: %%~F
    exit /b 1
)

set "LABEL=unknown"
if exist "%ROOT%\target\release_version.txt" for /f "usebackq delims=" %%L in ("%ROOT%\target\release_version.txt") do set "LABEL=%%L"
echo Uploading %LABEL% to the website (previous online: %PREV%)

REM One file per release-tool call. The second call finds versions\<PREV>\ already
REM created by the first and asks "Overwrite? [y/N]"; the piped y answers it. The
REM first call asks nothing and ignores the y.
cd /d D:\GIT\BenjaminKobjolke\release-tool
call :upload "%SETUP%" && call :upload "%PORTABLE%"
set "RESULT=%ERRORLEVEL%"
cd /d "%~dp0"
endlocal & exit /b %RESULT%

:upload
echo y| uv run python -m release_tool "%~1" "%SETTINGS%" --previous-version "%PREV%" --verbose
set "UPLOAD_RESULT=%ERRORLEVEL%"
if not "%UPLOAD_RESULT%"=="0" echo ERROR: website upload failed for %~nx1
exit /b %UPLOAD_RESULT%
