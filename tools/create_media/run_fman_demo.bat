@echo off
REM Launch fman in demo mode for the automated-application-screenshots tool.
REM Not a Tickets Watcher command: started by the recording tool with 4 arguments; the demo 9 log writer uses start without /wait on purpose.
REM `python build.py run` (fbs) does not forward CLI args, so we launch the
REM main module directly the way fbs run does: PYTHONPATH=src\main\python.
REM
REM The tool starts this via `uv run`, which puts ITS virtualenv first on PATH
REM (that venv has neither fbs_runtime nor PyQt5). Drop it and run fman's own
REM .venv (tools\find_build_python.bat). Override with FMAN_PYTHON.
REM Args from the tool: %1=demo id  %2=port  %3=width  %4=height
setlocal enabledelayedexpansion
set "FMAN_UI_PLUGIN_UPDATE_FIXTURES="
set "FMAN_UI_PLUGIN_UPDATE_MANIFEST="
set "FMAN_MANUAL_SYNC_PROFILE="
set "ISOLATED_PROFILE="
set "FRESH_ACCOUNT_DEMO="
if "%1"=="73" set "FRESH_ACCOUNT_DEMO=1"
if "%1"=="74" set "FRESH_ACCOUNT_DEMO=1"
if defined VIRTUAL_ENV call set "PATH=%%PATH:%VIRTUAL_ENV%\Scripts;=%%"
set "VIRTUAL_ENV="
call "%~dp0..\find_build_python.bat"
if errorlevel 1 exit /b 1
cd /d "%~dp0..\.."
set "PYTHONPATH=%CD%\src\main\python"
if "%1"=="68" set "FMAN_LOCK_DEMO_HELPER=%CD%\tools\create_media\demo_lock_file.ps1"
if "%1"=="69" set "FMAN_LOCK_DEMO_HELPER=%CD%\tools\create_media\demo_lock_file.ps1"
if "%1"=="60" goto COMMAND_ERROR_RECORDING
REM Not %TEMP%: its path holds the Windows user name, and the Move, Copy and
REM Pack prompts show the scratch path on camera. Override with FMAN_DEMO_SCRATCH.
if not defined FMAN_DEMO_SCRATCH set "FMAN_DEMO_SCRATCH=D:\fman-demo"
if "%1"=="70" (
	call :ISOLATED_RECORDING fman-windows-menu menu %1 %2 %3 %4
	exit /b !ERRORLEVEL!
)
if "%1"=="72" (
	call :ISOLATED_RECORDING fman-item-colors item-colors %1 %2 %3 %4
	exit /b !ERRORLEVEL!
)
if "%1"=="73" (
	call :ISOLATED_RECORDING fman-manual-sync manual-sync %1 %2 %3 %4
	exit /b !ERRORLEVEL!
)
if "%1"=="74" (
	call :ISOLATED_RECORDING fman-describe-changes describe-changes %1 %2 %3 %4
	exit /b !ERRORLEVEL!
)
:RECORD
REM The tour chapters are ids 3-7 (TOUR_CHAPTERS in demo_scripts_tour.py,
REM "group": "tour" in fman.json).
set "IS_TOUR="
if %1 GEQ 3 if %1 LEQ 7 set "IS_TOUR=1"

REM Record against a throwaway fman profile, never the developer's own: their
REM third-party plugins prepend key bindings (so they'd beat Core's) and add
REM palette commands that change what a typed query resolves to. Dropping
REM Plugins/ each run also resets the persisted viewer zoom/volume, so a
REM re-recording matches the first one. Redirecting APPDATA would do it too,
REM but that is also where pip --user puts PyQt5 and fbs_runtime - hence
REM fman's own FMAN_DATA_DIRECTORY override.
set "FMAN_DATA_DIRECTORY=%TEMP%\fman-demo-profile"
if "%1"=="62" set "FMAN_FILE_MENTION_PROFILE_ROOT=%TEMP%"
if "%1"=="63" set "FMAN_FILE_MENTION_PROFILE_ROOT=%TEMP%"
if "%1"=="62" set "FMAN_DATA_DIRECTORY=%TEMP%\fman-file-mention-62-%RANDOM%-%RANDOM%"
if "%1"=="63" set "FMAN_DATA_DIRECTORY=%TEMP%\fman-file-mention-63-%RANDOM%-%RANDOM%"
if "%1"=="62" if exist "%FMAN_DATA_DIRECTORY%" (
	echo ERROR: refusing to reuse the existing FileMention demo profile.
	exit /b 1
)
if "%1"=="63" if exist "%FMAN_DATA_DIRECTORY%" (
	echo ERROR: refusing to reuse the existing FileMention demo profile.
	exit /b 1
)
if "%1"=="62" mkdir "%FMAN_DATA_DIRECTORY%"
if "%1"=="62" if errorlevel 1 exit /b 1
if "%1"=="63" mkdir "%FMAN_DATA_DIRECTORY%"
if "%1"=="63" if errorlevel 1 exit /b 1
if defined ISOLATED_PROFILE set "FMAN_DATA_DIRECTORY=%ISOLATED_PROFILE%"
REM Isolate the OS credential store too: profile isolation alone would still
REM read a signed-in recordist's real account and could sync their plugins/settings.
set "PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring"
if defined FRESH_ACCOUNT_DEMO (
	REM Seed preferences without reading the recordist's local settings.
	mkdir "%FMAN_DATA_DIRECTORY%\Local"
	if errorlevel 1 exit /b 1
	>"%FMAN_DATA_DIRECTORY%\Local\Settings.json" echo {"theme":"Dark","language":"en","status_bar_visible":true,"usage_metrics":false,"error_reports":false}
	if errorlevel 1 exit /b 1
	goto LOCAL_SETTINGS_READY
)
if exist "%FMAN_DATA_DIRECTORY%\Plugins" rmdir /s /q "%FMAN_DATA_DIRECTORY%\Plugins"
if not exist "%FMAN_DATA_DIRECTORY%\Local\libmpv" mkdir "%FMAN_DATA_DIRECTORY%\Local\libmpv"
REM Without a cached libmpv the first video view downloads ~100 MB behind a
REM progress dialog - on camera. Reuse the real profile's copy instead.
if not exist "%FMAN_DATA_DIRECTORY%\Local\libmpv\libmpv-2.dll" (
	if exist "%APPDATA%\fman\Local\libmpv\libmpv-2.dll" (
		copy /y "%APPDATA%\fman\Local\libmpv\libmpv-2.dll" "%FMAN_DATA_DIRECTORY%\Local\libmpv\" >nul
	) else (
		echo WARNING: no cached libmpv-2.dll - a video demo would record its download.
	)
)

