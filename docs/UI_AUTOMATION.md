# Windows and macOS UI automation

`tools\fman_ui.bat` on Windows and `tools/fman_ui.sh` on macOS start a private
fman process and drive its Qt window over the local scripting API. They support
automated checks of the command palette, file rows, dialogs, and screenshots
without taking over the developer's desktop. The one exception is
`global-hotkey-check`, which must be asked to use real keyboard input.

## Safety and limits

Agents and parallel runs always pass `--session <session_id>` from their
`launch` result: all runs share one `fman-ui` folder, so another run's
`launch` can change which session a command without `--session` would use.

The driver always uses a separate profile under `%TEMP%\fman-ui\` on Windows
or `$TMPDIR/fman-ui/` on macOS and never attaches to the fman process in the
user's profile. The instance starts signed out of the fman account with its
own keyring entry, so it does not sync account plugins or settings. By default,
it creates two
fixture folders there with `visible.txt`, a Windows-hidden `hidden.txt`, a
`folder` subfolder, and a `[--brackets--]` subfolder containing `visible.txt`.
The generated left fixture also includes `video.mp4`, copied from the committed
`examples/left_pane/dummy.mp4`; the right fixture does not. Caller-provided
`--left` and `--right` folders are left untouched. `launch` includes a `build`
object in its JSON result and saved session with the checkout's `version`,
short `commit`, `dirty` status, `checkout_path`, and `python` executable.
Every `launch` and `restart` result also includes `startup_prompts` with
`demo_mode`, `update_check_scheduled`, and the current `dialog` value. The
`--demo <id>` option starts fman in automation demo mode and leaves consent
unanswered. Demo scripts send their own keys, which bypass the driver's pane
guards; use demo `1` (overview, which stays in the fixture panes) for the quiet
check and demo `25` (the usage-consent demo) as the positive control where
`dialog` reports the consent `MessageBox`. Demo mode needs the demos dependency:
run `uv sync --group demos`. The script plays its keys and fman quits about a
second after it ends, so later commands report that fman exited; still run
`close` to remove the isolated session.
The isolated profile pre-answers fman's combined error-report and
usage-statistics question, so it cannot swallow the first driver keys. Add
`launch --first-start` to leave those answers unset and omit the profile's
session file: the first start shows the welcome tutorial, `restart` shows the
consent question, and after choosing “No thanks” a second `restart` shows no
question. With this option, `dialog` reports tutorial steps as type `Overlay`,
with the speech bubble's plain text and button labels.
`launch` opens the private window at 1280×800;
`restart` keeps fman's saved geometry. Initial startup also records its actual
window size and screen usable area in the JSON result; a small display may add
`window_warning`. The user's normal fman window is not changed.
They also include an `ages` folder with `age_0d_fresh.txt` (0.1 days old),
`age_2d.txt`, `age_10d.txt`, `age_45d.txt`, `age_200d.txt`,
`age_400d_old.txt`, and the Windows-hidden `age_10d_hidden.txt`.
Optional `--left` and `--right` arguments select caller
provided fixture folders. Use only disposable test data: commands can modify
the folders opened in the two panes. `close` removes the generated profile and
fixtures; `restart` keeps both for the same session. On Windows, `close` also removes Recycle Bin entries whose original paths
are inside this session folder; it leaves caller-provided folders and other
Recycle Bin entries alone, and the close result reports how many entries it
removed. On macOS, files moved to the Trash remain there. The `hidden.txt`
fixture is not hidden on macOS.

Run `close --session <session_id>` with the id from `launch` even when retrying
cleanup. If the session directory is already gone, `close` exits with code 0
and confirms cleanup. The count still reflects how many Recycle Bin entries
this call removed. For example, when it removed zero entries, it returns

```json
{"ok": true, "recycle_bin_entries_removed": 0, "message": "Session directory already removed; cleanup complete."}
```

Confirming process shutdown or release of external resources requires the
session's ownership metadata. This response confirms directory cleanup.

`close` uses the session metadata directly and works after Quit has shut down
the scripting endpoint. It waits up to five seconds for an owned fman process
to stop. On Windows, owned drive unmapping has a five-second timeout.
Recycle Bin cleanup has a 90-second worker deadline and session directory
removal has a 30-second worker deadline. Within directory removal, the driver
retries brief Windows permission and sharing errors for up to two seconds.
The driver stops a stalled worker and bounds those stop waits as well. If the
session has a virtual phone, its stop command has a 120-second timeout.

Only one process can clean up a session at a time. If an explicit close reports
that cleanup is busy after waiting up to one second, retry with the same ID
and temp root. A failed cleanup stage exits with a nonzero code and includes `error`,
`cleanup_stage`, `cleanup_elapsed_seconds`, and `recycle_bin_entries_removed`
for that attempt. When the worker reports a native Windows error, its numeric
`cleanup_winerror` appears in the response and in the saved retry record.
The driver keeps the session metadata and its current index
entry for retry. Keep using `close --session <session_id>` with the same temp
root. Successful cleanup removes `current.json` only if it still names that
session.

On Windows, opt in to a disposable network share with `launch --network-share`.
The driver creates a `share` fixture inside the session folder and exposes it
through the matching loopback admin-share UNC path (for example,
`\\localhost\D$\...\share`). The launch result includes its `network_share`
URL and `network_share_unc` path. `close` deletes the share with the session.
Only this share folder is added to the input fence; its parent and the rest of
the drive remain outside the fence. The `network://` overview remains refused.
Launch fails with the UNC path when Windows cannot reach the loopback admin
share, such as when admin shares are disabled. This option is available on
Windows only.

## Stale cleanup during launch

Before creating a session, `launch` checks for abandoned sessions in the same
temporary root. Recycle Bin workers share five seconds of work across the
entire sweep, including worker startup. A timed-out worker also gets up to
one second after a terminate signal and one second after a kill signal.
Directory removal has a 30-second worker deadline. On Windows, its deletion
retries share a two-second window starting at the first qualifying permission
error. Process shutdown and drive unmapping have separate deadlines.

If a Recycle Bin worker fails and the driver confirms it has exited and saved
the retry record, launch can continue. The same applies when a Windows session
directory worker reports a sharing or lock violation (WinError 32 or 33) after
its retries. Sessions the sweep could not reach within the Recycle Bin
allowance also appear in `cleanup_warnings`. Exit code 0 means the new fman
passed its normal readiness checks. This response shows a ready session and
an older session whose directory still needs cleanup.

```json
{
  "session_id": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "cleanup_warnings": [
    {
      "session_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "cleanup_stage": "session directory removal",
      "cleanup_elapsed_seconds": 2.28,
      "cleanup_winerror": 32,
      "recycle_bin_entries_removed": 1,
      "message": "session directory removal failed (Permission denied, WinError 32) after 2.28s",
      "retry_command": "tools\\fman_ui.bat close --session aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  ]
}
```

Use the top-level `session_id` for every command in the new session, including
its final `close`. For the old session, run its `retry_command` from the
checkout with the same temporary root and `TEMP`/`TMP` settings used for
launch. Named close allows up to 90 seconds for its Recycle Bin worker and uses
the same bounded directory retries. Close can fail while a process still holds
the file or folder open. Retry with the old session ID after the holder releases
it. A later launch can also retry the preserved session. Closing the old session
preserves the current pointer when it names the new session.

An unsafe cleanup failure stops launch before it allocates a new session.
The exit code is 1 and the response includes `error`, `cleanup_session_id`,
the cleanup stage, elapsed time, completed removal count, and `recovery`
instructions. The directory deferral requires numeric error 32 or 33, a stopped
worker, and a saved retry record. Access denied (5), an unknown error, a worker
crash or timeout, and an ownership failure still stop launch. Follow the recovery
instructions before running `retry_command`. Confirm worker exit when needed
and restore write access if the driver could not save the record. If the new app
fails after cleanup was deferred, its nonzero startup response still includes
the earlier `cleanup_warnings`.

## Pane terminal and frozen build (validation task #3095)

On Windows, `launch --frozen-exe <unpacked-build>\fman.exe` opts into an
unpacked, self-contained fman bundle. The driver validates the executable,
copies the bundle into that session's `app` directory, excludes its portable
`Data` directory, and launches the copied executable directly. The original
bundle is left unchanged. The frozen process uses the session's disposable
profile, scripting token and loopback automation settings; the checkout
`PYTHONPATH` is omitted and Core automatic updates are disabled. `restart`
continues to use the copied executable and the same profile. On macOS, pass
the app bundle (`target/fman.app`) or its `Contents/MacOS/fman`: the driver
copies the whole `.app`, keeping its symlinks so the signature stays valid,
and reports the bundle's `CFBundleShortVersionString` as the version. The
option does not install or build fman.

The launch result's `build` object separates `driver_checkout` information
from `frozen_artifact` information. The latter records the source executable,
copied executable, Windows file version and SHA-256; its source commit is
unknown. Keep this identity with validation evidence. A binary built before
the terminal readout was added cannot provide `viewer.terminal`, even though
the driver itself is current. The older `target/validation/20754/app/` bundle
also lacks the collected `pyte` module and can fail to load Core; replace it
with the artifact named in `target/validation/20779/build-artifact.md`.

When folders are passed to `launch` or normal `restart`, startup is reported
only after both panes show the requested folders. A startup failure includes
the expected roots and last observed paths, then cleans up the owned process
and session. First-start/tutorial and automation-demo dialogs keep their
existing behavior. `--restore-panes` uses saved tabs without forcing the
original fixture roots back. Fixture readiness accepts fman's native,
unescaped Windows drive and UNC file URLs as well as standard encoded file
URLs, comparing their path characters literally for native URLs. This ticket prepares fixture startup; validation
task #3095 owns the terminal behavior verdict.

Run the check once with the default checkout launch and once with the replacement
frozen build named in `target/validation/20779/build-artifact.md`, using its
preserved executable path as `--frozen-exe`. Include the launch result's
`driver_checkout` and `frozen_artifact` identities with later evidence. Sessions
and binaries created before the window handle was added need a fresh launch and
build. Use only disposable
local fixture folders and harmless commands: the fixture path fence does not
sandbox arbitrary shell commands. The example's `echo` marker works in the
standard Windows command shell and PowerShell. Each command after launch
carries that launch's session id, and `finally` attempts to close a session
whenever launch returned its id, including a launch that reported a later
startup error.

```powershell
function Invoke-FmanDriver([string[]] $Arguments) {
    $output = & tools\fman_ui.bat @Arguments
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) { throw "fman UI driver failed: $Arguments" }
    if ($output) {
        $json = $output -join [Environment]::NewLine
        return ($json | ConvertFrom-Json)
    }
    return $null
}

function Test-PaneTerminal([string] $Mode, [string] $FrozenExecutable,
        [string] $EvidenceDirectory) {
    $launchArgs = @('launch')
    if ($FrozenExecutable) { $launchArgs += @('--frozen-exe', $FrozenExecutable) }
    $sessionId = $null
    $launch = $null
    try {
        # Parse a launch result even on failure, so a returned id is still closed.
        $output = & tools\fman_ui.bat @launchArgs
        $launchExit = $LASTEXITCODE
        if ($output) { $launch = ($output -join [Environment]::NewLine) | ConvertFrom-Json }
        if ($launch) { $sessionId = $launch.session_id }
        if ($launchExit -ne 0) { throw "Launch failed for $Mode." }
        if (-not $sessionId) { throw "Launch returned no session id for $Mode." }
        $id = $sessionId
        $launch.build | ConvertTo-Json -Depth 8

        $initial = Invoke-FmanDriver @('viewer', '--pane', '0', '--session', $id)
        if ($null -ne $initial.viewer) { throw 'The initial pane should have viewer: null.' }
        $initialFiles = Invoke-FmanDriver @('files', '--pane', '0', '--session', $id)
        $initialState = Invoke-FmanDriver @('state', '--session', $id)
        $initialFiles.files | ConvertTo-Json -Depth 4
        $initialPath = $initialState.panes[0].path

        $observationOutput = & tools\fman_ui.bat terminal-window-check `
            --key Shift+F9 --session $id
        $observationExit = $LASTEXITCODE
        $observation = ($observationOutput -join [Environment]::NewLine) | ConvertFrom-Json
        $observation | ConvertTo-Json -Depth 8
        if ($observation.status -eq 'inconclusive' -or $observationExit -ne 0) {
            throw "Native terminal observation was inconclusive for $Mode."
        }
        if ($observation.status -eq 'detected') {
            Write-Output 'A recognized terminal window appeared during shortcut observation.'
        }
        if ($observation.status -eq 'not_observed') {
            Write-Output 'No recognized separate terminal window was seen in this interval.'
        }
        $deadline = [DateTime]::UtcNow.AddSeconds(15)
        $terminal = $null
        do {
            Start-Sleep -Milliseconds 150
            $readout = Invoke-FmanDriver @('viewer', '--pane', '0', '--session', $id)
            $terminal = $readout.viewer.terminal
            $rows = if ($terminal) { @($terminal.rows) } else { @() }
            $hasPrompt = $rows | Where-Object { $_.TrimEnd() -match '(>|\$|#)\s*$' }
        } while ((-not $terminal -or -not $hasPrompt) -and [DateTime]::UtcNow -lt $deadline)
        if (-not $terminal -or -not $hasPrompt) {
            throw 'The embedded terminal prompt did not appear within 15 seconds.'
        }
        $terminal | ConvertTo-Json -Depth 8

        $marker = "fman-ui-terminal-3095-$Mode"
        Invoke-FmanDriver @('type', "echo $marker", '--session', $id) | Out-Null
        Invoke-FmanDriver @('keys', 'Return', '--session', $id) | Out-Null
        $deadline = [DateTime]::UtcNow.AddSeconds(10)
        $found = $false
        do {
            Start-Sleep -Milliseconds 150
            $readout = Invoke-FmanDriver @('viewer', '--pane', '0', '--session', $id)
            $found = $readout.viewer.terminal.rows -ccontains $marker
        } while (-not $found -and [DateTime]::UtcNow -lt $deadline)
        if (-not $found) { throw "Output row '$marker' did not appear within 10 seconds." }

        $evidencePath = Join-Path $EvidenceDirectory "pane-terminal-$Mode.png"
        Invoke-FmanDriver @('screenshot', $evidencePath, '--session', $id) | Out-Null
        Invoke-FmanDriver @('keys', 'Shift+F9', '--session', $id) | Out-Null
        $deadline = [DateTime]::UtcNow.AddSeconds(10)
        do {
            Start-Sleep -Milliseconds 150
            $restored = Invoke-FmanDriver @('viewer', '--pane', '0', '--session', $id)
        } while ($null -ne $restored.viewer -and [DateTime]::UtcNow -lt $deadline)
        if ($null -ne $restored.viewer) { throw 'Shift+F9 did not restore viewer: null.' }
        $restoredState = Invoke-FmanDriver @('state', '--session', $id)
        $restoredFiles = Invoke-FmanDriver @('files', '--pane', '0', '--session', $id)
        if ($restoredState.panes[0].path -ne $initialPath -or
            (ConvertTo-Json $restoredFiles.files -Compress) -ne
                (ConvertTo-Json $initialFiles.files -Compress)) {
            throw 'The original fixture path and file rows were not restored.'
        }
    } finally {
        if ($sessionId) { Invoke-FmanDriver @('close', '--session', $sessionId) | Out-Null }
    }
}

Test-PaneTerminal 'checkout' $null
Test-PaneTerminal 'frozen' 'C:\path\to\fresh-unpacked-build\fman.exe'
```

`terminal-window-check` records a baseline, starts sampling before sending the
shortcut once through the authenticated keys route, and samples for the
requested interval. `detected` means a recognized console or Windows Terminal
window appeared during that interval; it establishes timing only and does not
prove fman caused a concurrently opened window. `not_observed` means no
recognized separate window was seen during that recorded interval. It does
not cover another tab in an existing terminal window, unsupported terminal
hosts, another desktop, or windows that exist only between sampling intervals.
Unknown new windows, missing samples, or observation failures are
`inconclusive`; retain the returned JSON and do not treat it as a negative
observation. The terminal readout and screenshot describe fman's pane and do
not replace this observation.

For a positive control, use a separate disposable session with an explicitly
configured terminal preset that starts a new console window, then run
`terminal-window-check --key F9 --session <session-id>`. Do not close or
terminate pre-existing desktop terminals. The existing `native-windows` and
`close-native-windows` commands retain their existing fman-owned dialog
meanings.

### Shortcut fixtures (validation task #2920)

On Windows, `launch --shortcuts` adds `shortcut_local.lnk` (to the fixture's
`folder`) and `shortcut_offline.lnk` (to `\\192.0.2.1\offline\folder`, in the
RFC 5737 documentation range and never answering) to the left fixture before
fman starts, so both appear on first load. The offline shortcut is copied from
`tools/fman_ui/fixture_files/` because writing it live takes about 42 seconds.
Copying the committed template is normal launch behavior; regenerate it only
when its target changes.
Opening it leaves the input fence and is refused. This option is unavailable
with `--left` or `--mapped-drive`; the launch result's `shortcuts` field
contains `local`, `offline`, and `offline_target`.

```bat
tools\fman_ui.bat launch --shortcuts
tools\fman_ui.bat files --pane 0 --session <session id>
tools\fman_ui.bat keys End --session <session id>
tools\fman_ui.bat keys Home --session <session id>
tools\fman_ui.bat screenshot <ticket>\attach\validation\fman-shortcuts.png --session <session id>
tools\fman_ui.bat close --session <session id>
```

Pass the `session_id` from the launch result on every command after `launch`.
`files` should return promptly, and the screenshot shows the arrow overlay on
both shortcut icons. This isolated listing, navigation and icon smoke check does
not replace validation task #2920's check with a genuinely unavailable network
folder and the newest fman release.

For the Open with check, use `launch --mapped-drive`. The driver puts a known
text file in the session folder, maps an unused drive letter to that fixture
directory, and configures a small reader app only in the isolated fman profile.
Run `read-check` to open the selected file with that app and verify its receipt
contains the expected file and text. The launch result includes the mapped drive
root and fixture file path. The path fence allows that mapped fixture directory;
other drives remain outside it. Run `close` after the check so the driver removes
the mapping and session files. The watchdog and next `launch` also remove mappings
for closed or stale sessions. If Windows has no unused drive letter, launch fails
with a clear error and removes the temporary session. This option is Windows-only.

For isolated Android MTP browsing, use `launch --virtual-phone` on Windows.
It starts the per-session `virtual-mtp-device` helper and exposes a phone named
`Virtual Phone` over USB/IP. The helper checkout must be beside the fman
checkout, and its documented Windows requirements (including `uv` and
usbip-win2) must be installed. The phone contains
`Documents/Validation/sample.txt` with the text `fman virtual phone sample file`.
The driver's input fence allows a double-click on `Virtual Phone` from the
exact drive overview only for this opt-in session. Use either the bare name
or the URL reported by `files` (`drives://Virtual Phone`). Navigation is then
limited to that phone's MTP tree; other portable devices remain outside the
fence. The overview's existing cursor commands and arrow keys remain limited
to their documented allowlist.

Copy the sample to the other pane and confirm the copied file with
`files --pane 1`:

Use the returned `session_id` for every following command. Put the checks in a
PowerShell `try` block and always close that session in `finally`, including
when a click or copy fails:

```powershell
$launch = tools\fman_ui.bat launch --virtual-phone | ConvertFrom-Json
$session = $launch.session_id
try {
  tools\fman_ui.bat command show_volumes --session $session
  tools\fman_ui.bat click --file 'Virtual Phone' --pane 0 --double --session $session
  # The equivalent exact URL form is:
  # tools\fman_ui.bat click --file 'drives://Virtual Phone' --pane 0 --double --session $session
  tools\fman_ui.bat click --file Documents --pane 0 --double --session $session
  tools\fman_ui.bat click --file Validation --pane 0 --double --session $session
  tools\fman_ui.bat drag-file --file sample.txt --pane 0 --to-pane 1 --copy --session $session
  tools\fman_ui.bat files --pane 1 --session $session
}
finally {
  tools\fman_ui.bat close --session $session
}
```

`close`, the session watchdog, and the next `launch` stop only the helper
instance with the session's ID before deleting its storage. A failed targeted
stop is reported on `close` and recorded in session metadata by stale cleanup.
Either path leaves the session folder in place so the phone's storage is not
removed while it may still be served. The helper's stop command does not detach
unrelated USB/IP devices.

A session that receives no driver command for 30 minutes, or whose fman process
has exited, is closed by a watchdog started with that session. The next
`launch` also removes such old sessions. `close` is still required at the end
of every check.

Before `keys`, `type`, `click`, `drag`, `drop`, `drag-file`, `command`,
`read-check` or `clipboard-check`, the driver checks that
every pane's `state` path is inside this session's temporary folder or one of
its fixture folders. It refuses the action if any pane is outside those roots;
`null` paths count as outside. A standalone `keys Escape` is allowed so it can
close the folder tree and restore the pane. If another key is needed, use
`close` and `launch` to recover a clean session. Read-only commands and
`close`, `restart` and `launch` are not fenced.

The exact drive overview path `drives://` has a limited input allowlist:
`command move_cursor_up`, `move_cursor_down`, `move_cursor_home`,
`move_cursor_end`, `show_explorer_properties` and `go_back`, plus `keys` using
only `Up`, `Down`, `Home` or `End`. A double-click may also open the session's
declared virtual phone by its bare name or exact drive-list URL. Other clicks
are refused. Drive paths such as `drives://C:` remain outside the fixtures and
are always refused. Opening the overview with `command show_volumes` from a
fixture is allowed.

## Safe command-error report check (validation task #3092)

