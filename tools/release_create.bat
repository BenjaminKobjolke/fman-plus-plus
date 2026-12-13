@echo off
setlocal
REM An internal test build must not replace the public download (publish_release.bat).
for %%A in (%*) do if /i "%%~A"=="--internal" set "FMAN_RELEASE_INTERNAL=1"
cd /d D:\GIT\BenjaminKobjolke\release-tool
call uv run python -m release_tool create "%~dp0release_create.ini" --project-root "%~dp0.." --yes %*
set "RELEASE_EXIT_CODE=%ERRORLEVEL%"
cd /d "%~dp0"
endlocal & exit /b %RELEASE_EXIT_CODE%