REM ...but DO record in the developer's theme: a demo showing Monokai when the
REM screenshots elsewhere show their actual theme looks like a different app.
REM The theme lives in plain Local\Settings.json (fman reads it before the
REM plugin system exists), so copying that one file brings the look across
REM without any plugin or key binding. The window_opacity in it is ignored:
REM demo mode pins DEMO_OPACITY so every chapter records at a known value.
if exist "%APPDATA%\fman\Local\Settings.json" (
	copy /y "%APPDATA%\fman\Local\Settings.json" "%FMAN_DATA_DIRECTORY%\Local\" >nul
	if "%1"=="72" if errorlevel 1 exit /b 1
)
if "%1"=="57" (
	set "FMAN_DEMO_ID=57"
	"%FMAN_PYTHON%" "%CD%\tools\create_media\seed_plugin_update_demo.py" "%FMAN_DATA_DIRECTORY%"
	if errorlevel 1 exit /b 1
	set "FMAN_UI_PLUGIN_UPDATE_FIXTURES=1"
	set "FMAN_UI_PLUGIN_UPDATE_MANIFEST=%FMAN_DATA_DIRECTORY%\Local\PluginUpdateFixtures\manifest.json"
)
:LOCAL_SETTINGS_READY
set "SETTINGS_FILE=%FMAN_DATA_DIRECTORY%\Local\Settings.json"
set "SHOW_LOCATION_BARS="
if "%1"=="18" (
	REM A copied single_instance=false would make the plain launch open its own window.
	powershell -NoProfile -Command "$p=$env:SETTINGS_FILE; New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; $s=if (Test-Path -LiteralPath $p) { Get-Content -Raw -LiteralPath $p | ConvertFrom-Json } else { [pscustomobject]@{} }; $s | Add-Member -NotePropertyName single_instance -NotePropertyValue $true -Force; [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false))"
)

if "%1"=="15" set "SHOW_LOCATION_BARS=1"
if "%1"=="27" set "SHOW_LOCATION_BARS=1"
if "%1"=="35" set "SHOW_LOCATION_BARS=1"
if "%1"=="53" set "SHOW_LOCATION_BARS=1"
if "%1"=="71" set "SHOW_LOCATION_BARS=1"
if defined SHOW_LOCATION_BARS (
	REM A copied pane_location_bars_visible=false would make the first toggle show them.
	powershell -NoProfile -Command "$p=$env:SETTINGS_FILE; if (Test-Path -LiteralPath $p) { $s=Get-Content -Raw -LiteralPath $p | ConvertFrom-Json; $null=$s.PSObject.Properties.Remove('pane_location_bars_visible'); [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false)) }"
)
if "%1"=="23" (
	REM Reset chrome defaults; demo 23 hides the bars to fit every file row.
	powershell -NoProfile -Command "$p=$env:SETTINGS_FILE; if (Test-Path -LiteralPath $p) { $s=Get-Content -Raw -LiteralPath $p | ConvertFrom-Json; $null=$s.PSObject.Properties.Remove('status_bar_visible'); $null=$s.PSObject.Properties.Remove('pane_location_bars_visible'); [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false)) }"
)
if "%1"=="70" (
	REM The first still needs the Windows menu off. Right-button selection would swallow the right-click.
	powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $p=$env:SETTINGS_FILE; if (Test-Path -LiteralPath $p) { $s=Get-Content -Raw -Encoding UTF8 -LiteralPath $p | ConvertFrom-Json; $null=$s.PSObject.Properties.Remove('windows_system_context_menu'); $null=$s.PSObject.Properties.Remove('right_button_selection'); [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false)) }"
	if errorlevel 1 (
		echo ERROR: cannot reset Settings.json for demo 70.
		exit /b 1
	)
)
if "%1"=="72" (
	REM The script names English controls, and both themes must use bundled colours.
	powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $p=$env:SETTINGS_FILE; if (Test-Path -LiteralPath $p) { $json=Get-Content -Raw -Encoding UTF8 -LiteralPath $p; if (-not $json -or -not $json.TrimStart().StartsWith('{')) { throw 'Expected a settings object' }; $null=ConvertFrom-Json -InputObject $json }; $demo=[ordered]@{theme='Dark'; language='en'; windows_system_context_menu=$false; right_button_selection=$false}; [System.IO.File]::WriteAllText($p, ($demo | ConvertTo-Json), [System.Text.UTF8Encoding]::new($false))"
	if errorlevel 1 (
		echo ERROR: cannot reset Settings.json for demo 72.
		exit /b 1
	)
)
if "%1"=="25" (
	REM The copied settings hold the developer's consent answer, which would skip the question demo 25 films.
	powershell -NoProfile -Command "$p=$env:SETTINGS_FILE; if (Test-Path -LiteralPath $p) { $s=Get-Content -Raw -LiteralPath $p | ConvertFrom-Json; $null=$s.PSObject.Properties.Remove('usage_metrics'); $null=$s.PSObject.Properties.Remove('error_reports'); [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false)) }"
)
if defined IS_TOUR (
	REM The path line above each pane would put the scratch path on camera.
	REM $false, not false: a bare false is stored as the STRING "false", and
	REM window_chrome.py reads anything that is not False as visible.
	powershell -NoProfile -Command "$p=$env:SETTINGS_FILE; New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; $s=if (Test-Path -LiteralPath $p) { Get-Content -Raw -LiteralPath $p | ConvertFrom-Json } else { [pscustomobject]@{} }; $s | Add-Member -NotePropertyName pane_location_bars_visible -NotePropertyValue $false -Force; [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false))"
)
REM A custom theme lives outside the bundled Themes dir, so mirror those too -
REM otherwise load_theme silently falls back to the default.
if not "%1"=="72" if not defined FRESH_ACCOUNT_DEMO if exist "%APPDATA%\fman\Themes" (
	xcopy /e /i /q /y "%APPDATA%\fman\Themes" "%FMAN_DATA_DIRECTORY%\Themes\" >nul
)