The opt-in `launch --command-error-fixture` adds one command,
`ui_command_error_fixture`, to that session only. It raises a marked synthetic
error through fman's normal command registry. The real error dialog can show
**Send report**, but the development reporter sends only to an ephemeral
receiver bound to `127.0.0.1`; it cannot forward to fman-api. Automatic error
reports and usage metrics stay off. The launch result's
`command_error_fixture` object records the command, local endpoint, receipt
path and current start identifier. Use the driver's
`command-error-reports --session <session id>` readout to inspect deliveries.
The readout derives its files from the selected session profile and is not
available for ordinary sessions.

The **Error report sent** status means the app accepted the asynchronous send
attempt. It does not prove that the local receiver got the request; the receipt
is independent delivery evidence. These steps check both. Every polling loop
has a deadline, every call after launch uses its returned session id, and each
scenario closes its sessions in `finally`.

```powershell
function Invoke-FmanDriver([string[]] $Arguments) {
    $result = & tools\fman_ui.bat @Arguments
    if ($LASTEXITCODE -ne 0) { throw "fman UI driver failed: $Arguments" }
    return ($result | ConvertFrom-Json)
}
function Wait-ForDialog([string] $Id) {
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        Start-Sleep -Milliseconds 100
        $readout = Invoke-FmanDriver @('dialog', '--session', $Id)
    } while ($null -eq $readout.dialog -and [DateTime]::UtcNow -lt $deadline)
    if ($null -eq $readout.dialog) { throw 'No error dialog appeared within 10 seconds.' }
    return $readout.dialog
}
function Wait-ForReceipt([string] $Id, [int] $Count) {
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        Start-Sleep -Milliseconds 100
        $readout = Invoke-FmanDriver @('command-error-reports', '--session', $Id)
    } while ($readout.receipt_count -lt $Count -and [DateTime]::UtcNow -lt $deadline)
    if ($readout.receipt_count -ne $Count) { throw "Expected $Count local report receipt(s)." }
    return $readout
}
function Start-CommandErrorFixture([bool] $OptIn) {
    $arguments = @('launch')
    if ($OptIn) { $arguments += '--command-error-fixture' }
    return Invoke-FmanDriver $arguments
}
```

**Ordinary-launch control.** The fixture command and receipt readout are absent,
and the launch result has no `command_error_fixture` metadata. The saved
settings also keep automatic reports and usage metrics disabled.

```powershell
$session = $null
try {
    $session = Start-CommandErrorFixture $false
    $id = $session.session_id
    if ($null -ne $session.command_error_fixture) { throw 'Ordinary launch returned fixture metadata.' }
    $commands = Invoke-FmanDriver @('commands', '--session', $id)
    if (($commands.application + $commands.pane) -contains 'ui_command_error_fixture') {
        throw 'Ordinary launch registered the fixture command.'
    }
    try { Invoke-FmanDriver @('command-error-reports', '--session', $id); throw 'Ordinary session exposed receipts.' }
    catch { if ($_.Exception.Message -notmatch 'not enabled') { throw } }
    $settings = Invoke-FmanDriver @('file-contents', "$($session.profile)\Local\Settings.json", '--session', $id)
    $saved = $settings.text | ConvertFrom-Json
    if ($saved.error_reports -ne $false -or $saved.usage_metrics -ne $false) {
        throw 'Automatic reporting or usage metrics were enabled.'
    }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```

**Opt-in startup and dismissal.** Startup has no error dialog, the launch
metadata names a loopback endpoint and a start identifier, and the receipt
count starts at zero. Run the synthetic command, inspect the real error text
and **Send report** button, dismiss with Escape, then confirm no receipt arrived.

```powershell
$session = $null
try {
    $session = Start-CommandErrorFixture $true
    $id = $session.session_id; $fixture = $session.command_error_fixture
    if ($fixture.command -ne 'ui_command_error_fixture' -or
        $fixture.endpoint -notmatch '^http://127\.0\.0\.1:' -or -not $fixture.start_id) {
        throw 'Fixture startup metadata is incomplete or not local.'
    }
    if ((Invoke-FmanDriver @('dialog', '--session', $id)).dialog) { throw 'Startup showed a dialog.' }
    if ((Invoke-FmanDriver @('command-error-reports', '--session', $id)).receipt_count -ne 0) {
        throw 'A report arrived before the fixture command ran.'
    }
    Invoke-FmanDriver @('command', $fixture.command, '--session', $id)
    $dialog = Wait-ForDialog $id
    if ($dialog.text -notmatch 'UI_COMMAND_ERROR_FIXTURE' -or
        $dialog.buttons -notcontains 'Send report') { throw 'The real error dialog is incomplete.' }
    Invoke-FmanDriver @('keys', 'Escape', '--session', $id)
    if ((Invoke-FmanDriver @('command-error-reports', '--session', $id)).receipt_count -ne 0) {
        throw 'Dismissing the error dialog sent a report.'
    }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```

**Manual send and receipt.** Start another opted-in session and run the fixture
command again. Inspect the dialog's real button labels, use Tab until focus is
visibly on **Send report** (confirm focus with `screenshot`), then press Return.
Poll status history and the receipt independently. Require one `manual` receipt
with the synthetic token and email redacted. Confirm automatic reporting stays
off after the manual send.

```powershell
$session = $null
try {
    $session = Start-CommandErrorFixture $true
    $id = $session.session_id; $fixture = $session.command_error_fixture
    Invoke-FmanDriver @('command', $fixture.command, '--session', $id)
    $dialog = Wait-ForDialog $id
    if ($dialog.buttons -notcontains 'Send report') { throw 'Send report is not a real dialog button.' }
    # Advance focus with Tab, inspect the dialog and screenshot, and stop on Send report.
    Invoke-FmanDriver @('keys', 'Tab', '--session', $id)
    Invoke-FmanDriver @('screenshot', "$env:TEMP\fman-command-error-focus.png", '--session', $id)
    # If focus is not yet on Send report, repeat Tab and inspect the focus each time.
    Invoke-FmanDriver @('keys', 'Return', '--session', $id)
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        Start-Sleep -Milliseconds 100
        $links = Invoke-FmanDriver @('links', '--session', $id)
        $sent = $links.status_messages | Where-Object { $_.text -match 'Error report sent' }
    } while (-not $sent -and [DateTime]::UtcNow -lt $deadline)
    if (-not $sent) { throw 'The success status did not appear within 10 seconds.' }
    $receipt = Wait-ForReceipt $id 1
    if ($receipt.reports[0].kind -ne 'manual' -or
        $receipt.reports[0].message -match 'fake_fixture_token_20503|fixture-report@example\.invalid') {
        throw 'The receipt kind or synthetic-value redaction is wrong.'
    }
    $settings = Invoke-FmanDriver @('file-contents', "$($session.profile)\Local\Settings.json", '--session', $id)
    $saved = $settings.text | ConvertFrom-Json
    if ($saved.error_reports -ne $false -or $saved.usage_metrics -ne $false) {
        throw 'Manual reporting changed an automatic setting.'
    }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```

**Restart and two-session isolation.** Keep two opted-in sessions open. Record
their start identifiers and verify zero receipts. Restart the first; its start
identifier must change and its new start must have zero receipts. The second
session's identifier and receipts remain unchanged. Close both sessions in
`finally`, even if restart or a check fails. Normal close and stale-session
cleanup stop each receiver with its owning app process.

```powershell
$first = $null; $second = $null
try {
    $first = Start-CommandErrorFixture $true
    $second = Start-CommandErrorFixture $true
    $firstId = $first.session_id; $secondId = $second.session_id
    $oldStart = $first.command_error_fixture.start_id
    $secondStart = $second.command_error_fixture.start_id
    if ((Invoke-FmanDriver @('command-error-reports', '--session', $firstId)).receipt_count -ne 0 -or
        (Invoke-FmanDriver @('command-error-reports', '--session', $secondId)).receipt_count -ne 0) {
        throw 'A fresh fixture session has stale receipts.'
    }
    Invoke-FmanDriver @('restart', '--session', $firstId)
    $firstReadout = Invoke-FmanDriver @('command-error-reports', '--session', $firstId)
    $secondReadout = Invoke-FmanDriver @('command-error-reports', '--session', $secondId)
    if ($firstReadout.start_id -eq $oldStart -or $firstReadout.receipt_count -ne 0) {
        throw 'Restart reused stale command-error evidence.'
    }
    if ($secondReadout.start_id -ne $secondStart -or $secondReadout.receipt_count -ne 0) {
        throw 'The other session changed during restart.'
    }
} finally {
    if ($null -ne $first) { Invoke-FmanDriver @('close', '--session', $first.session_id) }
    if ($null -ne $second) { Invoke-FmanDriver @('close', '--session', $second.session_id) }
}
```

The driver never accepts a caller-selected endpoint or receipt path. Do not
submit reports to fman-api during this check. Completing this recipe records
evidence for validation task #3092; implementing the fixture does not resolve
that task by itself.

### Record the command-error screenshot demo

Demo 60 (`visual-command-error-report`) runs the same opt-in fixture through
the screenshot recorder. `tools\create_media\run_fman_demo.bat` routes only
this demo to the foreground-owned `record-command-error-demo` driver command;
it passes the recorder port and requested capture size, then waits for receipt
collection and owned-session cleanup. The driver saves the validated local
receipt sequence to an absolute JSON path before cleanup. The launcher defaults
to `media\demos\visual-command-error-report\command-error-reports.json`; set
`FMAN_COMMAND_ERROR_EVIDENCE` to another absolute JSON path to override it.

The four Qt-uploaded stills are `command-error-dialog`,
`command-error-dismissed`, `command-error-send-focused` and
`command-error-sent`. They show the real marked error dialog, its dismissal,
the actual focused **Send report** control, and the active success status. Qt
uploads each still from inside fman, which is the capture fallback when the
desktop screenshot tool cannot capture the screen. The send targets only the
ephemeral receiver bound to `127.0.0.1`; automatic reports and usage metrics
remain disabled. The success status acknowledges the send attempt, while the
JSON receipt is the independent evidence that the local receiver got it.

The screenshot recorder invokes the driver with its live event socket and
dimensions, for example:

```bat
tools\fman_ui.bat record-command-error-demo --port <port> --width 1920 --height 1080 --evidence <absolute-json-path>
```

## Check a copied pane path: `clipboard-check`

After running fman's `copy_paths_to_clipboard` command in a disposable session,
`clipboard-check --pane N` compares the clipboard's exact text with that pane's
displayed path. It returns `pane`, `path`, `expected_text`, `matches`,
`no_chosen_files` and `ok`. `ok` is true only when the text matches and the pane
has no chosen files. A mismatch or chosen-file condition returns `ok: false`;
the result never includes unrelated clipboard text. The check only reads the
clipboard and must follow an actual copy action. `--forward-slashes` checks
forward slashes for a profile configured to copy paths that way.

This example opens the empty `folder` fixture and verifies both the copied path
and the no-chosen-files condition in the result. Always close the session in
`finally`, even if a command fails:

```powershell
$launch = tools\fman_ui.bat launch | ConvertFrom-Json
$session = $launch.session_id
try {
  tools\fman_ui.bat click --file folder --pane 0 --double --session $session
  tools\fman_ui.bat command copy_paths_to_clipboard --pane 0 --session $session
  tools\fman_ui.bat clipboard-check --pane 0 --session $session
}
finally {
  tools\fman_ui.bat close --session $session
}
```

When Core's `copy_paths_with_forward_slashes` setting is enabled, add
`--forward-slashes` to `clipboard-check`. The expected text is compared exactly,
including whitespace and path separators.

Before `command`, the driver also checks for an open dialog. It refuses a
command while a prompt or message box is open and reports its type and text;
answer it with keys first. Non-modal progress dialogs and tutorial overlays do
not block commands. Keys, typing and clicks remain available to answer a
prompt, subject to the pane-path fence.

The folder tree displays ancestors above the fixture, including folders on the
drive. Its highlighted folder is the pane location reported by `state`, while
`files --pane N` lists the underlying file list. Use `--deep` to exercise the
tree on a disposable nested fixture instead of navigating to a real folder.

Pass `--session <session_id>` from the `launch` result to address that session.
`wheel` requires this option. Commands that accept an omitted session ID use
the last launched session from the platform's temporary
`fman-ui/current.json`, but only while that is the only live session;
otherwise it refuses and lists the live ids. `close`, `restart` and `window`
never repoint `current.json` at their session when it names another run's
session. The driver never reads the user's normal fman profile.
The instance runs without user plugins by default; for FTP panes, see
"FTP and SFTP panes: use the FTP plugin's driver" below. It does not move or
click the real mouse. `launch --drop-plugin` opts into a disposable test plugin
that claims external file drops. fman's own dialogs can be inspected and answered.
Native Windows
Properties windows can be listed, captured with a whole-screen screenshot and
closed, but cannot be clicked or otherwise driven. A whole-screen screenshot
draws fman's own visible windows, including progress dialogs, and Properties
windows over the desktop in their real stacking order, even when other programs
cover them; other programs' windows remain as they appear on screen. The
installer subcommand can inspect and answer its Windows installer dialog.
Global hotkeys can only be checked with `global-hotkey-check`, which presses real
keys; see "Global hotkey across a restart" below. Other operating-system dialogs
cannot be driven, and neither can other programs' windows, such as a real text editor; for files
fman opens in an editor, launch with `--test-editor` and use `editor-file`.
Screenshots of video viewer areas are black.
With automation enabled, the isolated instance records web links instead of
opening a browser.

## Example: enter and confirm a file comment

Use the isolated fixture's `visible.txt` to confirm that typing reaches the
comment editor and that the saved value is returned when the editor is reopened.
The dialog readout's `value` is the current plain text; `ok: true` from typing
alone does not confirm that the text arrived or was saved. The same flow replaces
an existing comment, adds a second line with `Shift+Return`, and checks that
Escape leaves the previously saved comment intact.

Run the whole check in PowerShell so the session id from `launch` is passed to
every later command and the session is closed in `finally`, including on failure:

