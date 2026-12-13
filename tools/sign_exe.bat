@echo off
REM Sign a single exe via the XIDA network-share handshake (reuses release-tool PreSigner).
REM Usage: sign_exe.bat <path-to-exe>
REM Not usable as a Tickets Watcher command: needs the exe path argument, and the signing wait (1800s) equals the watcher timeout.
REM ponytail: signing params hardcoded here, the only copy in this repo
REM           (publish_settings.ini has no [PreSigning]: the build signs before upload).
REM PreSigner's default timeout of 300s is too short: the signing service has
REM returned fman.exe at ~5min01s, i.e. right at the boundary. 1800s instead.
setlocal

REM PreSigner verifies the signer via Windows PowerShell 5.1 (Get-AuthenticodeSignature).
REM Launched from a PowerShell 7 parent, the inherited PSModulePath points at PS7
REM module dirs, and 5.1 then fails to load Microsoft.PowerShell.Security - the
REM signer check silently returns None and the poll loop waits out the whole
REM timeout. Clearing it lets 5.1 fall back to its own defaults.
set "PSModulePath="
if "%~1"=="" (
    echo ERROR: no exe path given. Usage: sign_exe.bat ^<path-to-exe^>
    exit /b 1
)
if not exist "%~1" (
    echo ERROR: exe not found: %~1
    exit /b 1
)

cd /d D:\GIT\BenjaminKobjolke\release-tool
call uv run python -c "from release_tool.pre_signer import PreSigner,PreSignConfig; from pathlib import Path; PreSigner(PreSignConfig(enabled=True, expected_signer='XIDA GmbH', network_path=r'//XIDA-SERVER/SigningExecutables/', network_path_signed=r'//XIDA-SERVER/SigningExecutables/signed', timeout=1800)).process(Path(r'%~1'))"
if errorlevel 1 (
    echo ERROR: signing failed for %~1
    exit /b 1
)
echo Signed: %~1
endlocal
exit /b 0