REM Demo 58 must show what startup writes, so the guide files mirrored above
REM and an earlier take's copy go first. Its fixture theme brings its own
REM glass, which a copied window_glass setting would override.
if "%1"=="58" (
	if not exist "%FMAN_DATA_DIRECTORY%\Themes" mkdir "%FMAN_DATA_DIRECTORY%\Themes"
	if exist "%FMAN_DATA_DIRECTORY%\Themes\AGENTS.md" del /q "%FMAN_DATA_DIRECTORY%\Themes\AGENTS.md"
	if exist "%FMAN_DATA_DIRECTORY%\Themes\CLAUDE.md" del /q "%FMAN_DATA_DIRECTORY%\Themes\CLAUDE.md"
	if exist "%FMAN_DATA_DIRECTORY%\Themes\.fman" rmdir /s /q "%FMAN_DATA_DIRECTORY%\Themes\.fman"
	if exist "%FMAN_DATA_DIRECTORY%\Themes\Demo Glass copy.json" del /q "%FMAN_DATA_DIRECTORY%\Themes\Demo Glass copy.json"
	copy /y "%CD%\tools\create_media\DemoThemeGuide\Demo Glass.json" "%FMAN_DATA_DIRECTORY%\Themes\" >nul
	if errorlevel 1 (
		echo ERROR: cannot install the Demo Glass fixture theme for demo 58.
		exit /b 1
	)
	powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $p=$env:SETTINGS_FILE; if (Test-Path -LiteralPath $p) { $s=Get-Content -Raw -LiteralPath $p | ConvertFrom-Json; $null=$s.PSObject.Properties.Remove('window_glass'); [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false)) }"
	if errorlevel 1 (
		echo ERROR: cannot remove window_glass from Settings.json for demo 58.
		exit /b 1
	)
)

REM The window is captured at 1920x1080, then the published tour is 1280px
REM wide and the standalone GIFs are narrower. Seed a demo-only Theme.css for
REM every recording so the text remains readable after composition.
REM The tour chapters (3-7) and the standalone feature/plugin clips need the
REM larger variant; all others use Core sizes at 1.5x. See
REM tools/create_media/demo_Theme*.css.
set "FONT_CSS=demo_Theme_default.css"
if defined IS_TOUR set "FONT_CSS=demo_Theme.css"
if "%1"=="8" set "FONT_CSS=demo_Theme.css"
if "%1"=="9" set "FONT_CSS=demo_Theme.css"
if "%1"=="10" set "FONT_CSS=demo_Theme.css"
if "%1"=="21" set "FONT_CSS=demo_Theme.css"
mkdir "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoFont" 2>nul
copy /y "%CD%\tools\create_media\%FONT_CSS%" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoFont\Theme.css" >nul
if defined FRESH_ACCOUNT_DEMO if errorlevel 1 exit /b 1

REM Demo 24 shows a user-bound viewer shortcut in the viewer palette; Core ships none.
if "%1"=="24" mkdir "%FMAN_DATA_DIRECTORY%\Plugins\User\Settings" 2>nul
if "%1"=="24" >"%FMAN_DATA_DIRECTORY%\Plugins\User\Settings\Viewer Key Bindings.json" echo [{"keys": ["Ctrl+J"], "command": "viewer_next_file"}]

REM Demo 10 films a THIRD-PARTY plugin, so the one plugin under test has to go
REM back into the tree the rmdir above just emptied. Only that one: seeding all
REM of %APPDATA%\fman\Plugins would put the recordist key bindings (which are
REM prepended, so they beat Core) and their palette commands into the take -
REM exactly what the wipe exists to prevent. MatrixRain itself is safe to seed:
REM its Key Bindings.json is [] by design, so it steals no chord.
REM A missing plugin is fatal, not a warning: the take would look perfectly
REM fine and show fman WITHOUT the plugin, every palette query matching nothing.
if "%1"=="10" (
	if exist "%APPDATA%\fman\Plugins\User\MatrixRain" (
		xcopy /e /i /q /y "%APPDATA%\fman\Plugins\User\MatrixRain" "%FMAN_DATA_DIRECTORY%\Plugins\User\MatrixRain\" >nul
	) else (
		echo ERROR: MatrixRain is not installed in %APPDATA%\fman\Plugins\User - cannot record demo 10.
		exit /b 1
	)
)

REM Demo 17 needs the FTP plugin to connect to its local overwrite fixture.
if "%1"=="17" (
	if exist "%APPDATA%\fman\Plugins\User\FMAN_FTPClient" (
		xcopy /e /i /q /y "%APPDATA%\fman\Plugins\User\FMAN_FTPClient" "%FMAN_DATA_DIRECTORY%\Plugins\User\FMAN_FTPClient\" >nul
	) else (
		echo ERROR: FMAN_FTPClient is not installed in %APPDATA%\fman\Plugins\User - cannot record demo 17.
		exit /b 1
	)
)

REM Share DemoAccount. The manual sync take also suppresses the startup listener.
if "%1"=="16" call :SEED_DEMO_ACCOUNT
if defined FRESH_ACCOUNT_DEMO (
	call :SEED_DEMO_ACCOUNT
	if errorlevel 1 (
		echo ERROR: cannot install DemoAccount for demo %1.
		exit /b 1
	)
)
if "%1"=="73" (
	if not exist "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoAccount\demo_account\sync_fixture.py" exit /b 1
	set "FMAN_MANUAL_SYNC_PROFILE=%FMAN_DATA_DIRECTORY%"
)
if "%1"=="74" (
	if not exist "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoAccount\demo_account\__init__.py" exit /b 1
	mkdir "%FMAN_DATA_DIRECTORY%\Plugins\User\Settings"
	if errorlevel 1 exit /b 1
	copy /y "%CD%\tools\create_media\DemoDescribeChanges\Core Settings.json" "%FMAN_DATA_DIRECTORY%\Plugins\User\Settings\" >nul
	if errorlevel 1 (
		echo ERROR: cannot seed Describe changes history for demo 74.
		exit /b 1
	)
)

REM Demo 42 installs one Mac-only command to capture its Windows warning.
if "%1"=="42" xcopy /e /i /q /y "%CD%\tools\create_media\DemoUnsupportedCommand" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoUnsupportedCommand\" >nul

REM Demo 55 installs only the command that temporarily supplies the glass-warning condition.
if "%1"=="55" (
	xcopy /e /i /q /y "%CD%\tools\create_media\DemoWindowGlass" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoWindowGlass\" >nul
	if errorlevel 1 (
		echo ERROR: cannot install the DemoWindowGlass fixture for demo 55.
		exit /b 1
	)
)

REM Demo 56 seeds only its installer command; its sample plugin is extracted after startup.
if "%1"=="56" (
	set "FMAN_DEMO_ID=56"
	set "FMAN_DEMO_REPO_ROOT=%CD%"
	set "FMAN_DEMO_PROFILE=%FMAN_DATA_DIRECTORY%"
	xcopy /e /i /q /y "%CD%\tools\create_media\DemoBindingConflicts" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoBindingConflicts\" >nul
	if errorlevel 1 (
		echo ERROR: cannot install the DemoBindingConflicts fixture for demo 56.
		exit /b 1
	)
)