```powershell
$launch = tools\fman_ui.bat launch | ConvertFrom-Json
$session = $launch.session_id
try {
  tools\fman_ui.bat click --file visible.txt --pane 0 --session $session
  tools\fman_ui.bat command edit_comment --pane 0 --session $session
  tools\fman_ui.bat type "validation comment 2987" --session $session
  $current = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
  if ($current.value -cne 'validation comment 2987') { throw 'Comment text was not entered.' }
  tools\fman_ui.bat keys Return --session $session

  tools\fman_ui.bat command edit_comment --pane 0 --session $session
  $saved = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
  if ($saved.value -cne 'validation comment 2987') { throw 'Saved comment did not match.' }
  tools\fman_ui.bat keys Escape --session $session

  tools\fman_ui.bat command edit_comment --pane 0 --session $session
  tools\fman_ui.bat type "replacement ☃" --session $session
  tools\fman_ui.bat keys Shift+Return --session $session
  tools\fman_ui.bat type "second line" --session $session
  tools\fman_ui.bat keys Return --session $session
  tools\fman_ui.bat command edit_comment --pane 0 --session $session
  $saved = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
  if ($saved.value -cne "replacement ☃`nsecond line") { throw 'Multiline comment did not match.' }
  tools\fman_ui.bat keys Escape --session $session

  tools\fman_ui.bat command edit_comment --pane 0 --session $session
  tools\fman_ui.bat type "unsaved change" --session $session
  tools\fman_ui.bat keys Escape --session $session
  tools\fman_ui.bat command edit_comment --pane 0 --session $session
  $saved = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
  if ($saved.value -cne "replacement ☃`nsecond line") { throw 'Escape changed the saved comment.' }
  tools\fman_ui.bat keys Escape --session $session
}
finally {
  tools\fman_ui.bat close --session $session
}
```

## Fixtures for file-age shading, large folders and archives

The files in `ages` receive modification times relative to the launch time, so
each launch recreates the same age spread. Use `close` and then `launch` to reset
the fixture, including a hidden attribute or profile setting changed during a
check; use `restart` to keep those changes and the same profile. `--large N`
creates up to 250,000 files in a `large` folder in the generated left fixture
only. Files are empty by default, keeping ordinary launches quick.

Add `--large-text` to put a short identifying line in each generated file and a
separate `needle` line in files at indices 0, 10,000, 20,000, and so on. The
option requires a positive `--large` count and cannot be combined with a caller
provided `--left` folder. A supplied `--right` folder is left alone. The archive
fixture keeps its separate 50,000-file limit.

The FileMention index defaults to 1,000,000 entries. To exercise the same cap
with the driver's 250,000-file fixture, set a private profile override to
200,000. The focused recordings in demos 62 and 63 use that fixture with a
fresh profile: demo 62 sets `file_index_max_entries` to 200,000, while demo 63
omits the override and keeps the shipped default. Both set
`quicksearch_progress` to `count`.

The `listing-check` command distinguishes a folder that is still loading from
one whose visible row count is zero. It reports `ready: true` only when one
compact snapshot has both the requested path and exact row count. The check
polls at most every 250 ms, up to 600,000 ms, and caps each request timeout by
the remaining wait budget. A request timeout is retried while time remains;
authentication, HTTP errors, refused connections and malformed responses
remain immediate command errors. When the wait expires, `ready` is false and
`timeout_reason` is `timed_out`; `path` and `row_count` contain the last valid
snapshot, or are null when no snapshot arrived. `last_request_error` contains
the most recent request timeout when one occurred. The deadline bounds socket
operations and polling, but is not a hard real-time cancellation guarantee.

`--wait 0` makes one request with the normal three-second request timeout and
does not retry or sleep. Check `ready` before beginning any progress
observation, so a slow request cannot leave that observation starting from an
unconfirmed folder state. `files` remains an immediate full-list read.

For an @ truncation check, independently count the generated files, enter the
folder, and wait for the exact visible row count before searching. `--large-text`
is optional for @ checks.

```powershell
$launchJson = tools\fman_ui.bat --% launch --large 250000 --core-settings "{""file_index_max_entries"":200000,""quicksearch_progress"":""count""}"
$launch = $launchJson | ConvertFrom-Json
$session = $launch.session_id
$large = Join-Path $launch.left 'large'
try {
  $diskCount = (Get-ChildItem -LiteralPath $large -File | Measure-Object).Count
  $sample = Get-ChildItem -LiteralPath $large -File | Select-Object -First 5 -ExpandProperty Name
  tools\fman_ui.bat click --file large --double --pane 0 --session $session
  tools\fman_ui.bat listing-check --pane 0 --path $large --count $diskCount `
    --wait 120000 --session $session
  # Open FileMention and record its visible count and limit indication.
  tools\fman_ui.bat screenshot tickets\20591\attach\limit-check.png --session $session
}
finally {
  tools\fman_ui.bat close --session $session
}
```

The focused recording demos open FileMention after `listing-check`-equivalent
pane readiness and capture its settled progress label. Record either with
`cmd /c tools\demos_record.bat --demo 62 --stills-only --output <folder>` or
the same command with `--demo 63`. Each uses an isolated profile named
`%TEMP%\fman-file-mention-<id>-<unique suffix>` and the existing disposable
left/right fixture folders. The launcher refuses an existing profile. Fixture
generation starts only after the recorder has connected to fman.

The pane listing count (250,000 visible rows), the FileMention index count,
and a settled completion label are separate observations. A `checking` label
is not completion and does not prove a stored index was used. Demo 62 succeeds
only on the localized 200,000 limit label; demo 63 succeeds only on the
localized 250,000 files label, with the busy indicator hidden. During waits,
the app uploads `file-mention-limit-waiting` or
`file-mention-default-waiting` as a heartbeat. Success uploads the matching
`*-listing` and `*-result` stills; a missing result uploads `*-timeout` and
fails the recording. Qt-rendered still uploads are the fallback when native
screen capture is unavailable; the pictures do not measure indexing speed.

The older driver workflow above can still establish disk and pane counts, but
an unsettled progress label is inconclusive for the index cap. The override
tests the production cap without generating over a million files.

For # progress, use a separate fresh session with `--large 150000 --large-text`,
enter `large`, and search for `needle`; its 15 sparse matches let the scan
continue through the folder. An absent query such as `absent-marker` can
exercise a full zero-hit scan. Wait for 150,000 visible rows with
`listing-check` before starting the search. Keep the explicit session id on
every command and close it in `finally`. An already cached @ index differs from
a cold scan, so use a fresh launch/profile for cold indexing. Generating and
deleting hundreds of thousands of files takes time and disk space.

`--previous-version` writes the supplied version into the isolated profile's
saved session, so startup shows the update message and its Changelog link.
`links` reads the recent web addresses opened by fman and the link addresses in
recent status messages. Status messages remain in this readout after they fade
from the status bar.

## Office and PDF content search (validation task #3285)

`launch --document-fixtures` creates the following files in the generated
left pane's `documents` folder. Each marker occurs in the file's content.

| File | Content marker |
| --- | --- |
| `word.docx` | `fmanwordneedle` |
| `sheet.xlsx` | `fmanexcelneedle` |
| `slides.pptx` | `fmanpptneedle` |
| `text.odt` | `fmanodtneedle` |
| `selectable.pdf` | `fmanpdfneedle` |
| `control.txt` | `fmancontrolneedle` |

The PDF contains selectable text. `--document-pdfs N` adds 0–2,000 PDFs
(default 0) in `documents/pdf-batch/`. The batch starts at `sample-0001.pdf`
with marker `fmanbatchneedle0001`. Positive counts require
`--document-fixtures`. The fixture uses the generated left pane, so the
driver rejects `--left`, `--mapped-drive`, `--first-start`, and `--demo`
with this option. A supplied `--right` is allowed and left alone.

The launch result and saved session expose `document_fixtures` with
`manifest`, `corpus`, `receipt_folder`, `samples` (the six base fixtures),
and `batch_count`. The manifest at `<session>/document_fixtures.json` is
outside the searched folder. It holds `session_id`, absolute `corpus`,
`batch_count`, and `entries`. Each entry has an absolute `path`, byte
`size`, `sha256`, content `marker`, and expected `snippet`. Use it for
expectations and retain the actual `dialog`, `state`, and receipt responses
as observations.

The disposable profile maps the five document suffixes to a private
receiver. It writes one receipt per delivery of an unchanged, manifested
file. Read them with `document-open-receipts --session <id>`, which requires
the session id exactly once. The result is `{session_id, count, receipts}`;
each receipt has a unique `id`, `session_id`, absolute `path`, byte `size`,
`sha256`, and UTC `received_at`. An unused receiver returns an empty list.
The readout fails on invalid or foreign records and when there are more
than 100 receipt files or a receipt exceeds 16 KiB. Restart keeps the
fixtures and receipts. Close removes them with the disposable profile.

### Windows PowerShell recipes

Run the helpers and recipes from the checkout root in the same PowerShell
session. The `Select` run starts with both document settings at their defaults.
The `Open` run uses a separate profile with document search enabled, Enter set
to open, and a 256-PDF batch. Each launch uses count-mode progress.

The query check polls `dialog` for the intended `value`, a visible count
label with `progress.busy: false`, and the expected rows together. Null
progress is insufficient for completion. An empty result must match again
on the next poll, giving the UI time to refresh. Keep the dialog output
separate from the manifest used to construct the expected row. The paced
typing reports show actual queries and rows between key presses. Use the
separate settled dialog observations for the final verdict.

```powershell
function Invoke-FmanDocumentDriver {
    $output = & .\tools\fman_ui.bat @args
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) { throw "Driver $($args[0]) failed ($exitCode). $output" }
    ($output -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
}

function Wait-FmanDocumentEvidence([string] $Label, [scriptblock] $Observe, [int] $Consecutive = 1) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $matchesInARow = 0
    do {
        $observation = & $Observe
        if ($null -ne $observation) {
            $matchesInARow++
            if ($matchesInARow -eq $Consecutive) { return $observation }
        } else {
            $matchesInARow = 0
        }
        Start-Sleep -Milliseconds 250
    } while ($clock.Elapsed.TotalSeconds -lt 30)
    throw "Timed out waiting for $Label"
}

function Wait-FmanDocumentQuery($Session, [string] $Query, [string] $ExpectedTitle = '') {
    $consecutive = if ($ExpectedTitle) { 1 } else { 2 }
    Wait-FmanDocumentEvidence "settled progress and expected rows for $Query" {
        $popup = (Invoke-FmanDocumentDriver dialog --session $Session).dialog
        if ($popup.type -notin @('Quicksearch', 'QuicksearchWindow') -or
            $popup.value -cne $Query -or $null -eq $popup.items -or
            $popup.progress.busy -isnot [bool] -or $popup.progress.busy -or
            [string]::IsNullOrWhiteSpace($popup.progress.text)) { return }
        if ($ExpectedTitle) {
            if ($popup.items.Count -eq 1 -and $popup.current_index -eq 0 -and
                $popup.items[0].title -ceq $ExpectedTitle) { $popup }
        } elseif ($popup.items.Count -eq 0) {
            $popup
        }
    } $consecutive
}

function Set-FmanDocumentSearch($Session, [bool] $Enabled) {
    Invoke-FmanDocumentDriver keys Ctrl+Shift+P --session $Session | Out-Null
    Invoke-FmanDocumentDriver type 'Toggle document content search' --session $Session | Out-Null
    $label = 'Toggle document content search'
    Wait-FmanDocumentEvidence $label {
        $popup = (Invoke-FmanDocumentDriver dialog --session $Session).dialog
        if ($null -ne $popup.current_index -and
            $popup.items[$popup.current_index].title -eq $label) { $popup }
    } | Out-Null
    Invoke-FmanDocumentDriver keys Return --session $Session | Out-Null
    $state = if ($Enabled) { 'on' } else { 'off' }
    $message = "Document content search: $state"
    Wait-FmanDocumentEvidence $message {
        $history = (Invoke-FmanDocumentDriver links --session $Session).status_messages
        if ($history -and $history[-1].text -ceq $message) { $history[-1] }
    }
}

function Start-FmanDocumentQuery($Session, [string] $Marker) {
    Invoke-FmanDocumentDriver keys '#' --settle 0 --session $Session | Out-Null
    Wait-FmanDocumentEvidence 'opening # search' {
        $popup = (Invoke-FmanDocumentDriver dialog --session $Session).dialog
        if ($popup.type -in @('Quicksearch', 'QuicksearchWindow') -and $popup.value -ceq '#') {
            $popup
        }
    } | Out-Null
    Invoke-FmanDocumentDriver type $Marker --settle 0 --session $Session | Out-Null
}

function Test-FmanDocumentSearch {
    param(
        [Parameter(Mandatory)] [ValidateSet('Select', 'Open')] [string] $Mode,
        [string] $FrozenExecutable,
        [string] $EvidenceDirectory
    )
    $settings = '{"quicksearch_progress":"count"}'
    if ($Mode -eq 'Open') {
        $settings = '{"quicksearch_progress":"count","search_documents":true,"search_documents_enter":"open"}'
    }
    # The Windows batch wrapper needs the inner JSON quotes escaped.
    $launchArgs = @('launch', '--document-fixtures', '--core-settings', $settings.Replace('"', '\"'))
    if ($Mode -eq 'Open') { $launchArgs += @('--document-pdfs', '256') }
    if ($FrozenExecutable) { $launchArgs += @('--frozen-exe', $FrozenExecutable) }
    $session = $null
    try {
        $output = & .\tools\fman_ui.bat @launchArgs
        $launchExit = $LASTEXITCODE
        if ($output) {
            $launch = ($output -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
            $session = $launch.session_id
        }
        if ($launchExit -ne 0 -or -not $session) { throw "Launch failed ($launchExit). $output" }
        $launch.build

        $expected = Get-Content -LiteralPath $launch.document_fixtures.manifest -Raw -ErrorAction Stop |
            ConvertFrom-Json -ErrorAction Stop
        $pdf = $expected.entries | Where-Object marker -EQ 'fmanpdfneedle'
        if ($Mode -eq 'Select') {
            Start-FmanDocumentQuery $session $pdf.marker
            Wait-FmanDocumentQuery $session "#$($pdf.marker)"
            Invoke-FmanDocumentDriver keys Escape --session $session | Out-Null

            Set-FmanDocumentSearch $session $true
            $settingsPath = Join-Path $launch.profile 'Plugins\User\Settings\Core Settings (Windows).json'
            $saved = Invoke-FmanDocumentDriver file-contents $settingsPath --bytes 65536 --session $session
            if ($saved.truncated -or
                ($saved.text | ConvertFrom-Json -ErrorAction Stop).search_documents -ne $true) {
                throw 'Document search on was not saved'
            }
            $saved

            $leftUrl = 'file://' + $launch.left.Replace('\', '/')
            $corpusUrl = 'file://' + $expected.corpus.Replace('\', '/')
            $documents = @($expected.entries | Where-Object marker -NE 'fmancontrolneedle')
            if ($documents.Count -ne 5) { throw 'Expected five document samples' }
            foreach ($entry in $documents) {
                $row = "documents/$([IO.Path]::GetFileName($entry.path))  $($entry.snippet)"
                Start-FmanDocumentQuery $session $entry.marker
                Wait-FmanDocumentQuery $session "#$($entry.marker)" $row
                Invoke-FmanDocumentDriver keys Return --settle 0 --session $session | Out-Null
                $cursorUrl = 'file://' + $entry.path.Replace('\', '/')
                Wait-FmanDocumentEvidence "placing the cursor on $($entry.path)" {
                    $state = Invoke-FmanDocumentDriver state --session $session
                    $pane = $state.panes[$state.active_pane]
                    if ($pane.path -eq $corpusUrl -and $pane.cursor -eq $cursorUrl -and
                        $pane.selection.Count -eq 0) { $state }
                }
                # Search from the original left pane for the next document.
                Invoke-FmanDocumentDriver keys Ctrl+Up --settle 0 --session $session | Out-Null
                Wait-FmanDocumentEvidence 'returning to the left fixture root' {
                    $state = Invoke-FmanDocumentDriver state --session $session
                    if ($state.panes[$state.active_pane].path -eq $leftUrl) { $state }
                } | Out-Null
            }
            $receipts = Invoke-FmanDocumentDriver document-open-receipts --session $session
            if ($receipts.count -ne 0) { throw 'Default Enter produced an opening receipt' }

            Set-FmanDocumentSearch $session $false
            $saved = Invoke-FmanDocumentDriver file-contents $settingsPath --bytes 65536 --session $session
            $savedValue = ($saved.text | ConvertFrom-Json -ErrorAction Stop).search_documents
            if ($saved.truncated -or ($null -ne $savedValue -and $savedValue -ne $false)) {
                throw 'Document search off was not restored'
            }
            $saved
            Start-FmanDocumentQuery $session $pdf.marker
            Wait-FmanDocumentQuery $session "#$($pdf.marker)"
            Invoke-FmanDocumentDriver keys Escape --session $session | Out-Null
        } else {
            $before = Invoke-FmanDocumentDriver document-open-receipts --session $session
            Start-FmanDocumentQuery $session $pdf.marker
            Wait-FmanDocumentQuery $session "#$($pdf.marker)" "documents/selectable.pdf  $($pdf.snippet)"
            Invoke-FmanDocumentDriver keys Return --settle 0 --session $session | Out-Null
            Wait-FmanDocumentEvidence 'receiving the opened PDF' {
                $after = Invoke-FmanDocumentDriver document-open-receipts --session $session
                $new = @($after.receipts | Where-Object { $_.id -notin $before.receipts.id })
                if ($new.Count -gt 0) {
                    if ($new.Count -ne 1 -or $new[0].path -ne $pdf.path -or
                        $new[0].size -ne $pdf.size -or $new[0].sha256 -cne $pdf.sha256) {
                        throw 'Expected one new receipt for the exact PDF'
                    }
                    $after
                }
            }

            $batch = $expected.entries | Where-Object marker -EQ 'fmanbatchneedle0256'
            Start-FmanDocumentQuery $session 'fmanbatchneedle02'
            Invoke-FmanDocumentDriver type-paced '56' --target popup --interval 25 --settle 0 --session $session
            $row = "documents/pdf-batch/sample-0256.pdf  $($batch.snippet)"
            Wait-FmanDocumentQuery $session "#$($batch.marker)" $row
            if ($EvidenceDirectory) {
                $png = Join-Path $EvidenceDirectory "$session-pdf-search.png"
                Invoke-FmanDocumentDriver screenshot $png --session $session
            }
            Invoke-FmanDocumentDriver type-paced '99' --target popup --interval 25 --settle 0 --session $session
            Wait-FmanDocumentQuery $session "#$($batch.marker)99"
            Invoke-FmanDocumentDriver keys Escape --session $session | Out-Null
        }
    } finally {
        if ($session) { Invoke-FmanDocumentDriver close --session $session | Out-Null }
    }
}

Test-FmanDocumentSearch -Mode Select
Test-FmanDocumentSearch -Mode Open
```

In the Select run, compare the emitted pane `path`, `cursor`, and
`selection` fields. The cursor should point to the result in the document
folder and the explicit selection should stay empty. The second palette
toggle restores effective document search off. The saved Windows settings
may omit the key because the shipped default is already false. In the Open
run, the Enter override belongs only to that session, and close discards
it. The receipt is evidence of delivery through fman's file-type action.

For a picture of the settled PDF popup, pass `-EvidenceDirectory` to the
Open run. Use a directory outside the session, such as the ticket's
`attach/validation/` folder. Plain `screenshot` grabs the popup through
Qt and can capture it with Qt running offscreen, provided Qt paints it and
the image meets the driver's size checks. `screenshot --screen` needs a
visible desktop. Use the structured observations for the interaction checks.

The examples above launch the checkout. To repeat against a Windows artifact,
set `$frozenExe` to the absolute path of `fman.exe` in the unpacked bundle
and use the [frozen launch lifecycle](#pane-terminal-and-frozen-build-validation-task-3095).

```powershell
Test-FmanDocumentSearch -Mode Select -FrozenExecutable $frozenExe
Test-FmanDocumentSearch -Mode Open -FrozenExecutable $frozenExe -EvidenceDirectory $env:TEMP
```

Keep the emitted `build.driver_checkout` with checkout evidence. For a
frozen run, also keep `build.frozen_artifact`, including its executable
path, file version and SHA-256. The launched artifact must contain the
document search and popup progress readout. A current driver can generate
fixtures for an older binary, so assess progress support from the launched
build and its actual `dialog` replies. A missing or null progress readout
leaves the settled-query check inconclusive.

### What task #3285 can check with this driver

- Steps 1–3 and 7 can use the generated documents, the PDF search with
  document search off, the palette toggle in both directions, the saved
  settings, and the five completed document rows with no line numbers.
  Checking that the executable is the newest Windows release still
  requires matching the actual artifact identity to the current release.
- Step 4 can check the pane path and cursor after default Enter.
- Step 5 can check Enter in open mode with a fresh receiver receipt. The
  disposable settings are discarded on close. Opening in the usual
  Windows Office or PDF app and restoring any settings edited in the
  real profile still require a check on the target Windows installation.
- Step 6 can check paced input, the final matching and empty queries,
  and extraction from the selectable PDF. The newest-release part of
  that step needs the identified current Windows artifact.

Run the checklist separately from the driver implementation.

## Paced typing in large folders

Run `type-paced <text> --target popup|pane --session <id>` to record the full
displayed model before typing, after each character, and after a final pause.
Use `--target popup` for an open Quicksearch dialog and `--target pane` for
the active pane (pane 0) with no dialog open. The command accepts 1–64
printable characters, `--interval` from 1 to 10,000 ms (default 100), and
`--settle` from 0 to 10,000 ms (default 1,000). The requested gap total
(`(characters - 1) × interval`) plus the final wait may be at most 60,000 ms.

Run the following function from the checkout root. Each call creates a fresh
profile and a disposable fixture with 150,000 text files. Set each evidence
path to a writable file in an existing folder outside the session. A fresh
`Name` or `Contents` run without `-Refine` observes the cold search.

```powershell
function Invoke-PacedFmanDriver {
  & .\tools\fman_ui.bat @args
  if ($LASTEXITCODE -ne 0) { throw "fman UI driver failed (exit $LASTEXITCODE): $($args[0])" }
}

function Test-FmanPacedSearch {
  param(
    [Parameter(Mandatory)] [ValidateSet('Name', 'Contents', 'Filter')] [string] $Mode,
    [Parameter(Mandatory)] [string] $Evidence,
    [switch] $Refine,
    [ValidateSet('0000.txt', '00000.txt')] [string] $NameSuffix = '0000.txt'
  )

  $session = $null
  try {
    $launch = Invoke-PacedFmanDriver launch --large 150000 --large-text | ConvertFrom-Json
    $session = $launch.session_id
    if (-not $session) { throw 'Launch returned no session id' }
    $large = Join-Path $launch.left 'large'
    $diskCount = (Get-ChildItem -LiteralPath $large -File -ErrorAction Stop | Measure-Object).Count
    if ($diskCount -ne 150000) { throw "Expected 150000 fixture files, found $diskCount" }

    Invoke-PacedFmanDriver click --file large --double --pane 0 --session $session | Out-Null
    $listing = Invoke-PacedFmanDriver listing-check --pane 0 --path $large `
      --count 150000 --wait 120000 --session $session | ConvertFrom-Json
    if ($listing.ready -ne $true) { throw "Pane is not ready (rows: $($listing.row_count))" }
    $before = Invoke-PacedFmanDriver files --pane 0 --session $session | ConvertFrom-Json
    if ($before.files.Count -ne 150000) { throw 'Full baseline list has the wrong count' }

    $target = 'pane'
    $text = 'file_000'
    $interval = 100
    if ($Mode -eq 'Filter') {
      $interval = 300
    } else {
      $target = 'popup'
      $marker = '@'
      if ($Mode -eq 'Contents') {
        $marker = '#'
        $text = 'needle'
        $interval = 300
      }
      Invoke-PacedFmanDriver keys $marker --session $session | Out-Null
      $popup = (Invoke-PacedFmanDriver dialog --session $session | ConvertFrom-Json).dialog
      if ($popup.type -notin @('Quicksearch', 'QuicksearchWindow') -or $popup.value -ne $marker) {
        throw "Expected the $marker search popup with its initial query"
      }
      $popup | Select-Object type, title, value
    }

    if ($Refine) {
      $seed = if ($Mode -eq 'Contents') { 'need' } else { 'file_0' }
      Invoke-PacedFmanDriver type $seed --settle 1000 --session $session | Out-Null
      $start = [System.Diagnostics.Stopwatch]::StartNew()
      do {
        if ($target -eq 'popup') {
          $popup = (Invoke-PacedFmanDriver dialog --session $session | ConvertFrom-Json).dialog
          $ready = $popup.type -in @('Quicksearch', 'QuicksearchWindow') -and
            $popup.value -ceq "$marker$seed" -and $popup.items.Count -gt 0
        } else {
          $rows = (Invoke-PacedFmanDriver files --pane 0 --session $session | ConvertFrom-Json).files
          $ready = $rows.Count -gt 0 -and $rows.Count -lt $before.files.Count
        }
        if (-not $ready) { Start-Sleep -Milliseconds 250 }
      } until ($ready -or $start.Elapsed.TotalSeconds -ge 120)
      if (-not $ready) { throw 'No initial rows for the refinement query' }
      if ($Mode -eq 'Name') {
        $text = $NameSuffix
        $interval = 300
      } else {
        $text = $text.Substring($seed.Length)
      }
    }

    Invoke-PacedFmanDriver type-paced $text --target $target --interval $interval `
      --settle 1000 --session $session > $Evidence
    $report = Get-Content -LiteralPath $Evidence -Raw -ErrorAction Stop | ConvertFrom-Json
    $report.letters | Select-Object character, text_sent, actual_gap_ms, late_by_ms,
      @{Name='observed_query'; Expression={$_.snapshot.query}},
      @{Name='rows'; Expression={$_.snapshot.count}}

    Invoke-PacedFmanDriver keys Escape --session $session | Out-Null
    $after = Invoke-PacedFmanDriver files --pane 0 --session $session | ConvertFrom-Json
    if ($after.files.Count -ne $before.files.Count -or
        (Compare-Object $before.files $after.files -CaseSensitive -SyncWindow 0 |
          Select-Object -First 1)) {
      throw 'Escape did not restore the full pane list in its original order'
    }
  } finally {
    if ($session) { Invoke-PacedFmanDriver close --session $session | Out-Null }
  }
}

Test-FmanPacedSearch -Mode Name     -Evidence (Join-Path $env:TEMP 'fman-name-paced.json')
Test-FmanPacedSearch -Mode Contents -Evidence (Join-Path $env:TEMP 'fman-contents-paced.json')
Test-FmanPacedSearch -Mode Filter   -Evidence (Join-Path $env:TEMP 'fman-filter-paced.json')
Test-FmanPacedSearch -Mode Contents -Refine -Evidence (Join-Path $env:TEMP 'fman-refine-paced.json')
Test-FmanPacedSearch -Mode Name -Refine -Evidence (Join-Path $env:TEMP 'fman-name-match.json')
Test-FmanPacedSearch -Mode Name -Refine -NameSuffix '00000.txt' `
  -Evidence (Join-Path $env:TEMP 'fman-name-no-match.json')
```

With `-Refine`, the function first types a prefix and waits to see nonempty
results. The timed portion then appends the remaining characters. This lets
you observe what happens to existing rows while the query changes. The
`needle` marker occurs in 15 fixture files. After Escape, the function compares
the pane file URLs against the original pre-search list in displayed order.

With typing delay enabled, both `Name -Refine` runs start from a nonempty
`@file_0` list and request 300 ms between characters. Compare the ordered
rows with the baseline while the actual gaps stay below 500 ms. A measured
gap of 500 ms or more is a quiet period and can let the list update. After
the final pause, check the full query and its results. Appending `0000.txt`
produces `@file_00000.txt` and should show `file_00000.txt` among the matches.
The original validation appended `00000.txt`, which adds an extra zero and
produces `@file_000000.txt`. That run should settle to an empty list. When
typing delay is set to zero, results can update between keystrokes as they
arrive.

The evidence JSON identifies the session, target, `interval_ms`, `settle_ms`,
and `elapsed_ms`. `baseline`, `letters[].snapshot`, and `final_observation`
contain the full ordered `items` for a popup or `files` for a pane, with a
`count` taken from the list. Popup samples include the actual `query`, `title`,
`footer`, and `current_index`. Read `text_sent` as the cumulative input for
the current run. To inspect the exact lists and compare them, load the chosen
JSON file and read `$report.baseline`, `$report.letters[0].snapshot`, and
`$report.final_observation`.

All `*_ms` timestamps are monotonic offsets from the end of the baseline
read, so the baseline starts at a negative offset. Each letter records the
start and end of its key request, the actual gap from the previous send
start (null for the first letter), and lateness against its scheduled start.
Each snapshot brackets the list read with `start_ms` and `end_ms`. The driver
checks the destination again before sending each character. Full-list reads
and target checks can stretch the gap beyond the requested interval. The
next gap starts at the actual send, so the driver never sends a burst to
catch up. The final observation starts at least the requested wait after
the last send starts.

Each sample is a point observation of the displayed model, including offscreen
rows. A delayed final sample or an unchanged list by itself cannot establish
that a search completed. Use the later validation to confirm the installed
release and judge how the wait feels during normal use.

## Timed status visibility checks

`status` reads the current status snapshot immediately. Its `message_id`,
`message_text` and `shown_at_ms` identify the last explicit message, even after
it clears. `current_text` is the label text now; `active` and `visible` report
the timer state and sampled Qt visibility. The two timestamps are milliseconds
on fman's process-local monotonic clock.

`status-check` acquires one active message whose text contains `--contains`
and observes that same message at the requested offsets. It accepts a message
already active when the command starts. `--after-id` requires a newer identity;
`--wait` sets the acquisition wait in milliseconds. By default it checks at
1000, 4000, 7500 and 9000 ms and waits up to 5000 ms for a matching message.
Supply 1-32 distinct, strictly increasing offsets from 0 to 60000 ms with
`--at MS ...`; `--wait` also accepts 0 to 60000 ms.

The result includes the target message identity, text and appearance timestamp.
Each checkpoint includes `requested_ms`, actual `elapsed_ms` from the target's
`shown_at_ms`, `late_by_ms`, `missed`, `visible` and its full `snapshot`.
Samples more than 250 ms late are marked `missed` with `visible: null`; missed
observations cannot prove that the message was visible. A late start therefore
reports missed early checkpoints. Read actual sample times rather than treating
the nominal offsets as exact evidence of an eight-second lifetime. A result
with `found: false` and `reason: "timed_out"` means no active match was acquired;
transport, authentication, malformed-response and unsupported-route failures
remain command errors with a nonzero exit status.

Both commands are read-only and use the selected session's authenticated
scripting API. They sample Qt state at request time: they do not continuously
monitor pixels, detect content covering the window, or establish that a message
is readable in a video. The same readout works for Copy, Move, extraction and
Robocopy messages without operation-specific probes.

This example uses the launch fixtures. It copies into the empty `folder` on the
right, so it avoids overwriting the root `visible.txt`. The commands only show
how to collect timing evidence; do not treat them as a duration pass/fail test.

```powershell
$launch = tools\fman_ui.bat launch | ConvertFrom-Json
$session = $launch.session_id
try {
  $baseline = tools\fman_ui.bat status --session $session | ConvertFrom-Json
  tools\fman_ui.bat click --file folder --pane 1 --double --session $session
  tools\fman_ui.bat click --file visible.txt --pane 0 --session $session
  tools\fman_ui.bat command copy --pane 0 --session $session
  $prompt = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
  if (-not $prompt.dialog -or $prompt.dialog.type -ne 'Prompt') {
    throw 'The Copy destination prompt did not appear.'
  }
  tools\fman_ui.bat keys Return --session $session
  tools\fman_ui.bat status-check --after-id $baseline.message_id `
    --contains 'Copied ' --at 1000 4000 7500 9000 --session $session |
    ConvertFrom-Json
}
finally {
  tools\fman_ui.bat close --session $session
}
```

`--core-settings` accepts a JSON object and writes it to the isolated profile's
Core `Core Settings.json` before fman starts. Supported age-shading settings
include `file_age_shading`, `file_age_scale` (`log` or `steps`),
`file_age_style` (`transparency`, `tint`, or `bold`), and
`file_age_full_days`. fman reads these settings once at startup, so launch a new
session to try a different style or scale. The theme changes live with the
`Select theme` palette command; compact view, hidden files, and shading can be
changed with their palette commands.

`--test-editor` sets a stand-in text editor as the isolated profile's `editor`
in `Core Settings.json`, so Edit theme (and other Edit commands) open their file
without the "Editor is currently not configured. Please pick one." prompt. The
stand-in only records which file fman handed it; change that file with
`editor-file` (see [Test editor and `editor-file`](#test-editor-and-editor-file)).
It is opt-in, so an ordinary session still shows the prompt and the prompt stays
checkable. Combining it with an `editor` key in `--core-settings` is refused.

`--deep N` creates a six-level `deep/level_1/.../level_6` folder tree in the
left fixture, with `N` empty `sibling_0000`-style folders at each level above
`level_6`. The maximum is 5000 siblings per level. It is opt-in; `launch` adds
the absolute `level_6` path as `deep` in its JSON result and saved session when
`N` is greater than zero. Caller-provided `--left` folders are not changed.

Add `--deep-files N` to put `N` empty `file_00000.txt`-style files directly
in each of the six parents, `deep` and `level_1` through `level_5`. Each
parent also contains the requested sibling folders and its next level folder.
`level_6` stays empty. The file count defaults to zero and accepts up to
40,000 per parent (240,000 files total). A positive count requires a positive
`--deep` count and is refused with `--left` or `--mapped-drive`.

For example, `launch --deep 2 --deep-files 5000` creates 5,000 files and three
folders in each parent. Add `--frozen-exe <unpacked-build>\fman.exe` to check
an unpacked Windows build. The driver creates all files synchronously before
starting fman. Close the session to remove the generated tree and profile.
The fixture gives fman thousands of entries to load, and the time it takes
depends on the machine.

`--archive N` creates `archive.zip` in the left fixture with `N` small text
files spread across the root and a four-level folder chain. This fast default
does not include the large member. Add `--archive-large-file` when a
responsiveness check needs `large_file.bin`, exactly 4 294 967 296 bytes
(4 GiB) of fixed content. The archive uses `ZIP_STORED`, so the large file
remains large on disk; the maximum is 50000 small files. Archive creation is
opt-in, and `launch` reports the absolute archive path as `archive` when `N` is
greater than zero. Caller-provided `--left` folders are not changed. Every
entry stores a creation time of 2020-01-02 03:04:05 UTC and a modified time of
2021-06-07 08:09:10 UTC. 7-Zip and fman show these in local
time using the machine's current UTC offset; on a Europe/Berlin machine in
winter, Created is `02.01.20 04:04` and Modified is `07.06.21 09:09`. Folders
inside the archive have no entries of their own and show no Created value.

To check the Created column, run `launch --archive 3`, open `archive.zip`, and
read the Created values in the listing. Zip panes show the Created column by
default:

```bat
tools\fman_ui.bat launch --archive 3
tools\fman_ui.bat click --file archive.zip --double --pane 0
```

Open the archive, inspect its listing, then select the large file and start a
copy to the right pane:

```bat
tools\fman_ui.bat launch --archive 20000 --archive-large-file
tools\fman_ui.bat click --file archive.zip --double --pane 0
tools\fman_ui.bat files --pane 0
tools\fman_ui.bat click --file large_file.bin --pane 0
tools\fman_ui.bat keys F5
tools\fman_ui.bat dialog
```

Poll `dialog` while the copy runs. Its `progress.value` should advance across
successive reads before the copy completes.

This follows validation task #2227. Convert the `deep` path from the first
command's JSON result to a `file://` URL with forward slashes (for example,
`D:\\temp\\fman-ui\\session\\left\\deep` becomes
`file://D:/temp/fman-ui/session/left/deep`) and use it in the
`open_directory` argument. The tree opens on the deep fixture, so the following
check exercises its long chain and sibling folders without opening a real
drive folder:

```bat
tools\fman_ui.bat launch --deep 300
tools\fman_ui.bat command open_directory "{\"url\":\"file://D:/.../deep/level_6\"}" --pane 0
tools\fman_ui.bat command toggle_folder_tree --pane 0
tools\fman_ui.bat state
tools\fman_ui.bat screenshot %TEMP%\fman-deep-tree.png
tools\fman_ui.bat keys F7
tools\fman_ui.bat dialog
tools\fman_ui.bat command new_folder --pane 0
tools\fman_ui.bat keys Escape
tools\fman_ui.bat keys Home
tools\fman_ui.bat keys F7
tools\fman_ui.bat keys Escape
tools\fman_ui.bat state
tools\fman_ui.bat close
```

## Check rapid Go Up in a file-heavy tree

Run this from the checkout root in PowerShell. It repeats the same checks in
three fresh sessions, first with default Core settings, then with
`go_up_first_press_waits=true`, and finally with `typing_delay_ms=0`. Keep the
launch result for each session. On Windows, convert the returned `deep` path
from `D:\...\level_6` to fman's `file://D:/.../level_6` form before passing
it to `open_directory`.

```powershell
function Invoke-GoUpDriver {
  $json = & .\tools\fman_ui.bat @args
  if ($LASTEXITCODE -ne 0) { throw "Driver $($args[0]) failed. $json" }
  $json | ConvertFrom-Json -ErrorAction Stop
}

function Confirm-GoUpListing($session, $path, $count) {
  $listing = Invoke-GoUpDriver listing-check --pane 0 --path $path `
    --count $count --wait 30000 --session $session
  if (-not $listing.ready) {
    throw "Expected $count entries at $path. Observed $($listing.row_count) at $($listing.path)."
  }
  $listing
}

function Confirm-GoUpCursor($session, $parent, $child) {
  $listing = Confirm-GoUpListing $session $parent 5003
  $pane = (Invoke-GoUpDriver state --session $session).panes[0]
  if ($pane.path -ne $parent -or $pane.cursor -ne $child) {
    throw "Expected $parent with cursor on $child. Observed $($pane.path) and $($pane.cursor)."
  }
  [pscustomobject]@{ path = $pane.path; cursor = $pane.cursor; entries = $listing.row_count }
}

foreach ($settings in @('', '{"go_up_first_press_waits":true}', '{"typing_delay_ms":0}')) {
  $launchArgs = @('launch', '--deep', '2', '--deep-files', '5000')
  # For an unpacked build, append @('--frozen-exe', 'D:\path\to\fman.exe').
  if ($settings) { $launchArgs += @('--core-settings', $settings.Replace('"', '\"')) }
  $launch = Invoke-GoUpDriver @launchArgs
  $session = $launch.session_id
  try {
    $level6 = 'file://' + $launch.deep.Replace('\', '/')
    $level5 = $level6 -replace '/level_6$', ''
    $level4 = $level5 -replace '/level_5$', ''
    $level3 = $level4 -replace '/level_4$', ''
    $openArgs = @{ url = $level6 } | ConvertTo-Json -Compress
    $openArgs = $openArgs.Replace('"', '\"')

    Invoke-GoUpDriver command open_directory $openArgs --pane 0 --session $session | Out-Null
    Confirm-GoUpListing $session $level6 0 | Out-Null
    Invoke-GoUpDriver keys Ctrl+Up --session $session | Out-Null
    Confirm-GoUpCursor $session $level5 $level6

    Invoke-GoUpDriver command open_directory $openArgs --pane 0 --session $session | Out-Null
    Confirm-GoUpListing $session $level6 0 | Out-Null
    Invoke-GoUpDriver keys Ctrl+Up Ctrl+Up Ctrl+Up --session $session | Out-Null
    Confirm-GoUpCursor $session $level3 $level4
  }
  finally {
    Invoke-GoUpDriver close --session $session | Out-Null
  }
}
```

Sending the three chords in one `keys` call keeps the driver's settle delay
after the burst. For one press, `listing-check` should settle at `level_5`
with 5,003 entries, and `state` should show the cursor on `level_6`. For
three presses, expect 5,003 entries at `level_3` and the cursor on `level_4`.
When running validation task #3288, record the intermediate load timing and
path transitions separately. These settled reads show the final path, row
count and cursor.

## Signed-in sync fixture

`launch --sync-fixture` starts fman with a throwaway signed-in account. Each
start recreates a local synthetic login and runs Core's normal startup sync.
The fake account's settings and plugin list live in the session profile,
survive `restart`, and disappear when you `close` that session. These checks
show how the local app behaves. They provide no evidence about the production
account service.

The option works with checkout launches and stages the same plugin for frozen
launches. If the build cannot load it, the driver fails the launch. The option
cannot be combined with `--demo`, `--first-start`, `--plugin-info-fixtures`,
`--plugin-update-fixtures`, or `check_plugin_updates_on_startup: true` in
`--core-settings`.

Pass the launch's `--session <id>` to every fixture command. Record the
launch's build and session ID with the `start_id` from each check. A
`cleanup_warnings` entry names an older session that still needs a named close.
The top-level session ID identifies the new fixture that passed readiness.

| Command | Result |
| --- | --- |
| `sync-fixture-state` | Reports the confirmed `start_id`, process ID, sync command starts and ends, request counts, document revisions, dialogs, and hold state. `startup` stays null until both startup commands finish, then contains the captured status history and dialog count. |
| `sync-fixture-prepare --scenario <name>` | Returns the preparation's `request_id` and `error: null` on success. Use it after startup finishes and between sync commands. |
| `sync-fixture-hold --target settings\|plugins` | Arms one matching read and returns its `hold_id`. Once the worker reaches the read, state reports `hold: "held"` and the same ID. |
| `sync-fixture-release` | Cancels an armed hold or releases a waiting worker when you are finished without a result check. Reports `release_requested`. |
| `sync-result-check --hold-id <id> --target settings\|plugins --expect status\|dialog --contains <text>` | Releases the matching held request and observes its result in the same driver invocation. |

A hold times out after 60 seconds. A restart gets a fresh start ID and clears
hold and observation state. If `startup.history_complete` is false, the
retained history cannot establish that startup stayed quiet.

| Scenario | What the next sync does |
| --- | --- |
| `up-to-date` | Finds the local settings, installed plugin list and fake account aligned. |
| `settings-changed` | Downloads new command keywords to the local profile. Each preparation gives the fake account distinct content. |
| `plugins-changed` | Uploads a harmless fixture plugin that is installed locally and missing from the fake account. |

Use these PowerShell helpers for both examples.

```powershell
function Invoke-FmanSyncDriver {
    $PSNativeCommandUseErrorActionPreference = $false
    $output = & tools\fman_ui.bat @args
    if ($LASTEXITCODE -ne 0) { throw ($output -join "`n") }
    $output | ConvertFrom-Json
}

function Start-FmanSyncSession([ref]$session) {
    $PSNativeCommandUseErrorActionPreference = $false
    $output = & tools\fman_ui.bat launch --sync-fixture
    $code = $LASTEXITCODE
    if ($output) {
        $launch = ($output -join "`n") | ConvertFrom-Json
        $session.Value = $launch.session_id
    }
    if ($code -ne 0) { throw ($output -join "`n") }
    if (-not $session.Value) { throw 'Launch returned no session ID.' }
}

function Wait-FmanSyncStartup($session) {
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        $state = Invoke-FmanSyncDriver sync-fixture-state --session $session
        if ($null -ne $state.startup) { return $state }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    throw 'Startup sync did not finish within 10 seconds.'
}

function Invoke-FmanSyncPalette($session, $title) {
    $null = Invoke-FmanSyncDriver keys Ctrl+Shift+P --session $session
    $null = Invoke-FmanSyncDriver type $title --session $session
    $palette = (Invoke-FmanSyncDriver dialog --session $session).dialog
    if ($palette.type -ne 'Quicksearch' -or
        $palette.items[$palette.current_index].title -cne $title) {
        throw "The palette did not select '$title'."
    }
    $null = Invoke-FmanSyncDriver keys Return --session $session
}

function Switch-FmanSyncResultDialog($session, $expected) {
    $before = Invoke-FmanSyncDriver status --session $session
    Invoke-FmanSyncPalette $session 'Toggle sync result dialog'
    $after = Invoke-FmanSyncDriver status --session $session
    if ($after.message_id -le $before.message_id -or
        $after.message_text -cne "Sync result dialog: $expected") {
        throw 'The toggle did not confirm the requested mode.'
    }
}
```

A fresh fixture uses status results by default. Change the mode once through
**Toggle sync result dialog**, then confirm the new `on` or `off` label before
running sync. If the driver reply is lost, read `status` and check the
fixture's `profile/Plugins/User/Settings/Core Settings (Windows).json` before
sending another toggle. When the value matches the shared `Core Settings.json`,
fman removes the platform override.

### Check a manual settings or plugin sync

The command palette starts sync on a worker. Wait for the worker to reach the
hold, then pass the exact `hold_id` returned by `sync-fixture-hold` to
`sync-result-check`. This gives the checker a starting point for the status
and dialog evidence and keeps release and observation in the same process.
Set `$target` to `settings` or `plugins`, `$expect` to `status` or `dialog`,
and `$changed` according to the scenario you want to check.

```powershell
$target = 'settings'
$expect = 'status'
$changed = $true
$results = @{
    'settings-changed' = 'Settings sync: updated command keywords'
    'plugins-changed' = 'Plugins sync: 1 added to account'
    'settings-current' = 'Settings are up to date'
    'plugins-current' = 'Plugins are up to date'
}
$scenario = 'up-to-date'
$text = $results["$target-current"]
if ($changed) {
    $scenario = "$target-changed"
    $text = $results[$scenario]
}

$session = $null
try {
    Start-FmanSyncSession ([ref]$session)
    $null = Wait-FmanSyncStartup $session
    if ($expect -eq 'dialog') {
        Switch-FmanSyncResultDialog $session 'on'
    }
    $null = Invoke-FmanSyncDriver sync-fixture-prepare --scenario $scenario --session $session
    $armed = Invoke-FmanSyncDriver sync-fixture-hold --target $target --session $session
    Invoke-FmanSyncPalette $session "Sync $target"

    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        $state = Invoke-FmanSyncDriver sync-fixture-state --session $session
        if ($state.hold -eq 'held' -and $state.hold_id -eq $armed.hold_id) { break }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($state.hold -ne 'held' -or $state.hold_id -ne $armed.hold_id) {
        throw "The $target read did not reach the hold."
    }
    $check = Invoke-FmanSyncDriver sync-result-check --session $session `
        --hold-id $armed.hold_id --target $target --expect $expect --contains $text
    $check | ConvertTo-Json -Depth 10
    if ($expect -eq 'dialog') {
        $dialog = (Invoke-FmanSyncDriver dialog --session $session).dialog
        if ($null -eq $dialog -or $dialog.text -ne $check.dialog.text) {
            throw 'The checked result dialog is no longer open.'
        }
        $dialog | ConvertTo-Json -Depth 8
        $null = Invoke-FmanSyncDriver keys Return --session $session
    }
}
finally {
    if ($session) {
        Write-Host "Closing fman sync session $session"
        Invoke-FmanSyncDriver close --session $session
    }
}
```

`--wait` gives the checker 5000 ms by default to acquire the expected result.
In status mode, a pass requires the same result visible at 1500 and 4200 ms
from when fman showed it, and cleared at 5600 ms. Those points bracket the
five-second display. The response includes the raw samples and whether the
matching command ended. Status history proves that a message existed. Only
the live samples establish whether it was visible at those points.

In dialog mode, a pass confirms the expected result dialog and the cleared
starting status. The checker returns with the dialog open. Inspect it with
`dialog`, then dismiss it with Return so the command can finish. You can
confirm the matching `end` callback in `sync-fixture-state` using the check's
invocation number.

`passed` exits with code 0. `failed` means the observed behavior contradicted
the check, for example a status appeared when a dialog was expected.
`inconclusive` means evidence was missing, late, replaced, or no longer tied
to the same fman start. Both exit nonzero and report a reason with the
evidence collected so far.

The `finally` block attempts explicit close even if a check fails or startup
returns an ID with an error. Allow up to 180 seconds for close in a sync
automation caller on Windows. The Recycle Bin and directory workers have
90 and 30 seconds respectively, with up to two seconds of transient file
retries within directory removal. If close reports contention, retry the same
ID and temp root shortly. If a stage fails persistently, the driver keeps
the ownership record and reports which stage failed and how many Recycle Bin
entries it finished. When `cleanup_winerror` is 32 or 33, wait for the holder
to release the file or folder, then retry with the old session ID and the same
temp root. Verify close succeeded before recording that the session was removed.

### Check sync during restart

Prepare changes and restart the same session. Startup sync should apply both
changes quietly with either setting. Set `$dialogMode` to `on` for the second
run from a fresh fixture.

```powershell
$session = $null
$dialogMode = 'off'
try {
    Start-FmanSyncSession ([ref]$session)
    $before = Wait-FmanSyncStartup $session
    if ($dialogMode -eq 'on') { Switch-FmanSyncResultDialog $session 'on' }
    Invoke-FmanSyncDriver sync-fixture-prepare --scenario settings-changed --session $session
    Invoke-FmanSyncDriver sync-fixture-prepare --scenario plugins-changed --session $session
    $null = Invoke-FmanSyncDriver restart --restore-panes --session $session
    $after = Wait-FmanSyncStartup $session
    if ($after.start_id -eq $before.start_id) { throw 'No new start was recorded.' }
    $after | ConvertTo-Json -Depth 8
}
finally {
    if ($session) {
        Write-Host "Closing fman sync session $session"
        Invoke-FmanSyncDriver close --session $session
    }
}
```

Look for finished `SyncSettings` and `SyncPlugins` callbacks, the prepared
command keywords and uploaded plugin in the session's data, and an idle hold.
A quiet restart has complete status history with zero sync messages and a
startup dialog count of zero. For the signed-out check, use a fresh `launch`
without `--sync-fixture`, run both sync commands from the palette and look for
“Signed out of fman account.” Close that session in `finally` too. Use
`screenshot <path> --session <id>` for a representative open result dialog or
sign-out message. With `QT_QPA_PLATFORM=offscreen`, these captures show the
painted fman window without interacting with the desktop.

## Plugin update fixtures

`launch --plugin-update-fixtures` installs two harmless plugins into the
private profile: `FmanOutdatedPluginFixture` (`v1.0.0`) and
`FmanCurrentPluginFixture` (`v2.0.0`). Their catalog descriptions, releases
and ZIP archives are local to the session. The outdated plugin initially
advertises `v2.0.0`; `plugin-update-release v3.0.0` changes that advertised
release for the selected session. The driver uses Core's normal catalog,
version comparison, update prompt, archive replacement and announcement code.
It does not contact plugin hosts. The versions are fixed test data, startup
checking remains off by default, and this fixture checks desktop behavior
rather than whether a real plugin host is available.

Use the returned session id on every command after `launch`. Put the whole
sequence in `try` and close that id in `finally`, including when a check or
screenshot fails. This example inspects the picker and its description dialog.
A `running: true` result is expected when the driver reaches its timeout with
the Quicksearch picker still open; its `dialog` contains readable rows, and a
later `dialog` call reads the same open picker.

```powershell
$session = $null
try {
  $launch = tools\fman_ui.bat launch --plugin-update-fixtures | ConvertFrom-Json
  $session = $launch.session_id
  $evidenceDir = Join-Path (Get-Location) 'tickets/<id>/attach/validation'
  New-Item -ItemType Directory -Force $evidenceDir | Out-Null
  $picker = tools\fman_ui.bat command install_plugin --pane 0 --session $session | ConvertFrom-Json
  if (-not $picker.running -or $picker.dialog.type -ne 'Quicksearch') {
    throw "Install plugin did not leave its picker open: $($picker | ConvertTo-Json -Compress)"
  }
  $picker.dialog.items | Format-Table title, hint
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat screenshot (Join-Path $evidenceDir 'plugin-update-picker.png') --session $session

  # Select the first fixture to inspect its description, then leave both
  # the description and picker with Escape.
  tools\fman_ui.bat keys Return --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat keys Escape --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat keys Escape --session $session
}
finally {
  if ($session) { tools\fman_ui.bat close --session $session }
}
```

Replace `<id>` with the ticket number whose validation evidence should contain
the image. If the picker is clipped, capture the whole display with
`screenshot --screen <path> --session $session`. The dialog readout is the
evidence for the item titles and version hints; the screenshot helps judge
whether those labels are legible.

Run the manual update check in a fresh fixture session. It records the
announced version even when declined, so keep this example separate from the
first-startup announcement check below. Escape declines the prompt (No is the
default). To accept in another fresh manual-check session, inspect the dialog's
button order, move focus from No to Yes with the appropriate arrow key, then
press Return. Confirm that the installed ref becomes `v2.0.0` and the current
fixture remains at `v2.0.0`.

```powershell
$session = $null
try {
  $launch = tools\fman_ui.bat launch --plugin-update-fixtures | ConvertFrom-Json
  $session = $launch.session_id
  tools\fman_ui.bat command check_for_plugin_updates --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat keys Escape --session $session
}
finally {
  if ($session) { tools\fman_ui.bat close --session $session }
}
```

For the accepting manual-check case, use a separate fresh session. After
inspecting the prompt's `buttons`, move focus from No to Yes with the matching
arrow key and press Return. Dismiss the update result, then inspect the picker
to confirm the outdated fixture now reads installed/latest `v2.0.0` while the
current fixture remains up to date:

```powershell
$session = $null
try {
  $launch = tools\fman_ui.bat launch --plugin-update-fixtures | ConvertFrom-Json
  $session = $launch.session_id
  tools\fman_ui.bat command check_for_plugin_updates --session $session
  $prompt = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
  $prompt.dialog | ConvertTo-Json -Depth 6
  tools\fman_ui.bat keys Left --session $session
  tools\fman_ui.bat keys Return --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat keys Return --session $session
  $picker = tools\fman_ui.bat command install_plugin --pane 0 --session $session | ConvertFrom-Json
  $picker.dialog.items | Format-Table title, hint
  tools\fman_ui.bat keys Escape --session $session
}
finally {
  if ($session) { tools\fman_ui.bat close --session $session }
}
```

### Recording demo 57

`tools/create_media/run_fman_demo.bat` clears inherited plugin-update fixture
controls for every recording. For demo 57 only, it runs
`tools/create_media/seed_plugin_update_demo.py` after wiping the throwaway
profile's plugin tree. The seeder refuses any profile except
`%TEMP%\fman-demo-profile`, recreates the two fixed plugin directories and
local release archives from `tools/fman_ui/plugin_update_fixtures.py`, enables
the local scripting API needed by Core's fixture provider, and turns startup
update checks off. It widens the command palette only in the isolated recording
profile so the fixture names and version hints fit together. Core receives the
fixture mode and manifest path only in demo 57's launched process; the normal
desktop driver keeps its own session-scoped fixture lifecycle.

The demo captures the real Install plugin picker and Check for plugin updates
prompt in Dark and Windows 11 Light. The outdated plugin is installed at
`v1.0.0` with `v2.0.0` latest; the current plugin is installed and latest at
`v2.0.0`. It declines both prompts, so recording never installs an update.
Rerunning the seeder restores these initial versions. The output is
`<output>\demos\visual-plugin-updates\` with the four named PNG stills listed
in [DEMOS.md](DEMOS.md). They show presentation only: live plugin hosts,
accepting an update and persistence across a restart are outside this capture.

For startup announcements, use another fresh session. Toggle startup checking
on, restart, and poll `dialog` for up to 10 seconds for the expected update
prompt. Do not treat an immediate empty `startup_prompts.dialog` as a pass:
keep polling within the bound and read `state` until the window is shown and
both fixture panes have initialized paths. The first restart should announce
`v2.0.0`; Escape declines and records it. Restart again and confirm that the
same release stays quiet only after pane state is initialized. Then advertise
`v3.0.0`, restart, accept the new prompt, and restart once more to confirm that
the updated plugin stays current and quiet.

```powershell
$session = $null
try {
  $launch = tools\fman_ui.bat launch --plugin-update-fixtures | ConvertFrom-Json
  $session = $launch.session_id
  $evidenceDir = Join-Path (Get-Location) 'tickets/<id>/attach/validation'
  New-Item -ItemType Directory -Force $evidenceDir | Out-Null
  tools\fman_ui.bat command toggle_check_plugin_updates_on_startup --session $session

  tools\fman_ui.bat restart --session $session | ConvertFrom-Json
  $prompt = $null
  $initialized = $false
  for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $readout = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
    if ($readout.dialog) { $prompt = $readout.dialog; break }
    Start-Sleep -Milliseconds 250
  }
  if (-not $prompt) { throw 'Expected the first startup update prompt.' }
  if ($prompt.text -notmatch 'v2.0.0') { throw 'The first prompt did not offer v2.0.0.' }
  $prompt | ConvertTo-Json -Depth 6
  tools\fman_ui.bat keys Escape --session $session

  tools\fman_ui.bat restart --session $session
  # Poll dialog for the full bound and check state; an empty first read is
  # inconclusive until the window and both pane paths are initialized.
  for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $quiet = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
    $state = tools\fman_ui.bat state --session $session | ConvertFrom-Json
    if ($state.startup.window_shown -and $state.panes.Count -eq 2 -and
        $state.panes[0].path -and $state.panes[1].path) {
      $initialized = $true
      if ($quiet.dialog) { throw 'Same release unexpectedly prompted again.' }
    }
    Start-Sleep -Milliseconds 250
  }
  if (-not $initialized) { throw 'The fixture panes did not initialize.' }

  tools\fman_ui.bat plugin-update-release v3.0.0 --session $session
  tools\fman_ui.bat restart --session $session | ConvertFrom-Json
  # Poll dialog for up to 10 seconds and inspect it for the v3.0.0 offer.
  $prompt = $null
  for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $readout = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
    if ($readout.dialog) { $prompt = $readout.dialog; break }
    Start-Sleep -Milliseconds 250
  }
  if (-not $prompt) { throw 'Expected the new v3.0.0 startup prompt.' }
  if ($prompt.text -notmatch 'v3.0.0') { throw 'The new prompt did not offer v3.0.0.' }
  $prompt | ConvertTo-Json -Depth 6
  tools\fman_ui.bat screenshot (Join-Path $evidenceDir 'plugin-update-prompt.png') --session $session
  # With No focused and Yes to its left, Left then Return accepts the update.
  # Check dialog.buttons first and adjust the arrow if the order differs.
  tools\fman_ui.bat keys Left --session $session
  tools\fman_ui.bat keys Return --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat keys Return --session $session

  $picker = tools\fman_ui.bat command install_plugin --pane 0 --session $session | ConvertFrom-Json
  if (-not $picker.running -or $picker.dialog.type -ne 'Quicksearch') {
    throw 'Install plugin did not return its open picker.'
  }
  $picker.dialog.items | Format-Table title, hint
  tools\fman_ui.bat keys Escape --session $session

  tools\fman_ui.bat restart --session $session
  $initialized = $false
  for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $readout = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
    $state = tools\fman_ui.bat state --session $session | ConvertFrom-Json
    if ($state.startup.window_shown -and $state.panes.Count -eq 2 -and
        $state.panes[0].path -and $state.panes[1].path) {
      $initialized = $true
      if ($readout.dialog) { throw 'The updated fixtures unexpectedly prompted.' }
    }
    Start-Sleep -Milliseconds 250
  }
  if (-not $initialized) { throw 'The fixture panes did not initialize.' }
}
finally {
  if ($session) { tools\fman_ui.bat close --session $session }
}
```

For each expected prompt, inspect its text before answering. For the quiet
restart after accepting, poll `dialog` and `state` through the same bounded
interval and require `startup.window_shown` plus initialized paths for both
panes before concluding no prompt appeared. A clipped prompt can be captured
with `screenshot --screen <path> --session $session`. Keep every command tied
to the returned session id and retain the `finally` cleanup if polling or
capture raises an error.

Confirm the second command is refused while the F7 prompt is open. After
`Home`, F7 should be refused if the pane is outside the session fixtures;
standalone Escape closes the tree and restores the fixture location. Always
close the session, including if a check fails.

This example follows validation task #2070: compare the age fixtures in both
panes and try the view options, then scroll through a large folder.

```bat
tools\fman_ui.bat launch --large 5000 --core-settings "{\"file_age_shading\":true,\"file_age_style\":\"tint\",\"file_age_scale\":\"steps\"}"
tools\fman_ui.bat click --file ages --double --pane 0
tools\fman_ui.bat click --file ages --double --pane 1
tools\fman_ui.bat screenshot %TEMP%\fman-ages.png
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type compact
tools\fman_ui.bat keys Return
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type hidden
tools\fman_ui.bat keys Return
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type "Toggle file age shading"
tools\fman_ui.bat keys Return
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type "Toggle file age shading"
tools\fman_ui.bat keys Return
tools\fman_ui.bat click --file age_2d.txt --pane 0
tools\fman_ui.bat keys Down
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type "Select theme"
tools\fman_ui.bat keys Return
tools\fman_ui.bat click --file .. --pane 0
tools\fman_ui.bat click --file large --double --pane 0
tools\fman_ui.bat keys End
tools\fman_ui.bat keys Home
tools\fman_ui.bat keys PgDown
tools\fman_ui.bat screenshot %TEMP%\fman-large.png
tools\fman_ui.bat close
```

## Example: Windows installer update with two windows (validation task #2454)

This check installs the existing `target\fmanSetup.exe` into a disposable
folder under `%TEMP%\fman-ui\installer`, starts two fman windows, and checks
the installer's locked-file timeout. Build the setup first with
`tools\build_windows_installer.bat` when it is missing.

The check writes per-user `HKCU` installer entries, the user Start-menu
shortcuts and the user `Path` value, then restores their saved values during
cleanup. It refuses to start when `HKCU\Software\fman` already exists, so a
per-user fman install cannot be redirected. The all-users installation stays
untouched. The temporary copy uses `portable.txt` and its own `Data` profile;
the setup runs with `__COMPAT_LAYER=RunAsInvoker` and `/CurrentUser`. The driver
never runs the temporary `uninstall.exe`. Always run `installer cleanup`, even
after a failed check, to stop the temporary processes, restore the snapshot and
remove the temporary install.

`installer launch` returns after starting setup in a detached waiter. Poll
`installer state` while `installer.phase` is `setup` and
`installer.running` is true. When `installer.exit_code` is `0`, start the
requested fman windows with `installer start`. If setup stalls, inspect
`message_box` and answer its Retry or Cancel button while the waiter is still
running; if it has no answerable dialog, `installer cleanup` stops the session's
setup and waiter processes and restores the saved user state. Do not start fman
until setup has exited successfully.

For example, while setup is still running:

```bat
tools\fman_ui.bat installer state
tools\fman_ui.bat installer answer retry
tools\fman_ui.bat installer state
```

If the dialog is not actionable, replace the answer with
`tools\fman_ui.bat installer cleanup`.

Run the Retry sequence first:

```bat
tools\fman_ui.bat installer launch
tools\fman_ui.bat installer state
timeout /t 5 /nobreak >nul
tools\fman_ui.bat installer state
tools\fman_ui.bat installer start
tools\fman_ui.bat installer update
timeout /t 65 /nobreak >nul
tools\fman_ui.bat installer state
tools\fman_ui.bat installer close-window --index 0
tools\fman_ui.bat installer answer retry
tools\fman_ui.bat installer state
tools\fman_ui.bat installer cleanup
tools\fman_ui.bat installer launch
tools\fman_ui.bat installer state
timeout /t 5 /nobreak >nul
tools\fman_ui.bat installer state
tools\fman_ui.bat installer start
tools\fman_ui.bat installer update
timeout /t 65 /nobreak >nul
tools\fman_ui.bat installer answer cancel
tools\fman_ui.bat installer state
tools\fman_ui.bat installer cleanup
```

After about 60 seconds, `state.message_box.text` should report that fman is
still running and cannot be updated, with `topmost: true`. After Retry, poll
`installer state` until `exit_code: 0`, confirm
`sentinel_present: false`, and find a fman process with
`started_after_update: true`. After Cancel, confirm `exit_code: 2`,
`sentinel_present: true`, the same installed version, and a process with
`started_after_update: true`.

## Test editor and `editor-file`

`launch --test-editor` writes `tools/fman_ui/test_editor.py` as the profile's
text editor. When fman opens a file with it, the stand-in writes
`editor_receipt.json` with that file's path into the session folder and exits;
it never changes the file. On Windows it runs with `pythonw.exe` next to the
driver's Python when that exists, so no console window takes focus from fman.

`editor-file` reads the file named in that receipt. Without options it returns
the file's path, its raw `text` and its JSON `contents` (`null` when the file
is not a JSON object, for example after a broken save), so an agent can read a
generated theme first. `--set KEY=VALUE` and `--remove KEY` change it; both may be repeated.
`KEY` is a dotted path into the JSON object (`colors.pane_active_bg`); `--set`
creates missing parent objects. `VALUE` is parsed as JSON when it parses
(`0.9`, `true`, `"text"`), otherwise kept as a string (`#112233`). Sets apply
before removes; both need a file that holds a JSON object. `--text "<content>"`
instead saves exactly that text, for example a deliberately broken theme
(`{ broken`); it cannot be combined with `--set` or `--remove`. The result is
`{"path", "changed", "removed", "contents", "text", "atomic", "reload"}`;
`removed` maps each `--remove` key to `true`, or `false` when it was not there,
which is not an error. A change is saved as UTF-8 (sets and removes as JSON
with indent 2 and a trailing newline) by atomic replace, a temporary file
renamed over the original; `--in-place` writes the same file instead, the way
many editors save. The theme watcher follows both.

After a save the command waits for fman's next `Theme '…' reloaded.` or
`Theme '…' not reloaded: …` status message and returns as soon as it appears,
at most `--settle` milliseconds (default 5000; a reload takes about a third of
a second). `reload` is `{"ok", "text", "elapsed_ms"}` with `ok: false` for a
`not reloaded` message, or `null` when nothing was saved or no message came in
time. A read without options does not wait.

Both the stand-in and `editor-file` accept only regular files inside the
session's `profile` folder and refuse symbolic links and other reparse points,
so nothing outside the temporary session is read or written. `editor-file`
fails with a clear error when nothing was opened with the test editor yet.

## Read a file: `file-contents`

`file-contents <file>` reads and hashes a file. `<file>` can be an absolute
path or a name in the folder shown in `--pane` (default pane 0). `--bytes`
sets the number of leading bytes returned as UTF-8 text (default 4096); invalid
sequences are replaced, and `truncated` says whether the file was longer.
The result has `{path, size, sha256, text, truncated, archive_member}`. The
size and SHA-256 cover the whole file even when the text preview is shorter.

Reads are limited to regular files under the temporary session folder. The
command refuses symbolic links and other reparse points, and refuses files in
caller-provided `--left` or `--right` folders. If the session has an
`archive.zip` and a non-directory member has the same basename, `archive_member`
contains its name, size, SHA-256 and whether both values match. It is `null`
when there is no such member. For a small fixture member named
`file_NNNNN.txt`, the expected text is `archive fixture N` followed by a
newline, where `N` is the number in the filename. Hashing `large_file.bin`
reads its 4 GiB contents twice and takes a while.

## Example: copy several files out of an archive (validation task #2779)

This example checks two root-level archive files after copying them into the
right pane:

```bat
tools\fman_ui.bat launch --archive 6
tools\fman_ui.bat click --file archive.zip --double --pane 0
tools\fman_ui.bat files --pane 0
tools\fman_ui.bat click --file file_00000.txt --pane 0
tools\fman_ui.bat keys Ins Ins
tools\fman_ui.bat keys F5
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat file-contents --pane 1 file_00000.txt
tools\fman_ui.bat file-contents --pane 1 file_00005.txt
tools\fman_ui.bat close
```

Pass the `session_id` returned by `launch` with `--session` on every later
command. The two `file-contents` results should point into pane 1's session
folder and show text `archive fixture 0\n` and `archive fixture 5\n`, each
with size 18 bytes and `archive_member.matches: true`.

## Example: change theme colors (validation task #2935)

Edit theme writes a copy of the current theme to the profile's `Themes` folder
and opens it with the editor. Give the stand-in a moment to start, read the
file, then set the active and inactive pane backgrounds (token names from
`docs/THEMES.md`, "Active and inactive pane"):

```bat
tools\fman_ui.bat launch --test-editor
tools\fman_ui.bat command edit_theme --settle 2000
tools\fman_ui.bat editor-file
tools\fman_ui.bat editor-file --set colors.pane_active_bg=#203040 --set colors.pane_inactive_bg=#402020
tools\fman_ui.bat screenshot %TEMP%\fman-pane-colors-left.png
tools\fman_ui.bat keys Tab
tools\fman_ui.bat screenshot %TEMP%\fman-pane-colors-right.png
tools\fman_ui.bat editor-file --remove colors.pane_active_bg --remove colors.pane_inactive_bg
tools\fman_ui.bat screenshot %TEMP%\fman-pane-colors-restored.png
tools\fman_ui.bat close
```

`type Edit theme` in the command palette (`keys Ctrl+Shift+P`, then
`keys Return`) reaches the same command. If the first `editor-file` reports
that nothing was opened yet, run it once more. The first two screenshots show
the focused pane in `#203040` and the other in `#402020`, swapping after Tab;
the last shows the theme's own pane background again.

## Example: live reload and a broken theme (validation task #2933)

Create a theme from the current one, read it, save a change in place, then
save a broken file:

```bat
tools\fman_ui.bat launch --test-editor
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type New theme from current
tools\fman_ui.bat keys Return
tools\fman_ui.bat keys Ctrl+A
tools\fman_ui.bat type My Look
tools\fman_ui.bat keys Return
tools\fman_ui.bat editor-file
tools\fman_ui.bat editor-file --set colors.pane_bg=#402020 --in-place
tools\fman_ui.bat screenshot %TEMP%\fman-theme-edited.png
tools\fman_ui.bat editor-file --text "{ broken"
tools\fman_ui.bat links
tools\fman_ui.bat screenshot %TEMP%\fman-theme-broken.png
tools\fman_ui.bat close
```

The first save returns `reload.ok: true` with its `elapsed_ms`; the broken
save returns `reload.ok: false` with the `not reloaded:` text, which `links`
also lists. The second screenshot keeps the colors of the first: a broken file
leaves the last good theme in place. The stand-in only records the file, so
anything a real editor would show is out of scope.

## Use by the tickets watcher

The tickets watcher's validation agent finds this driver through the
`desktop_ui_driver` key in `tools/tickets-watcher.json`, which names
`tools/fman_ui.bat` on Windows; `tools/fman_ui.sh` is the macOS command. Both
paths must stay real files inside
the checkout or the watcher ignores the key. Agents may use `--large`, `--deep`,
`--deep-files`, `--archive`, `--network-share`, `--shortcuts`, `--mapped-drive`,
`read-check`, `--core-settings`, `--test-editor`, `editor-file`, `file-contents`,
`--drop-plugin`, `drop`,
`drag-file` and `restart` to
check settings across a restart; these options stay inside the temporary fixture
and profile. Agents may use the `installer` actions for the Windows installer
check and must always run `installer cleanup`. The driver refuses input and
commands when a pane leaves the session fixtures. `drop` also accepts only
existing source files inside the session folder, never files from caller-provided
pane folders. `drag-file` accepts only rows displayed in panes inside the session
fixtures. Agents always run
`tools\fman_ui.bat close` at the end,
including when a check fails. Screenshots an agent wants to attach go under the
ticket's `attach/validation/` folder. Agents may also use `--demo` to inspect
startup prompts, and `global-hotkey-check --native-input` for a check that is
about the global hotkey; an `inconclusive` result is not a failure of fman.

## FTP and SFTP panes: use the FTP plugin's driver

fman's driver never loads user plugins. For checks of FTP or SFTP panes or FTP
plugin commands, use `%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat`,
documented in that plugin's `docs/FTP_UI_DRIVER.md`. It starts its own isolated
fman with the working-tree plugin and loopback FTP/SFTP fixture servers, forwards
fman's generic driver commands, and has its own `restart` that keeps the profile
and fixtures. Always run `close` at the end.

Fenced actions are allowed on the fixture URLs listed in the session's
`remote_paths` (`ftp://ftp-fixture/` and `sftp://sftp-fixture/`) and on no
other remote location.

This sequence follows validation task #2497: hide the Permissions column, restart
fman, reopen the FTP fixture and inspect the screenshot, then show the column
again and close the session.

```bat
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" launch --delay 0
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" command open_directory "{\"url\":\"ftp://ftp-fixture/\"}" --pane 1
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" command toggle_ftp_permissions_column "{}" --pane 1
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" screenshot "%TEMP%\ftp-perm-hidden.png"
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" restart
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" command open_directory "{\"url\":\"ftp://ftp-fixture/\"}" --pane 1
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" screenshot "%TEMP%\ftp-perm-after-restart.png"
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" command toggle_ftp_permissions_column "{}" --pane 1
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" screenshot "%TEMP%\ftp-perm-shown.png"
call "%APPDATA%\fman\Plugins\User\FMAN_FTPClient\tools\ftp_ui_driver.bat" close
```

## Example: pack archives on a network share (validation task #2431)

The share fixture is reachable through fman's Network filesystem. The example
checks Pack, Pack here and password-protected Pack, then copies a file out of
each archive to inspect its contents. Replace the placeholder with the
`network_share` URL from the launch result:

```bat
tools\fman_ui.bat launch --network-share
tools\fman_ui.bat command open_directory "{\"url\":\"<network_share from launch>\"}" --pane 1
tools\fman_ui.bat state
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat command pack --pane 0
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat click --file <zip> --double --pane 1
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat keys Backspace
tools\fman_ui.bat click --file visible.txt --pane 1
tools\fman_ui.bat command pack_here --pane 1
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat command pack_with_password --pane 0
tools\fman_ui.bat type <password>
tools\fman_ui.bat keys Return
tools\fman_ui.bat type <password>
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat restart
tools\fman_ui.bat command open_directory "{\"url\":\"<network_share from launch>\"}" --pane 1
tools\fman_ui.bat click --file <password-zip> --double --pane 1
tools\fman_ui.bat click --file visible.txt --pane 1
tools\fman_ui.bat command copy --pane 1
tools\fman_ui.bat keys Ctrl+A
tools\fman_ui.bat type copied.txt
tools\fman_ui.bat keys Return
tools\fman_ui.bat dialog
tools\fman_ui.bat type <password>
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 0
tools\fman_ui.bat close
```

In `state`, pane 1 should show a `file:////localhost/...` path. Choose the
generated ZIP name from `files` for each archive placeholder. Pack here asks
whether to update the existing `visible.zip`; answer Yes with `Return`. After
password-protected Pack, restart fman before checking extraction because fman
keeps a successful password in memory until it closes. Opening the protected
ZIP lists its filenames without a password; copy `visible.txt` out to
`copied.txt` to trigger the password prompt. `dialog` should report
`value: null`; after entering the password, `files --pane 0` should show
`copied.txt`.

## Example: capture a copy progress window (validation task #2520)

The normal screenshot paints the visible non-modal progress dialog over the
main window at its on-screen position; any part outside the main window is
clipped. On Windows, it includes the dialog's title bar and frame. The
whole-screen screenshot includes it in its real stacking order.

```bat
tools\fman_ui.bat launch --large 50000
tools\fman_ui.bat click --file large --pane 0
tools\fman_ui.bat keys F5
tools\fman_ui.bat keys Return
tools\fman_ui.bat dialog
tools\fman_ui.bat screenshot %TEMP%\fman-progress.png
tools\fman_ui.bat screenshot --screen %TEMP%\fman-progress-screen.png
tools\fman_ui.bat close
```

## Example: demo-mode startup prompts (validation task #2319)

Demo `1` should report `demo_mode: true`, `update_check_scheduled: false`, and
`dialog: null`. A plain launch is the comparison and should report
`update_check_scheduled: true`. Demo `25` is the positive control: its
`startup_prompts.dialog` should contain the consent `MessageBox`.

```bat
tools\fman_ui.bat launch --demo 1
tools\fman_ui.bat close
tools\fman_ui.bat launch
tools\fman_ui.bat close
```

The driver starts fman outside the calling shell's job, so sandboxed agents can
run each command in its own shell call. When a connection is refused, the error
reports whether fman exited, along with the session id and the tail of its log.

## Example: check window and taskbar titles

The `native-windows` readout includes `window_title`, the title set on fman's
main Qt window, and `taskbar_title`, the caption Windows shows on its taskbar
button. `taskbar_title` is Windows-only and `null` on other platforms.

This checks the title with both fixture folders, with only the left folder
shown, and with both folders restored:

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat native-windows
tools\fman_ui.bat command show_only_active_pane --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat command show_all_panes --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat close
```

The first and last readouts name both fixture folders; the middle readout names
only the left folder.

## Example: check Properties window placement (validation task #2360)

The native Properties readout reports each window's rectangle and screen index,
the fman window and pane rectangles, and each selected cursor row. Compare the
Properties window top with the cursor-row bottom, and check that each rectangle stays inside the screen's
available area and has the same screen index as fman. `screenshot --screen`
draws fman's own windows and Properties windows over the desktop in their real
stacking order, even when other programs cover them; other programs' windows
remain as they appear on screen. Close each Properties window with
`close-native-windows` after capturing it.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat command show_explorer_properties --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat screenshot --screen %TEMP%\fman-properties-single.png
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat command toggle_selection --pane 0
tools\fman_ui.bat command move_cursor_down --pane 0
tools\fman_ui.bat command toggle_selection --pane 0
tools\fman_ui.bat command move_cursor_down --pane 0
tools\fman_ui.bat command toggle_selection --pane 0
tools\fman_ui.bat command show_explorer_properties --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat screenshot --screen %TEMP%\fman-properties-three.png
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat command open_directory "{\"url\":\"file://.../folder\"}" --pane 0
tools\fman_ui.bat command show_explorer_properties --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat screenshot --screen %TEMP%\fman-properties-empty.png
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat command show_volumes --pane 0
tools\fman_ui.bat command move_cursor_down --pane 0
tools\fman_ui.bat command show_explorer_properties --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat screenshot --screen %TEMP%\fman-properties-drive.png
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat command go_back --pane 0
tools\fman_ui.bat command show_explorer_properties --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat window --y <available-y-plus-height-minus-window-height>
tools\fman_ui.bat command move_cursor_end --pane 0
tools\fman_ui.bat screenshot --screen %TEMP%\fman-properties-bottom.png
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat command view_file --pane 0
tools\fman_ui.bat command show_explorer_properties --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat screenshot --screen %TEMP%\fman-properties-viewer.png
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat window --screen 1
tools\fman_ui.bat command show_explorer_properties --pane 0
tools\fman_ui.bat native-windows
tools\fman_ui.bat screenshot --screen %TEMP%\fman-properties-screen-2.png
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat close
```

For the three-file case, toggle the current file, move down and toggle twice;
the readout should show one combined Properties window titled
`<first file>, ... Properties` (Windows' `SHMultiFileProperties`; one dialog
per file crashed fman with 10,000 selected). For a large selection, launch with
`--large 10000`, select all and expect the window after about 15 seconds;
fman stops placing it after 3 seconds, so it may appear at Windows' default
position. For the bottom-edge case, use the screen's
`available_geometry` from `native-windows` to calculate the `--y` value so the
fman window bottom meets the available bottom using its actual height from the
readout, then move the cursor to the end.
`window --screen 1` returns an error saying how many screens are available; on
a one-screen machine mark this case not checkable. To check it, add a second
physical or virtual display in Windows Display settings. The driver never
installs a virtual display.

## Commands

Every command prints one JSON result. API failures print `{"error": "…"}` and
exit with a nonzero code.
`state` reports the active pane paths, startup flags, and the active theme name
as `theme`. Each pane also lists its open tab folders as `tabs` and the index of
its active tab as `active_tab`, the same values fman saves for the next start.

Before saving a screenshot, the driver reads the PNG's actual dimensions. If
either dimension is below the current minimum, it resizes the window and
captures once more. It creates missing parent folders of the PNG path. The
minimum is 1280×768 unless a smaller window size was requested with `window`.
`screenshot --screen` captures the entire display and
skips the resize retry. A second undersized window image fails without writing the file, with a message
such as `Screenshot is 1000x700, below the 1280x768 minimum; the usable screen
area is 1000x700.` Successful screenshot results include `width` and `height`.
Plain screenshots paint visible non-modal progress dialogs over the main window
at their on-screen position, clipping parts outside the main window.
On Windows, the dialog's title bar and frame are included.
`screenshot --screen` includes them in their real stacking order.
The `window` command accepts integer `width` and `height` values from 200
through 10000, reports the actual size, and keeps later screenshots at that
size for the main window. A screenshot minimum is reduced to the requested
width or height when it is below 1280×768. Popups are captured on their own at
their natural dimensions. The private automation API exposes the resize operation as
`POST /v1/window`, which returns the actual size and usable screen area; it is
unavailable unless automation is enabled for that isolated profile.

`keys` continues to send ordinary key chords as press/release pairs. Use
`key-down` and `key-up` to keep a supported modifier held across separate
commands; the modifier names are `Shift`, `Ctrl`, `Alt`, and `Meta`. For
example, select a file and then extend, backtrack, and finish a Shift gesture:

```bat
tools\fman_ui.bat click --file ages --pane 0
tools\fman_ui.bat key-down Shift
tools\fman_ui.bat keys Down
tools\fman_ui.bat keys Down
tools\fman_ui.bat keys Up
tools\fman_ui.bat key-up Shift
tools\fman_ui.bat key-down Shift
tools\fman_ui.bat keys Down
tools\fman_ui.bat key-up Shift
```

The two `Down` presses extend the range; `Up` backtracks while Shift is still
held. Releasing Shift ends the gesture; the final three commands demonstrate
a separate gesture after the release.

### Wheel input and pane zoom feedback

`wheel --x X --y Y [--steps N] [--settle MS] --session ID` turns the wheel in
the selected fixture session. Choose integer coordinates from the top-left of
the current window screenshot without `--screen`. Use logical window pixels
if display scaling changed the PNG dimensions. For a main-window capture, the
ratio of the PNG width to the driver-reported window width gives that scale.
The point must lie in the target window. One notch is 120 vertical angle units.
Positive steps turn up and negative steps turn down, from -100 through 100
excluding zero. The default is one upward notch. The settle delay accepts 0
through 10000 milliseconds and defaults to 500. The `ok` response acknowledges
Qt input delivery. Read `status` for feedback from the resulting command.

Plain wheel input scrolls a file list. For zoom, hold Ctrl across separate
wheel calls. This PowerShell example starts at size 10 in a disposable profile.
Open the baseline screenshot when prompted and choose a point inside a file
list, below its column headers. The three status reads should show fresh,
active, visible messages for sizes 11, 12 and 11.

```powershell
function Invoke-WheelDriver([string[]] $Arguments) {
    $output = & tools\fman_ui.bat @Arguments
    if ($LASTEXITCODE -ne 0) { throw "fman UI driver failed: $output" }
    return ($output | ConvertFrom-Json)
}

$session = $null
try {
    $launch = Invoke-WheelDriver @('launch', '--core-settings', '{\"pane_font_size\":10}')
    $session = $launch.session_id
    $baseline = Invoke-WheelDriver @('screenshot', 'wheel-baseline.png', '--session', $session)
    Write-Host "Open $($baseline.path) and choose a file-list point in logical pixels."
    $x = [int](Read-Host 'X')
    $y = [int](Read-Host 'Y')
    $previous = Invoke-WheelDriver @('status', '--session', $session)
    try {
        Invoke-WheelDriver @('key-down', 'Ctrl', '--settle', '0', '--session', $session)
        $sizes = @(11, 12, 11)
        $steps = @(1, 1, -1)
        for ($i = 0; $i -lt $steps.Count; $i++) {
            Invoke-WheelDriver @('wheel', '--x', $x, '--y', $y, '--steps', $steps[$i],
                '--settle', '0', '--session', $session)
            $size = $sizes[$i]
            $status = Invoke-WheelDriver @('status', '--session', $session)
            if ($status.message_id -le $previous.message_id -or
                $status.current_text -cne "Font size $size" -or
                -not $status.active -or -not $status.visible) {
                $check = Invoke-WheelDriver @('status-check', '--contains', "Font size $size",
                    '--after-id', $previous.message_id, '--at', '0', '--wait', '2000',
                    '--session', $session)
                $status = $check.checkpoints[0].snapshot
            }
            if (-not $status -or $status.message_id -le $previous.message_id -or
                $status.current_text -cne "Font size $size" -or
                -not $status.active -or -not $status.visible) {
                throw "The window did not show a fresh Font size $size message."
            }
            $status
            $previous = $status
        }
    }
    finally {
        Invoke-WheelDriver @('key-up', 'Ctrl', '--settle', '0', '--session', $session)
    }
}
finally {
    if ($session) { Invoke-WheelDriver @('close', '--session', $session) }
}
```

Driver startup and settle delays affect observation time. Status reads and
screenshots capture visible feedback. The controlled-timer integration test
verifies that each target is announced before the delayed font application.

### Frame bursts: restore flashes and list flicker

`frames` captures the fman window from the Windows desktop while one UI step
runs. Use it for a restore or a navigation sequence; each command reports
brightness measurements for every captured frame and can save the frames as
PNG files:

```bat
tools\fman_ui.bat launch --large 20000 --test-editor
tools\fman_ui.bat frames --restore --interval 16 --save-dir tmp\fman-frames\restore --session <session id>
tools\fman_ui.bat frames --keys Backspace Enter --interval 16 --save-dir tmp\fman-frames\large --session <session id>
```

Pass the `session_id` returned by `launch` to each later command. `--restore`
minimizes fman through its scripting command, waits 500 ms by default, then
posts the Windows restore message. `--keys` sends the listed chords once
through the automation API. `--duration` defaults to 1500 ms, `--max-frames`
to 120, and `--interval` to 0 (capture as fast as possible). An interval such
as 16 ms spreads frames across the full duration on machines where a minimized
window can otherwise reach the frame limit early. `--minimized-wait` changes
the restore delay. Omit `--save-dir` to return measurements without writing
images.

Each frame reports its index, mean brightness from 0 to 255, brightness spread
(standard deviation), absolute mean-brightness change from the previous frame,
and the saved path when present. The summary includes frame count, elapsed time,
achieved frames per second, the brightest frame and its mean, the frame with
the largest change and its delta, and `covered`. `covered: true` means another
process owns the window at its centre point. The driver temporarily makes
fman's window topmost during the capture so unrelated windows do not obscure
it.

A bright outlier against a dark steady frame is evidence of a restore flash.
A low-spread frame can indicate that a list was briefly empty; inspect the
saved frames for an empty pane or a cursor that jumped to row 1. Brightness
cannot identify a row cursor by itself. Screen capture uses Windows GDI from
the driver process: fman's screenshot endpoint uses Qt's `grab()`, which does
not include the Windows class brush behind an undrawn window. Capture also
runs outside fman's GUI thread so it does not block the repaint being measured.

To reproduce the unfixed white restore fill in a normal test session, start
with the test editor and read the theme's current `main_window_bg` and
`button_bg` values. Set `window_bg` to white and pin those two painted
background colors to their existing dark values:

```bat
tools\fman_ui.bat command edit_theme --settle 2000 --session <session id>
tools\fman_ui.bat editor-file --set colors.window_bg=#ffffff --set colors.main_window_bg=#444444 --set colors.button_bg=#292929 --session <session id>
tools\fman_ui.bat screenshot tmp\fman-frames\painted-window.png --session <session id>
tools\fman_ui.bat frames --restore --interval 16 --save-dir tmp\fman-frames\white-brush-1 --session <session id>
```

Replace `#444444` and `#292929` with the values read from the active theme.
The screenshot should still show the painted fman interface in dark colors.
Commit `d14dbea3` sets the Windows class brush from `window_bg`; without that
fix, Windows uses the default white brush while the window is restoring. A
white `window_bg` therefore recreates that fill, while the two pinned colors
keep the Qt-painted interface dark. Repeat the white-brush restore three
times, then remove the overrides and repeat with the dark brush:

```bat
tools\fman_ui.bat frames --restore --interval 16 --save-dir tmp\fman-frames\white-brush-2 --session <session id>
tools\fman_ui.bat frames --restore --interval 16 --save-dir tmp\fman-frames\white-brush-3 --session <session id>
tools\fman_ui.bat editor-file --remove colors.window_bg --remove colors.main_window_bg --remove colors.button_bg --session <session id>
tools\fman_ui.bat frames --restore --interval 16 --save-dir tmp\fman-frames\dark-brush-1 --session <session id>
tools\fman_ui.bat frames --restore --interval 16 --save-dir tmp\fman-frames\dark-brush-2 --session <session id>
tools\fman_ui.bat frames --restore --interval 16 --save-dir tmp\fman-frames\dark-brush-3 --session <session id>
tools\fman_ui.bat close --session <session id>
```

On the current Windows build, the fixed dark restore averaged 21.0 fps and the
large-folder `Backspace Enter` capture averaged 15.7 fps. The white-brush runs
captured 22.6, 21.3 and 21.1 fps. One of three contained a bright flash frame:
its mean was 239.5, 194.3 points above that run's median of 45.2. The other
two runs did not catch a bright outlier. The dark-brush runs captured 21.3,
21.1 and 21.1 fps and showed no comparable outlier; their brightest frames
were at most 9.3 points above their run medians. Thus the capture rate caught
the white-brush flash in some, but not all, runs. A run without a bright frame
does not prove that no flash occurred, so the #2957 judgment remains partly
human.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat launch --left C:\scratch\left --right C:\scratch\right
tools\fman_ui.bat restart
tools\fman_ui.bat restart --restore-panes
tools\fman_ui.bat state
tools\fman_ui.bat commands
tools\fman_ui.bat dialog
tools\fman_ui.bat links
tools\fman_ui.bat native-windows
tools\fman_ui.bat close-native-windows
tools\fman_ui.bat command reload --pane 0
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat viewer --pane 0
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat key-down Shift
tools\fman_ui.bat key-up Shift
tools\fman_ui.bat type hidden
tools\fman_ui.bat click --file visible.txt --pane 0 --double
tools\fman_ui.bat click --x 250 --y 140 --right
tools\fman_ui.bat context-menu --session <session_id>
tools\fman_ui.bat choose-context-menu --menu-id <menu_id> --action-id <action_id> --session <session_id>
tools\fman_ui.bat click --x 50 --y 7 --middle
tools\fman_ui.bat drag --x 300 --y 60 --to-x 240 --to-y 60
tools\fman_ui.bat drop --file <drop_source path from launch> --copy
tools\fman_ui.bat drag-file --file visible.txt --pane 0 --to-pane 1 --copy
tools\fman_ui.bat hover --x 400 --y 60
tools\fman_ui.bat window --width 800 --height 600
tools\fman_ui.bat window --y 200
tools\fman_ui.bat window --screen 1
tools\fman_ui.bat screenshot %TEMP%\fman.png
tools\fman_ui.bat screenshot --screen %TEMP%\fman-screen.png
tools\fman_ui.bat close
```

`hover` uses the same window coordinates as `click --x/--y`. It reports the
tooltip text because tooltips are separate windows and do not appear in the
screenshot. The hover highlight remains until another mouse event. `window`
reports the actual dimensions; later main-window screenshots keep the requested
size. Popup screenshots use the popup's natural dimensions.

### Example: check long-path hover and shortening (validation task #2366)

These coordinates fit the 800×600 window. Adjust them to the screenshot if your
layout differs. The first hover's `tooltip` should be the full path. The
screenshots show the ellipsis highlight, menu-item highlight, and shortened
path:

```bat
tools\fman_ui.bat launch --deep 6
tools\fman_ui.bat click --file deep --double --pane 0
tools\fman_ui.bat click --file level_1 --double --pane 0
tools\fman_ui.bat click --file level_2 --double --pane 0
tools\fman_ui.bat click --file level_3 --double --pane 0
tools\fman_ui.bat click --file level_4 --double --pane 0
tools\fman_ui.bat click --file level_5 --double --pane 0
tools\fman_ui.bat click --file level_6 --double --pane 0
tools\fman_ui.bat window --width 800 --height 600
tools\fman_ui.bat screenshot %TEMP%\fman-path-bar.png
tools\fman_ui.bat hover --x 180 --y 10
tools\fman_ui.bat hover --x 85 --y 10
tools\fman_ui.bat screenshot %TEMP%\fman-ellipsis-hover.png
tools\fman_ui.bat click --x 85 --y 10
tools\fman_ui.bat hover --x 70 --y 48
tools\fman_ui.bat screenshot %TEMP%\fman-hidden-folders-menu.png
tools\fman_ui.bat keys Escape
tools\fman_ui.bat close
```

The folder clicks stay inside the generated fixture. The coordinates target the
path-bar text and ellipsis, then a menu item in the popup.

### Example: check Help and Changelog links (validation task #2302)

```bat
tools\fman_ui.bat launch --previous-version 1.0.0
tools\fman_ui.bat links
tools\fman_ui.bat command help --pane 0
tools\fman_ui.bat links
tools\fman_ui.bat close
```

The first `links` result shows the `Updated to v…` message and its Changelog
address in `status_messages[].links`. The message fades from the status bar
after 5 seconds but remains in the readout. After `help`, `opened_urls` ends
with the Help address; no browser is opened by the isolated instance.
If a startup message box prevents `command help`, dismiss it with
`tools\fman_ui.bat keys Escape` and retry the Help command.

`command` accepts an optional JSON argument object before `--pane`, for example
`tools\fman_ui.bat command open_directory "{\"url\":\"file://C:/\"}"`.
Command URLs use fman's unescaped file URL form; `Path.as_uri()` adds a slash
and escapes characters, so it is unsuitable for URLs sent to fman commands.
`click --file` accepts either a full fman URL or a bare file name; names resolve
against the selected pane's current folder. While the folder tree or a viewer is
mounted on that pane, `click --file` answers 409 because the file list is hidden;
pane commands then act on the tree's highlighted folder. Input commands accept
`--settle` milliseconds (default 500) to wait for the UI after acting.

`drag` uses the same window coordinates as `click --x` and `click --y`. Find a
column header's right edge in a screenshot and start the drag there. Drags that
start on file rows are refused to protect internal file-list drags. Use
`drag-file` to drag rows between the two fixture panes; `--file` accepts either
a full fman URL or a name resolved against the source pane, and `--onto` accepts
a folder row resolved against the target pane. The drop uses fman's normal copy
or move behavior.

### Example: drag a fixture file between panes (validation task #2564)

With copy confirmation enabled, `drag-file` sends the file URLs and drop events
used by an internal row drag. The normal Copy prompt appears in `dialog`;
confirm it, then check that `files --pane 1` lists `visible.txt`. The move
example targets a folder row in the other pane.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat drag-file --file visible.txt --pane 0 --to-pane 1 --copy
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat close

tools\fman_ui.bat launch
tools\fman_ui.bat drag-file --file visible.txt --pane 0 --to-pane 1 --move --onto folder
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat click --file folder --pane 1 --double
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat close
```

### Example: drop an external file (validation task #2447)

`launch` creates a disposable `drop_source/dropped.txt` outside both pane
folders and returns its path as `drop_source`. Pass that path to `drop`; the
driver refuses sources outside its session folder. Without the test plugin, a
Core copy or move prompt may appear. `dialog` shows that prompt, and `keys
Return` confirms it. A copy leaves the source in `drop_source`; the file appears
in pane 1 (or inside `folder` when `--onto folder` is used). A move also puts
the file in pane 1 and removes it from `drop_source`.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat drop --file "<drop_source path from launch>" --copy
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat close

tools\fman_ui.bat launch
tools\fman_ui.bat drop --file "<drop_source path from launch>" --move --onto folder
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat click --file folder --pane 1 --double
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat close
```

The optional plugin claims the drop before Core handles it. It writes
`claimed_drop.txt` into the destination with the dropped names and copy/move
flag; pane 1 has that note but no `dropped.txt`, and `dialog` remains `null`.

```bat
tools\fman_ui.bat launch --drop-plugin
tools\fman_ui.bat drop --file "<drop_source path from launch>" --copy
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat dialog
tools\fman_ui.bat close
```

### Example: check a platform-restricted command

`launch --platform-test-plugin` installs a disposable plugin whose
`Test Platform Restricted Command` is supported only on Linux. On Windows and
macOS, confirm `TestPlatformRestrictedCommand` appears in the application
commands, then invoke it and check the latest `status_messages` entry from
`links`: fman should say `TestPlatformRestrictedCommand is not available on
Windows.` or `TestPlatformRestrictedCommand is not available on Mac.`. The
command action must not run on those platforms. On Linux, invoking the same
command should instead show `Platform test action ran.`.

```bat
tools\fman_ui.bat launch --platform-test-plugin
tools\fman_ui.bat commands
tools\fman_ui.bat command TestPlatformRestrictedCommand
tools\fman_ui.bat links
tools\fman_ui.bat close
```

### Example: check plugin command details and folder navigation

`launch --favorites-plugin` installs a disposable plugin under the session's
isolated `Plugins/User/FMAN-Favorites` folder. Its `Go To Favorite` command is
a test double: it only displays a status message and does not implement or read
real Favorites data. The launch result reports its exact filesystem path as
`favorites_plugin_dir`; restart preserves both the path and installed fixture,
and close removes them with the rest of the session.

This installed plugin fixture is distinct from `--plugin-info-fixtures`, which
only supplies local descriptions to the Install plugin catalog and registers
no command.

Use the retained session id for every subsequent driver command. Check the
`commands` output for `go_to_favorite`, open the command palette with
`Ctrl+Shift+P`, select `Go To Favorite`, and press `Shift+Return` to inspect its
More actions menu. Read `dialog` after each menu or details transition and use
the controls it reports to choose `Info`, then `Open plugin directory`. The Info
entry should be `Info: Plugin command - FMAN-Favorites`; its details should
show `Command: go_to_favorite`, `Source: Plugin - FMAN-Favorites`, and the exact
`favorites_plugin_dir` path from the launch result. After opening the plugin
directory, `state` should show the originating pane at that folder's file URL.
Restart the same session and confirm `go_to_favorite` remains available.

```powershell
$launch = tools\fman_ui.bat launch --favorites-plugin | ConvertFrom-Json
$session = $launch.session_id
$expectedPluginUrl = [Uri]::new(
  ((Resolve-Path $launch.favorites_plugin_dir).Path +
    [IO.Path]::DirectorySeparatorChar)).AbsoluteUri
try {
  tools\fman_ui.bat commands --session $session
  tools\fman_ui.bat keys Ctrl+Shift+P --session $session
  tools\fman_ui.bat type 'Go To Favorite' --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat keys Shift+Return --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat type Info --session $session
  tools\fman_ui.bat keys Return --session $session
  tools\fman_ui.bat dialog --session $session

  # The Info dialog shows the source and offers OK and Open plugin directory.
  # Inspect dialog controls before moving focus to the second button.
  tools\fman_ui.bat keys Tab --session $session
  tools\fman_ui.bat dialog --session $session
  tools\fman_ui.bat keys Return --session $session
  $state = tools\fman_ui.bat state --session $session | ConvertFrom-Json
  if ($state.panes[0].path -ne $expectedPluginUrl -and
      $state.panes[1].path -ne $expectedPluginUrl) {
    throw "Neither pane opened the fixture folder: $($state.panes | ConvertTo-Json -Compress)"
  }
  tools\fman_ui.bat restart --session $session
  tools\fman_ui.bat commands --session $session
}
finally {
  tools\fman_ui.bat close --session $session
}
```

The expected source label is `Plugin - FMAN-Favorites`. The test double only
checks command-source details and navigation; it does not validate real
Favorites behavior.

`hover --x N --y N` moves over the widget at those window coordinates and
returns its type and visible tooltip. The mouse move remains in place so the
next screenshot can show a hover highlight. `window --width N --height N`
resizes the isolated fman window and reports its actual dimensions and usable
screen area. Values from 200 through 10000 are accepted; main-window screenshots
keep that requested size, including widths below the usual minimum. When a
popup is active, the screenshot captures the popup on its own at its natural
dimensions.

When a command opens an fman dialog, its HTTP request stays open until the
dialog is answered and may time out in the driver. If a dialog is active, the
command prints `{"running": true, "dialog": ...}` so the check can inspect its
type, title, text and buttons. `dialog` reads the active dialog directly. Use
`keys Return` or `keys Escape` to answer it, then inspect the command result or
run `dialog` again:

```bat
tools\fman_ui.bat command move_to_trash --pane 0
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat dialog
```

`dialog` also reports visible non-modal progress dialogs. Their `text` is the
dialog label, and `progress` contains its current `value` and `maximum`.
Plain screenshots paint these dialogs over the main window at their on-screen
position, clipping parts outside it; `screenshot --screen` includes them in
their real stacking order.
`viewer --pane N` reads the mounted viewer in that pane. For video it reports
`loaded`, `paused`, `position` (seconds), and `duration` (seconds); before the
player starts, the last three values are `null`. Video areas remain black in
screenshots, so use this readout to check playback.

## Example: first-start tutorial and consent

Use `--first-start` to verify the first-start flow. The welcome overlay's No
button responds to `Alt+N`; the consent question's “No thanks” button responds
to three Tabs followed by Return on the Windows driver:

```bat
tools\fman_ui.bat launch --first-start
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Alt+N
tools\fman_ui.bat restart
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Tab Tab Tab Return
tools\fman_ui.bat restart
tools\fman_ui.bat dialog
tools\fman_ui.bat close
```

The first `dialog` result is an `Overlay` with the welcome text and its No and
Yes buttons. The next `dialog` result is the consent `MessageBox`; after
choosing “No thanks”, the final result is `null`.

## Example: first-use video playback

This checks the video player's first-use download in a fresh profile. The
launch result identifies the checkout build. While `view_file` is waiting,
`dialog` shows download progress; poll `viewer` before and after playback starts
to see its position advance.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat click --file video.mp4 --pane 0
tools\fman_ui.bat command view_file --pane 0
tools\fman_ui.bat dialog
tools\fman_ui.bat viewer --pane 0
timeout /t 2 /nobreak >nul
tools\fman_ui.bat viewer --pane 0
tools\fman_ui.bat close
```

From Git Bash, a lone `/` argument becomes a path. Send it with `type /` or
prefix the command with `MSYS_NO_PATHCONV=1`.

The download dialog may already be gone by the time `dialog` is run if the
download completed quickly. When the libmpv archive is unavailable, `dialog`
reports the failure alert instead. Always close the session when the check is
finished.

## macOS

Run `tools/fman_ui.sh` with the same commands and arguments as the Windows
batch file. Sessions and fixtures live under `$TMPDIR/fman-ui/`. The driver
starts fman and its watchdog in separate process sessions so they keep running
after the shell command exits. `keys Ctrl+…` sends the Command key. The
`hidden.txt` fixture is visible on macOS. Files fman moves to the Trash stay
there after the session closes; `command undo` puts the latest ones back.
`tools/frozen_smoke_test.py target/fman.app` is the quick check of a frozen
build that the macOS workflow runs on each disk image.

## Example: check Force copy and Force move

This follows validation task #2075. On Windows, select two fixture files in the
left pane, then check the copy result in the right pane. Run the copy again to
inspect the overwrite dialog, then move and undo a file:

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat keys Ctrl+F5
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat keys Ctrl+F5
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat keys Ctrl+F6
tools\fman_ui.bat command undo --pane 0
tools\fman_ui.bat close
```

On macOS, confirm both commands are registered and searchable in the palette:

```sh
tools/fman_ui.sh launch
tools/fman_ui.sh commands
tools/fman_ui.sh keys Ctrl+Shift+P
tools/fman_ui.sh type Force
tools/fman_ui.sh screenshot "$TMPDIR/fman-force-transfer.png"
tools/fman_ui.sh keys Escape
tools/fman_ui.sh close
```

## Example: hide and unhide a file

This follows the core actions from validation task #1492. The command palette
searches for the hide command; both pane listings can then be checked without
reading pixels.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type hidden
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 0
tools\fman_ui.bat files --pane 1
tools\fman_ui.bat screenshot %TEMP%\fman-hidden.png
attrib -h "%TEMP%\fman-ui\<session-id>\left\hidden.txt"
tools\fman_ui.bat close
```

The `dialog` command reports the in-window palette and prompts, including their
visible text and `font_sizes`. Quicksearch readouts use `title`, `value`, and
`footer`, plus `items` and `current_index`. Each item contains its `title`,
`hint`, and `description`; `current_index` is the zero-based highlighted row,
or `null` when no row is highlighted. `items` contains every row in the current
filtered model, including rows reached by scrolling, not only rows currently in
the viewport. Opaque item values are not included. Prompts use `title`,
`value`, and `detail`. Missing or hidden labels have a `null` font size. A
screenshot shows the main window with that dialog over it (separate modal
dialogs and popups are still captured on their own).
The fixture's hidden attribute is set when `launch` creates it; the `attrib`
line shows how to reset it if a check toggled it. Run `close` even when the
check fails so the process and temporary session are removed.

## Example: set a folder colour and find the folder (validation task #3001)

The picker rows show the available folder colours. Check `current_index` and
the row at that index before confirming a choice. `Find by colour` then shows
matching folder paths; its final cursor target is the folder in its parent, so
the pane path, cursor, and explicit `selection` are separate pieces of state.

The command call may return `running: true` with the open dialog when the
command is waiting for a picker response. Poll `dialog` for a bounded time
while the picker or navigation settles. This example uses a disposable default
session and always closes that exact session, even when a check fails:

```powershell
$launch = tools\fman_ui.bat launch | ConvertFrom-Json
$session = $launch.session_id
$rootUrl = $launch.panes[0].path.TrimEnd('/')
$folderUrl = "$rootUrl/folder"

function Wait-Quicksearch {
  for ($attempt = 0; $attempt -lt 20; $attempt++) {
    $readout = tools\fman_ui.bat dialog --session $session | ConvertFrom-Json
    if ($readout.dialog -and $readout.dialog.type -eq 'Quicksearch') {
      return $readout.dialog
    }
    Start-Sleep -Milliseconds 100
  }
  throw 'Quicksearch did not appear within two seconds.'
}

function Confirm-BlueChoice {
  $readout = Wait-Quicksearch
  if ($readout.items.Count -ne 1 -or $readout.current_index -eq $null -or
      $readout.items[$readout.current_index].title -ne 'blue') {
    throw "Blue is not the highlighted choice: $($readout | ConvertTo-Json -Compress)"
  }
  tools\fman_ui.bat keys Return --session $session
}

try {
  tools\fman_ui.bat click --file folder --pane 0 --session $session
  $start = tools\fman_ui.bat command set_folder_color --pane 0 --session $session |
    ConvertFrom-Json
  if (-not $start.running) { throw 'Set folder colour did not wait for its picker.' }
  $choices = Wait-Quicksearch
  if ($choices.current_index -eq $null -or
      -not ($choices.items.title -contains 'blue')) {
    throw 'The folder colour choices are not readable.'
  }
  tools\fman_ui.bat type blue --session $session
  Confirm-BlueChoice

  tools\fman_ui.bat click --file visible.txt --pane 0 --session $session
  $start = tools\fman_ui.bat command find_by_color --pane 0 --session $session |
    ConvertFrom-Json
  if (-not $start.running) { throw 'Find by colour did not wait for its picker.' }
  $choices = Wait-Quicksearch
  tools\fman_ui.bat type blue --session $session
  Confirm-BlueChoice

  $results = Wait-Quicksearch
  if ($results.current_index -eq $null -or
      $results.items[$results.current_index].title -ne 'folder') {
    throw "The folder result is not highlighted: $($results | ConvertTo-Json -Compress)"
  }
  tools\fman_ui.bat keys Return --session $session

  $state = $null
  for ($attempt = 0; $attempt -lt 20; $attempt++) {
    $state = tools\fman_ui.bat state --session $session | ConvertFrom-Json
    if ($state.panes[0].path -eq $rootUrl -and
        $state.panes[0].cursor -eq $folderUrl) { break }
    Start-Sleep -Milliseconds 100
  }
  if ($state.panes[0].path -ne $rootUrl -or
      $state.panes[0].cursor -ne $folderUrl) {
    throw "Unexpected parent path or folder cursor: $($state.panes[0] | ConvertTo-Json -Compress)"
  }
  [pscustomobject]@{
    path = $state.panes[0].path
    cursor = $state.panes[0].cursor
    selection = $state.panes[0].selection
  }
}
finally {
  tools\fman_ui.bat close --session $session
}
```

The final check expects the active pane path to equal the launch root and its
cursor to equal the fixture folder URL. It reports `selection` separately;
the cursor target does not need to appear in the explicit multi-selection list.

Rename is not a prompt: F2 and Shift+F6 edit the selected name inline. While
that editor is open, `dialog` reports `type: "RenameEditor"` and the edited
name in `value`; `command` is refused until Return or Escape closes the editor.
Copy, Move and New folder are prompts and report `type: "Prompt"`, the full
message in `text`, and the current entry text in `value`. For a single item, a
Copy or Move message includes the source name and a second line with the
destination folder. Password prompts report `value` as `null` so typed
passwords are never exposed. This follows validation task #2206:

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat state
tools\fman_ui.bat click --file folder --pane 0
tools\fman_ui.bat keys F5
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat keys F6
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat close
```

Compare each prompt's destination line with the right pane's folder in the
`state` result.

## Choose from a file context menu

Right-click a fixture with `click --file <name> --right`, then run
`context-menu --session <session_id>`. It reads fman's active Qt file-view menu
and returns a `menu_id` and an `actions` list. Each leaf has an `action_id`, a
`caption` without accelerator markup, a `path` of captions from the top level
through any submenus, and `enabled` and `visible` flags. Find the intended action
by its full path, check that it is enabled and visible, then pass both IDs from
that read to `choose-context-menu --menu-id <menu_id> --action-id <action_id>`
with the same session ID. The driver checks the fixture boundary and runs the
action on the source view with the right-clicked target selected.

IDs are opaque and apply only to the latest read of that open menu in that
session. A successful choice consumes the IDs. The driver checks that the
popup, menu contents, source view, location and selection still match the
readout. It refuses ambiguous action paths and unavailable actions. Both
commands support fman's Qt menu, including its Qt submenus, and refuse the
optional native Windows menu when it is open. Coordinate clicks use the active
popup or modal widget's origin while one is open, and the main window's origin
otherwise. Use the returned IDs to choose a context-menu action.

### Windows example: Rename from the Qt menu, then Quit from the palette

Use a fresh private launch with generated fixtures. You can point `TEMP` and
`TMP` to the same fresh directory before launch to isolate the session index as
well. Keep that environment for every command in the example. Fresh profiles
start with the optional native Windows menu off. From Windows Command Prompt,
enable folder sizes in the new profile with this command.

```bat
tools\fman_ui.bat launch --core-settings "{\"selection_summary_folder_sizes\":true,\"selection_summary_location\":\"window\"}"
```

Use the returned `session_id` in place of `ID` throughout. Put a small file such
as `payload.txt` in the generated `folder` under the returned `left` directory.
Choose an unused name such as `renamed-fixture`. If scripting the recipe, put
the final `close --session ID` in `finally` so a returned ID is cleaned up even
when a check fails.

```bat
tools\fman_ui.bat click --file folder --session ID
tools\fman_ui.bat keys Space --session ID
tools\fman_ui.bat state --session ID
tools\fman_ui.bat status --session ID
tools\fman_ui.bat keys Ctrl+D --session ID
tools\fman_ui.bat click --file visible.txt --session ID
tools\fman_ui.bat state --session ID
tools\fman_ui.bat click --file folder --right --session ID
tools\fman_ui.bat context-menu --session ID
```

Check that the first `state` lists the folder as the only selection and `status`
shows one folder selected with the payload size. In the second `state`, the
selection should be empty and the cursor should be on `visible.txt`. In the
menu readout, locate the unique enabled, visible `Rename` leaf. Replace
`MENU_ID` and `RENAME_ID` with the returned IDs before proceeding.

```bat
tools\fman_ui.bat choose-context-menu --menu-id MENU_ID --action-id RENAME_ID --session ID
tools\fman_ui.bat dialog --session ID
tools\fman_ui.bat keys Ctrl+A --session ID
tools\fman_ui.bat type renamed-fixture --session ID
tools\fman_ui.bat dialog --session ID
tools\fman_ui.bat keys Return --session ID
tools\fman_ui.bat files --session ID
tools\fman_ui.bat dialog --session ID
```

The first `dialog` should be `RenameEditor` with `value` set to `folder`. Check
the new value before pressing Return. Afterwards `files` should show the new
name in place of `folder`, the payload should be inside the renamed folder, and
`dialog` should be empty.

```bat
tools\fman_ui.bat keys Ctrl+Shift+P --session ID
tools\fman_ui.bat dialog --session ID
tools\fman_ui.bat type Quit --session ID
tools\fman_ui.bat dialog --session ID
```

Check for `Quicksearch` titled `Command Palette`, then check that the query is
`>Quit` and `items[current_index]` is titled `Quit`. Press Return and wait for
the owned fman process from `launch` (`fman_pid`, or `pid` if absent) to exit
before running close by ID.

```bat
tools\fman_ui.bat keys Return --session ID
tools\fman_ui.bat close --session ID
```

Check that `close` returns `ok: true`, removes the session directory, and clears
its matching `current.json` entry. If cleanup reports a failed stage, keep the
session ID and temp environment for a retry.

## Example: palette text sizes across themes and zoom (validation task #2273)

The first dialog readout should be `null`. The palette readouts include its
title, query, and hint sizes; confirm `title > value > footer` in Dark and Light
themes before and after changing the pane font. New folder is a prompt, while
Rename is an inline editor:

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat dialog
tools\fman_ui.bat screenshot %TEMP%\fman-palette-dark.png
tools\fman_ui.bat keys Escape
tools\fman_ui.bat command increase_pane_font_size --pane 0
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type "Select theme"
tools\fman_ui.bat keys Return
tools\fman_ui.bat type Light
tools\fman_ui.bat keys Down
tools\fman_ui.bat keys Return
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat dialog
tools\fman_ui.bat screenshot %TEMP%\fman-palette-light.png
tools\fman_ui.bat keys Escape
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat keys F7
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat keys F2
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat close
```

## Example: text viewer in Dark and Light themes (validation task #2939)

With a text viewer open, Ctrl+Shift+P opens the viewer's own palette, which
lists viewer commands only and not Select theme. Press `keys Escape` to close
the viewer before switching themes; `viewer` then reports `null`.

In the theme list, `type Light` lists Finder Light first. Press `keys Down`
once to reach plain Light, and confirm with `state` that `theme` is `Light`
before capturing:

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat command view_file --pane 0
tools\fman_ui.bat state
tools\fman_ui.bat screenshot %TEMP%\fman-viewer-dark.png
tools\fman_ui.bat keys Escape
tools\fman_ui.bat viewer --pane 0
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type "Select theme"
tools\fman_ui.bat keys Return
tools\fman_ui.bat type Light
tools\fman_ui.bat keys Down
tools\fman_ui.bat keys Return
tools\fman_ui.bat state
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat command view_file --pane 0
tools\fman_ui.bat screenshot %TEMP%\fman-viewer-light.png
tools\fman_ui.bat close
```

The first `state` shows `"theme": "Monokai"`, fman's default dark theme, and
`viewer` after Escape is `null`.
The second `state` shows `"theme": "Light"`. The Light screenshot shows the
viewer with a light background and its line-number gutter.

## Example: narrow a column

This follows validation task #2072. Sort by Size, capture the header, then drag
the Size/Modified boundary left until Size no longer fits beside its sort arrow.
Use the screenshot to adjust the coordinates if needed, then capture the compact
header layout.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat click --x 80 --y 56
tools\fman_ui.bat screenshot %TEMP%\fman-column-before.png
tools\fman_ui.bat drag --x 123 --y 56 --to-x 52 --to-y 56
tools\fman_ui.bat screenshot %TEMP%\fman-column-after.png
tools\fman_ui.bat close
```

## Example: undo a file from the Recycle Bin

This follows validation task #1493. After `move_to_trash` times out, inspect the
active fman confirmation and answer it with `Return`. Undo restores the file;
the `state` result shows its cursor and selection. A second Undo opens the
"Nothing to undo." message. Repeat the same actions for the file in the
bracketed fixture folder to check that its path is handled literally.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat command move_to_trash --pane 0
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat files --pane 0
tools\fman_ui.bat command undo --pane 0
tools\fman_ui.bat files --pane 0
tools\fman_ui.bat state
tools\fman_ui.bat command undo --pane 0
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat click --file [--brackets--] --pane 0 --double
tools\fman_ui.bat click --file visible.txt --pane 0
tools\fman_ui.bat command move_to_trash --pane 0
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Return
tools\fman_ui.bat command undo --pane 0
tools\fman_ui.bat files --pane 0
tools\fman_ui.bat state
tools\fman_ui.bat command undo --pane 0
tools\fman_ui.bat dialog
tools\fman_ui.bat keys Escape
tools\fman_ui.bat close
```

`close` stops the isolated process, removes only trashed items from its own
session folder, and deletes that folder. Entries from the rest of the user's
Recycle Bin are preserved.

`restart` asks fman to quit gracefully and kills it after 15 seconds if needed.
It keeps the same profile, fixtures, port and token, so settings changed during
the check remain in place. Plain `restart` starts fman with the session's two
launch folders again, and a folder given on the command line replaces the active
tab's folder, so each pane's active tab shows its launch folder afterwards; the
other tabs come back. `restart --restore-panes` starts fman without those folders,
the way a user starts it, so every pane, tab and active tab comes back from the
state fman saved on quit. Use it whenever the check is about what fman restores.

`click --middle` sends a middle-button press and release; on a tab it closes
that tab. `--right` and `--middle` cannot be combined.

## Global hotkey across a restart: `global-hotkey-check`

`global-hotkey-check` answers one question on Windows: does a global hotkey set
in fman still bring fman forward after fman quits and starts again?

**It uses the real desktop.** Every other command posts Qt events inside the
private fman. This one sends genuine system keyboard input and moves the
foreground between fman, a small window of its own and back, so it needs the
explicit `--native-input` flag. Do not type while it runs: a key can land in
fman's shortcut dialog. It refuses to press keys while a key or mouse button is
held, while the desktop is locked or disconnected, or when the window that
should receive the keys is not in front. A second check in the same Windows
session stops at once.

`--session` is required. The session must use its generated `left` and `right`
folders, have no global hotkey yet, show no dialog and not be a demo session.
The shortcut is the first free one of `Ctrl+Alt+Shift+F11`,
`Ctrl+Alt+Shift+F10` and `Ctrl+Alt+Shift+F9`; another program's shortcut is
never taken away. `--wait MS` sets the longest wait for each observed step
(default 5000).

```powershell
$session = $null
try {
    $session = (tools\fman_ui.bat launch | ConvertFrom-Json).session_id
    $check = tools\fman_ui.bat global-hotkey-check --session $session --native-input | ConvertFrom-Json
    if ($check.status -ne 'passed') { throw "$($check.status): $($check.reason) $($check.detail)" }
} finally {
    if ($null -ne $session) { tools\fman_ui.bat close --session $session }
}
```

The check works in this order, and the result has one field for each part:

| Field | Evidence |
| --- | --- |
| `conflict` | The driver holds the shortcut itself, so **Set global hotkey** must show a new "already in use" message and save nothing. |
| `setup` | With the shortcut free, fman shows a new success message and saves exactly that shortcut. |
| `before_restart`, `after_restart` | One real key press brings the minimized fman window to the front (`activated`), a second one minimizes it (`minimized`). |
| `shutdown` | The old process, its exit code, whether it was `forced` to stop after 15 seconds, and the time from the quit request to the exit, measured in steps of about 0.25 seconds. A `request_error` is normal, because fman closes the connection while it quits. |
| `release_probe` | While no fman runs, the driver could register the shortcut and gave it back. |
| `restart` | The saved shortcut, whether the other settings kept their values, and any startup dialog or status message. |
| `cleanup` | The shortcut was removed with Backspace and is free again. If that fails, only this session's fman is stopped. |

`status` decides the exit code; only `passed` exits with 0:

- `passed`: every observation above was made, fman quit by itself with exit
  code 0, and the cleanup succeeded.
- `failed`: fman did something wrong, for example it did not come forward, lost
  the setting or had to be stopped.
- `inconclusive`: the check could not tell. `reason` names the cause, such as
  `desktop_unavailable`, `keys_held`, `foreground_denied`, `chord_taken` or
  `exit_code_unknown`.

`foreground_denied` is common when the driver runs in the background while
someone uses the computer: Windows lets a background program come forward only
under certain conditions, and the check does not work around that. Close other
work, leave the keyboard alone and run it again.

What a result does not show:

- The quit time is measured, not judged.
- A free shortcut after the quit does not prove that fman unregistered it:
  Windows also frees the shortcuts of a process that ended.
  `ApplicationContextQuitTest` covers fman's own cleanup.
- `build` names the checkout or frozen build that ran. A checkout result says
  nothing about the newest installed release or the user's own profile.

`tools/test_fman_ui_global_hotkey_windows.py` runs the whole check against a
real session when `FMAN_UI_TEST_NATIVE_HOTKEY=1` is set. Without it, the driver
tests never press system keys.

## Example: check tabs across a restart (validation task #2949)

Open three tabs in pane 0, close one with the middle mouse button, restart the
way a user would and close tabs down to the last one. Compare the `tabs` and
`active_tab` values of pane 0 in each `state` result instead of screenshots.

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat keys Ctrl+T
tools\fman_ui.bat click --file folder --double --pane 0
tools\fman_ui.bat keys Ctrl+T
tools\fman_ui.bat state
tools\fman_ui.bat screenshot %TEMP%\fman-tabs.png
tools\fman_ui.bat click --x <x> --y <y> --middle
tools\fman_ui.bat state
tools\fman_ui.bat keys Ctrl+T
tools\fman_ui.bat restart --restore-panes
tools\fman_ui.bat state
tools\fman_ui.bat keys Ctrl+W
tools\fman_ui.bat keys Ctrl+W
tools\fman_ui.bat state
tools\fman_ui.bat keys Ctrl+W
tools\fman_ui.bat state
tools\fman_ui.bat close
```

The first `state` shows three `tabs` with `active_tab` 2. The tab row is the top
strip of the pane, about 7 pixels from the top of the window; read a tab's `x`
from the screenshot and use it in the middle click, after which `state` shows
two tabs. After `restart --restore-panes`, `state` shows the same three `tabs`
and `active_tab` as before the restart. Two `Ctrl+W` leave one tab; the last
`Ctrl+W` changes nothing, so the last two `state` results are equal.

## Example: check pane location bars after restart

This follows validation task #2174. Hide the pane location bars from the command
palette, restart the same isolated session, and confirm the bars remain hidden:

```bat
tools\fman_ui.bat launch
tools\fman_ui.bat keys Ctrl+Shift+P
tools\fman_ui.bat type "Toggle pane location bars"
tools\fman_ui.bat keys Return
tools\fman_ui.bat screenshot %TEMP%\fman-location-bars-hidden.png
tools\fman_ui.bat restart
tools\fman_ui.bat screenshot %TEMP%\fman-location-bars-after-restart.png
tools\fman_ui.bat state
tools\fman_ui.bat close
```

## Example: check plugin shortcut conflict choices (validation task #3022)

Each scenario needs a fresh session. Refused shortcut choices are saved in that
profile and suppress a later conflict warning. The fixture is opt-in and its
support command installs the candidate through Core's normal review dialog.
The launch result's `binding_conflict_fixture` object includes the candidate
directory, platform-specific binding file, action and installation command,
and the expected status marker. Use the actual returned session id on every
driver call. The examples below use `ConvertFrom-Json` and `Invoke-FmanDriver`
as small PowerShell helpers; each `try/finally` closes any created session.

```powershell
function Invoke-FmanDriver([string[]] $Arguments) {
    $result = & tools\fman_ui.bat @Arguments
    if ($LASTEXITCODE -ne 0) { throw "fman UI driver failed: $Arguments" }
    return ($result | ConvertFrom-Json)
}
function Start-ConflictSession([bool] $OptIn) {
    $arguments = @('launch')
    if ($OptIn) { $arguments += '--binding-conflict-plugin' }
    return Invoke-FmanDriver $arguments
}
function Has-Command($Result, [string] $Name) {
    return ($Result.application -contains $Name) -or ($Result.pane -contains $Name)
}
function Wait-ForCommand([string] $Id, [string] $Name) {
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do { Start-Sleep -Milliseconds 100; $commands = Invoke-FmanDriver @('commands', '--session', $Id) }
    while (-not (Has-Command $commands $Name) -and [DateTime]::UtcNow -lt $deadline)
    if (-not (Has-Command $commands $Name)) { throw "Command $Name did not register within 10 seconds." }
}
```

Control: a plain session has neither fixture command registered. The example
also checks that the staged support directory is absent.

```powershell
$session = $null
try {
    $session = Start-ConflictSession $false
    $id = $session.session_id
    $commands = Invoke-FmanDriver @('commands', '--session', $id)
    if ((Has-Command $commands 'ui_install_binding_conflict_fixture') -or
        (Has-Command $commands 'ui_binding_conflict_action')) {
        throw 'Plain launch unexpectedly registered shortcut-conflict commands.'
    }
    if (Test-Path -LiteralPath (Join-Path $session.profile 'Plugins/User/Binding Conflict Test Support')) {
        throw 'Plain launch unexpectedly staged the support plugin.'
    }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```

Warning: launch a fresh opted-in session and invoke the support command after
startup. A modal command response may say `running: true`; poll `dialog` until
the real checklist appears or fail after the bounded wait. The single checked
Space row must show both command names and the explanatory text and buttons.

```powershell
$session = $null
try {
    $session = Start-ConflictSession $true
    $id = $session.session_id
    $fixture = $session.binding_conflict_fixture
    Invoke-FmanDriver @('command', $fixture.installation_command, '--session', $id)
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        Start-Sleep -Milliseconds 100
        $dialog = Invoke-FmanDriver @('dialog', '--session', $id)
    } while ($dialog.type -ne 'PluginBindingConflictDialog' -and [DateTime]::UtcNow -lt $deadline)
    if ($dialog.type -ne 'PluginBindingConflictDialog') { throw 'Conflict dialog did not appear within 10 seconds.' }
    if ($dialog.items.Count -ne 1 -or -not $dialog.items[0].checked -or
        $dialog.items[0].text -notmatch 'Space: toggle_selection → ui_binding_conflict_action' -or
        $dialog.text -notmatch 'Unticked shortcuts keep their current command:' -or
        $dialog.buttons -notcontains 'OK' -or $dialog.buttons -notcontains 'Cancel') {
        throw 'Conflict dialog did not expose the expected checklist.'
    }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```

Refuse: in a new profile, focus the checklist, untick Space with Home and
Space, confirm the changed readout, then accept. Inspect an existing binding
file with `file-contents`; use `Test-Path` for an absent file. Verify Space is
pinned to `toggle_selection`, then use `visible.txt`, Space and `state` to show
selection changes without the fixture action marker. Restart and repeat both
observations to confirm persistence.

```powershell
$session = $null
try {
    $session = Start-ConflictSession $true
    $id = $session.session_id; $fixture = $session.binding_conflict_fixture
    Invoke-FmanDriver @('command', $fixture.installation_command, '--session', $id)
    Invoke-FmanDriver @('keys', 'Home', 'Space', '--session', $id)
    $dialog = Invoke-FmanDriver @('dialog', '--session', $id)
    if ($dialog.items[0].checked) { throw 'Space did not become unticked.' }
    Invoke-FmanDriver @('keys', 'Return', '--session', $id)
    Wait-ForCommand $id $fixture.action_command
    if (Test-Path -LiteralPath $fixture.binding_file) {
        $bindings = Invoke-FmanDriver @('file-contents', $fixture.binding_file, '--session', $id)
        if ($bindings.text -notmatch '"keys"\s*:\s*\[\s*"Space"\s*\].*"command"\s*:\s*"toggle_selection"') { throw 'Space refusal pin is missing.' }
    } else { throw 'Expected user binding file was not created.' }
    Invoke-FmanDriver @('click', '--file', 'visible.txt', '--session', $id)
    $before = Invoke-FmanDriver @('state', '--session', $id)
    Invoke-FmanDriver @('keys', 'Space', '--session', $id)
    $after = Invoke-FmanDriver @('state', '--session', $id)
    if ((ConvertTo-Json $before.panes[0].selection -Compress) -eq (ConvertTo-Json $after.panes[0].selection -Compress)) { throw 'Pinned Space did not change selection.' }
    $links = Invoke-FmanDriver @('links', '--session', $id)
    if ($links.status_messages.text -match [regex]::Escape($fixture.status_marker)) { throw 'Refused Space ran the fixture action.' }
    Invoke-FmanDriver @('restart', '--session', $id)
    $bindings = Invoke-FmanDriver @('file-contents', $fixture.binding_file, '--session', $id)
    if ($bindings.text -notmatch '"keys"\s*:\s*\[\s*"Space"\s*\].*"command"\s*:\s*"toggle_selection"') { throw 'Space pin did not persist across restart.' }
    $before = Invoke-FmanDriver @('state', '--session', $id)
    Invoke-FmanDriver @('keys', 'Space', '--session', $id)
    $after = Invoke-FmanDriver @('state', '--session', $id)
    if ((ConvertTo-Json $before.panes[0].selection -Compress) -eq (ConvertTo-Json $after.panes[0].selection -Compress)) { throw 'Pinned Space stopped changing selection after restart.' }
    $links = Invoke-FmanDriver @('links', '--session', $id)
    if ($links.status_messages.text -match [regex]::Escape($fixture.status_marker)) { throw 'Refused Space ran the fixture action after restart.' }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```

Accept: use a new profile, keep Space checked and accept. Confirm the candidate
directory and action command exist. With `visible.txt` focused, Space must
show the fixture status marker while leaving pane selection unchanged; no
refusal pin should exist. Restart and repeat the action check.

```powershell
$session = $null
try {
    $session = Start-ConflictSession $true
    $id = $session.session_id; $fixture = $session.binding_conflict_fixture
    Invoke-FmanDriver @('command', $fixture.installation_command, '--session', $id)
    Invoke-FmanDriver @('keys', 'Return', '--session', $id)
    Wait-ForCommand $id $fixture.action_command
    if (-not (Test-Path -LiteralPath $fixture.candidate_directory)) { throw 'Accepted candidate directory is absent.' }
    if (Test-Path -LiteralPath $fixture.binding_file) { throw 'Accepting Space unexpectedly created a refusal pin.' }
    Invoke-FmanDriver @('click', '--file', 'visible.txt', '--session', $id)
    $before = Invoke-FmanDriver @('state', '--session', $id)
    Invoke-FmanDriver @('keys', 'Space', '--session', $id)
    $links = Invoke-FmanDriver @('links', '--session', $id)
    $after = Invoke-FmanDriver @('state', '--session', $id)
    if (-not ($links.status_messages.text -match [regex]::Escape($fixture.status_marker))) { throw 'Fixture status marker was not reported.' }
    if ((ConvertTo-Json $before.panes[0].selection -Compress) -ne (ConvertTo-Json $after.panes[0].selection -Compress)) { throw 'Accepted Space changed selection.' }
    Invoke-FmanDriver @('restart', '--session', $id)
    $before = Invoke-FmanDriver @('state', '--session', $id)
    Invoke-FmanDriver @('keys', 'Space', '--session', $id)
    $links = Invoke-FmanDriver @('links', '--session', $id)
    $after = Invoke-FmanDriver @('state', '--session', $id)
    if (-not ($links.status_messages.text -match [regex]::Escape($fixture.status_marker))) { throw 'Fixture action did not persist across restart.' }
    if ((ConvertTo-Json $before.panes[0].selection -Compress) -ne (ConvertTo-Json $after.panes[0].selection -Compress)) { throw 'Accepted Space changed selection after restart.' }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```

Cancel: in another clean profile, capture whether the candidate directory and
binding file exist, open the real warning, untick Space and press Escape.
Confirm Core removed the extracted directory, the action is absent, the
binding file is unchanged, and Space still changes selection. Invoke the
installer again to verify no stale candidate prevents installation, cancel
again, then close. Use bounded polling for dialog appearance, dismissal and
command registration; throw on each timeout. Session-derived paths and
`Test-Path -LiteralPath` keep filesystem checks scoped to the fixture profile.
These are future agent-check instructions; implementing the fixture does not
resolve validation task #3022 through the tickets API.

```powershell
$session = $null
try {
    $session = Start-ConflictSession $true
    $id = $session.session_id; $fixture = $session.binding_conflict_fixture
    $hadCandidate = Test-Path -LiteralPath $fixture.candidate_directory
    $hadBindings = Test-Path -LiteralPath $fixture.binding_file
    if ($hadCandidate) { throw 'Fresh profile already contains the candidate directory.' }
    $beforeBindings = if ($hadBindings) { (Invoke-FmanDriver @('file-contents', $fixture.binding_file, '--session', $id)).text } else { $null }
    Invoke-FmanDriver @('command', $fixture.installation_command, '--session', $id)
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do { Start-Sleep -Milliseconds 100; $dialog = Invoke-FmanDriver @('dialog', '--session', $id) }
    while ($dialog.type -ne 'PluginBindingConflictDialog' -and [DateTime]::UtcNow -lt $deadline)
    if ($dialog.type -ne 'PluginBindingConflictDialog') { throw 'Conflict dialog did not appear within 10 seconds.' }
    if (-not (Test-Path -LiteralPath $fixture.candidate_directory)) { throw 'Candidate was not extracted before review.' }
    Invoke-FmanDriver @('keys', 'Home', 'Space', '--session', $id)
    Invoke-FmanDriver @('keys', 'Escape', '--session', $id)
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do { Start-Sleep -Milliseconds 100; $dialog = Invoke-FmanDriver @('dialog', '--session', $id) }
    while ($dialog.type -eq 'PluginBindingConflictDialog' -and [DateTime]::UtcNow -lt $deadline)
    if ($dialog.type -eq 'PluginBindingConflictDialog') { throw 'Cancelled dialog did not close within 10 seconds.' }
    if (Test-Path -LiteralPath $fixture.candidate_directory) { throw 'Cancel left the candidate directory behind.' }
    $commands = Invoke-FmanDriver @('commands', '--session', $id)
    if (Has-Command $commands $fixture.action_command) { throw 'Cancelled candidate command is still registered.' }
    $hasBindings = Test-Path -LiteralPath $fixture.binding_file
    if ($hadBindings -ne $hasBindings) { throw 'Cancel changed the binding file existence.' }
    if ($hadBindings) {
        $afterBindings = (Invoke-FmanDriver @('file-contents', $fixture.binding_file, '--session', $id)).text
        if ($beforeBindings -ne $afterBindings) { throw 'Cancel changed user bindings.' }
    }
    Invoke-FmanDriver @('click', '--file', 'visible.txt', '--session', $id)
    $before = Invoke-FmanDriver @('state', '--session', $id)
    Invoke-FmanDriver @('keys', 'Space', '--session', $id)
    $after = Invoke-FmanDriver @('state', '--session', $id)
    if ((ConvertTo-Json $before.panes[0].selection -Compress) -eq (ConvertTo-Json $after.panes[0].selection -Compress)) { throw 'Space stopped changing selection after cancellation.' }
    Invoke-FmanDriver @('command', $fixture.installation_command, '--session', $id)
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do { Start-Sleep -Milliseconds 100; $dialog = Invoke-FmanDriver @('dialog', '--session', $id) }
    while ($dialog.type -ne 'PluginBindingConflictDialog' -and [DateTime]::UtcNow -lt $deadline)
    if ($dialog.type -ne 'PluginBindingConflictDialog') { throw 'Second conflict dialog did not appear; cancellation may have left stale state.' }
    Invoke-FmanDriver @('keys', 'Escape', '--session', $id)
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do { Start-Sleep -Milliseconds 100; $dialog = Invoke-FmanDriver @('dialog', '--session', $id) }
    while ($dialog.type -eq 'PluginBindingConflictDialog' -and [DateTime]::UtcNow -lt $deadline)
    if ($dialog.type -eq 'PluginBindingConflictDialog') { throw 'Second cancelled dialog did not close within 10 seconds.' }
    if (Test-Path -LiteralPath $fixture.candidate_directory) { throw 'Second cancel left a candidate directory behind.' }
} finally {
    if ($null -ne $session) { Invoke-FmanDriver @('close', '--session', $session.session_id) }
}
```
# Session metadata safety

The driver preserves an abandoned session directory when its `session.json` is malformed.
Automatic cleanup skips that directory and continues scanning other sessions; it does not infer
process ownership from a valid JSON prefix or remove damaged contents. Select a session explicitly
only when its metadata is readable. Session and current metadata are published with atomic
replacement, so readers see a complete prior or new document. A successful driver launch enables
the later UI validation; it does not establish that Shift+F9 behavior has passed.