REM Demo 1 reads the committed examples. The tour chapters (id 3+) create,
REM rename, move and pack files, so they get a fresh scratch copy of both
REM example folders on the left and an empty folder on the right.
set "LEFT=%CD%\examples\left_pane"
set "RIGHT=%CD%\examples\right_pane"
if %1 GEQ 3 if not "%1"=="72" (
	set "LEFT=%FMAN_DEMO_SCRATCH%\%1-left"
	set "RIGHT=%FMAN_DEMO_SCRATCH%\%1-right"
	if exist "!LEFT!" rmdir /s /q "!LEFT!"
	if exist "!RIGHT!" rmdir /s /q "!RIGHT!"
	mkdir "!LEFT!"
	mkdir "!RIGHT!"
	if defined FRESH_ACCOUNT_DEMO if errorlevel 1 exit /b 1
	REM Unlike %TEMP% the base can be missing; an empty pane would only show up as a wasted take.
	if not exist "!LEFT!" (
		echo ERROR: cannot create !LEFT! - set FMAN_DEMO_SCRATCH to a writable folder.
		exit /b 1
	)
	xcopy /q /y "%CD%\examples\left_pane\*" "!LEFT!\" >nul
	if "%1"=="74" if errorlevel 1 exit /b 1
	xcopy /q /y "%CD%\examples\right_pane\*" "!LEFT!\" >nul
	if "%1"=="74" if errorlevel 1 exit /b 1
)
if "%1"=="72" (
	set "LEFT=%FMAN_DEMO_SCRATCH%\item-colours"
	set "RIGHT=!LEFT!"
	mkdir "!LEFT!\folder"
	if errorlevel 1 exit /b 1
	>"!LEFT!\labelled.txt" echo File to label
	if errorlevel 1 exit /b 1
	>"!LEFT!\neutral.txt" echo Unlabelled reference
	if errorlevel 1 exit /b 1
)
if "%1"=="61" (
	set "FMAN_DEMO_ID=61"
	"%FMAN_PYTHON%" "%CD%\tools\create_media\seed_large_local_demo.py" "!LEFT!"
	if errorlevel 1 exit /b 1
)
REM After the scratch switch, so demos 3+ open their scratch copy, not the examples.
set "LAUNCH_LEFT=%LEFT%"
set "LAUNCH_RIGHT=%RIGHT%"
if "%1"=="61" set "LAUNCH_LEFT=%LEFT%\large"
if "%1"=="66" goto SELECTION_FIXTURES
if "%1"=="67" goto SELECTION_FIXTURES
goto SELECTION_FIXTURES_DONE
:SELECTION_FIXTURES
mkdir "!LEFT!\selection"
if errorlevel 1 exit /b 1
for %%F in (dummy_1.jpg dummy_2.jpg changelog.txt todo.txt) do (
	set "SELECTION_SOURCE=%CD%\examples\left_pane\%%F"
	if "%%F"=="changelog.txt" set "SELECTION_SOURCE=%CD%\examples\right_pane\%%F"
	if "%%F"=="todo.txt" set "SELECTION_SOURCE=%CD%\examples\right_pane\%%F"
	if not exist "!SELECTION_SOURCE!" (
		echo ERROR: missing selection fixture %%F
		exit /b 1
	)
	copy /y "!SELECTION_SOURCE!" "!LEFT!\selection\" >nul
	if errorlevel 1 exit /b 1
)
set "LAUNCH_LEFT=!LEFT!\selection"
:SELECTION_FIXTURES_DONE
if "%1"=="62" set "FILE_MENTION_SETTINGS=%FMAN_DATA_DIRECTORY%\Plugins\User\Settings\Core Settings.json"
if "%1"=="63" set "FILE_MENTION_SETTINGS=%FMAN_DATA_DIRECTORY%\Plugins\User\Settings\Core Settings.json"
if "%1"=="62" powershell -NoProfile -Command "$p=$env:FILE_MENTION_SETTINGS; New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; $s=[ordered]@{quicksearch_progress='count'; file_index_max_entries=200000}; [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Compress), [System.Text.UTF8Encoding]::new($false))"
if "%1"=="62" if errorlevel 1 exit /b 1
if "%1"=="63" powershell -NoProfile -Command "$p=$env:FILE_MENTION_SETTINGS; New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; $s=[ordered]@{quicksearch_progress='count'}; [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Compress), [System.Text.UTF8Encoding]::new($false))"
if "%1"=="63" if errorlevel 1 exit /b 1
if "%1"=="58" set "LAUNCH_RIGHT=%FMAN_DATA_DIRECTORY%\Themes"
if "%1"=="18" mkdir "%LEFT%\opened-by-new-instance"
if "%1"=="18" >"%LEFT%\opened-by-new-instance\demo.txt" echo Separate window
if "%1"=="18" mkdir "%LEFT%\forwarded-to-original"
if "%1"=="18" >"%LEFT%\forwarded-to-original\demo.txt" echo Forwarded launch

REM Demo 19 holds in-use.txt open so its copy fails and the end-of-copy retry question appears.
if "%1"=="19" mkdir "%LEFT%\retry-demo"
if "%1"=="19" >"%LEFT%\retry-demo\notes.txt" echo Copied fine
if "%1"=="19" >"%LEFT%\retry-demo\in-use.txt" echo Held open by another program
if "%1"=="19" set "LOCK_PID=%TEMP%\fman-demo-19-lock.pid"
if "%1"=="19" set "LOCKED_FILE=%LEFT%\retry-demo\in-use.txt"
if "%1"=="19" set "LOCK_READY=%TEMP%\fman-demo-19-lock.ready"
if "%1"=="19" if exist "%LOCK_PID%" (
	for /f %%p in (%LOCK_PID%) do taskkill /pid %%p /t /f >nul 2>nul
	del "%LOCK_PID%"
)
if "%1"=="19" if exist "%LOCK_READY%" del "%LOCK_READY%"
if "%1"=="19" powershell -NoProfile -Command "$p=Start-Process -WindowStyle Hidden -FilePath powershell -ArgumentList @('-NoProfile','-Command','$f=[IO.File]::Open($env:LOCKED_FILE,''Open'',''Read'',''None''); Set-Content -LiteralPath $env:LOCK_READY -Value ready; Start-Sleep 120') -PassThru; Set-Content -LiteralPath '%LOCK_PID%' -Value $p.Id; for($i=0; $i -lt 50 -and -not(Test-Path $env:LOCK_READY); $i++){ Start-Sleep -Milliseconds 100 }; if(-not(Test-Path $env:LOCK_READY)){ throw 'Demo file lock did not start' }"
if "%1"=="19" if errorlevel 1 (
	if exist "%LOCK_PID%" for /f %%p in (%LOCK_PID%) do taskkill /pid %%p /t /f >nul 2>nul
	if exist "%LOCK_PID%" del "%LOCK_PID%"
	if exist "%LOCK_READY%" del "%LOCK_READY%"
	exit /b 1
)

REM Demo 17 uploads this small site; site sorts first and contains the conflict.
if "%1"=="17" mkdir "%LEFT%\site\css" 2>nul
if "%1"=="17" >"%LEFT%\site\index.html" echo Demo site
if "%1"=="17" >"%LEFT%\site\about.html" echo About this demo
if "%1"=="17" >"%LEFT%\site\contact.html" echo Contact this demo
if "%1"=="17" >"%LEFT%\site\css\style.css" echo body { color: blue; }
if "%1"=="17" >"%LEFT%\site\css\print.css" echo @media print { body { color: black; } }
if "%1"=="17" set "FTP_SERVER_PID=%TEMP%\fman-demo-17-ftp.pid"
if "%1"=="17" if exist "%FTP_SERVER_PID%" (
	for /f %%p in (%FTP_SERVER_PID%) do taskkill /pid %%p /t /f >nul 2>nul
	del "%FTP_SERVER_PID%"
)
if "%1"=="17" powershell -NoProfile -Command "$p=Start-Process -FilePath '%FMAN_PYTHON%' -ArgumentList @('%CD%\tools\create_media\demo_ftp_server.py','%TEMP%\fman-demo-17-ftp') -PassThru; Set-Content -LiteralPath '%FTP_SERVER_PID%' -Value $p.Id"

REM Demo 10 turns the rain translucent, and what shows through is the file
REM list underneath - so the right pane cannot be the empty one it gets above.
if "%1"=="10" xcopy /q /y "%CD%\examples\right_pane\*" "%RIGHT%\" >nul

REM Chapter 8 (Go to) jumps around a small folder tree, and seeds this run
REM with its OWN Visited Paths.json. Both matter: SuggestLocations falls back
REM to the home directory subdirs when it finds 2 or fewer visited paths, and
REM it queries the Windows Search index once a query is longer than two chars
REM - either would put the recordist private folders on camera.
if "%1"=="8" mkdir "%LEFT%\projects\alpha" 2>nul
if "%1"=="8" mkdir "%LEFT%\projects\beta" 2>nul
if "%1"=="8" mkdir "%LEFT%\reports" 2>nul
if "%1"=="41" mkdir "%LEFT%\projects\alpha" 2>nul
if "%1"=="41" mkdir "%LEFT%\projects\beta" 2>nul
REM The example files have no subfolders; the expanded tree still needs child rows.
if "%1"=="22" mkdir "%LEFT%\projects\alpha" 2>nul
if "%1"=="22" mkdir "%LEFT%\projects\beta" 2>nul
if "%1"=="22" mkdir "%LEFT%\reports" 2>nul
if "%1"=="22" mkdir "%LEFT%\archive" 2>nul
REM Demo 70 shows a folder next to the example files.
if "%1"=="70" mkdir "%LEFT%\projects"
REM Demo 71 needs archive selected before Enter opens filtered reports.
if "%1"=="71" mkdir "%LEFT%\archive"
if "%1"=="71" mkdir "%LEFT%\projects"
if "%1"=="71" mkdir "%LEFT%\reports"
if "%1"=="71" >"%LEFT%\reports\summary.txt" echo Quarterly totals
REM Demo 53 colours three folders; the example files have none.
if "%1"=="53" mkdir "%LEFT%\archive" 2>nul
if "%1"=="53" mkdir "%LEFT%\projects" 2>nul
if "%1"=="53" mkdir "%LEFT%\reports" 2>nul
if "%1"=="53" (
	mkdir "!LEFT!\projects\alpha"
	if errorlevel 1 (
		echo ERROR: cannot create the alpha folder for demo 53.
		exit /b 1
	)
	mkdir "!LEFT!\projects\beta"
	if errorlevel 1 (
		echo ERROR: cannot create the beta folder for demo 53.
		exit /b 1
	)
)
REM Demo 26 needs enough files for End to put the selected row at the bottom,
REM so the Properties window must be clamped up into the visible area.
if "%1"=="26" powershell -NoProfile -Command "1..40 | ForEach-Object { Set-Content -LiteralPath (Join-Path $env:LEFT ('note-{0:D2}.txt' -f $_)) -Value 'Properties demo' }"
if "%1"=="8" set "SETTINGS_DIR=%FMAN_DATA_DIRECTORY%\Plugins\User\Settings"
if "%1"=="8" powershell -NoProfile -Command "$s=$env:SETTINGS_DIR; New-Item -ItemType Directory -Force -Path $s | Out-Null; $l=$env:LEFT; $p=Join-Path $l 'projects'; $h=[ordered]@{}; $h[$l]=5; $h[$p]=4; $h[(Join-Path $p 'alpha')]=3; $h[(Join-Path $p 'beta')]=2; $h[(Join-Path $l 'reports')]=1; [System.IO.File]::WriteAllText((Join-Path $s 'Visited Paths.json'), ($h | ConvertTo-Json))"

REM Chapter 9 starts with enough deterministic lines to make the viewer scroll.
REM The demo itself owns the open writer and delete/recreate phases.
if "%1"=="9" set "LOGFILE=%LEFT%\service.log"
if "%1"=="9" powershell -NoProfile -Command "$lines=1..40 | ForEach-Object { 'service started, worker {0:D2} ready' -f $_ }; [System.IO.File]::WriteAllLines($env:LOGFILE, $lines, [System.Text.UTF8Encoding]::new($false))"
if "%1"=="9" if errorlevel 1 (
	echo ERROR: cannot seed the tail demo service.log.
	exit /b 1
)

REM Demo 12 films Edit link target, which is visible only on a link. A junction
REM needs no admin rights; a file symlink would.
if "%1"=="12" mklink /J "%LEFT%\linked-folder" "%RIGHT%" >nul
if "%1"=="12" powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $env:LEFT 'readme shortcut.lnk')); $s.TargetPath=(Join-Path $env:LEFT 'readme.md'); $s.Save()"

REM Demo 15 needs a visible age spread in the scratch copy; the checked-in
REM example files share nearly identical timestamps, which would shade alike.
if "%1"=="15" powershell -NoProfile -Command "$ages=@(0,2,10,45,200,900); $i=0; Get-ChildItem -LiteralPath $env:LEFT -File | Sort-Object Name | ForEach-Object { $_.LastWriteTime=(Get-Date).AddDays(-$ages[$i]); $i++; if ($i -ge $ages.Count) { $i=0 } }"
if "%1"=="15" xcopy /q /y "%LEFT%\*" "%RIGHT%\" >nul
REM The restart still's child window is found by this folder in its title.
if "%1"=="15" mkdir "%LEFT%\after-restart" 2>nul

REM Demo 23 needs one archive and one program to show every file-color group.
if "%1"=="23" type nul > "%LEFT%\backup.zip"
if "%1"=="23" type nul > "%LEFT%\setup.exe"

REM Demo 28 shows a file inside a folder excluded from @ file search.
if "%1"=="28" mkdir "%LEFT%\build" 2>nul
if "%1"=="28" >"%LEFT%\build\output.log" echo Build output

REM Demo 29 drops one file a demo plugin claims and one Core copies.
if "%1"=="29" >"%LEFT%\a-claimed-by-plugin.txt" echo Claimed by DemoDropClaim
if "%1"=="29" >"%LEFT%\a-copied-by-core.txt" echo Copied by Core
if "%1"=="29" xcopy /e /i /q /y "%CD%\tools\create_media\DemoDropClaim" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoDropClaim\" >nul

REM Demo 32 shows a plugin-owned column toggled through the hidden Core command.
if "%1"=="32" xcopy /e /i /q /y "%CD%\tools\create_media\DemoColumnToggle" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoColumnToggle\" >nul
if "%1"=="32" mkdir "%LEFT%\after-restart" 2>nul

REM Demo 34 shows a narrow pane with six columns competing for width.
if "%1"=="34" xcopy /e /i /q /y "%CD%\tools\create_media\DemoNarrowColumns" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoNarrowColumns\" >nul

REM Demo 30 needs an archive-named folder, a deep archive without directory entries and numbered files.
if "%1"=="30" "%FMAN_PYTHON%" "%CD%\tools\create_media\seed_archive_demo.py" "%LEFT%" "%RIGHT%"
if "%1"=="30" if errorlevel 1 exit /b 1

REM Demo 33 copies a seeded folder long enough to show the progress dialog.
if "%1"=="33" "%FMAN_PYTHON%" "%CD%\tools\create_media\seed_copy_progress_demo.py" "%LEFT%"
if "%1"=="33" if errorlevel 1 exit /b 1

REM Demos 36 and 37 seed separate selections for cancelable deletion operations.
if "%1"=="36" "%FMAN_PYTHON%" "%CD%\tools\create_media\seed_delete_progress_demo.py" "%LEFT%"
if "%1"=="36" if errorlevel 1 exit /b 1
if "%1"=="37" "%FMAN_PYTHON%" "%CD%\tools\create_media\seed_delete_progress_demo.py" "%LEFT%"
if "%1"=="37" if errorlevel 1 exit /b 1

REM Demo 38 visits a multiword path suggestion without querying the user's search index.
if "%1"=="38" mkdir "%LEFT%\fman\plugins" 2>nul
if "%1"=="38" set "SETTINGS_DIR=%FMAN_DATA_DIRECTORY%\Plugins\User\Settings"
if "%1"=="38" powershell -NoProfile -Command "$s=$env:SETTINGS_DIR; New-Item -ItemType Directory -Force -Path $s | Out-Null; $l=$env:LEFT; $p=Join-Path $l 'fman'; $h=[ordered]@{}; $h[$l]=4; $h[$p]=3; $h[(Join-Path $p 'plugins')]=5; [System.IO.File]::WriteAllText((Join-Path $s 'Visited Paths.json'), ($h | ConvertTo-Json))"

REM Demo 39 extracts the existing large sample video from a deterministic ZIP.
if "%1"=="39" "%FMAN_PYTHON%" "%CD%\tools\create_media\seed_archive_progress_demo.py" "%LEFT%"
if "%1"=="39" if errorlevel 1 exit /b 1

REM The desktop is cleared by the recording tool itself, before it starts this
REM launcher ("minimize_all" in its config, on by default): it enumerates the
REM top-level windows and minimizes each one, its own console included. A
REM leftover window would otherwise be burned into every frame - the capture is
REM a screen region - and while a script turns fman translucent, anything left
REM BEHIND it shows through too. Running fman by hand skips that; close what is
REM on screen.

if "%1"=="27" (
	REM The #17040 packing bug only appears when the destination is a network:// URL.
	set "NETWORK_RIGHT=\\localhost\!RIGHT:~0,1!$\!RIGHT:~3!"
	if exist "!NETWORK_RIGHT!" (
		set "RIGHT=network://localhost/!RIGHT:~0,1!$/!RIGHT:~3!"
		set "RIGHT=!RIGHT:\=/!"
	) else (
		echo WARNING: !NETWORK_RIGHT! is unreachable; demo 27 packs into the local folder.
	)
)

if "%1"=="35" (
	REM A local fallback cannot demonstrate the UNC-only F9 terminal bug.
	set "NETWORK_LEFT=\\localhost\!LEFT:~0,1!$\!LEFT:~3!"
	if exist "!NETWORK_LEFT!" (
		set "LEFT=network://localhost/!LEFT:~0,1!$/!LEFT:~3!"
		set "LEFT=!LEFT:\=/!"
	) else (
		echo ERROR: !NETWORK_LEFT! is unreachable; cannot record demo 35 without the UNC path.
		exit /b 1
	)
)

REM Demo 40 loads Core settings before a newly shipped nested default appears.
set "DEMO40_SETTINGS_FILE=%CD%\src\main\resources\base\Plugins\Core\Core Settings (Windows).json"
set "DEMO40_SETTINGS_BACKUP=%TEMP%\fman-demo-40-shipped-settings.json"
if "%1"=="40" (
	REM Seed a known font size before fman loads settings; the demo increases it four times.
	set "DEMO40_INITIAL_FONT_SIZE=12"
	powershell -NoProfile -Command "$p=Join-Path $env:FMAN_DATA_DIRECTORY 'Plugins\User\Settings\Core Settings (Windows).json'; New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; $s=[ordered]@{pane_font_size=[int]$env:DEMO40_INITIAL_FONT_SIZE}; [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false))"
	if errorlevel 1 exit /b 1
	REM Recover a leftover backup first if a previous recorder process was interrupted.
	if exist "%DEMO40_SETTINGS_BACKUP%" (
		copy /y "%DEMO40_SETTINGS_BACKUP%" "%DEMO40_SETTINGS_FILE%" >nul
		if errorlevel 1 exit /b 1
		del "%DEMO40_SETTINGS_BACKUP%"
	)
	copy /y "%DEMO40_SETTINGS_FILE%" "%DEMO40_SETTINGS_BACKUP%" >nul
	if errorlevel 1 exit /b 1
	powershell -NoProfile -Command "$p=$env:DEMO40_SETTINGS_FILE; $s=Get-Content -Raw -LiteralPath $p | ConvertFrom-Json; $null=$s.terminal.PSObject.Properties.Remove('new_console'); [System.IO.File]::WriteAllText($p, ($s | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false))"
	if errorlevel 1 (
		copy /y "%DEMO40_SETTINGS_BACKUP%" "%DEMO40_SETTINGS_FILE%" >nul
		del "%DEMO40_SETTINGS_BACKUP%"
		exit /b 1
	)
)

REM Demo 41 temporarily changes one user environment value; keep its exact
REM prior registry data and kind so cleanup can restore it after fman exits.
set "DEMO41_STATE_FILE=%TEMP%\fman-demo-41-%RANDOM%-%RANDOM%.json"
set "DEMO41_FIRST_FOLDER=%LEFT%\projects\alpha"
set "DEMO41_SECOND_FOLDER=%LEFT%\projects\beta"
if "%1"=="41" powershell -NoProfile -File "%CD%\tools\create_media\demo_environment_registry.ps1" -Mode Set -StateFile "%DEMO41_STATE_FILE%" -FirstFolder "%DEMO41_FIRST_FOLDER%"
if "%1"=="41" if errorlevel 1 (
	if exist "%DEMO41_STATE_FILE%" del "%DEMO41_STATE_FILE%"
	exit /b 1
)

REM Demo 43 opens a seeded file through a temporary mapped loopback share. The
REM first free drive letter is used so the demo cannot overwrite a real mapping.
set "DEMO43_DRIVE="
set "DEMO43_OWN_MAPPING="
set "DEMO43_EXIT=0"
if "%1"=="43" (
	set "DEMO43_FOLDER=!LEFT!\open-with-mapped-drive"
	mkdir "!DEMO43_FOLDER!" 2>nul
	>"!DEMO43_FOLDER!\mapped-drive-demo.txt" echo This file was opened from a mapped drive.
	if errorlevel 1 (
		echo ERROR: cannot seed the mapped-drive demo file in !DEMO43_FOLDER!.
		exit /b 1
	)
	set "DEMO43_SHARE=\\localhost\!LEFT:~0,1!$"
	dir "!DEMO43_SHARE!" >nul 2>&1
	if errorlevel 1 (
		echo ERROR: cannot access !DEMO43_SHARE! for demo 43.
		exit /b 1
	)
	for %%D in (Z Y X W V U T S R Q P O N M L K J I H G F E B A) do if not defined DEMO43_DRIVE (
		net use %%D: "!DEMO43_SHARE!" /persistent:no >nul 2>&1 && (
			set "DEMO43_DRIVE=%%D:"
			set "DEMO43_OWN_MAPPING=1"
		)
	)
	REM Screenshot workers may already map every drive letter. Reuse an existing
	REM mapping only when it points at this exact share, and leave it untouched.
	if not defined DEMO43_DRIVE for /f %%D in ('powershell -NoProfile -Command "Get-PSDrive -PSProvider FileSystem | Where-Object { $_.DisplayRoot -ieq $env:DEMO43_SHARE } | Select-Object -First 1 -ExpandProperty Name"') do set "DEMO43_DRIVE=%%D:"
	if not defined DEMO43_DRIVE (
		echo ERROR: could not map !DEMO43_SHARE! to an unused drive letter for demo 43.
		exit /b 1
	)
	set "DEMO43_LEFT=!DEMO43_DRIVE!\!LEFT:~3!\open-with-mapped-drive"
	set "LAUNCH_LEFT=file://!DEMO43_LEFT!"
	set "LAUNCH_RIGHT=!LAUNCH_LEFT!"
	set "DEMO43_APPS_FILE=%FMAN_DATA_DIRECTORY%\Plugins\User\Settings\Apps.json"
	powershell -NoProfile -Command "$p=$env:DEMO43_APPS_FILE; New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; $apps=[ordered]@{Explorer=($env:WINDIR + '\explorer.exe /select,\"{file}\"')}; [System.IO.File]::WriteAllText($p, ($apps | ConvertTo-Json -Depth 10), [System.Text.UTF8Encoding]::new($false))"
	if errorlevel 1 (
		if defined DEMO43_OWN_MAPPING net use "!DEMO43_DRIVE!" /delete /y >nul
		echo ERROR: cannot seed the isolated Open with app for demo 43.
		exit /b 1
	)
)

if "%1"=="45" (
	call :DEMO45 %1 %2 %3 %4
	exit /b !ERRORLEVEL!
)

REM Demo 47 reproduces MEGA-folder navigation in one fman process.
if "%1"=="47" set "LAUNCH_LEFT=C:\Users\XIDA\Documents\MEGA"

"%FMAN_PYTHON%" src\main\python\fman\main.py ^
  --automation-demo %1 ^
  --automation-demo-port %2 ^
  --automation-demo-width %3 ^
  --automation-demo-height %4 ^
  "!LAUNCH_LEFT!" "!LAUNCH_RIGHT!"

set "DEMO40_EXIT=%ERRORLEVEL%"
set "DEMO41_EXIT=%ERRORLEVEL%"
set "DEMO43_EXIT=%ERRORLEVEL%"
set "DEMO_EXIT=%ERRORLEVEL%"
if "%1"=="40" (
	copy /y "%DEMO40_SETTINGS_BACKUP%" "%DEMO40_SETTINGS_FILE%" >nul
	if errorlevel 1 exit /b 1
	if exist "%DEMO40_SETTINGS_BACKUP%" del "%DEMO40_SETTINGS_BACKUP%"
	if not "%DEMO40_EXIT%"=="0" exit /b %DEMO40_EXIT%
	powershell -NoProfile -Command "$base=Get-Content -Raw -LiteralPath $env:DEMO40_SETTINGS_FILE | ConvertFrom-Json; $p=Join-Path $env:FMAN_DATA_DIRECTORY 'Plugins\User\Settings\Core Settings (Windows).json'; if(-not(Test-Path -LiteralPath $p)){throw 'Demo 40 did not save Core settings'}; $saved=Get-Content -Raw -LiteralPath $p | ConvertFrom-Json; $expected=[int]$env:DEMO40_INITIAL_FONT_SIZE + 4; if($saved.pane_font_size -ne $expected){throw ('Demo 40 saved pane_font_size {0}; expected {1} from initial size {2} plus four increases' -f $saved.pane_font_size,$expected,$env:DEMO40_INITIAL_FONT_SIZE)}; $effectiveNewConsole=$base.terminal.new_console; if($saved.terminal -and $null -ne $saved.terminal.PSObject.Properties['new_console']){$effectiveNewConsole=$saved.terminal.new_console}; if($effectiveNewConsole -ne $true){throw 'Demo 40 effective terminal.new_console setting is not true'}; if($base.terminal.new_console -ne $true){throw 'Demo 40 did not restore the shipped terminal.new_console setting'}; Write-Output ('Demo 40 saved pane_font_size {0} after four increases; effective terminal.new_console=true.' -f $saved.pane_font_size)"
	if errorlevel 1 set "DEMO40_EXIT=1"
)
if "%1"=="41" (
	powershell -NoProfile -File "%CD%\tools\create_media\demo_environment_registry.ps1" -Mode Restore -StateFile "%DEMO41_STATE_FILE%"
	if errorlevel 1 (
		set "DEMO41_EXIT=1"
	) else if exist "%DEMO41_STATE_FILE%" del "%DEMO41_STATE_FILE%"
	if not "!DEMO41_EXIT!"=="0" exit /b !DEMO41_EXIT!
)

if "%1"=="43" (
	if defined DEMO43_OWN_MAPPING (
		net use "!DEMO43_DRIVE!" /delete /y >nul
		if errorlevel 1 (
			echo ERROR: cannot remove demo 43 drive mapping !DEMO43_DRIVE!.
			exit /b 1
		)
	)
	if not "!DEMO43_EXIT!"=="0" exit /b !DEMO43_EXIT!
)

if "%1"=="17" if exist "%FTP_SERVER_PID%" (
	for /f %%p in (%FTP_SERVER_PID%) do taskkill /pid %%p /t /f >nul 2>nul
	del "%FTP_SERVER_PID%"
)
if "%1"=="19" if exist "%LOCK_PID%" (
	for /f %%p in (%LOCK_PID%) do taskkill /pid %%p /t /f >nul 2>nul
	del "%LOCK_PID%"
)
if "%1"=="19" if exist "%LOCK_READY%" del "%LOCK_READY%"
if "%1"=="40" exit /b %DEMO40_EXIT%
exit /b %DEMO_EXIT%

:SEED_DEMO_ACCOUNT
xcopy /e /i /q /y "%CD%\tools\create_media\DemoAccount" "%FMAN_DATA_DIRECTORY%\Plugins\User\DemoAccount\" >nul
exit /b %ERRORLEVEL%

:COMMAND_ERROR_RECORDING
if not defined FMAN_COMMAND_ERROR_EVIDENCE set "FMAN_COMMAND_ERROR_EVIDENCE=%CD%\media\demos\visual-command-error-report\command-error-reports.json"
for %%I in ("%FMAN_COMMAND_ERROR_EVIDENCE%") do set "FMAN_COMMAND_ERROR_EVIDENCE=%%~fI"
for %%I in ("%FMAN_COMMAND_ERROR_EVIDENCE%") do if not exist "%%~dpI" mkdir "%%~dpI"
if errorlevel 1 (
	echo ERROR: cannot create the command-error evidence output folder.
	exit /b 1
)
call "%CD%\tools\fman_ui.bat" record-command-error-demo ^
	--port "%2" --width "%3" --height "%4" ^
	--evidence "%FMAN_COMMAND_ERROR_EVIDENCE%"
exit /b !ERRORLEVEL!

:ISOLATED_RECORDING
REM This take owns both folders. They are removed here, on every way out of
REM :RECORD, and an existing one is never reused.
set "ISOLATED_PROFILE=%TEMP%\%1-%RANDOM%-%RANDOM%"
set "ISOLATED_SCRATCH=%FMAN_DEMO_SCRATCH%\%2-%RANDOM%-%RANDOM%"
if defined FRESH_ACCOUNT_DEMO (
	REM Separate cmd processes can receive the same random sequence.
	set "ISOLATED_TAKE="
	for /f %%I in ('powershell -NoProfile -Command "[guid]::NewGuid().ToString()"') do set "ISOLATED_TAKE=%%I"
	if not defined ISOLATED_TAKE exit /b 1
	set "ISOLATED_PROFILE=%TEMP%\%1-!ISOLATED_TAKE!"
	set "ISOLATED_SCRATCH=%FMAN_DEMO_SCRATCH%\%2-!ISOLATED_TAKE!"
)
for %%D in ("%ISOLATED_PROFILE%" "%ISOLATED_SCRATCH%") do if exist "%%~D" (
	echo ERROR: refusing to reuse %%~D.
	exit /b 1
)
set "FMAN_DEMO_SCRATCH=%ISOLATED_SCRATCH%"
call :RECORD %3 %4 %5 %6
set "ISOLATED_EXIT=!ERRORLEVEL!"
for %%D in ("%ISOLATED_PROFILE%" "%ISOLATED_SCRATCH%") do if exist "%%~D" (
	rmdir /s /q "%%~D"
	if exist "%%~D" echo WARNING: cannot remove %%~D.
)
exit /b !ISOLATED_EXIT!

:DEMO45
set "DEMO45_EXIT=0"
set "LAUNCH_LEFT=drives://"
set "LAUNCH_RIGHT=drives://"
call "D:\GIT\BenjaminKobjolke\virtual-mtp-device\start.bat"
if errorlevel 1 (
	set "DEMO45_EXIT=1"
	goto DEMO45_CLEANUP
)
call "D:\GIT\BenjaminKobjolke\virtual-mtp-device\tools\check.bat"
if errorlevel 1 (
	set "DEMO45_EXIT=1"
	goto DEMO45_CLEANUP
)
"%FMAN_PYTHON%" src\main\python\fman\main.py ^
  --automation-demo %1 ^
  --automation-demo-port %2 ^
  --automation-demo-width %3 ^
  --automation-demo-height %4 ^
  "!LAUNCH_LEFT!" "!LAUNCH_RIGHT!"
set "DEMO45_EXIT=!ERRORLEVEL!"

:DEMO45_CLEANUP
call "D:\GIT\BenjaminKobjolke\virtual-mtp-device\stop.bat"
if errorlevel 1 if "!DEMO45_EXIT!"=="0" set "DEMO45_EXIT=1"
exit /b !DEMO45_EXIT!
